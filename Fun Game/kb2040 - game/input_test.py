import time
import board
import analogio

BUTTON_PIN = board.A1
LADDER_PIN = board.A0
PULLUP = 10_000
LEFT_BUTTON_RATIO = 0.420
RIGHT_BUTTON_RATIO = 0.612
STATUS_INTERVAL = 2.0
WARN_MARGIN = 0.05

LADDER = (
    ("LEFT LIMIT", 0),
    ("column 1 pads", 1_000),
    ("column 2 pads", 3_300),
    ("column 3 pads", 6_800),
    ("RIGHT LIMIT", 33_000),
)


def resistance(ratio):
    return PULLUP * ratio / (1 - ratio)


left_r, right_r = resistance(LEFT_BUTTON_RATIO), resistance(RIGHT_BUTTON_RATIO)
both_r = left_r * right_r / (left_r + right_r)
BUTTON_ZONES = (
    ("LEFT button", LEFT_BUTTON_RATIO),
    ("RIGHT button", RIGHT_BUTTON_RATIO),
    ("BOTH buttons", both_r / (both_r + PULLUP)),
    ("no button", 1.0),
)
POSITION_ZONES = tuple((name, r / (r + PULLUP)) for name, r in LADDER) + (("no switch", 1.0),)

buttons = analogio.AnalogIn(BUTTON_PIN)
ladder = analogio.AnalogIn(LADDER_PIN)


def read(pin):
    return sum(pin.value for _ in range(8)) / (8 * 65535)


def decode(ratio, zones):
    name, expected = min(zones, key=lambda z: abs(z[1] - ratio))
    return name, expected


def report(label, ratio, zones):
    name, expected = decode(ratio, zones)
    error = abs(ratio - expected)
    flag = "  <-- off by {:.3f}, check wiring/resistor".format(error) if error > WARN_MARGIN else ""
    print("{:<8} {:<14} ratio {:.3f} (expected {:.3f}){}".format(label, name, ratio, expected, flag))
    return name


print("=== Button and limit switch test ===")
print("Buttons on A1, expected ratios:")
for name, r in BUTTON_ZONES:
    print("  {:<14} {:.3f}".format(name, r))
print("Limits and pads on A0, expected ratios:")
for name, r in POSITION_ZONES:
    print("  {:<14} {:.3f}".format(name, r))
print()
print("Press each button, both buttons, then each limit switch. Bridge each pad pair with the carriage wire.")
print()

last_button = None
last_position = None
last_status = 0.0

while True:
    b_ratio = read(buttons)
    p_ratio = read(ladder)
    b_name, _ = decode(b_ratio, BUTTON_ZONES)
    p_name, _ = decode(p_ratio, POSITION_ZONES)

    if b_name != last_button:
        report("A1:", b_ratio, BUTTON_ZONES)
        last_button = b_name
    if p_name != last_position:
        report("A0:", p_ratio, POSITION_ZONES)
        last_position = p_name

    now = time.monotonic()
    if now - last_status >= STATUS_INTERVAL:
        print("   status: A1 {:.3f} ({})   A0 {:.3f} ({})".format(b_ratio, b_name, p_ratio, p_name))
        last_status = now
    time.sleep(0.02)
