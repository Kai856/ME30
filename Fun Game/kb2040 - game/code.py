# code.py for the main game logic kb2040
# Author: William Goldman

import time
import random
import board
import busio
import digitalio
import analogio
import pwmio

ROW_PINS = (board.D2, board.D3, board.D4, board.D5, board.D6, board.D7, board.D8, board.D9)
COLUMN_PINS = (board.D10, board.MOSI, board.MISO)
STEPPER_PINS = (board.D0, board.D1, getattr(board, "SCK", None) or board.CLK, board.A3)
UART_TX_PIN = board.A2
BUTTON_PIN = board.A1
LADDER_PIN = board.A0

ACTIVE_COLUMNS = 3

DEBUG = True
DEBUG_LADDER_STREAM = False
LADDER_STREAM_INTERVAL = 0.5
LOOP_RATE_INTERVAL = 5.0

MOTOR_POWER = 0.5
MOTOR_PWM_FREQUENCY = 20_000
REVERSE_MOTOR = False
# Constant speed in full steps per second (both coils on, 200 steps = 1 turn).
# 100 matches the ME 30 example's DELAY = 0.01; 200 matches DELAY = 0.005.
# The old half-step code at 120 moved at the same speed as 60 here.
# If the motor buzzes instead of turning, lower STEP_RATE (or raise MOTOR_POWER
# carefully). stepper_test.py shows the top speed your motor manages.
STEP_RATE = 200
HOME_STEP_RATE = 60
HOME_ON_BOOT = False
HOME_TIMEOUT = 30.0
IDLE_RELEASE = 0.25

UART_BAUD = 115_200
BUTTON_CONFIRM_READS = 3
ZONE_CONFIRM_READS = 2
STATUS_RESEND = 2.0

BUTTON_PULLUP = 10_000
LEFT_BUTTON_RATIO = 0.255
RIGHT_BUTTON_RATIO = 0.500

LEFT_LIMIT = "left"
RIGHT_LIMIT = "right"
LADDER_PULLUP = 10_000
LADDER = (
    (LEFT_LIMIT, 0),
    (0, 3_300),
    (1, 6_800),
    (2, 20_000),
    (RIGHT_LIMIT, 33_000),
)
# A ladder reading farther than this from every expected ratio is treated as a
# bad/bouncing contact and ignored (the last confirmed zone is kept). Must stay
# below half the smallest gap between expected ratios (checked at boot).
ZONE_TOLERANCE = 0.04
UNKNOWN = "unknown"

STARTING_LIVES = 3
WIN_SCORE = 10  # reaching this score ends the game as a win
SHOT_INTERVAL = 0.05
INVADER_START_INTERVAL = 1.4
INVADER_MIN_INTERVAL = 0.4
SPAWN_START_INTERVAL = 2.5
SPAWN_MIN_INTERVAL = 0.9
SPEEDUP_PER_HIT = 0.95
HIT_FLASH_TIME = 0.15
LIFE_LOST_FLASH_TIME = 0.6
INVADER_BLINK_HZ = 4
SCAN_DELAY = 0.001

ROWS = len(ROW_PINS)
COLS = len(COLUMN_PINS)
TOP = ROWS - 1
ALL_ROWS = frozenset(range(ROWS))
BLANK = [frozenset()] * COLS
ZONES = tuple((zone, r / (r + LADDER_PULLUP)) for zone, r in LADDER) + ((None, 1.0),)
def _button_resistance(ratio):
    return BUTTON_PULLUP * ratio / (1 - ratio)


_left_r = _button_resistance(LEFT_BUTTON_RATIO)
_right_r = _button_resistance(RIGHT_BUTTON_RATIO)
_both_r = _left_r * _right_r / (_left_r + _right_r)
BUTTON_ZONES = (
    (-1, LEFT_BUTTON_RATIO),
    (1, RIGHT_BUTTON_RATIO),
    (0, _both_r / (_both_r + BUTTON_PULLUP)),
    (None, 1.0),
)
DIRECTION_NAMES = {-1: "LEFT", 0: "STOP", 1: "RIGHT"}


def log(*args):
    if DEBUG:
        print("[{:8.2f}]".format(time.monotonic()), *args)


def zone_name(zone):
    if zone is None:
        return "none"
    if zone == UNKNOWN:
        return "between zones"
    if zone in (LEFT_LIMIT, RIGHT_LIMIT):
        return zone + " limit"
    return "column {}".format(zone + 1)


def output(pin):
    io = digitalio.DigitalInOut(pin)
    io.direction = digitalio.Direction.OUTPUT
    io.value = False
    return io


