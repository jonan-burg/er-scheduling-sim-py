"""
ipc.py — Inter-Process Communication simulation using a thread-safe pipe/queue.

Demonstrates:
  - Producer/Consumer IPC pattern (modelled after OS pipes)
  - The arrival generator (producer) pushes patients into the pipe
  - The scheduler thread (consumer) reads from the pipe and enqueues them
"""

import queue
import threading
from typing import Optional, TYPE_CHECKING

if TYPE_CHECKING:
    from patient import Patient


class PatientPipe:
    """
    Wraps a thread-safe Queue to simulate a unidirectional pipe between the
    patient-arrival producer thread and the scheduler consumer thread.
    """

    def __init__(self, maxsize: int = 0):
        self._queue: queue.Queue = queue.Queue(maxsize=maxsize)
        self._closed = threading.Event()

    # --- Producer side ---
    def send(self, patient: "Patient", timeout: float = 5.0) -> bool:
        """Put a patient into the pipe. Returns False if pipe is closed."""
        if self._closed.is_set():
            return False
        try:
            self._queue.put(patient, timeout=timeout)
            return True
        except queue.Full:
            return False

    # --- Consumer side ---
    def recv(self, timeout: float = 0.5) -> Optional["Patient"]:
        """Block until a patient is available or timeout. Returns None on timeout."""
        try:
            return self._queue.get(timeout=timeout)
        except queue.Empty:
            return None

    def task_done(self):
        self._queue.task_done()

    # --- Lifecycle ---
    def close(self):
        """Signal that no more items will be sent."""
        self._closed.set()

    @property
    def is_closed(self) -> bool:
        return self._closed.is_set()

    def __len__(self) -> int:
        return self._queue.qsize()
