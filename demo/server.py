#!/usr/bin/env python3
"""Local demo dashboard for the two-slice Open5GS lab."""

import argparse
import csv
import json
import math
import re
import statistics
import subprocess
import threading
import uuid
from collections import deque
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import yaml


ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"
STATIC = Path(__file__).resolve().parent
DIAGRAM = ROOT / "docker/open5gs/misc/diagrams/network-slicing.png"
SERVICES = (
    "ue1", "ue2", "gnb", "amf", "smf1", "smf2", "upf1", "upf2",
    "pcf", "nssf", "nrf", "udm", "udr", "ausf", "bsf", "db", "test-server",
    "subscriber-init",
)
ARTIFACTS = (
    "summary.csv", "slice-000001-session.txt", "slice-000002-session.txt",
    "slice-000001-ping.txt", "slice-000002-ping.txt",
    "slice-000001-loaded-ping.txt", "slice-000002-loaded-ping.txt",
    "slice-000001-uplink.json", "slice-000001-downlink.json",
    "slice-000002-uplink.json", "slice-000002-downlink.json",
)
ANSI = re.compile(r"\x1b\[[0-9;]*m")
AMBR = re.compile(r"ambr: up\[(\d+)Kb/s\] down\[(\d+)Kb/s\]")
PING_TIME = re.compile(r"\btime=([0-9.]+)\s+ms")
PING_COUNTS = re.compile(r"(\d+) packets transmitted, (\d+) received")
TASK_LOCK = threading.Lock()
TASK = {"name": None, "running": False, "exit_code": None, "started": None, "lines": []}
CONSOLE_LOCK = threading.Lock()
CONSOLE_EVENTS = deque(maxlen=800)
CONSOLE_SEEN = set()
CONSOLE_SEEN_ORDER = deque()
CONSOLE_SEQUENCE = 0
CONSOLE_GENERATION = uuid.uuid4().hex
CONSOLE_STOP = threading.Event()
CONSOLE_RESTART = threading.Event()
CONSOLE_PROCESS = None


def command_output(args, timeout=12):
    try:
        process = subprocess.run(args, cwd=ROOT, text=True, capture_output=True, timeout=timeout)
        return process.returncode, ANSI.sub("", process.stdout + process.stderr)
    except (OSError, subprocess.TimeoutExpired) as error:
        return 1, str(error)


def append_console(source, value, deduplicate=False):
    global CONSOLE_SEQUENCE
    line = ANSI.sub("", value.rstrip())[:2000]
    if source == "docker" and "|" in line:
        service, _, message = line.partition("|")
        line = f"{service.strip()} | {message.lstrip()}"
    if not line.strip():
        return
    with CONSOLE_LOCK:
        if deduplicate:
            if line in CONSOLE_SEEN:
                return
            CONSOLE_SEEN.add(line)
            CONSOLE_SEEN_ORDER.append(line)
            if len(CONSOLE_SEEN_ORDER) > 3000:
                CONSOLE_SEEN.remove(CONSOLE_SEEN_ORDER.popleft())
        CONSOLE_SEQUENCE += 1
        CONSOLE_EVENTS.append({"id": CONSOLE_SEQUENCE, "source": source,
                               "time": datetime.now(timezone.utc).isoformat(), "text": line})


def console_snapshot(after=0):
    with CONSOLE_LOCK:
        latest = CONSOLE_SEQUENCE
        oldest = CONSOLE_EVENTS[0]["id"] if CONSOLE_EVENTS else latest + 1
        truncated = after > 0 and after < oldest - 1
        events = list(CONSOLE_EVENTS) if truncated else [event for event in CONSOLE_EVENTS if event["id"] > after]
    return {"generation": CONSOLE_GENERATION, "latest": latest,
            "truncated": truncated, "events": events}


