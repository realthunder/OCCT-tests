# local06: BRepFill_Filling gives an edge a tolerance below its own pcurve's
# distance from it, see ../README.md.
# Run: FreeCADCmd local06_filling_tolerance.py   (one line per loop)
# The loop: two lines at z=0 (y=0, y=30, x 0..40) and two arcs in x=0 and
# x=40 rising h1 and h2 between them. local06_filling_loop_6_9.brep is the
# 6/9 loop as a compound of its four edges, in that order.
import os
import FreeCAD
import Part

V = FreeCAD.Vector
HERE = os.path.dirname(os.path.abspath(__file__))
N = 2000  # points along each pcurve


def loop(h1, h2):
    return [Part.LineSegment(V(0, 0, 0), V(40, 0, 0)).toShape(),
            Part.Arc(V(40, 0, 0), V(40, 15, h2), V(40, 30, 0)).toShape(),
            Part.LineSegment(V(0, 30, 0), V(40, 30, 0)).toShape(),
            Part.Arc(V(0, 0, 0), V(0, 15, h1), V(0, 30, 0)).toShape()]


def gaps(face):
    # each edge's tolerance, and how far its pcurve on the face gets from it
    res = []
    for e in face.Edges:
        pc, a, b = face.curveOnSurface(e)[:3]
        worst = 0.0
        for k in range(N + 1):
            uv = pc.value(a + (b - a) * k / N)
            worst = max(worst, e.distToShape(Part.Vertex(face.Surface.value(uv.x, uv.y)))[0])
        res.append((e.Tolerance, worst))
    return res


def check(shape):
    try:
        shape.check(True)
        return "clean"
    except Exception as ex:
        return "InvalidCurveOnSurface" if "InvalidCurveOnSurface" in str(ex) else str(ex)[:60]


def run(label, edges):
    mf = Part.BRepOffsetAPI.MakeFilling()  # OCCT's defaults, all edges bounds, C0
    for e in edges:
        mf.add(e, 0, True)
    mf.build()
    face = Part.Compound([mf.shape()]).Faces[0]
    g = gaps(face)
    over = sum(1 for t, w in g if w > t)
    print("%s: check %s; %d edge(s) whose pcurve is farther than its tolerance; (tol, gap): %s"
          % (label, check(face), over, ", ".join("(%.2e, %.2e)" % x for x in g)))
    return over


bad = 0
for h1, h2 in ((9, 9), (6, 9), (3, 9), (9, 3)):
    bad += run("arcs %d/%d" % (h1, h2), loop(h1, h2))
path = os.path.join(HERE, "local06_filling_loop_6_9.brep")
if os.path.exists(path):
    bad += run("local06_filling_loop_6_9.brep", Part.read(path).Edges)
print("local06: %s" % ("FAIL" if bad else "ok"))
