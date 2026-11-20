# code.py for the OLED kb2040
# Author: William Goldman & Claude Opus 5.5

import math
import random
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
#
# Messages from the game board are "STATE,score,lives\n" where STATE is
# PLAY, WIN, OVER or HOME.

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

FRAME_INTERVAL = 0.05  # animation frame time (about 20 frames per second)
MAX_PARTICLES = 120

# Win: fireworks bursting behind the text.
BURST_PARTICLES = 14
BURST_GAP = (0.25, 0.6)  # seconds between bursts (random in this range)
WIN_GRAVITY = 30

# Lose: an invader drops onto the ground and explodes, then the text appears
# while debris drifts down.
DROP_TIME = 1.2
FLASH_TIME = 0.12
REVEAL_DELAY = 0.7
EXPLOSION_PARTICLES = 50
LOSE_GRAVITY = 70
ASH_CHANCE = 0.35  # chance per frame of a new falling speck after the reveal
SPRITE_SCALE = 3
INVADER = (
    "...XXXXX...",
    ".XXXXXXXXX.",
    "XX..XXX..XX",
    "XXXXXXXXXXX",
    "..XXX.XXX..",
    ".XX.....XX.",
    "XX.......XX",
)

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


def make_label(y):
    text = label.Label(terminalio.FONT, text="", color=0xFFFFFF, background_color=0x000000, scale=2)
    text.anchor_point = (0.5, 0.5)
    text.anchored_position = (WIDTH // 2, y)
    return text


class Screen:
    """Two centered lines of large text over an effects layer for animations."""

    def __init__(self, display):
        palette = displayio.Palette(2)
        palette[0] = 0x000000
        palette[1] = 0xFFFFFF
        self.fx = displayio.Bitmap(WIDTH, HEIGHT, 2)

        sprite_bitmap = displayio.Bitmap(len(INVADER[0]), len(INVADER), 2)
        for y, row in enumerate(INVADER):
            for x, ch in enumerate(row):
                sprite_bitmap[x, y] = 1 if ch == "X" else 0
        sprite_palette = displayio.Palette(2)
        sprite_palette[0] = 0x000000
        sprite_palette[1] = 0xFFFFFF
        sprite_palette.make_transparent(0)
        self.sprite_w = len(INVADER[0]) * SPRITE_SCALE
        self.sprite_h = len(INVADER) * SPRITE_SCALE
        self.sprite = displayio.Group(scale=SPRITE_SCALE, x=(WIDTH - self.sprite_w) // 2)
        self.sprite.append(displayio.TileGrid(sprite_bitmap, pixel_shader=sprite_palette))

        self.top = make_label(16)
        self.bottom = make_label(48)
        root = displayio.Group()
        root.append(displayio.TileGrid(self.fx, pixel_shader=palette))
        root.append(self.sprite)
        root.append(self.top)
        root.append(self.bottom)
        display.root_group = root

        self.lines = (None, None)
        self.mode = None
        self.set_mode("static", time.monotonic())

    def show(self, top, bottom):
        if (top, bottom) == self.lines:
            return
        self.top.text = top
        self.bottom.text = bottom
        self.lines = (top, bottom)

    def _text_visible(self, visible):
        self.top.hidden = not visible
        self.bottom.hidden = not visible

    def set_mode(self, mode, now):
        if mode == self.mode:
            return
        self.mode = mode
        self.start = now
        self.last_tick = now
        self.next_frame = now
        self.next_burst = now
        self.particles = []
        self.exploded = False
        self.flash_until = 0.0
        self.fx.fill(0)
        self.sprite.hidden = True
        # The lose animation reveals its text after the explosion.
        self._text_visible(mode != "lose")

    def tick(self, now):
        if self.mode == "static" or now < self.next_frame:
            return
        self.next_frame = now + FRAME_INTERVAL
        dt = min(now - self.last_tick, 0.1)
        self.last_tick = now
        t = now - self.start
        if self.mode == "win":
            self._win(t, dt)
        elif self.mode == "lose":
            self._lose(t, dt)

    def _burst(self, x, y, count, speed_range, life_range, gravity, upward=0.0):
        for i in range(count):
            if len(self.particles) >= MAX_PARTICLES:
                return
            angle = 2 * math.pi * i / count + random.uniform(-0.2, 0.2)
            speed = random.uniform(*speed_range)
            self.particles.append([
                x, y,
                math.cos(angle) * speed,
                math.sin(angle) * speed - upward,
                random.uniform(*life_range),
                gravity,
            ])

    def _draw_particles(self, dt):
        self.fx.fill(0)
        alive = []
        for p in self.particles:
            p[0] += p[2] * dt
            p[1] += p[3] * dt
            p[3] += p[5] * dt
            p[4] -= dt
            x, y = int(p[0]), int(p[1])
            if p[4] <= 0 or y >= HEIGHT or x < 0 or x >= WIDTH:
                continue
            alive.append(p)
            if y >= 0:
                self.fx[x, y] = 1
        self.particles = alive

    def _win(self, t, dt):
        if t >= self.next_burst:
            self.next_burst = t + random.uniform(*BURST_GAP)
            x = random.randint(12, WIDTH - 12)
            y = random.randint(8, HEIGHT - 16)
            self._burst(x, y, BURST_PARTICLES, (18, 38), (0.6, 1.1), WIN_GRAVITY)
        self._draw_particles(dt)

    def _lose(self, t, dt):
        ground = HEIGHT - self.sprite_h
        if t < DROP_TIME:
            self.sprite.hidden = False
            fall = (t / DROP_TIME) ** 2  # speeds up as it falls
            self.sprite.y = int(-self.sprite_h + (ground + self.sprite_h) * fall)
            return
        if not self.exploded:
            self.exploded = True
            self.sprite.hidden = True
            self._burst(WIDTH // 2, HEIGHT - self.sprite_h // 2, EXPLOSION_PARTICLES,
                        (25, 70), (0.8, 1.6), LOSE_GRAVITY, upward=35)
            self.flash_until = t + FLASH_TIME
        if t < self.flash_until:
            self.fx.fill(1)
            return
        if t >= DROP_TIME + REVEAL_DELAY:
            self._text_visible(True)
            if random.random() < ASH_CHANCE and len(self.particles) < MAX_PARTICLES:
                self.particles.append([random.randint(0, WIDTH - 1), 0, 0, random.uniform(8, 16), 6.0, 0])
        self._draw_particles(dt)


def render(state, score, lives):
    """Return (top line, bottom line, animation mode) for a game status."""
    if state == "PLAY":
        return "SCORE {}".format(score), "LIVES {}".format(lives), "static"
    if state == "WIN":
        return "YOU WIN!", "SCORE {}".format(score), "win"
    if state == "OVER":
        return "GAME OVER", "SCORE {}".format(score), "lose"
    if state == "HOME":
        return "HOMING", "WAIT", "static"
    return "SPACE", "INVADERS", "static"


screen = Screen(make_display())
uart = busio.UART(tx=None, rx=UART_RX_PIN, baudrate=UART_BAUD, timeout=0)
screen.show("SPACE", "INVADERS")
log("display: ready, showing the title until the game board sends a message")

buffer = b""
last_message = None
last_rx = None
link_lost = False

while True:
    now = time.monotonic()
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
            last_rx = now
            if link_lost:
                log("display: link restored")
                link_lost = False
            message = (state, score, lives)
            if message != last_message:
                top, bottom, mode = render(state, score, lives)
                screen.set_mode(mode, now)
                screen.show(top, bottom)
                log("display: {} score={} lives={}".format(state, score, lives))
                last_message = message
        if len(buffer) > 128:
            buffer = b""
    if last_rx is not None and not link_lost and now - last_rx > LINK_TIMEOUT:
        screen.set_mode("static", now)
        screen.show("NO LINK", "TX?")
        last_message = None
        link_lost = True
        log("display: no message for {:.0f}s".format(LINK_TIMEOUT))
    screen.tick(now)
    time.sleep(0.005)
