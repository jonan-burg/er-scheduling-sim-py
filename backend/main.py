"""
main.py — Flask REST API + SSE stream for the ER Scheduling System Dashboard.

Endpoints:
  POST  /api/simulate   — start a new simulation
  GET   /api/status     — live snapshot (queue, doctors, memory)
  GET   /api/results    — final metrics (after simulation completes)
  GET   /api/logs       — last N lines from simulation.log
  GET   /api/stream     — Server-Sent Events stream of realtime events
  GET   /               — serve the frontend dashboard
"""

import json
import os
import sys
import time
import threading
from flask import Flask, jsonify, request, Response, send_from_directory
from flask_cors import CORS

# Ensure backend dir is on path when run from project root
sys.path.insert(0, os.path.dirname(__file__))

from simulation import Simulation, SimulationConfig
import logger as sim_logger

# ---------------------------------------------------------------------------
# App setup
# ---------------------------------------------------------------------------
FRONTEND_DIR = os.path.join(os.path.dirname(__file__), "..", "frontend")

app = Flask(__name__, static_folder=FRONTEND_DIR, static_url_path="")
CORS(app)

# Global simulation state (one simulation at a time for demo purposes)
_sim: Simulation | None = None
_sim_lock = threading.Lock()
_event_cursor: int = 0   # SSE cursor per endpoint (single-user demo)


# ---------------------------------------------------------------------------
# Routes — Frontend
# ---------------------------------------------------------------------------
@app.route("/")
def index():
    return send_from_directory(FRONTEND_DIR, "index.html")


# ---------------------------------------------------------------------------
# Routes — API
# ---------------------------------------------------------------------------
@app.route("/api/simulate", methods=["POST"])
def start_simulation():
    global _sim, _event_cursor

    data = request.get_json(force=True) or {}

    try:
        config = SimulationConfig(
            num_doctors  = int(data.get("num_doctors",  3)),
            num_patients = int(data.get("num_patients", 20)),
            algorithm    = str(data.get("algorithm",    "priority")),
            time_quantum = float(data.get("time_quantum", 2.0)),
            arrival_rate = float(data.get("arrival_rate", 1.5)),
            speed_factor = float(data.get("speed_factor", 3.0)),
            aging_interval = float(data.get("aging_interval", 5.0)),
            seed          = int(data["seed"]) if "seed" in data and data["seed"] != "" else None,
            mem_pool_size = int(data.get("mem_pool_size", 32)),
        )
    except (ValueError, TypeError) as e:
        return jsonify({"error": str(e)}), 400

    with _sim_lock:
        # Stop any previously running simulation
        if _sim and _sim.state == "running":
            _sim.stop()
            time.sleep(0.5)

        _sim = Simulation(config)
        _event_cursor = 0

    _sim.start()
    return jsonify({"sim_id": _sim.sim_id, "status": "started"})


@app.route("/api/status")
def status():
    with _sim_lock:
        if _sim is None:
            return jsonify({"state": "idle"})
        return jsonify(_sim.status_snapshot())


@app.route("/api/results")
def results():
    with _sim_lock:
        if _sim is None:
            return jsonify({"error": "No simulation run yet"}), 404
        if _sim.state != "complete":
            return jsonify({"state": _sim.state, "message": "Simulation not yet complete"})
        return jsonify(_sim.results)


@app.route("/api/logs")
def logs():
    n = int(request.args.get("lines", 200))
    lines = sim_logger.read_log(n)
    return jsonify({"lines": lines})


@app.route("/api/stream")
def stream():
    """Server-Sent Events — push new events since the client's cursor."""
    def event_generator():
        cursor = 0
        while True:
            with _sim_lock:
                current_sim = _sim
            if current_sim is None:
                time.sleep(0.2)
                yield ": heartbeat\n\n"
                continue

            new_events = current_sim.pop_events(since_index=cursor)
            if new_events:
                cursor += len(new_events)
                for ev in new_events:
                    yield f"data: {json.dumps(ev)}\n\n"
            else:
                yield ": heartbeat\n\n"

            if current_sim.state == "complete" and not new_events:
                # Send a final flush then end the stream
                time.sleep(0.5)
                remaining = current_sim.pop_events(since_index=cursor)
                for ev in remaining:
                    yield f"data: {json.dumps(ev)}\n\n"
                yield f"data: {json.dumps({'type':'stream_end','ts':0,'data':{}})}\n\n"
                return

            time.sleep(0.15)

    return Response(event_generator(), mimetype="text/event-stream",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    os.makedirs(os.path.join(os.path.dirname(__file__), "..", "logs"), exist_ok=True)
    print("🏥  ER Scheduling System running at http://localhost:5000")
    app.run(debug=False, port=5000, threaded=True)
