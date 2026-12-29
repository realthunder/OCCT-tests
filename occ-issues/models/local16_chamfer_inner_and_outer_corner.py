# local16: the chamfer of the inner edge of an L-shaped block together with an
# edge of its foot takes far too much away at the corner they share, and the
# result passes every check. The block fused of two boxes, in the eight ways
# it can face; the same block extruded from its outline is right.
# Run: FreeCADCmd local16_chamfer_inner_and_outer_corner.py
import itertools

import FreeCAD
import Part

V = FreeCAD.Vector


def box(low, high, s):
    p, q = [a * k for a, k in zip(low, s)], [a * k for a, k in zip(high, s)]
    return Part.makeBox(*[abs(a - b) for a, b in zip(p, q)], V(*[min(a, b) for a, b in zip(p, q)]))


def fused(s):
    foot, wall = box((0, 0, -10), (20, 20, 0), s), box((0, 0, 0), (10, 20, 15), s)
    return foot.fuse(wall).removeSplitter().Solids[0]


def extruded(s):
    outline = [(0, 0, -10), (20, 0, -10), (20, 0, 0), (10, 0, 0), (10, 0, 15), (0, 0, 15)]
    points = [V(*[a * k for a, k in zip(p, s)]) for p in outline]
    solid = Part.Face(Part.makePolygon(points + points[:1])).extrude(V(0, 20 * s[1], 0))
    if solid.Volume < 0:
        solid.reverse()
    return solid


def edge_at(shape, point):
    vertex = Part.Vertex(point)
    return min(shape.Edges, key=lambda e: e.distToShape(vertex)[0])


def main():
    for name, make in (("fused", fused), ("extruded", extruded)):
        bad = runs = 0
        worst = 0.0
        for s in itertools.product((1, -1), repeat=3):
            shape = make(s)
            inner = edge_at(shape, V(10 * s[0], 10 * s[1], 0))
            for y in (0, 20):
                outer = edge_at(shape, V(15 * s[0], y * s[1], 0))
                alone = shape.Volume - shape.makeChamfer(2, [outer]).Volume
                for pair in ((inner, outer), (outer, inner)):
                    result = shape.makeChamfer(2, list(pair))
                    lost = shape.cut(result).Volume
                    runs += 1
                    bad += lost > 1.3 * alone
                    worst = max(worst, lost)
        print(
            "%-9s chamfer 2: %d of %d take too much; most taken %.2f, the edge alone %.2f"
            % (name, bad, runs, worst, alone)
        )


if __name__ in ("__main__", "local16_chamfer_inner_and_outer_corner"):
    main()
