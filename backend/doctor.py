"""
doctor.py — Doctor worker thread (analogous to a CPU executing a process).

Each DoctorWorker runs continuously:
  1. Grab the next patient from the scheduler
  2. Simulate treatment (time.sleep)
  3. Handle Round Robin re-queuing if burst not consumed
  4. Update memory pool, log events, push SSE events
"""

import threading
import time
from typing import Optional, Callable, TYPE_CHECKING

if TYPE_CHECKING:
    from patient import Patient
    from scheduler import BaseScheduler, RoundRobinScheduler
    from patient import MemoryPool


class DoctorWorker(threading.Thread):
    """
    Simulates a single doctor (CPU).
    Runs as a daemon thread so it exits cleanly when the simulation ends.
    """

    def __init__(
        self,
        doctor_id: int,
        scheduler,              # BaseScheduler
        memory_pool,            # MemoryPool
        stop_event: threading.Event,
        event_cb: Callable,     # push_event(type, data)
        speed_factor: float = 1.0,
        quantum: float = 2.0,
        algo: str = "priority",
        sim_start_wall: float = 0.0,  # absolute wall time when simulation started
    ):
        super().__init__(daemon=True, name=f"Doctor-{doctor_id}")
        self.doctor_id = doctor_id
        self.scheduler = scheduler
        self.memory_pool = memory_pool
        self.stop_event = stop_event
        self.event_cb = event_cb
        self.speed_factor = speed_factor   # 1.0 = real-time, 2.0 = 2x faster
        self.quantum = quantum
        self.algo = algo.lower().replace(" ", "").replace("_", "")
        self.sim_start_wall = sim_start_wall  # used to convert abs→relative time

        # Live state for dashboard
        self.current_patient: Optional["Patient"] = None
        self._state_lock = threading.Lock()

    @property
    def is_idle(self) -> bool:
        with self._state_lock:
            return self.current_patient is None

    def status_dict(self) -> dict:
        with self._state_lock:
            if self.current_patient is None:
                return {"doctor_id": self.doctor_id, "status": "Idle", "patient": None}
            return {
                "doctor_id": self.doctor_id,
                "status":    "Treating",
                "patient":   self.current_patient.to_dict(),
            }

    def run(self):
        import logger
        while not self.stop_event.is_set():
            patient = self.scheduler.next()

            if patient is None:
                time.sleep(0.05)
                continue

            # --- Start treatment ---
            # Store relative time (seconds since simulation start) so that
            # waiting_time = start_time - arrival_time is meaningful.
            now_rel = time.time() - self.sim_start_wall
            if patient.start_time is None:
                patient.start_time = now_rel

            with self._state_lock:
                self.current_patient = patient

            logger.treatment_started(patient, self.doctor_id)
            self.event_cb("treatment_started", {
                "doctor_id": self.doctor_id,
                "patient":   patient.to_dict(),
            })

            # Determine actual sleep duration
            if self.algo == "roundrobin":
                treat_duration = min(patient.remaining_time, self.quantum)
            else:
                treat_duration = patient.remaining_time

            sleep_duration = treat_duration / self.speed_factor
            time.sleep(sleep_duration)
            patient.remaining_time -= treat_duration

            # --- Check if Round Robin needs re-queue ---
            if self.algo == "roundrobin" and patient.remaining_time > 0.001:
                with self._state_lock:
                    self.current_patient = None
                self.event_cb("patient_requeued", {
                    "doctor_id":       self.doctor_id,
                    "patient":         patient.to_dict(),
                    "remaining_time":  round(patient.remaining_time, 3),
                })
                self.scheduler.add(patient)
                continue

            # --- Treatment complete ---
            patient.finish_time = time.time() - self.sim_start_wall

            logger.treatment_done(patient, self.doctor_id)

            # Free memory
            if patient.mem_slot is not None:
                self.memory_pool.free(patient.mem_slot)
                logger.memory_free(patient.patient_id, patient.mem_slot)

            self.event_cb("treatment_done", {
                "doctor_id": self.doctor_id,
                "patient":   patient.to_dict(),
                "memory":    self.memory_pool.snapshot(),
            })

            with self._state_lock:
                self.current_patient = None
