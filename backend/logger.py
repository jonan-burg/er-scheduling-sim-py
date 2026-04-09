"""
logger.py — Thread-safe file logger for simulation events.

Demonstrates:
  - File I/O for logging scheduling decisions and treatment outcomes
  - Thread-safe logging via a dedicated logging lock
"""

import logging
import os
import threading
from datetime import datetime

_LOGS_DIR = os.path.join(os.path.dirname(__file__), "..", "logs")
_LOG_FILE = os.path.join(_LOGS_DIR, "simulation.log")

_lock = threading.Lock()
_logger: logging.Logger | None = None


def _ensure_logs_dir():
    os.makedirs(_LOGS_DIR, exist_ok=True)


def init_logger(sim_id: str) -> None:
    """Initialise (or re-initialise) the logger for a new simulation run."""
    global _logger
    _ensure_logs_dir()
    with _lock:
        if _logger:
            for h in _logger.handlers[:]:
                _logger.removeHandler(h)
                h.close()

        _logger = logging.getLogger("er_sim")
        _logger.setLevel(logging.DEBUG)

        fh = logging.FileHandler(_LOG_FILE, mode="a", encoding="utf-8")
        fh.setLevel(logging.DEBUG)
        fmt = logging.Formatter("%(asctime)s | %(levelname)-8s | %(message)s",
                                datefmt="%Y-%m-%d %H:%M:%S")
        fh.setFormatter(fmt)
        _logger.addHandler(fh)

        _logger.info("=" * 70)
        _logger.info(f"NEW SIMULATION  id={sim_id}  started at {datetime.now().isoformat()}")
        _logger.info("=" * 70)


def log(level: str, message: str) -> None:
    with _lock:
        if _logger is None:
            return
        getattr(_logger, level.lower(), _logger.info)(message)


def patient_arrived(p) -> None:
    log("info", f"[ARRIVAL  ] Patient #{p.patient_id} '{p.name}' | "
                f"Priority={p.priority_label} | Burst={p.burst_time:.2f}s")


def patient_queued(p, queue_len: int) -> None:
    log("info", f"[ENQUEUE  ] Patient #{p.patient_id} queued | "
                f"Queue length now: {queue_len}")


def treatment_started(p, doctor_id: int) -> None:
    log("info", f"[TREAT_START] Doctor {doctor_id} treating Patient #{p.patient_id} "
                f"'{p.name}' ({p.priority_label}) | Wait={p.waiting_time:.2f}s")


def treatment_done(p, doctor_id: int) -> None:
    log("info", f"[TREAT_DONE] Doctor {doctor_id} finished Patient #{p.patient_id} "
                f"| Turnaround={p.turnaround_time:.2f}s")


def memory_alloc(patient_id: int, slot: int) -> None:
    log("debug", f"[MEM_ALLOC ] Patient #{patient_id} → slot {slot}")


def memory_free(patient_id: int, slot: int) -> None:
    log("debug", f"[MEM_FREE  ] Patient #{patient_id} ← slot {slot} freed")


def simulation_complete(metrics: dict) -> None:
    log("info", "--- SIMULATION COMPLETE ---")
    for algo, m in metrics.items():
        log("info", f"  [{algo}] AvgWait={m['avg_waiting_time']:.3f}s  "
                    f"AvgTAT={m['avg_turnaround_time']:.3f}s  "
                    f"Throughput={m['throughput']:.3f} p/s")


def read_log(n_lines: int = 200) -> list[str]:
    """Return the last n_lines lines from the log file."""
    _ensure_logs_dir()
    if not os.path.exists(_LOG_FILE):
        return []
    with open(_LOG_FILE, encoding="utf-8") as f:
        lines = f.readlines()
    return [l.rstrip() for l in lines[-n_lines:]]
