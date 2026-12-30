# shapes.py <out dir>: small solids whose faces cover surface kind x placement (direct, left-handed) x seam or none x face
# forward or reversed; each written by the kernel's STEP writer to <out dir>/<name>.step, and read back by its reader.
# A line a shape: its faces of each sort, its volume in memory, and the volume of what the reader gives back.
import sys, os, math
from OCP.BRepPrimAPI import (
    BRepPrimAPI_MakeCylinder,
    BRepPrimAPI_MakeTorus,
    BRepPrimAPI_MakeBox,
    BRepPrimAPI_MakeCone,
    BRepPrimAPI_MakeSphere,
)
from OCP.BRepFilletAPI import BRepFilletAPI_MakeFillet
from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRep import BRep_Tool
from OCP.BRepGProp import BRepGProp
from OCP.GProp import GProp_GProps
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.TopExp import TopExp_Explorer
from OCP.TopAbs import TopAbs_FACE, TopAbs_EDGE, TopAbs_REVERSED, TopAbs_SOLID
from OCP.TopoDS import TopoDS
from OCP.GeomAbs import GeomAbs_Cylinder, GeomAbs_Torus, GeomAbs_Cone, GeomAbs_Sphere
from OCP.gp import gp_Trsf, gp_Ax2, gp_Pnt, gp_Dir
from OCP.STEPControl import STEPControl_Writer, STEPControl_Reader, STEPControl_AsIs

KIND = {
    GeomAbs_Cylinder: "cylinder",
    GeomAbs_Torus: "torus",
    GeomAbs_Cone: "cone",
    GeomAbs_Sphere: "sphere",
}
PI = math.pi


def vol(s):
    g = GProp_GProps()
    BRepGProp.VolumeProperties_s(s, g)
    return g.Mass()


def each(s, t):
    e = TopExp_Explorer(s, t)
    while e.More():
        yield e.Current()
        e.Next()


def sorts(s):
    r = set()
    for x in each(s, TopAbs_FACE):
        f = TopoDS.Face(x)
        a = BRepAdaptor_Surface(f, False)
        t = a.GetType()
        if t not in KIND:
            if a.IsUPeriodic() and a.IsVPeriodic():
                seam = any(BRep_Tool.IsClosed_s(TopoDS.Edge(e), f) for e in each(f, TopAbs_EDGE))
                r.add(
                    "spline-closed-both-ways/-/%s/%s"
                    % (
                        "seam" if seam else "none",
                        "reversed" if f.Orientation() == TopAbs_REVERSED else "forward",
                    )
                )
            continue
        ax = {
            GeomAbs_Cylinder: a.Cylinder,
            GeomAbs_Torus: a.Torus,
            GeomAbs_Cone: a.Cone,
            GeomAbs_Sphere: a.Sphere,
        }[t]().Position()
        seam = any(BRep_Tool.IsClosed_s(TopoDS.Edge(e), f) for e in each(f, TopAbs_EDGE))
        r.add(
            "%s/%s/%s/%s"
            % (
                KIND[t],
                "direct" if ax.Direct() else "left",
                "seam" if seam else "none",
                "reversed" if f.Orientation() == TopAbs_REVERSED else "forward",
            )
        )
    return sorted(r)


def mirrored(s):
    t = gp_Trsf()
    t.SetMirror(gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)))
    return BRepBuilderAPI_Transform(s, t, True).Shape()


AX = gp_Ax2(gp_Pnt(10, 10, 5), gp_Dir(0, 0, 1))


def prim(kind, whole):
    a = 2 * PI if whole else 1.9
    if kind == "cylinder":
        return (
            BRepPrimAPI_MakeCylinder(
                gp_Ax2(gp_Pnt(10, 10, -5), gp_Dir(0, 0, 1)), 3.0, 30.0, a
            ).Shape()
            if whole
            else BRepPrimAPI_MakeCylinder(
                gp_Ax2(gp_Pnt(10, 10, -5), gp_Dir(0, 0, 1)), 3.0, 30.0, a
            ).Shape()
        )
    if kind == "cone":
        return BRepPrimAPI_MakeCone(
            gp_Ax2(gp_Pnt(10, 10, -5), gp_Dir(0, 0, 1)), 4.0, 2.0, 30.0, a
        ).Shape()
    if kind == "sphere":
        return BRepPrimAPI_MakeSphere(AX, 3.0, a).Shape()
    if kind == "torus":
        return BRepPrimAPI_MakeTorus(AX, 5.0, 2.0, a).Shape()


