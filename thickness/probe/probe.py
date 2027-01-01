# probe.py -- plain shapes with blends (shapes.py), every face removed in turn,
# 0.5 and 1 either way (README.md sec 78). One shape a run:
#   SHAPE  its name in shapes.py      OUT    the file the lines go to
#   JOINS  "0 2" (Arc, Intersection)   TOL    the thickness' tolerance, 1e-7
#   N      points an Arc result is read by, 400 (0: not read)
#   SKIP   "tag;tag": runs to leave out (one that does not return)
#   ONLY   "tag;tag": the runs to make, and no other ("box_all12 f20 +0.15 j0")
#   SET    2: the shapes of shapes2.py     INTER  1: with every pair of faces intersected
#   THICK_FIX_LEVEL  the fork's offset fix level the runs are made at (0)
#   TS     the thicknesses, "0.5 -0.5 1 -1"
#   TURN   1: every shape turned half round an axis and moved (a location on it)
# An Arc result is read by random points in the shape's box: in the wall where
# on the right side of the part and nearer than the thickness to a face that
# stays. Not read: at an edge of the removed face its neighbour stands at an
# angle to (the wall ends flush there), and beyond the removed face's surface
# unless the nearest kept point is on a tangent edge of it (the tubes' lips).
# A run with wrong points says how many of them are off the lips ("off-lip"):
# their nearest kept point not on a tangent edge of the removed face, and the
# surface of the face beside such an edge, carried on, not within the
# thickness (at a mitre the nearest kept point is on the next fillet). A thick
# solid made without the tubes (README.md sec 100: the neighbour's offset
# carried on to the removed face, the wall cut off flush) differs from the
# reading at the lips alone, off-lip 0.
# Inward, a curved opening has no lips where the rule of README.md sec 133
# holds: the removed face is no plane, and at EVERY edge where it runs smoothly into a face that
# stays, that face's offset, carried on across the edge, comes to the removed
# face before it comes nearer than the thickness to another face that stays.
# led_on() asks that of the shape alone, by walking the carried-on surface,
# and the run is then read against the wall led on up to the opening and
# marked "led on"; where it does not hold, against the tubes, as before.
# The box's points find a lip by chance alone, so more are aimed there: beside every edge where
# the removed face runs smoothly into a face that stays, over the neighbour's surface carried on,
# through the tubes' lip and on into the strip that is wall only where the neighbour is carried
# on. They are read as the others and counted apart, at the end of the line: "lips N wrong M".
# The shape is made anew for every run and compared with itself after it.
import FreeCAD, Part, os, random, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from fix_level import from_env as _fix_level_from_env

_fix_level_from_env()  # THICK_FIX_LEVEL=<n>: the fork's offset fix level, 0 unset
from shapes import SHAPES
if os.environ.get("SET", "") == "2":
    from shapes2 import SHAPES
V = FreeCAD.Vector
if os.environ.get("TURN", "") == "1":
    # every shape turned half round and moved: a shape with a location
    def _turned(make):
        def made():
            s = make()
            s.rotate(V(0, 0, 0), V(0, 1, 0), 180)
            s.translate(V(1.3, -2.7, 0.9))
            return s
        return made
    SHAPES = {k: _turned(f) for k, f in SHAPES.items()}


def beyond(face, p):
    """Whether p lies on the outer side of the face's surface, carried on."""
    try:
        u, v = face.Surface.parameter(p)
        return (p - face.Surface.value(u, v)).dot(face.normalAt(u, v)) > 1e-9
    except Exception:
        return False


def led_on(rem, e, g, fi, t, beside):
    """Whether the offset of g by t inward, carried on across the edge e into the removed face
    rem, comes to rem before it comes nearer than t to another face that stays: walked from
    three points of e over g's surface, in steps of t / 8."""
    others = [f for i, f in enumerate(s.Faces) if i != fi and not f.isSame(g)]
    others = Part.Compound(others) if others else None
    a, b = e.ParameterRange
    for k in (0.25, 0.5, 0.75):
        u = a + (b - a) * k
        q = e.valueAt(u)
        nrm = g.normalAt(*g.Surface.parameter(q))
        w = nrm.cross(e.tangentAt(u))
        if w.Length < 1e-9:
            return False
        w.normalize()
        ahead = Part.Vertex(q + w * 1e-3)
        if rem.distToShape(ahead)[0] > g.distToShape(ahead)[0]:
            w = w * -1
        reached = False
        for _ in range(200):
            q = q + w * (t / 8)
            uv = g.Surface.parameter(q)
            q = g.Surface.value(*uv)
            n2 = g.Surface.normal(*uv)
            if n2.dot(nrm) < 0:
                n2 = n2 * -1
            nrm = n2
            w = w - nrm * w.dot(nrm)
            if w.Length < 1e-9:
                return False
            w.normalize()
            c = q - nrm * t
            if not solid.isInside(c, 1e-7, True):
                cv = Part.Vertex(c)
                reached = abs(rem.distToShape(cv)[0] - s.distToShape(cv)[0]) < 1e-6
                break
            if others is not None and others.distToShape(Part.Vertex(c))[0] < t - 1e-6:
                break
            if any(c.distanceToPoint(x.value(*x.parameter(c))) < t - 1e-6
                   for x in beside if x is not g.Surface and not same_surface(x, g.Surface, c)):
                break
        if not reached:
            return False
    return True


