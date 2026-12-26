# The sections of the two faces of models/issue876_two_faces.brep and of
# models/issue876_mirrored_faces.brep, both ways, and small loops of a cylinder in a sphere: run_tests.py runs this in a
# process of its own with a time limit (walk_that_stands), and on a kernel
# without the fix it does not come back.
import math
import os

import FreeCAD as App
import Part

V = App.Vector
HERE = os.path.dirname(os.path.abspath(__file__))


def emit(line):
    os.write(1, (line + "\n").encode())


for model in ("two", "mirrored"):
    f, g = Part.read(os.path.join(HERE, "models", "issue876_%s_faces.brep" % model)).Faces
    for name, a, b in (("", f, g), (" back", g, f)):
        edges = a.section(b).Edges
        knots = max([getattr(e.Curve, "NbKnots", 2) for e in edges] + [0])
        length = sum(e.Length for e in edges)
        emit("RESULT %s%s|%d|%.6f|%d" % (model, name, len(edges), length, knots))

# closed lines some tolerances across are lines: 2 pi r / cos(slope) and near
sphere = Part.makeSphere(2).toNurbs()
at = V(2 * math.sin(1), 0, 2 * math.cos(1))
for r in (1e-4, 1e-3, 1e-2):
    cyl = Part.makeCylinder(r, 2, V(at.x, 0, at.z - 1)).toNurbs()
    s = sphere.section(cyl)
    emit("RESULT loop %g|%d|%.6f|0" % (r, len(s.Edges), s.Length / r))
os._exit(0)