def solo(kind, whole):
    return prim(kind, whole)


def hole(kind, whole):
    box = BRepPrimAPI_MakeBox(gp_Pnt(0, 0, 0), gp_Pnt(20, 20, 10)).Shape()
    return BRepAlgoAPI_Cut(box, prim(kind, whole)).Shape()


def rounded(top, bottom):
    c = BRepPrimAPI_MakeCylinder(6, 10).Shape()
    f = BRepFilletAPI_MakeFillet(c)
    k = 0
    for e in each(c, TopAbs_EDGE):
        e = TopoDS.Edge(e)
        if BRep_Tool.Degenerated_s(e) or BRep_Tool.IsClosed_s(
            e, TopoDS.Face(next(each(c, TopAbs_FACE)))
        ):
            continue
        z = BRep_Tool.Pnt_s(
            next(iter(each(e, __import__("OCP").TopAbs.TopAbs_VERTEX))).__class__
            and TopoDS.Vertex(next(each(e, __import__("OCP").TopAbs.TopAbs_VERTEX)))
        ).Z()
        if (z > 5 and top) or (z < 5 and bottom):
            f.Add(2.0, e)
            k += 1
    return f.Shape()


def bored(top, bottom):
    # a block with a hole through it, the hole's edges rounded: the rounds are tori whose faces look into the hole
    box = BRepPrimAPI_MakeBox(gp_Pnt(-10, -10, 0), gp_Pnt(10, 10, 10)).Shape()
    s = BRepAlgoAPI_Cut(
        box, BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0, 0, -5), gp_Dir(0, 0, 1)), 4.0, 20.0).Shape()
    ).Shape()
    f = BRepFilletAPI_MakeFillet(s)
    done = set()
    for e in each(s, TopAbs_EDGE):
        e = TopoDS.Edge(e)
        if e.__hash__() in done:
            continue
        done.add(e.__hash__())
        from OCP.BRepAdaptor import BRepAdaptor_Curve
        from OCP.GeomAbs import GeomAbs_Circle

        c = BRepAdaptor_Curve(e)
        if c.GetType() != GeomAbs_Circle:
            continue
        z = c.Circle().Location().Z()
        if (z > 5 and top) or (z < 5 and bottom):
            f.Add(1.5, e)
    return f.Shape()


def drilled(turn, mirror_first=False):
    # the cylinder with both edges rounded, a hole of radius 0.5 drilled into each round along its normal, `turn` degrees
    # round the axis from the seam: at 0 the hole lies on the seam and leaves it in two pieces
    s = rounded(True, True)
    c, n = math.cos(math.radians(turn)), math.sin(math.radians(turn))
    q = math.sqrt(0.5)
    for z, dz in ((2.0, -q), (8.0, q)):
        d = BRepPrimAPI_MakeCylinder(
            gp_Ax2(gp_Pnt(4 * c, 4 * n, z), gp_Dir(q * c, q * n, dz)), 0.5, 3.0
        ).Shape()
        s = BRepAlgoAPI_Cut(s, d).Shape()
    return s


def sector_rounded():
    # a sector of a cylinder, its two arcs rounded: tori without a seam
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    from OCP.GeomAbs import GeomAbs_Circle

    c = BRepPrimAPI_MakeCylinder(6, 10, 1.9).Shape()
    f = BRepFilletAPI_MakeFillet(c)
    done = set()
    for e in each(c, TopAbs_EDGE):
        e = TopoDS.Edge(e)
        if e.__hash__() in done:
            continue
        done.add(e.__hash__())
        if BRepAdaptor_Curve(e).GetType() == GeomAbs_Circle:
            f.Add(2.0, e)
    return f.Shape()


