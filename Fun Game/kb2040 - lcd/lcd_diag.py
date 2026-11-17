import time
import board
import digitalio

SIGNALS = (
    ("RS", board.D2, "D2", 4),
    ("E", board.D3, "D3", 6),
    ("DB4", board.D4, "D4", 11),
    ("DB5", board.D5, "D5", 12),
    ("DB6", board.D6, "D6", 13),
    ("DB7", board.D7, "D7", 14),
)
PIN_HOLD_SECONDS = 6
SLOW = 0.002


def output(pin):
    io = digitalio.DigitalInOut(pin)
    io.direction = digitalio.Direction.OUTPUT
    io.value = False
    return io


pins = {name: output(pin) for name, pin, _, _ in SIGNALS}

print("=== Step 1: pin-by-pin voltage check ===")
print("Put the multimeter's black probe on GND and the red probe on the LCD pin named below.")
print("Only that LCD pin should read about 3.3 V; every other signal pin should read about 0 V.")
for name, _, kb_pin, lcd_pin in SIGNALS:
    for p in pins.values():
        p.value = False
    pins[name].value = True
    print("  {:<4} HIGH  (KB2040 {}) -> measure LCD pin {}".format(name, kb_pin, lcd_pin))
    time.sleep(PIN_HOLD_SECONDS)
for p in pins.values():
    p.value = False
print("Step 1 done. If a reading was missing or appeared on the wrong LCD pin, fix that wire first.")
print()

rs, e = pins["RS"], pins["E"]
data = [pins["DB4"], pins["DB5"], pins["DB6"], pins["DB7"]]


def write4(nibble):
    for i, pin in enumerate(data):
        pin.value = bool(nibble >> i & 1)
    time.sleep(SLOW)
    e.value = True
    time.sleep(SLOW)
    e.value = False
    time.sleep(SLOW)


def send(value, is_data):
    rs.value = is_data
    write4(value >> 4)
    write4(value & 0x0F)


print("=== Step 2: slow initialization and known text ===")
time.sleep(0.1)
rs.value = False
for _ in range(3):
    write4(0x3)
    time.sleep(0.01)
write4(0x2)
time.sleep(0.01)
for cmd in (0x28, 0x0C, 0x06, 0x01):
    send(cmd, False)
    time.sleep(0.01)

for row, text in ((0, "ABCDEFGH"), (1, "01234567")):
    send(0x80 | (0x40 if row else 0x00), False)
    for ch in text:
        send(ord(ch), True)
print("The LCD should now show:")
print("  ABCDEFGH")
print("  01234567")
print("Correct text here but jumbled text in the game code = a timing problem.")
print("Still jumbled here = a wiring problem; write down exactly what it shows.")

while True:
    time.sleep(1)
