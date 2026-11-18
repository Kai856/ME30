import time
import board
import analogio

# Guided check of the A0 position ladder: one switch at a time, held for a few
# seconds, with the spread of readings reported for each.

PULLUP = 10_000
LADDER = (
    ("LEFT LIMIT", 0),
    ("column 1 pads", 3_300),
    ("column 2 pads", 6_800),
    ("column 3 pads", 20_000),
    ("RIGHT LIMIT", 33_000),
)
ZONE_TOLERANCE = 0.04  # keep in sync with code.py
HOLD_SECONDS = 3.0
SETTLE_SECONDS = 0.3
OPEN_THRESHOLD = 0.95
STEADY_SPREAD = 0.02

ladder = analogio.AnalogIn(board.A0)
EXPECTED = tuple((name, r / (r + PULLUP)) for name, r in LADDER)


def read():
    return sum(ladder.value for _ in range(8)) / (8 * 65535)


def resistance_text(ratio):
    if ratio >= 0.999:
        return "open"
    return "{:.1f}k".format(PULLUP * ratio / (1 - ratio) / 1000)


def wait_until_open():
    while read() < OPEN_THRESHOLD:
        time.sleep(0.02)


def wait_until_pressed():
    while read() >= OPEN_THRESHOLD:
        time.sleep(0.01)


def measure(name, expected):
    wait_until_open()
    print()
    print("Press and HOLD: {}  (expect ratio {:.3f}, {})".format(name, expected, resistance_text(expected)))
    wait_until_pressed()
    time.sleep(SETTLE_SECONDS)
    samples = []
    end = time.monotonic() + HOLD_SECONDS
    while time.monotonic() < end:
        samples.append(read())
        time.sleep(0.01)
    print("  got it, let go")
    samples.sort()
    n = len(samples)
    median, low, high = samples[n // 2], samples[0], samples[-1]
    good = sum(1 for s in samples if abs(s - expected) <= ZONE_TOLERANCE)
    opened = sum(1 for s in samples if s >= OPEN_THRESHOLD)
    print("  median {:.3f} ({})   range {:.3f}-{:.3f}   in tolerance {}%   dropped open {}%".format(
        median, resistance_text(median), low, high, 100 * good // n, 100 * opened // n))

    closest, closest_ratio = min(EXPECTED, key=lambda z: abs(z[1] - median))
    if abs(median - expected) <= ZONE_TOLERANCE and high - low <= STEADY_SPREAD:
        verdict = "OK"
    elif abs(median - expected) > ZONE_TOLERANCE and high - low <= STEADY_SPREAD:
        if closest != name and abs(median - closest_ratio) <= ZONE_TOLERANCE:
            verdict = "STEADY BUT WRONG: reads like the {} resistor; check which resistor this switch is wired to".format(closest)
        else:
            verdict = "STEADY BUT WRONG: about {} in this path instead of {}; check the resistor and its joints".format(
                resistance_text(median), resistance_text(expected))
    elif opened:
        verdict = "INTERMITTENT: contact keeps opening; improve the contact or the wiring"
    else:
        verdict = "UNSTEADY: value wanders; look for a loose or high-resistance joint in this path"
    print("  -> " + verdict)
    return name, expected, median, low, high, verdict


print("=== Position ladder test (A0) ===")
print("With nothing pressed A0 reads {:.3f} ({})".format(read(), resistance_text(read())))
print("Follow the prompts. Hold each switch or pad bridge steadily for {:.0f} s.".format(HOLD_SECONDS))

results = [measure(name, expected) for name, expected in EXPECTED]
wait_until_open()

print()
print("=== Summary ===")
print("{:<14} {:>8} {:>8} {:>8} {:>15}".format("switch", "expect", "median", "R", "range"))
for name, expected, median, low, high, verdict in results:
    print("{:<14} {:>8.3f} {:>8.3f} {:>8} {:>7.3f}-{:.3f}  {}".format(
        name, expected, median, resistance_text(median), low, high, verdict.split(":")[0]))

while True:
    time.sleep(1)