def nurbs(s):
    from OCP.BRepBuilderAPI import BRepBuilderAPI_NurbsConvert

    return BRepBuilderAPI_NurbsConvert(s).Shape()


def placed():
    # one part three times: as it is, moved, and mirrored by its location alone
    from OCP.TopLoc import TopLoc_Location
    from OCP.TopoDS import TopoDS_Compound
    from OCP.BRep import BRep_Builder
    from OCP.gp import gp_Vec

    s = rounded(True, True)
    c = TopoDS_Compound()
    b = BRep_Builder()
    b.MakeCompound(c)
    t = gp_Trsf()
    t.SetTranslation(gp_Vec(20, 0, 0))
    m = gp_Trsf()
    m.SetMirror(gp_Ax2(gp_Pnt(0, 0, -5), gp_Dir(0, 0, 1)))
    b.Add(c, s)
    b.Add(c, s.Moved(TopLoc_Location(t)))
    b.Add(c, s.Moved(TopLoc_Location(m)))
    return c


CASES = []
for kind in ("cylinder", "cone", "sphere", "torus"):
    for whole in (True, False):
        CASES.append(
            ("%s_%s" % (kind, "whole" if whole else "sector"), lambda k=kind, w=whole: solo(k, w))
        )
        CASES.append(
            (
                "block_less_%s_%s" % (kind, "whole" if whole else "sector"),
                lambda k=kind, w=whole: hole(k, w),
            )
        )
CASES += [
    ("cylinder_rounded_top", lambda: rounded(True, False)),
    ("cylinder_rounded_bottom", lambda: rounded(False, True)),
    ("cylinder_rounded_both", lambda: rounded(True, True)),
    ("bored_block_rounded_top", lambda: bored(True, False)),
    ("bored_block_rounded_bottom", lambda: bored(False, True)),
    ("bored_block_rounded_both", lambda: bored(True, True)),
]
CASES += [
    ("round_drilled_off_the_seam", lambda: drilled(90.0)),
    ("round_drilled_on_the_seam", lambda: drilled(0.0)),
    ("sector_rounded", sector_rounded),
    (
        "block_less_sector_rounded",
        lambda: BRepAlgoAPI_Cut(
            BRepPrimAPI_MakeBox(gp_Pnt(-8, -2, -3), gp_Pnt(8, 8, 5)).Shape(), sector_rounded()
        ).Shape(),
    ),
    ("nurbs_cylinder_rounded_both", lambda: nurbs(rounded(True, True))),
    ("nurbs_torus_whole", lambda: nurbs(solo("torus", True))),
    ("part_placed_moved_mirrored", placed),
]
if __name__ == "__main__":
    D = sys.argv[1]
    os.makedirs(D, exist_ok=True)
    T = open(D + "/table.txt", "w")

    def print(*a, **k):
        T.write(" ".join(str(x) for x in a) + "\n")
        T.flush()

    for name, mk in CASES:
        for tag in ("", "_mirrored"):
            try:
                s = mk()
                if tag:
                    s = mirrored(s)
                p = "%s/%s%s.step" % (D, name, tag)
                w = STEPControl_Writer()
                w.Transfer(s, STEPControl_AsIs)
                w.Write(p)
                r = STEPControl_Reader()
                r.ReadFile(p)
                r.TransferRoots()
                b = r.OneShape()
                print(
                    "SHAPE %s%s | %s | valid %s volume %.6f | read back: solids %d valid %s volume %.6f"
                    % (
                        name,
                        tag,
                        " ".join(sorts(s)),
                        BRepCheck_Analyzer(s).IsValid(),
                        vol(s),
                        len(list(each(b, TopAbs_SOLID))),
                        BRepCheck_Analyzer(b).IsValid(),
                        vol(b),
                    ),
                    flush=True,
                )
            except Exception as x:
                print("SHAPE %s%s | EXCEPTION %s" % (name, tag, str(x)[:150]), flush=True)
