import time
import board
import busio
import displayio
import terminalio
import i2cdisplaybus
from adafruit_display_text import label

# Display board: 1.3" 128x64 I2C OLED (GME12864-77) showing the game status
# received over UART from the game board.
#
# Wiring (OLED -> KB2040 #2):
#   GND -> GND
#   VCC -> 3V   (NOT 5V: the module's I2C pull-ups go to VCC, and the
#                RP2040 pins are not 5 V tolerant)
#   SDA -> D2   (GPIO2, I2C1 SDA)
#   SCK -> D3   (GPIO3, I2C1 SCL)
# (The KB2040's own SDA/SCL pins only reach the STEMMA QT connector, so this
# uses D2/D3 instead. D4/D5 would also work: GPIO4/5 are I2C0 SDA/SCL.)
# Game link: game board A2 (TX) -> this board's RX (D1), plus shared GND.
#
# Libraries needed in CIRCUITPY/lib (CircuitPython 10.x bundle):
#   adafruit_displayio_sh1106.mpy  (or adafruit_displayio_ssd1306.mpy)
#   adafruit_display_text/

# Most 1.3" GME12864-77 modules use the SH1106. If the picture is scrambled or
# has a stripe of noise along one edge, try "SSD1306" (and COLSTART = 0).
CONTROLLER = "SH1106"
# SH1106 has 132 columns of memory for a 128-pixel panel; most 1.3" modules need
# a 2-column offset. If the picture is shifted 2 pixels, set this to 0.
COLSTART = 2
WIDTH = 128
HEIGHT = 64
I2C_SDA_PIN = board.D2
I2C_SCL_PIN = board.D3
I2C_FREQUENCY = 400_000
ROTATION = 0  # 180 flips the picture if the module is mounted upside down

UART_RX_PIN = board.RX
UART_BAUD = 115_200
LINK_TIMEOUT = 6.0
WAIT_ANIMATION_INTERVAL = 0.5

DEBUG = True


def log(*args):
    if DEBUG:
        print("[{:8.2f}]".format(time.monotonic()), *args)


def find_oled(i2c):
    while not i2c.try_lock():
        pass
    try:
        found = i2c.scan()
    finally:
        i2c.unlock()
    log("display: I2C devices found:", [hex(a) for a in found])
    for address in (0x3C, 0x3D):
        if address in found:
            return address
    raise RuntimeError("No OLED at 0x3C/0x3D: check VCC=3V, GND, SDA->D2, SCK->D3")


def make_display():
    displayio.release_displays()
    i2c = busio.I2C(I2C_SCL_PIN, I2C_SDA_PIN, frequency=I2C_FREQUENCY)
    address = find_oled(i2c)
    bus = i2cdisplaybus.I2CDisplayBus(i2c, device_address=address)
    if CONTROLLER == "SH1106":
        import adafruit_displayio_sh1106 as driver

        display = driver.SH1106(bus, width=WIDTH, height=HEIGHT, colstart=COLSTART, rotation=ROTATION)
    else:
        import adafruit_displayio_ssd1306 as driver

        display = driver.SSD1306(bus, width=WIDTH, height=HEIGHT, rotation=ROTATION)
    log("display: {} OLED at {}".format(CONTROLLER, hex(address)))
    return display


class Screen:
    """Two centered lines of large text: a heading and a value."""

    def __init__(self, display):
        group = displayio.Group()
        self.top = label.Label(terminalio.FONT, text="", color=0xFFFFFF, scale=2)
        self.top.anchor_point = (0.5, 0.5)
        self.top.anchored_position = (WIDTH // 2, 16)
        self.bottom = label.Label(terminalio.FONT, text="", color=0xFFFFFF, scale=2)
        self.bottom.anchor_point = (0.5, 0.5)
        self.bottom.anchored_position = (WIDTH // 2, 48)
        group.append(self.top)
        group.append(self.bottom)
        display.root_group = group
        self.lines = (None, None)

    def show(self, top, bottom):
        if (top, bottom) == self.lines:
            return
        self.top.text = top
        self.bottom.text = bottom
        self.lines = (top, bottom)


def render(state, score, lives):
    if state == "PLAY":
        return "SCORE {}".format(score), "LIVES {}".format(lives)
    if state == "OVER":
        return "GAME OVER", str(score)
    if state == "HOME":
        return "HOMING", "WAIT"
    return "FU GAM", ""


screen = Screen(make_display())
uart = busio.UART(tx=None, rx=UART_RX_PIN, baudrate=UART_BAUD, timeout=0)
screen.show("WAITING", ".")
log("display: ready, showing WAITING until the game board sends a message")

buffer = b""
last_message = None
last_rx = None
link_lost = False
wait_dots = 1
next_wait_frame = time.monotonic() + WAIT_ANIMATION_INTERVAL

while True:
    data = uart.read(64)
    if data:
        buffer += data
        while b"\n" in buffer:
            raw, buffer = buffer.split(b"\n", 1)
            try:
                state, score, lives = raw.decode().strip().split(",")
                score, lives = int(score), int(lives)
            except ValueError:
                log("display: ignored bad message", raw)
                continue
            last_rx = time.monotonic()
            if link_lost:
                log("display: link restored")
                link_lost = False
            message = (state, score, lives)
            if message != last_message:
                screen.show(*render(state, score, lives))
                log("display: {} score={} lives={}".format(state, score, lives))
                last_message = message
        if len(buffer) > 128:
            buffer = b""
    if last_rx is None and time.monotonic() >= next_wait_frame:
        wait_dots = wait_dots % 3 + 1
        screen.show("WAITING", "." * wait_dots)
        next_wait_frame = time.monotonic() + WAIT_ANIMATION_INTERVAL
    if last_rx is not None and not link_lost and time.monotonic() - last_rx > LINK_TIMEOUT:
        screen.show("NO LINK", "TX?")
        last_message = None
        link_lost = True
        log("display: no message for {:.0f}s".format(LINK_TIMEOUT))
    time.sleep(0.01)
