import math
import os
import ezdxf
from shapely.geometry import Polygon, box, Point
from shapely.ops import unary_union
from shapely import affinity
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

T = 3.0
W, D, H_WALL = 340.0, 290.0, 77.0
CLEAR = 0.2
OUT = "/home/claude/fugam/dxf"
os.makedirs(OUT, exist_ok=True)

RAIL_Y = 120.0
RAIL_X0, RAIL_X1 = 75.0, 265.0
CENTER_X = 170.0
COL_X = (CENTER_X - 76.2, CENTER_X, CENTER_X + 76.2)
STRING_Y = 104.0
PULLEY_Y = 94.0
STEPPER_X, IDLER_X = 48.0, 292.0
PAD_Y_A = (132.0, 137.0)
PAD_Y_B = (139.0, 144.0)
MARQUEE_Y = 210.0
MARQUEE_X0, MARQUEE_W, MARQUEE_H = 50.0, 240.0, 110.0
WINDOW_W, WINDOW_H, WINDOW_Z = 40.0, 64.0, 30.0
BUTTON_D = 28.6
BUTTON_POS = ((60.0, 40.0), (280.0, 40.0))
LCD_POS = (170.0, 40.0)


def finger_edge_notches(length, n, female, depth, along, origin, inward):
    notches = []
    seg = length / n
    for i in range(n):
        present = (i % 2 == 0) != female
        if present:
            continue
        a, b = i * seg, (i + 1) * seg
        ox, oy = origin
        if along == "x":
            y0 = oy if inward > 0 else oy - depth
            notches.append(box(ox + a, min(oy, oy + inward * depth), ox + b, max(oy, oy + inward * depth)))
        else:
            notches.append(box(min(ox, ox + inward * depth), oy + a, max(ox, ox + inward * depth), oy + b))
    return notches


def finger_panel(w, h, edges):
    shape = box(0, 0, w, h)
    cuts = []
    spec = {
        "bottom": ("x", (0, 0), 1, w),
        "top": ("x", (0, h), -1, w),
        "left": ("y", (0, 0), 1, h),
        "right": ("y", (w, 0), -1, h),
    }
    for name, (kind, n) in edges.items():
        if kind == "flat":
            continue
        along, origin, inward, length = spec[name]
        cuts += finger_edge_notches(length, n, kind == "female", T, along, origin, inward)
    if cuts:
        shape = shape.difference(unary_union(cuts))
    return shape


def rect(cx, cy, w, h):
    return box(cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)


def circle(cx, cy, d):
    return Point(cx, cy).buffer(d / 2, resolution=64)


def d_hole(cx, cy, d=5.1, flat=4.6):
    c = Point(0, 0).buffer(d / 2, resolution=64)
    cut = box(-d, -d, flat - d / 2, d)
    return affinity.translate(c.intersection(cut), cx, cy)


class Part:
    def __init__(self, name, qty, outline, holes=(), engrave=(), note=""):
        self.name = name
        self.qty = qty
        self.outline = outline
        self.holes = list(holes)
        self.engrave = list(engrave)
        self.note = note

    def geometry(self):
        g = self.outline
        for h in self.holes:
            g = g.difference(h)
        return g


def polys(g):
    if g.geom_type == "Polygon":
        return [g]
    return [p for p in g.geoms if p.geom_type == "Polygon"]


def add_ring(msp, coords, layer, dx=0.0, dy=0.0):
    pts = [(x + dx, y + dy) for x, y in coords]
    msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": layer})


def write_part(msp, part, dx=0.0, dy=0.0):
    for p in polys(part.geometry()):
        add_ring(msp, list(p.exterior.coords)[:-1], "CUT", dx, dy)
        for ring in p.interiors:
            add_ring(msp, list(ring.coords)[:-1], "CUT", dx, dy)
    for e in part.engrave:
        if e.geom_type in ("Polygon", "MultiPolygon"):
            for p in polys(e):
                add_ring(msp, list(p.exterior.coords)[:-1], "ENGRAVE", dx, dy)
        else:
            msp.add_lwpolyline([(x + dx, y + dy) for x, y in e.coords], dxfattribs={"layer": "ENGRAVE"})


