"""Plain shapes with equal numbers: the wall as thick as the round, the offset as wide
as the hole, the chamfer as long as the edge, two rounds that take the whole face.

    FreeCADCmd everyday/everyday.py

makes every shape of shapes.tsv by the program's own command, as a new object, judges
its volume against the figure reckoned here, and prints the lines that differ from the
table. The exit status is 1 where one that was right is not right any more, or where a
shape is wrong that was not.

Environment:
  EVERYDAY_AGAINST  the column to compare with, "fork" or "upstream"; left out, the
                    one of the kernel that is loaded
  EVERYDAY_ONLY     only the shapes whose name holds this text
  EVERYDAY_OUT      a file for all lines (name, command, figure, result)
"""

import os
import sys
from math import atan, cos, degrees, pi, sin, sqrt

import FreeCAD as App
import Part
from FreeCAD import Vector as V

HERE = os.path.dirname(os.path.abspath(__file__))
TABLE = os.path.join(HERE, "shapes.tsv")
ONLY = os.environ.get("EVERYDAY_ONLY", "")
TOLERANCE = 1e-6  # relative, of the volume
APPROXIMATED = 1e-5  # the same, where the kernel makes an approximated surface

Q = 1 - pi / 4  # what a round takes from a square corner, for the radius 1
results = []


# --- figures ---------------------------------------------------------------------------


def integral(f, a, b, n=100000):
    h = (b - a) / n
    return h * sum(f(a + (i + 0.5) * h) for i in range(n))


def turned(radius, a, b):
    """The volume of a turned body from its radius at each height."""
    return pi * integral(lambda z: radius(z) ** 2, a, b)


def grown_l(s, r):
    """The area of the L (20 by 15, 5 wide, its inner corner rounded by r) grown by s."""
    if s > r:  # the round is no part of it any more: two straight sides meet
        return 150 + 70 * s - s * s + 5 * pi * s * s / 4
    return 150 + Q * r * r + (70 - 2 * r + pi * r / 2) * s + pi * s * s


def grown_l_block(g, r, height):
    return height * grown_l(g, r) + 2 * integral(lambda t: grown_l(sqrt(g * g - t * t), r), 0, g)


def tray(x, y, h, r, uprights, bottom):
    """The volume of a box whose uprights, bottom edges or both are rounded by r."""

    def area(z):
        inset = r - sqrt(r * r - (r - z) ** 2) if bottom and z < r else 0
        corner = 4 * Q * (r - inset) ** 2 if uprights else 0
        return (x - 2 * inset) * (y - 2 * inset) - corner

    return integral(area, 0, r) + (h - r) * area(r) if r > 0 else x * y * h


def hole_under(height, width):
    """The volume of a hole from y = 5 to 13 under a top of the height given over y."""
    return integral(lambda a: height(9 - 4 * cos(a)) * width(a) * 4 * sin(a), 0, pi)


def grown_drilled_plate(g):
    """The plate 20 by 20 by 4 with a hole of radius 3 grown by g, rounded outside."""
    box = 1600 + 1120 * g + 176 * pi * g * g / 4 + 4 / 3 * pi * g**3

    def missing(rho):  # over the mouth of the hole, on both sides
        reach = g * g - (3 - rho) ** 2
        return (g - (sqrt(reach) if reach > 0 else 0)) * 2 * pi * rho

    if g < 3:
        hole = 4 * pi * (3 - g) ** 2 + 2 * g * pi * (3 - g) ** 2
        return box - hole - 2 * integral(missing, 3 - g, 3)
    return box - 2 * integral(missing, 0, 3)


# --- picking edges and faces -----------------------------------------------------------


def at(axis, c):
    def test(s):
        b = s.BoundBox
        return abs(getattr(b, axis + "Min") - c) < 1e-5 and abs(getattr(b, axis + "Max") - c) < 1e-5

    return test


def both(*tests):
    return lambda s: all(t(s) for t in tests)


def along(axis):
    def test(e):
        if e.Degenerated or e.Curve.TypeId != "Part::GeomLine":
            return False
        return abs(getattr(e.tangentAt(e.FirstParameter), axis)) > 0.999

    return test


def rim(radius):
    def test(e):
        if e.Degenerated or "Circle" not in e.Curve.TypeId:
            return False
        return abs(e.Curve.Radius - radius) < 1e-6

    return test


def flat(f):
    return f.Surface.TypeId == "Part::GeomPlane"


