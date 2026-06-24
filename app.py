#!/usr/bin/env python3
"""PMS7003 serial reader, CSV logger, and local-network web dashboard."""

import argparse
import csv
import glob
import json
import logging
import math
import random
import signal
import struct
import threading
import time
from collections import deque
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse


LOG = logging.getLogger("pms7003")
CSV_FIELDS = [
    "timestamp",
    "unix_time",
    "room",
    "pm1_0_cf1",
    "pm2_5_cf1",
    "pm10_cf1",
    "pm1_0",
    "pm2_5",
    "pm10",
    "particles_0_3",
    "particles_0_5",
    "particles_1_0",
    "particles_2_5",
    "particles_5_0",
    "particles_10_0",
    "sensor_firmware",
    "sensor_error",
]
AVERAGE_FIELDS = [
    "pm1_0_cf1",
    "pm2_5_cf1",
    "pm10_cf1",
    "pm1_0",
    "pm2_5",
    "pm10",
    "particles_0_3",
    "particles_0_5",
    "particles_1_0",
    "particles_2_5",
    "particles_5_0",
    "particles_10_0",
]


class PMSFrameParser:
    """Incrementally parses and checksum-validates 32-byte Plantower frames."""

    HEADER = b"\x42\x4d"

    def __init__(self):
        self.buffer = bytearray()
        self.bad_checksums = 0

    def feed(self, data):
        self.buffer.extend(data)
        readings = []
        while True:
            header_at = self.buffer.find(self.HEADER)
            if header_at < 0:
                if self.buffer[-1:] == self.HEADER[:1]:
                    self.buffer[:] = self.buffer[-1:]
                else:
                    self.buffer.clear()
                break
            if header_at:
                del self.buffer[:header_at]
            if len(self.buffer) < 4:
                break
            frame_length = struct.unpack(">H", self.buffer[2:4])[0]
            if frame_length != 28:
                del self.buffer[0]
                continue
            total_length = frame_length + 4
            if len(self.buffer) < total_length:
                break
            frame = bytes(self.buffer[:total_length])
            del self.buffer[:total_length]
            expected = struct.unpack(">H", frame[-2:])[0]
            actual = sum(frame[:-2]) & 0xFFFF
            if actual != expected:
                self.bad_checksums += 1
                continue
            readings.append(self.decode(frame))
        return readings

    @staticmethod
    def decode(frame):
        values = struct.unpack(">12H", frame[4:28])
        return {
            # Factory/standard-particle calibration values (CF=1).
            "pm1_0_cf1": values[0],
            "pm2_5_cf1": values[1],
            "pm10_cf1": values[2],
            # Atmospheric-environment values are intended for normal air readings.
            "pm1_0": values[3],
            "pm2_5": values[4],
            "pm10": values[5],
            # Particle counts are reported per 0.1 litre of air.
            "particles_0_3": values[6],
            "particles_0_5": values[7],
            "particles_1_0": values[8],
            "particles_2_5": values[9],
            "particles_5_0": values[10],
            "particles_10_0": values[11],
            "sensor_firmware": frame[28],
            "sensor_error": frame[29],
        }


