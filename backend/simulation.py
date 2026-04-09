"""
simulation.py — Simulation orchestrator.

Manages:
  - Patient arrival producer thread
  - IPC pipe to scheduler consumer thread
  - N doctor worker threads
  - Aging thread for starvation prevention
  - SSE event queue for dashboard streaming
  - Lifecycle: start → run → stop → collect metrics
"""

import random
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import List, Optional, Callable, Dict, Any

from patient import Patient, MemoryPool
from ipc import PatientPipe
from scheduler import make_scheduler, RoundRobinScheduler
from doctor import DoctorWorker
import logger
import metrics

# --- Names pool for generated patients ---
FIRST_NAMES = ["Alice", "Bob", "Carlos", "Diana", "Ethan", "Fatima",
               "George", "Hannah", "Ivan", "Julia", "Kevin", "Lena",
               "Mike", "Nina", "Omar", "Priya", "Quinn", "Rachel",
               "Sam", "Tina", "Umar", "Vera", "Will", "Xena", "Yusuf", "Zoe"]

PRIORITY_WEIGHTS = {1: 0.20, 2: 0.35, 3: 0.45}   # P1 20%, P2 35%, P3 45%


@dataclass
class SimulationConfig:
    num_doctors:   int   = 3
    num_patients:  int   = 20
    algorithm:     str   = "priority"      # "priority" | "fcfs" | "roundrobin"
    time_quantum:  float = 2.0             # seconds (for Round Robin)
    arrival_rate:  float = 1.5             # avg seconds between arrivals
    speed_factor:  float = 1.0            # 1=real-time, 2=2x, etc.
    aging_interval:float = 5.0            # seconds between aging passes
    seed:          Optional[int] = None
    mem_pool_size: int   = 32


