#!/usr/bin/env python3
"""
ME30 Project 5 - rail robot web control.  Runs on the Raspberry Pi.

Serves a web page (http://<pi-ip>:8000) with hold-to-drive buttons for the
drive motor (M1) and the lift motor (M2), wired through an L298N.

    python3 robot_server.py              # on the Pi, real motors
    python3 robot_server.py --port 8080  # different port
    python  robot_server.py --mock       # on a laptop, fake GPIO (pip install gpiozero)

Safety features
  * Watchdog: the page re-sends the command every 150 ms while a button is
    held. If nothing arrives for WATCHDOG_S (Wi-Fi drop, tab closed, laptop
    asleep), that motor stops immediately.
  * Ramp: speed changes are smoothed over RAMP_S so a hanging payload does not
    swing. STOP and the watchdog skip the ramp and cut power at once.
  * Motors are switched off on Ctrl-C / systemd stop.

Wiring: see ../circuit/circuit_diagram.png.  Pin numbers below are BCM GPIO
numbers, NOT physical header pin numbers.
"""

import argparse
import json
import signal
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

# --------------------------------------------------------------------------
# Settings
# --------------------------------------------------------------------------
# M1 - drive motor (L298N channel A: ENA, IN1, IN2 -> OUT1, OUT2)
DRIVE_ENA = 12   # physical pin 32, hardware-PWM capable
DRIVE_IN1 = 23   # physical pin 16
DRIVE_IN2 = 24   # physical pin 18
# M2 - lift motor (L298N channel B: ENB, IN3, IN4 -> OUT3, OUT4)
LIFT_ENB = 13    # physical pin 33, hardware-PWM capable
LIFT_IN3 = 16    # physical pin 36
LIFT_IN4 = 26    # physical pin 37

DRIVE_INVERT = False   # set True if "Forward" drives the robot backwards
LIFT_INVERT = False    # set True if "Up" lowers the payload

PWM_FREQ_HZ = 1000     # PWM frequency on ENA / ENB
WATCHDOG_S = 0.6       # stop a motor if no command for this long
RAMP_S = 0.4           # seconds to ramp 0 -> 100 % (0 = no ramp)
CONTROL_HZ = 50        # control loop rate
DEFAULT_PORT = 8000
HEARTBEAT_MS = 150     # how often the page repeats a held command


# --------------------------------------------------------------------------
# Motor control
# --------------------------------------------------------------------------
class Motor:
    """One L298N channel.  value in [-1, 1]: sign = direction, size = duty."""

    def __init__(self, name, en_pin, in_a_pin, in_b_pin, invert=False):
        from gpiozero import DigitalOutputDevice, PWMOutputDevice

        self.name = name
        self.invert = invert
        self.en = PWMOutputDevice(en_pin, frequency=PWM_FREQ_HZ, initial_value=0)
        self.in_a = DigitalOutputDevice(in_a_pin, initial_value=False)
        self.in_b = DigitalOutputDevice(in_b_pin, initial_value=False)
        self.target = 0.0     # what the web page asked for
        self.current = 0.0    # ramped value actually being output
        self.last_cmd = 0.0   # time.monotonic() of last command
        self.sid = None       # page session id + sequence number of the newest
        self.seq = -1         # command, so late (out-of-order) requests are dropped
        self._applied = None
        self._dir = 0

    def apply(self, value):
        """Drive the pins for a signed speed.  Only touches GPIO on change."""
        if value == self._applied:
            return
        v = -value if self.invert else value
        direction = (v > 0) - (v < 0)
        if direction != self._dir:
            self.en.value = 0                  # never flip direction under power
            if direction > 0:                  # IN_A=1, IN_B=0 -> forward
                self.in_b.off()
                self.in_a.on()
            elif direction < 0:                # IN_A=0, IN_B=1 -> reverse
                self.in_a.off()
                self.in_b.on()
            else:                              # both low + EN low -> coast
                self.in_a.off()
                self.in_b.off()
            self._dir = direction
        self.en.value = abs(v)
        self._applied = value

    def close(self):
        try:
            self.apply(0.0)
        finally:
            for dev in (self.en, self.in_a, self.in_b):
                dev.close()


