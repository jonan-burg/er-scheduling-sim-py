"""
metrics.py — Compute scheduling performance metrics.

Calculates per-patient and aggregate statistics:
  - Waiting Time   = start_time - arrival_time
  - Turnaround Time = finish_time - arrival_time
  - Throughput     = completed patients / total simulation time
"""

from typing import List, TYPE_CHECKING

if TYPE_CHECKING:
    from patient import Patient


def compute(patients: List["Patient"], total_duration: float, algorithm: str) -> dict:
    """
    patients       : list of Patient objects that completed treatment
    total_duration : wall-clock duration of the simulation (seconds)
    algorithm      : label for this run
    """
    completed = [p for p in patients if p.finish_time is not None]

    if not completed:
        return {
            "algorithm":          algorithm,
            "total_patients":     len(patients),
            "completed":          0,
            "avg_waiting_time":   0.0,
            "avg_turnaround_time":0.0,
            "throughput":         0.0,
            "per_patient":        [],
        }

    avg_wait = sum(p.waiting_time   for p in completed) / len(completed)
    avg_tat  = sum(p.turnaround_time for p in completed) / len(completed)
    throughput = len(completed) / total_duration if total_duration > 0 else 0.0

    per_patient = [
        {
            "patient_id":     p.patient_id,
            "name":           p.name,
            "priority":       p.priority,
            "priority_label": p.priority_label,
            "waiting_time":   round(p.waiting_time, 3),
            "turnaround_time":round(p.turnaround_time, 3),
            "burst_time":     round(p.burst_time, 3),
        }
        for p in completed
    ]

    return {
        "algorithm":           algorithm,
        "total_patients":      len(patients),
        "completed":           len(completed),
        "avg_waiting_time":    round(avg_wait, 3),
        "avg_turnaround_time": round(avg_tat, 3),
        "throughput":          round(throughput, 3),
        "per_patient":         per_patient,
    }


def compare(results: List[dict]) -> dict:
    """Return a side-by-side comparison dict keyed by algorithm name."""
    return {r["algorithm"]: r for r in results}
