# Regression tests for the fork's fixes in the mesher (BRepMesh).
#
# Run with any FreeCAD build linked against this OCCT:
#
#     FreeCADCmd tests/fork/mesh/run_tests.py
#
# Exit code is 0 when no case fails. See README.md for what each case covers.

import math
import os
import subprocess
import sys
import traceback

import Part

HERE = os.path.dirname(os.path.abspath(__file__))


def emit(line):
    # FreeCAD redirects sys.stdout into its own console, which swallows
    # script output under FreeCADCmd - write straight to fd 1.
    os.write(1, (line + "\n").encode())


# Every case here pins what the fork does (see boolean/run_tests.py).
if hasattr(Part, "hasOCCTFunction") and not Part.hasOCCTFunction("TKBRep", "SetFuncShowTopoShape"):
    emit("SKIP: not the OCCT fork (TKBRep has no SetFuncShowTopoShape)")
    emit("summary: SKIP=1")
    sys.stdout.flush()
    os._exit(0)

results = []


def report(name, ok, what):
    results.append(ok)
    emit("%-44s %s  %s" % (name, "PASS" if ok else "FAIL", what))


def guarded(fix):
    try:
        fix()
    except Exception:
        report(fix.__name__, False, "raised: " + traceback.format_exc().splitlines()[-1])


# A flat plate with 400 round holes at a tolerance of 0.01, meshed in a process
# of its own. The circle of a thin triangle between two points of a hole's edge
# covers most of the plate and was kept in every cell of the search grid it
# covers: 2450 MB and 33 s, against 530 MB and 6 s (README.md, "A plate with
# many holes"). The mesh has no point inside the face, so its triangles are as
# many as the points and twice the holes, less two; its area is that of the
# plate less the holes' polygons.
def many_holes():
    limit = 600
    try:
        out = subprocess.run(
            [sys.executable, os.path.join(HERE, "many_holes.py")],
            timeout=limit,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        ).stdout.decode("utf-8", "replace")
    except subprocess.TimeoutExpired:
        report("many_holes", False, "not back after %d s" % limit)
        return
    lines = [x for x in out.replace("\r", "\n").split("\n") if x.startswith("RESULT ")]
    if not lines:
        report("many_holes", False, "no result: " + out.strip()[-120:])
        return
    nodes, triangles, area, most, took = (float(x) for x in lines[0][7:].split("|"))
    n = (nodes - 4) / 400
    want = 210.0**2 - 400 * n / 2 * 9 * math.sin(2 * math.pi / n)
    report(
        "many_holes mesh",
        triangles == nodes + 798 and abs(area - want) < 1e-6 * want,
        "%d triangles (want %d), area %.4f (want %.4f)" % (triangles, nodes + 798, area, want),
    )
    report(
        "many_holes memory",
        0 < most <= 1200,
        "%.0f MB at most (want <= 1200), %.1f s" % (most, took),
    )


guarded(many_holes)

failed = results.count(False)
emit("---")
emit("summary: PASS=%d%s" % (results.count(True), "  FAIL=%d" % failed if failed else ""))
sys.stdout.flush()
os._exit(1 if failed else 0)