class Robot:
    def __init__(self):
        self.lock = threading.Lock()
        self.motors = {
            "drive": Motor("drive", DRIVE_ENA, DRIVE_IN1, DRIVE_IN2, DRIVE_INVERT),
            "lift": Motor("lift", LIFT_ENB, LIFT_IN3, LIFT_IN4, LIFT_INVERT),
        }
        self.watchdog_trips = 0
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, daemon=True)

    def start(self):
        self._thread.start()

    @staticmethod
    def _is_newest(m, sid, seq):
        """Wi-Fi can deliver requests out of order.  Accept a command only if it
        is newer than the last one from the same page (or from a new page)."""
        if sid is None or seq is None:
            return True                      # e.g. plain curl testing
        if sid == m.sid and seq <= m.seq:
            return False
        m.sid, m.seq = sid, seq
        return True

    def command(self, name, value, sid=None, seq=None):
        value = max(-1.0, min(1.0, value))
        with self.lock:
            m = self.motors[name]
            if self._is_newest(m, sid, seq):
                m.target = value
                m.last_cmd = time.monotonic()

    def stop_all(self, sid=None, seq=None):
        """Emergency stop: no ramp.  Also makes older in-flight commands stale."""
        with self.lock:
            for m in self.motors.values():
                self._is_newest(m, sid, seq)
                m.target = m.current = 0.0
                m.apply(0.0)

    def status(self):
        with self.lock:
            s = {name: {"target": round(m.target * 100), "output": round(m.current * 100)}
                 for name, m in self.motors.items()}
            s["watchdog_trips"] = self.watchdog_trips
            return s

    def _loop(self):
        period = 1.0 / CONTROL_HZ
        last = time.monotonic()
        while not self._stop.is_set():
            now = time.monotonic()
            # step from real elapsed time, so ramp speed doesn't depend on loop timing
            step = (now - last) / RAMP_S if RAMP_S > 0 else 2.0
            last = now
            with self.lock:
                for m in self.motors.values():
                    if m.target != 0 and now - m.last_cmd > WATCHDOG_S:
                        print(f"[watchdog] no command for {WATCHDOG_S}s - stopping {m.name}")
                        m.target = m.current = 0.0
                        self.watchdog_trips += 1
                    diff = m.target - m.current
                    m.current = m.target if abs(diff) <= step else m.current + step * (1 if diff > 0 else -1)
                    m.apply(m.current)
            self._stop.wait(period)

    def shutdown(self):
        self._stop.set()
        if self._thread.is_alive():
            self._thread.join(timeout=1)
        with self.lock:
            for m in self.motors.values():
                m.close()


