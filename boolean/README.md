# Booleans and the general fuse

The fork's fixes met through the booleans and the general fuse
(`BOPAlgo_Builder`, what FreeCAD's Split, Fragments, Cut and Fuse run), what
they call -- the surface intersections -- what makes their arguments --
the transforms of a shape -- and what measures their results, the volume
and area integrals. Most come from the issues of `../occ-issues/`.

```
FreeCADCmd tests/fork/boolean/run_tests.py      # the cases, through FreeCAD
FreeCADCmd tests/fork/boolean/points.py         # the same, each result checked by points
pictures/make_pictures.sh                       # models/pictures, before and after
```

`models/` holds a C++ driver of each fix, built against an install (its
header says how); `run_tests.py` runs the same cases through FreeCAD's
`Part`. The pictures are made by `pictures/make_pictures.sh`: the driver run
on the install and on the library the fix changed as it was just before
(`pictures/mkold.py` links it from the build tree's own objects, nothing
installed touched), the results laid out (`prep.py`), rendered in the
FreeCAD GUI (`../fillet/pictures/render.py`) and composed (`compose.py`).

## #64: a plane and a cylinder under a fuzzy value (`ed990cf61b`, 2026-10-28)

**The issue.** `../occ-issues/models/issue064_boolean_split_seam.FCStd`: a
Split of a cylinder (r 25, h 35) by an extruded S-curve, reported wrong near
the cylinder's seam. The Split runs the general fuse with the document's
Tolerance as its fuzzy value -- 3 mm in the file. At 0, 1e-5, 0.1, 1 and 2.5
it is valid, two solids; at 0 the pieces are 42396.3536 and 26325.9857
(integrated to 1e-9; together the cylinder's 68722.3393) with the seam at
the cut or turned 37, 90 or 180 deg away: the seam split of the report is
made, and was before this fix. (Part's default `Volume` reads the pieces up
to 1.6 apart with the seam's place: an integration error, not the shape.)
At 3 the result is invalid, one solid of 22907.4464, and only with the seam
at the cut. The cut crosses the seam three times (z 10.71, 23.61, 34.36) and
between the crossings stays within 2.83 and 0.85 of it: within 3 mm the cut
is the seam edge for 24 mm, and the vertices on it take tolerances of 8 to 14
on a cylinder 35 high. That is what the fuzzy value asks for; it is left so.

**What was broken.** Looking for that, a plain case failed: the cylinder
split by a plane tilted off its axis, y = k (z - zc), came back one solid,
uncut, from a fuzzy value of half the sine of the tilt -- 0.05 at k 0.1,
0.17 at 0.35, 0.35 at 1 -- wherever the plane lay and wherever the seam was.
The plane/cylinder pair had no section curve at all.
`IntAna_QuadQuadGeo::Perform(gp_Pln, gp_Cylinder, ...)` takes the plane for
parallel to the axis when `|sinda - Tol| < Tol`: the sine of the angle
between them against a length. At the default tolerance that is a plane
parallel within 2e-7; at the tolerances a fuzzy value gives the faces, a
plane tilted by up to 2 Tol radians. The two lines it then gives for the
section miss the cylinder (7.2 off at its top for k 0.35, Tol 0.5), and the
pair comes out of the face/face intersection with no curve. Upstream's #1176 (`797d3259df`, 2026-03) had added
the sound test beside it -- the axis's deviation from the plane over the
cylinder face's height, `sinda * H < 2 Tol`, a length against a length --
but kept the old one, either sufficing.

**The fix.** When the face's height is known (`H > 0`, as `IntPatch` and
`IntTools_FaceFace` give it), the height test alone decides; the old one
stays for an unbounded cylinder (`H = 0`). Below 2e-7 rad the angle is
parallel whatever `H`, as the old test made it at the default tolerance. For
a face no higher than 1 nothing changes (the height test then accepts
whatever the old one did). `IntTools_FaceFace` already sends an ellipse
longer than 1e5 times its width to the walking intersection, so a nearly
parallel plane the stricter test now leaves to the ellipse is not handed to
BOP as one.

**The cases.** `models/issue064_fuzzy_plane_cylinder.cpp` and
`run_tests.py`: k 0.1, 0.35 and 1, fuzzy 0, 0.1, 0.5 and 1, the seam at the
cut and turned 90 deg away -- 24 runs. Each must give two valid solids and,
with the seam away, each within 1% of its volume at no fuzzy value. Before:
14 of the 24 one uncut solid. After: all pass. With the seam at the cut a
fuzzy value merges the plane's crossing of the top rim, k 0.64 from the
seam's vertex there, into that vertex (the short section edge between them
collapsed too): the top's chord starts that far from where its arc ends, the
gap closed by the vertex's tolerance, and the volume integrals read that
loop short -- 1.8% at most here. A valid shape within its tolerances, which
is what a fuzzy value asks for; those runs are asked for the two valid
solids only.

![#64: before and after](models/pictures/issue064_fuzzy_plane_cylinder.png)

**Still a limit.** At a fuzzy value near a twentieth of the cylinder the
pair loses its section again: k 0.1 from 2.2, where the height test itself
(3.48 against 4.4) takes the plane for parallel -- the lines it gives lie
within the tolerance (0.58 off at Tol 2.2), yet the face/face intersection
again keeps no curve (not followed further); and k 1 from 1.1, from another
cause, not looked at.

**Validation** (against `0b44bd01ba`, the kernel before): Part 390 and
PartDesign 486 tests OK; the fillet suite PASS=815 XFAIL=1, thickness 378,
draft 105, as before; the six fillet sweeps (12242, 12242, 3921, 3921, 2614,
3921 runs) and the three draft sweeps (1222, 500, 114) not one result
changed; the thickness sweep right in all 928 runs by its reference.

## #580: a degenerated edge on a plane lost by a transformed copy (`c20f921783`, 2026-10-28)

**The issue.** `../occ-issues/models/issue580_mirror_crash.FCStd`: mirroring
a part (a MultiTransform's Mirrored, the whole shape) gave an invalid shape,
and the fuse that follows crashed (2022, OCC 7.5). Today the fuse does not
crash, but the mirror of the part, `Pad003` (valid, 700.9305), is invalid:
652.3448 by the volume integrals -- the volume the document's Body stored --
and its fuse with the part invalid too.

**What was broken.** Pad003's face 19, a plane, holds a degenerated edge, one
with no 3D curve, only its pcurve. `BRepBuilderAPI_Transform` with a copy
rebuilds the shape through `BRepTools_Modifier`, and
`BRepTools_TrsfModification::NewCurve2d` gives no new pcurve for an edge on a
plane: `BRep_Tool` projects an edge's 3D curve onto a plane when its pcurve
is asked for. A degenerated edge has nothing to project; it was left with no
curve at all, its face `NoCurveOnSurface`. Not the mirror's alone: a copied
rotation and a scale of Pad003 were invalid the same way; only a move
without a copy, a location, was not.

**The fix.** On a plane, `NewCurve2d` declines only an edge that has a 3D
curve; one without carries its pcurve over as on any other surface (a
plane's parameters are unchanged by a rigid move or a mirror; a scale goes
through the surface's parametric transformation, as for the others).

**The cases.** `models/issue580_mirror_degenerated.cpp` on
`models/issue580_pad003.brep` (#580's Pad003), and `run_tests.py`: the part
mirrored about the XZ plane, moved with and without a copy and scaled by 2,
each valid with the volume it should have; its fuse with its mirror valid,
twice the part less their common (1209.5704). Before: the mirror, the copied
move, the scale and the fuse invalid. After: all pass.

![#580: before and after](models/pictures/issue580_mirror_degenerated.png)

**What is left of #580.** The document no longer recomputes to the mirror:
its Chamfer (two distances, 5 and 2, on a circle and two lines of `Pad001`)
fails first. The kernel makes that chamfer -- exactly the stored 476.2935 --
on the edges the file names, with the distances on the faces it gave them.
Recomputed (8.0.1 renumbers the shape), the same three edges are named
again, but the face each edge lists first, which a two-distance chamfer
gives the first distance, is now the pad's base for all three, where 5 does
not fit; given the other way round the kernel refuses it on the stored shape
too. A FreeCAD matter (which face a two-distance chamfer measures from is not
kept through a rebuild), not the kernel's.

**Validation** (against `ed990cf61b`): Part 390 and PartDesign 486 tests
OK; the fillet suite PASS=815 XFAIL=1, thickness 378, draft 105, as before;
the six fillet sweeps and the three draft sweeps not one result changed; the
thickness sweep right in all 928 runs by its reference.

## #613: a section lost to a seam a hair off its start (`59ca72bbcc`, 2026-10-28)

**Where it was met.** `../thickness/`'s #613: a filleted part, its top and
bottom removed inward. The cap at the top meets the part's cone at the
ridge's ends; the offset cone, enlarged, was cut by the cap's plane in a
whole circle -- and the pave filler gave no section: the cap was never cut,
kept whole, and the thick solid refused as the input unhollowed.

**What was broken.** The cone's seam lay 2.1e-8 off u = 0 (its pcurves a
hair less than the period apart), where the circle the plane cuts from it
starts. On a radius of 21 that is 4e-7 in space, within the vertices'
tolerance of the circle's end: no vertex was made at the circle's bounds,
the seam's vertex standing for them -- at 2.1e-8. `PutClosingPaveOnCurve`
closes a closed curve by putting the vertex found at one bound at the
other too, and looked for it by its parameter (within 1e-9): none was
found, the circle kept one pave, made no block, and the section was empty.
Any whole turn does it -- a plain cylinder or cone, its seam 1e-8 or 2e-8
off u = 0, cut by a plane square to its axis, has no section; at 0, 1e-9,
5e-8 and beyond it has.

**The fix.** With no pave at a bound by its parameter, a pave whose vertex
is at a bound in space -- within the vertex's tolerance and the curve's --
is taken for it, unless the other bound already has one; the closure test
after it is as before.

**The cases.** `models/issue613_seam_section.cpp` and `run_tests.py`: a
cylinder's and a cone's face (radius 21.2, a whole turn) with the seam at
0, 1e-9, 1e-8, 2e-8, 5e-8 and 1e-6, cut by the plane z = 0, each giving the
whole circle (its length to 1e-6). Before: the four at 1e-8 and 2e-8 empty.
After: all twelve.

![#613: before and after](models/pictures/issue613_seam_section.png)

**Validation** (against `37cb17ed8e`): Part 390 and PartDesign 486 tests
OK; the fillet suite PASS=815 XFAIL=1, thickness 381 (with #613's new
cases), draft 105, boolean 39; the six fillet sweeps and the three draft
sweeps not one result changed; the thickness sweep right in all 928 runs.

## A section's tangent end at a corner (`e9ded0215d`, 2026-10-29)

**Where it was met.** A box (80 x 50 x 40) split by a B-spline dome (a
network surface, z 22 to 32), the dome's four edges filleted (r 3), a
thickness 2 inward with the bottom removed, the Arc join: refused
(`BRepOffset_UnknownError`, the offset shell empty). Found by a peer
session's B-spline fillet work; its shape is `models/dome_fillet_r3.brep`.

**What was broken.** At each corner of the dome two fillets meet in a mitre
and both meet the dome tangentially, so the three faces' normals agree at
the corner and the offsets of the two fillets are tangent to each other at
the corner's offset. Their section is a curve that passes that corner at a
hair's distance -- 4 to 7e-4, to the side, not through it -- and its end
lies across the boundary of one of the faces (1.3 to 1.9e-4 out, with the
curve's tolerance 1e-5). `PutBoundPaveOnCurve` gives an end a vertex only
if it is on both faces, and `PutStickPavesOnCurve` takes a vertex of both
for it only within 4.5e-4 and with the faces tangent at the end itself (to
0.006 deg; they part at 0.025 to 0.037 deg there): the section had one end,
no block, no edge. In the thickness the mitre pairs were not cut, and the
offset shell fell apart. All four corners alike; upstream the same.

**The fix.** An end that is not on both faces and has no vertex takes the
nearest vertex lying on both -- one they share or one their vertices merged
into -- if the faces are tangent at it (the pave filler's own crease
criterion) and stay within the curve's tolerance of each other all the way
from the end to it: the distance times the sine of the angle between the
faces at the end (here 2 to 4e-7) -- and the vertex is near the end, within a
tenth of the curve's chord. The vertex's tolerance grows to the distance.

**The cases.** `models/dome_tangent_corner.cpp` and `run_tests.py`: the
offsets (-2) of each mitre pair made alone, sectioned: one edge, 1.7038
long. `../thickness/`'s `dome_tangent_corner_in` and `_in_inter`: the
thickness, valid, 20254.4308 -- the shape less the part above z = 0 of the
offset of it carried down to z = -10 gives 20254.4292 (that offset failed
before too). Before: no edge on any pair, the thickness refused. After: all.

![A section's tangent end at a corner: before and after](models/pictures/dome_tangent_corner.png)

**Validation** (against `19c89dc908`): Part 390 and PartDesign 486 tests
OK; the fillet suite PASS=815 XFAIL=1, thickness 400 (with the two new
cases), draft 105, boolean 43; the six fillet sweeps and the three draft
sweeps not one result changed; the thickness sweep right in all 928 runs,
not one changed.

## #617: a volume integrated a point or two a span (`2c45873435`, 2026-11-01)

**Where it was met.** #617's sketch: a revolution cut by the plane z = 0
(Approximation on), the section's two lobes padded 100. FreeCAD showed the
pad's volume as 92341; it is 71190.80. Its shapes are
`models/issue617_revolution.brep` and `models/issue617_prisms.brep`.

**What was broken.** `BRepGProp`'s plain volume and area integrals
(`BRepGProp_Gauss`, what `Shape.Volume` and `Shape.Area` run) integrate a
face along its boundary edges with one Gauss rule per edge, and across the
face with one rule per point, each capped at 61 points over the whole edge
or the whole range. The section's lobes are degree 8 B-splines of 29 spans,
their knots bunched where the cut turns: one rule of 61 points over 29
spans gives a point or two a span, and no polynomial rule integrates a
piecewise curve across its knots. Each lobe's area came out 343.65 for
355.95, the prisms' volume 91909 for 71191 (29% over), their area 3% short.
Any B-spline curve or surface of many spans, or of knots bunched, is
integrated as badly; upstream the same.

**The fix.** Where a rule over the whole edge or range would give a span
fewer points than its degree asks, the integral is taken span by span: the
edge is broken at its pcurve's knots and where it crosses the face's own
knots (a B-spline surface's, or the B-spline basis of an extrusion or a
revolution), the range across the face at the surface's knots in that
direction, each piece with its own rule. An edge and a face with no such
knots are integrated as before, to the bit.

**The cases.** `models/issue617_gprop_prism.cpp` and `run_tests.py`: the
prisms' volume and area against what does not come from the integrals --
each lobe's area by the shoelace over a dense polygon of its curve, times
the height, and the curve's length. Before: volume 91908.84 for 71190.80,
area 23709.16 for 24367.92. After: within 1e-10 of both.

![#617: a volume integrated a point or two a span: before and after](models/pictures/issue617_gprop.png)

**What it moved.** Volumes only, and only where a B-spline has more spans
than one rule follows; never a shape. The suites' references moved, each
toward the adaptive integral: 13 of the fillet suite's (1e-7 to 6e-6 --
#273's `Fillet001` and #962's slanting side), FreeCAD's Part test of the
ellipse's thickness (608.6631 to 608.6621) and PartDesign's loft of
`FaceRefs_fork_whole_names` (12238.1843 to 12238.1739, the adaptive
integral's to 2e-12). In the fillet sweeps 5175 results moved their
volume, by at most 4.3e-4 (#474's `Fillet003` at `V26:44,53@1`, now the
adaptive integral's; it was 0.82 off), the others by less than 1e-4;
in the thickness sweep 10, in the last digit printed. Over 80121 shapes of the sweeps and
models, 2634 moved, by 1e-4 or more only #617's, a dome's and #423's, each
closer to the adaptive integral or a dense polygon. The plain integral's
order on an offset surface was left at 18 points: the ellipse's thickness
read 608.66 for 609.89, the next section's fix.

**Validation** (against `d0d93c69c2`): Part 390 and PartDesign 486 tests
OK, plain and frozen; the fillet suite PASS=815 XFAIL=1, plain and frozen
(the 13 references moved); thickness 463 XFAIL=1 at levels 0 and 1, plain
and frozen; draft 105, boolean 44; the thickness sweep right in all 928
runs in the four modes; the three draft sweeps not one result changed; the
six fillet sweeps not one status, face count or tolerance changed.

## An offset surface integrated at 18 points (`54de50c4c1`, 2026-11-01)

**Where it was met.** FreeCAD's Part test of thickness on seam faces and an
ellipse (`test_thickness_of_seam_faces_and_an_ellipse`): a prism on an
ellipse of 10 x 5, its top removed, 1 outward -- 608.6621 by the volume
integral where the solid is 609.8911 (a fine mesh: 609.889), and its bottom
removed, 1 inward, 473.2070 for 474.1842. The thickness's wall is the
offset (`Geom_OffsetSurface`) of the prism's.

**What was broken.** An offset surface carries its basis's unit normal, and
the integrands with it the square root of the basis's speed. For an ellipse
of a by b that has zeros off the real axis by about atanh(b/a) -- 0.55 for
10 x 5, 0.2 for 10 x 2 -- where the normal turns fastest, and one Gauss rule
over the whole turn converges only as fast as that distance against the
range allows. `BRepGProp_Face` gives an offset surface the default order,
18 points over the range: 0.08% short on the 10 x 5 ellipse, 5% on 10 x 2,
15% on 10 x 1. More points over the whole range do not cure it (60 points:
4e-4 on 10 x 2).

**The fix.** An offset surface whose basis's normal turns unevenly along u
or v -- the fastest turning more than 1.2 times the slowest, sampled on
three iso lines -- has its range in that parameter cut into pieces, each
integrated with a rule of 20 points, the way the B-spline spans of "#617: a
volume integrated a point or two a span" are. The zeros lie off the axis by the inverse of
the turning at its peak, and further off with the distance from the peak
(an ellipse's turning is d / (t^2 + d^2) about a peak of 1 / d), so the
pieces are graded toward the peaks: spaced by the integral of the square
root of the turning times its maximum, 1 / sqrt(t^2 + d^2) about such a
peak -- a few pieces each time the distance grows tenfold, at most 64; 12
on the 10 x 2 ellipse, 16 on 30 x 1. It is the basis's normal that is
sampled, the one the integrands carry: the offset's own turns back where
the offset folds, beyond a radius of curvature, and the integrands pass
smoothly through. A normal turning evenly (an offset cylinder's, a
circle's) has no such zero, and is integrated as before.

An offset of a B-spline (or of an extrusion or a revolution of one) is cut
at every knot of its basis inside the face as well, not only when one rule
cannot follow that many spans: the offset's derivatives take in the
basis's next ones, which jump at a knot. A face of the corpus, an offset by
-2 of a degree 2 B-spline curved between its knots at u = 0 and 4.115 and
flat beyond, reached 0.00127 past one of them: its area element doubles
there, and a rule across the jump converged on nothing -- 1.5e-4 off with
the rule over the whole range, and wandering by as much as more pieces were
put in. Cut there, it is the same to 1e-15 at any number of pieces (and a
dense mesh agrees).

Along an edge not cut at its own knots, each piece keeps the rule the whole
edge would have had, when that is the finer. Since `2c45873435` an edge cut
only where it crosses the face's knot cuts took each piece with the span's
rule (8 points on a cubic) in place of the edge's (up to 61): coarser, not
finer. An interpolated 9 x 7 cubic B-spline face (FreeCAD's Surface test of
a split, `waveFace`) read 251.376140 for 251.377801, 64 times further off
than before; it reads 251.377797 now. A face of #346's corpus with a near
pinch inside a span: 4804.61886 by the span's rule, 4804.62607 by the
edge's, 4804.62500 adaptively.

**The cases.** `models/offset_surface_gprop.cpp` and `run_tests.py`: a prism
on an ellipse (10 x 5, 10 x 2, 6 x 5, 10 x 1, 30 x 1; height 8), offset by 1
(and 10 x 5 by -1) with the Intersection join -- the wall the offset of the
prism's, the caps planes -- against Steiner: the offset region's area
pi a b + L d + pi d^2, its curve L + 2 pi d (L the ellipse's length), the
solid that region times 8 + 2 d. Before: 0.08% to 18% off. After: within
2e-8 (30 x 1), the others 4e-10.

![An offset surface integrated at 18 points: before and after](models/pictures/offset_surface_gprop.png)

**What it moved.** Volumes and areas only, never a shape. The ellipse's
thickness: 608.6621 to 609.8911 (top, out) and 473.2070 to 474.1842
(bottom, in) -- FreeCAD's Part test and the thickness suite's four
ellipse references, each now Steiner's (`thickness/sweep/hand.py`), as are
the thickness sweep's 16 ellipse results. Over 80049 shapes of the sweeps
and models, 479 moved; of the 409 not degenerate, 389 moved closer to a
build giving an offset 60 points over the whole range. The largest, 1.5e-4,
are seven shapes of #613's corpus holding the offset of the degree 2
B-spline above, now converged (the 60 point rule is as far off: it crosses
the knot too); next a shape of the dome corpus, 6.7e-6, now the 60 point
rule's to 3e-10. The integrals over
those shapes took 28% longer (556 s for 434 s), most of it the edge rule
on #346's offsets (2.5 s to 5.2 s a shape) and #617's fuse. In the fillet
sweeps 125 results moved their volume, by the edge rule, at most 7.3e-7
(#876's fillets of 10, by 0.0044): each to within 1e-7 of the adaptive
integral, ten times nearer than it was (`E76@10`: 6017.2417 to 6017.2372,
adaptively 6017.2368).

**Validation** (against `e276ca1858`): Part 390 and PartDesign 486 tests
OK, plain and frozen; the fillet suite PASS=815 XFAIL=1, plain and frozen;
thickness 463 XFAIL=1 at levels 0 and 1, plain and frozen (its four
ellipse references moved); draft 105, boolean 50; the thickness sweep right
in all 928 runs in the four modes (16 ellipse volumes moved, to Steiner's);
the three draft sweeps not one result changed; the six fillet sweeps not
one status, face count or tolerance changed.

## An ellipse's extrusion: its area integrated at 18 points (`8655926813`, 2026-11-02)

**Where it was met.** Measuring the offset fix above: the plain area of a
prism on an ellipse (no offset) was off too -- 1.8e-5 on 10 x 5, 0.1% on
10 x 2, 0.45% on 30 x 1 -- where its volume came out exact. A pad of an
ellipse, FreeCAD's `Shape.Area`.

**What was broken.** The same integrand as an offset's: the area element of
an extrusion of a curve is the curve's speed times the extrusion's, the
square root of a polynomial in the curve's derivatives, with zeros off the
real axis where the curve turns fastest; a revolution's carries the speed
of the curve revolved. `BRepGProp_Face` gives both the default order, 18
points over the whole range. The volume integrand has no square root and
was exact.

**The fix.** An extrusion and a revolution are cut in pieces as an offset
is, where their own normal turns unevenly: an extrusion in u (along its
curve), a revolution in v (its curve; the turn about the axis is even). Cut
in pieces, an extrusion or a revolution of a B-spline is cut at every knot
of the curve as well, as an offset is: a piece across a knot follows
nothing. #617's revolution (a cubic of four spans, revolved) shows why: its
volume read 62064.29 for 62081.90, 3e-4 short, and now agrees with its
meridian integrated directly (Pappus, span by span, refined) to 1e-12.

**The cases.** `models/extrusion_area_gprop.cpp` and `run_tests.py`: a
prism on an ellipse (10 x 5, 10 x 2, 6 x 5, 10 x 1, 30 x 1; height 8)
against 2 pi a b + 8 L, and four spheroids -- half an ellipse revolved
about its axis, 10 x 2, 10 x 5 oblate, 2 x 10, 5 x 10 prolate -- against
their closed forms. Before: the prisms 1.4e-8 to 0.45% off, the spheroids
up to 1.7e-4 (10 x 2). After: within 2e-15.

![An ellipse's extrusion: its area integrated at 18 points: before and after](models/pictures/extrusion_area_gprop.png)

**What it moved.** Over 79992 shapes of the sweeps and models, 7: #617's
revolution and its pad (3e-4 in volume, 9e-4 in area, now exact), four of
#617's fuses (invalid, their faces' wires crossing) and a face of #64's
split, an extrusion of a cubic, 1.6e-6 in area (2302.8428 to 2302.8390;
Green's theorem over its pcurves, refined: 2302.8390). The integrals over
them took 0.8% longer, but for the two invalid fuses of #617 (133 s and
142 s to 222 s each).

**Validation** (against `73a6940466`): Part 390 and PartDesign 486 tests
OK, plain and frozen; the fillet suite PASS=815 XFAIL=1, plain and frozen;
thickness 463 XFAIL=1 at levels 0 and 1, plain and frozen; draft 105,
boolean 59; the thickness sweep right in all 928 runs in the four modes,
not one result changed; the three draft sweeps not one result changed; the
six fillet sweeps not one status, face count, tolerance or volume changed.

## A B-spline integrated across its knots (`66c168acc5`, 2026-11-03)

**Where it was met.** Measuring the extrusion fix above on an ellipse made
a B-spline: GeomConvert's exact rational one (three spans of degree 2, C1
at its knots). The prism on it, 10 x 2, came 1.2e-3 off in area and 1.4e-3
in volume, where on the ellipse itself it was exact.

**What was broken.** A Gauss rule across a knot of a B-spline converges
only as a power of its points: the integrand's derivatives jump there.
`2c45873435` (#617 above) cut a B-spline at its knots only where a rule of
61 points could not give each span its degree's share, so a curve of few
spans was integrated across them: the caps' edge, one rule of 18 points
over the whole ellipse (61 points: still 1e-4). Over each span alone the
rule converges as over a smooth curve: 6 points 2e-7, 16 exact.

And where an edge crosses a surface's knot is found on a sampling of the
edge: a sample landing on the knot exactly gave a product of zero on both
sides, and the knot was missed. An oblate spheroid, half the ellipse's
B-spline revolved (its knots GeomConvert's, 3 pi / 2, 2 pi, 5 pi / 2), has
its seam run from the first to the last, the middle sample on the middle
knot: 6.9e-6 over in area.

**The fix.** A B-spline -- a surface in u or v, the curve of an extrusion
or a revolution, an edge's curve on the face -- is cut at every knot
inside the range, every period of a periodic one, each span with
2 (degree + 1) points, 10 more for a rational one (a third of a turn of a
conic wants 16). An edge's knots are its own curve's on the face, mirrored
for a reversed edge as `BRepGProp_Face` loads it. A sample on a knot is
the crossing.

**The cases.** `models/bspline_knots_gprop.cpp` and `run_tests.py`: prisms
on the B-spline ellipse (10 x 5, 10 x 2, 10 x 1, and 10 x 2 made
periodic), a plate 30 x 20 with the ellipse cut through it (its edge
reversed on the plate's faces), and the spheroids 10 x 2 and 2 x 10,
against closed forms. Before: the prisms 7e-4 to 1.9e-3 off, the plate
6.5e-4, the oblate spheroid 6.9e-6 (the prolate one was exact). After:
within 1e-15.

![A B-spline integrated across its knots: before and after](models/pictures/bspline_knots_gprop.png)

**What it moved.** Over 79992 shapes of the sweeps and models, 1184 of
those with a volume and an area moved, 662 by more than 1e-7, 4 by more
than 1e-5 -- at most 3.2e-5, faces of #363's groove and its sweeps --
and each toward the same integral taken with 61
points a span, but one, as far from it (6e-7) either way. The integrals
over them took 4.9% longer (the rational spans' points, mostly on #346's
offsets), but for #617's invalid fuses.

In the fillet suite nine volumes moved past their references, #273's handle
and Fillet001 and #309's refined arch: at most 0.11 (`issue273_handle_foot_e11_r2`,
8585.0031 to 8585.1123, 1.3e-5), each now the integral at 61 points a span
to 1e-11 and the adaptive one (`BRepGProp` with an epsilon, the old
library) to its last printed digit; their references are those. The fillet
sweeps moved 2471 volumes of the vertex sweeps, 538 of the edge sweep, 205
of the large radii, 418 of the chamfers, at most 3.5e-5: #876's fillets and
chamfers at 2, 0.30 high before, now the 61-point and adaptive integrals'
(twelve largest checked, the same way). Not one status, face count,
tolerance or BOP check changed. The draft chains sweep has one result
changed: `issue631_Fillet003 18 13 5` failed (RefilletFails) and now makes
a valid solid of 19 faces. FreeCAD's cell draft joins the edges the draft
split before refilleting, and keeps the join only if the volume stays
within 1e-9 (`CellDraft.cpp`, `joinSplitEdges`); the old integral gave the
solid two volumes further apart than that, its edges split and joined, and
the join was refused.

**Validation** (against `318d7f1478`): Part 390 and PartDesign 486 tests
OK, plain and frozen; the fillet suite PASS=815 XFAIL=1, plain and frozen
(its nine references moved); thickness 463 XFAIL=1 at levels 0 and 1,
plain and frozen; draft 105, plain and frozen; boolean 65 (59 and the six
cases above); the thickness sweep right in all 928 runs in the four modes,
not one result changed; the draft sweeps the same but the result above,
and volumes within 1e-6; the six fillet sweeps not one status, face count
or tolerance changed.

## The adaptive integral refined along the edges only (`15ce0973f6`, 2026-11-03)

**Where it was met.** Checking #617's prisms (above) against the
adaptive integral, `BRepGProp::VolumeProperties` given a precision: 14258
for 71191, the error it reported 1.6e-13. The prisms on an ellipse of the
extrusion fix came 0.2% to 11% short in area. FreeCAD never asks for it
(`Shape.Volume`, `Shape.Area` and the rest run the plain integrals); in
OCCT, the Draw commands and `ShapeUpgrade_FaceDivideArea` do.

**What was broken.** Given a precision, the integral runs along the
face's edges and, at each point of the rule there, across u from the
face's first u. The rule along the edges is refined until its error
estimate meets the precision. The one across u never was: its target
`EpsU` was set only where its refinement gave up, and its error `ErrorU`
never updated after the first pass -- so, since `GProp_SGProps`, one rule
over the surface's spans: the whole range of an extrusion, a revolution or
an offset, whatever its curve. Along an edge of an extrusion running in v
the integrand does not change, both rules agree, and the error reported is
nothing.

**The fix.** The integral across u is refined until the largest interval's
error estimate is within the precision of the integral's own size, as the
one along the edges is, the estimate taken on both rules along the edge.
It starts from the breaks the plain integral takes: the knots of an
extrusion's or a revolution's B-spline curve, of an offset's basis, and
where the normal turns unevenly -- 32 bisections of one interval could not
resolve #617's 29 spans (4.9e-7 off at 1e-8, worse than at 1e-6). A face
with no edges starts from them along v too.

**The cases.** `models/adaptive_gprop.cpp`, at a precision of 1e-6: the
prisms on an ellipse of the extrusion fix (10 x 5, 10 x 2, 6 x 5, 10 x 1,
30 x 1), the 10 x 2 one on GeomConvert's B-spline, the four spheroids, and
#617's prisms (`models/issue617_prisms.brep`), against the closed forms
and the shoelace. Before: the prisms on the ellipse 0.2% to 11% short in
area and 2.1e-5 over in volume, the B-spline one 6% over in volume, #617's
80% short in volume and 6% over in area, each reporting 2e-9 or less; the
spheroids right (a revolution's u is the turn, its rule exact). After:
within 4e-9 (#617's 4e-11); the prolate spheroids 1.9e-8 off as before,
inside the 3.5e-7 they report. No case in `run_tests.py`: FreeCAD's Python
reaches only the plain integrals.

![The adaptive integral refined along the edges only: before and after](models/pictures/adaptive_gprop.png)

**What it moved.** The adaptive integrals only; the plain ones not by a
bit over 16004 shapes of the sweeps and models (every fifth). Of the 521
with a volume and an area, the adaptive volume came more than 1e-5 off the
plain one in 15 before, 1 after; the area in 8 before, none after; those
further off than before by a few 1e-7 at most, at the precision asked. The
one left is #617's revolution (`pad_deg8`): 4% off before, 2.2e-5 after
with an error of 1.7e-5 reported, converging as the precision tightens;
its edges carry tolerances to 39, their curves on the face not the face's
boundary, the plain and adaptive integrals of its faces apart by twice.
Of the 953 with an area, the adaptive one more than 1e-5 off the plain one:
10 before, 2 after -- a sliver of the dome corpus, 2.8% before and 3.6e-5
now (an area of 0.0237 in a square of 82 on the surface: the difference of
integrals 1e5 times larger, the two apart by 1e-10 of those), and a shape
of #346's sweep with an edge 2e100 long, its area 1e104 either way, the
same before and after. None further off than before by more than twice and
1e-7. The adaptive integrals took 15.4 s for 11.2 s over those shapes.

**Validation** (against `89c3ee61f3`): Part 390 and PartDesign 486 tests
OK, plain and frozen; the fillet suite PASS=815 XFAIL=1, plain and frozen;
thickness 463 XFAIL=1 at levels 0 and 1, plain and frozen; draft 105,
plain and frozen; boolean 65; the thickness sweep right in all 928 runs in
the four modes; the draft and fillet sweeps -- every result, face count,
volume and tolerance -- the same, as FreeCAD never calls the adaptive
integrals.

## #617: the pad's bottom edge projected across the revolution's seam (`3c35c64037`, `6abd543fc8`, 2026-11-06)

**Where it was met.** #617's Pad again, the fuse of the revolution with the
two prisms padded from its cut by z = 0 (`models/issue617_revolution.brep`,
`models/issue617_prisms.brep`). Every general fuse of the two carried an edge
of tolerance 36 to 39, plain or under a fuzzy value of 1e-6 to 1e-4, and the
plain one took 184 s.

**What was broken.** The revolution's profile is a closed B-spline, not
periodic: the surface is closed in v, its two v bounds one circle (blue
below). The prism's bottom edge is the revolution's cut and lies on it; it
starts on that circle, runs once round the lobe and comes back to it from the
other side. The pave filler builds the edge's pcurve on the revolution by
projection (`ProjLib_ProjectedCurve`). Two faults:

- The walk (`ProjLib_CompProjectedCurve`) came to v's upper bound at the end,
  and the guard against traps on a revolution's v bounds
  (`UpdateTripleByTrapCriteria`, OCCT bug 25892) searched that last point
  afresh, found the lower bound -- the same circle -- and took it. The pcurve
  ran back across the whole v range on its last step: 36.5 off. The guard put
  the walk's side back across a period only.
- The walk was approximated in at most 16 segments, which cannot follow a
  degree 8 B-spline of 29 spans, its knots bunched where the cut turns: 0.80
  off at any tolerance. More segments alone left the pcurve 37.9 off, the
  seam alone 0.80.

**The fix.** The guard keeps the walk's side across a closed, non-periodic
direction's range too. Where the caller set no limit on the segments, the
curve has more spans than the 16 segments allowed and the approximation
misses its tolerance, the segments are doubled, up to 256, and the best result
kept; one within its tolerance, or of a curve of fewer spans, is left as it
was, to the bit.

**The cases.** `models/issue617_seam_pcurve.cpp` and `run_tests.py`: the
pcurve at the edge's tolerance (1e-7) and a fuzzy value's (1e-5), against the
edge -- 3.51e-7 and 1.01e-6 off (the edge itself is 3.5e-7 off the
revolution), ending at v's upper bound; before, 36.5 off at both, ending at
the lower. The general fuse plain and at 1e-6, 1e-5 and 1e-4: done, its
largest edge tolerance 1.0e-5 to 5e-6 (39.2, 35.9, 36.5, 36.5 before), in 0.7
to 1.8 s (166 s, 3.2, 3.1, 2.9). The fuse itself stays wrong after this fix
alone (the revolution only, 62081.90), the next section's.

![#617: the pad's bottom edge projected across the revolution's seam: before and after](models/pictures/issue617_seam_pcurve.png)

**What it moved.** The dome's thickness with the Intersection join
(`../thickness/run_tests.py`, `dome_join_in`, `_in_2`, `_out`, `_out_2` and
`_out_level0`), by the more segments: 10416.4066, 20254.6343, 11010.4747 and
22629.4365 to 10416.1020, 20254.1121, 11010.2576 and 22628.9082. The shapes
move at most 2.2e-4, 8.2e-4, 1.8e-4 and 8.4e-4 (points on every face, each
way), where their edges have tolerances of 8.7e-4 to 2.8e-3: within them,
so plain. The outward ones came toward sec 33's estimate (11010.25 and
22628.7); the inward ones went from the booleans' 10416.5477 and 20254.4292,
0.45 and 0.32 off (0.14 and 0.21 before), those booleans themselves made
with 16 segments. Nothing else in the suites or the sweeps; over the
thickness corpus (1072 runs) nothing changes. Validation: the next
section's, made over both.

## #617: a pad's wall standing on a revolution along its bottom edge (`11d03d433c`, 2026-11-06)

**Where it was met.** The same fuse, `BRepAlgoAPI_Fuse` (what FreeCAD's
Pad runs to add a pad to its body): invalid, 93428 in 69 s; under a fuzzy
value of 1e-5 valid and wrong, 119660, a wall kept whole. The right volume is
127114: the revolution's 62081.90 and the prisms' 71190.80, less their
common part, 6164 by vertical rays through the prisms' base; the prisms 0.01
above or below the cut fuse to 127121 and 127107.

**What was broken.** Each prism's bottom edge lies on the revolution, and the
prism's wall stands on the revolution along it -- tangent to it at the two
points where the revolution turns vertical over the edge, (18.47, 46.91) and
(50.34, 23.83). There a second branch of the wall's section leaves the edge,
climbs to z 7.64 at the wall's seam and comes back: between it and the edge
the wall is inside the revolution, and must be cut off. The pave filler
found the edge on the revolution (an edge/face common block, all of it), and
nothing at the two points: no edge/face intersection marks them, the edge
being on the face all along. And the walking lines of the section lose
their way a few 1e-3 off them, through the crossing of two branches: one
stops 0.0015 short of the first point, one runs on past the second along the
edge itself. Their ends had no vertex to come to, and the branch got no
edge.

**The fix.** In the edge/face pass, an edge found on a face is split where a
face of its own is tangent to that face: where the sine between their
normals about the edge, (N_F x N_G) . T, changes its sign clearly -- both
normals lie in the plane square to the edge, the edge being on both. Faces
that do not cross along the edge, and two planes, are left alone. In
`MakeBlocks`, a section curve passing within d of such a vertex is given it,
as the tangent end of the dome's section is (above): if the faces stay within
the curve's tolerance of each other from the curve to the vertex (d times the
sine between them there), d is under a tenth of the curve, and the faces are
tangent at the vertex. Only the vertices the edge/face pass put there, and
not for a curve running along edges the two faces share already, judged
evenly along its length (a walking line's parameter is not: one ran along the
edge for 99% of its range, then climbed the branch for half its length) --
its pieces go to those edges, and a vertex grown to reach its end would stay
grown.

**The cases.** `models/issue617_pad_fuse.cpp`: the fuse plain and at 1e-6,
1e-5 and 1e-4 -- valid, one solid, 127113.19, 127110.26, 127112.25 and
127114.47, in about 1 s; the vertices at the two points to 0.0023 (0.0062 at
1e-6), the curves' distance from them. Before (with the pcurve fixed): the
revolution only, 62081.90, invalid plain and at 1e-5. The prisms shifted
0.01, 0.001 or 1e-4 up or down fuse as before, to the bit. #617's model
(`../occ-issues/models/issue617_intersection_pad.FCStd`, one lobe padded):
the Pad valid, one solid, 94597.28 in 0.3 s, where the revolution's 62081.90
and the pad's 35595.40 less their common part, 3079.8 by vertical rays, give
94597.5; invalid before, 62081.89.

![#617: a pad's wall standing on a revolution along its bottom edge: before and after](models/pictures/issue617_pad_fuse.png)

**What it moved.** Nothing in the suites or the sweeps; over the thickness
corpus (1072 runs) nothing changes.

**Validation** (both fixes, against `975d306ac4`, on Linux): Part 390,
PartDesign 486 and ShapeStorage 63 tests OK, plain and frozen; thickness
PASS=570 at levels 0 and 1, plain and frozen; the thickness sweep 928 of 928
in the four modes; the fillet suite PASS=815 XFAIL=1, plain and frozen;
boolean 67 (65 + these 2). Draft 104 and 1 FAIL, plain and frozen, as on the
fork before them: `new_roof_L_a-30` fails on Linux ("FaceVanishes"), 105 on
macOS. Every case line the same but those named above. PartDesign crashed
twice in 13 full runs, both in `TestFillet.TestFilletSlivers.
testBaseOutsideTheBody`, FreeCAD's link check (`GeoFeatureGroupExtension::
getGroupOfObject`) on a dangling object, with the box loaded by another
build; none in 11 on the fork before them, the test logs otherwise alike --
FreeCAD's, noted here. Found since: removing a fillet cleared its links one
by one, and its `Corners` change linked its `Base` again after that link was
cleared, so the deleted fillet stayed in the holder's InList; the crash comes
whenever its memory has been reused (fcad `d1bb0beb38`, PartDesign).

## #280: a section that stops short of the corner it runs into (`c861b8b553`, 2026-11-12)

**Where it was met.** `../occ-issues/models/issue280_pocket_sphere_seam.FCStd`,
"Pocket through a mirrored sphere fails once wide enough". Made again, the
Pocket was in no error, its shape valid -- and it removed nothing: 98639.0377,
the volume of the part under it. Not found by an error or by a check: by
reading the volumes of every model made again, with and without a FreeCAD
change. `models/issue280_part.brep` and `issue280_tool.brep` are the part
(`Mirrored001`, 98639.04) and the pocket's tool (85699.11), both valid; they
overlap -- (15, 0, -10) is inside both -- and `BRepAlgoAPI_Cut` gave the part
unchanged with 29 faces for its 24, `BRepAlgoAPI_Common` and
`BRepAlgoAPI_Fuse` nothing at all, with no error and no warning. With the
tool moved 0.001 up or down along z the three are right and add up: cut
70552.57 and 70556.68, common 28086.46 and 28082.36. Halved: 70554.63,
28084.41, and 156253.74 for the fuse.

**What was broken.** The part is a slab with a rounded edge, extruded 80
along y, its ends revolved a quarter turn about x, and the whole mirrored
about z = 0: each revolved end meets the mirror plane in an arc (in z = 0,
centre (10, +-45), radius 15). The tool is a prism along y under z = 0, its
profile a quarter disc, so its cylinder (axis along y through (25, -20),
radius 20) has its rim in z = 0, on the line x = 25. For |y| <= 45 the rim
lies along the part's edge there. At (25, +-45, 0) the part's boundary turns
away into the arc, tangent to the rim. The section of the cylinder with the
revolved end starts at that corner and runs along both: the arc is s^2/30
from the rim s past the corner, and s^4/36000 from the cylinder -- within
1e-7 of it for 0.25. In there the walking line can stop anywhere, and
stopped 0.0051 short of the corner. Its end is on both faces, so it took a
vertex of its own (`PutBoundPaveOnCurve`), 0.0051 from the corner's. The rim
and the arc were both split there, and their pieces from that vertex to the
corner, 2e-7 apart at the middle, were not found the same edge: a face of no
area between them, the cylinder's piece inside the part and the revolved
end's pieces bounded by edges no second face shares, and the solid builder
dropped them. No solid was split. The cut of two unsplit solids is the first
one; a common has no piece, and neither had the fuse.

**The fix.** In `MakeBlocks`, before an end with no vertex is given one of
its own, it takes a vertex the two faces share if the section goes on to it
(`continuedEndVertex`): the vertex lies ahead of the end the way the curve
runs (within 26 deg of its tangent), the points from the end to it are on
both surfaces within the curve's tolerance, and it is near, under a tenth of
the curve. The vertex's tolerance grows to the distance, as for the tangent
end of the dome's section and the branch of #617's above
(`PutPaveOnCurve`). An end within tolerance of a vertex is its already, and
is left to the passes before.

**The cases.** `models/issue280_pocket_cut.cpp` and `run_tests.py`: the cut,
the common and the fuse of the two models -- valid, one solid each, 70554.51
(21 faces), 28084.40 and 156253.59, within 1e-5 of the volumes above. The
three are short of them by 0.12, 0.02 and 0.15: the section's curve still
ends 0.0051 from the corner's vertex, which closes the gap by its tolerance,
and the two pieces of each revolved end read 538.453 together for the
face's 538.484.
The vertex at each corner has a tolerance of 0.205, before the fix as after
(0.200 then, on the vertex the end had taken): the two edges of the thin
piece of the revolved end between the section and the arc stay within
tolerance of each other that far, which `CorrectWires` gives to the vertex
they leave. #280's model: the Pocket valid, one solid, 70554.51.

![#280: the Pocket's cut, a section that stops short of the corner it runs into: before and after](models/pictures/issue280_pocket_cut.png)

**What it moved.** Nothing in the suites, the thickness corpus (1072 runs) or the
thickness sweep, not a line; of the 29 issue models made again, each
feature's volume and counts read, this model's Pocket and nothing else.

**Validation** (against `643d40b26f`, on Linux): boolean 70 (67 + these
3), draft 105, thickness PASS=683 at level 0 and at level 3 frozen, the
fillet suite PASS=824 XFAIL=1, every case line the same; the thickness
corpus as its baseline; the thickness sweep 928 of 928. FreeCAD (`319e756a1d`):
the Python suite 4376 OK; C++ Part 117, PartDesign 20, Sketcher 148,
TopoShapeEx 94. Not run: macOS, thickness levels 1 and 2.

## #617: a pad standing on a torus along its own cut (`066e82ba7d`, 2026-11-12)

**Where it was met.** `../occ-issues/models/issue617_intersection_pad_simple.FCStd`,
the variant of #617's model that was counted clean on 2026-10-28: its Pad
in no error, its shape valid. It added nothing -- 77980.3452, the volume of
the torus under it. Found by asking, of every feature of the 29 issue models
made again, whether points taken at random are inside the result where they
are inside what it was made of (`../occ-issues/README.md`); neither an error
nor a validity check sees a boolean that does nothing.
`models/issue617_torus.brep` is the torus (R 27.58, r 11.97, 77980.35) and
`issue617_torus_pad.brep` the pad's prism (52375.48): its profile is one of
the two closed curves the plane x = 0 cuts the torus in, and it runs from
there to x = -100. With the prism moved 0.01 along x either way the fuse,
the cut and the common are right and add up -- 122390.80 and 122401.28,
70015.32 and 70025.79, 7965.03 and 7954.55; halved: 122396.04, 70020.56,
7959.79.

**What was broken, first: the profile.** The profile is not the cut. The
sketch simplifies a reference curve of a degree over 5 (to within 1e-4),
and what it keeps is a B-spline of degree 5 that is 6.1e-5 off the torus
and crosses it 44 times -- as an edge at the default tolerance of 1e-7,
which is on neither side of the torus by its own account. Of that no result
is to be asked: the pave filler split the edge 44 times against the torus,
and the fuse came back the torus alone. This part is FreeCAD's (fcad
`230d1778eb`): the simpler curve now carries how far it is from the one it
stands for, and the edge takes it as its tolerance, 7.3e-5 here.

**What was broken, then: the tangent points.** With the profile saying what
it is the fuse was still not right. Told by the profile's edge and its
vertices alone (`issue617_torus_pad_edge.brep`): two solids, unfused, the
common nothing and the cut the torus, with no error. Told by the prism's wall
as well, which is how FreeCAD makes the pad (`issue617_torus_pad.brep`): one
solid, 122392.63, with a vertex of 0.041 and an edge going nowhere, its own
cut and common adding up to 8.5 more.
The prism's wall stands on the torus along the profile, as in "#617: a pad's
wall standing on a revolution along its bottom edge" above, and is tangent
to it at two points of that edge, (0, 29.2128, -28.3025) and
(0, 6.3525, -21.1993); there the second branch of their section leaves the
edge, runs to the wall's seam at x = -26.01 and comes back. The edge/face
pass puts a vertex at each (`11d03d433c`), and `MakeBlocks` put it on a
walking line that passes near, growing the vertex to the line. Here the
lines pass further off and worse. One turns 0.07 short of its point, runs on
beside the edge, 0.005 to 0.03 off it, and stops 0.17 past the point on
nothing; the nearest it comes is 0.04. The other comes along the edge 1e-3
off it, crosses it 0.007 the wrong side of the point, hooks back over it
0.12 further on and leaves on the other branch. The angle between the
faces at the line's nearest point, times the distance, said the vertex was
not the line's (5.9e-5 for a tolerance of 1.7e-5), though the faces are
2.9e-5 apart on the way; and where the vertex was taken it grew to 0.04 and
0.0075, the hook stayed an edge and the run past the point an edge of its
own. Faces whose wires close only within 0.04 read their areas wrong by
that much times their size.

**The fix.** In `MakeBlocks`, a walking line passing near a tangent vertex
is cut where it is still sound and the rest is made (`bridgeToVertex`): the
points between the cut and the vertex along the line in the first face's
parameters, every one within tolerance of the second face, and a curve
through them with its own curves on the two faces. The cut is the first
point past the line's last sharp turn (20 deg in a step, the steps under
half the nearest distance, looked for within 64 times it) from which the
faces stay together to the vertex. One side of the line from its nearest
point must be lost -- nothing put on it, its end near, its points on the
vertex or on an edge both faces share as far as the faces tell -- or be
nothing, the line ending there. What is left of the line is measured again
for its tolerance, which may have been the lost part's (0.0036 here, 1.2e-5
after). Where none of that holds the vertex is put on the line as before.
With it:

- the faces' distance from a line to a tangent vertex is measured along the
  way (`facesTogether`) where the angle times the distance says too far, and
  against the vertex's own tolerance too -- the edge it is on is known no
  better (`tangentVerticesNearCurve`);
- a section curve with nothing put on it that lies beside the shared edges
  all along takes no vertex (`lostAlongEdges`): a stray piece 0.31 long,
  0.002 off the edge, stayed in its face;
- a curve along the shared edges ends at the last vertex put on it where its
  own end is on one of them (`trimEndsOnEdges`): the grown vertex used to
  take such an end in, 5e-4 off it on #617's pad, and the piece from it
  became an edge beside the one already there.

**The cases.** `models/issue617_torus_pad.cpp` (either model) and
`run_tests.py` (both): the cut, the common and the fuse -- valid, one solid
each, 70020.5551, 7959.7901 and 122396.0385, the three adding up to 1e-4;
no vertex looser than the profile's 7.3e-5; no edge with a face missing
(in the cut the profile is on four faces, where the hole reaches the torus'
skin along it). `run_tests.py` also holds #617's Pad itself now
(`issue617_pad_fuse`: the revolution and the two prisms): valid, one solid,
127113.94, its largest vertex 5e-6 where it was 0.0023. #617's `_simple`
model: the Pad valid, one solid, 122396.04; the full model's 94597.92 for
94597.28, its vertices no longer grown.

![#617: a pad standing on a torus along its own cut: before and after](models/pictures/issue617_torus_pad.png)

**What is left.** How the tolerance is told matters still: told as 2e-4 and
more, or on every face and too small (2e-5), a tangent vertex is reached
the old way (valid, one solid, a vertex of 0.0075 to 0.04, the fuse up to 7
off). And the same pad on a torus cut through its plane of symmetry
(R 30, r 12 about y, the plane x = 10) is not made right by this: towards
-x with the edges alone told it is (109149.49 for 109149.01, where it was
nothing at all), but towards +x with the profile cut in two by FreeCAD's
default face maker the fuse is invalid, a vertex of 11.5, before this as
after -- the walking lines there are several on top of each other.

**2026-11-13**: that cut in two was FreeCAD's fault and is gone (FreeCAD
`fa38ec098d`). The default face maker since 2026-10-02 asks where a curve
meets itself and took the foot of every normal from each such point to the
curve; a closed curve meets itself at its seam, so every closed B-spline
was cut once more, opposite the seam, and the pad had a second side face
and a second seam down it -- in the plane of symmetry here. Only the feet
on the curve are taken now. With the profile whole the pad on the
symmetric torus is valid and one solid both ways: 126817.94 towards +x
for 126823.24 (a vertex of 0.028, the 5.3 short not looked into yet) and
109149.02 towards -x for 109149.01. The kernel on the profile cut in two
was as it had been, invalid; that and the 5.3 are the section "#617: the
same line more than once past a tangent point" below (`dec6b59a04`).

**What it moved.** Nothing in the suites, the thickness corpus (1072 runs)
or the thickness sweep, not a line; of the 29 issue models made again,
#617's two Pads and nothing else.

**Validation** (against `cc62eca817`, on Linux): boolean 77 (70 + 6 of
these and #617's Pad), draft 105, thickness PASS=683 at level 0 and at
level 3 frozen, the fillet suite PASS=824 XFAIL=1, every case line the
same; the thickness corpus as its baseline; the thickness sweep 928 of 928.
FreeCAD (`230d1778eb`): the Python suite 4380 OK; C++ Part 117, PartDesign
20, Sketcher 148, TopoShapeEx 94. Not run: macOS, thickness levels 1 and 2.

## #474: a point outside a helix said inside it (`3e81901253`, 2026-11-12)

**Where it was met.** `../occ-issues/models/issue474_fillet_edit_crash.FCStd`,
by the points taken at random in each feature's box (above, #617): one of
1500 for `Pad006` was inside the pad's base, `Helix002`, and not inside the
pad. The pad was right. The base is a helical thread, 2.6 turns of a square
profile between the radii 9.28 and 13 (`models/issue474_helix.brep`: one
solid, valid, 1850.69), and `BRepClass3d_SolidClassifier` said IN for
(10.875, -12.661, 17.151), which is 3.96 from it and outside the cylinder
it is in: of 20000 points sampled in the corners of the solid's box, beyond
that cylinder, 28 were said inside. `BOPAlgo` classifies with the same
classifier: the common of the line from that point along
(-0.047987, 0.971357, -0.232727) with the solid was 12.1082 long in two
edges, the part from the point to the solid kept, for 6.7904 in one.

**What was broken.** The classifier casts a line from the point to a point
of a face and takes the first crossing. That line crosses the solid's skin
at 5.3168, on a flank of the thread, and at 12.1072, and only the second
was found: going out, so the point was inside. The flank is a B-spline face
(degree 1 across, 9 along, four C2 intervals along), and the crossing is
0.0008 inside its rim. `IntCurvesFace_Intersector` looks for crossings on a
polyhedron of the face, then exactly, and the rim bulges out of the
polyhedron's border chords: where a line meets the surface out there,
`Intf_InterferencePolygonPolyhedron` takes the point if it is within the
polyhedron's border deflection of a border edge. Three things kept that from
working:

- a face of several C2 intervals gets its polyhedron on parameters that are
  denser in one interval than in another (steps of 0.262 and 0.315 along
  this rim), and the border deflection was measured on as many even steps:
  0.121 for the 0.160 of the longest chords. The line passed the border
  triangle 0.144 out;
- the border triangles' boxes were enlarged by the triangles' own deflection
  only (0.0026 here, across the surface), so a line in the band beyond the
  border could pass a border triangle's box by, and the triangle was never
  tried against it;
- measured exactly, the border deflection is how far the border is from the
  middle of its longest chord, and a line meeting the surface right there
  meets the plane of the border triangle a little further out: 0.1605 for
  0.16005, refused by a hair.

**The fix.** In `IntCurveSurface_ThePolyhedronOfHInter`: the border
deflection of a polyhedron built on given parameters is measured on the
chords it has; the boxes of the triangles on the border, and the box of the
whole (to which the intersector clips the line), reach the border; and the
border deflection is over-estimated as the triangles' is, 1.2 times and the
triangles' added. What is taken by it goes to the exact solver, which is
bounded by the surface.

**The cases.** `models/issue474_helix_classify.cpp`: the seven points found
are outside (all seven said inside before); of 6000 points sampled beyond
the cylinder none is inside (9 before); the line's common is 6.7904 in one
edge. `run_tests.py` has the seven points and the line.

![#474: a point outside a helix said inside it: before and after](models/pictures/issue474_helix_classify.png)

**What it moved.** Nothing in the suites, the thickness corpus (1072 runs)
or the thickness sweep, not a line.

**Validation** (against `06cbc35303`, on Linux): boolean 79 (77 + these
2), draft 105, thickness PASS=683 at level 0 and at level 3 frozen, the
fillet suite PASS=824 XFAIL=1, every case line the same; the thickness
corpus as its baseline; the thickness sweep 928 of 928. FreeCAD (`230d1778eb`):
the Python suite 4380 OK. Not run: macOS,
thickness levels 1 and 2.

## #617: the same line more than once past a tangent point (`dec6b59a04`, 2026-11-13)

**Where it was met.** What "#617: a pad standing on a torus along its own
cut" left: the same pad on a torus cut through a plane of symmetry
(`models/issue617_symtorus.brep`: R 30, r 12 about y, cut by x = 10 in two
closed curves, each its own mirror image in y = 0; the profile is the two as
a sketch keeps them, 6e-5 off the torus and saying 8.1e-5). Three prisms on
it:

- towards +x (`issue617_symtorus_pad.brep`): valid, one solid, and wrong --
  a vertex of 0.028, the fuse 126811.87 for 126823.24, the cut 5.9 short and
  the common 1.2;
- towards +x with each curve cut in two at (10, -0.0053, +-14.9666), as
  FreeCAD's face maker had them until 2026-11-13
  (`issue617_symtorus_pad_split.brep`): the fuse and the cut invalid, a
  vertex of 11, the common one solid of the two, 8311.26 for 16629.04;
- towards -x (`issue617_symtorus_pad_back.brep`): right, at more than 100 s
  a boolean.

And the pad of FreeCAD's own test (`PartDesignTests.TestIntersectionProfile`)
on both curves of a torus about a tilted axis (`issue617_tilttorus.brep`:
the circle of radius 12 at (39, 12, 0) about the line from (15, 40, 0) to
(9, 0, 0), cut by x = 0 in two curves that are each other's mirror image
only): towards +x (`issue617_tilttorus_pad.brep`) valid with a vertex of
0.0097 and the fuse 1.05 over; towards -x (`issue617_tilttorus_pad_back.brep`)
valid with a vertex of 0.0135 and the fuse 4.6 short, 125061.40 for
125066.03.

**What was broken.** Each wall is tangent to the torus at (10, +-12,
+-28.2843) on the profile, and `bridgeToVertex()` (the section above) cuts a
walking line that loses its way there and joins it to the point by a curve
of its own. It took a line one side of which is lost near the point. Here:

- three lines of one wall go by one point. One stops 0.016 short of it and
  was cut and joined. The other two come round the point 0.022 off and run
  on along the profile for some 25, to stop on it: no side of them
  is lost near the point, so they took the point as it was, which grew to
  0.028 to reach them and swallowed the first line's curve;
- cutting each of them at its own point and joining each is no better (a
  first attempt: the fuse 89293.76). Within 0.12 of the point the three are
  up to 2.4e-3 apart -- the faces are within 8e-5 of each other all over
  that neighbourhood, and each line is right to that -- so the cut lines and
  their curves cross each other and close slivers;
- with the curves cut in two, a line that runs along the profile to the end
  of its wall goes 0.013 past it (the intersector widens a face's domain),
  with the wall's corner vertex put on it: not a side with nothing on it;
- and one line comes by the point 0.0057 off, runs on beside the profile for
  0.44, turns round, comes by the point again 0.017 off and leaves on the
  other branch. Its nearest point is the first, and what was kept from there
  had the hook in it (the turn is looked for within 64 times the nearest,
  0.37);
- on the tilted torus, towards -x, two lines of one wall go by one point,
  and one of them (given as 1.1e-3 by the intersector) swings 0.018 out of
  its wall past the point and comes back: not a side lost near the point
  either. With the rest of this in and that left, the other line was cut
  and joined and this one took the point grown: the same line twice between
  the point and the cut, the fuse invalid (FreeCAD's test caught it);
- towards -x on the symmetric torus nothing was wrong but the time:
  `curveAlongEdges()` spreads
  points evenly along a line by `GCPnts_UniformAbscissa`, which integrates
  each span's length down to the curve's resolution, and one walking line's
  is 5e-24.

**The fix.** In `BOPAlgo_PaveFiller_6.cxx`:

- a side of a line is lost also when it runs on beside the edges the faces
  share however far: 64 points of it, each on such an edge as far as the
  faces tell or off one of the faces. What is along a shared edge is that
  edge's already; the vertices put on such a side go with it. A point off a
  face counts for a side that ends near the point too;
- the first line joined to a tangent point owns it. A later line going by
  the same point is the same line once more: it is cut at the first of its
  points from which on it lies on the owner (within the two tolerances) and
  ends there, on the owner, with no curve of its own. So is a line no side
  of which is lost, if one side lies on the owner -- left as it is it would
  be there twice -- and a line the point could not be joined to is tried
  again once the point has an owner, before the point is grown to it;
- the cut is not taken on a shared edge (within ten times the line's
  tolerance of it): the curve from there to the point would run along that
  edge. The tilted torus' line reaches the profile 0.0064 from the point,
  and joined from there the fuse was right and the common one solid of two;
- every foot of the point on the line from which the faces are together to
  the point is tried, not the nearest only, and the one that leaves least
  of the line is taken: a line that comes by twice is cut after the second
  time;
- the points evenly along a line are taken off the polygon through its
  knots (`evenParameters()`), in the three places that asked
  `GCPnts_UniformAbscissa`.

**The cases.** `models/issue617_symtorus_pad.cpp` (a torus, a prism, and
`forward`, `back`, `split`, `tilt` or `tiltback`) and `run_tests.py` (the
fifteen): the cut, the common and the fuse of each prism -- valid, the
solids counted (the cut towards +x is two: what is left of the torus beyond
the plane touches the rest along the profile only), the volumes those of
the prism moved 0.01 either way, halved, no vertex looser than 1e-4 (3e-4
with the curves cut in two, where the intersector gives a line as 2.2e-4,
and 1e-3 on the tilted torus towards -x, where it gives one as 5.4e-4), no
edge with a face missing, none a minute long. As they are now, with the
volumes wanted under them:

| prism | cut | common | fuse | largest vertex | a boolean |
|-------|-----|--------|------|----------------|-----------|
| +x | 68644.3431 | 16629.0389 | 126823.2417 | 8.7e-5 | 4.7 s |
| +x, cut in two | 68644.3591 | 16629.0277 | 126823.2613 | 2.2e-4 | 3.2 s |
| | 68644.34 | 16629.04 | 126823.24 | | |
| -x | 50970.1173 | 34303.2632 | 109149.0159 | 8.1e-5 | 4.6 s |
| | 50970.12 | 34303.27 | 109149.01 | | |
| tilted, +x | 46379.7023 | 32890.4480 | 108216.3439 | 7.9e-5 | 0.4 s |
| | 46379.70 | 32890.45 | 108216.35 | | |
| tilted, -x | 63229.3658 | 16040.7731 | 125066.0089 | 5.2e-4 | 0.4 s |
| | 63229.37 | 16040.78 | 125066.03 | | |

In FreeCAD the pad on the whole sketch, on one face and on the other, both
ways: 126823.2417, 106048.3119, 106048.3119 (2e-9 off; they were 4e-5 off
with a vertex of 0.028) and 109149.0159, 97211.1983, 97211.1995.

![#617: the same line more than once past a tangent point: before and after](models/pictures/issue617_symtorus_pad.png)

**What is left.** The prism with its curves cut in two, moved 0.001 to 0.05
into the torus (-x): the common is nothing and the fuse 37 short, valid and
with no error, before this as after (at 0.1 it is right, and the prism of
whole curves is right at 0.01). The profile's edge then crosses the torus
at a grazing angle near each tangent point and gets a vertex of 0.046
there, at which five edges of the wall end, two pairs of them parallel and
0.01 apart; two of the wall's four pieces come out with their wires wrong
(areas of -0.31 and -0.26). The tilted torus' prisms moved 0.01 into it
come out invalid, their volumes as wanted, before this as after. Not
looked into further. (The prism moved into the torus: the next section,
`3141bc4389`.) And a boolean on the symmetric torus takes 3 to 5 s
where one on the tilted takes 0.4: the intersector walks a line of 170000
points there and approximates it.

**What it moved.** The cut, the common and the fuse of the pad on #617's
torus with its edge alone told (`issue617_torus_pad_edge`), by 2e-4 mm3
(70020.5549, 7959.7902, 122396.0384). Nothing else in the suites, the
thickness corpus (1072 runs) or the thickness sweep, not a line; of the 29
issue models made again, nothing.

**Validation** (against `48fd8933ab`, on Linux): boolean 94 (79 + these
15), draft 105, thickness PASS=683 at level 0 and at level 3 frozen, the
fillet suite PASS=824 XFAIL=1, every case line the same; the thickness
corpus as its baseline; the thickness sweep 928 of 928. FreeCAD
(`fa38ec098d`): the Python suite 4386 OK. Not run: macOS, thickness levels
1 and 2.

## A vertex stretched onto a line that passes it (`3141bc4389`, 2026-11-14)

**Where it was met.** Taking the volumes wanted for the section above: the
prism moved 0.01 along x either way, halved. Moved into the torus, the
prism of cut curves (`models/issue617_symtorus_pad_split.brep`) gave a
common of nothing, a cut of 85242.05 (the torus less 31) and a fuse of
126775.89, 38 short -- valid, one or two solids, no error. So at every
depth from 0.001 to 0.05. The prism of whole curves was right at the same
places. Upstream's 8.0.1 the same (the fork's pave filler as it was before
its own changes to the tangent points, `11d03d433c^`).

**What was broken.** With the prism 0.01 inside, its bottom edge crosses
the torus near each point where the wall is tangent to the torus -- on the
branch of the wall's section that leaves the profile there -- at a grazing
angle: it lies on the torus within tolerance for 0.3 each way. A vertex
made where an edge meets a face has its tolerance stretched, for the
section curves of that face, to the ends of that part
(`BOPAlgo_PaveFiller::ExtendedTolerance()`), and a curve within that
distance takes the vertex, which grows to reach it (`PutPaveOnCurve()`).
One section of the wall with the torus ends on the vertex, as it should.
Another -- the profile's own line, 0.01 from the edge all along, which
turns away onto the branch 0.046 from the vertex -- took the vertex too and
grew it to 0.046. `FilterPavesOnCurves()` takes a stretched vertex off a
curve where another curve has it nearer, but not where the vertex is
square to the curve, which is the curve passing by. Five edges then ended
in one vertex 0.046 wide; a face of the torus was not made
(`BOPAlgo_AlertFaceBuilderUnusedEdges`, a warning), and the solids came
out with the lobes inside the torus' greater part and beside it both.

The prism of whole curves has the same edge, the same crossing and the
same two lines, and was right because the part of its edge on the torus
came out 0.001 long, not 0.3: the vertex was never stretched to the line.

**The fix.** `dropStretchedPaves()` in `BOPAlgo_PaveFiller_6.cxx`, after
the filter. Where another curve of the pair has the vertex within its own
tolerance, a curve gives the vertex up if it has it further off than its
tolerance, runs on both ways beyond that distance, and nowhere on the way
comes to the part of the edge the tolerance was stretched along
(`stretchedPart()`, `curveMeetsEdgePart()`). The vertex's tolerance goes
back to what the curves that keep it need. A curve that ends there, or
one no other curve has the vertex for, takes it as before -- the same
prism 0.001 *above* the torus is right only by that, a first version that
asked the curve to come to the edge in every case lost it.

**The cases.** `run_tests.py`, `issue617_symtorus_sunk_<depth>_<op>`: the
prism of cut curves 0.003, 0.01 and 0.05 inside the torus, its cut, common
and fuse -- valid, the solids counted, the volumes the whole-curve prism's
at the same place to 1e-5 (they are within 1e-8), no vertex over 2e-4
(the prism's own tolerance is 8.07e-5 and the results' vertices have
8.08e-5 on x86; on arm64 one section edge of the cut and the common at
0.01 ends 3.7e-5 from its vertex, which gets 1.24e-4, the volumes the
same; the fault was vertices of 0.0023).
`models/issue617_symtorus_pad.cpp ... sunk` is the one at 0.01.

![A vertex stretched onto a line that passes it: before and after](models/pictures/issue617_symtorus_sunk.png)

Both prisms at 25 places from 0.05 inside to 0.05 outside, cut, common and
fuse against the volumes a straight line through the two ends gives: of the
75 results of the prism of cut curves 49 are right where 28 were; of the
whole-curve prism's, 57 as before; none that was right is lost.

**What is left.** Between 0.0001 and 0.0007 either way -- one to nine
times the profile's tolerance, where the bottom edge is neither on the
torus nor off it -- the results are wrong or invalid for both prisms,
before this as after: all 26 results of the prism of cut curves that are
not right, and all 18 of the whole-curve prism's, are there. At 0.001 and
0.002 either way the results are right with a vertex of 1e-3 to 3.

**What it moved.** Nothing: not a case line in the suites, not a line of
the thickness corpus (1072 runs) or the thickness sweep; of the 29 issue
models made again, nothing (163 lines the same).

**Validation** (against `99e38f9702`, on Linux): boolean 103 (94 + these
9), draft 105, thickness PASS=683 at level 0 and at level 3 frozen, the
fillet suite PASS=827 XFAIL=1, every case line the same; the thickness
corpus as its baseline; the thickness sweep 928 of 928. FreeCAD
(`b4ff77d741`): the Python suite 4388 OK. Not run: macOS, thickness levels
1 and 2.

## A line that passes an edge within its tolerance (`c1b55edd39`, 2026-11-15)

**Where it was met.** Measuring the chamfers the fillet builder makes with
a corner set back (`../fillet/README.md`, "A chamfer's corner built, but
invalid"): random points about each corner, classified in the chamfered
solid and in the two edges chamfered alone. #631's Fillet001 with E21 and
E32 chamfered at 1 (`models/issue631_chamfer_corner.brep`: one solid,
valid, 42166.9504, BOP's check clean) had a handful of points up to 5
from the corner that were in everything but it. They are in it:
`BRepClass3d_SolidClassifier` said OUT for (47.056, 38.163, 95.37), which
is 0.56 inside the solid, its nearest face the cylinder's as in the input.
Of 60000 points sampled in the cube of 8 about the vertex, 13 inside were
said outside. With the solid's faces listed in reverse the same point is
IN.

**What was broken.** The classifier casts a line from the point to a
point of a face, and takes the first crossing of the solid's skin along
it. Besides the faces' own crossings it looks at the edges the line
passes within their tolerance, and took such a pass for a crossing there:
in or out by the normals of the edge's two faces (`GetTransi`). That is
how a line *through* the edge crosses. The corner's patch is a B-spline
face with edges of tolerance 0.011, and the point's line passes one of
them 0.008 from its curve, at 5.9 -- where it clips a notch of the patch,
out of the solid and in again within the edge's tolerance, neither
crossing on a face (the next crossing found is at 98, going out, which
alone says inside). The pass was read as going in, so the point was
outside.

A second way, on #962 with E52 and E86 chamfered at 0.3
(`models/issue962_chamfer_corner.brep`, a patch with edges of 0.0024):
the line of (38.409, 26.466, 14.86), inside, passes one of those edges
0.0008 from its curve at 0.7047, and crosses the edge's two faces at
0.7037, in, and at 0.7053, out, on the border of the second. The line
only touches the solid there, where the two faces overlap within the
edge's tolerance; the first of the two crossings was taken, and the
point was outside.

**The fix.** In `BRepClass3d_SClassifier::Perform`: a pass further from
the edge's curve than the classifier's tolerance (or the confusion) is no
crossing. Where it is nearer than the first crossing found it makes the
line faulty, as a pass by a vertex does, and another line is taken. Where
every line is faulty so, the lines are taken again with the pass trusted
as before, so no point that had an answer is left without one. And a
crossing found on a face no further before such a pass than the edge's
tolerance makes the line faulty too.

**The cases.** `models/issue631_chamfer_classify.cpp`: the thirteen
points found are inside (all thirteen said outside before); of 24000
points sampled about the vertex, none said outside is inside by the
crossings of seven lines from it counted, each face intersected on its
own (6 before). `run_tests.py` has the thirteen points, and the two
found about #962's corner (of 60000 sampled in the cube of 2.4 about it,
one; the other by the chamfers' measure).

![A line that passes an edge within its tolerance: before and after](models/pictures/issue631_chamfer_classify.png)

**Audit.** The classifier as it was against this one, on 40000 random
points in the box of each of 44 shapes -- the issues' sweep shapes, the
fillet suite's models, four results with a set back corner: 3 points of
1760000 change, all on `issue273_Fillet001` (whose input has vertices of
0.7), said inside before and outside now; of fifteen lines counted from
each, 14, 10 and 11 say outside.

**What it moved.** Nothing: not a case line in the suites, not a line of
the thickness corpus (1073 runs) or the thickness sweep; of the 29 issue
models made again, not a result. (The message that tells which element a
reference was moved to names another edge or face from one run to the
next in two of them, #521 and #523, with the same kernel: a `Connect`
whose faces come out in an order that is not the same twice. Not this
change's; the next section.)

**Validation** (against `d2c2d39f9d`, on Linux): boolean 105 (103 +
these 2), draft 105, thickness PASS=695 at level 0 and at level 3 frozen,
the fillet suite PASS=911 XFAIL=1 at fix levels 0, 1, 2 and 3, every case
line the same; the thickness corpus as its baseline; the thickness sweep
928 of 928. FreeCAD (`7e8a9fdad3`): the Python suite 4388 OK. Not run:
macOS, thickness levels 1 and 2.

## A solid of a compsolid, its faces in another order every run (`121087d66c`, 2026-11-15)

**Where it was met.** Making the 29 issue models again after the fix
above: the results were the same to the line, but in
`../occ-issues/models/issue523_fillet_explodes.FCStd` and
`issue521_thickness_intersection.FCStd` the message that tells which
element a reference was moved to named another one -- `Edge6 -> Edge3`
in three runs, `Edge6 -> Edge6` in the fourth. Not the fix: the same
kernel gave either from one run to the next.

**What was broken.** Both models have a `Connect`. FreeCAD's Connect
takes the pieces of a general fuse and merges those it keeps with
`Part.makeSolid(Part.CompSolid(...))`, which is
`BRepLib_MakeSolid(TopoDS_CompSolid)`: the faces two solids share are
left out and the others put in one shell. It kept the faces in a map
keyed by the shape and added them to the shell in the map's order -- the
order of the addresses the faces happen to have. The address space is
laid out at random for each process, so the order was another every run:
a box with a cylinder, the same solid with its eleven faces in four
orders in four runs.

**The fix.** The faces are counted in an indexed map and added to the
shell in the order they are first met. As before, a face met an even
number of times is left out and reported deleted.

**The cases.** `run_tests.py`, `makesolid_face_order`: the pieces of a
box and a cylinder's general fuse in a compsolid, the solid made of it --
its faces are those met once, in the order met (in one run in 40 million
by chance before).

**What it moved.** No result: not a case line in the suites, not a line
of the thickness corpus or the thickness sweep, and of the 29 issue models
made again not a result. The two models' message is the same in three
runs now (`Edge6 -> Edge3`, `Face6 -> Face6`), where three runs of the
kernel before gave `Edge6`, `Edge3`, `Edge3` and `Face7`, `Face6`,
`Face7`; the box and cylinder's Connect, four runs, one order (four
before).

**The same looked for elsewhere.** Seventeen operations on each of the 25
sweep shapes of the issues -- a fillet and a chamfer of three edges each,
a thickness of two faces, an offset, the cut, fuse, common, general fuse
and section with a moved copy, the fuse refined, the common with a box, a
solid of the general fuse's compsolid -- each in three processes, the
faces, edges and vertices of each result in order compared (414 results,
76 of them refusals; the run of #474's Fillet002 ended after six, in
time): all the same in the three runs but one. The offset
of #474's coil by 0.2 (`Part.Shape.makeOffsetShape(0.2, 1e-3)` on
`../draft/sweep/shapes/issue474_Fillet.brep`; invalid in every run) has
one vertex at x = -12.998 in some runs and at -13.000 in others, 5 and 3
of eight. With the address space not randomised (`setarch -R`) six runs
give one answer, so it is an order of addresses again, somewhere in the
offset. (Found since, `6a0d5260bf`: a ring of vertex replacements that
`BRepOffset_MakeLoops::Build` resolved in the order of a map;
`../thickness/README.md`, sec 72.)

**Validation** (against `c1b55edd39`, on Linux): boolean 106 (105 + this
one), draft 105, thickness PASS=695 at level 0 and at level 3 frozen, the
fillet suite PASS=911 XFAIL=1 at fix levels 0, 1, 2 and 3, every case line
the same; the thickness corpus as its baseline; the thickness sweep 928
of 928. FreeCAD (`7e8a9fdad3`): the Python suite 4388 OK. Not run: macOS,
thickness levels 1 and 2.

## A face that ends a hair past a knot of its surface (`45d77acfdf`, 2026-11-15)

**Where it was met.** Measuring fillets at the vertices of #474's coil
against the same edges filleted alone, by random points: every pair with
the block's upright edge at the coil's foot (E20) differed from the two
alone by three to five cubes of the radius, up to five and a half radii
from the vertex, at every fix level. The fillets are right. The points
were wrong: in the
solid with E20 alone filleted at 0.3 (`models/issue474_coil_edge_filleted.brep`:
one solid, valid, the input less 0.2125, which is the fillet's own
volume) `BRepClass3d_SolidClassifier` says IN for (-12.958, -0.347, 9.870),
which is 0.40 outside it, and OUT for (-12.896, -0.814, 11.676), which is
inside. Of 24000 points sampled in the cube of 2.4 about the coil's foot,
333 were said on the wrong side.

**What was broken.** The classifier casts a line from the point to a
point of a face and takes the first crossing of the solid's skin along
it; `IntCurvesFace_Intersector` finds the crossings on a polyhedron of the
face and then exactly. The line of the first point is aimed at the coil's
first helical face, crosses it at 1.149 -- 0.04 from the face's outer
edge, well inside the face by the face's own classifier -- and the
intersector found no crossing there: the next one, at 3.145 and going
out, was the first, and the point was inside.

The face is a B-spline surface with a knot at u = 4, its outer edge. The
fillet ends on it, and the face's bounds as read from its pcurves end at
u = 4.0000000172. For a surface of several C2 intervals the intersector
builds its polyhedron interval by interval (`ComputeSamplePars`), and the
interval from 4 to 4.0000000172 got a row of triangles of its own,
1.7e-8 wide. That row was the polyhedron's border. The border is where a
polyhedron lets a line in that passes outside its chords but inside the
face's edge, which bulges out of them (0.16 here, the chords 18 degrees
of the helix each; `#474: a point outside a helix said inside it` above):
the border triangles' boxes are grown by that much and a point within it
of a border edge is taken. The row before the last, 0.2 wide, which the
line had to be tried against, was no border row, and the line passed it
by.

**The fix.** In `IntCurvesFace_Intersector`'s `ComputeSamplePars`: an
interval narrower than the confusion (1e-7, in the surface's parameter)
is no interval of its own; its bound is left out, the last bound kept.

**The cases.** `models/issue474_coil_classify.cpp`: the four points
found are on their sides (all four wrong before); of 24000 points sampled
about the foot, none is said on the side that six of seven lines from it
deny (333 before); the common of a line through the first point with the
solid is the 0.8509 of it inside the solid (1.4491 before, the part
outside). `run_tests.py` has the four points and the line
(`issue474_coil_points`, `issue474_coil_line_common`).

![A face that ends a hair past a knot of its surface: before and after](models/pictures/issue474_coil_classify.png)

**Audit.** The intersector as it was against this one, the classifier on
40000 random points in the box of each of 45 shapes -- the 44 of the
audit above and this solid: no point changes on the 44; on this solid 86
of 40000 change, 72 to outside and 14 to inside, and fifteen lines
counted from each agree with every one of them.

**What it moved.** Nothing else: not a case line in the suites, not a
line of the thickness corpus (1073 runs) or the thickness sweep; of the
29 issue models made again, not a result.

**Validation** (against `6a0d5260bf`, on Linux): boolean 108 (106 + these
2), draft 105, thickness PASS=696 at level 0 and at level 3 frozen, the
fillet suite PASS=911 XFAIL=1 at fix levels 0, 1, 2 and 3, every other
case line the same; the thickness corpus as its baseline; the thickness
sweep 928 of 928. FreeCAD (`7e8a9fdad3`): the Python suite 4388 OK. Not
run: macOS, thickness levels 1 and 2.

## A line that grazes a face (`fd614fc070`, 2026-11-15)

**Where it was met.** After the section above the classifier was put to
an audit that does not compare it with itself: 8000, then 30000, random
points in the box of each solid of the suites' models (65), each
classified, and the answer set against the parity of the crossings of
nine random lines from the point, each face intersected on its own. Of
1950000 points 13 were said on the side that eight of the nine lines
deny, all of them outside and said inside: 9 on the prisms padded from
the cut of #617's tilted torus (`models/issue617_tilttorus_pad.brep`,
`_pad_back.brep`), one on the split prism of the torus of symmetry, two
on #474's helix, one on #617's revolution. One of them is 6.9 from the
solid.

**What was broken.** The classifier casts a line from the point to a
point of a face and takes the first crossing of the solid's skin along
it; `IntCurvesFace_Intersector` finds the crossings on a polyhedron of
each face and then exactly. The prisms' walls are extrusions of closed
B-splines. The line of (24.190, 31.107, -26.782) passes through a bulge
of a wall: it crosses it at 6.356 and again at 6.588, 0.4 degrees off the
wall's tangent plane. That of (10.669, 30.842, -25.857) crosses it at
4.695 and at 6.310, 2.9 degrees off. A line so near the surface crosses
the polyhedron once or not at all where it crosses the surface twice,
and the intersector returned the second crossing alone, going out of the
solid: the point was inside. (A polygon of the line in 12 to 200 pieces
for the polyhedron changes nothing.)

**The fix.** In `BRepClass3d_SClassifier::Perform`: a line whose first
crossing is within 0.1 of the face's tangent plane, by the cosine with
the normal, is not believed alone. Its answer stands where the next line
that does not graze agrees with it; where that one says otherwise a
third line decides between the two; lines in one direction count once;
and where the lines run out the first is trusted as it was before.

Taking the next line's answer alone, tried first, made two points wrong
that were right: (3.568, 29.170, -19.612), 0.03 inside the same wall.
Its first line grazes the wall and is right; its second leaves through
the wall between the wall and its polyhedron, which is up to 0.11 from
it, where no crossing is found.

**The cases.** `models/issue617_grazing_classify.cpp`: eight points
found outside the prisms are outside (all eight said inside before); of
30000 points sampled in the shape's box none is said on the side that
eight of nine lines deny (6 before). `run_tests.py` has the fourteen
points found on the three prisms (`issue617_tilt_pad_points`,
`issue617_tiltback_pad_points`, `issue617_sym_pad_points`).

![A line that grazes a face: before and after](models/pictures/issue617_grazing_classify.png)

**Audit.** The classifier as it was against this one, on 40000 random
points in the box of each of the 65 solids: 9 points change, 8 on the
two prisms to outside and one on #580's pad to inside, and fifteen lines
counted from each agree with every one of them. The audit by parity
again: 3 of the 1950000 points are wrong still.

**What is left.** Those three: two on #474's helix and one on #617's
revolution, outside and said inside. On the helix the crossing that
grazes is the one lost -- the line enters through a wall 3.1 and 5.4
degrees off its tangent plane, 0.21 and 0.24 from the wall's edge, and
the crossing found after it, going out, is sound: nothing found tells
that one is missing. The third was not traced. They are the
intersector's, not the classifier's: a line between a face and its
polyhedron.

**Validation** (against `11c15cb231`, on Linux): boolean 111 (108 + these
3), draft 105, thickness PASS=696 at level 0 and at level 3 frozen, the
fillet suite PASS=919 XFAIL=1 at fix levels 0 to 4, every other case line
the same; the thickness corpus as its baseline; the thickness sweep 928
of 928; the 29 issue models as before. FreeCAD (`763d0acadb`): the Python
suite 4388 OK. Not run: macOS, thickness levels 1 and 2.

## A line that crosses a face nearer its border than the facets' sag (`2fa004b0b5`, 2026-11-23)

**Where it was met.** Thickness sec 105 measures its results by random
points against a wall made by booleans. One point of 20000 read outside
the tube's result with its top removed 1.5 inward where the wall has it
inside: (5.8447, -6.8010, 11.8800), a box of 0.02 round it all material.
The result is `models/tube_sealed_cavity.brep`: a solid with a sealed
void, the void's faces strips of tubes that are B-splines.

**What was broken.** The classifier casts a line from the point and
takes the first crossing of the solid's skin along it.
`IntCurvesFace_Intersector` looks for the crossings with a face that is
no quadric on a polyhedron of the face, 20 to 40 samples each way, and
the polyhedron was sampled over exactly the face's bounds. Its facets
lie off the surface by their sag, so a line that crosses the face nearer
to its border than the sag crosses the facets' planes beyond the last
facet: nothing is found on the polyhedron, the exact crossing is never
looked for, and the line goes on to the next face. Here the face is a
strip 0.58 wide of a tube of radius 8; 20 samples round the tube give a
sag of 0.1, the rows across are 0.03 apart, and the lines lost crossed
the strip 0.003 to 0.03 from its edge. Each face intersected on its own
against the exact crossings showed the one crossing missing; with it the
count of crossings is odd, the point inside.

**The fix.** In the intersector's constructor the polyhedron goes on
past the face's bounds, where the surface does, by the sag counted in
rows: the sag (of a chord along u plus one along v) and the length of a
row are measured on nine cells, the rows added are their quotient
rounded up, eight at most, and no further than the surface's own bounds
or, on a periodic surface, half of what the face leaves free of the
period. The crossing itself is computed on the surface and classified
on the face as before, so a crossing found on the added rows and off the
face is dropped as it was. One row more, tried first, put the first
point right and not the second: the reach has to be the sag.

**The case.** `tube_cavity_points` in `run_tests.py`: nine points in
the material above the void, all inside (all nine said outside before).
No picture: no shape changes, only what is said of a point.

**Audit.** Points in a ring round the void: 2 of 3000 said outside
before, none now. Points sampled in the material above it: 7 of 36735
before, none now. The 22 probe shapes of the thickness suite that turn
into B-splines of the same volume, 1500 points near the skin of each,
the B-spline's answer against the analytic shape's: none differs of
33000, before and now. The classifier as it was against this one on
20000 random points in the box of each of the 56 valid solids of the
suites' models (1120000 points): no point changes.

**The cost**, old and new by turns on a box busy with another job: the
33000 points above classified in 57.3, 69.8, 63.9 s before and 60.6,
60.9, 59.8 s now; the thickness bench of the probe shapes 53.9, 56.3,
58.2 s before and 58.1, 54.6, 56.1 s now; the thickness corpus at level
5 459.6, 457.1 s before and 449.1, 467.1 s now, at level 4 427.7, 418.0 s
and 421.4, 451.6 s. Nothing beyond the noise of the turns.

**Validation** (against `26a5df35b0`, on Linux): boolean 112 (111 + this
one), draft 105, the fillet suite PASS=962 XFAIL=1, thickness PASS=1064
at levels 0, 3 frozen, 4 and 5, every other case line the same; the
thickness corpus at levels 0, 4 and 5, the sweep at levels 0 and 5, the
probe (both halves, levels 0 and 5, and turned), the scan and the NURBS
bench all line for line as before. With the STEP writer fix merged in
(`6d28f1d1a9`): boolean 112 again, FreeCAD's Python suite 4388 OK in 31
modules. Not run: macOS.

## A line that passes the last facet within the facets' deflection (`3d1e94036d`, 2026-11-24)

**Where it was met.** One point of 20000 on another side of the kernel's
thick solid than of the wall made by booleans, the tube's inner wall
removed 1.002 inward (thickness sec 105's measure):
(-7.2975, 0.6406, 11.6804), 0.32 from the skin of either, in the
material under the top. Not the shape: the two agree all over a map of
the section through the point, and of 40000 points in that material 4
are said outside. `models/tube_inner_wall_in.brep`.

**The cause, traced.** The classifier's first line from the point
crosses three faces, and `IntCurvesFace_Intersector` finds two: the
crossing with the rim round the wall's tangent edge is lost, the count
is even, the point OUT. The rim is a tube as a B-spline; its polyhedron
has 20 samples round it, the facets 0.09 inside the tube (the
polyhedron's own deflection, 0.0925). The line meets the surface 8.4
degrees off its tangent plane, 0.37 from the tube's end -- which is the
end of the surface too, so the section above's rows past the face's
bounds are none here -- and meets the facets' planes beyond the last
facet.

`Intf_InterferencePolygonPolyhedron` has two ways of a segment against
the facets. Without a grid, it moves the segment's ends by the
polyhedron's deflection along each facet's normal, either way, and a
segment that passes a facet within the deflection is met. Through a
grid of the facets' boxes (`Bnd_BoundSortBox`, the way the intersector
takes), it lengthens the first and the last segment and looks for a
crossing of the facet as it is. The same line against the same
polyhedron: one point found without the grid, none through it; with 40
samples round the tube, one either way.

**The fix.** Through the grid, a facet on which the segment as it is
finds nothing is tried with the ends moved as the other way moves them.
What a segment finds on a facet it crosses is as before.

**The case.** `tube_rim_points` in `run_tests.py`: five points in the
material, all inside (all five said outside before). No picture: no
shape changes.

**Audit.** The 40000 points in the material: 4 said outside before,
none now. The classifier as it was against this one on 20000 random
points in the box of each of the 56 valid solids of the suites' models:
no point changes. The 22 probe shapes that turn into B-splines of the
same volume, 1500 points near the skin of each against the analytic
shape: none differs of 33000, before and now.

**The cost**, old and new by turns: those 33000 points classified in
48.26, 51.88, 49.01 s before and 48.16, 49.15, 48.44 s now; the 40000
points of the tube 99.26 s and 99.70 s; the thickness bench of the
probe shapes 47.97, 48.43, 48.22 s and 48.48, 48.01, 46.99 s; the
thickness corpus at level 5 441.9, 442.9 s and 441.0, 444.9 s, at level
4 416.6, 413.4 s and 416.1, 417.2 s. Nothing to measure.

**Validation** (against `8667c6b468` merged with `e1939cfd40`, on
Linux): boolean 113 (112 + this one), draft 105, the fillet suite
PASS=962 XFAIL=1, thickness PASS=1088 at levels 0, 3 frozen, 4 and 5,
every other case line the same; the thickness corpus at levels 0, 4 and
5, the sweep at levels 0 and 5, the probe (both halves, levels 0 and 5,
and turned), the scans and the NURBS bench all line for line as before.
FreeCAD's Python suite 4388 OK in 31 modules. Not run: macOS.

## A solid of one face: a grazing line with none to settle it (`9b0597ba14`, 2026-11-25)

**Where it was met.** The parity audit of the section "A line that
grazes a face" left three points wrong, one of them on #617's
revolution (`models/issue617_revolution.brep`); run again with 60000
points, 5 there, all outside and said inside, before the two fixes
above and after them alike. The audit of the classifier as it was
against itself found two more there.

**The cause, traced.** The solid is one face, a surface of revolution
of a closed profile. The solid explorer gives a line a face, aimed at a
point of the face, so it gives one. From each of the seven points that
line touches the face 0.00 to 0.03 degrees off its tangent plane: it
crosses the surface twice, 0.002 to 0.02 apart, the intersector finds
one of the two, going in, and the point is IN. That crossing grazes,
and since "A line that grazes a face" a grazing first crossing is not
believed alone -- but the next line settles it, and there is no next
line: where the lines run out the first is trusted.

**The fix.** In `BRepClass3d_SClassifier::Perform`: where the explorer's
lines run out with a grazing answer unsettled, up to six lines of the
classifier's own, in fixed directions, each as long as the solid's box,
judged as the explorer's are. A line that crosses nothing says OUT --
the state was the last line's before, and the first of the new lines,
crossing nothing from a point outside, kept the grazing line's IN. Where
those run out too, the first line is trusted as before.

**The case.** `issue617_revolution_grazing_points` in `run_tests.py`:
seven points outside the solid, the parity audit's five and the
self-audit's two, all said outside (all seven said inside before). The
self-audit's two, (8.613, -51.562, -25.430) and (38.396, -28.035,
-36.276), lie 20.24 and 4.35 outside the skin, and on none of seven
lines through each cut with the solid by booleans is the point on the
solid's part. No picture: no shape changes.

**Audit.** The parity audit of every model of this suite, 20000 points
a solid: 2 points wrong before, none now. The classifier as it was
against this one on 20000 random points in the box of each of the 57
valid solids of the suites' models: two points change, the two above,
inside to outside. The 22 probe shapes as B-splines, 1500 points near
the skin of each against the analytic shape: none differs of 33000,
before and now.

**The cost**, old and new by turns: the 33000 points classified in
48.47, 47.81, 49.05 s before and 49.52, 48.94, 48.78 s now; the
thickness bench of the probe shapes 47.86, 47.85, 47.39 s and 48.23,
47.50, 47.68 s; the thickness corpus at level 5 440.1, 443.4 s and
443.4, 444.6 s, at level 4 413.8, 414.9 s and 414.9, 419.4 s. The corpus
ran slower with the new library in each of its four turns, by 1.2 to
4.5 s of 440 (under 1%); two turns do not tell that from the noise. The
new lines are taken only where a grazing answer is left unsettled.

**Validation** (against `3d1e94036d`, on Linux): boolean 114 (113 + this
one), draft 105, the fillet suite PASS=962 XFAIL=1, thickness PASS=1088
at levels 0, 3 frozen, 4 and 5, every other case line the same; the
thickness corpus at levels 0, 4 and 5, the sweep at levels 0 and 5, the
probe (both halves, levels 0 and 5, and turned), the scans and the
NURBS bench all line for line as before. FreeCAD's Python suite 4388 OK
in 31 modules. Not run: macOS.

## What a cut edge generated, listed in another order every run (`3fa7fba802`, 2026-12-25)

**Where it was met.** A user's document of 686 objects, recomputed twice
whole in one process with nothing changed: one or two features -- a pad
and a pocket, both on arcs widened by a 2D offset -- had 12 to 48 names of
their elements on another edge or face than before. A reference by name
went to the neighbour, and was called valid.

**What was broken.** `BRepFill_OffsetWire` cuts an edge of an open wire
into pieces where its bisectors ask for it: an arc under 180 degrees, a
spline, an arc of an ellipse. The results are kept under the pieces, and
`GeneratedShapes()` gathers them under the edge -- by a walk over the map
from piece to edge, which is keyed by address. FreeCAD's name of an
element made from an edge has its place in that list in it (`;:G2`,
`;:G3`), so the names changed places. One arc of 90 degrees offset by 1:
two orders in 40 recomputes, about half and half; a spline through four
points, 18 to 22 in 40.

**The fix.** The pieces are walked in the order in which they came into
the map of results, an indexed one. The list holds the same shapes, and
the order is one of those the walk by address gave; that of an edge which
is not cut is as it was. No class has a new member.

**The cases.** `run_tests.py`, `offset_wire_generated_order`: ten wires,
each offset 40 times on other addresses, and one map of names to places
wanted. Five had two and more before; five had one before too, and have
the same one.

**What stays.** Which of the orders a file was saved with, no one can
tell: there is none that comes more often (24 fresh starts: 15 to 9 for
the arc, 17 different ones for the spline). A reference to an edge of a
widened arc in such a file may go to the neighbour once, at the first
recompute, and stays there.

**Validation** (against `989735d8cc`, on Linux): boolean 124 (114 + these
ten; 5 of the ten red before), draft 105, the fillet suite PASS=984
XFAIL=1, thickness PASS=1153. FreeCAD's Python suites of Part, PartDesign,
Sketcher, CAM, Draft, TechDraw and Surface OK. The document it was met in,
recomputed twice whole, in two runs: no name on another place, where every
run before had one or two features. No strong symbol of upstream's
missing, no record laid out otherwise. Not run: macOS, Windows, the levels
of the thickness suite above its default.

## #617: one line for two branches of a section (`9af008f707`, 2026-12-26)

**Where it was met.** The suite on Windows: the pad on the symmetric torus
towards +x (`issue617_symtorus_pad.brep`, "the same line more than once past
a tangent point" above) valid and wrong there, the cut 76958.86 for
68644.34, the common 8314.52 in one solid for 16629.04 in two, the fuse
106048.31 for 126823.24: half of the pad's part in the torus not seen. Green
on x86 Linux and arm64 macOS, but by luck: with the last bit of sin, cos,
atan2 and pow moved by chance in three calls of ten, Linux gives the same
three volumes in 5 runs of 12. And no noise is needed: the torus and one half
of the pad moved together by k, 2k and 3k mm, or turned k degrees about z,
for k to 31, gave an empty common at 17 of the 64, valid and with no error.

**What was broken.** The pad's wall is tangent to the torus at two points of
the profile, where the second branch of their section leaves the edge. A
walking line that comes to such a point passes it 0.022 off, the faces within
tolerance of each other all round, and goes on along the edge or on the other
branch, by rounding. One went down the first branch, along the profile for 26
and at the second point up the second branch for 1.5: one line for two
branches. `bridgeToVertex()` looks for a side of the line that is lost; here
neither was. Its last 1.5 lay on the line that had reached the second point
already, so it was taken for that line once more and all before the second
point was dropped -- the whole first branch, which no other line had.

This came with `066e82ba7d` and `dec6b59a04`. With the pave filler of before
them the 64 are wrong one and all, by up to 0.06%, some invalid, none empty;
upstream's 8.0.1 is wrong at all 64.

**The fix.** Such a line is two before anything is put on it
(`splitBetweenTangents()`): cut at both points, where it runs along the edges
both faces share from the one to the other and leaves them before the one and
after the other. The run between is the edges', which are there. With it:

- a line was held for done where another's bridge starts at its nearest
  point; the same line once more may pass that very point, to 1e-7, uncut. It
  must end there. (2 of the 64.)
- a line cut to end on another and then lying on it from end to end goes
  (`onAnotherCurve()`): its ends were vertices beside the other line, as wide
  as the two are apart.
- a line approximated round its turn off the edge, by 8e-4 for faces 7e-5
  apart, counted as on the vertex and grew it to 0.002. The vertex is taken
  off it and joined as to any line that passes near.

**The cases.** `run_tests.py`, `issue617_moved_pad`: each half of the pad
with the torus, the common at 16 of those places, the cut and the fuse at 4;
20 of the 32 commons and 12 of the 16 cuts and fuses were wrong. The three
volumes are wrong together -- nothing in common, nothing cut off, both in the
fuse -- so no sum of them tells, and each is compared.
`models/issue617_symtorus_pad.cpp ... moved` is the whole pad at (12, 24, 36).

![#617: one line for two branches: before and after](models/pictures/issue617_symtorus_moved.png)

## A section walked from its start one way only (`8ceea6eece`, 2026-12-26)

**Where it was met.** The same check on the pad towards -x: with the fix
above its common was still empty at 12 of 192 places.

**What was broken.** Here the section itself was short: it began 0.24 from
the corner it comes from, so nothing closed the face. `IntWalk_PWalking`
starts a line at a point of it, goes to its end, turns it round and goes the
other way from the start. Where the point it finds at the border would turn
the line back on itself, which is what happens at a point of tangency, it
left the loop there and then, without the second half. The start was 0.24
from the corner. The code is upstream's, 8.0.1 the same.

**The fix.** The second half is walked there as at every other end.

**The cases.** `run_tests.py`, `section_walked_both_ways`. A sphere of
radius 2 and a cylinder of radius 1 touching it from inside, as B-spline
surfaces (as analytic ones the section is not walked): the section is
Viviani's curve, an eight through the tangent point, 15.2808 long
(4 R sqrt(2) E(1/sqrt(2))). At 24 places in both orders it was 13.67 to 18.88
at 9 of the 48 -- short, or a part of it there twice -- and is right at all;
a closed section without such a point (the cylinder of radius 0.8 at 0.9) is
10.88 before and after. And the pad towards -x, each half at 12 places.

**What stays.** Two cylinders of one radius crossing at right angles, as
B-spline surfaces: the section is right at all of 48 places, 15.28 long, and
the common wrong at 33 of them, mostly empty and valid, before this as after.
Upstream's 8.0.1 has the same 33. Only two such surfaces have it, and only at
equal radii: a plain cylinder with a B-spline one, both plain, both through
STEP as plain ones, and B-spline ones whose radii differ by 1e-3, are right at
all 48; B-spline ones through STEP are wrong at all.

**Validation** of these two (against `e7a2b1805a`, on Linux): boolean 134 (124
and these ten, red before), draft 105, the fillet suite PASS=984 XFAIL=1,
thickness PASS=1153, not a line of the last three changed. In the boolean
suite only #617's own on the symmetric and the tilted torus change, green to
green, by the seventh figure, the loosest vertex from 8.7e-5 to 8.1e-5 and
from 5.2e-4 to 2.6e-4. The commons of each half of both pads at 96 places, in
both orders: 768 of 768 right. The five pads' cut, common and fuse with the
mathematics' last bit moved by chance, 100 seeds: 1500 of 1500. Every cut,
common and fuse of the suite by points at random (`points.py`): 108
operations, 12959 points, none wrong; on the kernel before, 29 of the 32 wrong
operations of `issue617_moved_pad` are told by 60 points each. No strong
symbol of upstream's missing; no header is touched. The suite of before, 124
cases, takes 46 s where it took 61 to 66.

## A step without bounds at a pole (`f67833edf0`, 2026-12-26)

**Where it was met.** The section of the sphere and the cylinder above, on
arm64 macOS: at one of the places nothing at all, three points and no line.
There it is 19 of the 720 places of every whole degree about (1,2,3) in both
orders, on x86 Linux 20, mostly others; with the mathematics' last bit moved
by chance 43 of 1920. No other wrong length.

**What was broken.** Where the point a walk comes to is the last one again,
`IntWalk_PWalking` makes the step longer by how far the parameter moves the
point. At a pole of the sphere U moves none, and what was measured was the
rounding of the coordinates, 1e-15 for 0: the step in U became 1.9e5, then
1.6e13, then 1.4e21, and for that `Geom_BSplineSurface` throws. The pave
filler takes it for a pair of faces it can not intersect, with a warning, and
the lines found by then are gone too. Upstream's code, 8.0.1 the same.

**The fix.** A step longer than the surface in that parameter (what it spans
there, first to last, of a face that is what the face spans) is not taken, as
it is not where the measure is 0.

**The cases.** `section_walked_both_ways` again: 28 of those degrees, in both
orders, 20 of the 56 without a section before on x86 Linux. Looked at beside
them, every whole degree in both orders: a revolution whose profile meets its
axis square, its pole on a cylinder, 21 of 720 empty before and none after;
its pole on a sphere, and a cone's tip on a cylinder, none before or after.

**Validation** (against `8ceea6eece`, on Linux): boolean 136 (134 and
the two by degrees, red before), draft 105, the fillet suite PASS=984
XFAIL=1, thickness PASS=1153, no line of any changed. The 720 places: none
wrong; the 48 with 40 seeds: 1920 of 1920. By points at random: 108
operations, 10799 points, none wrong. No strong symbol of upstream's missing;
no header is touched. The two before it on Windows: boolean 134 of 134.

## A walk that stands (`835a086135`, 2026-12-26)

**Where it was met.** A pattern of a fillet in PartDesign cuts the part and
its filleted copy from each other; with #876's part, edge 10 filleted by 0.3,
that did not come back: 17 minutes when it was stopped. The part had been
through other booleans before; a fresh copy of the pair is through in 0.4 s,
the pair as it was then is not.

**What was broken.** The fillet leaves a sliver 0.005 long beside a B-spline
face that is all but tangent to it. The walk of their section makes five
points, comes to where the normals are 0.004 rad apart, and stands: it goes to
and fro in steps of 3.6e-7 where the tolerance is 6.8e-6, every point new and
good, until `IntWalk_PWalking`'s own limit of 250000 points. The curve made of
them has 25891 knots and is 0.0007 long. A projection of a vertex on it tries
181231 places, had found 100996 nearest points when it was looked at, and
compares each new one with all before. Upstream's 8.0.1 makes the same curve,
in 40 s for the two faces.

**The fix.** A line whose last 500 points all are within the tolerance of the
one before them ends at that one, and the walk goes the other way from its
start, as at any end. What decides is what the walk did, not how many points
it has: a long line keeps all its points.

![A walk that stands: before and after](models/pictures/issue876_standing_walk.png)

**The cases.** `walk_that_stands`: the section of the two faces
(`models/issue876_two_faces.brep`) both ways, in a process of its own with a
limit of 120 s, not back within it before, 3 s after. Beside them closed
sections with a radius of 1000 to 100000 tolerances, which are not to be taken for a walk
that stands. Smaller ones were looked at too, a cylinder of 1e-6 to 0.01
through a sphere and a torus, straight and tilted, at five tolerances up to
1e-3: of 140 sections 7 changed, two of them found where there was none
before, none lost.

**Validation** (against the kernel step before it, on Linux): boolean 139 (136
and these three, the section's red before), draft 105, the fillet suite
PASS=984 XFAIL=1, thickness PASS=1153, no line of any changed but the times. A
solid and its copy with one edge filleted, cut both ways, common and fuse:
1719 pairs, the same to the last figure written, but for the one that did not
end in 60 s and now does. By points at random: 108 operations, 21598 points,
none wrong. No symbol of the toolkit added or gone; no header is touched.

## A walk that stands in a tangent zone (`aad0d4afcb`, 2026-12-26)

**Where it was met.** The memory of the run that found the walk above: a
pattern of a fillet of #876's part, edge 110 by 1, took 7 GB in the fuse of
the part and the mirrored piece, and alone in a fresh document did not come
back in 200 s.

**What was broken.** Two of the faces lie on each other for a length. There
the line is led on point by point through the zone where the surfaces are
tangent (`IntWalk_PWalking::ExtendLineInCommonZone`), which had no limit of
points, not the 250000 either: it stood in one place and made a curve of
1569615 knots, 4.5 GB and 90 s for the one pair of faces, and the section of
the two came out 9.04 long for 4.32. Upstream's 8.0.1 does the same.

**The fix.** The rule above, asked there too.

**The cases.** `walk_that_stands` again, with
`models/issue876_mirrored_faces.brep`, both ways: red before (9.04 long,
1569615 knots, 106 s for the process), 2 s for the whole process after.

**Validation** (against `835a086135`, on Linux): boolean 141 (139, the
section's two rows now by the name of their faces, and two more), draft 105,
the fillet suite PASS=984 XFAIL=1, thickness PASS=1153, no line of any
changed but the times. The 1719 pairs above: the same to the last figure
written. The 140 small closed sections: the same. By points at random: none
wrong. No symbol of the toolkit added or gone; no header is touched.

## A face's normal at a pole (brep-bench, 2026-12-29)

**The symptom.** Three booleans of the public brep-bench
(github.com/bmander/brep-bench at 51575ef) that upstream 8.0.1 makes and the
fork refused, `BOPAlgo_AlertIntersectionFailed`: a ball swung across its own
centre line and a disc turned about a line through its rim, each fused with
what its faces sweep, and a Meissner body, the Reuleaux tetrahedron less an
edge's bite (the bench's `-round-a-corner` and `-round-a-face` fail at the
same cut).

**The cause, traced.** `11d03d433c` splits an edge that lies on a face of the
other argument where the edge's own face is tangent to that face
(`tangentPointsOnEdge()` in `BOPAlgo_PaveFiller_5.cxx`). For the own face's
normal along the edge it called
`BOPTools_AlgoTools3D::GetNormalToFaceOnEdge()`, which makes a `gp_Dir` of
each derivative and throws where one is null: a revolution's point on its
axis, a sphere's pole, a cone's apex. The pave filler catches the throw and
gives the intersection up. Found by putting upstream's file back, one file
of the toolkit at a time, and by the throw's stack.

**The fix.** The normal is computed in place, the same way, and a point where
the surface has none is a sample without a sine, as one where the projection
fails already was: no tangency is looked for across it.

**The cases.** `run_tests.py`, `normal_at_a_pole`, with the arguments as the
bench's solutions pass them, `models/bench_*.brep`: refused before, upstream's
volumes after (59.3332, 46.5470, 421.3918). The disc's result is not valid by
BRepCheck, with upstream as well; the bench passes it by its measures.

![The swung ball, the turned disc and the Meissner body, made](models/pictures/bench_pole_normal.png)

**Validation** (the toolkit alone rebuilt on `8a9cfe7320`, on Linux, in
Thundereal c6072b2a93): boolean 144 (141 and the three), fillet 1022 and 1
expected failure, thickness 1153, draft 105 -- against the unmended toolkit no
line changed but the times. No symbol of the toolkit added or gone; no
record's layout changed.

**The models' origin.** The nine `models/bench_*.brep` are the arguments of
three cases of brep-bench as its OCCT implementation builds them, written out
unchanged. brep-bench is MIT OR Apache-2.0; its notice is in
`models/bench_LICENSE.md`.

## Defeaturing: the piece of a face beyond, and a cone's tip (`971b6efa62`, 2027-01-02)

Removing a face from a solid (`BRepAlgoAPI_Defeaturing`, PartDesign's
Defeaturing) runs the faces beside it on, cuts them by each other, picks of
each one the pieces that continue the face, and builds the solid again.
Official OCCT 8.0.1 gives the same as the fork did on every line below.

**The defects**, all valid solids without a warning, or nothing done:

| the solid, a round removed | right | was |
|---|---|---|
| half a ball of radius 5, the round of 1 at its rim | 261.799388 | 523.598776, the whole ball |
| a cap of that ball, a ball with a flat below or above its middle | 54.454273, 469.144503, 410.501440 | 523.598776, the whole ball |
| the ball flat on both sides, one rim's round, or both | 414.690230 | 469.144503; 523.598776 for both |
| a post (cylinder r 4, h 6) with a cap of a ball of radius 5, the round between them | 356.047167 | 469.144503: the cylinder gone, a ball with a flat |
| a countersunk hole, the round between cone and hole | 3604.159326 | 3717.256661: a plain hole |
| a cone with a tip, the round at its foot (flat or tall; a pencil's shoulder) | the cone | nothing removed, the shape as it was |
| a cone cut through its tip, a chamfer that took the tip off | 240.434584 | nothing removed |

**The causes**, traced by prints in `BOPAlgo_RemoveFeatures.cxx`:

*The piece beyond.* Of the pieces of an extended face the right ones are
picked by the edges the face has apart from the feature's: a piece holding
such an edge in its direction is valid, one holding it reversed is dropped,
and a piece holding none stayed whenever it hung together with a valid one,
or where no piece was valid at all. A sphere beside a round has no such edge
(a seam and a pole), so both halves of the whole sphere stayed. A sphere and
a cylinder, or a cone and a cylinder, meet a second time when run on (the
post's sphere meets its cylinder again at the foot; the countersink's cone
meets the hole on its other nappe), and the piece between stayed. The volume
maker then built two or three solids, the right one among them, and the step
that takes a face between two solids for a needless split joined them:
261.8 + 261.8, 356.05 + 113.10, 3604.16 + 113.10.

*The cone's tip.* `BRepLib::ExtendFace` runs a cone on past its tip onto the
other nappe. Where the face ends at the tip, or the feature took the tip
off, every piece reaches the border of the extension; all are taken then,
and no solid can be made: `BOPAlgo_AlertUnableToRemoveTheFeature`.

**The fix.** The feature is removed in two attempts, and the second is
the removal exactly as it always was.

For the first, a piece that holds no edge of the original face in its
direction is left out where it does not overlap that face: a point inside
the face (the middle of the first stretch, inside the face, of the line at
the middle of its range: not on a seam, a pole or an edge) does not lie on
the piece, and a point inside the piece does not lie on the face. And where
a cone's tip is within the extension, the faces are made a second time with
the cone run on up to its tip at most; the tip is looked for within
`Precision::Confusion`, as a face read from STEP ends some 4e-12 beyond it.
Where a point is not found, a piece is not decided, and there is no first
attempt.

Pieces are judged by single points, and a piece may be wanted and have no
point on the face: the flat top of a rounded box, its rim's round removed,
is cut by the walls into pieces, and those in the corners lie wholly where
the round was when the round is nearly as large as the corners'. Without
such a piece the first attempt makes no solid and changes nothing; its
warnings are set aside. The second attempt then runs with the old
extension and all the pieces, and its result, warnings and history are its
own; should the first attempt throw, shape, history and report are put
back first. So a result differs from before only where the first attempt
makes a solid. One file, no header, no exported name; nothing else in the
kernel calls this algorithm.

There is no fix level for it: an old document's Defeaturing that holds the
whole ball gives the half ball when it is recomputed, and one that removed
nothing from a cone removes the round.

**The cases.** `run_tests.py`, `defeaturing_rounds`, 59 rows named
`defeature ...`: a plain solid, some edges rounded, the rounds removed, and
the solid as it was within 1e-6 of its volume, valid. The half ball with
the ball's seam and poles turned seven ways; the post turned about its axis
and its cap turned on it; the ball flat on both sides with one round or both
removed at once; cones with a tip, tip up and down; the chamfer that takes
the tip off; the countersunk hole; twelve plain ones that were right before
and are (cone stumps, a pencil's foot, a cylinder's rim, a box's edge and
corner, a boss, a ball on a plate, half a torus, the countersink's outer
rim); eight whole rims, where the face inside the rim keeps no edge of its
own and several of its pieces are wanted (a rounded box's top rim, both its
rims, a box's, a cylinder's both, a stadium's, an L's); four rounded boxes
whose rim's round is as large as the corners' or nearly, where the first
attempt makes no solid and the second takes over; one call that removes two
features, the first by the second attempt and the other by the first (a
rounded box's rim and the round of a domed post hanging under it:
12391.887842 before, 12278.790506 now and right); five for the tip within
rounding (a cone's foot round removed after a STEP round trip, flat and
tall, and the tall cone's face ending 1e-8 or 5e-8 beyond the tip, or 1e-8
short of it); and the two of the next paragraph. On `0e947a3700` 26 pass
and 33 fail; with this fix 59, the last two as "right, and not valid".

![Half a ball and a domed post, the round removed: before and now](models/pictures/defeature_ball.png)

**The right solid, called not valid.** A cylinder with half a ball on it
(tangent), or the post above, the round at its FOOT removed: the solid was
right (1047.197551, 356.047167) and valid until the last step, and not
valid after it. That was no fault of Defeaturing: its last step is
`ShapeUpgrade_UnifySameDomain`, and the section below mends it. The two
rows (`tangent_dome_foot`, `domed_post_foot`) held it as it was and are
plain rows since.

**Validation** (Linux x86-64, on `0e947a3700`). The 59 rows; the boolean
collection 203 (144 + 59), no earlier row changed; the everyday shapes, 77
lines as before; Part's and PartDesign's suites, 1766 tests with the one
known failure; the bench, 714 cases against the kernel before, case by
case: 4 changed, all four from "wrong, called valid" to pass (the half
ball's rim, the domed post twice, the flat cone's foot), none worse.

Where the first attempt is taken, listed by a build that prints it and
runs the old way beside it: in the rows 44 calls, 33 changed (the 33 rows
that fail on the kernel before) and 11 the same, and 4 calls where the
second attempt takes over, each with the volume of the kernel before; in
the everyday shapes and in the two suites no call; in the bench 20 cases,
all in `edit/`, 16 with the volume the old way gives and the 4 above (the
bench's list was taken one revision of this commit earlier, before the tip
was looked for within a tolerance). With a point forced not to be found,
48 rows give what the kernel before gives and 11 (cones with a tip, where
no piece needs a point) are right. With the first attempt forced to throw,
at its start or between its two merges of the history, all 59 rows give
word for word what the kernel before gives. History, by a driver: where the
second attempt is used, or the first is thrown out of, what `Modified`,
`Generated` and `IsDeleted` say of every face, edge and vertex of the input
is the same as with the kernel before; in no case is an image outside the
result or a shape gone without a word.

Cost, least of 7 runs, three rounds, base and fix in turn, on a box that
was not still (load about 1): a plate of 999 faces (992 holes), one hole's
rim round removed, 2238 ms before and 2286 ms now, within the scatter of
the rounds (2238 to 2491 before); a box's corner of three rounds 10.4 and
10.7 ms; a rounded box's rim where the second attempt takes over 32.1 and
36.6 ms; a cone's foot with the tip in reach, where the faces are made
twice, 2.0 and 3.5 ms, and a cone stump's top 2.5 and 3.8 ms.

Those were taken one revision earlier; the last one adds a copy of the
history per feature that has a first attempt. Taken again on it, the box
busier (load 1.2 to 2): the plate 1941 ms before and 1973 ms now (rounds:
1941 to 2261 before, 1973 to 2009 now); a rounded box's whole top rim, the
first attempt taken, 33.0 and 33.8 ms.

## UnifySameDomain: an edge left without its flags (`35dc7da848`, 2027-01-02)

**The symptom.** `ShapeUpgrade_UnifySameDomain` with edges (Part's
`ShapeUpgrade.UnifySameDomain`, and the last step of Defeaturing) gave a
right solid that `BRepCheck` calls not valid: two cylinders one on the
other with half a ball on top, fused and not refined, then unified; the
same with a cap of a ball. Unified without edges, or refined by the
program's own Refine: valid. Official OCCT 8.0.1 gives the same not valid
solid for the half ball. With the half ball or the cap BELOW the cylinders:
valid, always.

**The cause, traced** by breakpoints on the two flag setters and a print.
The unifier's context copies an edge whose vertex it has replaced, and
`ShapeBuild_Edge::CopyRanges` clears `SameRange` and `SameParameter` of the
copy where the range of a periodic 3D curve begins at the end of its period
or beyond. A sphere's seam is a circle from 1.5 pi to 2.5 pi, so the part
of it above the middle begins exactly there. For half a ball (2 pi to
2.5 pi) nothing is moved and the flags are cleared all the same. For a cap
(beyond 2 pi) the 3D range is moved back by a period while the pcurves,
lines on the sphere, keep theirs: the flags are rightly cleared, the ranges
are a period apart. In both the geometry is right (3D curve against pcurve
2e-15). `ShapeFix_Face` puts edges right before the unifier's last `Apply`;
nothing did after it, and a cleared flag is an error to `BRepCheck`.

**The fix**, at the end of `ShapeUpgrade_UnifySameDomain::Build`, in the
.cxx alone. Where every edge of the input holds both flags, an edge of the
result that shares its curves with no edge of the input and lacks a flag
gets `BRepLib::SameRange` and `BRepLib::SameParameter`, in place, so the
unifier's history names the edge as before. The two calls run on a copy of
the edge first: where that would leave a tolerance above the edge's own and
above the largest of the input's edges (or 1e-4 where that is less), the
edge is left as it is: a solid called not valid, as before, and no loose
edge called valid. An input that has edges without their flags already (an
import) comes out exactly as before. The result is asked first whether it
has such an edge at all, so a call that leaves none pays one pass over the
result's edges. `ShapeBuild_Edge::CopyRanges` is not
changed, so every other caller of the shape healing gets what it got; the
half ball's needless clearing there is known, and harmless after this.

No fix level: the solid is the same solid, and valid.

**The cases.** `run_tests.py`, `unify_with_edges`, 12 rows named
`unify ...`: a fused solid unified with edges, valid, its volume kept, and
as many faces and edges as expected. Two cylinders with half a ball or a
cap on top (the two that were not valid); the same below; the cylinders'
seams apart; the half ball turned 40 and 180 degrees; a slice of a ball
between two cylinders; two boxes with half a ball, and with a ball sunk in;
two rings with half a torus; two cylinders with a cone. And the two rows of
Defeaturing above. On `971b6efa62` 67 of the 71 rows of both pass; now 71.

**Validation** (Linux x86-64, the toolkit alone rebuilt on `971b6efa62`).
The 71 rows; the boolean collection 215 (203 + 12), no earlier row changed;
the thickness collection 1309, the fillet collection 1058 and 2 expected
failures at the default level and the same rows at level 4, the draft
collection 105, none changed; the everyday shapes, 77 lines as before;
Part's and PartDesign's suites, 1766 tests with the one known failure; the
bench, 714 cases against the kernel before, case by case: none changed.

The edge taken back, shown by a build that makes every trial's tolerance
too large: the twelve `unify` cases come out word for word as on
`971b6efa62`, the two not valid among them. The history, by a driver that
asks the unifier for the image of every face and edge of three of the
inputs: the same lines as on `971b6efa62`, no image outside the result,
and no edge of the result without a flag where there was one. In the rows
a build that prints counts 2 edges put right, their tolerance unchanged
(1e-7), and none left.

Cost, on a plate of 999 faces in which the unifier finds nothing to join,
least of several runs: 23.9 ms on `971b6efa62`, 24.4 ms now, within the
scatter of either (23.9 to 25.6 and 24.4 to 24.6).

## The box of a ring (`a1c6ad3792`, 2027-01-02)

**Symptom.** A ring of radii 10 and 9 turned 67.5 degrees about Y, and a
block 2 x 2 x 2 reaching 0.14 into it at its farthest point along X: the
common is empty, the cut takes nothing and the fuse comes without the
block, each called valid. The same two shapes turned back together, the
ring along Z, give 0.466847, 15988.292281 and 15996.292282. The official
8.0.1 does the same, line for line. Apart from that a ring's box was
simply wrong: a ring 20 and 5 measured 54.12 across for 50, a box
100 x 70 x 30 with rounded upright and bottom edges 101.318 x 71.318, a
fat ring turned 12.66 to one side where it reaches 12.83, and a ring whose
tube reaches across its axis (radii 5 and 10) lying along X 20 high for 30.

**Cause, traced.** `BndLib::Add(gp_Torus, U1, U2, V1, V2)` took each
circle about the axis by a polygon laid around it, 1 / cos(pi/8) of its
radius, and the tube by points at the multiples of 45 degrees; for a ring
whose tube reaches across its axis it took the box of one along Z whatever
its axis. No intersection is lost by that: the filler finds the same
curves in both frames. But a boolean asks the box of each piece a face is
split into, and `BOPAlgo_Tools::ClassifyFaces` takes a piece for inside a
solid only where the piece's box meets the solid's. The piece here is the
cap the block bites out of the ring, some twenty degrees around the tube
between two multiples of 45; the box it got did not hold it. The proof is
an experiment on the kernel before: in a debugger, the box of a ring's
part replaced by the right one (dense samples) for one caller at a time.
For `ClassifyFaces` alone the common is right (0.466847; for a ring 20 and
5 with the block 30 degrees up the tube 0.242876); for either of the two
other callers that ask such a box (`IntTools_Context::BndBox`,
`BOPAlgo_BuilderSolid::PerformAreas`) alone, or with the whole face's box
right for every caller, it stays empty.

**Fix.** The box is exact, for any two radii, whole or in part. Along an
axis of which the ring's own axes have a, b and c a point of the patch is
O + (Ra + Ri cos v) g + Ri c sin v, g = a cos u + b sin u; g runs over an
interval as u runs over its range, the patch is greatest and least at an
end of it, and there it is O + Ra g + Ri hypot(g, c) cos(v - atan2(c, g)).
A whole ring reaches Ra hypot(a, b) + Ri to either side. The ring's
`BoxOptimal` is its `Box`. Two files of TKGeomBase, no header.

**Cases** (27 rows). `ring box ...` (17): the shape's box against a truth
that does not come from the kernel's boxes: seven whole rings by the
closed form (along Z, turned, fat and turned, standing, the tube reaching
the axis, two with the tube across it), eight random parts of rings
against the farthest points of the face found by samples and four finer
passes, the rounded box straight (100 x 70 x 30) and turned (its round
faces and corners). `ring cap ...` (10): five pairs of a ring and a block,
each with the ring along Z and turned: the common against a count of
400000 random points in the block tested by the ring's closed form, and
what the cut takes and the fuse shares against the common. On the kernel
before 5 of the 27 pass, the five pairs along Z; the same five turned
give a common of 0, and no box is right.

**Validation.** 6800 random patches (rings, the tube touching the axis,
the tube across it; plain, spans of 1e-6, over the seam, more than a turn,
ends the other way round, whole, ends not finite; turned and left-handed),
241 x 241 samples each: before, a sample up to 1.39 (Ra + Ri) outside the
box and the box up to 1.5 (Ra + Ri) beyond the patch; now 4.4e-14 and
1.4e-4, the second being the samples' own coarseness. 1000 random pairs
of a ring and a tool (block, ball, pin, cylinder, another ring; 0.005 to
1 deep), each along Z and again turned and moved at random, judged against
a count of a million points: along Z 994 right before and after, every
line the same; turned 960 right before, 994 after; 34 from wrong to right,
none from right to wrong.

**Open, not this fix** (the same on both kernels, in both frames): of the
1000 pairs six stay wrong. Three have no common at all (a pin 0.005 deep
in a thin ring, a ball and a block in a fat one). In three the common is
right and the cut takes more than it (0.0346 for 0.0290). And a ring 20
and 5 along Z with a block tilted 30 degrees up the tube: the block's
near face has four section curves and the fourth gets no edge, so the cap
is not cut out (common 0 for 0.242876; turned the same pair is right).
For the thin rings among the `ring cap` rows the cut and the fuse are
asked to agree with the common within 0.02 only, for the second of these.
Measured on the thin ring at 12 degrees: the ring's face with the hole
(area 3943.968922) and the cap (3.871382) have together 3947.840304 of the
ring's 3947.841760, and the cut (9869.352090) and the common (0.240546) are
together 0.011765 short of the ring (9869.604401). The plain integration
and Gauss-Kronrod give the same figures, so the two pieces do not make up
the ring's face: area is missing, not integrated wrongly. Where it is lost
is not traced.

## A face that only gets a new mesh (`8605002171`, 2027-01-02)

**Symptom.** A shape whose faces are splines and that carries a mesh does
not survive a second conversion to splines: a box stretched (1, 2, 3) by a
general transformation, meshed, and converted again
(`BRepBuilderAPI_NurbsConvert`) or stretched again
(`BRepBuilderAPI_GTransform`, which converts first) comes back with six
faces that have no surface, which nothing that works on a shape afterwards
is prepared for; a cylinder, a ball and a ring the same way do not get
through the conversion (`BRepTools_NurbsConvertModification::NewCurve2d`
asks the seam's face for its surface). Without the mesh all of it works.
The official 8.0.1 does the same. Every shape shown in a view carries a
mesh, so FreeCAD meets it wherever a shape of splines is transformed with
different factors along the axes.

**Cause, traced.** `BRepTools_Modifier::Rebuild` makes a new face where the
modification gives a new surface, and where it gives a new triangulation.
For the second alone it makes the face "with bare triangulation"
(`BRep_Builder::MakeFace(face, triangulation)`), which is meant for a face
that is a mesh and nothing else. The conversion to splines gives no new
surface for a face that is a spline already, but its `NewTriangulation`
answered true for it, being the copy of the mesh; so such a face was made
bare too. The seam's face of a cylinder, ball or ring is then asked for its
surface's bounds; a box has no seam and is handed on broken.

**Fix.** `NewTriangulation` and `NewPolygonOnTriangulation` of the
conversion answer false for a face that has a surface and gets no new one,
as its `NewPolygon` does for an edge that keeps its curve. Such a face is
then what it is without a mesh: the same face, mesh and all, where nothing
of it changes, and an empty copy where one of its edges does (the mesh is
not carried to the copy; it is made again when asked for). One file of
TKBRep, no header. Tried first and dropped: the Modifier making the new face
with the old surface. `NewCurve2d` then takes the face for a converted one,
computes its pcurves again, and the Modifier writes them to the edges that
did not change, the input's own; a frozen input refuses that
(`TopoDS_LockedShape`), so the box through a FreeCAD Link failed that way.

**Cases.** `models/nurbs_mesh_face.cpp` (16 runs). In plain terms first,
without a frozen shape: a box of splines with a mesh is converted, and the
pcurves of its own edges are afterwards the curves they were, as many, with
the same ranges and ends (24 on 24 edges, 48 held). For the box stretched
(1, 2, 3) that holds on the kernel before as well; for the box converted to
splines as it is, the kernel before does not get through the conversion
and the dropped candidate fails ("the same curves 0"). Then box, cylinder, ball and
ring, stretched, meshed at 0.05, then converted again and stretched back:
every face has a surface, the result is valid, and volume, area and the
greatest edge tolerance are those of the same run without the mesh
(cylinder stretched back: 226.194671, 207.345115, 3.78e-07 both ways); the
meshed shape itself is afterwards what it was and has its mesh; and a face
that is two triangles and nothing else, converted and stretched: it stays
without a surface and keeps its four nodes, on the kernel before and now.
On the kernel before the model stops at its first run, "6 of 6 faces
without a surface". `run_tests.py`, `nurbs mesh ...` (8 rows, last in the
collection): the same four shapes through Part (`transformGeometry`,
`tessellate`, `toNurbs`). They were not run on the kernel before, which
does not get past them.

## The optimal box of a surface is not short (`c980a9ff89`, 2027-01-02)

**Symptom.** `BRepBndLib::AddOptimal` gives a ball r 5 stretched (1, 2, 3)
along the axes, which is 10 x 20 x 30 about the origin, a box from x
-4.956576: 0.043 short on one side. Turned a quarter about Z before the
stretch it is y that is short (-9.913151). The official 8.0.1 does the same.
Found through FreeCAD: OpenSCAD's projection made its cutting plane from
that box and lost a sliver of the section (area 157.003 for 157.080).

**Cause, traced** (by replaying the routine with prints). The optimal box
of a spline, Bezier or general surface (`GeomBndLib_BSplineSurface`,
`_BezierSurface`, `_OtherSurface`, `BoxOptimal`) takes least and greatest
over a grid of samples and the midpoints between them, and then starts a
search for the true extreme around every grid point whose value is within
the largest midpoint deflection of that extreme. "Within" was "less than".
On the stretched ball (18 x 12 samples) the least x is a midpoint value, its
two neighbours on the grid have the same value, so they are exactly the
deflection away, and that deflection (0.1018) is the surface's largest: no
point qualifies, no search is started on that side. The other side lies on
the seam, where four points qualify, and comes out 5.0.

**Fix.** The comparison takes in the deflection itself, to the tolerance
(`value - extreme < deflection + tolerance`), in the three surface
routines. It can only start searches that were skipped: a box can come out
larger by it, not smaller. Private sources, no header.

**Cases.** `models/optimal_box_surface.cpp`: the ball, exact; 2000 spline
surfaces (ball, ring, cylinder, cone, stretched along the axes and stretched
turned, 200 each; 400 free surfaces through random points) against 300 x 300
of their own points; 200 symmetric Bezier domes; 200 offset surfaces of
balls along the axes (the general routine); 200 extruded arches. The kernel
before: the ball short by 0.043424; 78 of the 2000 short, all of them balls
along the axes, by up to 0.43% of the size; 28 of the 200 domes, by up to
0.78%; offsets and arches not short. Now none. `run_tests.py`, `optimal box
...` (2 rows): the ball and the ball turned a quarter, through Part.

**Not changed, and why.** The same comparison stands in the curve routines
(`GeomBndLib_SplineHelpers.pxx`, `_OtherCurve`, `_OtherCurve2d`). 2000
circles stretched along the axes, whole and as symmetric arcs, and 200
random spline edges: none short; they are left as they are. For the general
surface routine no short case is known either (the 200 offsets); it is
changed with the two others because it is the same loop.

