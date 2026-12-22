# Picture for occ-issues local10: the triangles of the plate of 20 holes, pitch
# 10.29, by BRepMesh's Delabella. Run with FreeCADCmd from this folder, with an
# OCCT that has the fault; writes local10_delabella_plate_holes.png beside it.
import os
import sys

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.collections import PolyCollection

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import local10_delabella_plate_holes as case  # noqa: E402

PITCH = 10.29
mesh = case.meshed(case.grid(20, 5, PITCH), 0.5, 20)
due = mesh.CountPoints + 2 * 20 - 2


def in_hole(facet):
    x = sum(p[0] for p in facet.Points) / 3.0
    y = sum(p[1] for p in facet.Points) / 3.0
    return any((x - PITCH * (k % 5 + 1)) ** 2 + (y - PITCH * (k // 5 + 1)) ** 2 < 2.95 ** 2
               for k in range(20))


fig = Figure(figsize=(7.4, 7.6), dpi=100)
FigureCanvasAgg(fig)
ax = fig.add_subplot(1, 1, 1)
for inside, colour in ((False, "#c8d8ea"), (True, "#d62728")):
    ax.add_collection(PolyCollection([[p[:2] for p in f.Points] for f in mesh.Facets
                                      if in_hole(f) == inside],
                                     facecolors=colour, edgecolors="#44505c", linewidths=0.3))
ax.autoscale()
ax.set_aspect("equal")
ax.set_title("local10: a plate of 20 holes by Delabella, long double of 64 bits\n"
             "%d triangles where %d tile it; those inside a hole in red" % (mesh.CountFacets, due),
             fontsize=10)
fig.tight_layout()
fig.savefig(os.path.join(HERE, "local10_delabella_plate_holes.png"))
print("written")
