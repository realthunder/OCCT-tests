# Run by models.sh inside FreeCADCmd. MODEL=<.FCStd> OUT=<file>: the document
# opened, every object touched, one recompute; then a line for every object
# that has a shape -- its name, state, and a digest of the shape's faces,
# edges and vertices in order (as det.py's) -- and a last line "done". Two
# runs of the same file must write the same lines.
import os, hashlib
import FreeCAD as App

out = open(os.environ["OUT"], "w")
try:
    doc = App.openDocument(os.environ["MODEL"])
    for o in doc.Objects:
        o.touch()
    doc.recompute()
    for o in sorted(doc.Objects, key=lambda x: x.Name):
        s = getattr(o, "Shape", None)
        if s is None or not hasattr(s, "Faces"):
            continue
        state = ",".join(sorted(o.State)) or "ok"
        if s.isNull():
            out.write("%s %s null\n" % (o.Name, state))
            continue
        h = hashlib.sha256()
        for f in s.Faces:
            h.update(("F %.6f %.3g %s|" % (f.Area, f.Tolerance, f.Orientation)).encode())
        for e in s.Edges:
            try:
                length = "%.6f" % e.Length
            except Exception:
                length = "nolength"  # an edge with no curve
            h.update(("E %s %.3g %s|" % (length, e.Tolerance, e.Orientation)).encode())
        for v in s.Vertexes:
            h.update(("V %.6f %.6f %.6f %.3g|" % (v.X, v.Y, v.Z, v.Tolerance)).encode())
        out.write("%s %s %s f%d e%d v%d valid %s %s\n" % (
            o.Name, state, s.ShapeType, len(s.Faces), len(s.Edges), len(s.Vertexes), s.isValid(),
            h.hexdigest()[:20]))
    out.write("done\n")
except Exception as e:
    out.write("FAILED %s\n" % " ".join(str(e).split())[:100])
out.close()
