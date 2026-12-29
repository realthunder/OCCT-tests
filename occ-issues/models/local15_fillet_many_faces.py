# local15: a fillet or a chamfer that ends where more than four faces meet
# took the program down. Cubes of 12 round one point, named by the signs of
# their octants, and a post turned by 45 degrees with its corner on the rim
# of a plate: every edge at that point, each tried in a process of its own.
# Run: FreeCADCmd local15_fillet_many_faces.py
import os
import signal

import FreeCAD
import Part

V = FreeCAD.Vector
FIVE = [(-1, 1, -1), (-1, 1, 1), (1, -1, -1), (1, -1, 1), (1, 1, 1)]
SIX = [(1, 1, -1), (1, -1, 1), (1, -1, -1), (-1, 1, 1), (-1, 1, -1), (-1, -1, 1)]


def cubes(octants, a=12.0):
    boxes = [Part.makeBox(a, a, a, V(*[min(0.0, a * c) for c in o])) for o in octants]
    return boxes[0].fuse(boxes[1:]).removeSplitter().Solids[0]


def post45():
    post = Part.makeBox(10, 10, 20)
    post.rotate(V(0, 0, 0), V(0, 0, 1), 45)
    return Part.makeBox(60, 60, 10, V(-30, 0, -10)).fuse(post).removeSplitter().Solids[0]


def outcome(shape, make, radius, index):
    """'made', 'refused', 'invalid' or 'CRASH', found in a child process"""
    pid = os.fork()
    if pid == 0:
        for s in (signal.SIGSEGV, signal.SIGABRT):
            signal.signal(s, signal.SIG_DFL)
        try:
            code = 0 if getattr(shape, make)(radius, [shape.Edges[index]]).isValid() else 2
        except Exception:
            code = 1
        os._exit(code)
    status = os.waitpid(pid, 0)[1]
    return (
        "CRASH"
        if os.WIFSIGNALED(status)
        else ("made", "refused", "invalid")[os.WEXITSTATUS(status)]
    )


def main():
    crashes = 0
    for name, shape in (("five cubes", cubes(FIVE)), ("six cubes", cubes(SIX)), ("post", post45())):
        for i, e in enumerate(shape.Edges):
            if not any(v.Point.Length < 1e-6 for v in e.Vertexes):
                continue
            found = [
                outcome(shape, make, r, i)
                for make in ("makeFillet", "makeChamfer")
                for r in (0.5, 2.0)
            ]
            crashes += found.count("CRASH")
            print(
                "%-10s Edge%-3d fillet 0.5, 2: %s, %s  chamfer 0.5, 2: %s, %s"
                % ((name, i + 1) + tuple(found))
            )
    print("crashes: %d" % crashes)


if __name__ == "__main__" or __name__ == "local15_fillet_many_faces":
    if not os.environ.get("LOCAL15_SHAPES_ONLY"):
        main()