def picked(shapes, test):
    return [s for s in shapes if test(s)]


def names(shapes, test, kind):
    return ["%s%d" % (kind, i) for i, s in enumerate(shapes, 1) if test(s)]


# --- judging ---------------------------------------------------------------------------


def judge(name, command, volume, make, tolerance=TOLERANCE):
    """make(document) returns the object; it is recomputed and measured here."""
    if ONLY and ONLY not in name:
        return
    doc = App.newDocument("Everyday", hidden=True, temp=True)
    try:
        obj = make(doc)
        doc.recompute()
        shape = obj.Shape if obj.isValid() else None
    except Exception:
        shape = None
    if shape is None or shape.isNull():
        result = "refused"
    elif abs(shape.Volume - volume) > tolerance * abs(volume):
        result = "wrong %.3f" % shape.Volume
        if not shape.isValid():
            result += ", invalid"
    elif not shape.isValid():
        result = "invalid"
    else:
        result = "right"
        try:
            shape.check(True)
        except Exception:
            result = "right, the deep check complains"
    App.closeDocument(doc.Name)
    results.append((name, command, "%.6f" % volume, result))


def of_shape(doc, shape):
    o = doc.addObject("Part::Feature", "Base")
    o.Shape = shape
    return o


def in_body(doc, shape):
    body = doc.addObject("PartDesign::Body", "Body")
    body.BaseFeature = of_shape(doc, shape)
    doc.recompute()
    return body


def dressed(command, name, shape, test, volume, **properties):
    kind = "Face" if command == "Thickness" else "Edge"

    def make(doc):
        body = in_body(doc, shape)
        o = body.newObject("PartDesign::" + command, command)
        subs = names(shape.Faces if kind == "Face" else shape.Edges, test, kind)
        if not subs:
            raise SystemExit("nothing picked for: " + name)
        o.Base = (body.Group[0], subs)
        for k, v in properties.items():
            setattr(o, k, v)
        return o

    judge(name, "PartDesign " + command, volume, make)


def fillet(name, shape, test, volume, radius):
    dressed("Fillet", name, shape, test, volume, Radius=radius)


def chamfer(name, shape, test, volume, size):
    dressed("Chamfer", name, shape, test, volume, Size=size)


def thickness(name, shape, z, wall, volume, inward=True):
    """The flat face at the height z is opened."""
    dressed("Thickness", name, shape, both(flat, at("Z", z)), volume, Value=wall, Reversed=inward)


def part(command, name, volume, **properties):
    def make(doc):
        o = doc.addObject("Part::" + command, command)
        for k, v in properties.items():
            setattr(o, k, of_shape(doc, v) if isinstance(v, Part.Shape) else v)
        return o

    judge(name, "Part " + command, volume, make)


# --- the shapes ------------------------------------------------------------------------


def box(x, y, z, px=0, py=0, pz=0):
    return Part.makeBox(x, y, z, V(px, py, pz))


def cyl(r, h, x=0, y=0, z=0):
    return Part.makeCylinder(r, h, V(x, y, z))


def prism(points, direction):
    points = [V(*p) for p in points]
    return Part.Face(Part.makePolygon(points + points[:1])).extrude(V(*direction))


def l_bar(tall):
    """10 wide, `tall` high, both legs 3 thick, 10 long along Y."""
    points = ((0, 0, 0), (10, 0, 0), (10, 0, 3), (3, 0, 3), (3, 0, tall), (0, 0, tall))
    return prism(points, (0, 10, 0))


def l_block(r):
    points = ((0, 0, 0), (20, 0, 0), (20, 5, 0), (5, 5, 0), (5, 15, 0), (0, 15, 0))
    s = prism(points, (0, 0, 8))
    return s.makeFillet(r, picked(s.Edges, both(along("z"), at("X", 5), at("Y", 5))))


SLAB = box(10, 4, 6)
SLAB_TOP = both(at("Z", 6), along("x"))
SQUARE = box(10, 10, 5)
HOLED = box(20, 20, 2, -10, -10).cut(cyl(3, 4, 0, 0, -1))
BOSS = box(40, 40, 4, -20, -20, -4).fuse(cyl(5, 4)).removeSplitter()
INNER = both(at("X", 3), at("Z", 3))
BLOCK = box(40, 30, 20)
FRONT = both(at("Y", 0), at("Z", 20))


