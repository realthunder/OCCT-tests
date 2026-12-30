# shrunk.py -- plain offsets of solids of which a part runs out of room
# (README.md secs 124 and 125): inward a face that shrinks to a ridge and
# beyond, an arm, a fin, a post or a whole axis that has less room than the
# offset; outward a slot and a pocket whose walls pass each other. For the
# convex shapes the right answer is worked here without an offset: the planes
# moved inward and cut again, the corners by three planes at a time, the
# volume by the faces -- arithmetic only; for the slot and the pocket with the
# Intersection join the block grown, less what is left of the slot. A run of
# FreeCADCmd:
#   OUT    the file the lines go to (standard output if unset)
#   SHAPE  a part of a name: those shapes only
# A line a run:
#   <shape> <offset> <join> | <answer> | <exact figure, or -> | <verdict>
# join: arc, inter (Intersection), with +I where every pair of faces is
# intersected. answer: "<volume> valid|INVALID <type>", "refused". verdict:
# right, WRONG, "refused, <figure> is right", "refused, rightly", "ANSWER
# WHERE NOTHING IS LEFT", or "-" where there is no exact figure.
import itertools
import math
import os
import sys

import FreeCAD as App
import Part


def _sub(a, b):
    return tuple(x - y for x, y in zip(a, b))


def _dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def planes(faces, inner):
    """The planes of the faces (corner lists), their normals away from inner."""
    result = []
    for f in faces:
        a, b, c = f[:3]
        n = _cross(_sub(b, a), _sub(c, a))
        length = math.sqrt(_dot(n, n))
        n = tuple(x / length for x in n)
        d = -_dot(n, a)
        if _dot(n, inner) + d > 0:
            n, d = tuple(-x for x in n), -d
        result.append((n, d))
    return result


def shrunk_volume(faces, inner, t):
    """The volume of the convex solid of the faces with every plane moved t inward."""
    moved = [(n, d + t) for n, d in planes(faces, inner)]
    corners = []
    for (n1, d1), (n2, d2), (n3, d3) in itertools.combinations(moved, 3):
        det = _dot(n1, _cross(n2, n3))
        if abs(det) < 1e-12:
            continue
        x = tuple(
            (-d1 * c1 - d2 * c2 - d3 * c3) / det
            for c1, c2, c3 in zip(_cross(n2, n3), _cross(n3, n1), _cross(n1, n2))
        )
        if all(_dot(n, x) + d <= 1e-9 for n, d in moved):
            corners.append(x)
    if len(corners) < 4:
        return 0.0
    centre = tuple(sum(v[i] for v in corners) / len(corners) for i in range(3))
    total = 0.0
    for n, d in moved:
        on = [v for v in corners if abs(_dot(n, v) + d) < 1e-7]
        if len(on) < 3:
            continue
        fc = tuple(sum(v[i] for v in on) / len(on) for i in range(3))
        u = _sub(on[0], fc)
        lu = math.sqrt(_dot(u, u))
        if lu < 1e-12:
            continue
        u = tuple(x / lu for x in u)
        w = _cross(n, u)
        on.sort(key=lambda v: math.atan2(_dot(_sub(v, fc), w), _dot(_sub(v, fc), u)))
        area = sum(
            _dot(n, _cross(_sub(on[k], fc), _sub(on[(k + 1) % len(on)], fc))) / 2
            for k in range(len(on))
        )
        total += abs(area) * abs(_dot(n, centre) + d) / 3
    return total


def polytope(faces):
    s = Part.Solid(
        Part.Shell(
            [Part.Face(Part.makePolygon([App.Vector(*p) for p in f + f[:1]])) for f in faces]
        )
    )
    if s.Volume < 0:
        s.reverse()
    return s


def prism_faces(points, h):
    lo = [(x, y, 0) for x, y in points]
    hi = [(x, y, h) for x, y in points]
    n = len(points)
    return [lo, hi] + [[lo[i], lo[(i + 1) % n], hi[(i + 1) % n], hi[i]] for i in range(n)]


def frustum_faces(a, b, h, deg):
    d = h * math.tan(math.radians(deg))
    lo = [(a, -b, 0), (a, b, 0), (-a, b, 0), (-a, -b, 0)]
    hi = [(a - d, -(b - d), h), (a - d, b - d, h), (-(a - d), b - d, h), (-(a - d), -(b - d), h)]
    return [lo, hi] + [[lo[i], lo[(i + 1) % 4], hi[(i + 1) % 4], hi[i]] for i in range(4)]


def box(x0, y0, z0, x1, y1, z1):
    return Part.makeBox(x1 - x0, y1 - y0, z1 - z0, App.Vector(x0, y0, z0))


def one_solid(shape):
    shape = shape.removeSplitter()
    return shape.Solids[0] if len(shape.Solids) == 1 else shape


def joined(a, b):
    return one_solid(a.fuse(b))


