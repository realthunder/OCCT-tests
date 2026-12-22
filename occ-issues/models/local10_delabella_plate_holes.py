# local10: BRepMesh's Delabella fills holes of a flat plate of evenly spaced
# round holes, and ends the program on another plate, where long double is no
# more than double: with MSVC, on Apple silicon, or built with
# -mlong-double-64 on x86 Linux. With the 80 bits of x86 Linux both come out.
# Run: FreeCADCmd local10_delabella_plate_holes.py
#      LOCAL10_CRASH=1 FreeCADCmd local10_delabella_plate_holes.py
# The second ends in a segmentation fault where the fault is.
import math
import os

os.environ["CSF_MeshAlgo"] = "delabella"  # OCCT's own switch, read by BRepMesh_Context

import FreeCAD
import MeshPart
import Part

V = FreeCAD.Vector


def plate(side, holes):
    wires = [Part.makePolygon([V(0, 0, 0), V(side, 0, 0), V(side, side, 0), V(0, side, 0),
                               V(0, 0, 0)])]
    for x, y, r in holes:
        wire = Part.Wire([Part.Circle(V(x, y, 0), V(0, 0, 1), r).toShape()])
        wire.reverse()
        wires.append(wire)
    return Part.Face(wires)


def grid(count, columns, pitch):
    return plate(pitch * (columns + 1),
                 [(pitch * (k % columns + 1), pitch * (k // columns + 1), 3.0)
                  for k in range(count)])


def meshed(face, deflection, degrees):
    return MeshPart.meshFromShape(Shape=face, LinearDeflection=deflection,
                                  AngularDeflection=math.radians(degrees), Relative=False)


def look(name, face, holes, deflection, degrees):
    mesh = meshed(face, deflection, degrees)
    # no point inside the face: as many triangles as this tile it
    due = mesh.CountPoints + 2 * holes - 2
    print("%s: %d triangles, %d due; area %.4f of %.4f, the plate's own"
          % (name, mesh.CountFacets, due, mesh.Area, face.Area))


if os.environ.get("LOCAL10_CRASH"):
    look("4 holes", plate(76.19999999999999,
                          [(23.940773677291023, 27.875291776168226, 3.526853113194286),
                           (51.944977783439114, 25.702598084152868, 3.316346809416744),
                           (30.28807989795355, 48.61576043534775, 4.926546140123725),
                           (51.24114697949248, 53.96068053559249, 3.5346241887152168)]),
         4, 0.254, 28.65)
else:
    look("20 holes, pitch 10.29", grid(20, 5, 10.29), 20, 0.5, 20)
    look("20 holes, pitch 10.30", grid(20, 5, 10.30), 20, 0.5, 20)
    look("20 holes, pitch 10.28", grid(20, 5, 10.28), 20, 0.5, 20)