def rounds():
    fillet(
        "one edge, round = the width of the face",
        SLAB,
        both(SLAB_TOP, at("Y", 0)),
        240 - Q * 160,
        4,
    )
    fillet("two edges, round = half the width", SLAB, SLAB_TOP, 240 - 2 * Q * 40, 2)
    fillet(
        "two edges, round a little under half the width",
        SLAB,
        SLAB_TOP,
        240 - 2 * Q * 1.99**2 * 10,
        1.99,
    )
    v = 34 * 24 * 6 + 116 * pi * 9 / 2 + 4 / 3 * pi * 27
    fillet("a plate's every edge, round = half its thickness", box(40, 30, 6), lambda e: True, v, 3)
    v = 800 - 2 * turned(lambda z: 4 - sqrt(1 - z * z), 0, 1)
    fillet("a hole's two rims, round = half the plate", HOLED, rim(3), v, 1)
    v = 800 - turned(lambda z: 5 - sqrt(4 - z * z), 0, 2)
    fillet("a hole's one rim, round = the plate", HOLED, both(rim(3), at("Z", 2)), v, 2)
    v = 125 * pi + 250 * pi / 3
    fillet("a disc's rim, round = its radius", cyl(5, 10), both(rim(5), at("Z", 10)), v, 5)
    v = turned(lambda z: 2 + sqrt(9 - z * z), 0, 3)
    fillet("a disc's rim, round = its height", cyl(5, 3), both(rim(5), at("Z", 3)), v, 3)
    v = 2 * turned(lambda z: 3 + sqrt(4 - z * z), 0, 2)
    fillet("a disc's two rims, round = half its height", cyl(5, 4), rim(5), v, 2)
    fillet("a square's four uprights, round = half its side", SQUARE, along("z"), 125 * pi, 5)
    v = 1000 - 2 * Q * 125
    fillet(
        "a bar's end, round = half its width", box(20, 10, 5), both(along("z"), at("X", 20)), v, 5
    )
    v = (
        6400
        + turned(lambda z: 7 - sqrt(4 - (2 - z) ** 2), 0, 2)
        + turned(lambda z: 3 + sqrt(4 - z * z), 0, 2)
    )
    fillet("a boss's rim and root, round = half its height", BOSS, rim(5), v, 2)
    v = 6400 + turned(lambda z: 9 - sqrt(16 - (4 - z) ** 2), 0, 4)
    fillet("a boss's root, round = its height", BOSS, both(rim(5), at("Z", 0)), v, 4)
    fillet("an inner corner, round = both its faces", l_bar(10), INNER, 510 + Q * 490, 7)
    fillet("an inner corner, round = its shorter face", l_bar(8), INNER, 450 + Q * 250, 5)


def pockets():
    """A square pocket of 20, its uprights rounded, in a block of 40 by 40 by 10."""

    def pocket(corner, depth, r):
        tool = box(20, 20, depth + 1, -10, -10, 10 - depth)
        tool = tool.makeFillet(corner, picked(tool.Edges, along("z")))
        half = 10 - corner

        def area(z):  # of the pocket at the height z over its floor
            reach = corner - r + (sqrt(r * r - (r - z) ** 2) if z < r else r)
            return 4 * half * half + 8 * half * reach + pi * reach * reach

        volume = 16000 - integral(area, 0, r) - (depth - r) * area(r)
        shape = box(40, 40, 10, -20, -20).cut(tool)
        inside = lambda e: max(abs(e.BoundBox.XMin), abs(e.BoundBox.YMin)) < 15
        return shape, both(at("Z", 10 - depth), inside), volume, r

    fillet("a pocket's floor, round = its corners'", *pocket(3, 5, 3))
    fillet("a pocket's floor, round under its corners'", *pocket(3, 5, 2))
    fillet("a pocket's floor, round = its depth", *pocket(6, 4, 4))


