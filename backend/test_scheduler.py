"""
test_scheduler.py — Unit tests for all three scheduling algorithms.
Run with: python -m pytest backend/test_scheduler.py -v
"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__)))

import time
import pytest
from patient import Patient
from scheduler import PriorityScheduler, FCFSScheduler, RoundRobinScheduler

def make_patient(pid, priority, arrival=None, burst=2.0):
    return Patient(
        patient_id=pid,
        name=f"Patient{pid}",
        priority=priority,
        arrival_time=arrival if arrival is not None else time.time(),
        burst_time=burst,
    )


# ------------------------------------------------------------------ #
#  Priority Scheduler                                                  #
# ------------------------------------------------------------------ #
class TestPriorityScheduler:
    def test_higher_priority_served_first(self):
        s = PriorityScheduler()
        p3 = make_patient(1, 3, arrival=1.0)
        p1 = make_patient(2, 1, arrival=2.0)
        p2 = make_patient(3, 2, arrival=3.0)
        s.add(p3); s.add(p1); s.add(p2)
        assert s.next().priority == 1
        assert s.next().priority == 2
        assert s.next().priority == 3

    def test_fcfs_within_same_priority(self):
        s = PriorityScheduler()
        early = make_patient(1, 2, arrival=1.0)
        late  = make_patient(2, 2, arrival=2.0)
        s.add(late); s.add(early)
        assert s.next().patient_id == 1  # earlier arrival first

    def test_empty_returns_none(self):
        s = PriorityScheduler()
        assert s.next() is None

    def test_aging_bumps_lower_priority(self):
        s = PriorityScheduler()
        p3 = make_patient(10, 3, arrival=1.0)
        s.add(p3)
        boosted = s.apply_aging(boost_per_period=2)
        assert 10 in boosted
        p3_out = s.next()
        assert p3_out.age_boost == 2

    def test_thread_safety(self):
        import threading
        s = PriorityScheduler()
        errors = []
        def add_patients():
            try:
                for i in range(50):
                    s.add(make_patient(i, (i % 3) + 1, arrival=float(i)))
            except Exception as e:
                errors.append(e)
        threads = [threading.Thread(target=add_patients) for _ in range(5)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        assert not errors
        assert len(s) == 250


# ------------------------------------------------------------------ #
#  FCFS Scheduler                                                      #
# ------------------------------------------------------------------ #
class TestFCFSScheduler:
    def test_fifo_order(self):
        s = FCFSScheduler()
        for i in range(1, 6):
            s.add(make_patient(i, 1, arrival=float(i)))
        for i in range(1, 6):
            assert s.next().patient_id == i

    def test_ignores_priority(self):
        s = FCFSScheduler()
        low  = make_patient(1, 3, arrival=0.1)
        high = make_patient(2, 1, arrival=0.5)
        s.add(low); s.add(high)
        assert s.next().patient_id == 1  # first arrived, regardless of priority

    def test_empty_returns_none(self):
        assert FCFSScheduler().next() is None


# ------------------------------------------------------------------ #
#  Round Robin Scheduler                                               #
# ------------------------------------------------------------------ #
class TestRoundRobinScheduler:
    def test_cycles_through_patients(self):
        s = RoundRobinScheduler(quantum=2.0)
        p1 = make_patient(1, 1, arrival=1.0, burst=5.0)
        p2 = make_patient(2, 2, arrival=2.0, burst=3.0)
        s.add(p1); s.add(p2)

        first = s.next()
        assert first.patient_id == 1
        first.remaining_time -= 2.0          # simulate one quantum
        s.requeue(first)                     # re-add

        second = s.next()
        assert second.patient_id == 2
        second.remaining_time -= 2.0
        s.requeue(second)

        third = s.next()
        assert third.patient_id == 1         # back to p1

    def test_empty_returns_none(self):
        assert RoundRobinScheduler().next() is None