# --------------------------------------------------------------------------
# Web page
# --------------------------------------------------------------------------
PAGE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, user-scalable=no">
<title>Rail Robot</title>
<style>
  * { box-sizing: border-box; }
  body { margin: 0; font-family: system-ui, sans-serif; background: #15181d; color: #e8e8e8;
         user-select: none; -webkit-user-select: none; touch-action: manipulation; }
  main { max-width: 720px; margin: 0 auto; padding: 16px; }
  h1 { font-size: 1.3rem; margin: 0 0 4px; }
  #conn { font-weight: 600; }
  .ok { color: #5ad47a; } .bad { color: #ff5c5c; }
  section { background: #20252c; border-radius: 12px; padding: 14px; margin-top: 14px; }
  h2 { font-size: 1rem; margin: 0 0 10px; color: #aab4c0; }
  .row { display: flex; gap: 12px; }
  button.hold { flex: 1; height: 110px; font-size: 1.4rem; font-weight: 700; border: 0;
                border-radius: 12px; background: #3a4a5e; color: #fff; touch-action: none; }
  button.hold.active { background: #2f8f4e; }
  #stop { width: 100%; height: 80px; margin-top: 14px; font-size: 1.6rem; font-weight: 800;
          border: 0; border-radius: 12px; background: #c62828; color: #fff; }
  label { display: flex; align-items: center; gap: 10px; margin-top: 12px; }
  input[type=range] { flex: 1; }
  .meter { height: 10px; background: #333a44; border-radius: 5px; margin-top: 10px; position: relative; }
  .meter > div { position: absolute; top: 0; bottom: 0; left: 50%; background: #4fa3ff; border-radius: 5px; }
  .hint { color: #8a94a0; font-size: .85rem; margin-top: 10px; }
</style>
</head>
<body>
<main>
  <h1>Rail Robot</h1>
  <div>Link: <span id="conn" class="bad">connecting...</span> &middot; watchdog trips: <span id="trips">0</span></div>

  <section>
    <h2>DRIVE (M1) &mdash; output <span id="driveOut">0</span>%</h2>
    <div class="row">
      <button class="hold" data-motor="drive" data-dir="-1">&#9664; Back</button>
      <button class="hold" data-motor="drive" data-dir="1">Forward &#9654;</button>
    </div>
    <div class="meter"><div id="driveBar"></div></div>
    <label>Speed <input id="driveSpeed" type="range" min="10" max="100" value="60"> <span id="driveSpeedVal">60</span>%</label>
  </section>

  <section>
    <h2>LIFT (M2) &mdash; output <span id="liftOut">0</span>%</h2>
    <div class="row">
      <button class="hold" data-motor="lift" data-dir="1">&#9650; Up</button>
      <button class="hold" data-motor="lift" data-dir="-1">&#9660; Down</button>
    </div>
    <div class="meter"><div id="liftBar"></div></div>
    <label>Speed <input id="liftSpeed" type="range" min="10" max="100" value="50"> <span id="liftSpeedVal">50</span>%</label>
  </section>

  <button id="stop">STOP</button>
  <p class="hint">Hold a button (or key) to move; release to stop.<br>
     Keys: &larr;/&rarr; or A/D drive &middot; &uarr;/&darr; or W/S lift &middot; Space / Esc = STOP.<br>
     The robot stops by itself if this page loses contact for __WATCHDOG_MS__ ms.</p>
</main>
<script>
const HEARTBEAT_MS = __HEARTBEAT_MS__;
const held = { drive: 0, lift: 0 };
const timers = {};
const $ = id => document.getElementById(id);

function setConn(ok, text) {
  $("conn").textContent = text;
  $("conn").className = ok ? "ok" : "bad";
}

function showStatus(s) {
  for (const m of ["drive", "lift"]) {
    const out = s[m].output;
    $(m + "Out").textContent = out;
    const bar = $(m + "Bar");
    bar.style.width = Math.abs(out) / 2 + "%";
    bar.style.left = out >= 0 ? "50%" : (50 - Math.abs(out) / 2) + "%";
  }
  $("trips").textContent = s.watchdog_trips;
}

// Session id + sequence number let the Pi ignore requests that arrive late.
const SID = Math.random().toString(36).slice(2, 10);
let seq = 0;

function post(url) {
  url += (url.includes("?") ? "&" : "?") + `sid=${SID}&seq=${++seq}`;
  return fetch(url, { method: "POST", cache: "no-store" })
    .then(r => { if (!r.ok) throw new Error(r.status); return r.json(); })
    .then(showStatus)
    .catch(() => setConn(false, "NO CONNECTION"));
}

function send(motor) {
  const pct = held[motor] * Number($(motor + "Speed").value);
  post(`/api/${motor}?v=${pct}`);
}

function setHeld(motor, dir) {
  if (held[motor] === dir) return;
  held[motor] = dir;
  clearInterval(timers[motor]);
  send(motor);
  if (dir !== 0) timers[motor] = setInterval(() => send(motor), HEARTBEAT_MS);
  document.querySelectorAll(`button.hold[data-motor="${motor}"]`).forEach(b =>
    b.classList.toggle("active", Number(b.dataset.dir) === dir));
}

function release(motor, dir) {
  if (held[motor] === dir) setHeld(motor, 0);
}

function stopAll() {
  for (const m of ["drive", "lift"]) {
    clearInterval(timers[m]);
    held[m] = 0;
  }
  document.querySelectorAll("button.hold").forEach(b => b.classList.remove("active"));
  post("/api/stop");
}

// ---- touch / mouse ----
document.querySelectorAll("button.hold").forEach(b => {
  const motor = b.dataset.motor, dir = Number(b.dataset.dir);
  b.addEventListener("pointerdown", e => { b.setPointerCapture(e.pointerId); setHeld(motor, dir); });
  for (const ev of ["pointerup", "pointercancel", "lostpointercapture"])
    b.addEventListener(ev, () => release(motor, dir));
  b.addEventListener("contextmenu", e => e.preventDefault());
});
$("stop").addEventListener("click", stopAll);
for (const m of ["drive", "lift"])
  $(m + "Speed").addEventListener("input", e => { $(m + "SpeedVal").textContent = e.target.value; });

// ---- keyboard ----
const KEYS = {
  ArrowRight: ["drive", 1], d: ["drive", 1], ArrowLeft: ["drive", -1], a: ["drive", -1],
  ArrowUp: ["lift", 1], w: ["lift", 1], ArrowDown: ["lift", -1], s: ["lift", -1],
};
document.addEventListener("keydown", e => {
  if (e.key === " " || e.key === "Escape") { e.preventDefault(); stopAll(); return; }
  const k = KEYS[e.key.length === 1 ? e.key.toLowerCase() : e.key];
  if (!k) return;
  e.preventDefault();
  if (!e.repeat) setHeld(k[0], k[1]);
});
document.addEventListener("keyup", e => {
  const k = KEYS[e.key.length === 1 ? e.key.toLowerCase() : e.key];
  if (k) release(k[0], k[1]);
});

// Losing focus means we will never see the key-up / pointer-up: stop.
window.addEventListener("blur", stopAll);
document.addEventListener("visibilitychange", () => { if (document.hidden) stopAll(); });

// ---- status poll ----
setInterval(() => {
  const t0 = performance.now();
  fetch("/api/status", { cache: "no-store" })
    .then(r => r.json())
    .then(s => { showStatus(s); setConn(true, `connected (${Math.round(performance.now() - t0)} ms)`); })
    .catch(() => setConn(false, "NO CONNECTION"));
}, 400);
</script>
</body>
</html>
"""
PAGE_BYTES = (
    PAGE.replace("__HEARTBEAT_MS__", str(HEARTBEAT_MS))
    .replace("__WATCHDOG_MS__", str(int(WATCHDOG_S * 1000)))
    .encode("utf-8")
)


# --------------------------------------------------------------------------
# HTTP server
# --------------------------------------------------------------------------
class Handler(BaseHTTPRequestHandler):
    robot = None  # set in main()

    def _send(self, code, body, ctype):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj).encode(), "application/json")

    def do_GET(self):
        path = urlparse(self.path).path
        if path in ("/", "/index.html"):
            self._send(200, PAGE_BYTES, "text/html; charset=utf-8")
        elif path == "/api/status":
            self._json(self.robot.status())
        else:
            self._json({"error": "not found"}, 404)

    def do_POST(self):
        url = urlparse(self.path)
        length = int(self.headers.get("Content-Length") or 0)
        if length:
            self.rfile.read(length)
        q = parse_qs(url.query)
        sid = q.get("sid", [None])[0]
        try:
            seq = int(q["seq"][0]) if "seq" in q else None
        except ValueError:
            seq = None
        if url.path == "/api/stop":
            self.robot.stop_all(sid, seq)
            self._json(self.robot.status())
        elif url.path in ("/api/drive", "/api/lift"):
            try:
                pct = float(q["v"][0])
                if pct != pct:  # NaN
                    raise ValueError
            except (KeyError, IndexError, ValueError):
                self._json({"error": "need ?v=-100..100"}, 400)
                return
            self.robot.command(url.path.rsplit("/", 1)[1], pct / 100.0, sid, seq)
            self._json(self.robot.status())
        else:
            self._json({"error": "not found"}, 404)

    def log_message(self, fmt, *args):
        pass  # heartbeats would flood the console


def local_ip():
    """IP of the interface used for outgoing traffic (no packets are sent)."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"


def main():
    ap = argparse.ArgumentParser(description="Rail robot web control")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    ap.add_argument("--mock", action="store_true", help="fake GPIO for testing on a laptop")
    args = ap.parse_args()

    if args.mock:
        from gpiozero import Device
        from gpiozero.pins.mock import MockFactory, MockPWMPin
        Device.pin_factory = MockFactory(pin_class=MockPWMPin)
        print("MOCK mode: no real GPIO is used")

    robot = Robot()
    Handler.robot = robot
    robot.start()

    def on_sigterm(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, on_sigterm)

    try:
        server = ThreadingHTTPServer(("0.0.0.0", args.port), Handler)
        server.daemon_threads = True
        print(f"Robot control page:  http://{local_ip()}:{args.port}   "
              f"(or http://{socket.gethostname()}.local:{args.port})")
        print("Ctrl-C to quit.")
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        print("\nStopping motors.")
        robot.shutdown()


if __name__ == "__main__":
    main()
