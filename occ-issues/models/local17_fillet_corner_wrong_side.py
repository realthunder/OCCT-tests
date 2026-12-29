# local17: two edges filleted together, and at the vertex they share the
# result goes to the wrong side of the input: a little is added between two
# outer edges, whose fillets may only take away, or taken between two inner
# ones. The result passes every check. Points thrown round the vertex are
# asked for the wrong side, and how deep they lie in it.
# Run: FreeCADCmd local17_fillet_corner_wrong_side.py
import random

import FreeCAD
import Part

V = FreeCAD.Vector


def four_blocks():
    """Four cubes of 12 round the origin"""
    octants = [(1, 1, -1), (1, 1, 1), (1, -1, -1), (-1, 1, 1)]
    boxes = [Part.makeBox(12, 12, 12, V(*[min(0, 12 * c) for c in o])) for o in octants]
    return boxes[0].fuse(boxes[1:]).removeSplitter().Solids[0]


def post20():
    """A post turned by 20 degrees, its corner on the corner of a plate"""
    post = Part.makeBox(10, 10, 20)
    post.rotate(V(0, 0, 0), V(0, 0, 1), 20)
    return Part.makeBox(60, 60, 10, V(0, 0, -10)).fuse(post).removeSplitter().Solids[0]


def edge(shape, p, q):
    """The edge between two points"""
    for e in shape.Edges:
        ends = [v.Point for v in e.Vertexes]
        if (
            min(
                ends[0].distanceToPoint(p) + ends[1].distanceToPoint(q),
                ends[0].distanceToPoint(q) + ends[1].distanceToPoint(p),
            )
            < 0.01
        ):
            return e
    raise ValueError("no such edge")


def deepest(shape, result, corner, radius, inner, count=6000):
    """How deep the result lies on the wrong side, by points round the corner"""
    rnd, deep = random.Random(7), 0.0
    holds, lacks = (shape, result) if inner else (result, shape)
    for _ in range(count):
        q = corner + V(*[rnd.uniform(-radius, radius) for _ in range(3)])
        if holds.isInside(q, 1e-7, False) and not lacks.isInside(q, 1e-7, False):
            deep = max(deep, min(s.distToShape(Part.Vertex(q))[0] for s in lacks.Shells))
    return deep


def main():
    blocks, post = four_blocks(), post20()
    o, rim = V(0, 0, 0), V(0, 10.6418, 0)
    for name, shape, corner, ends, inner in (
        ("four cubes, inner edges", blocks, o, (V(0, 12, 0), V(12, 0, 0)), True),
        ("four cubes, outer edges", blocks, o, (V(-12, 0, 0), V(0, -12, 0)), False),
        ("post on a plate's corner", post, rim, (V(0, 60, 0), V(-3.4202, 9.3969, 0)), False),
    ):
        edges = [edge(shape, corner, e) for e in ends]
        for radius in (0.5, 2.0):
            try:
                result = shape.makeFillet(radius, edges)
            except Part.OCCError:
                print("%-25s r %g: refused" % (name, radius))
                continue
            print(
                "%-25s r %g: valid %d, %.3f on the wrong side"
                % (name, radius, result.isValid(), deepest(shape, result, corner, radius, inner))
            )


if __name__ in ("__main__", "local17_fillet_corner_wrong_side"):
    main()