class SensorState:
    def __init__(self, data_dir):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.config_path = self.data_dir / "config.json"
        self.lock = threading.RLock()
        self.readings = deque(maxlen=7200)
        self.latest = None
        self.room = self._load_room()
        self.connected = False
        self.serial_port = None
        self.last_error = None
        self.frames_received = 0
        self.bad_checksums = 0
        self.started_at = time.time()
        self._csv_day = None
        self._csv_file = None
        self._csv_writer = None

    def _load_room(self):
        try:
            value = json.loads(self.config_path.read_text(encoding="utf-8"))
            return str(value.get("room", "Unlabelled room"))[:80]
        except (OSError, ValueError, TypeError):
            return "Unlabelled room"

    def set_room(self, room):
        room = " ".join(str(room).split())
        if not room or len(room) > 80:
            raise ValueError("Room name must contain 1 to 80 characters")
        with self.lock:
            self.room = room
            temporary = self.config_path.with_suffix(".tmp")
            temporary.write_text(json.dumps({"room": room}, indent=2), encoding="utf-8")
            temporary.replace(self.config_path)
        return room

    def set_connection(self, connected, port=None, error=None):
        with self.lock:
            self.connected = connected
            if port is not None:
                self.serial_port = port
            self.last_error = error

    def record(self, sensor_values):
        now = datetime.now().astimezone()
        with self.lock:
            reading = {
                "timestamp": now.isoformat(timespec="seconds"),
                "unix_time": round(now.timestamp(), 3),
                "room": self.room,
            }
            reading.update(sensor_values)
            self.latest = reading
            self.readings.append(reading)
            self.frames_received += 1
            self._write_csv(reading, now.date().isoformat())

    def _write_csv(self, reading, day):
        if day != self._csv_day:
            self._close_csv()
            # The suffix avoids mixing the expanded schema with files made by v1.
            path = self.data_dir / ("pms7003-" + day + "-all-values.csv")
            is_new = not path.exists() or path.stat().st_size == 0
            self._csv_file = path.open("a", newline="", encoding="utf-8")
            self._csv_writer = csv.DictWriter(self._csv_file, fieldnames=CSV_FIELDS)
            if is_new:
                self._csv_writer.writeheader()
            self._csv_day = day
        self._csv_writer.writerow({field: reading.get(field, "") for field in CSV_FIELDS})
        self._csv_file.flush()

    def _close_csv(self):
        if self._csv_file:
            self._csv_file.close()
        self._csv_file = None
        self._csv_writer = None
        self._csv_day = None

    def close(self):
        with self.lock:
            self._close_csv()

    def snapshot(self, limit=300, average_seconds=300):
        with self.lock:
            items = list(self.readings)[-limit:]
            cutoff = time.time() - average_seconds
            window = [item for item in self.readings if item["unix_time"] >= cutoff]
            averages = {}
            for key in AVERAGE_FIELDS:
                averages[key] = round(sum(item[key] for item in window) / len(window), 1) if window else None
            return {
                "connected": self.connected,
                "serial_port": self.serial_port,
                "last_error": self.last_error,
                "room": self.room,
                "latest": dict(self.latest) if self.latest else None,
                "averages": averages,
                "average_window_seconds": average_seconds,
                "average_sample_count": len(window),
                "frames_received": self.frames_received,
                "bad_checksums": self.bad_checksums,
                "uptime_seconds": round(time.time() - self.started_at),
                "readings": items,
            }

    def today_csv(self):
        path = self.data_dir / (
            "pms7003-" + datetime.now().astimezone().date().isoformat() + "-all-values.csv"
        )
        with self.lock:
            if self._csv_file:
                self._csv_file.flush()
            return path


def candidate_ports(requested):
    if requested != "auto":
        return [requested]
    patterns = [
        "/dev/serial/by-id/*",
        "/dev/ttyUSB*",
        "/dev/ttyACM*",
        "/dev/serial0",
        "/dev/ttyAMA*",
    ]
    found = []
    for pattern in patterns:
        for port in sorted(glob.glob(pattern)):
            if port not in found:
                found.append(port)
    return found


def serial_worker(state, requested_port, stop_event):
    try:
        import serial
    except ImportError:
        state.set_connection(False, error="Python package 'pyserial' is not installed")
        LOG.error("Install pyserial with: sudo apt install python3-serial")
        return

    while not stop_event.is_set():
        ports = candidate_ports(requested_port)
        if not ports:
            state.set_connection(False, error="No USB serial device found")
            stop_event.wait(2)
            continue
        opened = False
        for port in ports:
            if stop_event.is_set():
                return
            try:
                LOG.info("Opening PMS7003 on %s", port)
                with serial.Serial(port, baudrate=9600, bytesize=8, parity="N", stopbits=1, timeout=1) as connection:
                    opened = True
                    parser = PMSFrameParser()
                    state.set_connection(True, port=port, error=None)
                    while not stop_event.is_set():
                        data = connection.read(128)
                        if not data:
                            continue
                        parsed_readings = parser.feed(data)
                        with state.lock:
                            state.bad_checksums = parser.bad_checksums
                        for reading in parsed_readings:
                            state.record(reading)
                state.set_connection(False, port=port, error="Serial connection closed")
            except Exception as exc:  # Hardware/driver errors differ across platforms.
                state.set_connection(False, port=port, error=str(exc))
                LOG.warning("Could not read %s: %s", port, exc)
            if opened:
                break
        stop_event.wait(2)