_BASE = [(10, -6, 0), (10, 6, 0), (-10, 6, 0), (-10, -6, 0)]
# name: (corner lists of a convex solid and a point inside it) -- exact figures
CONVEX = {
    "pyramid20x12x12": (
        [_BASE] + [[_BASE[i], _BASE[(i + 1) % 4], (0, 0, 12)] for i in range(4)],
        (0, 0, 3),
    ),
    "frustum24x16x20_15deg": (frustum_faces(12, 8, 20, 15), (0, 0, 5)),
    "frustum24x16x20_5deg": (frustum_faces(12, 8, 20, 5), (0, 0, 5)),
    "box20x12x6": (prism_faces([(0, 0), (20, 0), (20, 12), (0, 12)], 6), (10, 6, 3)),
    "box10": (prism_faces([(0, 0), (10, 0), (10, 10), (0, 10)], 10), (5, 5, 5)),
    "wedge_prism": (prism_faces([(0, 0), (20, 0), (0, 8)], 10), (3, 2, 5)),
    "hex_prism_thin": (
        prism_faces(
            [
                (10 * math.cos(math.radians(60 * i)), 4 * math.sin(math.radians(60 * i)))
                for i in range(6)
            ],
            10,
        ),
        (0, 0, 5),
    ),
    "trapezoid_prism": (prism_faces([(0, 0), (24, 0), (16, 5), (8, 5)], 10), (12, 2, 5)),
}
# name: a function that makes the solid -- no exact figure here
OTHERS = {
    "L_prism_arm3": lambda: polytope(
        prism_faces([(0, 0), (20, 0), (20, 3), (8, 3), (8, 14), (0, 14)], 10)
    ),
    "T_prism_stem2": lambda: polytope(
        prism_faces([(0, 0), (20, 0), (20, 6), (11, 6), (11, 16), (9, 16), (9, 6), (0, 6)], 10)
    ),
    "step_block_step2": lambda: joined(box(0, 0, 0, 20, 12, 8), box(0, 0, 8, 6, 12, 10)),
    "block_with_fin2": lambda: joined(box(0, 0, 0, 20, 12, 8), box(9, 0, 8, 11, 12, 16)),
    "block_with_post_r1.5": lambda: joined(
        box(0, 0, 0, 20, 12, 8), Part.makeCylinder(1.5, 8, App.Vector(10, 6, 8))
    ),
    "cylinder_r5_h3": lambda: Part.makeCylinder(5, 3),
    "cone_r6_h10": lambda: Part.makeCone(6, 0, 10),
}
# name: (a function that makes the solid, the exact volume grown by t with the
# Intersection join) -- outward: 2 wide, the walls pass each other from 1 on
_GROWN = lambda t: (20 + 2 * t) * (12 + 2 * t) * (8 + 2 * t)
OUTWARD = {
    "block_slot2_through": (
        lambda: one_solid(box(0, 0, 0, 20, 12, 8).cut(box(9, -1, 4, 11, 13, 9))),
        lambda t: _GROWN(t) - (max(2 - 2 * t, 0) * (12 + 2 * t) * 4),
    ),
    "block_pocket2_blind": (
        lambda: one_solid(box(0, 0, 0, 20, 12, 8).cut(box(9, 3, 4, 11, 9, 9))),
        lambda t: _GROWN(t) - (max(2 - 2 * t, 0) * (6 - 2 * t) * 4),
    ),
}
DEPTHS = (0.5, 1.2, 1.6, 2.2, 2.6, 3.2, 4.0, 5.5)
HEIGHTS = (0.5, 0.9, 1.2, 1.6, 2.2)
WAYS = (("arc", 0, False), ("inter", 2, False), ("arc+I", 0, True), ("inter+I", 2, True))


def main():
    only = os.environ.get("SHAPE", "")
    out = open(os.environ["OUT"], "w") if os.environ.get("OUT") else sys.stdout
    makers = {n: (lambda f=f: polytope(f)) for n, (f, _) in CONVEX.items()}
    makers.update(OTHERS)
    makers.update({n: m for n, (m, _) in OUTWARD.items()})
    for name, make in makers.items():
        if only and only not in name:
            continue
        for t in HEIGHTS if name in OUTWARD else DEPTHS:
            value = t if name in OUTWARD else -t
            for way, join, inter in WAYS:
                exact = (
                    shrunk_volume(CONVEX[name][0], CONVEX[name][1], t) if name in CONVEX else None
                )
                if name in OUTWARD and join == 2:
                    exact = OUTWARD[name][1](t)
                try:
                    r = make().makeOffsetShape(value, 1e-7, inter, False, 0, join)
                    volume = r.Volume if r.ShapeType in ("Solid", "Compound", "CompSolid") else None
                    answer = "%s %s %s" % (
                        "%.4f" % volume if volume is not None else "no solid",
                        "valid" if r.isValid() else "INVALID",
                        r.ShapeType,
                    )
                    if not r.Solids:
                        volume = None
                except Exception:
                    r, volume, answer = None, None, "refused"
                if exact is None:
                    verdict = "-"
                elif r is None:
                    verdict = (
                        "refused, rightly" if exact < 1e-6 else "refused, %.4f is right" % exact
                    )
                elif exact < 1e-6:
                    verdict = "ANSWER WHERE NOTHING IS LEFT"
                elif (
                    volume is not None
                    and r.isValid()
                    and abs(volume - exact) <= 1e-4 * max(1.0, exact)
                ):
                    verdict = "right"
                else:
                    verdict = "WRONG"
                out.write(
                    "%s %g %s | %s | %s | %s\n"
                    % (
                        name,
                        value,
                        way,
                        answer,
                        "%.4f" % exact if exact is not None else "-",
                        verdict,
                    )
                )
                out.flush()
    out.close()


main()
os._exit(0)