buttons = analogio.AnalogIn(BUTTON_PIN)
ladder = analogio.AnalogIn(LADDER_PIN)
uart = busio.UART(tx=UART_TX_PIN, rx=None, baudrate=UART_BAUD)


def read_buttons():
    ratio = sum(buttons.value for _ in range(4)) / (4 * 65535)
    state = min(BUTTON_ZONES, key=lambda z: abs(z[1] - ratio))[0]
    return state, ratio


class Debounced:
    def __init__(self, reader, confirm, initial):
        self.reader = reader
        self.confirm = confirm
        self.value = initial
        self.candidate = initial
        self.count = 0
        self.ratio = 0.0

    def update(self):
        raw, self.ratio = self.reader()
        if raw == UNKNOWN:
            # Untrustworthy reading: hold the confirmed value and restart confirmation.
            self.count = 0
            return self.value
        if raw == self.value:
            self.count = 0
            self.candidate = raw
            return self.value
        if raw == self.candidate:
            self.count += 1
        else:
            self.candidate = raw
            self.count = 1
        if self.count >= self.confirm:
            self.value = raw
            self.count = 0
        return self.value


def any_button():
    state, _ = read_buttons()
    return state is not None


def read_ladder():
    ratio = sum(ladder.value for _ in range(4)) / (4 * 65535)
    zone, expected = min(ZONES, key=lambda z: abs(z[1] - ratio))
    if abs(ratio - expected) > ZONE_TOLERANCE:
        return UNKNOWN, ratio
    return zone, ratio


def settle_ladder(attempts=50):
    for _ in range(attempts):
        zone, ratio = read_ladder()
        if zone != UNKNOWN:
            return zone, ratio
    return None, ratio


