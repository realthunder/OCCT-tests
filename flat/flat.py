#!/usr/bin/env python3
"""flat.py [name filter]

Solids of plane faces alone, each offset out and in, plain and as a thick
solid, with the Intersection join and every pair of faces intersected -- the
way on which the kernel makes the pieces by BuildSplitsOfExtendedFaces and
not by the loops. A line a case: shape, mode, value, then status, valid,
solids, faces, volume, area. Fixed numbers; no data file. README.md.
"""

import sys, math, signal
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakePrism, BRepPrimAPI_MakeWedge
from OCP.BRepBuilderAPI import (
    BRepBuilderAPI_MakePolygon,
    BRepBuilderAPI_MakeFace,
    BRepBuilderAPI_Sewing,
    BRepBuilderAPI_MakeSolid,
)
from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
from OCP.ShapeUpgrade import ShapeUpgrade_UnifySameDomain
from OCP.BRepOffset import BRepOffset_MakeOffset, BRepOffset_Skin
from OCP.GeomAbs import GeomAbs_Intersection
from OCP.TopExp import TopExp_Explorer
from OCP.TopAbs import TopAbs_FACE, TopAbs_SHELL, TopAbs_SOLID
from OCP.TopoDS import TopoDS
from OCP.BRepGProp import BRepGProp
from OCP.GProp import GProp_GProps
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.gp import gp_Pnt, gp_Vec, gp_Ax2, gp_Dir


def box(p, d):
    return BRepPrimAPI_MakeBox(gp_Pnt(*p), d[0], d[1], d[2]).Shape()


def fuse(a, b):
    return BRepAlgoAPI_Fuse(a, b).Shape()


def cut(a, b):
    return BRepAlgoAPI_Cut(a, b).Shape()


def refined(s):
    u = ShapeUpgrade_UnifySameDomain(s)
    u.Build()
    return u.Shape()


def face(pts):
    m = BRepBuilderAPI_MakePolygon()
    for p in pts:
        m.Add(gp_Pnt(*p))
    m.Close()
    return BRepBuilderAPI_MakeFace(m.Wire(), True).Face()


def prism(xy, h):
    return BRepPrimAPI_MakePrism(face([(x, y, 0) for x, y in xy]), gp_Vec(0, 0, h)).Shape()


def props(s):
    g = GProp_GProps()
    BRepGProp.VolumeProperties_s(s, g)
    v = g.Mass()
    g = GProp_GProps()
    BRepGProp.SurfaceProperties_s(s, g)
    return v, g.Mass()


def sewn(fl):
    sw = BRepBuilderAPI_Sewing(1e-6)
    for f in fl:
        sw.Add(face(f))
    sw.Perform()
    e = TopExp_Explorer(sw.SewedShape(), TopAbs_SHELL)
    s = BRepBuilderAPI_MakeSolid(TopoDS.Shell(e.Current())).Solid()
    if props(s)[0] < 0:
        s.Reverse()
    return s


def ring(n, r, z, turn=0.0):
    return [
        (r * math.cos(2 * math.pi * (i + turn) / n), r * math.sin(2 * math.pi * (i + turn) / n), z)
        for i in range(n)
    ]


def pyramid(n, r, h, off=(0.0, 0.0)):
    b = ring(n, r, 0.0)
    a = (off[0], off[1], h)
    return sewn([b[::-1]] + [[b[i], b[(i + 1) % n], a] for i in range(n)])


def frustum(n, r1, r2, h, turn=0.0):
    b = ring(n, r1, 0.0)
    t = ring(n, r2, h, turn)
    return sewn([b[::-1], t] + [[b[i], b[(i + 1) % n], t[(i + 1) % n], t[i]] for i in range(n)])


def wedge(*a):
    return BRepPrimAPI_MakeWedge(gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)), *a).Shape()


