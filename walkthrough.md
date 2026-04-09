# Hospital ER Scheduling System — Verification & Walkthrough

The simulation successfully models a hospital emergency room using fundamental Operating System concepts, paired with a web dashboard for interactive exploration and metrics analysis.

## Key OS Concepts Simulated
1.  **Process Management & PCBs**: Patients act as "processes" ([Patient](file:///C:/Users/Johan/Desktop/OS%20Practicums/Micro%20Project/backend/patient.py#18-78) instances tracking state, priority, arrival/burst/remaining times).
2.  **Multithreading & CPUs**: Doctors represent CPUs, simulated by [DoctorWorker](file:///C:/Users/Johan/Desktop/OS%20Practicums/Micro%20Project/backend/doctor.py#21-134) daemon threads that wake up and "treat" patients by consuming CPU time.
3.  **Scheduling Algorithms**:
    *   **Priority-Based** (Preemptive with Aging): Ensures critical patients are treated first, while aging prevents mild cases from starving.
    *   **First-Come-First-Served (FCFS)**: Strict FIFO queueing.
    *   **Round Robin (RR)**: Enforces a configurable time quantum, ensuring fairness by preempting treatments and re-queueing patients.
4.  **Inter-Process Communication (IPC)**: Patient arrivals (producer) and the scheduler (consumer) coordinate via thread-safe queues.
5.  **Memory Management**: A dynamic allocation [MemoryPool](file:///C:/Users/Johan/Desktop/OS%20Practicums/Micro%20Project/backend/patient.py#83-125) assigns patients into restricted memory slots, rejecting assignment if out-of-memory.
6.  **Concurrency & Synchronization**: Shared queues and states are heavily protected using Mutex locks (`threading.Lock`).

## Visual Walkthrough

````carousel
![Dashboard Configuration](/C:/Users/Johan/.gemini/antigravity/brain/62aaf04c-30fa-4846-8344-2bb5097d9ec5/initial_dashboard_state_1775629930073.png)
<!-- slide -->
![Simulation Run & Metrics](/C:/Users/Johan/.gemini/antigravity/brain/62aaf04c-30fa-4846-8344-2bb5097d9ec5/final_simulation_metrics_1775630108262.png)
<!-- slide -->
![Log and Download](/C:/Users/Johan/.gemini/antigravity/brain/62aaf04c-30fa-4846-8344-2bb5097d9ec5/bottom_event_log_download_1775630214542.png)
````

## Verified Workflows
- **Unit Testing**: Passed pytest validation for correct queuing logic and aging applied to lower-priority "processes".
- **API Real-Time SSE Streams**: Checked server-sent event (SSE) updates flowing beautifully down to the frontend `EventLog`.
- **Chart Computation**: We confirmed that Priority Scheduling provides much better `Waiting Time` distributions for Critical (P1) patients, while Round Robin provides robust fairness metrics. Total runtime performance tracking ensures accurate scaling relative to `speed_factor` limits.

## Project Structure
The repository is located in `C:\Users\Johan\Desktop\OS Practicums\Micro Project`:
- `backend/`
  - `main.py` (Flask server)
  - `simulation.py`, `scheduler.py`, `patient.py`, `doctor.py`, `metrics.py`, `ipc.py` (OS Models)
- `frontend/`
  - `index.html`, `style.css`, `app.js` (UI)
- `logs/`
  - `simulation.log` (File trace of patient treatments and events)