def holes_beside():
    """An edge along X, 40 long, with a hole 8 wide through the block 5 behind it."""
    tools = (
        ("round", cyl(4, 22, 20, 9, -1), lambda a: 8 * sin(a)),
        ("square", box(8, 8, 22, 16, 5, -1), lambda a: 8),
    )
    for size, how in ((5, "just touches"), (6, "runs into")):
        for what, tool, width in tools:

            def top(y):
                return 20 - size + sqrt(size * size - (size - y) ** 2) if y < size else 20

            if what == "round" and how == "runs into":
                continue  # a choice, not a figure: README, "Left out"
            v = 24000 - Q * size * size * 40 - hole_under(top, width)
            name = "an edge beside a %s hole, round %s it" % (what, how)
            fillet(name, BLOCK.cut(tool), FRONT, v, size)
    what, tool, width = tools[0]
    for size, how in ((5, "just touches"), (6, "runs into")):
        v = 24000 - size * size / 2 * 40 - hole_under(lambda y: min(20, 20 - size + y), width)
        name = "an edge beside a round hole, chamfer %s it" % how
        chamfer(name, BLOCK.cut(tool), FRONT, v, size)


def chamfers():
    chamfer("one edge, chamfer = the width of the face", SLAB, both(SLAB_TOP, at("Y", 0)), 160, 4)
    chamfer("two edges, chamfer = half the width", SLAB, SLAB_TOP, 200, 2)
    chamfer("an inner corner, chamfer = both its faces", l_bar(10), INNER, 755, 7)
    chamfer("a hole's two rims, chamfer = half the plate", HOLED, rim(3), 800 - pi * 74 / 3, 1)
    chamfer(
        "a hole's one rim, chamfer = the plate",
        HOLED,
        both(rim(3), at("Z", 2)),
        800 - pi * 98 / 3,
        2,
    )
    v = 125 * pi + 125 * pi / 3
    chamfer("a disc's rim, chamfer = its radius", cyl(5, 10), both(rim(5), at("Z", 10)), v, 5)
    chamfer("a disc's rim, chamfer = its height", cyl(5, 3), both(rim(5), at("Z", 3)), 39 * pi, 3)
    chamfer("a square's four uprights, chamfer = half its side", SQUARE, along("z"), 250, 5)


def walls():
    """Thickness, the top open."""
    whole = box(20, 14, 10)
    uprights = along("z")
    bottom = at("Z", 0)
    tests = (
        ("uprights", uprights, True, False),
        ("bottom edges", bottom, False, True),
        ("uprights and bottom edges", lambda e: uprights(e) or bottom(e), True, True),
    )
    for what, test, up, low in tests:
        shape = whole.makeFillet(2, picked(whole.Edges, test))
        for wall, how in (
            (1.5, "a wall under it"),
            (2, "the wall as thick"),
            (3, "a thicker wall"),
        ):
            hollow = tray(20 - 2 * wall, 14 - 2 * wall, 10 - wall, max(0, 2 - wall), up, low)
            name = "a box, its %s rounded by 2, %s" % (what, how)
            thickness(name, shape, 10, wall, tray(20, 14, 10, 2, up, low) - hollow)
    cup = cyl(10, 20)
    cup = cup.makeFillet(2, picked(cup.Edges, both(rim(10), at("Z", 0))))
    v = turned(lambda z: 8 + sqrt(4 - (2 - z) ** 2), 0, 2) + 1800 * pi - 64 * 18 * pi
    thickness("a cup, its foot rounded by 2, the wall as thick", cup, 20, 2, v)
    thickness("a box, wall = half its width: nothing hollow", box(10, 8, 6), 6, 4, 480)
    thickness("a box, wall = its height: nothing hollow", box(20, 20, 4), 4, 4, 1600)
    thickness("a disc, wall = its radius: nothing hollow", cyl(5, 10), 10, 5, 250 * pi)
    v = 8 * (grown_l(2, 2) - grown_l(0, 2)) + integral(lambda t: grown_l(sqrt(4 - t * t), 2), 0, 2)
    thickness(
        "an L, its inner corner rounded by 2, a wall of 2 outside", l_block(2), 8, 2, v, False
    )


def offsets():
    plate = box(20, 20, 4, -10, -10).cut(cyl(3, 6, 0, 0, -1))
    for g, how in ((2.0, "less than"), (3.0, "="), (4.0, "more than")):
        name = "a drilled plate, grown by %s the hole's radius" % how
        part("Offset", name, grown_drilled_plate(g), Source=plate, Value=g)
    for g, how in ((4.0, "="), (5.0, "more than")):
        name = "an L, grown by %s its inner round" % how
        part("Offset", name, grown_l_block(g, 4, 8), Source=l_block(4), Value=g)
    whole = box(20, 14, 10)
    shape = whole.makeFillet(2, picked(whole.Edges, along("z")))
    part("Offset", "a box, shrunk by = its uprights' round", 960, Source=shape, Value=-2.0)
    part("Offset", "a box, shrunk by more than its uprights' round", 448, Source=shape, Value=-3.0)
    shape = whole.makeFillet(2, whole.Edges)
    part("Offset", "a box, shrunk by = every edge's round", 960, Source=shape, Value=-2.0)
    v = 960 + 2 * 316 + 32 * pi + 4 / 3 * pi
    part("Offset", "a box, shrunk by less than every edge's round", v, Source=shape, Value=-1.0)


