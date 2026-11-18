# Fu Gam v3 — build package

A tabletop shooter. A stepper-driven carriage slides along a rail under a 3 × 8 LED matrix, and you fire up a column by moving the carriage into it. A second KB2040 drives a 1.3" OLED that shows the title (**SPACE INVADERS**), score and lives, plus a win or lose animation at the end.

## Contents
- `fu_gam_v3_schematic.pdf` / `.svg` / `.png` — full circuit, current. The `fu_gam_v2_schematic.*` files are kept for reference. They show the old 8×2 LCD, which is no longer used.
- `dxf/` — one DXF per part (3 mm plywood, mm units, layer CUT = red, ENGRAVE = blue), plus `_all_parts_layout.dxf` with every piece laid out, `_parts_list.txt`, and two preview images.
- `kb2040 - game/` — game board (KB2040 #1):
  - `code.py` — the game
  - `input_test.py` — live readout of the buttons (A1) and the position ladder (A0)
  - `ladder_test.py` — guided test of each limit switch and pad pair, one at a time
  - `stepper_test.py` — coil wiring check and speed sweep for the motor
- `kb2040 - lcd/code.py` — display board (KB2040 #2), driving the OLED.

To run a test script, copy it onto the board as `code.py`, and copy the game's `code.py` back afterwards.

Overall size: 340 × 290 × 80 mm (13.4 × 11.4 × 3.1 in), plus the marquee standing 110 mm above the deck.

## Check before cutting
1. Do a test cut of `rail_end_plate` and a small slot in scrap to confirm 3 mm parts fit 3.2 mm slots. If your plywood measures thicker than 3.0 mm, finger joints will be tight; sand or recut with `T` adjusted in `make_dxf.py`.
2. Stepper shaft: the drive pulley uses a 5.1 mm D-hole with the flat at 4.6 mm. Measure your shaft.
3. NEMA 17 pattern: 31 mm square, M3, 23 mm boss hole.
4. L298N holes in `bottom`: 37 mm square. Measure your board.
5. Rail end screws: holes are 3.4 mm for M3. Check the thread in the rail ends.
6. Display window: the deck window and `lcd_cradle` were sized for the old 58 × 32 mm LCD module, not the OLED. Measure your OLED module and its visible area, then adjust the window and cradle in `make_dxf.py` before cutting. Otherwise, mount the OLED behind the existing window with a spacer.

## Assembly order
1. Box: glue `bottom`, `front_wall`, `back_wall`, both `side_wall`s.
2. Lid locator: set the four `lid_locator` strips inside the box against the walls, put glue on top, lower the `deck` onto them, and let it set. The deck then lifts off as a lid with everything attached.
3. On the deck: rail between the two `rail_end_plate`s (M3 into the rail ends), stepper underneath with M3 × 8 screws, idler on an M3 × 30 bolt from below with a washer and nyloc nut on top.
4. Pulleys (each): `core` spacer, `core` spacer, `flange`, `core` (groove), `flange`, glued in that order from the deck up.
5. Carriage: two `carriage_strip` layers under each long edge of `carriage_top`, leaving a 10.4 mm channel. Wax the channel. Tie the string loop to the two front holes, wrap the drive pulley and idler, and tension.
6. Contact wire: spring wire through the rear carriage hole, bent so it drags across both copper pads at each column.
7. Copper tape on the engraved pads; push each pad wire up through its hole and solder it to the tape.
8. Marquee into its slots, `gusset`s behind it, `board_ledge` across the back at 27 mm. LED boards rest on the ledge behind the windows; wires drop through the long slot.
9. Limit switches on the `limit_bracket`s with M2.5 screws. Slide each switch so it closes just after the contact wire leaves the outer column's pads.
10. OLED behind the display window (see "Check before cutting" item 6); secure with hot glue on the module's edges, not the glass.

## Pin plan (no STEMMA QT connector needed)
Game board (KB2040 #1):
- L298N: ENA, ENB and 5V-EN jumpers all ON. IN1–IN4 from D0, D1, CLK, A3, each with a 10 kΩ pulldown to GND.
- Buttons: 10 kΩ from KB2040 3V to A1; left button A1 → 3.3 kΩ → button → GND; right button A1 → 10 kΩ → button → GND. Measured ratios: left 0.255, right 0.500, both 0.206.
- Position ladder: 10 kΩ from KB2040 3V to A0, 0.1 µF from A0 to GND. Each switch goes A0 → resistor → switch → GND: left limit direct (0 Ω), column 1 pads 3.3 kΩ, column 2 pads 6.8 kΩ, column 3 pads 20 kΩ, right limit 33 kΩ. Expected A0 ratios: 0, 0.248, 0.405, 0.667, 0.767, and 1.0 with nothing closed. Readings more than `ZONE_TOLERANCE` (0.04) from all of these are ignored as a bad contact. If you change a resistor, update `LADDER` in `code.py`, `input_test.py` and `ladder_test.py`.
- Display link: A2 (UART TX) → display KB2040 RX (D1), plus shared GND.

Display board (KB2040 #2):
- Power: +5V → RAW, GND → GND.
- OLED (GME12864-77, 1.3" 128 × 64, SH1106, I2C address 0x3C):

  | OLED | KB2040 #2 |
  |---|---|
  | GND | GND |
  | VCC | **3V, not 5V**. The module's I2C pull-ups go to VCC, and the RP2040 pins are not 5 V tolerant. |
  | SDA | D2 |
  | SCK | D3 |

  The KB2040's own SDA/SCL pins only reach the STEMMA QT connector, so I2C runs on D2/D3 (GPIO2/3, I2C1). D4/D5 would also work. If the board prints `No OLED at 0x3C/0x3D`, check the wiring, then add 4.7 kΩ pull-ups from SDA and SCK to 3V.

## Display board software
The OLED code needs these libraries in `CIRCUITPY/lib`, from the CircuitPython 10.x bundle: `adafruit_displayio_sh1106` and `adafruit_display_text`. Their dependencies are `adafruit_bitmap_font` and `adafruit_ticks`. The easy way is `circup`, run in a terminal **on the computer**, not at the board's `>>>` prompt:

```
pip install circup
circup install adafruit_displayio_sh1106 adafruit_display_text
```

If `circup` isn't found after installing, run it by full path: `%APPDATA%\Python\Python314\Scripts\circup.exe`.

The game board sends `STATE,score,lives` lines over the UART link. What the OLED shows for each:

| State | Screen |
|---|---|
| (before the first message) | `SPACE` / `INVADERS` title |
| `PLAY` | `SCORE n` / `LIVES n` |
| `WIN` | `YOU WIN!` / `SCORE n` with fireworks bursting behind the text |
| `OVER` | An invader drops onto the ground and explodes with a screen flash, then `GAME OVER` / `SCORE n` while debris falls |
| `HOME` | `HOMING` / `WAIT` |
| no message for 6 s | `NO LINK` / `TX?` |

If the picture is scrambled or shifted, see `CONTROLLER`, `COLSTART` and `ROTATION` at the top of the display `code.py`.

## Gameplay
- You start with 3 lives (`STARTING_LIVES`). An invader that reaches the bottom of its column costs a life.
- Moving the carriage into a column fires a shot up that column. Every invader you hit scores 1 point. Misses cost nothing, and the score never goes down.
- Reaching `WIN_SCORE` (10) wins. Losing every life ends the game. After either one, press a button to play again.

## First power-up
1. Run `stepper_test.py` with the string detached. Step 1 checks the coil wiring. Step 2 runs the motor at 25–250 full steps/s; note the first speed where it buzzes instead of turning.
2. Motor power: `MOTOR_POWER` sets roughly what fraction of 12 V reaches the coils. At 0.25 the motor buzzed above 60 steps/s; at 0.5 it ran at every speed up to 250. Keep `MOTOR_POWER × 10 / R` at or below the motor's rated current and 1.5 A, where R is one coil's resistance. Check that the L298N heatsink stays touchable.
3. `STEP_RATE` (currently 200 full steps/s, one constant speed) must stay below the speed that buzzed with the string and carriage attached. `HOME_STEP_RATE` (60) is used for homing.
4. Run `input_test.py` and `ladder_test.py` to confirm the buttons, pads and limits read their expected values.
5. Run the game with `HOME_ON_BOOT = False` first and jog with the buttons. If the carriage moves the wrong way, set `REVERSE_MOTOR = True`.
6. Watch the `zone:` and `limit:` lines; each prints the step count, which helps tune the limit switch positions. The `perf:` line should show about 200 loops/s while the motor runs; if it's much lower, the code can't keep up with `STEP_RATE`.
7. Set `HOME_ON_BOOT = True` once the left limit reliably stops the carriage.

## Display history: from the LCD to the OLED
The v2 build used a Crystalfontz CFAH0802A-NYG-JT, an 8 × 2 character LCD with a 5 V parallel (4-bit) interface. It has no backlight and needs a contrast pot.

**How it died.** During wiring, the LCD was accidentally connected to the 12 V supply instead of 5 V. These 5 V character LCDs are typically rated for about 7 V at most on VDD, so the 12 V destroyed its controller.

**How we found out.** The display code ran without errors, but it can't detect a dead LCD. R/W is tied to GND, so the LCD never sends anything back to the KB2040. Nothing showed at any contrast setting. As a final check, we powered the LCD by itself: VDD at 5 V, VSS and VO (contrast) on GND, R/W on GND, and nothing else connected. A healthy LCD shows a row of dark rectangles on its top line in this state. This one showed nothing, so it was dead.

**Why the OLED.** No exact replacement was available, so the display board now drives a 1.3" GME12864-77 I2C OLED. It needs only 4 wires instead of 10 plus a contrast pot, it lights itself so no backlight is needed, and it has room for larger text and animations. That freed D4–D7 on the display board, and `lcd_diag.py` was removed.

**Lessons.**
- Label the 12 V and 5 V terminals and use different wire colors for them.
- Measure a supply rail with a multimeter before plugging a module into it.
- Power the OLED from 3V. 5V would put 5 V on the KB2040's I2C pins through the module's pull-ups.