def new_doc():
    doc = ezdxf.new("R2010")
    doc.units = ezdxf.units.MM
    doc.header["$INSUNITS"] = 4
    doc.layers.add("CUT", color=1)
    doc.layers.add("ENGRAVE", color=5)
    return doc


parts = []

bottom_holes = [circle(130 + sx * 18.5, 100 + sy * 18.5, 3.2) for sx in (-1, 1) for sy in (-1, 1)]
parts.append(Part(
    "bottom", 1,
    finger_panel(W, D, {"bottom": ("female", 17), "top": ("female", 17), "left": ("female", 15), "right": ("female", 15)}),
    holes=bottom_holes,
    note="Floor. L298N holes on a 37 mm square; check against your board.",
))

wall_fb = {"bottom": ("male", 17), "top": ("flat", 0), "left": ("male", 5), "right": ("male", 5)}
parts.append(Part("front_wall", 1, finger_panel(W, H_WALL, wall_fb)))
parts.append(Part(
    "back_wall", 1, finger_panel(W, H_WALL, wall_fb),
    holes=[box(200, 22, 260, 40)],
    note="Cable slot for 12 V adapter plug and both USB cables.",
))
wall_side = {"bottom": ("male", 15), "top": ("flat", 0), "left": ("female", 5), "right": ("female", 5)}
parts.append(Part("side_wall", 2, finger_panel(D, H_WALL, wall_side)))

deck_holes = []
for bx, by in BUTTON_POS:
    deck_holes.append(circle(bx, by, BUTTON_D))
deck_holes.append(rect(LCD_POS[0], LCD_POS[1], 42.0, 20.0))
deck_holes.append(circle(STEPPER_X, PULLEY_Y, 23.0))
for sx in (-1, 1):
    for sy in (-1, 1):
        deck_holes.append(circle(STEPPER_X + sx * 15.5, PULLEY_Y + sy * 15.5, 3.4))
deck_holes.append(circle(IDLER_X, PULLEY_Y, 3.4))
for px in (RAIL_X0 - T / 2, RAIL_X1 + T / 2):
    for py in (113.0, 127.0):
        deck_holes.append(rect(px, py, T + CLEAR, 6.0 + CLEAR))
for cx in COL_X:
    deck_holes.append(circle(cx, sum(PAD_Y_A) / 2, 1.8))
    deck_holes.append(circle(cx, sum(PAD_Y_B) / 2, 1.8))
LIMIT_Y = 148.0
for bx0 in (52.0, 248.0):
    for tx in (6.0, 26.0):
        deck_holes.append(box(bx0 + tx - CLEAR / 2, LIMIT_Y - CLEAR / 2, bx0 + tx + 8 + CLEAR / 2, LIMIT_Y + T + CLEAR / 2))
deck_holes.append(circle(72.0, 158.0, 4.0))
deck_holes.append(circle(268.0, 158.0, 4.0))
for tx in (20.0, 110.0, 200.0):
    x0 = MARQUEE_X0 + tx
    deck_holes.append(box(x0 - CLEAR / 2, MARQUEE_Y - CLEAR / 2, x0 + 20 + CLEAR / 2, MARQUEE_Y + T + CLEAR / 2))
for gx in (56.0, 281.0):
    deck_holes.append(box(gx - CLEAR / 2, MARQUEE_Y + T + 10 - CLEAR / 2, gx + T + CLEAR / 2, MARQUEE_Y + T + 30 + CLEAR / 2))
deck_holes.append(box(70.0, 216.0, 270.0, 226.0))

deck_engrave = []
for cx in COL_X:
    deck_engrave.append(box(cx - 2.5, PAD_Y_A[0], cx + 2.5, PAD_Y_A[1]))
    deck_engrave.append(box(cx - 2.5, PAD_Y_B[0], cx + 2.5, PAD_Y_B[1]))
deck_engrave.append(box(RAIL_X0, RAIL_Y - 5, RAIL_X1, RAIL_Y + 5))
deck_engrave.append(Polygon([(84, 40), (96, 34), (96, 46)]))
deck_engrave.append(Polygon([(256, 40), (244, 34), (244, 46)]))
parts.append(Part(
    "deck", 1, box(0, 0, W, D), holes=deck_holes, engrave=deck_engrave,
    note="Lift-off lid. Engraved: rail footprint, contact pad outlines, direction arrows.",
))