def collect_docker_logs():
    global CONSOLE_PROCESS
    while not CONSOLE_STOP.is_set():
        try:
            process = subprocess.Popen(
                ["docker", "compose", "logs", "--follow", "--no-color", "--timestamps", "--tail", "20"],
                cwd=ROOT, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, bufsize=1,
            )
            CONSOLE_PROCESS = process
            assert process.stdout is not None
            for line in process.stdout:
                append_console("docker", line, deduplicate=True)
                if CONSOLE_STOP.is_set():
                    break
            code = process.wait()
            CONSOLE_PROCESS = None
            if code and not CONSOLE_STOP.is_set() and not CONSOLE_RESTART.is_set():
                append_console("system", f"Docker log stream exited with status {code}")
            if CONSOLE_RESTART.is_set():
                CONSOLE_RESTART.clear()
                continue
        except OSError as error:
            append_console("system", f"Docker logs: {error}", deduplicate=True)
        CONSOLE_STOP.wait(3)


def runs():
    entries = []
    for path in RESULTS.glob("**/summary.csv"):
        try:
            with path.open(newline="") as source:
                rows = list(csv.DictReader(source))
            if len(rows) != 2 or {row["slice"] for row in rows} != {"000001", "000002"}:
                continue
            # An older partial summary must not appear as a completed run.
            for row in rows:
                for key in ("uplink_mbps", "downlink_mbps", "idle_ping_avg_ms", "loaded_ping_avg_ms"):
                    float(row[key])
            entries.append({"id": path.parent.relative_to(RESULTS).as_posix(),
                            "modified": path.stat().st_mtime})
        except (OSError, KeyError, ValueError):
            continue
    return sorted(entries, key=lambda item: item["modified"], reverse=True)


def sample_summary(slice_id, metric, values):
    ordered = sorted(values)
    return {
        "slice": slice_id, "metric": metric, "samples": len(ordered),
        "min": f"{ordered[0]:.3f}",
        "median": f"{statistics.median(ordered):.3f}",
        "mean": f"{statistics.mean(ordered):.3f}",
        "p95": f"{ordered[math.ceil(0.95 * len(ordered)) - 1]:.3f}",
        "max": f"{ordered[-1]:.3f}",
        "stdev": f"{statistics.stdev(ordered):.3f}" if len(ordered) > 1 else "0.000",
    }


def run_distribution(directory):
    spread = []
    for slice_id in ("000001", "000002"):
        for direction in ("uplink", "downlink"):
            path = directory / f"slice-{slice_id}-{direction}.json"
            try:
                report = json.loads(path.read_text())
                samples = [float(interval["sum"]["bits_per_second"]) / 1_000_000
                           for interval in report["intervals"]
                           if not interval["sum"].get("omitted", False)]
                if samples:
                    spread.append(sample_summary(slice_id, f"{direction}_mbps", samples))
            except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError):
                continue

        for phase, filename in (("idle", "ping.txt"), ("loaded", "loaded-ping.txt")):
            path = directory / f"slice-{slice_id}-{filename}"
            try:
                content = path.read_text()
                counts = PING_COUNTS.search(content)
                samples = [float(value) for value in PING_TIME.findall(content)]
                if counts and samples and len(samples) == int(counts.group(2)):
                    spread.append(sample_summary(slice_id, f"{phase}_rtt_ms", samples))
            except (OSError, ValueError):
                continue
    return spread


def record(run_id, known_runs):
    if run_id not in {item["id"] for item in known_runs}:
        raise ValueError("Unknown measurement run")
    directory = RESULTS / run_id
    with (directory / "summary.csv").open(newline="") as source:
        rows = list(csv.DictReader(source))
    sessions = {}
    for slice_id in ("000001", "000002"):
        path = directory / f"slice-{slice_id}-session.txt"
        content = path.read_text() if path.is_file() else ""
        match = AMBR.search(content)
        sessions[slice_id] = {
            "active": "PS-ACTIVE" in content,
            "ambr_up_mbps": int(match.group(1)) / 1000 if match else None,
            "ambr_down_mbps": int(match.group(2)) / 1000 if match else None,
        }
    distribution = directory.parent / "distribution.csv"
    if distribution.is_file():
        with distribution.open(newline="") as source:
            spread = list(csv.DictReader(source))
        scope = "experiment"
        run_count = len(list(directory.parent.glob("run-*/summary.csv")))
    else:
        spread = run_distribution(directory)
        scope = "run"
        run_count = 1
    return {"id": run_id, "rows": rows, "sessions": sessions,
            "distribution": spread, "distribution_scope": scope,
            "distribution_run_count": run_count,
            "files": [name for name in ARTIFACTS if (directory / name).is_file()]}