def same_surface(x, y, c):
    """Whether two surfaces are one at c: the point of each nearest c, and their normals."""
    try:
        ux, uy = x.parameter(c), y.parameter(c)
        return (x.value(*ux).distanceToPoint(y.value(*uy)) < 1e-6
                and abs(abs(x.normal(*ux).dot(y.normal(*uy))) - 1) < 1e-9)
    except Exception:
        return False


name = os.environ["SHAPE"]
joins = [int(x) for x in os.environ.get("JOINS", "0 2").split()]
n = int(os.environ.get("N", "400"))
TOL = float(os.environ.get("TOL", "1e-7"))
INTER = os.environ.get("INTER", "") == "1"
s = SHAPES[name]()


def deep(s):
    """What a run must leave as it found it: every edge of every face with its range, tolerance
    and pcurve's ends, the vertices (as many as there are, each with its tolerance), validity."""
    sig = []
    for f in s.Faces:
        for w in f.Wires:
            for e in w.Edges:
                c = f.curveOnSurface(e)
                pc = "none" if c is None else "%.6f %.6f %.5f %.5f %.5f %.5f" % (
                    c[1], c[2], c[0].value(c[1]).x, c[0].value(c[1]).y, c[0].value(c[2]).x,
                    c[0].value(c[2]).y)
                kind = "degenerated" if e.Degenerated else type(e.Curve).__name__
                sig.append("%s %.6f %.6f %.3g %s %s" % (kind, e.FirstParameter,
                                                        e.LastParameter, e.Tolerance,
                                                        e.Orientation, pc))
    sig.append(" ".join("%.3g" % v.Tolerance for v in s.Vertexes))
    sig.append("%s %.6f %d %d" % (s.isValid(), s.Volume, len(s.Edges), len(s.Faces)))
    return sig


skip = set(x.strip() for x in os.environ.get("SKIP", "").split(";") if x.strip())
only = set(x.strip() for x in os.environ.get("ONLY", "").split(";") if x.strip())
out = open(os.environ["OUT"], "w")
out.write("# %s faces %d valid %s vol %.4f\n" % (name, len(s.Faces), s.isValid(), s.Volume))
out.flush()
solid = s.Solids[0]


