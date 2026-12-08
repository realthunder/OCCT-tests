# local08: a thickness that removes both caps of a square block with a
# sloped top leaves each cap's rim -- a planar ring, one face with an outer
# and an inner wire -- cut into two coplanar faces by two straight edges as
# long as the thickness. The same block with a flat top keeps both rims
# whole. Run: FreeCADCmd local08_thickness_ring_split.py
import ctypes

import FreeCAD
import Part

V = FreeCAD.Vector


def block(width=12.5, depth=12.5, low=0.6, high=3.0):
    """A square block whose top slopes from z = low at y = 0 to z = high at
    y = depth; low == high gives a box"""
    side = Part.Face(Part.makePolygon([V(0, 0, 0), V(0, depth, 0), V(0, depth, high),
                                       V(0, 0, low), V(0, 0, 0)]))
    return side.extrude(V(width, 0, 0))


def caps(solid):
    """The bottom and the top: the faces that are not walls"""
    return [f for f in solid.Faces if abs(f.normalAt(0, 0).z) > 0.5]


def thick(solid):
    # As PartDesign Thickness with Mode Skin, Join Arc, Reversed (inward),
    # Intersection off, 1 mm: BRepOffsetAPI_MakeThickSolid
    return solid.makeThickness(caps(solid), -1.0, 1e-7, False, False, 0, 0)


def coplanar_pairs(shape):
    """Pairs of planar faces of one plane that share an edge: (areas, the
    shared edges' lengths)"""
    out = []
    faces = shape.Faces
    for i in range(len(faces)):
        for j in range(i + 1, len(faces)):
            a, b = faces[i], faces[j]
            if type(a.Surface).__name__ != "Plane" or type(b.Surface).__name__ != "Plane":
                continue
            shared = [e for e in a.Edges if any(e.isSame(g) for g in b.Edges)]
            n = a.normalAt(0, 0)
            if shared and n.getAngle(b.normalAt(0, 0)) < 1e-9 \
                    and abs((b.Vertexes[0].Point - a.Vertexes[0].Point).dot(n)) < 1e-9:
                out.append(((a.Area, b.Area), [e.Length for e in shared]))
    return out


def fix_level_setter():
    """The OCCT fork's BRepOffset_SetFixLevel, or None on another OCCT"""
    try:
        path = [l.split()[-1] for l in open("/proc/self/maps") if "libTKOffset.so" in l][0]
        return ctypes.CDLL(path).BRepOffset_SetFixLevel
    except Exception:
        return None


def report(name, solid):
    r = thick(solid)
    rings = [f for f in r.Faces if len(f.Wires) == 2]
    pairs = coplanar_pairs(r)
    print("   %s: valid %s, faces %d, edges %d, volume %.9f; ring faces %d; coplanar pairs %d%s"
          % (name, r.isValid(), len(r.Faces), len(r.Edges), r.Volume, len(rings), len(pairs),
             "".join("\n      areas %.6f + %.6f, cut by %s" % (a[0], a[1], ", ".join("%.6f" % x for x in l))
                     for a, l in pairs)))
    return r


def main():
    setter = fix_level_setter()
    for level in ([0, 1, 2, 3, 4, 5] if setter else [None]):
        if setter:
            setter(level)
        print("fix level %s" % ("-- (no fork)" if level is None else level))
        report("flat top 12.5 x 12.5 x 3 (expected: 10 faces, 2 rings)", block(low=3.0, high=3.0))
        report("sloped top 12.5 x 12.5, 0.6 .. 3.0 (expected: 10 faces, 2 rings)", block())


main()
