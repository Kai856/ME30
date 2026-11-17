import time
import board
import busio
import digitalio

RS_PIN = board.D2
E_PIN = board.D3
DATA_PINS = (board.D4, board.D5, board.D6, board.D7)
UART_RX_PIN = board.RX
UART_BAUD = 115_200
LINK_TIMEOUT = 6.0
WAIT_ANIMATION_INTERVAL = 0.5
COLS = 8
POWER_UP_DELAY = 0.5
SIGNAL_DELAY = 0.0001

DEBUG = True


def log(*args):
    if DEBUG:
        print("[{:8.2f}]".format(time.monotonic()), *args)


def output(pin):
    io = digitalio.DigitalInOut(pin)
    io.direction = digitalio.Direction.OUTPUT
    io.value = False
    return io


class ParallelLCD:
    def __init__(self):
        self.rs = output(RS_PIN)
        self.e = output(E_PIN)
        self.data = [output(p) for p in DATA_PINS]
        self.lines = [None, None]
        time.sleep(POWER_UP_DELAY)
        for _ in range(3):
            self._write4(0x3)
            time.sleep(0.005)
        self._write4(0x2)
        time.sleep(0.005)
        for cmd in (0x28, 0x0C, 0x06):
            self.command(cmd)
            time.sleep(0.001)
        self.clear()

    def _write4(self, nibble):
        for i, pin in enumerate(self.data):
            pin.value = bool(nibble >> i & 1)
        time.sleep(SIGNAL_DELAY)
        self.e.value = True
        time.sleep(SIGNAL_DELAY)
        self.e.value = False
        time.sleep(SIGNAL_DELAY)

    def _send(self, value, is_data):
        self.rs.value = is_data
        self._write4(value >> 4)
        self._write4(value & 0x0F)

    def command(self, value):
        self._send(value, False)

    def clear(self):
        self.command(0x01)
        time.sleep(0.005)
        self.lines = [None, None]

    def show(self, line0, line1):
        for row, text in enumerate((line0, line1)):
            text = text[:COLS]
            text = text + " " * (COLS - len(text))
            if text == self.lines[row]:
                continue
            self.command(0x80 | (0x40 if row else 0x00))
            for ch in text:
                self._send(ord(ch), True)
            self.lines[row] = text


def render(state, score, lives):
    if state == "PLAY":
        return "SCORE{:>3}".format(score), "LIVES{:>3}".format(lives)
    if state == "OVER":
        return "GAMEOVER", "SCORE{:>3}".format(score)
    if state == "HOME":
        return "HOMING..", "WAIT"
    return "FU GAM", ""


lcd = ParallelLCD()
uart = busio.UART(tx=None, rx=UART_RX_PIN, baudrate=UART_BAUD, timeout=0)
lcd.show("WAITING", ".")
log("display: LCD initialized, showing WAITING until the game board sends a message")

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
                lcd.show(*render(state, score, lives))
                log("display: {} score={} lives={}".format(state, score, lives))
                last_message = message
        if len(buffer) > 128:
            buffer = b""
    if last_rx is None and time.monotonic() >= next_wait_frame:
        wait_dots = wait_dots % 3 + 1
        lcd.show("WAITING", "." * wait_dots)
        next_wait_frame = time.monotonic() + WAIT_ANIMATION_INTERVAL
    if last_rx is not None and not link_lost and time.monotonic() - last_rx > LINK_TIMEOUT:
        lcd.show("NO LINK", "CHECK TX")
        last_message = None
        link_lost = True
        log("display: no message for {:.0f}s".format(LINK_TIMEOUT))
    time.sleep(0.01)
