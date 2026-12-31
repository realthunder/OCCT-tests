# Data exchange

The fork's fixes to reading and writing STEP and the other formats
(`TKDESTEP`, `TKXSBase`, and the shape processing they run, `ShapeProcess`
in `TKShHealing`). Most come from the issues of `../occ-issues/`.

```
pictures/make_pictures.sh        # models/pictures, before and after
```

`models/` holds a C++ driver of each fix, built against an install (its
header says how). The pictures are made by `pictures/make_pictures.sh`: the
driver run on the install and on the library the fix changed as it was just
before (`../boolean/pictures/mkold.py` links it from the build tree's own
objects, nothing installed touched), the shapes it read back laid out
(`prep.py`), rendered in the FreeCAD GUI (`../fillet/pictures/render.py`)
and composed (`../boolean/pictures/compose.py`).

## #310: a STEP colour moved to a partner face (`9ba3806e9b`, 2026-10-28)

**The issue.** `../occ-issues/models/issue310_step_color_export.FCStd`: two
cylinders, their top faces coloured, exported to STEP. The moved one's
colours come out right; the other's top colour is written on its bottom
face, and its top has none. The issue's own exports
(`issue310_cylinder_untransformed.step`, `_transformed.step`) show it read
back: the untransformed file's bottom face red, its top uncoloured.

**What was broken.** FreeCAD's `Part::Cylinder` is a prism of the cylinder's
bottom face (`BRepPrimAPI_MakePrism`): its top is that face moved up, one
TShape at two places, the two faces partners. (OCCT's own
`BRepPrimAPI_MakeCylinder` gives two faces since 8.0, and its colours were
right.) The STEP writer processes the shape before writing it (`DirectFaces`
by default, a `BRepTools_Modifier`, which rebuilds every face) and maps its
history back onto the shape it was given, so that a colour found on an
original face reaches the face written. `ShapeProcess_ShapeContext` kept that
history for each sub-shape with its location taken off (OCC21617, for a root
shape with a location): the bottom face and the top were one key, the top's
result replaced the bottom's, and the writer bound one face of the two. The
top, not found with its location, was then looked up without it
(`STEPConstruct::FindEntity`) and found the bottom: its red was written
there, and nothing on itself. Placed, moved by a location on the whole, the
same. With the processing off, or a cylinder with no partners, it was right.

**The fix.** The history is kept for each sub-shape as it is in the root,
only the root's own location left out, in both versions of `RecModif` (a
modification's map and a `ShapeBuild_ReShape`); the root's own key is as
before, and so is every key of a shape with no located sub-shapes.

**The cases.** `models/issue310_step_partner_colours.cpp`: the prism, top red
and bottom blue, written with the writer's defaults and read back; the same
placed (a rotation and a move on the whole); `BRepPrimAPI_MakeCylinder`'s
cylinder; two partner faces in a compound. Before: the prism and the placed
prism the bottom red, the top uncoloured. After: all four as given. FreeCAD's
own export (`ImportGui.export` of a `Part::Cylinder`, top red and bottom
blue, plain and placed) reads back right too.