def leaning():
    """A block 30 by 10, its four sides leaning in by 1 in 2: they meet at the height 10."""
    angle = degrees(atan(0.5))
    profile = Part.Face(Part.makePolygon([V(0, 0), V(30, 0), V(30, 10), V(0, 10), V(0, 0)]))
    heights = (
        (9, "stop short of meeting", 300 * 9 - 20 * 81 + 243),
        (10, "meet at the top", 4000 / 3),
        (12, "meet below the top", 4000 / 3),
    )
    for h, how, v in heights:
        shape = box(30, 10, h)

        def make(doc):
            body = in_body(doc, shape)
            o = body.newObject("PartDesign::Draft", "Draft")
            base = body.Group[0]
            upright = lambda f: abs(f.normalAt(0, 0).z) < 1e-6
            o.Base = (base, names(shape.Faces, upright, "Face"))
            o.NeutralPlane = (base, names(shape.Faces, at("Z", 0), "Face"))
            o.Angle = angle
            return o

        judge("a draft whose sides " + how, "PartDesign Draft", v, make)
        up = dict(DirMode="Custom", Dir=V(0, 0, 1), LengthFwd=h, Solid=True, TaperAngle=-angle)
        part("Extrusion", "a taper whose sides " + how, v, Base=profile, **up)


def touching():
    def cut(name, a, b, v):
        part("Cut", name, v, Base=a, Tool=b)

    def fuse(name, a, b, v):
        part("Fuse", name, v, Base=a, Tool=b)

    cut("a hole that touches the side", SQUARE, cyl(3, 7, 3, 5, -1), 500 - 45 * pi)
    cut("a hole as wide as the bar", box(20, 10, 5), cyl(5, 7, 10, 5, -1), 1000 - 125 * pi)
    first = box(20, 20, 5).cut(cyl(3, 7, 7, 10, -1))
    cut("a second hole that touches the first", first, cyl(3, 7, 13, 10, -1), 2000 - 90 * pi)
    cut(
        "a cone whose tip touches the far face",
        box(10, 10, 5),
        Part.makeCone(3, 0, 5, V(5, 5, 0)),
        500 - 15 * pi,
    )
    cut(
        "a groove as wide as the ring in it",
        cyl(8, 4, 0, 0, -4),
        Part.makeTorus(6, 2),
        256 * pi - 24 * pi**2,
    )
    pipe = Part.makeCylinder(5, 40, V(-20, 0, 0), V(1, 0, 0))
    fuse("two equal pipes crossing", pipe, cyl(5, 40, 0, 0, -20), 2000 * pi - 2000 / 3)
    fuse("two equal pipes, a T", pipe, cyl(5, 20), 1500 * pi - 1000 / 3)
    fuse(
        "a pipe and a ball of its radius at its end",
        cyl(5, 10),
        Part.makeSphere(5, V(0, 0, 10)),
        1000 * pi / 3,
    )
    # what they share: over each point of the pipe's disc, the height of the ball, in
    # rings about the pipe's axis, which is 3 from the ball's centre
    n = 1500
    h = 2.0 / n
    shared = 0.0
    for i in range(n):  # rings about the pipe's axis
        r = (i + 0.5) * h
        ring = sum(
            sqrt(max(0.0, 25 - 9 - r * r - 6 * r * cos((k + 0.5) * pi / 400))) for k in range(400)
        )
        shared += 2 * r * h * 2 * ring * pi / 400
    v = 500 * pi / 3 + 80 * pi - shared
    fuse("a pipe through a ball, touching it inside", Part.makeSphere(5), cyl(2, 20, 3, 0, -10), v)
    fuse("a disc on a box as wide as it", SQUARE, cyl(5, 5, 5, 5, 5), 500 + 125 * pi)
    fuse(
        "a ring and a pipe that touches it inside",
        Part.makeTorus(6, 2),
        cyl(4, 10, 0, 0, -5),
        48 * pi**2 + 160 * pi,
    )


