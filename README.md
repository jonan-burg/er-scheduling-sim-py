# Hospital ER Scheduling System 🏥

A Python-based simulation of a hospital Emergency Room designed to demonstrate core **Operating System concepts**. This project features a multi-threaded scheduling engine running in the backend and a beautiful, real-time web dashboard.

![Dashboard Preview](frontend/dashboard_preview.png) *(Preview of the dashboard)*

## 📚 OS Concepts Demonstrated

This system models patients as processes and doctors as CPUs. It actively simulates the following concepts:

1. **Process Management (PCBs):** Patients are represented as objects holding state, priority levels (1=Critical, 2=Serious, 3=Minor), and execution times.
2. **Multithreading:** "Doctors" are implemented as daemon threads (`threading.Thread`) that concurrently consume treatments from the queues.
3. **Scheduling Algorithms:**
   - **Priority-Based (Preemptive):** Preempts lower priority patients. Includes **Aging** to prevent starvation.
   - **Round Robin:** Preempts execution based on a strict real-time configurable time quantum.
   - **First-Come-First-Served (FCFS):** A strict FIFO approach.
4. **Inter-Process Communication (IPC):** Patient arrivals (Producer) pipe new objects to the Scheduler (Consumer) through thread-safe queues.
5. **Memory Management:** Simulates a fixed-size contiguous memory pool block where arriving patients dynamically allocate and deallocate address slots.
6. **Thread Synchronization:** All shared memory spaces and job queues are strictly governed using Mutex Locks (`threading.Lock`) to avoid race conditions.

## 🚀 How to Run

### 1. Requirements
- Python 3.8+
- Modern Web Browser (Chrome, Firefox, Safari)

### 2. Setup
Navigate into the `backend` directory and install the required dependencies (Flask and Flask-CORS):

```bash
cd backend
pip install -r requirements.txt
```

### 3. Start the Server
Run the Flask server:

```bash
python main.py
```

### 4. Open the Dashboard
Open your web browser and go to:
**[http://localhost:5000](http://localhost:5000)**

From there, you can configure the amount of Doctors, Patients, scheduling algorithms, and time momentums, and smoothly watch the simulation trace in real-time.

## 🛠️ Project Structure
* `backend/`
  * `main.py` — Flask API & SSE (Server-Sent Events) backend point.
  * `simulation.py` — Thread Orchestrator.
  * `scheduler.py` — Priority, FCFS, and Round Robin algorithm classes.
  * `doctor.py` — Worker CPU threads.
  * `patient.py` — Patient dataclass and Memory Pool allocation logic.
* `frontend/`
  * `index.html` & `style.css` — Glassmorphism dark UI.
  * `app.js` — Client-side EventSource consumer and Chart.js UI updater.
* `logs/`
  * `.log` files will be safely appended here containing all scheduling runtime steps.