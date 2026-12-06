# local07: BRepBndLib::AddOptimal (Shape.optimalBoundingBox(False, False)) on a
# sphere of radius 8.5 scaled by (1, 1, 10/17) through transformGeometry (one
# B-spline face) gives X -8.42618 .. 8.5, while the face's own surface reaches
# X -8.5. Run: FreeCADCmd local07_optimal_box_scaled_sphere.py
import FreeCAD
import Part

sphere = Part.makeSphere(8.5)
m = FreeCAD.Matrix()
m.scale(1.0, 1.0, 10.0 / 17.0)
b = sphere.transformGeometry(m)
box = FreeCAD.BoundBox()
for f in b.Faces:
    u0, u1, v0, v1 = f.ParameterRange
    for i in range(401):
        for j in range(401):
            box.add(f.valueAt(u0 + (u1 - u0) * i / 400, v0 + (v1 - v0) * j / 400))
opt = b.optimalBoundingBox(False, False)
print("2. scaled sphere (%s): sampled X %.5f .. %.5f, optimalBoundingBox(False, False) X %.5f .. %.5f"
      % (b.Faces[0].Surface.__class__.__name__, box.XMin, box.XMax, opt.XMin, opt.XMax))
print("   optimal box contains the sampled surface: %s" % (opt.XMin <= box.XMin + 1e-9))