def turned_and_swept():
    circle = Part.Face(Part.Wire(Part.Circle(V(3, 0, 0), V(0, 1, 0), 3).toShape()))
    v = 54 * pi**2
    part(
        "Revolution",
        "a circle that touches the axis, turned",
        v,
        Source=circle,
        Axis=V(0, 0, 1),
        Angle=360.0,
        Solid=True,
    )

    def sweep(name, edges, profile, volume, frenet=False):
        def make(doc):
            path = of_shape(doc, Part.Wire(edges))
            o = doc.addObject("Part::Sweep", "Sweep")
            o.Sections = [of_shape(doc, profile)]
            o.Spine = (path, ["Edge%d" % i for i in range(1, len(path.Shape.Edges) + 1)])
            o.Solid = True
            o.Frenet = frenet
            return o

        judge(name, "Part Sweep", volume, make, APPROXIMATED)

    pipe = Part.Wire(Part.Circle(V(), V(1, 0, 0), 3).toShape())
    for r, how in ((4, "wider than"), (3, "=")):
        c = cos(pi / 4)
        edges = [
            Part.LineSegment(V(0, 0, 0), V(10, 0, 0)).toShape(),
            Part.Arc(V(10, 0, 0), V(10 + r * c, r - r * c, 0), V(10 + r, r, 0)).toShape(),
            Part.LineSegment(V(10 + r, r, 0), V(10 + r, r + 10, 0)).toShape(),
        ]
        sweep("a pipe, its bend %s its radius" % how, edges, pipe, 9 * pi * (20 + r * pi / 2))
    for pitch, how in ((3, "clear of each other"), (2.05, "nearly touching"), (2, "touching")):
        helix = Part.makeHelix(pitch, 3 * pitch, 8)
        wire = Part.Wire(Part.Circle(V(8, 0, 0), V(0, 16 * pi, pitch), 1).toShape())
        sweep(
            "a spring, its turns " + how,
            helix.Edges,
            wire,
            pi * 3 * sqrt((16 * pi) ** 2 + pitch**2),
            True,
        )


# --- the table -------------------------------------------------------------------------


def read_table():
    rows = {}
    with open(TABLE, encoding="ascii") as f:
        for line in f:
            if not line.startswith("#") and line.strip():
                cells = line.rstrip("\n").split("\t")
                rows[cells[0]] = dict(
                    command=cells[1], volume=cells[2], upstream=cells[3], fork=cells[4]
                )
    rows.pop("shape", None)
    return rows


def main():
    for group in (
        rounds,
        pockets,
        holes_beside,
        chamfers,
        walls,
        offsets,
        leaning,
        touching,
        turned_and_swept,
    ):
        group()
    out = os.environ.get("EVERYDAY_OUT")
    if out:
        with open(out, "w", encoding="ascii") as f:
            f.writelines("\t".join(r) + "\n" for r in results)
    fork = Part.hasOCCTFunction("TKBRep", "SetFuncShowTopoShape")
    against = os.environ.get("EVERYDAY_AGAINST") or ("fork" if fork else "upstream")
    table = read_table() if os.path.exists(TABLE) else {}
    count = {}
    lost = 0
    for name, command, volume, result in results:
        word = result.split()[0].rstrip(",")
        count[word] = count.get(word, 0) + 1
        before = table.get(name, {}).get(against, "not in the table")
        if result == before:
            continue
        was = before.split()[0].rstrip(",")
        bad = (was == "right" and word != "right") or (word == "wrong" and was != "wrong")
        lost += bad
        gain = word == "right" and was != "right"
        mark = "LOST" if bad else "gained" if gain else "other"
        print("%-6s %s (%s, %s): %s, was: %s" % (mark, name, command, volume, result, before))
    if not ONLY:
        for name in table:
            if name not in [r[0] for r in results]:
                lost += 1
                print("LOST   %s: in the table and not made" % name)
    kernel = "the fork" if fork else "another OCCT"
    print(
        "%d shapes on %s, against the column %s:" % (len(results), kernel, against),
        ", ".join(
            "%d %s" % (count[k], k) for k in ("right", "refused", "invalid", "wrong") if k in count
        ),
    )
    print("OK" if not lost else "%d LOST" % lost)
    sys.stdout.flush()
    return 1 if lost else 0


status = main()
sys.stdout.flush()
os._exit(status)
