# points.py -- the boolean suite once more, every cut, common and fuse of
# solids in it checked by points at random: a point is in the common when it is
# in both, in the cut when in the one and not the other, in the fuse when in
# either. It tells of a part lost without any volume wanted, where the volumes
# of the three agree with each other and are wrong (README.md, "#617: one line
# for two branches of a section").
#
#     FreeCADCmd tests/fork/boolean/points.py
#
# env: SUITE  another file of cases, in place of run_tests.py
#      NPTS   points for each operation (200), three of four of them in the box
#             both shapes share. A lost part of a tenth of that box is missed by
#             60 points in one run of a hundred.
#
# The suite's source is run with each such call passed through _op(). Points
# nearer a face than twice the loosest vertex, or 1e-3, are left out. It prints
# only operations with a wrong point, or with most points left out.
import ast
import os
import random

import FreeCAD as App
import Part

F = os.environ.get(
    "SUITE", os.path.join(os.path.dirname(os.path.abspath(__file__)), "run_tests.py")
)
OPS = ("cut", "common", "fuse")
N = int(os.environ.get("NPTS", "200"))
done = [0, 0, 0]


def solids(s):
    return bool(s.Solids)


def state(s, p, t):
    a, b = s.isInside(p, t, True), s.isInside(p, t, False)
    return None if a != b else a


def check(name, a, tools, res, line):
    if not all(solids(x) for x in [a] + tools):
        return
    r = random.Random(1180)
    done[0] += 1
    bad = []
    n = [0, 0]
    A = a.BoundBox
    B = Part.makeCompound(tools).BoundBox
    I = A.intersected(B)
    U = Part.makeCompound([a] + tools).BoundBox
    tol = max(
        [1e-3]
        + [2 * v.Tolerance for s in [a, res] + tools for v in s.Vertexes if v.Tolerance < 0.1]
    )
    for k in range(N):
        X = I if (k % 4 and I.isValid()) else U
        p = App.Vector(
            r.uniform(X.XMin, X.XMax), r.uniform(X.YMin, X.YMax), r.uniform(X.ZMin, X.ZMax)
        )
        ia = state(a, p, tol)
        it = [state(t, p, tol) for t in tools]
        ir = state(res, p, tol) if solids(res) else False
        if ia is None or None in it or ir is None:
            n[1] += 1
            continue
        want = (
            (ia and not any(it))
            if name == "cut"
            else (ia and any(it)) if name == "common" else (ia or any(it))
        )
        n[0] += 1
        if want != ir:
            bad.append(p)
    done[1] += n[0]
    if bad:
        done[2] += 1
    if bad or n[0] < N // 4:
        os.write(
            1,
            (
                "\nPTS line %d %s: %d of %d points wrong, %d left out%s\n"
                % (
                    line,
                    name,
                    len(bad),
                    n[0],
                    n[1],
                    ", first %.3f %.3f %.3f" % tuple(bad[0]) if bad else "",
                )
            ).encode(),
        )


def _op(line, a, name, *args, **kw):
    res = getattr(a, name)(*args, **kw)
    if name in OPS and isinstance(a, Part.Shape) and isinstance(res, Part.Shape):
        t = args[0] if isinstance(args[0], (list, tuple)) else [args[0]]
        try:
            check(name, a, list(t), res, line)
        except Exception as e:
            os.write(1, ("\nPTS line %d %s: not checked, %s\n" % (line, name, e)).encode())
    return res


class T(ast.NodeTransformer):
    def visit_Call(self, n):
        self.generic_visit(n)
        f = n.func
        if isinstance(f, ast.Attribute) and f.attr in OPS:
            return ast.copy_location(
                ast.Call(
                    ast.Name("_op", ast.Load()),
                    [ast.Constant(n.lineno), f.value, ast.Constant(f.attr)] + n.args,
                    n.keywords,
                ),
                n,
            )
        if (
            isinstance(f, ast.Call)
            and isinstance(f.func, ast.Name)
            and f.func.id == "getattr"
            and len(f.args) == 2
        ):
            return ast.copy_location(
                ast.Call(
                    ast.Name("_op", ast.Load()),
                    [ast.Constant(n.lineno)] + f.args + n.args,
                    n.keywords,
                ),
                n,
            )
        return n


tree = ast.fix_missing_locations(T().visit(ast.parse(open(F).read(), F)))
ex = os._exit


def end(c):
    os.write(
        1,
        b"\nPTS through: %d operations, %d points, %d operations with a wrong point\n"
        % tuple(done),
    )
    ex(c)


os._exit = end
g = {"__name__": "__main__", "__file__": F, "_op": _op}
exec(compile(tree, F, "exec"), g)
end(0)