class Simulation:
    """Full simulation lifecycle manager."""

    def __init__(self, config: SimulationConfig):
        self.sim_id = str(uuid.uuid4())[:8]
        self.config = config
        self.state  = "idle"          # idle | running | complete | error

        # Shared structures
        self.memory_pool = MemoryPool(total_slots=config.mem_pool_size)
        self.scheduler   = make_scheduler(config.algorithm, config.time_quantum)
        self.pipe        = PatientPipe()

        # Patient registry
        self._all_patients: List[Patient] = []
        self._completed:    List[Patient] = []
        self._patient_lock  = threading.Lock()

        # SSE event queue (unbounded)
        self._events: List[dict] = []
        self._event_lock = threading.Lock()

        # Thread control
        self._stop_event   = threading.Event()
        self._arrival_thread: Optional[threading.Thread] = None
        self._scheduler_thread: Optional[threading.Thread] = None
        self._aging_thread: Optional[threading.Thread]   = None
        self._doctor_workers: List[DoctorWorker] = []

        # Timing
        self.start_wall: Optional[float] = None
        self.end_wall:   Optional[float] = None

        # Final results (populated after completion)
        self.results: Optional[dict] = None

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def start(self) -> None:
        """Kick off all threads."""
        if self.state != "idle":
            return
        self.state = "running"
        self.start_wall = time.time()

        rng = random.Random(self.config.seed)

        logger.init_logger(self.sim_id)
        self._push_event("simulation_started", {
            "sim_id": self.sim_id,
            "config": {
                "num_doctors":  self.config.num_doctors,
                "num_patients": self.config.num_patients,
                "algorithm":    self.config.algorithm,
                "time_quantum": self.config.time_quantum,
                "speed_factor": self.config.speed_factor,
            }
        })

        # Doctor threads
        for i in range(1, self.config.num_doctors + 1):
            w = DoctorWorker(
                doctor_id=i,
                scheduler=self.scheduler,
                memory_pool=self.memory_pool,
                stop_event=self._stop_event,
                event_cb=self._push_event,
                speed_factor=self.config.speed_factor,
                quantum=self.config.time_quantum,
                algo=self.config.algorithm,
                sim_start_wall=self.start_wall,
            )
            self._doctor_workers.append(w)
            w.start()

        # Arrival producer thread
        self._arrival_thread = threading.Thread(
            target=self._arrival_loop, args=(rng,), daemon=True, name="ArrivalThread")
        self._arrival_thread.start()

        # Scheduler consumer thread (reads from pipe → inserts into scheduler)
        self._scheduler_thread = threading.Thread(
            target=self._scheduler_loop, daemon=True, name="SchedulerThread")
        self._scheduler_thread.start()

        # Aging thread (only meaningful for priority scheduler)
        if self.config.algorithm == "priority":
            self._aging_thread = threading.Thread(
                target=self._aging_loop, daemon=True, name="AgingThread")
            self._aging_thread.start()

        # Watchdog thread waits for all patients to be treated then finalises
        threading.Thread(target=self._watchdog, daemon=True, name="Watchdog").start()

    def stop(self) -> None:
        self._stop_event.set()
        self.pipe.close()

    # ------------------------------------------------------------------
    # Internal thread bodies
    # ------------------------------------------------------------------
    def _arrival_loop(self, rng: random.Random) -> None:
        """Producer: generate patients and send through pipe."""
        pid_counter = 1
        for _ in range(self.config.num_patients):
            if self._stop_event.is_set():
                break

            priority   = rng.choices([1, 2, 3], weights=[0.20, 0.35, 0.45])[0]
            burst_time = round(rng.uniform(1.0, 8.0), 2)
            name       = rng.choice(FIRST_NAMES)
            arrival    = time.time() - self.start_wall

            p = Patient(
                patient_id=pid_counter,
                name=name,
                priority=priority,
                arrival_time=arrival,
                burst_time=burst_time,
            )
            pid_counter += 1

            with self._patient_lock:
                self._all_patients.append(p)

            logger.patient_arrived(p)
            self._push_event("patient_arrived", {"patient": p.to_dict()})

            self.pipe.send(p)

            # Stagger arrivals
            delay = rng.expovariate(1.0 / self.config.arrival_rate)
            delay /= self.config.speed_factor
            time.sleep(delay)

        self.pipe.close()

    def _scheduler_loop(self) -> None:
        """Consumer: read from pipe → allocate memory → insert into scheduler."""
        while not (self._stop_event.is_set() and self.pipe.is_closed and len(self.pipe) == 0):
            p = self.pipe.recv(timeout=0.3)
            if p is None:
                continue

            # Allocate memory
            slot = self.memory_pool.allocate(p.patient_id)
            p.mem_slot = slot
            if slot is not None:
                logger.memory_alloc(p.patient_id, slot)

            # Enqueue
            self.scheduler.add(p)
            q_len = len(self.scheduler)

            logger.patient_queued(p, q_len)
            self._push_event("patient_queued", {
                "patient":     p.to_dict(),
                "queue_length":q_len,
                "memory":      self.memory_pool.snapshot(),
            })

    def _aging_loop(self) -> None:
        """Periodically boost waiting patients' effective priority (aging)."""
        while not self._stop_event.is_set():
            time.sleep(self.config.aging_interval / self.config.speed_factor)
            boosted = self.scheduler.apply_aging(boost_per_period=1)
            if boosted:
                self._push_event("aging_applied", {"boosted_ids": boosted})

    def _watchdog(self) -> None:
        """Wait until all patients have been treated, then finalise."""
        # Wait for arrival thread to finish
        if self._arrival_thread:
            self._arrival_thread.join()

        # Wait until scheduler queue is drained and all doctors are idle
        while True:
            if self._stop_event.is_set():
                break
            with self._patient_lock:
                all_sent = len(self._all_patients) == self.config.num_patients
            queue_empty = len(self.scheduler) == 0
            all_idle = all(w.is_idle for w in self._doctor_workers)

            if all_sent and queue_empty and all_idle:
                time.sleep(0.3)   # final grace period
                break
            time.sleep(0.2)

        self._finalise()

    def _finalise(self) -> None:
        self._stop_event.set()
        self.end_wall = time.time()
        duration = (self.end_wall - self.start_wall) if self.start_wall else 1.0

        with self._patient_lock:
            completed = [p for p in self._all_patients if p.finish_time is not None]

        result = metrics.compute(completed, duration, self.config.algorithm)
        self.results = result

        logger.simulation_complete({self.config.algorithm: result})
        self._push_event("simulation_complete", {
            "metrics": result,
            "duration": round(duration, 3),
        })
        self.state = "complete"

    # ------------------------------------------------------------------
    # SSE helpers
    # ------------------------------------------------------------------
    def _push_event(self, event_type: str, data: dict) -> None:
        with self._event_lock:
            self._events.append({
                "type": event_type,
                "ts":   round(time.time() - (self.start_wall or time.time()), 3),
                "data": data,
            })

    def pop_events(self, since_index: int = 0) -> List[dict]:
        """Return all events at or after since_index."""
        with self._event_lock:
            return self._events[since_index:]

    # ------------------------------------------------------------------
    # Dashboard snapshots
    # ------------------------------------------------------------------
    def status_snapshot(self) -> dict:
        return {
            "state":        self.state,
            "sim_id":       self.sim_id,
            "queue":        [p.to_dict() for p in self.scheduler.snapshot()],
            "queue_length": len(self.scheduler),
            "doctors":      [w.status_dict() for w in self._doctor_workers],
            "memory":       self.memory_pool.snapshot(),
            "mem_used":     self.memory_pool.used_slots,
            "mem_free":     self.memory_pool.free_slots,
            "elapsed":      round(time.time() - self.start_wall, 2) if self.start_wall else 0,
        }
