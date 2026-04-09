"""
scheduler.py — Three scheduling algorithms for the ER Simulation.

Demonstrates:
  - Priority-Based Scheduling (preemptive-aware, with aging)
  - First-Come-First-Served (FCFS)
  - Round Robin (RR) with configurable time quantum

All schedulers are thread-safe via threading.Lock.
"""

import heapq
import queue
import threading
import time
from collections import deque
from typing import Optional, List, Tuple, TYPE_CHECKING

if TYPE_CHECKING:
    from patient import Patient


# ---------------------------------------------------------------------------
# Base interface
# ---------------------------------------------------------------------------
class BaseScheduler:
    name: str = "Base"

    def add(self, patient: "Patient") -> None:
        raise NotImplementedError

    def next(self) -> Optional["Patient"]:
        """Return the next patient to treat, or None if queue is empty."""
        raise NotImplementedError

    def snapshot(self) -> List["Patient"]:
        """Return the current queue contents (non-destructive) for dashboard."""
        raise NotImplementedError

    def apply_aging(self, boost_per_period: int = 1) -> List[int]:
        """
        Aging: increment age_boost for every waiting patient.
        Returns list of patient IDs that were boosted.
        """
        return []

    def __len__(self) -> int:
        raise NotImplementedError


# ---------------------------------------------------------------------------
# 1.  Priority Scheduler (preemptive-aware, aging-enabled)
# ---------------------------------------------------------------------------
class PriorityScheduler(BaseScheduler):
    """
    Min-heap on (effective_priority, arrival_time).
    Effective priority = priority - age_boost  (so aging can flip a P3→P2 over time).
    Thread-safe.
    """
    name = "Priority"

    def __init__(self):
        self._heap: List[Tuple] = []    # (effective_priority, arrival_time, patient)
        self._lock = threading.Lock()
        self._counter = 0               # tie-breaker when arrivals are identical

    def _push(self, patient: "Patient"):
        ep = patient.priority - patient.age_boost
        heapq.heappush(self._heap, (ep, patient.arrival_time, self._counter, patient))
        self._counter += 1

    def add(self, patient: "Patient") -> None:
        with self._lock:
            self._push(patient)

    def next(self) -> Optional["Patient"]:
        with self._lock:
            if not self._heap:
                return None
            _, _, _, patient = heapq.heappop(self._heap)
            return patient

    def apply_aging(self, boost_per_period: int = 1) -> List[int]:
        """Re-build heap after boosting all waiting patients."""
        boosted = []
        with self._lock:
            new_heap = []
            for entry in self._heap:
                _, _, ctr, p = entry
                p.age_boost = min(p.age_boost + boost_per_period, p.priority - 1)
                ep = p.priority - p.age_boost
                heapq.heappush(new_heap, (ep, p.arrival_time, ctr, p))
                boosted.append(p.patient_id)
            self._heap = new_heap
        return boosted

    def snapshot(self) -> List["Patient"]:
        with self._lock:
            return [entry[3] for entry in sorted(self._heap)]

    def __len__(self) -> int:
        with self._lock:
            return len(self._heap)


# ---------------------------------------------------------------------------
# 2.  FCFS Scheduler
# ---------------------------------------------------------------------------
class FCFSScheduler(BaseScheduler):
    """Simple FIFO queue. Thread-safe."""
    name = "FCFS"

    def __init__(self):
        self._queue: deque = deque()
        self._lock = threading.Lock()

    def add(self, patient: "Patient") -> None:
        with self._lock:
            self._queue.append(patient)

    def next(self) -> Optional["Patient"]:
        with self._lock:
            return self._queue.popleft() if self._queue else None

    def snapshot(self) -> List["Patient"]:
        with self._lock:
            return list(self._queue)

    def __len__(self) -> int:
        with self._lock:
            return len(self._queue)


# ---------------------------------------------------------------------------
# 3.  Round Robin Scheduler
# ---------------------------------------------------------------------------
class RoundRobinScheduler(BaseScheduler):
    """
    Round Robin with configurable time quantum (seconds).
    When a patient's remaining_time > quantum, they are re-queued with
    remaining_time reduced by quantum.  Thread-safe.
    """
    name = "RoundRobin"

    def __init__(self, quantum: float = 2.0):
        self.quantum = quantum
        self._queue: deque = deque()
        self._lock = threading.Lock()

    def add(self, patient: "Patient") -> None:
        with self._lock:
            self._queue.append(patient)

    def next(self) -> Optional["Patient"]:
        with self._lock:
            return self._queue.popleft() if self._queue else None

    def requeue(self, patient: "Patient") -> None:
        """Re-add a patient that still has remaining treatment time."""
        with self._lock:
            self._queue.append(patient)

    def snapshot(self) -> List["Patient"]:
        with self._lock:
            return list(self._queue)

    def __len__(self) -> int:
        with self._lock:
            return len(self._queue)


# ---------------------------------------------------------------------------
# Factory
# ---------------------------------------------------------------------------
SCHEDULER_MAP = {
    "priority":    PriorityScheduler,
    "fcfs":        FCFSScheduler,
    "roundrobin":  RoundRobinScheduler,
}

def make_scheduler(name: str, quantum: float = 2.0) -> BaseScheduler:
    cls = SCHEDULER_MAP.get(name.lower().replace(" ", "").replace("_", ""))
    if cls is None:
        raise ValueError(f"Unknown scheduler: {name!r}")
    if cls is RoundRobinScheduler:
        return cls(quantum=quantum)
    return cls()
