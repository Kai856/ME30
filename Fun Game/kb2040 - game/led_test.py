import time
import board
import digitalio

# LED matrix wiring check. Nothing is multiplexed here: each step holds one
# fixed pattern so you can see exactly which LEDs light. Compare what you see
# with what the console says should be lit.

ROW_PINS = (board.D2, board.D3, board.D4, board.D5, board.D6, board.D7, board.D8, board.D9)
COLUMN_PINS = (board.D10, board.MOSI, board.MISO)
STEP_SECONDS = 3.0
LED_SECONDS = 0.4


def output(pin):
    io = digitalio.DigitalInOut(pin)
    io.direction = digitalio.Direction.OUTPUT
    io.value = False
    return io


rows = [output(p) for p in ROW_PINS]
cols = [output(p) for p in COLUMN_PINS]


def set_pins(lit_rows, on_cols):
    for c, pin in enumerate(cols):
        pin.value = False
    for r, pin in enumerate(rows):
        pin.value = r in lit_rows
    for c, pin in enumerate(cols):
        pin.value = c in on_cols


def step(text, lit_rows, on_cols, seconds=STEP_SECONDS):
    if text:
        print(text)
    set_pins(lit_rows, on_cols)
    time.sleep(seconds)
    set_pins((), ())
    time.sleep(0.3)


ALL_ROWS = range(len(rows))

while True:
    print()
    print("=== LED matrix test ===")
    step("1. All rows ON, every column transistor OFF. Expect: NOTHING lit.\n"
         "   Any LED lit here has a cathode path to GND that skips its transistor.",
         ALL_ROWS, ())
    for c in range(len(cols)):
        step("2. Column {} transistor ON, all rows ON. Expect: ONLY column {} lit, all 8 LEDs.".format(c + 1, c + 1),
             ALL_ROWS, (c,))
    for r in ALL_ROWS:
        step("3. Row {} ON, all columns ON. Expect: ONLY row {} lit, across all 3 columns.".format(r + 1, r + 1),
             (r,), range(len(cols)), seconds=1.0)
    print("4. One LED at a time, column by column, bottom row first.")
    for c in range(len(cols)):
        for r in ALL_ROWS:
            print("   column {} row {}".format(c + 1, r + 1))
            step("", (r,), (c,), seconds=LED_SECONDS)
    print("Done. Repeating in 5 s (Ctrl-C to stop).")
    time.sleep(5)
