# Picture for occ-issues local15 and local16: each shape and its result
# beside it. local15: the five cubes with the edge two of them touch along
# filleted at 4, the six with an edge of the notch; local16: the L-shaped
# block chamfered at 2 along the inner edge and an edge of its foot, fused
# (left, wrong) and extruded (right). Run by scripts/gui-test.sh of FreeCAD;
# writes the two PNG files into $GT_OUT.
import os
import sys

import FreeCAD
import FreeCADGui
from PySide import QtCore, QtGui

os.environ["LOCAL15_SHAPES_ONLY"] = "1"
sys.path.insert(0, os.environ.get("MODELS", os.path.dirname(os.path.abspath(__file__))))
import local15_fillet_many_faces as many  # noqa: E402
import local16_chamfer_inner_and_outer_corner as ell  # noqa: E402

V, OUT = FreeCAD.Vector, os.environ["GT_OUT"]


def image(shape, eye):
    doc = FreeCAD.newDocument("P")
    o = doc.addObject("Part::Feature", "S")
    o.Shape = shape
    o.ViewObject.ShapeColor, o.ViewObject.LineWidth = (0.75, 0.78, 0.85), 2
    o.ViewObject.Deviation = 0.05
    view = FreeCADGui.getDocument(doc.Name).ActiveView
    view.setViewDirection(tuple(-c for c in eye))
    FreeCADGui.SendMsgToActiveView("ViewFit")
    FreeCADGui.updateGui()
    name = os.path.join(OUT, "one.png")
    view.saveImage(name, 480, 420, "White")
    FreeCAD.closeDocument(doc.Name)
    return QtGui.QImage(name)


def row(name, shapes):
    all_ = QtGui.QImage(480 * len(shapes), 420, QtGui.QImage.Format_RGB32)
    painter = QtGui.QPainter(all_)
    for i, (shape, eye) in enumerate(shapes):
        painter.drawImage(480 * i, 0, image(shape, eye))
    painter.end()
    all_.save(os.path.join(OUT, name))


def run():
    five, six = many.cubes(many.FIVE), many.cubes(many.SIX)
    down = [e for e in five.Edges if e.CenterOfMass.distanceToPoint(V(0, 0, -6)) < 1e-6]
    side = [e for e in six.Edges if e.CenterOfMass.distanceToPoint(V(6, 0, 0)) < 1e-6]
    row(
        "local15_fillet_many_faces.png",
        [
            (five, (1, 1, -1)),
            (five.makeFillet(4, down), (1, 1, -1)),
            (six, (1, 1, 1)),
            (six.makeFillet(4, side), (1, 1, 1)),
        ],
    )
    s, pictures = (1, 1, -1), []
    for make in (ell.fused, ell.extruded):
        shape = make(s)
        pair = [ell.edge_at(shape, V(10, 10, 0)), ell.edge_at(shape, V(15, 20, 0))]
        pictures += [(shape, (2, 3, -2)), (shape.makeChamfer(2, pair[::-1]), (2, 3, -2))]
    row("local16_chamfer_inner_and_outer_corner.png", pictures)
    with open(os.environ.get("GT_RESULT", os.path.join(OUT, "result.txt")), "a") as f:
        f.write("PASS\nDONE\n")
    os._exit(0)


QtCore.QTimer.singleShot(1500, run)