![#310: before and after](models/pictures/issue310_step_partner_colours.png)

**Validation** (against `c20f921783`): every STEP file of the trees (32: the
fcad tree's IDF part library and the occ-issues models) read with colours
and names, written back and read again, gives the same solids, faces,
volumes, validity and face colours as before, read and read again; fcad's
Import (18) and Part (113) C++ tests and its Part 390 and PartDesign 486
Python tests OK.

## A direction read back as it was written (2026-11-24)

**Found in FreeCAD.** A recompute of `scanner.FCStd` made in a worker
process (`docs/WorkerProcess.md` in FreeCAD, sec 59-60) drew one TechDraw
section view with 20 visible edges where the same recompute made in the
process that holds the document drew 19. The worker reads its copy of the
document from a saved version, and that was enough: this process drew 20
too after a save and a reopen. One shape upstream of the section's fillet,
a binder, came back from the file with one line's direction moved by an ulp
in each coordinate, `(-0.70710678118654735, 0.70710678118654757, 0)` read
as `(-0.70710678118654746, 0.70710678118654768, 0)`. The fillet made of it
differed by about 1e-15, and the section's projection made of that one more
edge, a B-spline 0.0133 long.

**What was broken.** The direction was written exactly, as text with 17
digits and as binary, and lost in the reading. Its square norm was
1 - 1.1e-16: `gp_Dir::Transform()` divides by the norm, and the result is
often unit only to an ulp. `gp_Dir` keeps a vector as given only when its
square norm is 1 within `gp::Resolution()`, which in practice means exactly
1. The readers of `GeomTools_CurveSet`, `_SurfaceSet` and `_Curve2dSet` (text)
and of `BinTools_CurveSet`, `_SurfaceSet` and `_Curve2dSet` (binary) made a
`gp_Dir` of every direction they read, and normalizing a second time moved
it. The frames went the same way. A conic's frame was made again as
`gp_Ax2(P, A, AX)`, an elementary surface's as `gp_Ax3(P, A, AX)` and a 2D
conic's as `gp_Ax22d(P, AX, AY)`, each of which makes its X and Y directions
again from what it is given. So a shape read back was not the shape
written, and an algorithm run on it could give another result.

**The fix.** Inline functions of `GeomTools` (no symbol of the fork's), used
by the six readers:
- `DirAsWritten()` and `Dir2dAsWritten()` keep a direction whose square
  norm is 1 within 4 epsilon as it was written, and normalize any other as
  before.
- `Ax2AsWritten()`, `Ax3AsWritten()` and `Ax22dAsWritten()` make the frame
  as before. Where what they make is the written frame to rounding (each
  coordinate within 16 epsilon), they keep the written point and
  directions.

Each checks what it built through the class's own accessors, and returns
what the class would have made if a layout ever differs from the one it
assumes.

**The cases.** `models/brep_direction_round_trip.cpp`. Binder008's line, its
direction put in as it was in memory. Then 1000 rotations of `(1, 0, 0)`
about `(1, 2, 3)`, each giving a line, a circle, a plane face and a 2D
circle on a plane. Each is written and read back through `BRepTools` and
`BinTools`, and every coordinate of every direction compared bit for bit:

| coordinates read back other than written | before | after |
|---|---|---|
| Binder008's line (of 3) | 2 | 0 |
| lines (of 15000: the line edges and the plane faces' edges) | 690 | 0 |
| circles' frames (of 9000) | 3685 | 0 |
| planes' frames (of 9000) | 3662 | 0 |
| 2D circles' frames (of 4000) | 0 | 0 |

The same for text and binary. 521 of the 1000 rotated directions are not
unit to the last bit. In FreeCAD, the binder made and the binder restored
are the same but for the Checked flag, and the worker's section view has
19 edges, as here.

No picture: what changed is in the last bits of the numbers, and the table
is its record.

**Validation** (against `357a41bfc6`). The fork's suites were run with each
read, the old and the new, switched in one build. Counted alongside:
directions the new read kept that the old one changed, and frames.

| suite | old and new | directions, frames reached | what differs |
|---|---|---|---|
| boolean | 108 PASS | 3, 11 | nothing |
| draft | 105 PASS | 0, 1525 | nothing |
| thickness, level 0, 3, 3 frozen | 696 PASS | 637, 994 | nothing, at 17 digits too (697 lines) |
| fillet, level 0, 4, 4 frozen | 919 PASS, 1 XFAIL | 256, 753 | 31 of 921 lines at 17 digits, no verdict |

The fillet results that move, measured: `issue273_crease_chamfer_e5_2_level3`
8558.7107131 -> 8558.7092224 (1.7e-7 relative), `issue273_rim_run_on_e7_r2`
8559.4294082 -> 8559.4293201 (1.0e-8), then two below 2e-10, and 27 below
1e-12. In both of the first two the faces, edges and vertices are as many as
before. Not a vertex moves, and the largest vertex tolerance (0.03) is the
same: within the shapes' tolerances, so the fix lands plainly (`../README.md`,
"A fix that changes a shape"). Both are on #273's handle, which the suite
already holds to 3e-3 and 5e-3 for the compiler. Its comment gives 8558.7094
for a copy of the shape read, against 8558.7109 for the shape read; the new
read gives 8558.7092. No symbol is added to `TKGeomBase` or `TKBRep`
(`nm -gU`).

## Memory that is not there, told as such (2026-12-30)

**What was broken.** `Standard::AllocateOptimal()` throws
`Standard_OutOfMemory` where there is no memory (since `a38596a9fc`), as
`Allocate()` does. The readers of shapes caught it with every other
`Standard_Failure`. The text readers of a curve, a 2D curve and a surface
(`GeomTools_CurveSet`, `_Curve2dSet`, `_SurfaceSet`) gave a null and read
on: `BRepTools::Read()` said it had read, and the edge had no curve. The
binary readers (`BinTools_CurveSet`, `_Curve2dSet`, `_SurfaceSet`,
`_LocationSet`, `_ShapeSet`, `_ShapeReader`) threw a plain
`Standard_Failure` in its place, and the caller took a full machine for a
file that cannot be read. A program that keeps the file of a shape it could
not read, to read it once more later, needs to know which of the two it was.

**The fix** (`10fc40ab55`). Each of these catches lets
`Standard_OutOfMemory` through, in the readers and in the binary writers.
`TopTools_ShapeSet::Read()` and `Write()` put the classic locale (and
`Write()` its 17 digits) on the caller's stream and gave them back at each
return only; a guard gives them back at a throw as well. The sets are locals
of `BRepTools::Read()` and `BinTools::Read()` and go with the throw; the
shape handed in is not touched. No header and no exported symbol changed.

**The case.** `models/read_without_memory.cpp` (Linux: the bound is
`RLIMIT_AS`). An edge on a B-spline of two million poles is written as text
and as binary, then read in a child process that may have 24 MB more than it
has at that moment; the poles alone take 48 MB.

| | before | after |
|---|---|---|
| text, no bound | read whole | read whole |
| binary, no bound | read whole | read whole |
| text from a stream, no bound | read whole | read whole |
| text, 24 MB more than it has | said read, the edge without its curve | `Standard_OutOfMemory` |
| binary, 24 MB more than it has | another `Standard_Failure` | `Standard_OutOfMemory` |
| text from a stream, 24 MB more than it has | said read, the edge without its curve | `Standard_OutOfMemory`, the stream's locale the caller's |

The stream is one of the caller's whose locale writes a comma for the
decimal point. On a library with the catches and without the guard that row
fails: `Standard_OutOfMemory`, and the stream is left with the reader's
locale.
Writing without memory has no case of its own.

**To know.** A damaged file that states a count too large to be had ends
the same way now: a text file whose curve states two thousand million poles,
read under a bound of 4 GB, was "not read" (`BRepTools::Read()` false) and
is `Standard_OutOfMemory` now. That is no fault: the reader cannot tell a
count that is wrong from one that is only too large for this machine, and a
program that keeps the file's bytes loses nothing by taking it for the
second.

## The outline of a round on a left-handed torus (2026-12-31)

**The symptom.** A cylinder with its lower edge rounded, written to STEP
(`../occ-issues/`, local20; radius 6, height 10, rounded by 2). The solid is
right in memory, after BREP, under booleans across its seam, and it comes
back right through the kernel's own STEP reader, which puts a loop in order
as it reads. The file is not right: the outline of the round's face runs
clockwise about the face's normal, and by ISO 10303-42 the face is then the
rest of its torus. A reader that goes by the standard gets the part with a
groove run round inside it: 965.7200 for 1101.0216, by brep-bench's
measurer, which is how it was found (four shelled solids of the fork, and
upstream's answers to them, called wrong for their files where the solids
were right). The round of the upper edge is written right. Upstream 8.0.1
writes the same file; the line that does it is in 7.7.2 (tag `V7_7_2`:
`STW->FixReorder (Standard_True)`; tag `V7_6_0`: `STW->FixReorder()`).

![the part, the solid, and the file read by the standard](../occ-issues/models/local20_step_round_outline.png)

**What was broken.** The fillet makes the lower round's torus left-handed
(its frame is not direct). The writer first turns such a surface and the
wires of its face (`ShapeCustom::DirectFaces`): the face is then FORWARD on
a direct torus and holds its wire REVERSED; that shape is still right.
`TopoDSToStep_MakeStepWire` takes the wire forward, with its edges as they
are stored, and has `ShapeFix_Wire::FixReorder(true)` put them in order; the
face's bound gets its flag from the wire's orientation
(`TopoDSToStep_MakeStepFace`), so that the stored edges and the flag
together are the loop.

Taken forward, the edges of a wire with a seam do not follow each other on
the surface: an edge turned with its wire runs the other way, but a seam
edge turned also changes to its other curve on the surface, and so stays
where it was. On a surface periodic in both parameters, and only there,
`FixReorder(true)` orders by the ends of the edges on the surface as well as
in space (`ShapeAnalysis_WireOrder` in its mode for both), and that order
may answer "this edge the other way round" (`ShapeFix_Wire::FixReorder()`
then takes `ShapeExtend_WireData::Edge()` of a negative number, the edge
reversed). Begun at the seam, it turned the two circles: the loop written
was the wire as the face has it, and the bound reversed it once more.

A cylinder, a cone and a sphere are not periodic both ways; they are
ordered in space alone, where a closed circle follows either way, nothing is
turned, and they were written right -- the same wire with the same seam.
Begun at a circle instead of the seam, the order turns the seam's two edges,
which are the seam still, and the file is right too: a round with a hole
drilled in it was.

**The fix** (`TopoDSToStep_MakeStepWire.cxx`; no header, no exported symbol
changed). Where the wire is REVERSED and the order turned an edge that the
wire has once, the wire is put in order the way the face has it -- its edges
each turned, in reverse order, where they do follow each other -- and then
taken backward again: the stored edges, in an order in which they follow each
other, for the bound to reverse. If an edge still comes out turned, the
answer is left as it was. A wire that is FORWARD, or whose order turned
nothing or its seam alone, does not come to the new lines.

**The cases.** `models/step_round_outline.cpp`: the cylinder rounded at the
bottom, at the top, at both, each as made and mirrored, and a sector of a
torus (the tube's seam alone) and its mirror; each written into a STEP model
and the model's entities judged in the driver, not by the kernel's reader:
every circle of an outline, taken the way the outline runs it, must have its
face on the left. Five of the eight fail before (the ones with a left-handed
torus), all pass now.

`models/table/` is the wider net (`shapes.py`, `judge.sh`, by OCP): 58
solids -- cylinder, cone, sphere and torus, each whole and as a sector,
alone and cut out of a block, each also mirrored, which gives every one of
the 32 sorts of surface kind x direct or left-handed x with a seam or
without x the face forward or reversed; the rounded cylinders; a bored
block with the hole's edges rounded; a round drilled off its seam (an inner
loop) and on it (the seam in two pieces); a sector with its arcs rounded
and the pocket it leaves in a block (tori without a seam); the rounded
cylinder and a whole torus as NURBS (a spline surface closed and periodic
both ways); one part placed three times, as it is, moved, and mirrored by
its location alone; solids of two shells. Each written before and after and
judged twice, by brep-bench's measurer and by a reader of the entities
(`steploops.py`):

| | before | after |
|---|---|---|
| files wrong by the standard | 12 | 0 |
| files that differ from before (the date line aside) | | 12, the same twelve |
| solids our own reader gives back at another volume | 0 | 0 |

The twelve: the torus sector mirrored and the block less it, mirrored (the
tube's seam alone; 119.3805 read as 332.5695); the cylinders rounded at the
bottom, at both, and mirrored at the top and at both; the bored blocks
rounded at the bottom, at both, and mirrored at the top and at both; the
part placed three times and its mirror (the measurer does not read an
assembly; by the reader of entities, 1 and 3 outlines wrong before, none
after). What the order did, over all 58, the same in six runs: a reversed
wire with nothing turned 174 times; with an edge turned, and put in order the
way the face has it, 14 (one in each of ten of the twelve, one in the part
placed three times and three in its mirror: the outlines that were wrong);
with its seam alone turned, left as it was, 4 (one in each of the four
drilled rounds); an edge still turned the second time, 0; a forward wire
with an edge turned, 0.

A spline surface closed both ways with a REVERSED wire was not tried: the
writer turns elementary surfaces only, and such a wire does not arise by
itself.

The other drivers of this folder give the same before and after, and the
four STEP files of `issue310_step_partner_colours` are the same to the byte.

**Validation** (on Linux, kernel `10fc40ab55` with this): the driver, the
table and local20's script as above, each before and after, the library a
run loaded proved by `ldd`. The library's exported symbols: 13283 before and
after, none differs; no header is touched. brep-bench, whole, with it and
the sheet's fix (`../brep-bench/README.md`): five cases turn from "wrong,
called valid" to pass, four shelled solids and a swept ring, each a solid
that was right with a file that was not; no other case changes. The
program's Python suite on Linux with both, 671 parts and 7481 tests: none
failing. On macOS and on Windows (MSVC) the driver passes its eight
solids, and the program's Part, PMI and export suites pass; the table of
the 58 solids above was run on Linux alone.

## A turned conic that meets its axis (2026-12-31)

**Found in FreeCAD.** A flat elliptic dome, a sketch of a quarter of an
ellipse 6 by 3 turned about its short axis, exported to STEP and imported
again: 0 for a volume of 226.19, and not valid. The same for a hemispheroid,
a tank end, a dished cover with a wall. And a lemon, an arc turned about its
chord, came back valid with 1480.44 for 57.30. Upstream 8.0.1 does the same.

**What was broken.** STEP gives a surface of revolution by its whole
meridian, and there were two faults in what follows from that.

1. *Reading* (`ShapeAnalysis_Surface::ComputeSingularities`). A whole ellipse
   meets the axis twice within its range. The points where a surface closes
   were looked for at the ends of the range alone, where a sphere has them.
   Without the pole no degenerated edge was added, and the outline of the
   face stayed open on the surface. Some came back right, by which way the
   ellipse ran.
2. *Writing* (`TopoDSToStep_MakeStepFace`). A face with no outline but its
   seam and its poles is written with a vertex loop, which stands for the
   whole of the surface. For a sphere that is the face; for an arc turned
   about its chord the surface in the file is the whole circle turned. And a
   face offset from a turned whole ellipse has a surface that covers itself
   twice, with two points at each pole, since the normal is turned over
   beyond it.

**The fix** (no header, no exported function). The reader looks for the poles
of a turned conic inside its range too; there are two at most, and any other
surface has the table of singularities it had. The writer gives those two
kinds of face the arc of the meridian they lie on, as an exact B-spline with
the same parameters, which it did already for a torus that crosses itself.

An arc that ends on the axis is asked for by its ends: whether the crossing at
the very end still counts as inside the arc is up to the rounding, and of 200
placements of one arc 63 had no crossing.

**The cases.** `models/step_turned_conics.cpp`, 35 solids, some of them placed
and mirrored as a part of an assembly is, each written without the curves on
the surfaces and with them (`write.surfacecurve.mode` 0 and 1), read back and
compared in volume, area, validity and largest tolerance (a seam may come back
valid and as thick as the solid). Of the 70, 47 fail before, two of them the
bowl and five of them the parabolic dishes of the last two sections below;
after, none. Two are told as open and not
counted, both with the curves: a slender dome and a slender spheroid whose
ellipse is run up. A whole ellipse covers its solid twice, once with each
half; the reader lays the seam on the one half and the rim on the other. That
is another cause, and not mended here. Without the curves, as FreeCAD writes,
both come back right.

## A ball through IGES (2026-12-31)

**Found in FreeCAD.** A ball exported to IGES and imported again: one face,
its area 0, called valid, and nothing said. A ring and a lemon the same, two
balls beside each other the same; a ball with a ball hollow came back as the
hollow by itself. A ball with any other face on it was right. Upstream 8.0.1
does the same.

**What was broken.** The kernel by its own defaults gives all of them back
right. It is wrong where the curves on the surfaces are left out of the file
(`write.surfacecurve.mode` 0), which FreeCAD sets for STEP, and the IGES
writer goes by the same setting. The one face of a ball has its seam for an
outline, up and down again. With the curves on the surface the two runs lie
on its two sides; given in space alone they are one curve, both were laid on
the same side, and the outline held nothing.

**The fix** (no header, no exported function), in two halves, each enough for
the cases below:

- *Writing* (`BRepToIGES_BRShell`). A trimmed surface of IGES can say that
  its face is the whole of its surface (type 144 with N1 = 0). The writer
  used that for faces flagged as naturally restricted; it now does for every
  face whose outer wire holds only seams and degenerated edges.
- *Reading* (`IGESToBRep_TopoSurface`), for the files there are. An outline
  given in space alone, of which every edge runs back along another one,
  bounds nothing: on a surface which closes on itself and is finite both ways
  the face is the whole of that surface.

When a face is taken as whole, exactly: its outline has no curves on the
surface, and every edge of that outline (the holes are not looked at) runs back
along another one of its edges, and the surface closes on itself one way at
least, and it is finite both ways. A cylinder's skin has two circles that do
not run back, a slit cut into a face is retraced but the rest of the outline is
not, and half a ball has its rim: all stay what they are.

**The cases.** `models/iges_whole_faces.cpp`: 25 shapes, each written as
trimmed surfaces and as an IGES 5.3 solid, with the curves on the surface and
without, read back and compared in area, number of faces, volume (summed from
the faces as they are turned) and validity. Among them faces that must not
become whole: the skin of a cylinder, of a cone, of half a ball, of a zone of a
ball and of a quarter of a ring, each alone, and a square with a slit; and a
ball with a ball hollow, whose inner face is reversed. Of the 100, 11 fail
before, all trimmed surfaces without the curves; none after. The reader alone,
given the 100 files as they were written before, mends those 11 and gives the
other 89 as before. Upstream 8.0.1 reads the new files as this reader does.

## A surface called open for the rounding at its pole (2026-12-31)

**Found in FreeCAD.** A bowl, a slender elliptic dome 3 by 6 with its flat
taken away and a wall of 0.5, came back from STEP with 101.88 for its 42.08,
and valid. Its inner face had one edge of three: the seam and the pole were
gone.

**What was broken** (`ShapeAnalysis_Surface::IsUClosed`, `IsVClosed`). The
largest gap between the two sides of a surface is found over its rows, and the
surface is closed where that is within the precision. A strip narrower than
the precision would pass too, so the gap is also held against the distance from
a side to the middle, in the row that has the largest gap; where the gap is the
greater, the surface is open. The bowl's inner surface has its largest gap,
1.49e-11, in the row at the pole, which is one point: the middle is 6.45e-12
away. Rounding was held against rounding. Called open, the surface had the rim
laid on it with the last point on the wrong side.

**The fix.** Before such a surface is called open, a gap that is within the
precision is held against the widest of the rows (21 of them), here 5. A gap
greater than the precision is open as before, so a surface closed only roughly
gets the answer it had, and so does a narrow strip, whose every row is narrow.

**The cases.** The bowl is one of those of `models/step_turned_conics.cpp`.

## A parabola turned about its own axis (2026-12-31)

**Found in FreeCAD.** A parabolic dish, 12 wide and 9 high, came back from
STEP as its flat alone: volume -56.5 for 254.5, not valid. An offset of it,
written with the curves on the surfaces, came back as nothing, valid.

**What was broken** (`GeomAdaptor_SurfaceOfRevolution::Load`). The frame of a
surface of revolution takes its X direction from a point of the meridian off
the axis. Where the first point is on the axis, it took the last one. A
parabola as STEP has it is endless: at the parameter 2e100 it is 5e199 up the
axis and 2e100 beside it, the cross product comes to nothing, and `gp_Dir`
throws. Every projection of a point on the surface (`Extrema_ExtPS`) ended so.
`ShapeAnalysis_Surface::ValueOfUV` catches it and answers with the middle of
the surface, whatever the point. A hyperbola gave a frame of not-a-numbers,
without a word; its dish was read right all the same.

**The fix.** Where the meridian has an infinite end and the point taken gives no
direction (nothing beside the axis, or not a number), a point near by is taken.
Any other meridian has the frame it had. Compared over 7,290 of them (parabolas,
hyperbolas, an ellipse, lines, a Bezier curve, an offset; whole and cut; about
axes through them, beside them and across): the 6,584 frames that were sound
are the same to the last bit.

**The cases.** Three parabolic dishes, one of them placed, an offset of one,
and a hyperbolic one, in `models/step_turned_conics.cpp`.
`models/revolution_frames.cpp` makes the 7,290 frames: it fails where one is not
a number, or throws for a curve other than a straight line (368 before, none
after), and prints them all, for comparing two kernels.