def read(r, fi, t):
    rem = s.Faces[fi]
    kept = Part.Compound([f for i, f in enumerate(s.Faces) if i != fi])
    sharp = []
    beside = []
    pairs = []
    for e in rem.Edges:
        for k, g in enumerate(s.Faces):
            if k == fi or not any(x.isSame(e) for x in g.Edges):
                continue
            a, b = e.ParameterRange
            q = e.valueAt((a + b) / 2)
            try:
                n1 = rem.normalAt(*rem.Surface.parameter(q))
                n2 = g.normalAt(*g.Surface.parameter(q))
                if n1.getAngle(n2) > 0.2:
                    sharp.append(e)
                else:
                    beside.append(g.Surface)
                    pairs.append((e, g))
            except Exception:
                pass
    smooth = [e for e in rem.Edges if not any(e.isSame(x) for x in sharp)]
    smooth = Part.Compound(smooth) if smooth else None
    sharp = Part.Compound(sharp) if sharp else None
    # (a removed plane keeps its tubes: the rule is for a curved opening)
    led = (t < 0 and bool(pairs) and type(rem.Surface).__name__ != "Plane"
           and all(led_on(rem, e, g, fi, abs(t), beside) for e, g in pairs))
    bb = s.BoundBox
    m = abs(t) + 0.5
    random.seed(11)
    bad = used = tries = offlip = 0
    first = ""
    rsols = r.Solids

    def verdict(p):
        """What is wanted at p and what the result has there, and whether p is at a lip; None
        where p is not read."""
        v = Part.Vertex(p)
        d = kept.distToShape(v)[0]
        if d > abs(t) + 0.3 or abs(d - abs(t)) < 0.03 or d < 0.03 or rem.distToShape(v)[0] < 0.03:
            return None
        if sharp is not None and abs(sharp.distToShape(v)[0] - d) < 1e-6:
            return None
        # beyond the removed face's surface the wall is cut off flush, but for the lips of the
        # tubes round its tangent edges: read there only where the nearest kept point is on one
        on_lip = smooth is not None and abs(smooth.distToShape(v)[0] - d) < 1e-6
        if t > 0 and beyond(rem, p) and not on_lip:
            return None
        inside = solid.isInside(p, 1e-6, True)
        want = (not inside and d < abs(t)) if t > 0 else (inside and d < abs(t))
        if led and on_lip:
            # no tube: the wall is what lies nearer than the thickness to the surface, carried
            # on, of a face beside the opening
            on = min(p.distanceToPoint(g.value(*g.parameter(p))) for g in beside)
            if abs(on - abs(t)) < 0.03:
                return None
            want = inside and on < abs(t)
        got = any(x.isInside(p, 1e-6, True) for x in rsols)
        return want, got, on_lip, d

    while used < n and tries < 60 * n:
        tries += 1
        p = V(random.uniform(bb.XMin - m, bb.XMax + m), random.uniform(bb.YMin - m, bb.YMax + m),
              random.uniform(bb.ZMin - m, bb.ZMax + m))
        read_at = verdict(p)
        if read_at is None:
            continue
        want, got, on_lip, d = read_at
        used += 1
        if want != got:
            bad += 1
            # at a lip: the nearest kept point on a tangent edge, or nearer than the thickness
            # to the surface, carried on, of the face beside one
            if not on_lip and not any(
                    p.distanceToPoint(g.value(*g.parameter(p))) < abs(t) for g in beside):
                offlip += 1
            if not first:
                first = " first (%.3f %.3f %.3f) kept %.3f want %s" % (p.x, p.y, p.z, d, want)
    # Aimed at the lips: the box's points find them by chance alone (a hexagon's six rounds, one
    # answer, had 3, 1, 0, 0, 2 and 0 of 400 wrong). Beside every edge where the removed face
    # runs smoothly into a face that stays, on the removed face's side of it: points over the
    # neighbour's surface carried on, at three depths within the thickness, from 0.3 to 2.1
    # thicknesses past the edge -- through the tubes' lip and on into the strip that is wall
    # only where the neighbour is carried on. Read as every other point.
    lips = lips_bad = 0
    for e, g in pairs:
        a, b = e.ParameterRange
        for k in (0.25, 0.5, 0.75):
            u = a + (b - a) * k
            q = e.valueAt(u)
            try:
                nrm = g.normalAt(*g.Surface.parameter(q))
                w = nrm.cross(e.tangentAt(u))
            except Exception:
                continue
            if w.Length < 1e-9:
                continue
            w.normalize()
            ahead = Part.Vertex(q + w * 1e-3)
            if rem.distToShape(ahead)[0] > g.distToShape(ahead)[0]:
                w = w * -1
            for deep in (0.3, 0.5, 0.7):
                for step in range(13):
                    p = q + w * ((0.3 + 0.15 * step) * abs(t)) + nrm * (deep * t)
                    read_at = verdict(p)
                    if read_at is None:
                        continue
                    lips += 1
                    if read_at[0] != read_at[1]:
                        lips_bad += 1
    return "%spoints %d wrong %d%s%s%s" % (
        "led on " if led else "", used, bad, " off-lip %d" % offlip if bad else "", first,
        " | lips %d wrong %d" % (lips, lips_bad) if pairs else "")


for fi in range(len(s.Faces)):
    for join in joins:
        for t in [float(x) for x in os.environ.get("TS", "0.5 -0.5 1 -1").split()]:
            tag = "%s f%d %+g j%d" % (name, fi + 1, t, join)
            if only and tag not in only:
                continue
            if tag in skip:
                out.write("%s | %s | HANG (skipped)\n" % (tag, type(s.Faces[fi].Surface).__name__))
                out.flush()
                continue
            s = SHAPES[name]()
            solid = s.Solids[0]
            before = deep(s)
            try:
                r = s.makeThickness([s.Faces[fi]], t, TOL, INTER, False, 0, join)
                if not r.isValid():
                    res = "INVALID vol %.4f" % r.Volume
                else:
                    res = "valid solids %d vol %.4f" % (len(r.Solids), r.Volume)
                    if join == 0 and n > 0:
                        res += " " + read(r, fi, t)
            except Exception as e:
                res = "REFUSED"
            if deep(s) != before:
                res += " INPUT-CHANGED"
            out.write("%s | %s | %s\n" % (tag, type(s.Faces[fi].Surface).__name__, res))
            out.flush()
out.write("# done\n"); out.close()
