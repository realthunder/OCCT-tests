# Picture for occ-issues local07: the scaled sphere's outline in the XZ plane,
# its surface sampled, the box BRepBndLib::AddOptimal gives and the true
# extent; an inset at x = -8.5 shows the 0.074 the box falls short. Run with
# FreeCADCmd from this folder; writes local07_optimal_box_scaled_sphere.png.
import os

import FreeCAD
import Part
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.patches import Rectangle

HERE = os.path.dirname(os.path.abspath(__file__))
sphere = Part.makeSphere(8.5)
m = FreeCAD.Matrix()
m.scale(1.0, 1.0, 10.0 / 17.0)
b = sphere.transformGeometry(m)
f = b.Faces[0]
u0, u1, v0, v1 = f.ParameterRange
pts = [f.valueAt(u0 + (u1 - u0) * i / 400, v0 + (v1 - v0) * j / 400)
       for i in range(401) for j in range(401)]
xs = [p.x for p in pts]
zs = [p.z for p in pts]
opt = b.optimalBoundingBox(False, False)
true_x0, true_x1 = min(xs), max(xs)
fig = Figure(figsize=(10, 4.6), dpi=110)
FigureCanvasAgg(fig)
for k, (lo, hi, zlo, zhi, title) in enumerate([
        (-10, 10, -10.5, 6.5, "XZ: the surface (sampled) and the two boxes"),
        (-8.56, -8.38, -0.9, 0.9, "at x = -8.5: the AddOptimal box short by %.5f" % (opt.XMin - true_x0))]):
    ax = fig.add_subplot(1, 2, k + 1)
    ax.scatter(xs, zs, s=0.3, color="#1f77b4", label="surface points (401 x 401)")
    ax.add_patch(Rectangle((true_x0, min(zs)), true_x1 - true_x0, max(zs) - min(zs), fill=False,
                           ec="#2ca02c", lw=1.6, label="true extent X %.5f .. %.5f" % (true_x0, true_x1)))
    ax.add_patch(Rectangle((opt.XMin, opt.ZMin), opt.XMax - opt.XMin, opt.ZMax - opt.ZMin, fill=False,
                           ec="#d62728", lw=1.6, ls="--",
                           label="AddOptimal box X %.5f .. %.5f" % (opt.XMin, opt.XMax)))
    ax.set_xlim(lo, hi)
    ax.set_ylim(zlo, zhi)
    ax.set_title(title, fontsize=9)
    ax.set_xlabel("x")
    ax.set_ylabel("z")
    ax.grid(alpha=0.3)
    if k == 0:
        ax.set_aspect("equal")
        ax.legend(fontsize=7, loc="lower center")
fig.suptitle("local07: optimalBoundingBox(False, False) of makeSphere(8.5) scaled (1, 1, 10/17) misses the surface at -x",
             fontsize=10)
fig.tight_layout()
out = os.path.join(HERE, "local07_optimal_box_scaled_sphere.png")
fig.savefig(out)
print("wrote", out)
