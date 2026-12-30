# local20: a cylinder of radius 6 and height 10 with its lower edge rounded by
# 2, exported to STEP. The solid is right in memory and comes back right
# through the kernel's own reader; the file is not: the round's outline runs
# the wrong way about its face, and by ISO 10303-42 the face is the rest of its
# torus -- a reader that goes by the standard gets 965.7200 where 1101.0216 was
# written. The round's torus is left-handed as the fillet makes it; the upper
# edge's is not, and is written right. Upstream 8.0.1 writes it the same way.
#
# The file is judged here by its entities, not by a reader of the kernel: for
# each face on a cylinder or a torus whose outline has two circles and a seam,
# each circle taken the way the outline runs it must have the face on its left
# about the face's normal.
# Run: FreeCADCmd local20_step_round_outline.py
import math
import os
import re
import tempfile

import FreeCAD
import Part

V = FreeCAD.Vector


def entities(path):
    body = open(path).read().split("DATA;")[1]
    found = {}
    for m in re.finditer(r"#(\d+)\s*=\s*(.*?);\s*(?=#\d+\s*=|ENDSEC)", body, re.S):
        found[int(m.group(1))] = " ".join(m.group(2).split())
    return found


def wrong_circles(path):
    """The circles of the file's outlines that run the wrong way round, and the outlines judged."""
    E = entities(path)

    def refs(i):
        return [int(r) for r in re.findall(r"#(\d+)", E[i])]

    def numbers(i):
        return [float(x) for x in re.findall(r"\(([^()]*)\)", E[i])[-1].split(",")]

    def flag(i):
        return E[i].rstrip(") ").endswith(".T.")

    def frame(i):
        r = refs(i)
        z = V(*numbers(r[1]))
        z.normalize()
        x = V(*numbers(r[2]))
        x = x - z * x.dot(z)
        x.normalize()
        return V(*numbers(r[0])), x, z.cross(x), z

    wrong = judged = 0
    for i in sorted(E):
        if not E[i].startswith("ADVANCED_FACE"):
            continue
        r = refs(i)
        kind = E[r[-1]].split("(")[0]
        if kind not in ("CYLINDRICAL_SURFACE", "TOROIDAL_SURFACE"):
            continue
        origin, _, _, axis = frame(refs(r[-1])[0])
        for bound in r[:-1]:
            edges = refs(refs(bound)[0])
            seam = len(set(refs(e)[0] for e in edges)) < len(edges)
            turns = []
            for oriented in edges:
                edge = refs(oriented)[0]
                curve = refs(edge)[2]
                if E[curve].startswith(("SURFACE_CURVE", "SEAM_CURVE")):
                    curve = refs(curve)[0]
                if not E[curve].startswith("CIRCLE") or refs(edge)[0] != refs(edge)[1]:
                    continue
                c, cx, cy, _ = frame(refs(curve)[0])
                radius = float(E[curve].rstrip(") ").split(",")[-1])
                along = (flag(oriented) == flag(edge)) == flag(bound)
                turns.append((c + cx * radius, cy if along else cy * -1))
            if len(turns) != 2 or not seam:
                continue
            judged += 1
            for k in (0, 1):
                p, way = turns[k]
                radial = (p - origin) - axis * (p - origin).dot(axis)
                radial.normalize()
                normal = radial
                if kind == "TOROIDAL_SURFACE":
                    major = float(E[r[-1]].rstrip(") ").split(",")[-2])
                    normal = p - (origin + radial * major)
                    normal.normalize()
                if not flag(i):
                    normal = normal * -1
                if normal.cross(way).dot(turns[1 - k][0] - p) <= 0:
                    wrong += 1
    return wrong, judged


cylinder = Part.makeCylinder(6, 10)
failures = 0
for name, low in (("lower edge rounded", True), ("upper edge rounded", False)):
    edge = [e for e in cylinder.Edges if e.isClosed() and (e.Vertexes[0].Point.z < 5) == low]
    part = cylinder.makeFillet(2, edge)
    path = os.path.join(tempfile.mkdtemp(), "part.step")
    part.exportStep(path)
    wrong, judged = wrong_circles(path)
    back = Part.Shape()
    back.read(path)
    ok = wrong == 0 and judged == 2 and abs(back.Volume - part.Volume) <= 1e-6 * part.Volume
    failures += 0 if ok else 1
    print(
        "RESULT %s: %s; outlines judged %d, circles the wrong way round %d; volume %.4f, read back %.4f"
        % (name, "right" if ok else "WRONG", judged, wrong, part.Volume, back.Volume)
    )
    os.remove(path)
print("RESULT wrong %d of 2" % failures)
