# Picture for occ-issues local08: the rims of the thickness seen square on,
# one colour a face, the edges that cut a rim in red. Left the flat-top
# block (each rim one face), right the sloped-top block (each rim two).
# Run with FreeCADCmd from this folder; writes
# local08_thickness_ring_split.png beside it.
import os
import sys

import FreeCAD
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import local08_thickness_ring_split as case  # noqa: E402

V = FreeCAD.Vector
COLOURS = ["#1f77b4", "#2ca02c", "#9467bd", "#ff7f0e"]


def rim_faces(shape, top):
    """The faces lying in the plane of the bottom (z = 0) or of the top"""
    out = []
    for f in shape.Faces:
        n = f.normalAt(0, 0)
        if type(f.Surface).__name__ != "Plane" or abs(n.z) < 0.5:
            continue
        if (f.CenterOfMass.z > 0.1) == top:
            out.append(f)
    return out


def draw(ax, shape, top, title):
    faces = rim_faces(shape, top)
    for k, f in enumerate(faces):
        for e in f.Edges:
            pts = e.discretize(30)
            shared = any(e.isSame(g) for o in faces if not o.isSame(f) for g in o.Edges)
            ax.plot([p.x for p in pts], [p.y for p in pts], color="#d62728" if shared else COLOURS[k % 4],
                    lw=3.0 if shared else 1.4)
        c = f.CenterOfMass
        ax.text(c.x, c.y, "face %d\n%.4f" % (k + 1, f.Area), color=COLOURS[k % 4], fontsize=7,
                ha="center", va="center")
    ax.set_aspect("equal")
    ax.set_title("%s: %d face%s" % (title, len(faces), "" if len(faces) == 1 else "s"), fontsize=9)
    ax.grid(alpha=0.3)


setter = case.fix_level_setter()
if setter:
    setter(5)
flat = case.thick(case.block(low=3.0, high=3.0))
sloped = case.thick(case.block())
fig = Figure(figsize=(12, 6.4), dpi=100)
FigureCanvasAgg(fig)
draw(fig.add_subplot(2, 2, 1), flat, False, "flat top, bottom rim")
draw(fig.add_subplot(2, 2, 2), sloped, False, "sloped top, bottom rim")
draw(fig.add_subplot(2, 2, 3), flat, True, "flat top, top rim (from above)")
draw(fig.add_subplot(2, 2, 4), sloped, True, "sloped top, top rim (from above)")
fig.suptitle("local08: MakeThickSolid, both caps removed, 1 inward, Skin/Arc -- the sloped block's rims "
             "come back cut in two (red: the cutting edges)", fontsize=10)
fig.tight_layout()
out = os.path.join(HERE, "local08_thickness_ring_split.png")
fig.savefig(out)
print("wrote", out)