class Stepper:
    # Full steps with both coils energized (adafruit_motor's DOUBLE style).
    SEQUENCE = ((1, 1), (-1, 1), (-1, -1), (1, -1))

    def __init__(self):
        self.pins = [pwmio.PWMOut(p, frequency=MOTOR_PWM_FREQUENCY, duty_cycle=0) for p in STEPPER_PINS]
        self.duty = int(MOTOR_POWER * 65535)
        self.phase = 0
        self.position = 0
        self.direction = 0
        self.rate = STEP_RATE
        # Step timing uses integer nanoseconds: the float time.monotonic() loses
        # precision after the board has been powered for a while, which makes
        # steps uneven.
        self.interval_ns = 1_000_000_000 // STEP_RATE
        self.next_step_ns = 0
        self.stopped_at = None
        self.energized = False

    def _apply(self):
        a, b = self.SEQUENCE[self.phase]
        on = self.duty if self.energized else 0
        self.pins[0].duty_cycle = on if a > 0 else 0
        self.pins[1].duty_cycle = on if a < 0 else 0
        self.pins[2].duty_cycle = on if b > 0 else 0
        self.pins[3].duty_cycle = on if b < 0 else 0

    def _energize(self, on):
        if on == self.energized:
            return
        self.energized = on
        self._apply()
        log("motor: coils {}".format("ON" if on else "released"))

    def stop(self):
        self.direction = 0
        self.stopped_at = None
        self._energize(False)

    def set_direction(self, direction, now, rate=STEP_RATE):
        if direction == 0:
            if self.direction != 0:
                self.direction = 0
                self.stopped_at = now
            if self.energized and self.stopped_at is not None and now - self.stopped_at > IDLE_RELEASE:
                self._energize(False)
            return
        if direction != self.direction:
            self.direction = direction
            self.rate = rate
            self.interval_ns = 1_000_000_000 // rate
            self.next_step_ns = time.monotonic_ns()
            self.stopped_at = None
            self._energize(True)

    @property
    def moving(self):
        return self.direction != 0

    def wait_and_step(self, frame):
        while time.monotonic_ns() < self.next_step_ns:
            display.scan(frame)
        step = -self.direction if REVERSE_MOTOR else self.direction
        self.phase = (self.phase + step) % len(self.SEQUENCE)
        self._apply()
        self.position += self.direction
        # If the loop ran late, never fire make-up steps back to back: a burst of
        # steps faster than the rotor can follow is what makes a stepper stall
        # and buzz. Late steps just push the schedule back.
        self.next_step_ns = max(self.next_step_ns + self.interval_ns, time.monotonic_ns() + self.interval_ns // 2)


class Display:
    def __init__(self):
        self.rows = [output(p) for p in ROW_PINS]
        self.cols = [output(p) for p in COLUMN_PINS]
        self.current = 0

    def scan(self, frame):
        self.cols[self.current].value = False
        self.current = (self.current + 1) % ACTIVE_COLUMNS
        lit = frame[self.current]
        for i, row in enumerate(self.rows):
            row.value = i in lit
        self.cols[self.current].value = True

    def hold(self, frame, seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.scan(frame)
            time.sleep(SCAN_DELAY)


class StatusLink:
    def __init__(self):
        self.last = None
        self.sent_at = 0.0

    def send(self, state, score, lives, force=False):
        now = time.monotonic()
        current = (state, score, lives)
        if not force and current == self.last and now - self.sent_at < STATUS_RESEND:
            return
        uart.write("{},{},{}\n".format(state, score, lives).encode())
        if current != self.last:
            log("lcd: state={} score={} lives={}".format(state, score, lives))
        self.last = current
        self.sent_at = now


class Game:
    def __init__(self):
        self.reset()

    def reset(self):
        now = time.monotonic()
        self.invaders = [None] * COLS
        self.shots = [None] * COLS
        self.flash_until = [0.0] * COLS
        self.lives = STARTING_LIVES
        self.score = 0
        self.invader_interval = INVADER_START_INTERVAL
        self.spawn_interval = SPAWN_START_INTERVAL
        self.next_step = now + self.invader_interval
        self.next_spawn = now + 1.0
        self.next_shot = now
        log("game: new game, lives={}, active columns={}".format(self.lives, ACTIVE_COLUMNS))

    def fire(self, col):
        if self.shots[col] is None:
            self.shots[col] = 0
            log("fire: column {} (invader at row {})".format(col + 1, self.invaders[col]))
        else:
            log("fire: column {} ignored, shot already in flight".format(col + 1))

    def update(self, now):
        if now >= self.next_shot:
            self.next_shot = now + SHOT_INTERVAL
            for c in range(COLS):
                if self.shots[c] is not None:
                    self.shots[c] += 1
        if now >= self.next_step:
            self.next_step = now + self.invader_interval
            for c in range(COLS):
                if self.invaders[c] is not None:
                    self.invaders[c] -= 1
        if now >= self.next_spawn:
            self.next_spawn = now + self.spawn_interval
            open_columns = [c for c in range(ACTIVE_COLUMNS) if self.invaders[c] is None]
            if open_columns:
                c = random.choice(open_columns)
                self.invaders[c] = TOP
                log("spawn: invader in column {}".format(c + 1))
        for c in range(COLS):
            invader, shot = self.invaders[c], self.shots[c]
            if invader is not None and shot is not None and shot >= invader:
                self.invaders[c] = None
                self.shots[c] = None
                self.score += 1
                self.flash_until[c] = now + HIT_FLASH_TIME
                self.invader_interval = max(INVADER_MIN_INTERVAL, self.invader_interval * SPEEDUP_PER_HIT)
                self.spawn_interval = max(SPAWN_MIN_INTERVAL, self.spawn_interval * SPEEDUP_PER_HIT)
                log("hit: column {} at row {}, score={}".format(c + 1, invader, self.score))
            elif shot is not None and shot > TOP:
                # A miss just clears the shot; the score never goes down.
                self.shots[c] = None
                log("miss: column {}, score={}".format(c + 1, self.score))
            if self.invaders[c] is not None and self.invaders[c] < 0:
                self.invaders[c] = None
                self.lives -= 1
                log("landed: column {}, lives={}".format(c + 1, self.lives))
                for i in range(COLS):
                    self.flash_until[i] = now + LIFE_LOST_FLASH_TIME

    def frame(self, now):
        blink = int(now * INVADER_BLINK_HZ * 2) % 2 == 0
        frame = []
        for c in range(COLS):
            if now < self.flash_until[c]:
                frame.append(ALL_ROWS)
                continue
            lit = set()
            if self.invaders[c] is not None and blink:
                lit.add(self.invaders[c])
            if self.shots[c] is not None:
                lit.add(self.shots[c])
            frame.append(lit)
        return frame


def score_frame(score):
    frame = [set() for _ in range(COLS)]
    for i in range(min(score, ROWS * ACTIVE_COLUMNS)):
        frame[i // ROWS].add(i % ROWS)
    return frame


def intro():
    for r in range(ROWS):
        display.hold([frozenset((r,))] * COLS, 0.06)


def home():
    log("home: driving left to find the left limit")
    link.send("HOME", 0, STARTING_LIVES, force=True)
    start = time.monotonic()
    stepper.set_direction(-1, start, rate=HOME_STEP_RATE)
    while time.monotonic() - start < HOME_TIMEOUT:
        zone, _ = read_ladder()
        if zone == LEFT_LIMIT:
            stepper.stop()
            stepper.position = 0
            log("home: left limit found, position reset to 0")
            return True
        stepper.wait_and_step(BLANK)
    stepper.stop()
    log("home: timed out without reaching the left limit")
    return False


def game_over(score, lives, won):
    stepper.stop()
    state = "WIN" if won else "OVER"
    log("game {}: final score={}".format("won" if won else "over", score))
    link.send(state, score, lives, force=True)
    frame = score_frame(score)
    start = time.monotonic()
    while not (time.monotonic() - start > 1.5 and any_button()):
        display.scan(frame)
        link.send(state, score, lives)
        time.sleep(SCAN_DELAY)
    while any_button():
        display.scan(BLANK)
        time.sleep(SCAN_DELAY)
    intro()


log("boot: Fu Gam v3 starting")
for zone, expected in ZONES:
    log("boot: ladder {:<14} expects ratio {:.3f}".format(zone_name(zone), expected))
_ratios = sorted(expected for _, expected in ZONES)
_min_gap = min(b - a for a, b in zip(_ratios, _ratios[1:]))
log("boot: ladder tolerance {:.3f}, smallest gap {:.3f}".format(ZONE_TOLERANCE, _min_gap))
if ZONE_TOLERANCE >= _min_gap / 2:
    log("boot: WARNING ZONE_TOLERANCE overlaps neighbouring zones; lower it or respace the ladder")
for state, expected in BUTTON_ZONES:
    label = {-1: "left", 1: "right", 0: "both", None: "none"}[state]
    log("boot: buttons {:<5} expects ratio {:.3f}".format(label, expected))
state, ratio = read_buttons()
log("boot: buttons read ratio {:.3f} now (should be near 1.000 with nothing pressed)".format(ratio))

display = Display()
stepper = Stepper()
link = StatusLink()
intro()
if HOME_ON_BOOT:
    home()
game = Game()
last_zone, ratio = settle_ladder()
log("boot: carriage at {} (ratio {:.3f})".format(zone_name(last_zone), ratio))
button_filter = Debounced(read_buttons, BUTTON_CONFIRM_READS, None)
zone_filter = Debounced(read_ladder, ZONE_CONFIRM_READS, last_zone)
last_button_state = None

last_direction = None
last_blocked = False
last_stream = 0.0
loop_count = 0
last_rate = time.monotonic()

while True:
    now = time.monotonic()
    zone = zone_filter.update()
    ratio = zone_filter.ratio

    button_state = button_filter.update()
    if button_state != last_button_state:
        label = {-1: "left", 1: "right", 0: "both", None: "none"}[button_state]
        log("buttons: {} (A1 ratio {:.3f})".format(label, button_filter.ratio))
        last_button_state = button_state
    want = button_state or 0
    blocked = (zone == LEFT_LIMIT and want < 0) or (zone == RIGHT_LIMIT and want > 0)
    if blocked:
        want = 0
    if blocked != last_blocked:
        if blocked:
            log("limit: {} reached at step {}".format(zone_name(zone), stepper.position))
        last_blocked = blocked
    if want != last_direction:
        log("motor: {} at step {}".format(DIRECTION_NAMES[want], stepper.position))
        last_direction = want
    stepper.set_direction(want, now)

    if zone != last_zone:
        log("zone: {} -> {} (ratio {:.3f}, step {})".format(zone_name(last_zone), zone_name(zone), ratio, stepper.position))
        if zone in range(ACTIVE_COLUMNS):
            game.fire(zone)
    last_zone = zone

    if DEBUG_LADDER_STREAM and now - last_stream >= LADDER_STREAM_INTERVAL:
        log("ladder: ratio={:.3f} zone={} (confirmed)".format(ratio, zone_name(zone)))
        last_stream = now

    game.update(now)
    link.send("PLAY", game.score, game.lives)
    if game.lives <= 0 or game.score >= WIN_SCORE:
        won = game.lives > 0
        game_over(game.score, max(game.lives, 0), won)
        game.reset()
        last_zone, _ = settle_ladder()
        zone_filter.value = last_zone
        button_filter.value = None
        last_button_state = None
        last_direction = None
        continue

    frame = game.frame(now)
    if stepper.moving:
        stepper.wait_and_step(frame)
    else:
        display.scan(frame)

    loop_count += 1
    if now - last_rate >= LOOP_RATE_INTERVAL:
        log("perf: {:.0f} loops/s, motor target {:.0f} steps/s".format(
            loop_count / (now - last_rate), stepper.rate if stepper.moving else 0))
        loop_count = 0
        last_rate = now