def service_status():
    code, output = command_output(["docker", "compose", "ps", "-a", "--format", "json"])
    if code:
        return {"error": output.strip() or "Docker is unavailable", "items": []}
    try:
        items = [json.loads(line) for line in output.splitlines() if line.strip()]
    except json.JSONDecodeError:
        return {"error": "Could not read Docker status", "items": []}
    return {"error": None, "items": [
        {"name": item.get("Service", ""), "state": item.get("State", "unknown"),
         "health": item.get("Health", "")} for item in items
    ]}


def policy_data():
    try:
        with (ROOT / "configs/network-slicing/pcf.yaml").open() as source:
            document = yaml.safe_load(source)
        slices = document["pcf"]["policy"][0]["slice"]
        return {str(item["sd"]).zfill(6): {
            "five_qi": item["session"][0]["qos"]["index"],
            "arp": item["session"][0]["qos"]["arp"]["priority_level"],
            "ambr_up": item["session"][0]["ambr"]["uplink"]["value"],
            "ambr_down": item["session"][0]["ambr"]["downlink"]["value"],
        } for item in slices}
    except (OSError, KeyError, IndexError, TypeError, ValueError, yaml.YAMLError):
        return {}


def task_snapshot():
    with TASK_LOCK:
        return {**TASK, "lines": TASK["lines"][-120:]}


def run_task(name, args, env=None):
    global TASK
    with TASK_LOCK:
        if TASK["running"]:
            return False
        TASK = {"name": name, "running": True, "exit_code": None,
                "started": datetime.now(timezone.utc).isoformat(), "lines": [f"{name}: started"]}
    append_console("action", f"{name}: started")

    def worker():
        import os
        try:
            process = subprocess.Popen(args, cwd=ROOT, env={**os.environ, **(env or {})},
                                       text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                       bufsize=1)
            assert process.stdout is not None
            for line in process.stdout:
                with TASK_LOCK:
                    TASK["lines"].append(ANSI.sub("", line.rstrip())[:600])
                    TASK["lines"] = TASK["lines"][-300:]
                append_console("action", line)
            code = process.wait()
        except OSError as error:
            code = 1
            with TASK_LOCK:
                TASK["lines"].append(str(error))
            append_console("action", str(error))
        with TASK_LOCK:
            TASK["exit_code"] = code
            TASK["running"] = False
        append_console("action", f"{name}: {'completed' if code == 0 else f'failed (exit {code})'}")
        if name in ("start", "stop", "reconnect"):
            CONSOLE_RESTART.set()
            if CONSOLE_PROCESS is not None:
                CONSOLE_PROCESS.terminate()

    threading.Thread(target=worker, daemon=True).start()
    return True


