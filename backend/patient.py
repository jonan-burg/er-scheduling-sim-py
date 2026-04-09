"""
patient.py — Patient data model and Memory Pool simulation.

Demonstrates:
  - Dynamic memory allocation / deallocation (MemoryPool)
  - Process/thread data structures (Patient)
"""

import time
import threading
from dataclasses import dataclass, field
from typing import Optional, List


# ---------------------------------------------------------------------------
# Patient record — analogous to a PCB (Process Control Block)
# ---------------------------------------------------------------------------
@dataclass
class Patient:
    patient_id: int
    name: str
    priority: int          # 1=Critical, 2=Serious, 3=Minor
    arrival_time: float    # seconds since simulation start
    burst_time: float      # treatment duration in seconds
    age_boost: int = 0     # accumulated aging to prevent starvation

    # Filled in during / after treatment
    start_time: Optional[float] = None
    finish_time: Optional[float] = None
    remaining_time: float = field(init=False)

    # Slot in MemoryPool
    mem_slot: Optional[int] = None

    def __post_init__(self):
        self.remaining_time = self.burst_time

    # Priority queue comparison (lower number = higher priority; ties broken by arrival)
    def __lt__(self, other: "Patient") -> bool:
        effective_self  = self.priority  - self.age_boost
        effective_other = other.priority - other.age_boost
        if effective_self != effective_other:
            return effective_self < effective_other
        return self.arrival_time < other.arrival_time

    @property
    def waiting_time(self) -> Optional[float]:
        if self.start_time is None:
            return None
        return self.start_time - self.arrival_time

    @property
    def turnaround_time(self) -> Optional[float]:
        if self.finish_time is None:
            return None
        return self.finish_time - self.arrival_time

    @property
    def priority_label(self) -> str:
        return {1: "Critical", 2: "Serious", 3: "Minor"}.get(self.priority, "Unknown")

    def to_dict(self) -> dict:
        return {
            "patient_id":     self.patient_id,
            "name":           self.name,
            "priority":       self.priority,
            "priority_label": self.priority_label,
            "arrival_time":   round(self.arrival_time, 3),
            "burst_time":     round(self.burst_time, 3),
            "remaining_time": round(self.remaining_time, 3),
            "start_time":     round(self.start_time, 3)    if self.start_time    is not None else None,
            "finish_time":    round(self.finish_time, 3)   if self.finish_time   is not None else None,
            "waiting_time":   round(self.waiting_time, 3)  if self.waiting_time  is not None else None,
            "turnaround_time":round(self.turnaround_time,3)if self.turnaround_time is not None else None,
            "mem_slot":       self.mem_slot,
            "age_boost":      self.age_boost,
        }


# ---------------------------------------------------------------------------
# MemoryPool — fixed-size pool simulating dynamic alloc / dealloc
# ---------------------------------------------------------------------------
class MemoryPool:
    """
    Simulates a fixed-size memory region divided into equal-sized slots.
    Each slot can hold exactly one patient record at a time.
    """

    def __init__(self, total_slots: int = 32):
        self.total_slots = total_slots
        self._slots: List[Optional[int]] = [None] * total_slots  # None = free, int = patient_id
        self._lock = threading.Lock()

    def allocate(self, patient_id: int) -> Optional[int]:
        """Find the first free slot and allocate it. Returns slot index or None if full."""
        with self._lock:
            for i, occupant in enumerate(self._slots):
                if occupant is None:
                    self._slots[i] = patient_id
                    return i
            return None  # out of memory

    def free(self, slot: int) -> None:
        """Free a slot back to the pool."""
        with self._lock:
            if 0 <= slot < self.total_slots:
                self._slots[slot] = None

    def snapshot(self) -> List[dict]:
        """Return a list of slot states for dashboard rendering."""
        with self._lock:
            return [
                {"slot": i, "patient_id": occ, "used": occ is not None}
                for i, occ in enumerate(self._slots)
            ]

    @property
    def free_slots(self) -> int:
        with self._lock:
            return self._slots.count(None)

    @property
    def used_slots(self) -> int:
        return self.total_slots - self.free_slots