def fake_sensor_worker(state, stop_event):
    """Produces changing readings for installation and dashboard testing."""
    state.set_connection(True, port="simulated", error=None)
    started = time.time()
    while not stop_event.wait(1):
        elapsed = time.time() - started
        pm25 = max(0, round(7 + 4 * math.sin(elapsed / 17) + random.uniform(-1.2, 1.2)))
        state.record(
            {
                "pm1_0_cf1": max(0, round(pm25 * 0.6)),
                "pm2_5_cf1": max(0, round(pm25 * 1.08)),
                "pm10_cf1": max(pm25, round(pm25 * 1.48)),
                "pm1_0": max(0, round(pm25 * 0.55)),
                "pm2_5": pm25,
                "pm10": max(pm25, round(pm25 * 1.35 + random.uniform(0, 2))),
                "particles_0_3": max(0, round(450 + pm25 * 35 + random.uniform(-30, 30))),
                "particles_0_5": max(0, round(180 + pm25 * 15 + random.uniform(-15, 15))),
                "particles_1_0": max(0, round(45 + pm25 * 4)),
                "particles_2_5": max(0, round(9 + pm25 * 0.8)),
                "particles_5_0": max(0, round(pm25 * 0.15)),
                "particles_10_0": max(0, round(pm25 * 0.05)),
                "sensor_firmware": 151,
                "sensor_error": 0,
            }
        )


class DashboardServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, handler, state, static_dir):
        super().__init__(address, handler)
        self.state = state
        self.static_dir = Path(static_dir)


class DashboardHandler(BaseHTTPRequestHandler):
    server_version = "PMS7003Dashboard/1.3"

    def send_json(self, value, status=200):
        body = json.dumps(value, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def send_static(self, path, content_type):
        try:
            body = path.read_bytes()
        except OSError:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/":
            return self.send_static(self.server.static_dir / "index.html", "text/html; charset=utf-8")
        if parsed.path == "/static/styles.css":
            return self.send_static(self.server.static_dir / "styles.css", "text/css; charset=utf-8")
        if parsed.path == "/static/app.js":
            return self.send_static(self.server.static_dir / "app.js", "application/javascript; charset=utf-8")
        if parsed.path == "/static/pm_levels.png":
            return self.send_static(self.server.static_dir / "pm_levels.png", "image/png")
        if parsed.path == "/api/status":
            query = parse_qs(parsed.query)
            try:
                limit = min(3600, max(1, int(query.get("limit", [300])[0])))
            except (ValueError, TypeError):
                limit = 300
            try:
                average_seconds = min(7200, max(10, int(query.get("average_seconds", [300])[0])))
            except (ValueError, TypeError):
                average_seconds = 300
            return self.send_json(self.server.state.snapshot(limit, average_seconds))
        if parsed.path == "/api/today.csv":
            path = self.server.state.today_csv()
            if not path.exists():
                body = (",".join(CSV_FIELDS) + "\n").encode("utf-8")
            else:
                body = path.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/csv; charset=utf-8")
            self.send_header("Content-Disposition", 'attachment; filename="%s"' % path.name)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_error(404)

    def do_POST(self):
        if urlparse(self.path).path != "/api/room":
            self.send_error(404)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length > 4096:
                raise ValueError("Request is too large")
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            room = self.server.state.set_room(payload.get("room", ""))
            self.send_json({"ok": True, "room": room})
        except (ValueError, TypeError, json.JSONDecodeError) as exc:
            self.send_json({"ok": False, "error": str(exc)}, status=400)

    def log_message(self, format_string, *args):
        LOG.debug("%s - %s", self.client_address[0], format_string % args)


def build_argument_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", default="auto", help="Serial port, or 'auto' (default)")
    parser.add_argument("--host", default="0.0.0.0", help="Web listen address")
    parser.add_argument("--web-port", type=int, default=8000, help="Dashboard TCP port")
    parser.add_argument("--data-dir", default=str(Path.home() / "pms7003-data"), help="CSV/config directory")
    parser.add_argument("--fake-sensor", action="store_true", help="Generate test readings without hardware")
    parser.add_argument("--verbose", action="store_true")
    return parser


def main():
    args = build_argument_parser().parse_args()
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s",
    )
    state = SensorState(args.data_dir)
    stop_event = threading.Event()
    worker_target = fake_sensor_worker if args.fake_sensor else serial_worker
    worker_args = (state, stop_event) if args.fake_sensor else (state, args.port, stop_event)
    worker = threading.Thread(target=worker_target, args=worker_args, name="sensor-reader", daemon=True)
    worker.start()

    static_dir = Path(__file__).resolve().parent / "static"
    server = DashboardServer((args.host, args.web_port), DashboardHandler, state, static_dir)

    def request_stop(_signum=None, _frame=None):
        stop_event.set()
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGINT, request_stop)
    signal.signal(signal.SIGTERM, request_stop)
    LOG.info("Dashboard listening on http://%s:%d", args.host, args.web_port)
    try:
        server.serve_forever(poll_interval=0.5)
    finally:
        stop_event.set()
        server.server_close()
        worker.join(timeout=3)
        state.close()
        LOG.info("Stopped")


if __name__ == "__main__":
    main()
