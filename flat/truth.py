#!/usr/bin/env python3
"""truth.py

The exact answer for the convex shapes of flat.py, got another way: a big
box cut down by the half-spaces of the faces' planes, each moved by its
face's value. For the Intersection join that body is the offset itself --
plain, with a face moved by its own value or told to stay; and a thick solid
is the space between the shape and that body with the removed face's plane
left where it is. A line a case: shape, mode, value, the volume. Its output
is truth.tsv.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from flat import *  # noqa: E402,F403 -- the shapes and the helpers
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepPrimAPI import BRepPrimAPI_MakeHalfSpace
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
from OCP.gp import gp_Pln
from OCP.TopAbs import TopAbs_REVERSED

CONVEX = (
    "box_10_8_6",
    "box_20_3_7",
    "cube_5",
    "wedge_top_3",
    "wedge_to_an_edge",
    "wedge_frustum",
    "wedge_frustum_skew",
    "trapezoid_prism",
    "pyramid_3",
    "pyramid_4",
    "pyramid_5",
    "pyramid_6",
    "pyramid_5_leaning",
    "frustum_5",
    "frustum_6_widening",
    "frustum_4_turned",
)


def plane_of(f):
    a = BRepAdaptor_Surface(TopoDS.Face(f), False)
    p = a.Plane()
    d = p.Axis().Direction()
    n = [d.X(), d.Y(), d.Z()]
    if not p.Position().Direct():
        n = [-x for x in n]
    if f.Orientation() == TopAbs_REVERSED:
        n = [-x for x in n]
    g = GProp_GProps()
    BRepGProp.SurfaceProperties_s(f, g)
    c = g.CentreOfMass()
    return [c.X(), c.Y(), c.Z()], n


def body(planes):
    b = BRepPrimAPI_MakeBox(gp_Pnt(-200, -200, -200), 400, 400, 400).Shape()
    for c, n, d in planes:
        q = [c[i] + n[i] * d for i in range(3)]
        hf = BRepBuilderAPI_MakeFace(gp_Pln(gp_Pnt(*q), gp_Dir(*n))).Face()
        hs = BRepPrimAPI_MakeHalfSpace(hf, gp_Pnt(*[q[i] - n[i] for i in range(3)])).Solid()
        b = BRepAlgoAPI_Common(b, hs).Shape()
        if count(b, TopAbs_SOLID) == 0:
            return 0.0
    return props(b)[0]


for name, s in SHAPES:
    if name not in CONVEX:
        continue
    fs = faces(s)
    top = max(range(len(fs)), key=lambda i: (round(centre_z(fs[i]), 6), -i))
    pl = [plane_of(f) for f in fs]
    v0 = props(s)[0]
    chk = body([(c, n, 0.0) for c, n in pl])
    print("%s\tshape\t0\t%.4f\t(the planes give %.4f)" % (name, v0, chk))
    for mode in MODES:
        if mode == "opentop" and top == 0:
            continue
        for d in VALUES:
            own = {}
            if mode == "open1":
                own[0] = 0.0
            if mode == "opentop":
                own[top] = 0.0
            if mode == "own":
                own[top] = 2 * d
            if mode == "stay":
                own[top] = 0.0
            v = body([(c, n, own.get(i, d)) for i, (c, n) in enumerate(pl)])
            if mode in ("open1", "opentop"):
                v = v - v0 if d > 0 else v0 - v
            print("%s\t%s\t%+g\t%.4f" % (name, mode, d, v))
            sys.stdout.flush()