B = box((0, 0, 0), (10, 8, 6))
SHAPES = [
    ("box_10_8_6", B),
    ("box_20_3_7", box((0, 0, 0), (20, 3, 7))),
    ("cube_5", box((0, 0, 0), (5, 5, 5))),
    ("wedge_top_3", wedge(10, 8, 6, 3)),
    ("wedge_to_an_edge", wedge(10, 8, 6, 0)),
    ("wedge_frustum", wedge(10, 6, 10, 2, 2, 8, 8)),
    ("wedge_frustum_skew", wedge(12, 5, 9, 1, 3, 7, 8)),
    ("l_prism", prism([(0, 0), (10, 0), (10, 4), (4, 4), (4, 10), (0, 10)], 6)),
    ("u_prism", prism([(0, 0), (12, 0), (12, 9), (9, 9), (9, 3), (3, 3), (3, 9), (0, 9)], 5)),
    ("t_prism", prism([(0, 0), (12, 0), (12, 3), (8, 3), (8, 10), (4, 10), (4, 3), (0, 3)], 4)),
    ("stairs_prism", prism([(0, 0), (12, 0), (12, 2), (8, 2), (8, 4), (4, 4), (4, 6), (0, 6)], 7)),
    ("z_prism", prism([(0, 0), (8, 0), (8, 3), (12, 3), (12, 7), (5, 7), (5, 4), (0, 4)], 5)),
    ("v_notch_prism", prism([(0, 0), (10, 0), (10, 6), (7, 6), (5, 3), (3, 6), (0, 6)], 5)),
    ("trapezoid_prism", prism([(0, 0), (10, 0), (8, 5), (2, 5)], 6)),
    (
        "cross_prism",
        prism(
            [
                (4, 0),
                (8, 0),
                (8, 4),
                (12, 4),
                (12, 8),
                (8, 8),
                (8, 12),
                (4, 12),
                (4, 8),
                (0, 8),
                (0, 4),
                (4, 4),
            ],
            3,
        ),
    ),
    (
        "dovetail_prism",
        prism([(0, 0), (12, 0), (12, 6), (8, 6), (9, 3), (3, 3), (4, 6), (0, 6)], 5),
    ),
    ("boxes_fused_odd", refined(fuse(B, box((3.3, 2.1, 4.2), (5.1, 9.3, 4.4))))),
    ("boxes_fused_at_a_side", refined(fuse(B, box((7.2, -1.5, 1.1), (6, 4, 3.3))))),
    (
        "boxes_fused_in_a_line_unrefined",
        fuse(box((0, 0, 0), (10, 10, 10)), box((10, 0, 0), (10, 10, 10))),
    ),
    (
        "boxes_fused_a_long_and_a_short_unrefined",
        fuse(box((0, 0, 0), (14, 10, 8)), box((14, 0, 0), (6, 10, 8))),
    ),
    ("box_slot_through", refined(cut(B, box((2.7, -1, 3.1), (4.2, 10, 5))))),
    ("box_corner_notch", refined(cut(B, box((6.3, 5.2, 2.2), (10, 10, 10))))),
    ("box_blind_pocket", refined(cut(B, box((2.5, 2.5, 2), (5, 3, 10))))),
    ("box_square_hole", refined(cut(B, box((3, 3, -1), (4, 2, 8))))),
    (
        "box_step_and_notch",
        refined(cut(cut(B, box((-1, -1, 3), (5, 10, 5))), box((7, 5, -1), (5, 5, 3)))),
    ),
    ("pyramid_3", pyramid(3, 6, 8)),
    ("pyramid_4", pyramid(4, 6, 8)),
    ("pyramid_5", pyramid(5, 6, 8)),
    ("pyramid_6", pyramid(6, 6, 8)),
    ("pyramid_5_leaning", pyramid(5, 6, 8, (2.5, 1.5))),
    ("frustum_5", frustum(5, 6, 3, 7)),
    ("frustum_6_widening", frustum(6, 4, 6, 5)),
    ("frustum_4_turned", frustum(4, 6, 3, 7, 0.0)),
    (
        "house",
        refined(
            fuse(
                box((0, 0, 0), (10, 8, 4)),
                BRepPrimAPI_MakePrism(
                    face([(0, 0, 4), (10, 0, 4), (5, 0, 7)]), gp_Vec(0, 8, 0)
                ).Shape(),
            )
        ),
    ),
]


def faces(s):
    r = []
    e = TopExp_Explorer(s, TopAbs_FACE)
    while e.More():
        if not any(f.IsSame(e.Current()) for f in r):
            r.append(e.Current())
        e.Next()
    return r


def count(s, k):
    r = []
    e = TopExp_Explorer(s, k)
    while e.More():
        if not any(f.IsSame(e.Current()) for f in r):
            r.append(e.Current())
        e.Next()
    return len(r)


def centre_z(f):
    g = GProp_GProps()
    BRepGProp.SurfaceProperties_s(f, g)
    return g.CentreOfMass().Z()


class Late(Exception):
    pass


def late(*a):
    raise Late()


VALUES = (1.0, 0.35, -0.35, -0.8)
# plain: the offset of the whole; open1: the first face removed; opentop: the highest face removed;
# own: the offset of the whole, the highest face moved by twice the value; stay: the highest face told to stay
MODES = ("plain", "open1", "opentop", "own", "stay")


def main():
    signal.signal(signal.SIGALRM, late)
    flt = sys.argv[1] if len(sys.argv) > 1 else ""
    for name, s in SHAPES:
        if flt and flt not in name:
            continue
        fs = faces(s)
        top = max(range(len(fs)), key=lambda i: (round(centre_z(fs[i]), 6), -i))
        v0, a0 = props(s)
        print(
            "%s\tshape\t0\tvalid %s solids %d faces %d volume %.4f area %.4f"
            % (name, BRepCheck_Analyzer(s).IsValid(), count(s, TopAbs_SOLID), len(fs), v0, a0)
        )
        for mode in MODES:
            if mode == "opentop" and top == 0:
                continue
            for d in VALUES:
                signal.alarm(90)
                try:
                    m = BRepOffset_MakeOffset()
                    m.Initialize(
                        s, d, 1e-7, BRepOffset_Skin, True, False, GeomAbs_Intersection, False, False
                    )
                    if mode == "open1":
                        m.AddFace(TopoDS.Face(fs[0]))
                    if mode == "opentop":
                        m.AddFace(TopoDS.Face(fs[top]))
                    if mode == "own":
                        m.SetOffsetOnFace(TopoDS.Face(fs[top]), 2 * d)
                    if mode == "stay":
                        m.SetOffsetOnFace(TopoDS.Face(fs[top]), 0.0)
                    if mode in ("open1", "opentop"):
                        m.MakeThickSolid()
                    else:
                        m.MakeOffsetShape()
                    if not m.IsDone():
                        r = "not done"
                    elif m.Shape().IsNull():
                        r = "done, no shape"
                    else:
                        r_ = m.Shape()
                        v, a = props(r_)
                        r = "valid %s solids %d faces %d volume %.4f area %.4f" % (
                            BRepCheck_Analyzer(r_).IsValid(),
                            count(r_, TopAbs_SOLID),
                            count(r_, TopAbs_FACE),
                            v,
                            a,
                        )
                except Late:
                    r = "over 90 s"
                except Exception as x:
                    r = "exception " + type(x).__name__
                signal.alarm(0)
                print("%s\t%s\t%+g\t%s" % (name, mode, d, r))
                sys.stdout.flush()


if __name__ == "__main__":
    main()
