# Picture for occ-issues local06: the twisted sweep's sections seen from above
# (each the 20 x 10 rectangle, turned with z) and its volume against the
# exact 4000. Run with FreeCADCmd from this folder; writes
# local06_twisted_sweep_volume.png beside it.
import os
import sys

import FreeCAD
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import local06_twisted_sweep_volume as case  # noqa: E402  (prints its lines too)

V = FreeCAD.Vector
s = case.twisted_extrusion()
fig = Figure(figsize=(10, 4.6), dpi=110)
FigureCanvasAgg(fig)
ax = fig.add_subplot(1, 2, 1)
zs = [0.5, 5.0, 10.0, 15.0, 19.5]
for z in (0.1, 0.5, 1.0, 2.5, 17.5, 19.0, 19.5, 19.9):
    print("AREA z=%5.2f %.6f" % (z, sum(abs(__import__("Part").Face(w).Area) for w in s.slice(V(0, 0, 1), z))))
colours = ["#1f77b4", "#2ca02c", "#ff7f0e", "#d62728", "#9467bd"]
for z, c in zip(zs, colours):
    area = 0.0
    for w in s.slice(V(0, 0, 1), z):
        pts = w.discretize(200)
        ax.plot([p.x for p in pts], [p.y for p in pts], color=c, lw=1.4)
        area += abs(__import__("Part").Face(w).Area)
    ax.plot([], [], color=c, label="z = %4.1f  area %.6f" % (z, area))
ax.set_aspect("equal")
ax.set_title("sections from above (z and area in the legend)")
ax.legend(fontsize=7, loc="lower left")
ax.grid(alpha=0.3)
ax2 = fig.add_subplot(1, 2, 2)
ax2.bar(["exact (200 x 20)", "Shape.Volume"], [4000.0, s.Volume], color=["#999999", "#d62728"])
ax2.set_ylim(3999.0, 4000.4)
for i, v in enumerate([4000.0, s.Volume]):
    ax2.text(i, v + 0.03, "%.6f" % v, ha="center", fontsize=9)
ax2.set_title("volume: %.6f short (%.1e relative)" % (4000.0 - s.Volume, (s.Volume - 4000.0) / 4000.0))
ax2.set_ylabel("volume (y axis from 3999)")
ax2.ticklabel_format(axis="y", useOffset=False, style="plain")
fig.suptitle("local06: MakePipeShell with a helix auxiliary spine (90 deg twist) -- the sections inside 200, volume not 4000", fontsize=10)
fig.tight_layout()
out = os.path.join(HERE, "local06_twisted_sweep_volume.png")
fig.savefig(out)
print("wrote", out)
