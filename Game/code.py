import time
import random
import board
import digitalio
import analogio

ROW_PINS = (board.D2, board.D3, board.D4, board.D5, board.D6, board.D7, board.D8, board.D9)
COLUMN_PINS = (board.D10, board.MOSI, board.MISO)
MOTOR_IN1_PIN = board.D0
MOTOR_IN2_PIN = board.D1
LEFT_BUTTON_PIN = board.A1
RIGHT_BUTTON_PIN = board.A2
LADDER_PIN = board.A0

ACTIVE_COLUMNS = 3

DEBUG = True
DEBUG_LADDER_STREAM = False
LADDER_STREAM_INTERVAL = 0.5
LOOP_RATE_INTERVAL = 5.0

LEFT_LIMIT = "left"
RIGHT_LIMIT = "right"
LADDER_PULLUP = 10_000
LADDER = (
    (LEFT_LIMIT, 0),
    (0, 1_000),
    (1, 3_300),
    (2, 6_800),
    (RIGHT_LIMIT, 33_000),
)

STARTING_LIVES = 3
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
DIRECTION_NAMES = {-1: "LEFT", 0: "BRAKE", 1: "RIGHT"}


def log(*args):
    if DEBUG:
        print("[{:8.2f}]".format(time.monotonic()), *args)


def zone_name(zone):
    if zone is None:
        return "none"
    if zone in (LEFT_LIMIT, RIGHT_LIMIT):
        return zone + " limit"
    return "column {}".format(zone + 1)


def output(pin):
    io = digitalio.DigitalInOut(pin)
    io.direction = digitalio.Direction.OUTPUT
    io.value = False
    return io


def pulled_up_input(pin):
    io = digitalio.DigitalInOut(pin)
    io.direction = digitalio.Direction.INPUT
    io.pull = digitalio.Pull.UP
    return io


motor_in1 = output(MOTOR_IN1_PIN)
motor_in2 = output(MOTOR_IN2_PIN)
left_button = pulled_up_input(LEFT_BUTTON_PIN)
right_button = pulled_up_input(RIGHT_BUTTON_PIN)
ladder = analogio.AnalogIn(LADDER_PIN)


def pressed(button):
    return not button.value


def drive(direction):
    motor_in1.value = direction >= 0
    motor_in2.value = direction <= 0


def read_ladder():
    ratio = sum(ladder.value for _ in range(4)) / (4 * 65535)
    zone = min(ZONES, key=lambda z: abs(z[1] - ratio))[0]
    return zone, ratio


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
                log("hit: column {} at row {}, score={}, step={:.2f}s, spawn={:.2f}s".format(
                    c + 1, invader, self.score, self.invader_interval, self.spawn_interval))
            elif shot is not None and shot > TOP:
                self.shots[c] = None
                self.score = max(0, self.score - 1)
                log("miss: column {} shot left the top, score={}".format(c + 1, self.score))
            if self.invaders[c] is not None and self.invaders[c] < 0:
                self.invaders[c] = None
                self.lives -= 1
                log("landed: invader got through column {}, lives={}".format(c + 1, self.lives))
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
    log("intro: row sweep")
    for r in range(ROWS):
        display.hold([frozenset((r,))] * COLS, 0.06)


def game_over(score):
    log("game over: final score={}, press a button to restart".format(score))
    frame = score_frame(score)
    start = time.monotonic()
    while not (time.monotonic() - start > 1.5 and (pressed(left_button) or pressed(right_button))):
        display.scan(frame)
        time.sleep(SCAN_DELAY)
    log("game over: restart requested, waiting for button release")
    while pressed(left_button) or pressed(right_button):
        display.scan(BLANK)
        time.sleep(SCAN_DELAY)
    intro()


log("boot: LED column shooter starting")
log("boot: rows={}, columns={}, active columns={}".format(ROWS, COLS, ACTIVE_COLUMNS))
for zone, expected in ZONES:
    log("boot: ladder {:<14} expects ratio {:.3f}".format(zone_name(zone), expected))

display = Display()
game = Game()
intro()
game.reset()
last_zone, ratio = read_ladder()
log("boot: carriage starts at {} (ratio {:.3f})".format(zone_name(last_zone), ratio))

last_direction = None
last_blocked = False
last_stream = 0.0
loop_count = 0
last_rate = time.monotonic()

while True:
    now = time.monotonic()
    zone, ratio = read_ladder()

    want = int(pressed(right_button)) - int(pressed(left_button))
    blocked = (zone == LEFT_LIMIT and want < 0) or (zone == RIGHT_LIMIT and want > 0)
    if blocked:
        want = 0
    if blocked != last_blocked:
        if blocked:
            log("limit: {} reached, blocking that direction".format(zone_name(zone)))
        last_blocked = blocked
    if want != last_direction:
        log("motor: {} (IN1={}, IN2={})".format(DIRECTION_NAMES[want], int(want >= 0), int(want <= 0)))
        last_direction = want
    drive(want)

    if zone != last_zone:
        log("zone: {} -> {} (ratio {:.3f})".format(zone_name(last_zone), zone_name(zone), ratio))
        if zone in range(ACTIVE_COLUMNS):
            game.fire(zone)
        elif zone in range(COLS):
            log("zone: column {} is not active, no shot".format(zone + 1))
    last_zone = zone

    if DEBUG_LADDER_STREAM and now - last_stream >= LADDER_STREAM_INTERVAL:
        log("ladder: raw={} ratio={:.3f} zone={}".format(ladder.value, ratio, zone_name(zone)))
        last_stream = now

    game.update(now)
    if game.lives <= 0:
        drive(0)
        last_direction = 0
        game_over(game.score)
        game.reset()
        last_zone, _ = read_ladder()
        continue

    display.scan(game.frame(now))
    time.sleep(SCAN_DELAY)

    loop_count += 1
    if now - last_rate >= LOOP_RATE_INTERVAL:
        log("perf: {:.0f} loops/s".format(loop_count / (now - last_rate)))
        loop_count = 0
        last_rate = now