class Handler(BaseHTTPRequestHandler):
    def send_bytes(self, body, content_type, status=200, filename=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, value, status=200):
        self.send_bytes(json.dumps(value).encode(), "application/json; charset=utf-8", status)

    def do_GET(self):
        request = urlsplit(self.path)
        query = parse_qs(request.query)
        if request.path in ("/", "/style.css", "/app.js", "/diagram.png"):
            files = {"/": (STATIC / "index.html", "text/html; charset=utf-8"),
                     "/style.css": (STATIC / "style.css", "text/css; charset=utf-8"),
                     "/app.js": (STATIC / "app.js", "text/javascript; charset=utf-8"),
                     "/diagram.png": (DIAGRAM, "image/png")}
            path, content_type = files[request.path]
            if path.is_file():
                self.send_bytes(path.read_bytes(), content_type)
            else:
                self.send_json({"error": "Asset unavailable"}, 404)
            return
        if request.path == "/api/overview":
            known = runs()
            selected = query.get("run", [known[0]["id"] if known else None])[0]
            if selected and selected not in {item["id"] for item in known}:
                self.send_json({"error": "Unknown measurement run"}, 404)
                return
            self.send_json({"services": service_status(), "runs": known,
                            "record": record(selected, known) if selected else None,
                            "policy": policy_data(), "task": task_snapshot()})
            return
        if request.path == "/api/task":
            self.send_json(task_snapshot())
            return
        if request.path == "/api/console":
            try:
                after = int(query.get("after", ["0"])[0])
                if after < 0:
                    raise ValueError
            except ValueError:
                self.send_json({"error": "Invalid console cursor"}, 400)
                return
            self.send_json(console_snapshot(after))
            return
        if request.path == "/api/logs":
            service = query.get("service", ["ue1"])[0]
            if service not in SERVICES:
                self.send_json({"error": "Unknown service"}, 400)
                return
            code, output = command_output(["docker", "compose", "logs", "--no-color", "--tail", "100", service])
            self.send_json({"service": service, "text": output[-30000:], "error": code != 0})
            return
        if request.path == "/api/artifact":
            run_id = query.get("run", [""])[0]
            name = query.get("file", [""])[0]
            if name not in ARTIFACTS or run_id not in {item["id"] for item in runs()}:
                self.send_json({"error": "Unknown artifact"}, 404)
                return
            path = (RESULTS / run_id / name).resolve()
            if not path.is_relative_to(RESULTS.resolve()) or not path.is_file():
                self.send_json({"error": "Unknown artifact"}, 404)
                return
            content_type = "application/json" if name.endswith(".json") else "text/plain; charset=utf-8"
            if name.endswith(".csv"):
                content_type = "text/csv; charset=utf-8"
            self.send_bytes(path.read_bytes(), content_type, filename=name)
            return
        self.send_json({"error": "Not found"}, 404)

    def do_POST(self):
        if self.path != "/api/action" or self.headers.get("X-Demo-Action") != "1":
            self.send_json({"error": "Not found"}, 404)
            return
        origin = self.headers.get("Origin")
        if origin and origin != f"http://{self.headers.get('Host')}":
            self.send_json({"error": "Invalid origin"}, 403)
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if size < 1 or size > 2048:
                raise ValueError
            body = json.loads(self.rfile.read(size))
        except (ValueError, json.JSONDecodeError):
            self.send_json({"error": "Invalid request"}, 400)
            return
        action = body.get("action")
        commands = {
            "start": ["docker", "compose", "up", "-d", "--build"],
            "reconnect": ["bash", "docker/reconnect-slices.sh"],
            "check": ["bash", "docker/check-slices.sh"],
            "measure": ["bash", "docker/measure-slices.sh"],
            "stop": ["docker", "compose", "down"],
        }
        if action not in commands:
            self.send_json({"error": "Unknown action"}, 400)
            return
        env = None
        if action == "measure":
            try:
                duration = int(body.get("duration", 15))
                if not 5 <= duration <= 300:
                    raise ValueError
            except (TypeError, ValueError):
                self.send_json({"error": "Duration must be 5-300 seconds"}, 400)
                return
            env = {"IPERF_DURATION": str(duration)}
        if not run_task(action, commands[action], env):
            self.send_json({"error": "Another action is running"}, 409)
            return
        self.send_json({"task": task_snapshot()}, 202)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    threading.Thread(target=collect_docker_logs, daemon=True).start()
    print(f"Demo dashboard: http://127.0.0.1:{args.port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        CONSOLE_STOP.set()
        if CONSOLE_PROCESS is not None:
            CONSOLE_PROCESS.terminate()
        server.server_close()


if __name__ == "__main__":
    main()
