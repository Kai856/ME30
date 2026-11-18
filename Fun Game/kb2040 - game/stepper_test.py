import time
import board
import pwmio

STEPPER_PINS = (board.D0, board.D1, getattr(board, "SCK", None) or board.CLK, board.A3)
PIN_NAMES = ("D0 -> IN1", "D1 -> IN2", "CLK -> IN3", "A3 -> IN4")
MOTOR_POWER = 0.5
# Full steps, both coils on: the same drive code.py uses. Speeds are full steps/s.
SEQUENCE = ((1, 1), (-1, 1), (-1, -1), (1, -1))
SPEED_STAGES = ((25, 50), (60, 100), (100, 200), (150, 300), (200, 300), (250, 300))

pins = [pwmio.PWMOut(p, frequency=20_000, duty_cycle=0) for p in STEPPER_PINS]
duty = int(MOTOR_POWER * 65535)


def apply(a, b):
    pins[0].duty_cycle = duty if a > 0 else 0
    pins[1].duty_cycle = duty if a < 0 else 0
    pins[2].duty_cycle = duty if b > 0 else 0
    pins[3].duty_cycle = duty if b < 0 else 0


def release():
    for p in pins:
        p.duty_cycle = 0


print("=== Stepper test (MOTOR_POWER = {}) ===".format(MOTOR_POWER))
print("Detach the string first, and stick a tape flag on the shaft so small moves are visible.")
time.sleep(3)

print()
print("Step 1: one coil at a time, 2 s each.")
print("The flag should click to 4 positions, always moving the SAME way around.")
print("If it jumps back and forth instead, the coil pairs or IN pins are mixed up.")
for label, a, b in (("coil A +", 1, 0), ("coil B +", 0, 1), ("coil A -", -1, 0), ("coil B -", 0, -1)):
    apply(a, b)
    print("  {}  (active pins: {})".format(label, ", ".join(
        n for n, d in zip(PIN_NAMES, (a > 0, a < 0, b > 0, b < 0)) if d)))
    time.sleep(2)
release()
time.sleep(1)

print()
print("Step 2: spinning at increasing speeds (full steps per second, 200 = 1 turn).")
print("Note the first speed where it stops turning smoothly and just buzzes.")
phase = 0
for rate, steps in SPEED_STAGES:
    for direction, name in ((1, "forward"), (-1, "back")):
        print("  {:>3} steps/s {} ({} steps)".format(rate, name, steps))
        interval_ns = 1_000_000_000 // rate
        next_t = time.monotonic_ns()
        for _ in range(steps):
            phase = (phase + direction) % len(SEQUENCE)
            apply(*SEQUENCE[phase])
            next_t += interval_ns
            while time.monotonic_ns() < next_t:
                pass
        release()
        time.sleep(0.5)

print()
print("Done. Fails at step 1 = wiring. Set STEP_RATE in code.py comfortably below the first")
print("speed that buzzed (about 70-80% of it), or raise MOTOR_POWER carefully.")
while True:
    time.sleep(1)
