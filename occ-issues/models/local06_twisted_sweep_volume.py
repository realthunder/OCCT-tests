# local06: a straight sweep twisted by an auxiliary helix spine (OpenSCAD's
# linear_extrude with twist, as FreeCAD's OpenSCADFeatures.Twist builds it):
# every z-section is the 200 rectangle, the volume is 4000, and Shape.Volume
# gives 3999.764714. Run: FreeCADCmd local06_twisted_sweep_volume.py
import math
import FreeCAD
import Part

V = FreeCAD.Vector


def twisted_extrusion(width=20.0, depth=10.0, height=20.0, twist_deg=90.0):
    # The construction OpenSCADFeatures.Twist uses, inlined.
    lower = Part.Face(Part.makePolygon([V(-width / 2, -depth / 2, 0), V(width / 2, -depth / 2, 0),
                                        V(width / 2, depth / 2, 0), V(-width / 2, depth / 2, 0),
                                        V(-width / 2, -depth / 2, 0)]))
    upper = lower.copy()
    m = FreeCAD.Matrix()
    m.rotateZ(math.radians(-twist_deg))
    m.move(V(0, 0, height))
    upper.transformShape(m, False, True)
    spine = Part.makePolygon([V(0, 0, 0), V(0, 0, height)])
    pitch = height / (twist_deg / 360.0)
    helix = Part.makeHelix(pitch, height, 1.0, 0.0, True)  # left-handed: -twist
    faces = [lower, upper]
    for w1, w2 in zip(lower.Wires, upper.Wires):
        ps = Part.BRepOffsetAPI.MakePipeShell(spine)
        ps.setSpineSupport(spine)
        ps.add(w1)
        ps.add(w2)
        ps.setAuxiliarySpine(helix, True, 0)
        ps.build()
        faces.extend(ps.shape().Faces)
    solid = Part.Solid(Part.Shell(faces))
    if solid.Volume < 0:
        solid.reverse()
    return solid


s = twisted_extrusion()
print("1. twisted extrusion: volume %.6f (exact 4000), valid %s, max tolerance: faces %.3e edges %.3e vertexes %.3e"
      % (s.Volume, s.isValid(), max(f.Tolerance for f in s.Faces), max(e.Tolerance for e in s.Edges),
         max(v.Tolerance for v in s.Vertexes)))
print("   faces: " + ", ".join("%s %.4f" % (f.Surface.__class__.__name__, f.Area) for f in s.Faces))
for z in (2.5, 5.0, 10.0, 15.0, 17.5):
    area = sum(Part.Face(w).Area for w in s.slice(V(0, 0, 1), z))
    print("   slice z=%5.2f area %.6f (exact 200)" % (z, area))

