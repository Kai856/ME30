# Fu Gam v2 — build package

## Contents
- `fu_gam_v2_schematic.pdf` / `.svg` / `.png` — full circuit
- `dxf/` — one DXF per part (3 mm plywood, mm units, layer CUT = red, ENGRAVE = blue), plus `_all_parts_layout.dxf` with every piece laid out, `_parts_list.txt`, and two preview images
- `code/main/code.py` — game board (KB2040 #1)
- `code/display/code.py` — LCD board (KB2040 #2)

Overall size: 340 × 290 × 80 mm (13.4 × 11.4 × 3.1 in), plus the marquee standing 110 mm above the deck.

## Check before cutting
1. Do a test cut of `rail_end_plate` and a small slot in scrap to confirm 3 mm parts fit 3.2 mm slots. If your plywood measures thicker than 3.0 mm, finger joints will be tight; sand or recut with `T` adjusted in `make_dxf.py`.
2. Stepper shaft: the drive pulley uses a 5.1 mm D-hole with the flat at 4.6 mm. Measure your shaft.
3. NEMA 17 pattern: 31 mm square, M3, 23 mm boss hole.
4. L298N holes in `bottom`: 37 mm square. Measure your board.
5. Rail end screws: holes are 3.4 mm for M3. Check the thread in the rail ends.
6. LCD: the window is centered on the 58 × 32 module. Check that the viewing area is centered on yours; the window is 2 mm oversized each way.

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
10. LCD in the two stacked `lcd_cradle` layers glued under the window; secure with hot glue.

## Pin plan (no STEMMA QT connector needed)
- L298N: ENA, ENB and 5V-EN jumpers all ON. IN1–IN4 from D0, D1, CLK, A3, each with a 10 kΩ pulldown to GND.
- Buttons: 10 kΩ from KB2040 3V to A1; left button A1 → 3.3 kΩ → button → GND; right button A1 → 10 kΩ → button → GND.
- Position ladder: 10 kΩ from KB2040 3V to A0, 0.1 µF from A0 to GND. Each switch goes A0 → resistor → switch → GND: left limit direct (0 Ω), column 1 pads 3.3 kΩ, column 2 pads 6.8 kΩ, column 3 pads 20 kΩ, right limit 33 kΩ. Expected A0 ratios: 0, 0.248, 0.405, 0.667, 0.767, and 1.0 with nothing closed. If you change a resistor, update `LADDER` in both `code.py` and `input_test.py`.
- Display link: main A2 → display KB2040 RX (D1), plus shared GND.

## First power-up
1. Measure the stepper coil resistance R (each pair). Set `MOTOR_POWER` so `MOTOR_POWER × 10 / R` is at or below the motor's rated current and 1.5 A. Start low (0.15–0.25) and raise only if the motor skips.
2. Run with `HOME_ON_BOOT = False` first and jog with the buttons. If the carriage moves the wrong way, set `REVERSE_MOTOR = True`.
3. Watch the `zone:` and `limit:` lines; each prints the step count, which helps tune the limit switch positions.
4. Set `HOME_ON_BOOT = True` once the left limit reliably stops the carriage.
