# Final - Robot (ME30 Project 5)

A robot that drives along the gantry rail carrying a payload, controlled from a web page over Wi-Fi.

```
Final - Robot/
├── circuit/
│   ├── circuit_diagram.png / .pdf    full Pi + L298N + motors schematic
│   └── make_circuit_diagram.py       regenerates it (reads pins from pi/robot_server.py)
└── pi/                               copy this folder to the Pi
    ├── robot_server.py               web server + motor control
    ├── motor_test.py                 wiring check, no web page
    └── robot.service                 optional: start at boot
```

## 1. Wiring

See [circuit/circuit_diagram.png](circuit/circuit_diagram.png). Wire with the motor battery switched off and the Pi unplugged.

| L298N | Pi physical pin | BCM GPIO | Purpose |
|---|---|---|---|
| ENA | 32 | GPIO12 | drive speed (PWM) |
| IN1 | 16 | GPIO23 | drive direction |
| IN2 | 18 | GPIO24 | drive direction |
| IN3 | 36 | GPIO16 | lift direction |
| IN4 | 37 | GPIO26 | lift direction |
| ENB | 33 | GPIO13 | lift speed (PWM) |
| GND (screw terminal) | 34 (GND) | — | **common ground, required** |

- **OUT1 / OUT2 → M1 drive motor**, **OUT3 / OUT4 → M2 lift motor** (Stage 2).
- **+12V terminal** ← battery + (through a switch). **GND terminal** ← battery − *and* Pi pin 34.
- **Pull the ENA and ENB jumpers off** (otherwise speed is stuck at 100 %). **Leave the 5V-EN jumper on.**
- **L298N +5V terminal: leave it empty.** Never connect it to the Pi.
- The Pi is powered only by its USB power bank.
- Pins 8 and 10 (UART) stay free for the KB2040 load cell board in Stage 2.

## 2. Find the Pi's IP (it's on the serial cable now)

In the serial terminal, log in and run:

```bash
hostname -I        # first number is the IP, e.g. 10.5.12.34
hostname           # name for the alternative http://<name>.local address
```

The laptop and the Pi must be on the same Wi-Fi network. If `hostname -I` prints nothing, the Pi isn't on Wi-Fi yet. Run `sudo raspi-config` → System Options → Wireless LAN.

## 3. Copy the code to the Pi

From the laptop (PowerShell), with `<user>` = your Pi login and `<ip>` from step 2:

```powershell
scp -r "Final - Robot/pi" <user>@<ip>:~/robot
```

(No network yet? Paste the files in over serial with `nano ~/robot/robot_server.py` instead.)

## 4. Test the wiring (robot propped up, wheels off the rail)

```bash
cd ~/robot
python3 motor_test.py drive     # forward 1.5 s, then reverse 1.5 s
python3 motor_test.py lift
```

## 5. Drive from the web page

```bash
python3 robot_server.py
```

It prints the address, e.g. `http://10.5.12.34:8000`. Open that on the laptop or a phone.

- **Hold** Forward / Back (or ← → / A D) to drive. Releasing stops it.
- ↑ ↓ / W S run the lift. **Space**, **Esc** or the red button stop everything at once.
- The speed slider sets the max speed. Starts and stops ramp over 0.4 s so the payload doesn't swing.
- **Watchdog:** if the page loses contact with the Pi for 0.6 s (Wi-Fi drops, tab closed, laptop sleeps), the motors stop on their own. Switching windows or tabs also stops them.
- If "Forward" goes backwards, set `DRIVE_INVERT = True` at the top of `robot_server.py` (or swap the two M1 wires).

To try it on a laptop without a Pi: `pip install gpiozero`, then `python robot_server.py --mock`.

## 6. Run at boot (for battery-only operation)

```bash
sed -i "s/USERNAME/$(whoami)/g" ~/robot/robot.service
sudo cp ~/robot/robot.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now robot
systemctl status robot        # should say "active (running)"
journalctl -u robot -f        # live log
```

After that, plug in the power bank, wait ~30 s, and open `http://<ip>:8000`. To stop the service and run it by hand again: `sudo systemctl disable --now robot`.

## Troubleshooting

| Symptom | Check |
|---|---|
| Page loads, motor doesn't move | Common GND wire; ENA/ENB jumpers removed; battery switch on; L298N power LED on |
| Motor only runs at full speed | ENA jumper still on |
| Motor hums but won't turn | Speed slider too low (DC motors need ~30-40 % to start) |
| Page says NO CONNECTION | Pi IP changed (`hostname -I`), different Wi-Fi network, server not running |
| `Address already in use` | Server already running (e.g. the boot service): `sudo systemctl stop robot` |
| Pi reboots when motors start | Pi and motors must have separate supplies, joined only by GND |
