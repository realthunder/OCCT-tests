# Mesher checks

The fork's fixes in the mesher (`BRepMesh`): `run_tests.py`, run as the other
suites, `FreeCADCmd tests/fork/mesh/run_tests.py`.

## A plate with many holes

A flat face with many round holes took far more memory than its triangles.
Meshed by `Shape.tessellate()` on Linux, before and after:

| holes | tolerance | points | before | after |
|---|---|---|---|---|
| 400 | 0.1 | 50404 | 1031 MB, 12.5 s | 271 MB, 1.9 s |
| 400 | 0.01 | 91604 | 2451 MB, 32.9 s | 529 MB, 5.9 s |
| 3000 | 0.1 | 378004 | ended at 14 GB | 1296 MB, 26 s |
| 3000 | 0.01 | 687004 | ended at 14 GB | 2932 MB, 78 s |

The mesher keeps the circle round each triangle in every cell of a search grid
that the circle covers. The thin triangles between neighbouring points of a
hole's edge have circles that reach over the whole face, so nearly all entries
were theirs. A circle whose box is a sixteenth of the face or more is now kept
once, in one cell looked at for every point, and the two lists are put together
in the order of the indices: the triangles are the same to the last one, over
101 shapes of these suites at three finenesses (3.2 million triangles).

**The case.** `many_holes`: the plate of 400 holes at 0.01, in a process of its
own (`many_holes.py`): its triangles and its area, and at most 1200 MB.

`Shape.tessellate(t)` in FreeCAD takes the angle from the tolerance, 5 t +
0.005 and at most 0.1 rad, so a very small tolerance gives very many points: at
0.00046 a hole of radius 3 gets 1726 where the tolerance alone asks for 180.