parts.append(Part("lid_locator_long", 2, box(0, 0, 333.0, 10.0),
                  note="Glue under deck 3.5 mm in from front/back edges."))
parts.append(Part("lid_locator_short", 2, box(0, 0, 263.0, 10.0),
                  note="Glue under deck 3.5 mm in from side edges, between the long strips."))

marquee = box(0, 0, MARQUEE_W, MARQUEE_H)
for tx in (20.0, 110.0, 200.0):
    marquee = marquee.union(box(tx, -T, tx + 20, 0))
marquee_holes = [rect(cx - MARQUEE_X0, WINDOW_Z + WINDOW_H / 2, WINDOW_W, WINDOW_H) for cx in COL_X]
parts.append(Part("marquee", 1, marquee, holes=marquee_holes,
                  note="Stands in deck slots behind the rail; LED boards mount behind the windows."))
parts.append(Part("board_ledge", 1, box(0, 0, 200.0, 6.0),
                  note="Glue to marquee back, top edge at 27 mm above deck; LED boards rest on it."))

gusset = Polygon([(0, 0), (40, 0), (0, 80)]).union(box(10, -T, 30, 0))
parts.append(Part("gusset", 2, gusset, note="Glue vertical edge to marquee back."))

end_plate = box(0, 0, 24.0, 18.0).union(box(2, -T, 8, 0)).union(box(16, -T, 22, 0))
parts.append(Part("rail_end_plate", 2, end_plate, holes=[circle(12.0, 5.0, 3.4)],
                  note="M3 screw into the tapped rail end (verify thread)."))

limit_bracket = box(0, 0, 40.0, 24.0).union(box(6, -T, 14, 0)).union(box(26, -T, 34, 0))
limit_slots = [box(8.0, 10.65, 34.0, 13.35).union(circle(8.0, 12.0, 2.7)).union(circle(34.0, 12.0, 2.7))]
parts.append(Part("limit_bracket", 2, limit_bracket, holes=limit_slots,
                  note="One shared 2.7 mm slot for both M2.5 switch screws; slide the switch to tune the trigger point."))

carriage_top = box(0, 0, 24.0, 30.2).union(box(8.0, 30.2, 16.0, 46.0))
carriage_holes = [circle(4.0, 4.0, 2.0), circle(20.0, 4.0, 2.0), circle(12.0, 38.0, 1.5)]
parts.append(Part("carriage_top", 1, carriage_top, holes=carriage_holes,
                  note="String ties at front holes, contact wire through rear hole."))
parts.append(Part("carriage_strip", 4, box(0, 0, 24.0, 5.0),
                  note="Two layers per side, glued under carriage_top leaving a 10.4 mm channel."))

for name, hole_fn in (("drive_pulley", lambda: d_hole(0, 0)), ("idler_pulley", lambda: circle(0, 0, 3.4))):
    parts.append(Part(name + "_flange", 2, circle(0, 0, 32.0), holes=[hole_fn()]))
    parts.append(Part(name + "_core", 3, circle(0, 0, 20.0), holes=[hole_fn()],
                      note="1 groove layer + 2 spacer layers under the lower flange."))

cradle = box(0, 0, 70.0, 44.0)
parts.append(Part("lcd_cradle", 2, cradle, holes=[rect(35.0, 22.0, 58.6, 32.6)],
                  note="Glue under deck centered on the LCD window."))

for p in parts:
    doc = new_doc()
    write_part(doc.modelspace(), p)
    doc.saveas(os.path.join(OUT, f"{p.name}.dxf"))

doc = new_doc()
msp = doc.modelspace()
layout = []
x, y, row_h, sheet_w = 0.0, 0.0, 0.0, 700.0
gap = 8.0
expanded = []
for p in parts:
    for i in range(p.qty):
        expanded.append(p)
expanded.sort(key=lambda p: -(p.geometry().bounds[3] - p.geometry().bounds[1]))
for p in expanded:
    minx, miny, maxx, maxy = p.geometry().bounds
    w, h = maxx - minx, maxy - miny
    if x + w > sheet_w:
        x = 0.0
        y += row_h + gap
        row_h = 0.0
    write_part(msp, p, x - minx, y - miny)
    layout.append((p, x - minx, y - miny))
    x += w + gap
    row_h = max(row_h, h)
