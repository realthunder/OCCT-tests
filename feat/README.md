# Features: the tool up to a face of the base

Cases for the fork's fixes to `BRepFeat` (`TKFeat`), which FreeCAD's
PartDesign pad and pocket call for "up to a face": the kernel is asked for
the tool alone (`BRepFeat_MakePrism`, mode 2, "just the feature") and the
program fuses or cuts it itself.

## Running

`up_to_face.cpp` and `build_shape.cpp` are C++ drivers; the header of each
says how to build it against an install. A line per case, exit code 1 on a
failure.

## "Just the feature" up to a face of the base itself (2026-12-31)

**The symptom.** A pad from one wall of a channel up to the other wall, the
until face the base's own: the tool came back 400 long, through the whole
base and more -- 40000.0001 for 4000. So did a pocket from a block's top up
to its bottom face, a revolution up to a wall (31154.1271 for 6857.3281),
and a drafted prism (35251.1370 for 7312.6311, or an invalid 1905.0095 for
1853.5268). The program passes a copy of the face, which was right; a caller
of the kernel who passes the face itself got the above.

**The cause.** Upstream 8.0.1 in that mode chooses among the parts of the
tool outside the base, a choice made for the feature fused: a pocket has no
such part (done, no solid), a pad across a rib comes back in two. The fork
(`d0ad46e75a`, #953; `e8e2758d6f`, #985) hands the tool back at once. Where
the from and until shapes are none of the base's own the tool has been cut
at them a few lines before. At faces of the base itself nothing had been
cut.

**The fix** (`47c6dee009`, `BRepFeat_Form::GlobalPerform`). In that mode a
face of the base bounds the tool as any other face does: the tool is cut at
it. Where the cut leaves nothing -- the until face is the face the profile
lies on -- it is not done, `BRepFeat_EmptyCutResult`, as with a copied face.

**The rows.** Each asks for one valid solid of its volume with the face made
from the profile's first edge among its faces: the pad across the channel
(4000) and up to a copy of the wall (4000, right before too); the pocket top
to bottom (10000); a profile on a side through to the far side (10000); the
channel with a rib in the way (4000, one solid); the pocket across a hollow
(10000, one solid); three walls on a plate, from one's face to another's
(4000, 3000, and 8000 through the wall between); the revolution
(6857.3281, the part of a ring between two planes); the drafted prism
closing and opening (1853.5268, 7312.6311: a frustum of the square, its
corners rounded where it opens); and the until face the profile's own, not
done. 12 of the 13 fail on `456879b774`.

![the base with the until face in magenta; the tool before and now](up_to_face.png)

**What is left as it is.** Up to two faces at once nothing is cut (the
whole tool), and up to a round face the tool is cut at the far side of it
(5978.9669 for 2021.0331): both are `BRepFeat::Tool`'s, which makes a solid
of the until faces' open shell, and are what a copied face gives too. From
and until the same face gives an answer nobody means. With neither from nor
until (`PerformThruAll`) the tool is three times a height taken from the
bounds, whole; upstream there gives the parts outside the material. OCCT's
`tests/feat/featprism` I1 to I4 want only the pieces of the tool outside
the material and stay red by design: "just the feature" here is the tool
between its bounds, material or not, which is what a pad and a pocket ask.
`BRepFeat_MakePipe` threw in every set-up tried, on upstream too, and has no
row.

## Many faces into shells: no call for each (2027-01-01)

**The symptom.** `LocOpe_BuildShape`, which puts a feature's faces together
into shells and solids, ended the program on some 3500 faces: a sheet of 60
by 60 squares, a ball in 3480 triangles.

**The cause.** Its two walks -- from an edge over its faces to their edges,
and over a shell's faces to turn each as its neighbour asks -- went down by
a call for every edge and every face, as deep as the shape is large, and
the stack was through.

**The fix** (`9db802ad6d`, `LocOpe_BuildShape.cxx` alone, no header). Both
are loops over a list of the steps not yet finished: the same walk in the
same order.

**The rows.** `build_shape.cpp`: sheets of 400 and 3600 faces, balls of 224,
3480 and 6240, a box in a box with one apart, and the three boxes' faces
given by turns with two loose faces; each asks for the numbers of solids,
shells and faces. The old code ends in the second row. Run with a kind, a
size and a file it writes the answer as a BRep: with those the answers were
compared, the old code against the new, and are the same bytes -- on the
rows the old code runs, and, with a stack of 4 GB given to it, on the
sheets of 3600 and 10000 faces and the balls of 3480 and 6240.
