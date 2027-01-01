# two_walls.py: the wall of a thick solid inward by either convention at an edge where the removed
# face runs smoothly into a face that stays, from the shape alone: no offset is asked of the kernel,
# only cuts of flat faces in a plane of symmetry (README.md sec 133).
#   tubes   the points of the part nearer than the wall to a face that stays (at a square edge of
#           the removed face the wall ends at that face's surface carried on, as a thick solid's
#           does)
#   led on  those, and the points nearer than the wall to a face that stays carried on along its
#           own line or circle over an edge where it runs smoothly into the removed face
# The shapes are prisms (the plane across them; the two ends are walls whole), turned about an axis
# (a half plane through it; the volume by the faces' centres), or a plate with something turned on
# it (the column of radius 9 about the axis so, the plate outside it by its formula).
# Run in FreeCADCmd. env CASES "shape:face:wall;..." (this file's own when unset), OUT a file.
import math
import os
import sys

import FreeCAD
import Part

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from shapes import SHAPES as _SHAPES  # noqa: E402

V = FreeCAD.Vector


def _pocket(floor, mouth):
    # the boss inside out: a round pocket of radius 6 in a plate 30 x 30 x 10
    s = Part.makeBox(30, 30, 10).cut(Part.makeCylinder(6, 6, V(15, 15, 4)))
    for z in ([4.0] if floor else []) + ([10.0] if mouth else []):
        s = s.makeFillet(
            2,
            [
                e
                for e in s.Edges
                if type(e.Curve).__name__ == "Circle"
                and abs(e.BoundBox.ZMin - z) < 1e-9
                and abs(e.BoundBox.ZMax - z) < 1e-9
            ],
        )
    return s


SHAPES = dict(_SHAPES)
SHAPES.update(
    {
        "pocket_floor": lambda: _pocket(True, False),
        "pocket_mouth": lambda: _pocket(False, True),
        "pocket_both": lambda: _pocket(True, True),
    }
)
SYM = {
    "capsule": ("axis", 0, 0),
    "cyl_top": ("axis", 0, 0),
    "cyl_both": ("axis", 0, 0),
    "boss_fillet": ("plate", 15, 15, 5),
    "boss_fillet_both": ("plate", 15, 15, 5),
    "pocket_mouth": ("plate", 15, 15, 10),
    "pocket_floor": ("plate", 15, 15, 10),
    "pocket_both": ("plate", 15, 15, 10),
    "box_top1": ("prism", "y"),
    "box_top2": ("prism", "y"),
    "box_upright4": ("prism", "z"),
    "lbracket": ("prism", "z"),
    "wedge_fillet": ("prism", "z"),
}
# the probe's runs that moved with sec 133, the boss and the pocket
CASES = (
    "capsule:2:0.5;capsule:2:1;cyl_top:2:0.5;cyl_both:2:0.5;cyl_both:3:0.5;box_top1:3:0.5;"
    "box_top2:3:0.5;box_top2:7:0.5;box_upright4:3:0.5;box_upright4:3:1;lbracket:3:0.5;"
    "wedge_fillet:3:0.5;wedge_fillet:3:1;boss_fillet:7:0.5;boss_fillet:7:1;boss_fillet:1:0.5;"
    "boss_fillet_both:1:0.5;pocket_floor:1:0.5;pocket_floor:1:1;pocket_mouth:7:0.5"
)


def face_of(points):
    return Part.Face(Part.makePolygon(points + points[:1]))


def disc(p, t, n):
    return Part.Face(Part.Wire(Part.makeCircle(t, p, n)))


def sector(c, a, m, b, r0, r1):
    # between the radii r0 < r1 about c, from the direction of a over that of m to that of b
    def at(x, r):
        d = x - c
        return c + d * (r / d.Length)

    outer = Part.Arc(at(a, r1), at(m, r1), at(b, r1)).toShape()
    if r0 > 1e-9:
        inner = Part.Arc(at(b, r0), at(m, r0), at(a, r0)).toShape()
        return Part.Face(
            Part.Wire(
                [
                    outer,
                    Part.makeLine(at(b, r1), at(b, r0)),
                    inner,
                    Part.makeLine(at(a, r0), at(a, r1)),
                ]
            )
        )
    return Part.Face(Part.Wire([outer, Part.makeLine(at(b, r1), c), Part.makeLine(c, at(a, r1))]))


def turned(d, n, angle):
    return FreeCAD.Rotation(n, math.degrees(angle)).multVec(d)


