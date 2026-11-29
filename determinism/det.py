# Run by det.sh inside FreeCADCmd. SHAPE=<brep> OP=<name> OUT=<file>: one
# operation on one shape, and a digest of the result's faces, edges and
# vertices in the order the result holds them (area or length or point to
# 1e-6, tolerance, orientation), or "refused: ...". Two runs of the same
# input must write the same line.
import os, sys, hashlib
import FreeCAD as App, Part
s = Part.read(os.environ["SHAPE"]); op = os.environ["OP"]
bb = s.BoundBox; d = bb.DiagonalLength
def moved():
    c = s.copy(); c.translate(App.Vector(d * 0.137, d * 0.091, d * 0.053)); return c
def run():
    if op == "fillet": return s.makeFillet(d * 0.004, s.Edges[:3])
    if op == "chamfer": return s.makeChamfer(d * 0.004, s.Edges[:3])
    if op == "thickness": return s.makeThickness(s.Faces[:2], -d * 0.004, 1e-7, False, False, 0, 0)
    if op == "thickness_out": return s.makeThickness(s.Faces[:1], d * 0.004, 1e-7, False, False, 0, 0)
    if op == "offset": return s.makeOffsetShape(0.2, 1e-3)
    if op == "offset_in": return s.makeOffsetShape(-d * 0.002, 1e-3)
    if op == "cut": return s.cut(moved())
    if op == "fuse": return s.fuse(moved())
    if op == "common": return s.common(moved())
    if op == "section": return s.section(moved())
    if op == "gfa": return s.generalFuse([moved()])[0]
    if op == "fuse_refined": return s.fuse(moved()).removeSplitter()
    if op == "common_box":
        b = Part.makeBox(bb.XLength * 0.6, bb.YLength * 0.6, bb.ZLength * 0.6, App.Vector(bb.XMin, bb.YMin, bb.ZMin))
        return s.common(b)
    if op == "gfa_solid": return Part.Solid(Part.Shell(s.generalFuse([moved()])[0].Faces))
    if op == "slice":
        return Part.Compound(s.slice(App.Vector(0, 0, 1), bb.ZMin + bb.ZLength * 0.37))
    if op == "mirror_fuse": return s.fuse(s.mirror(App.Vector(bb.XMax, 0, 0), App.Vector(1, 0, 0)))
    if op == "draft_like_extrude": return Part.Compound(s.Faces[:2]).extrude(App.Vector(0, 0, d * 0.05))
    raise RuntimeError("no op " + op)
try:
    r = run()
    h = hashlib.sha256()
    n = [0, 0, 0]
    for f in r.Faces: h.update(("F %.6f %.3g %s|" % (f.Area, f.Tolerance, f.Orientation)).encode()); n[0] += 1
    for e in r.Edges: h.update(("E %.6f %.3g %s|" % (e.Length, e.Tolerance, e.Orientation)).encode()); n[1] += 1
    for v in r.Vertexes: h.update(("V %.6f %.6f %.6f %.3g|" % (v.X, v.Y, v.Z, v.Tolerance)).encode()); n[2] += 1
    line = "made %s f%d e%d v%d valid %s %s" % (r.ShapeType, n[0], n[1], n[2], r.isValid(), h.hexdigest()[:20])
except Exception as e:
    line = "refused: " + " ".join(str(e).split())[:70]
open(os.environ["OUT"], "w").write(line + "\n")