doc.saveas(os.path.join(OUT, "_all_parts_layout.dxf"))

fig, ax = plt.subplots(figsize=(14, 14 * (y + row_h) / sheet_w + 1))
for p, dx, dy in layout:
    for poly in polys(p.geometry()):
        xs, ys = poly.exterior.xy
        ax.plot([v + dx for v in xs], [v + dy for v in ys], color="#c0392b", lw=0.6)
        for ring in poly.interiors:
            xs, ys = ring.xy
            ax.plot([v + dx for v in xs], [v + dy for v in ys], color="#c0392b", lw=0.6)
    for e in p.engrave:
        for poly in polys(e):
            xs, ys = poly.exterior.xy
            ax.plot([v + dx for v in xs], [v + dy for v in ys], color="#2471a3", lw=0.6)
    minx, miny, maxx, maxy = p.geometry().bounds
    ax.text(dx + (minx + maxx) / 2, dy + (miny + maxy) / 2, p.name, fontsize=6, ha="center", va="center", color="#555")
ax.set_aspect("equal")
ax.axis("off")
fig.savefig(os.path.join(OUT, "_all_parts_preview.png"), dpi=150, bbox_inches="tight")

fig, ax = plt.subplots(figsize=(12, 10.5))
deck = [p for p in parts if p.name == "deck"][0]
for poly in polys(deck.geometry()):
    ax.plot(*poly.exterior.xy, color="#c0392b", lw=0.8)
    for ring in poly.interiors:
        ax.plot(*ring.xy, color="#c0392b", lw=0.8)
for e in deck.engrave:
    for poly in polys(e):
        ax.plot(*poly.exterior.xy, color="#2471a3", lw=0.8)
overlay = [
    (box(RAIL_X0, RAIL_Y - 5, RAIL_X1, RAIL_Y + 5), "8020 rail"),
    (box(COL_X[0] - 12, 100, COL_X[0] + 12, 130.2), "carriage (at col 1)"),
    (circle(STEPPER_X, PULLEY_Y, 32), "drive pulley"),
    (circle(IDLER_X, PULLEY_Y, 32), "idler"),
    (box(MARQUEE_X0, MARQUEE_Y, MARQUEE_X0 + MARQUEE_W, MARQUEE_Y + T), "marquee"),
    (box(STEPPER_X - 21.15, PULLEY_Y - 21.15, STEPPER_X + 21.15, PULLEY_Y + 21.15), "stepper (below)"),
    (rect(LCD_POS[0], LCD_POS[1], 58, 32), "LCD module (below)"),
    (box(85, 150, 250, 205), "breadboard 1 (floor)"),
    (box(85, 215, 250, 270), "breadboard 2 (floor)"),
    (rect(130, 100, 43, 43), "L298N (floor)"),
]
for g, label in overlay:
    ax.plot(*g.exterior.xy, color="#7d7d7d", lw=0.7, ls="--")
    cx, cy = g.centroid.x, g.centroid.y
    ax.text(cx, cy, label, fontsize=7, ha="center", va="center", color="#444")
ax.plot([STEPPER_X, IDLER_X], [STRING_Y, STRING_Y], color="#27ae60", lw=0.8)
ax.plot([STEPPER_X, IDLER_X], [PULLEY_Y - 10, PULLEY_Y - 10], color="#27ae60", lw=0.8)
for cx in COL_X:
    ax.plot([cx, cx], [128, 210], color="#8e44ad", lw=0.5, ls=":")
ax.set_aspect("equal")
ax.set_title("Deck (top view, front edge at bottom) with component overlay", fontsize=10)
fig.savefig(os.path.join(OUT, "_deck_overlay.png"), dpi=150, bbox_inches="tight")

with open(os.path.join(OUT, "_parts_list.txt"), "w") as f:
    f.write("Fu Gam v2 laser-cut parts (3 mm plywood, units mm, layer CUT=red, ENGRAVE=blue)\n\n")
    for p in parts:
        minx, miny, maxx, maxy = p.geometry().bounds
        f.write(f"{p.name}.dxf  x{p.qty}  ({maxx - minx:.1f} x {maxy - miny:.1f})  {p.note}\n")
print("parts:", len(parts), "pieces:", sum(p.qty for p in parts))
