# Plain shapes with equal numbers

77 shapes anybody draws -- a box, a plate with a hole, a boss, an L, a cup, a
pipe -- each with two numbers that are the same: the wall as thick as the
round, the offset as wide as the hole, the chamfer as long as the edge, two
rounds that take the whole face between them. In a drawing such numbers are
the usual thing; for a kernel each is the place where a face shrinks to a
line or a point. A few shapes have the number a little under or over it, to
show which side is sound.

They are made by FreeCAD's commands as a user gives them, each as a new
object, so at the newest fix level of the kernel, and not by the kernel's
calls at level 0 as brep-bench's are. The two are run side by side after
every fix to the kernel: **a shape that was right and is not is a fault of
the fix; a refusal that becomes right is a gain**, and its line in the table
is brought up to date with the kernel that lands.

```
FreeCADCmd everyday/everyday.py
```

takes about a minute, prints the lines that differ from `shapes.tsv` and the
counts, and ends with status 1 where something was lost. It runs on
upstream's OCCT too and then compares with upstream's column. What it takes
from the environment is said at its head. A line of the table is one shape,
the command that makes it, its volume, and what comes back.

## How a line is read

| result | what it means |
|---|---|
| right | the volume is the figure, to 1e-6 (1e-5 for a sweep, whose surface is approximated), and the shape is valid |
| right, the deep check complains | the same, and BOP's argument check finds something |
| invalid | the volume is the figure and the shape is not valid |
| wrong *volume* | another volume; "invalid" after it where the kernel says so. Without that word nothing tells the user |
| refused | the command failed and said so |

Every figure is reckoned in the script from the numbers of the shape, by a
formula or by a sum over sections, with nothing asked of the kernel. Only the
volume is judged: a shape of the right volume with a face in the wrong place
would pass, and has not been looked for.

## What it says (2027-01-01)

Upstream: OCCT 8.0.1. Fork: `0e947a3700`, which is `9db802ad6d` and the fixes
of `../thickness/README.md`, secs 131 to 136, and of `../fillet/README.md`, "A
chamfer that touches a hole"; sec 131 made the 39th, secs 135 and 136 -- a
wall, or a shrinking, exactly as large as a round -- the five after it, the
chamfer the 45th. Linux, one FreeCAD on both, its libraries changed and
nothing else.

| command | shapes | upstream right | fork right | fork refused | fork wrong |
|---|---|---|---|---|---|
| Fillet | 21 | 5 | 10 | 11 | 0 |
| Chamfer | 10 | 2 | 2 | 8 | 0 |
| Thickness | 14 | 4 | 10 | 4 | 0 |
| Offset | 9 | 2 | 4 | 5 | 0 |
| Draft, and an extrusion's taper | 6 | 2 | 2 | 4 | 0 |
| Cut and Fuse of shapes that touch | 11 | 11 | 11 | 0 | 0 |
| Revolution and Sweep | 6 | 6 | 6 | 0 | 0 |
| **all** | **77** | **32** | **45** | **32** | **0** |

Upstream refuses 43 and gives 2 of the right volume that are not valid; it has
none wrong either.

- **Joining, cutting, turning and sweeping are sound.** What moves a face or
  eats one is not.
- **One that upstream makes and the fork refuses**: a box whose wall is its
  height, which leaves a full block. (The chamfer that just touches the round
  hole beside it was the other, until `0e947a3700`.)
- In three shapes of Thickness nothing is left to hollow (their names say
  so). The figure is the full body, but a refusal is a fair answer there.

Left out, since what is right there is a choice and not a figure:

- A pocket's floor rounded by more than the corners of the pocket: its corners.
- An edge whose round runs into a round hole behind it. The fork and upstream
  both have the ball roll on the rim of the hole there: the round keeps its
  radius, touches the front, and passes through the rim. For a round of 6, and a
  hole of radius 4 whose axis is 9 behind the edge, a sum over such sections
  gives 22686.9974 for the block, and that is what comes out. The round made
  first and the hole cut after gives 22685.7343. Both are sound. An earlier
  version of this folder held the shape to the second and called the first
  wrong.