def reckon(name, fi, t):
    s = SHAPES[name]()
    rem = s.Faces[fi - 1]
    shell = s.Shells[0]
    bb = s.BoundBox
    sym = SYM[name]
    if sym[0] == "prism":
        if sym[1] == "z":
            mid = (bb.ZMin + bb.ZMax) / 2
            length = bb.ZLength
            n = V(0, 0, 1)
            cutter = face_of(
                [
                    V(bb.XMin - 1, bb.YMin - 1, mid),
                    V(bb.XMax + 1, bb.YMin - 1, mid),
                    V(bb.XMax + 1, bb.YMax + 1, mid),
                    V(bb.XMin - 1, bb.YMax + 1, mid),
                ]
            )
        else:
            mid = (bb.YMin + bb.YMax) / 2
            length = bb.YLength
            n = V(0, 1, 0)
            cutter = face_of(
                [
                    V(bb.XMin - 1, mid, bb.ZMin - 1),
                    V(bb.XMax + 1, mid, bb.ZMin - 1),
                    V(bb.XMax + 1, mid, bb.ZMax + 1),
                    V(bb.XMin - 1, mid, bb.ZMax + 1),
                ]
            )
        arm = lambda p: 1.0
    else:
        cx, cy = sym[1], sym[2]
        rmax = 9.0 if sym[0] == "plate" else bb.XMax - cx + 1
        n = V(0, 1, 0)
        cutter = face_of(
            [
                V(cx, cy, bb.ZMin - 1),
                V(cx + rmax, cy, bb.ZMin - 1),
                V(cx + rmax, cy, bb.ZMax + 1),
                V(cx, cy, bb.ZMax + 1),
            ]
        )
        arm = lambda p: 2 * math.pi * (p.x - cx)
    S = s.common(cutter)

    def weigh(x):
        return sum(f.Area * arm(f.CenterOfMass) for f in x.Faces)

    kept, gone = [], []
    for e in S.Edges:
        a, b = e.ParameterRange
        m = Part.Vertex(e.valueAt((a + b) / 2))
        if shell.distToShape(m)[0] > 1e-7:
            continue
        (gone if rem.distToShape(m)[0] < 1e-7 else kept).append(e)
    strips, more = [], []
    for e in kept:
        a, b = e.ParameterRange
        p, q, m = e.valueAt(a), e.valueAt(b), e.valueAt((a + b) / 2)
        kind = type(e.Curve).__name__
        if kind == "Line":
            d = q - p
            d = d * (1 / d.Length)
            w = n.cross(d)
            strips.append(face_of([p + w * t, q + w * t, q - w * t, p - w * t]))
        elif kind == "Circle":
            c, r = e.Curve.Center, e.Curve.Radius
            strips.append(sector(c, p, m, q, r - t, r + t))
        else:
            raise RuntimeError("an edge of the section is a " + kind)
        for v, other in ((p, q), (q, p)):
            # at an end on the removed face: round the end where the two run smoothly into each
            # other (the tube), and nothing where they stand square -- the wall ends at the
            # removed face's surface carried on
            sharp = False
            for g in gone:
                ga, gb = g.ParameterRange
                for gp in (ga, gb):
                    if g.valueAt(gp).distanceToPoint(v) > 1e-7:
                        continue
                    ang = e.tangentAt(a if v is p else b).getAngle(g.tangentAt(gp))
                    if min(ang, math.pi - ang) > 0.2:
                        if abs(ang - math.pi / 2) > 0.01:
                            raise RuntimeError(
                                "a sharp edge of the removed face that is not square"
                            )
                        sharp = True
            if not sharp:
                strips.append(disc(v, t, n))
            for g in gone:
                ga, gb = g.ParameterRange
                for gp in (ga, gb):
                    if g.valueAt(gp).distanceToPoint(v) > 1e-7:
                        continue
                    tv = e.tangentAt(a if v is p else b)
                    ang = tv.getAngle(g.tangentAt(gp))
                    if min(ang, math.pi - ang) > 0.2:
                        continue
                    if kind == "Line":
                        d = v - other
                        d = d * (1 / d.Length)
                        w = n.cross(d)
                        far = v + d * (25 * t)
                        more.append(face_of([v + w * t, far + w * t, far - w * t, v - w * t]))
                    else:
                        c, r = e.Curve.Center, e.Curve.Radius
                        sgn = 1.0 if (m - c).cross(v - c).dot(n) > 0 else -1.0
                        on = min(25 * t / r, math.pi / 2)
                        more.append(
                            sector(
                                c,
                                v,
                                c + turned(v - c, n, sgn * on / 2),
                                c + turned(v - c, n, sgn * on),
                                r - t,
                                r + t,
                            )
                        )
    hollow = S.cut(strips)
    hollow_led = S.cut(strips + more) if more else hollow
    part, tube, led = weigh(S), weigh(S) - weigh(hollow), weigh(S) - weigh(hollow_led)
    if sym[0] == "prism":
        ends = part * 2 * t
        return (
            s.Volume,
            part * length,
            tube * (length - 2 * t) + ends,
            led * (length - 2 * t) + ends,
            len(more),
        )
    if sym[0] == "plate":
        h = sym[3]  # the plate's height: outside the column of radius 9 it is a plate's wall
        rest = 30 * 30 * h - math.pi * 81 * h
        shell_out = (30 * 30 * h - (30 - 2 * t) ** 2 * (h - 2 * t)) - math.pi * 81 * 2 * t
        if type(rem.Surface).__name__ == "Plane" and abs(rem.BoundBox.ZMin - h) < 1e-9:
            # the plate's top is the removed face: outside the column the floor and the four
            # sides alone
            shell_out = (30 * 30 * h - (30 - 2 * t) ** 2 * (h - t)) - math.pi * 81 * t
        return s.Volume, part + rest, shell_out + tube, shell_out + led, len(more)
    return s.Volume, part, tube, led, len(more)


out = open(os.environ["OUT"], "a") if os.environ.get("OUT") else None
for c in os.environ.get("CASES", CASES).split(";"):
    name, fi, t = c.split(":")
    try:
        vol, part, tube, led, nb = reckon(name, int(fi), float(t))
        line = (
            "%s f%s -%s | part %.4f by the section %.4f | tubes %.4f | led on %.4f"
            " | carried on at %d ends" % (name, fi, t, vol, part, tube, led, nb)
        )
    except Exception as x:
        line = "%s f%s -%s | FAILED %s" % (name, fi, t, x)
    if out:
        out.write(line + "\n")
        out.flush()
    print("WALLS " + line)
