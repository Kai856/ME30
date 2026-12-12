#!/usr/bin/env python3
"""
Quick wiring check - no web page.  Run on the Pi with the wheels off the rail:

    python3 motor_test.py          # drive motor, then lift motor
    python3 motor_test.py drive    # only one motor

Each motor runs forward 1.5 s, pauses, then reverse 1.5 s at 50 %.
Uses the same pins as robot_server.py.
"""
import sys
import time

import robot_server as rs


def run(name, motor):
    print(f"{name}: FORWARD 50% ...")
    motor.apply(0.5)
    time.sleep(1.5)
    motor.apply(0.0)
    time.sleep(0.7)
    print(f"{name}: REVERSE 50% ...")
    motor.apply(-0.5)
    time.sleep(1.5)
    motor.apply(0.0)
    time.sleep(0.5)


def main():
    which = sys.argv[1:] or ["drive", "lift"]
    pins = {"drive": (rs.DRIVE_ENA, rs.DRIVE_IN1, rs.DRIVE_IN2, rs.DRIVE_INVERT),
            "lift": (rs.LIFT_ENB, rs.LIFT_IN3, rs.LIFT_IN4, rs.LIFT_INVERT)}
    motors = {n: rs.Motor(n, *pins[n][:3], invert=pins[n][3]) for n in which}
    try:
        for n, m in motors.items():
            run(n, m)
        print("Done. If a motor did not move: check common GND, ENA/ENB jumpers removed, SW1 on.")
    except KeyboardInterrupt:
        print("\nInterrupted.")
    finally:
        for m in motors.values():
            m.close()


if __name__ == "__main__":
    main()
