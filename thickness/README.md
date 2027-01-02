# MakeThickSolid / offset regression tests

Regression suite for the fork's `BRepOffset_MakeOffset` ("MakeThickSolid") fix
chain -- the code that makes thickness/offset work on shapes with **concave
removed faces**, which upstream OCCT does not support. The chain rewrites
loop building (`BRepAlgo_Loop`), offset-edge intersection
(`BRepOffset_Inter2d/3d`) and face rebuilding (`BRepAlgo_FaceRestrictor`),
and has a history of fixing one model while breaking another; this suite
pins down both the fixed models and the known remaining breakage.

## Running

Any FreeCAD build linked against this OCCT tree:

```
FreeCADCmd tests/fork/thickness/run_tests.py
```

The suite runs with FreeCAD's shape values unfrozen (`ImmutableShapeValues`
off), as any build that does not freeze them runs: a frozen input is
protected by copy-on-write from an algorithm that edits it, and the suite
must see such an edit. `THICK_FREEZE=1` runs it frozen. `THICK_FIX_LEVEL=<n>`
runs it at the fork's offset fix level n (`BRepOffset_SetFixLevel`,
`../fix_level.py`), which FreeCAD sets on objects made from now on; a case
with a level of its own (`fix_level=`) runs at that one. Run it at 0 and
at the latest level. Every case also
checks that its input comes back as it went in (valid, the same volume, no
tolerance grown).

Exit code 0 = no regression (every expected-pass case passed). Known-broken
cases are marked `XFAIL` in the script; when one starts passing the suite
prints `UNEXPECTED-PASS` -- promote it to `pass` with its reference volume and
update this file.

Reference volumes were captured on `LinkVibe-801` after the fixes listed
below, cross-checked against the 7.7.2 `LinkVibe` branch (identical to
4 decimals for the document cases), and are stable across runs.

## Document cases (captured user models)

Each `models/*.FCStd` comes from a reported issue. The test forces a full
recompute and requires every feature to produce a valid shape with the
reference volume.

| Case | Model | Issue | What it covers |
|------|-------|-------|----------------|
| `issue1_ellipse_thickness` | PartDesign Pad of an ellipse profile + Thickness | realthunder/OCCT#1 | MakeThickSolid on an elliptic-profile pad: exercises the concave-face loop rebuild (`BRepAlgo_Loop` cut/const edge classification) |
| `issue2_broken_loft` | PartDesign AdditiveLoft (ring sketch -> rectangle) | realthunder/OCCT#2 | Thrusection regression guard: the fork reverts upstream 4607bd0747f (`myPercent` 0.01); the loft breaks if that revert is lost |
| `issue3_pad_thickness` | PartDesign Pad + Thickness | realthunder/OCCT#3 | MakeThickSolid producing hollow walls from a padded profile (volume reference detects silently-wrong results, e.g. non-hollowed solid) |
| `issue4_revolution_thickness` | Part Revolution (quarter revolve, two sphere caps) + Thickness, planar faces removed | realthunder/OCCT#4 | Offset of periodic faces: sphere caps with **degenerated pole edges** + seam handling. Historically: 7.7.2 produced an invalid solid; the 8.0.1 port initially threw `StdFail_NotDone` (hash-order nondeterminism); both fixed on `LinkVibe-801` -- result must now be a fully valid single-shell solid |

`issue2_broken_loft` also broke -- volume 2055.8 -- while FreeCAD built
sketch edges on reversed curves (2026-08-23 to 2026-09-30, fixed there,
FreeCAD docs/TransactionLog.md sec 27.87): the ring's radii come from the
ends of an external edge, which came in reversed.

Fix history for these (branch `LinkVibe-801`):
- `1789444318` -- port of the 7.7.2 MakeThickSolid fix chain to 8.0.1
- `756262b692` -- deterministic wire nesting in `BRepAlgo_FaceRestrictor`
- `933803af41` -- hash-order determinism (`myCutEdges`/wire-set iteration) + latent-bug fixes (`AsDes::Replace(x,x)`, vertex chain compression, `Bubble` dedup, `GetCenter`, unguarded `MakeWire`)
- `72aae3644f` -- degenerated pole edges re-embedded into the wire crossing the singularity (turns issue4 from invalid to fully valid)

## Programmatic cases (plain solids -- the "don't break normal thickness" guard)

The fix chain used to break thickness on ordinary solids. These cases build
primitives in-code (no model files) and hollow them removing **one face at a
time**, both outward (`+1`) and inward (`-1`), with mode=Skin, join=Arc:

- `cyl_*` -- `Part.makeCylinder(4, 20)`: Face1 = lateral (has a seam edge),
  Face2 = bottom, Face3 = top.
- `hole_*` -- `makeCylinder(5, 10).cut(makeCylinder(2, 10))`: Face1 = outer
  lateral, Face2 = bottom, Face3 = top, Face4 = hole lateral (reversed
  orientation, seam edge).

The case names are older than a look at the faces: `makeCylinder` puts its
top (z = height) at Face2 and its bottom at Face3, so `*_bottom_*` removes the
top. The names are kept.

Status on `LinkVibe-801` (2026-10-01):

| Case | Status | Symptom |
|------|--------|---------|
| `cyl_*_out/in` (top, bottom), `hole_*` (all eight) | PASS | |
| `cyl_side_out/in` (remove lateral face) | PASS since sec 11 | was `StdFail_NotDone`, upstream too: not the seam but the caps left in two pieces (`BRepOffset_NotConnectedShell`). Now a compound of two discs, see "Faces left in pieces" below |

Six of these were XFAIL from 2026-08-01 to 2026-09-30 and are fixed (models/Thickness.md sec 2). All six were casualties of the fix chain,
not limits of OCCT: upstream's `BRepAlgo_Loop`/`BRepOffset` (at 91be8c4c71,
built into scratch libraries and preloaded) passes them with the volumes above.
Three causes, all in the fork's `BRepAlgo_Loop`:

- `cyl_bottom_in`, `hole_bottom_in`: on a periodic face the seam wire replaced
  the closed-edge wires found before it, but the search found the other
  closed edge again afterwards and kept it as a wire of its own -- the inner
  wall came out with wires [1, 3, 1] and the floor went missing. A wire made
  only of a seam wire's edges is now dropped.
- `hole_outer_*`, `hole_inner_*`: a removed cylinder leaves a wall at each
  end, each closed by its own piece of the seam; `FindLoop` allowed one seam
  wire per face, so the second wall was built from two bare circles. Two
  seam wires may now share a face if they share no edge.
- (found by the wider sweep) the concave-face pass in `Perform` rebuilt the
  const edges as FORWARD copies whenever their count changed, so a closed edge
  lost its orientation and the seam wire closed on two circles running the
  same way (`pocket_bottom_in`).

The 2026-08-01 leads (`TrimEdge`'s end-vertex skip, `ContextIntByArc`'s
second `UpdateVertex`, the `Inter2d::Compute` pair skip, `WireInfo`'s
orientation-blind equality) were not the cause of any of these and are
unverified.

## Regression cases from the upstream comparison (2026-09-30)

A sweep of 712 thickness runs -- 16 solids, every face, +-1, intersection
on/off, Arc/Intersection join -- against upstream's libraries found the fork
worse than upstream in 144 runs and better in 51, counting as right only a
valid closed solid whose volume is plausible for a skin (upstream returns the
input unhollowed in places, a valid solid that is wrong). After the fixes of
sec 2: worse in 26, better in 53, and in 36 more the fork throws where
upstream returns a wrong solid without a word. Cases added for each cause:

| Case | Model | What it covers |
|------|-------|----------------|
| `ellipse_*` | a single closed ellipse edge, extruded | the offset of an ellipse is a closed B-spline that is not periodic; `ExtentEdge` stretched it 100 lengths past its ends (points at 1e34): the top came back unhollowed, the bottom as two shells |
| `pocket_bottom_*` | cylinder with a blind pocket in its top | the const edge orientation (inward), and the re-found closed edge (outward) |
| `boxhole_hole_*` | box with a through hole, the hole removed | two seam wires on one face |
| `pocket_inter_join_no_crash` | box with a pocket, inward, intersection on, Intersection join | `BuildSplitsOfTrimmedFaces` never sets the trimmed-to-infinite edge map and `UpdateIntersectedEdges` dereferenced it (upstream code, reached only with the fork's edges); still invalid, as upstream's result is |

## Concave corners and removed faces, Arc join (2026-09-30, sec 3)

| Case | Model | What it covers |
|------|-------|----------------|
| `lbox_arm_end_out`, `tshape_arm_end_out` | L-box, T: the end face of an arm, outward | past a concave corner the arc face along one edge is cut by the arc of the next; the corner piece beyond the cut, closed by the arc's own end, came out as a face of its own (the loop keeps every piece of an edge). A wire through a piece beyond the edge's own span now loses to a rival that stays inside |
| `pocketbox_wall_out` | box with a pocket, a pocket wall, outward | the same; no reference volume (upstream's result is invalid) |
| `tshape_bar_top_out` | T: the bar top beside the post (a concave removed face), outward | the removed face's stretched edge ran on along the back of the T and a piece of it lay on an arc face's tangent line (dropped now), and a corner sphere met before the face that renewed its edge kept the old one (faces are gone over again). Upstream fails it; the reference is the fork's own |

## Inward, intersection mode, the Intersection join (2026-09-30, sec 4-5)

| Case | Model | What it covers |
|------|-------|----------------|
| `tshape_bar_top_in` | T: the concave bar top, inward | the stretched removed face crossed the far end wall's inner edge above the bar's inner top, and the crossing counted as that edge's own end; the corner above the bar's inner arc came out as a face of its own. Worked out by hand (upstream fails it) |
| `lbox_top_inter_join_*`, `tshape_back_inter_join_*` | L-box top, T back; intersection on, Intersection join | an edge two faces share was trimmed twice (an indexed map's `Add()` is never 0) and the second pass cut the section short. Upstream's volumes |
| `conehole_bottom_inter_in` | cone with a through hole, bottom removed, inward, intersection on | a circle running round the hole's offset beyond the seam's span came out as a face of no area. Worked out by hand, = upstream |
| `tshape_bar_top_right_join_in`, `pocket_floor_join_*` | Intersection join, intersection off | the thick solid came back inside out (the quilt's shells met in an order that turned them); now oriented by classification |
| `blindhole_floor_join_*` | box with a blind hole, the floor removed, Intersection join | the floor meets the wall at a concave edge; the section on the wall's offset was the wrong way round. Worked out by hand |
| `lbox_notch_wall_inter_join_out`, `tshape_post_wall_inter_join_in`, `pocket_wall_inter_join_in` | concave removed faces, intersection on, Intersection join | the splits of the offset faces left the rim uncut; such shapes are built as with intersection off |
| `filletbox_end_*`, `filletbox_side_*` | box with its vertical edges filleted, an end or side face removed (Arc join) | the removed face is tangent to the fillets, whose offsets never meet it (inward) or meet it far round the cylinder (outward, a lip). A tube round the tangent edge closes the gap, turning into the removed face, and outward an eighth of a sphere closes each corner with the top and bottom edges' tubes (sec 6). Worked out by hand (Steiner for outward) |
| `filletbox_fillet_*` | the same box, a fillet removed (Arc join) | the removed face is curved: the tubes and corners are built on its cylinder; the loop on that periodic surface kept a dozen wires and now walks the angles, its edges lying within one period; inward a piece of the floor's offset cut off by the cylinder's circle hung on the shell and is dropped (sec 8). Worked out by hand |
| `case5829_fillet_in` | `models/case5829_fillet.brep`: FreeCAD's PartDesign case 5829, a box filleted all round at 8 with a wedge on its back, as filleted with every corner plate held tangent; the large face removed, inward (Arc join) | 19564.4844. The corner vertices have tolerances up to 0.058, and two walls not yet cut back meet 0.38 from the vertex they share at a fillet's end. `BRepAlgo_Loop`'s crossing vertices (planar faces) looked for a vertex where it stands, not where it sits on the edge, and planted a second one at its parameter: the wall had no wire, the offset no face. The same solid as the kernel fillets it today (creased corner plates, `SetPlateG0Fallback` at its default) is not in the suite: no version of the offset thickens it |
| `filletbox_*_join_*`, `filletbox25_fillet_join_*` | the same box, an end, side or fillet face removed, Intersection join (a fillet of 2.5 too) | that join builds no tubes: the neighbour's offset ran round its cylinder into a lip (outward) or never met the removed face (inward, unhollowed). The gap is closed with the tube's sharp counterpart -- a strip of the neighbour's tangent plane a thickness into the removed face, offset with it, and a wall square to the removed face at its far edge; cubes at the corners (sec 9). Worked out by hand |

## A cavity sealed below the removed face (2026-10-01, sec 10)

| Case | Model | What it covers |
|------|-------|----------------|
| `conehole_top_in_sealed_*` | cone with a through hole, top removed, inward, all four modes | the wall is 1.4 thick at the top and the inner offsets cross at z=6.485: no cavity reaches the removed face. The right result (the user's choice) is two shells: the input's skin, the top kept, and a closed void. The loop let the band above the crossing take the crossing circle from the cavity's band below it; the cavity's band is built now, from the seam's pcurves, and a thick solid whose offset faces all close up is the skin and its voids. With intersection off the two offsets were never intersected; walls beside a removed face too thin for it are built with intersection on. Hand values: skin 471.2389, void 112.9243. Upstream's intersection mode gives this; its default mode is invalid |
| `conehole_bottom_in`, `conehole_bottom_join_in` | the same cone, bottom removed, inward, intersection off | the same crossing near the top face, never intersected: the cavity ran on to z=7, a sliver inside out, "valid" and 0.761 too much. Built with intersection on now. Worked out by hand |

The 712-run sweep against upstream after these: the fork right in all 150
runs of every mode (upstream 106-112, counting the sealed void right),
worse than upstream in no run.

## Faces left in pieces, and a short wall (2026-10-01, sec 11)

`BRepOffset_MakeOffset::CheckInputData` refuses a shape whose faces that stay
fall apart into pieces sharing no edge once the removed faces are gone
(`BRepOffset_NotConnectedShell`), upstream too. `MakeThickSolidByPieces` now
makes each piece a thick solid of its own -- the shape with the other pieces
removed as well -- and returns their union: a compound of solids, fused where
they overlap; one solid left is returned as it is. The pieces' history is
merged, so `Generated`/`Modified` answer as for one shape (FreeCAD's element
names carry `THK`). A piece that is not one valid closed shell of positive
volume refuses the whole, as before: a pocket's walls and floor, with the
outside of the shape removed around them (a blind hole's top removed), did
not come out right, and their union would pass for an answer (sec 13
below).

Making the short cases right needed a fix of its own, in `BRepAlgo_Loop`:
keeping only the bottom of a box shorter than twice the thickness, inward,
the loop split each removed side at the bottom's offset and kept the piece
nearer an end of the side's edge -- above the offset there. Now the piece
from the end on a const edge (the face that stays) is kept when only one end
is; otherwise the nearer end's, as before. The thick solid had come out as
the box with the plate's complement as a void (sec 10's sealed cavity)
and, before that, with an empty shell; upstream is right.

| Case | Model | What it covers |
|------|-------|----------------|
| `cyl_side_*` | cylinder, side removed (Arc join, intersection off and on) | two discs of 16 pi, a compound |
| `box_sides_*` | box 10 x 10 x 20, four sides removed | two plates of 100 |
| `ring_walls_in` | cylinder with a hole, both walls removed | two rings of 21 pi |
| `short_cyl_side_in` | cylinder 1.5 high, side removed, inward | the discs overlap and fuse: the whole cylinder, 24 pi |
| `short_box_bottom_in*`, `short_cyl_bottom_in` | box and cylinder 1.5 high, everything but the bottom removed, inward | the loop's piece above the offset; a plate, one shell |

The sweep: the 150 runs of every mode in scope are unchanged. Of the runs out
of scope -- a face whose removal leaves pieces -- the cylinder's, the cone's and
the elliptic pad's side, Arc join, are answered now, by hand: 2 x 16 pi; the
frustum slabs 84.58 + 10.36 = 94.94 outward and 72.80 + 15.07 = 87.87 inward;
2 x 50 pi. The pocket shapes (`boxhole2` Face3 and Face7, `pocket` Face3,
`cylpocket` Face2, `cylboss` Face2) stay refused.

## The Intersection join with one face left (2026-10-01, sec 12)

Where one face stays beside the removed ones -- a cylinder down to its top, a
box down to its bottom -- the Intersection join threw `BRepAlgo_Image::Bind`
in `BuildOffsetByInter`: the fork puts the removed faces in its face list
for the intersections, a removed face already has its own image, and its
enlarged face had been split. A removed face now goes the way it goes when
not split -- its edges recorded, nothing bound. That gave the box's plate,
and the cylinder's cap outward as the whole cylinder: `ContextIntByInt`
takes a removed face's edges from a map, which holds a seam once, where
`ContextIntByArc`'s explorer meets it once each way; given once, the loop on
the side built no band and kept all of it. The stretched seam is recorded
both ways now. Upstream answers these (the cap outward inside out).

| Case | Model | What it covers |
|------|-------|----------------|
| `cyl_cap_alone_join_*` | cylinder, side and bottom removed, Intersection join | the throw, and the seam once: a disc of 16 pi |
| `box_bottom_alone_join_in` | box, all but the bottom removed, Intersection join, inward | the throw: a plate of 100 |
| `cyl_side_join_*` | cylinder, side removed, Intersection join | the pieces of sec 11 with this join, refused until now |

The sweep: in scope unchanged; the cylinder's, cone's and elliptic pad's
side are answered with the Intersection join too, at the Arc join's volumes
(one face to a piece, no edge between faces that stay for the joins to
differ on). The pocket shapes and the torus's face stay refused, NotDone
now instead of `Bind` or `NoSuchObject` thrown.

## Pockets left in pieces (2026-10-01, sec 13)

Remove the face round a pocket's rim and the pocket's walls and floor are a
piece of their own. Two faults kept such pieces refused. A piece was the
shape with the other pieces removed as well, and the removed faces that do
not touch it came back as a shell of their own -- the outside of the box
round the pocket (upstream does the same). A piece is now an open shell: its
faces and the removed faces beside it. Then the removed top's free rim: a
removed face's edges that no kept face shares are stretched and put in its
loop, where an edge between two removed faces belongs; a free one bounds no
material, and the loop closed the stretched square round the hole's rim and
the offset rim, so the wires nested a step off and the ring between them was
never built. Free edges are left out of the loop now (upstream drops them
only because they happen not to chain). And with the Intersection join and
intersection on, the outside's piece threw (`NoSuchObject`) asking the
analysis for the ancestors of the top's free rim, which it does not know.

| Case | Model | What it covers |
|------|-------|----------------|
| `blind_top_*` | box 10 x 10 x 5, a blind hole of radius 2, 3 deep, top removed | outward two solids, 300 + 15 pi + 2 pi / 3 and the pot, 10 pi; inward the pot sits on the floor's plate and they fuse (Arc join, and Intersection join with intersection on). By hand |
| `blind_wall_out_join` | the same, the hole's wall removed | the outside with the hole cut through its top plate, and the floor's plate |
| `blind_pot_shell_*` | the hole's wall and floor and the top as an open shell, the top removed | the free rim alone: the fork gave the pot without its ring outward (invalid) and the hole itself inward; upstream is right |
| `pocket_top_*` | box with a square pocket, top removed | inward the pocket's piece floats in the cavity, two solids |
| `cylpocket_top_out_join`, `cylboss_shoulder_in` | round pocket in a cylinder, boss on one, the face round it removed | 127 pi + 19 pi; 69 pi + 24 pi |

The sweep: in scope unchanged. Every pocket and boss shape is answered now,
in every mode -- `boxhole2` Face3 and Face7, `pocket` Face3, `cylpocket`
Faces 1, 2 and 4, `cylboss` Faces 1, 2 and 4 -- and all 68 runs check by
hand. The torus's face is the one refusal left.

## The input left as it was (2026-10-01, sec 14)

A PartDesign Pad of an arc whose parameters run past 2 pi, under a Thickness
removing the arc's face and the caps, came back inside out on the Windows
box (`issue3_pad_thickness`: Pad -189356.2997, occ-issues `local03`): the
thickness had edited the Pad's shape. The loop's pruning builds a test face
of each wire on the face's own surface from the loop's own edges, some of
them the input's, and ran `ShapeFix_Shape` on it when it was invalid;
ShapeFix shifted the pcurve of a shared edge by a period, on that surface --
the input face's own pcurve. Reached since a periodic face whose edges lie
within one period takes the plane path (sec 8). ShapeFix now works on a
copy. It showed only unfrozen: FreeCAD freezes the values it finds this fork
for, and this suite ran frozen -- it runs unfrozen now, and every case
checks its input.

| Case | Model | What it covers |
|------|-------|----------------|
| `issue3_pad_thickness` | the captured model, unfrozen | the Pad stays valid under the Thickness |
| `sector_outer_arc_input`, `sector_outer_arc_past_period_input` | a ring sector straddling angle 0 padded 27, its outer arc's face and caps removed | the input as it was (inside out before, frozen or not: shapes made in Python are not frozen) |

The sweep, with an input check added: no run alters its input, before the
fix or after, and every line is unchanged -- its 16 solids never cut a
periodic face across its seam.

## Every face removed (2026-10-02, sec 15)

The sweep's last refusal was the torus, its one face removed -- rightly: no
face stays to be thickened. The sphere, a one-face shape too, came back as
the sphere itself, "valid" and unhollowed, and so did a box with all six
faces removed: an answer that is the input. `MakeThickSolid` now refuses
when no face stays (the user's choice).

| Case | Model | What it covers |
|------|-------|----------------|
| `sphere_face_refused_*`, `sphere_face_join_refused_in` | sphere, its face removed | refused; was the sphere back, 523.60 |
| `torus_face_refused_*` | torus, its face removed | refused, as before |
| `box_all_faces_refused_in`, `box_all_faces_inter_refused_out` | box, all six faces removed | refused; was the box back, 600 |

## A face closed at a pole (2026-10-02, sec 16)

On a periodic face the loop builds a seam wire from a closed edge, a piece
of the seam and the closed edge at its far end. Where the seam ends at a
pole the closed edge there is the pole's degenerated edge, which the loop
keeps out of its vertex map: no seam wire was built, and the one circle was
left as a wire of its own, bounding nothing -- a face of no area and an
invalid result, since the chain was ported (upstream is right). The band is
now closed by the pole's edge (`BRepAlgo_Loop::FindLoop`). The rim is closed
in the removed face's plane, so the volumes are differences of sphere caps,
pi h^2 (3R - h) / 3; the cone's is worked out in `models/Thickness.md`,
"Sec 16".

| Case | Model | What it covers |
|------|-------|----------------|
| `dome_flat_out/in`, `dome_flat_join_out`, `dome_flat_inter_in` | half a sphere of radius 5, flat face removed, 0.5 | 86.6556 out, 70.9476 in; was invalid, 216.5455 and 231.5055 |
| `bowl_flat_out` | the lower half | the pole below: 86.6556 |
| `cap_flat_in` | the sphere above latitude 30 | 33.6412; was invalid, 71.3403 |
| `segment_flat_out` | the sphere below latitude 30 | 127.8890; was invalid, 387.9306 |
| `cone_base_out`, `cone_up_base_out` | cone with its apex, radius 4, height 6, base removed | 52.4095, the apex rounded; was invalid, 62.5293 |

The cone inward and half a dome, found beside these: the next section.

## A cone with its apex, half a dome, a split box (2026-10-02, sec 17)

`models/Thickness.md`, "Sec 17", has the causes and the hand values.

| Case | Model | What it covers |
|------|-------|----------------|
| `cone_base_in`, `cone_up_base_in` | cone with its apex, base removed, inward 0.5, Arc join | 38.8428; threw (`BRep_Builder::Infinite parameter`, `NCollection_DataMap::Find`): the edge at the offset cone's new apex had an infinite range |
| `cone_*_base_join_in/out` | the same, Intersection join | 38.8428 and 52.4563; apex down the cone came back unhollowed, 100.5310 |
| `halfdome_bottom_out/in`, `halfdome_bottom_join_in` | a quarter ball, bottom removed | 66.1779, 51.3127; outward threw (`BRepAlgo_Image::Bind`), the Intersection join threw |
| `halfdome_side_out/in`, `halfdome_other_side_out` | one of its two coplanar side faces removed, Arc join | 79.7628, 58.8944; were invalid |
| `splitbox_top_piece_out/in` | a box fused of two, one piece of its top removed, Arc join | 417.3038, 274.7124: right before, pinned here |
| `*_not_the_input`, `*_not_the_box` | the Intersection-join cases below | refused; the split box came back whole, 480 |

The five cases this section left known broken are answered in the next.

## Coplanar pieces, a wall on a sphere, a sphere round its pole (2026-10-02, sec 18)

`models/Thickness.md`, "Sec 18", has the causes and the hand values.
No case of these is marked `XFAIL` any more.

| Case | Model | What it covers |
|------|-------|----------------|
| `halfdome_other_side_in` | a quarter ball, the second of its two coplanar sides removed, inward, Arc join | 58.8944; was invalid: the wire round what was cut away, through the removed side's meridian stretched past the pole |
| `splitbox_top_piece_join_*`, `_inter_join_*`, `splitbox_top_other_piece_join_*`, `splitbox_side_piece_join_*` | a box fused of two, a piece of a face removed, Intersection join | 440 / 276, 420 / 264, 448 / 280; were refused (upstream: the box back): the wall intersected twice, coplanar pieces intersected with each other's neighbours, one section edge shared by three faces |
| `splitbox_end_join_*` | the same, an end face removed | 400 / 264: no removed face beside a coplanar one, the joint alone |
| `topsplit_top_piece_join_*` | a box with its top only in two pieces | 440 / 276: the face at the joint's end is one face |
| `halfdome_side_join_in`, `halfdome_other_side_join_in`, `halfdome_side_inter_join_in` | the quarter ball, a side removed, Intersection join, inward | 59.1071; were refused: the wall's end edge on the sphere was never intersected, and the removed side's section was the half circle beyond the pole |
| `halfdome_bottom_join_out`, `_inter_join_out`, `halfdome_side_join_out`, `halfdome_other_side_join_out` | the same, outward | 67.0206, 81.7345; were refused: the offset sphere has to run round its pole, and is put on the same sphere with its axis turned |
| `lune_side_join_*`, `eighth_ball_*_join_out`, `dome120_*_join_*` | a quarter ball on its side (both poles), an eighth of a ball, a third of a dome | the turned axis on other faces at a pole: 67.0206 / 51.3127, 46.7279, 53.3701 / 57.4660 / 41.2951 |
| (`halfball_side_join_refused_*`, until sec 20) | half a ball cut through both poles, a flat half removed, Intersection join | was refused: no axis is clear of its outline, and the wall built outside its band was a valid solid that is not the skin (111.2647 for 113.0909). Answered since sec 20 (`halfball_flat_join_*`); a wall outside its band is still refused |

## More than half a turn, three tubes at a pole, the sphere removed (2026-10-02, sec 19)

`models/Thickness.md`, "Sec 19", has the causes; the volumes are worked
by `sweep/polehand.py`.

| Case | Model | What it covers |
|------|-------|----------------|
| `dome270_bottom_join_out`, `dome270_bottom_inter_join_out` | three quarters of a dome, bottom removed, Intersection join | 87.3133; came back the input, 196.3495: the sphere's axis was turned off a face of half a turn at most |
| `dome270_side_join_out/in`, `dome270_other_side_join_*` | a side removed, Intersection join | 113.7486, 83.7681; refused: on the turned sphere the old pole's edge kept the two meridians apart |
| `dome270_side_in`, `dome270_other_side_in` | a side removed inward, Arc join | 83.7681; invalid, or refused: the piece of the stretched meridian past the pole kept a pcurve off the sphere's range |
| `dome270_side_join_out_thick` | a side removed outward at a thickness of 1 | 260.9367; a valid solid on the wrong side of the kept face, 89.196: the turned sphere grown too little |
| `eighth_ball_bottom_out`, `dome120_bottom_out` | an eighth of a ball, a third of a dome, bottom removed outward, Arc join | 45.5612, 52.4334; refused: no piece of sphere where three tubes meet at the pole |
| `dome120_side_in`, `dome120_other_side_in` | a third of a dome, a side removed inward, Arc join | 41.2951; refused: the other side's offset extended to the far crossing |
| `eighth_ball_sphere_*`, `dome120_sphere_*`, `halfdome_sphere_*`, `lune_sphere_*`, `dome270_sphere_*` | the sphere itself removed | the wall on the ball of 5 past the pole, on a turned twin of the removed face: 32.3576 / 33.2167 / 25.7418, 35.2709 / 35.8993, 41.0976 / 41.6307 / 36.6474, 49.5532 / 50.0446 / 47.3132 / 47.5529; outward refused or threw, each one |
| `dome270_sphere_out_thick`, `dome270_sphere_join_out_thick` | the same at a thickness of 1 | 99.0413, 100.7985; threw |
| `halfball_flat_out/in`, `halfball_sphere_in` | half a ball cut through both poles | 111.6001, 88.5482, 39.1390: right before, pinned here |
| `halfball_flat_join_out/in`, `halfball_sphere_out`, `halfball_sphere_join_out` | the same, the modes that need its sphere past both poles | 113.0909, 89.0272, 39.1390; `XFAIL` until sec 20 |

## Half a ball, and a shape that is placed or turned (2026-10-02, sec 20)

`models/Thickness.md`, "Sec 20", has the causes. No case was marked
`XFAIL` after it; sec 21 marks eight, and sec 22 answers them.

| Case | Model | What it covers |
|------|-------|----------------|
| `halfball_flat_join_out/in`, `halfball_flat2_join_out/in` | half a ball cut through both poles, a flat half removed, Intersection join | 113.0909, 89.0272; were refused: the sphere, a whole great circle for its outline, is now cut along its equator first (`MakeThickSolidOfSplit`) |
| `halfball_sphere_out`, `halfball_sphere_join_out`, `halfball_sphere_join_in` | the same, the sphere removed | 39.1390; outward refused or threw: the removed face is cut along a meridian into two lunes, each with a twin |
| `luneball_spheres_*` | the half ball with its sphere in two lunes already, both removed | 39.1390; outward invalid (a twin's pcurve ended where the edge did; a crossing before an edge's start was lost), inward a segmentation fault (a section's block without an edge) |
| `eqball_flat_join_out/in`, `eqball_flat_out/in` | the half ball with its sphere in two domes already, a flat half removed | 113.0909 (threw), 89.0272 (a valid solid of 90.2265: the equator's pcurve on the turned sphere 0.23 off its curve); 111.6001 and 88.5482 with the Arc join, right before |
| `placed_cyl_side_pieces_out`, `placed_cyl_top_in_after`, `placed_cyl_top_out_after` | a cylinder under a location: its side removed, then its top, on the same shape | 2 x 25.1327, then 89.9281 and 110.4400; the first left two of the input's vertices at a tolerance of 8.5, and the second was a valid solid of 272.73: a seam's second pcurve checked without the edge's location |
| `placed_dome_flat_*`, `placed_cone_base_*`, `placed_coneup_base_out`, `placed_halfdome_*`, `placed_dome270_side_join_out`, `placed_halfball_*` | shapes with a pole under a location | their plain volumes; were refused (a pole not known for one), or the cone's offset ran to the apex before the move, or the apex circle's normal was no vector |
| `turned_filletbox_fillet*_out`, `turned_filletbox_fillet_in`, `placed_filletbox_fillet_out` | the filleted box turned in space, a fillet removed | 405.9034, 267.0193; outward a valid solid of 459.398 or refused: the corner arc on the cap was taken from a section whose lines join elsewhere once the shape is turned |
| `halfcap_*`, `turned_halfcap_*`, `placed_halfcap_*` | half of a sphere's cap above latitude 30: the sphere, the bottom, a side removed inward | 19.2316, 22.0431, 28.8642; turned or placed, the sphere removed was refused (Arc) or a valid solid of 8.126 (Intersection join): a whole circle of section lost the piece its own vertex lies in, and a section was turned by its far side |
| `bullet_side_join_out`, `turned_`, `placed_` | a dome on a cylinder, the cylinder removed outward, Intersection join | a disc of 39.2699 and the dome's skin, 61.4616; turned, 151.12: of two section circles as near as each other the first found was taken |

## A rim in two arcs, and the half ball with one disc (2026-10-02, sec 21)

`models/Thickness.md`, "Sec 21", has the causes. Eight cases were
marked `XFAIL`, each with the volume it should give; sec 22 answers all
eight.

| Case | Model | What it covers |
|------|-------|----------------|
| `dome2_flat_*` | half a sphere with a seam, its rim in two arcs, the flat removed | 86.6556, 70.9476; with the Arc join an invalid solid of 240.68 / 247.66, upstream right: the band between seam and rim was only built on a rim of one closed edge. The face is walked in (u, v) with its seam |
| `dome2_sphere_*` | the same, the sphere removed | 39.1390; invalid, or threw with the Arc join: both arcs of the flat's rim were replaced by one half of the section circle, and a stretched seam's piece had its pcurves the other way round |
| `dome2f_sphere_*` | the same with its flat in two halves | 39.1390; threw with the Arc join: the section circle was cut by the line between the halves at the one point it starts on |
| `halfball1_disc_*`, `halfball1_sphere_*` | half a ball cut through both poles, refined: one disc for its flat | 86.6556, 70.9476, 39.1390; the Intersection join with the disc removed hung, then was refused; the sphere removed was refused outward and with the Arc join. Its sphere is put on one turned onto its middle (`TurnHalfSphereOntoMiddle`) |
| `cutball_*` | the same from a cut by a box: a compound of one solid | the same volumes; refused, the compound not being looked at |
| `placed_halfball1_*`, `turned_halfball1_*` | the same under a location, and turned in space | the same volumes |
| `ball270_sphere_in`, `ball270_sphere_join_in`, `ball240_sphere_join_in` | a ball wedge from pole to pole on three quarters and two thirds of a turn, the sphere removed inward | 41.0978, 41.6307, 40.5784 |
| `ball270_sphere_out`, `ball270_sphere_join_out`, `ball240_sphere_out`, `ball240_sphere_join_out`, `ball240_sphere_in`, `ball150_sphere_out` | ball wedges, the sphere removed | `XFAIL` until sec 22: 36.6474, 37.6996, 39.7919; refused. `ball240_sphere_in` gave 40.4447 all along, which is right: its hand value of 39.9613 was wrong (sec 22) |
| `luneball_flat_join_out/in` | the half ball with its sphere in two lunes, a flat half removed, Intersection join | 113.0909, 89.0272; refused, and inward a valid solid of 182.21: faces of one sphere with one thing done to them are joined first |
| `eqball_spheres_*` | the half ball with its sphere in two domes, both removed | 39.1390; refused or invalid but for inward with the Intersection join: the same |
| `dome2f_flat_join_out/in` | the dome with its rim in two arcs and its flat in two halves, one half removed, Intersection join | `XFAIL` until sec 22: 113.0909, 89.0272; refused, the wall between the halves outside its band |

## The rest of the ball, a sphere on another axis, and an edge in pieces (2026-10-03, sec 22)

`models/Thickness.md`, "Sec 22", has the causes. No case is marked
`XFAIL`.

| Case | Model | What it covers |
|------|-------|----------------|
| `ball270_sphere_*out`, `ball240_sphere_*out`, `ball150_sphere_*out`, `placed_ball270_sphere_out`, `turned_ball240_sphere_join_out`, `turned_ball150_sphere_out` | ball wedges, the sphere removed outward | 36.6474, 37.6996, 39.7919 (Arc) and 39.8071 (Intersection); refused. The thick solid inward of the rest of the ball |
| `ball240_sphere_in` | the same inward, Arc join | 40.4447, right before: `sweep/polehand.py` took the missing wedge of a reflex wedge for a quadrant, right at 270 degrees only, and gave 39.9613 |
| `dome2f_flat_*`, `placed_dome2f_flat_join_in`, `turned_dome2f_flat_join_out` | the dome with its flat in two halves, one half removed | 113.0909, 89.0272 with the Intersection join, refused; 111.6001, 88.5482 with the Arc join. The dome is put on the axis through its rim's ends: the half ball |
| `boxsplit_e1_*`, `placed_boxsplit_e1_f1_out` | a box with a vertex at the middle of an edge, a face beside it removed | the box's 177.6136, 181.5, 147.5, 170.8282, 142.5; refused or the box itself back, where upstream is right with the Arc join. The pieces are joined |
| `cylsplit_rim_*`, `cylsplit_seam_*` | a cylinder with a vertex on its top circle, on its seam | 110.4400, 89.9281, 111.9192; invalid. Its side removed with the seam in two: two discs of 25.1327, as the cylinder's |
| `halfdomesplit_rim_*`, `conesplit_seam_*` | half a dome with a vertex on its rim, a cone with one on its seam | 36.6474, 67.0206, 58.8944; 52.4095, 38.8428. The half dome's sphere inward with the Arc join was an invalid solid of 130.90 |
| `ball270split_sphere_*`, `turned_ball270split_sphere_join_in` | the 270 degree ball wedge with a vertex on a meridian | 36.6474, 41.0978, 41.6307; wrong every way |
| `axiswedge270_*`, `axiswedge240_*`, `axiswedge150_*` | a ball made on an axis through the middle of its face, cut by the wedge that is missing | the ball wedge's volumes; wrong every way, inward with the Intersection join a valid solid of 264.29 for 41.6307 |

## Two faces of one sphere, one removed (2026-10-03, sec 23)

`models/Thickness.md`, "Sec 23", has the causes and the rule; the hand
values are `sweep/onedome.py`. The Arc join's eight cases were marked `XFAIL`
here and pass since sec 25.

| Case | Model | What it covers |
|------|-------|----------------|
| `eqball_sphere1_join_*`, `eqball_sphere2_join_*`, `placed_eqball_sphere2_join_out`, `turned_eqball_sphere2_join_in` | the half ball with its sphere in two domes, one removed, Intersection join | 91.1786 outward, 74.1857 inward; refused. The kept dome runs on a thickness round the sphere to a wall, a cone from its centre |
| `luneball_sphere1_join_*`, `luneball_sphere2_join_*`, `placed_luneball_sphere2_join_in`, `turned_luneball_sphere2_join_out` | the same in two lunes | the same volumes: the half ball turned a quarter about its flat's normal; refused |
| `eqball_sphere1_out/in`, `eqball_sphere2_out/in`, `luneball_sphere1_out/in`, `luneball_sphere2_out/in` | the same, Arc join | 89.1638 outward, 73.5777 inward; refused until sec 25 |

## A seam in pieces, and the crossing at a negative parameter (2026-10-03, sec 24)

`models/Thickness.md`, "Sec 24", has the causes. No case is marked `XFAIL`.

| Case | Model | What it covers |
|------|-------|----------------|
| `capsplit_seam_*`, `placed_capsplit_seam_f1_out` | the cap above latitude 30 with a vertex at the middle of its seam | the cap's 31.285 and 27.358; an invalid 105.98, or refused. The joined seam is put back on its iso line |
| `bulletsplit_seam_*` | a dome on a cylinder with a vertex on the cylinder's seam | the bullet's 97.2749, 69.8169, 152.629, 130.6379, and its side removed two solids, 93.0859 or 76.8543 and 39.2699; invalid (808.26) or refused |
| `dome270split_e4/e6/e7_f3_out` | three quarters of a dome with a vertex on an edge, a flat side removed outward, Arc join | 111.7391; invalid or refused after sec 23's crossings on a sphere |

## The Arc join between two faces of one sphere (2026-10-03, sec 25)

`models/Thickness.md`, "Sec 25", has the causes, the ruling on the sliver
face and its picture (`pictures/sliver/make_sliver.sh` makes it again). No
case is marked `XFAIL`.

| Case | Model | What it covers |
|------|-------|----------------|
| `eqball_sphere1_out/in`, `eqball_sphere2_out/in`, `placed_eqball_sphere2_out`, `turned_eqball_sphere2_in` | the half ball with its sphere in two domes, one removed, Arc join | 89.1638 outward, 73.5777 inward; refused. The flat's offset is closed by a step between two circles that never meet, an edge of the ball round the tangent edge's end; no sliver face |
| `luneball_sphere1_out/in`, `luneball_sphere2_out/in`, `placed_luneball_sphere2_in`, `turned_luneball_sphere2_out` | the same in two lunes | the same volumes; refused. The line between the flat's halves is cut at the section and both halves have it cut |

## A seam that is none, and a face beyond its tangent edge (2026-10-03, sec 26)

`models/Thickness.md`, "Sec 26", has the causes: the two sec 24 found and
left. No case is marked `XFAIL`. `sweep/survey.sh` runs the two surveys
behind sec 22, 24 and 26 -- a vertex on an edge (`split`) and the solid's
faces in another order (`order`) must change nothing -- over 25 shapes,
plain, `placed` or `turned`; both are clean. `sweep/probe.py` runs one of
their runs and lists the fork's dumps on the way; `models/Thickness.md`,
"Where the chase stands", says what holds and what has not been asked.

| Case | Model | What it covers |
|------|-------|----------------|
| `cutballsplit_rim_*` | half a ball cut from a ball by a box, a vertex on the half of its rim that was the ball's seam | 39.1390, 86.6556, 70.9476; refused. The edge has two pcurves on the sphere and the face runs along it once: no seam, and its pieces are joined |
| `luneball_flatsfirst_sphere1/2_join_out/in`, `turned_luneball_flatsfirst_sphere1_join_out` | the half ball in two lunes, its faces in the order flat, flat, lune, lune; one lune removed, Intersection join | 91.1786 outward, 74.1857 inward; an invalid 87.4583 and 72.4404. The flat's half beside the removed lune built the other half's face a second time, beyond the line between them |
| `luneballsplit_meridian_*`, `luneballsplit_rim_*`, `placed_luneballsplit_meridian_f1_join_in` | the same solid as made, a vertex on the meridian between the lunes or on the rim beside the removed one | the same volumes; refused. Joined, it is the solid in that order |

## #613: a filleted part, its hang, its null object and its cap (2026-10-28)

`../occ-issues/`'s #613: a thickness 2 inward with two faces removed, the
top and bottom of a filleted part (its input is the issue file's stored
Fillet, `models/issue613_fillet.brep`, faces 7 and 16; the document no
longer recomputes to it: its Fillet's edge references are lost). It ran
for ever: a section edge is stretched 100 times its length on its own
curves (upstream's `ExtentEdge`, and the fork's step case beside it,
"enough for analytic edges"), and a B-spline is nothing past its ends --
its pcurve came 2e27 out of its face, and the offset surface evaluated
there tried to shift its point by 1e-9, which at 2e27 does not move it,
so its loop never ended. Fixed: the evaluation gives up when a shift
leaves the point where it was (`0b7bc39ad7`, `Geom_OffsetSurfaceUtils`),
and the stretch stops where the edge's curves end (`a9988e61f8`). Then
`ExtentFace` set two edges' ranges from a pcurve and from vertex
parameters 2e-5 past their B-splines: on a plane the pcurve is made by
trimming the 3D curve to the range, a trim past the end is refused, and
the 2D intersection threw a null object (`5a042c6a55`, the ranges kept to
the curves too; `BRepOffset_Tool::KeepToCurvesDomain`). Then it was
refused: the top (the cap, at the ridge's top, between the ridge's walls,
four blends and the cone at its two ends) was kept whole. The cap is cut
by its neighbours' offsets enlarged; the cone's, its seam 2.1e-8 off where
the circle the cap's plane cuts from it starts, gave no section at all --
a pave filler bug for any whole turn with its seam a hair off
(`59ca72bbcc`, `PutClosingPaveOnCurve`; `../boolean/`, #613). Made now:
10194.8311, every face on the input or 2 inside it. One loose end is left
and allowed in the cases: the inner cone's seam ends where the offset cone
and cylinder meet (z 7.9476 at 2), its vertex at z 8, the corner moved by
the cylinder's normal only (0.0524 at 2, 0.0131 at 0.5). Outward was
invalid (-14917.4397, inside out); made in sec 41.

| Case | Model | What it covers |
|------|-------|----------------|
| `issue613_fillet_top_bottom_in`, `_top_in`, `_top_bottom_in_half` | #613's part, faces 7 and 16 (or 7) removed, -2 (or -0.5), Arc | 10194.8311, 12835.3408, 2647.5510; it ran for ever, then threw, then was refused. A loose end of 0.0524 (0.0131) allowed |
| `issue613_fillet_top_bottom_out`, `_top_out`, `_top_bottom_out_half` | the same, +2 (or +0.5) | 11247.7097, 14889.3719, 2713.3574; invalid before sec 41. The same loose ends allowed |

## #363: a groove across a cylinder's end (2026-10-28)

`../occ-issues/`'s #363, Thickness001: a thickness 1 inward of a Pad
(a cylinder r 25.81 with a chamfered top) cut by a half cylinder r 10.06
along y, its axis on the bottom's plane -- a groove across the bottom --
with both bottom faces removed, the Arc join and no intersection
(FreeCAD's Thickness as it comes). Its input is the document's base,
`models/issue363_thickness001_base.brep`, faces 3 and 5. It was invalid,
and so was the plain top removed; upstream (7.6) the same. Two faults,
both in `BRepOffset_Inter3d`.

The side meets each face of the groove at both of the groove's ends, and
the bottom in two arcs where the side's seam splits the bottom's: two
faces that share two edges apart. `ConnexIntByArc` intersected each pair
of offset faces once, for the first of their edges, and `Inter3D` kept the
piece of the section nearest that edge; the other end was never
intersected, the side's offset had nothing to close it there and was cut
off at its top. The top removed: invalid, the inside dropped. Now every
edge the two faces share is given (`5525e72804`, an `Inter3D` that takes
several), and the piece nearest each kept: the top removed is valid, at
the volume the intersection mode gives.

With a bottom removed, the side's arc on it is offset onto the side's
offset and stretched round the whole circle (`ExtentEdge`), to reach
whatever it is to be cut by. Two such arcs on one circle -- both bottoms
removed, or a bottom whose arc the side's seam splits in two -- gave two
whole circles lying on each other, and the side's loops were made of the
slivers between them: refused, or invalid. Arcs of one circle on one
offset face now share it (`0c1693fb61`, `ShareTurns` in
`ContextIntByArc`): each is stretched to the middle of the gap on either
side of it, to a vertex the arc beyond it takes too. Thickness001 is
valid: 5496.0504 (the groove's walls cut by booleans give the same to
1e-5), and 5816.1031 outward; a bottom alone, the seam's or the other,
5600.67 and 5600.58 on the radius 5 groove; both bottoms outward, which
the fork refused, 5749.5607 as upstream gives.

Still wrong then: the groove a single face whose own seam lies on its edge
with one bottom, the other bottom removed -- valid and wrong (2142.0698 for
5600.58 on the radius 5 groove; the issue's own left bottom, -3798.5363,
inside out: its groove is such a face). Made since, sec 36 below. And
Thickness001 with the Intersection join is invalid (refused since sec 37,
which makes a step cut off the side right with that join).

| Case | Model | What it covers |
|------|-------|----------------|
| `issue363_groove5_top_in`, `_groove10_top_in`, `_groove10_chamfer_top_in`, `_groove5_seam90_top_in`, `_thickness001_top_in` | the groove of radius 5, 10.06 (the issue's), 10.06 under a chamfer, 5 with the side's seam turned 90 deg, the issue's base; the top removed, -1 | 4340.4816, 4344.8435, 4576.7380, 4340.2907, 4576.7701; invalid before (the inside dropped) |
| `issue363_groove5_top_in_inter` | the radius 5 groove, the top removed, -1, intersection on | 4340.4816: the intersection mode, right before too, the reference |
| `issue363_groove5_bottom_in`, `_groove10_chamfer_bottom_in`, `_groove5_seam90_bottom1_in`, `_bottom2_in` | a bottom without the side's seam vertex removed, -1 | 5600.5842, 5933.2710, 5600.3995 |
| `issue363_groove5_seam_bottom_in` | the bottom whose arc the seam splits, -1 | 5600.6746; invalid before |
| `issue363_groove5_both_bottoms_in`, `_groove5_seam90_both_bottoms_in`, `_groove10_both_bottoms_in`, `_thickness001_in` | both bottoms removed, -1 | 4927.3387, 4927.0697, 5403.7097, 5496.0504; invalid, then refused |
| `issue363_groove10_both_bottoms_out`, `_thickness001_out` | both bottoms removed, +1 | 5749.5607, 5816.1031; refused before |
| `issue363_groove5_groove_seam_left_bottom_in`, `_thickness001_left_bottom_in` | the groove a single face with its seam on the right bottom's edge, the left bottom removed | 5600.5842, 5933.2710; valid and wrong before (2142.0698, -3798.5363), until sec 36 |
| `issue363_thickness001_in_join` | Thickness001, the Intersection join | 5495.9827; invalid, refused since sec 37, made in sec 42 |

`models/issue363_groove.cpp` is the C++ driver of both (the groove of
radius 5, 10.06 and 10.06 under a chamfer, the top, both bottoms or the
seam's bottom removed), and `pictures/make_fix_pictures.sh` makes its
pictures (macOS or Linux; the libraries before the first fix linked from
the build's own objects, `../boolean/pictures/mkold.py`).

![#363: the top removed](models/pictures/issue363_groove10_chamfer_top.png)

![#363: both bottoms removed](models/pictures/issue363_groove10_chamfer_bottoms.png)

**Validation** (each fix against the kernel before it, `ca991d3f27` and
`5525e72804`): Part 390 and PartDesign 486 tests OK; thickness PASS=398
XFAIL=4 (with these cases), draft 105, boolean 39; the three draft sweeps
not one result changed; the thickness sweep right in all 928 runs, not one
changed.

## A filleted dome, 2 inward (2026-10-29)

A box (80 x 50 x 40) under a B-spline dome, the dome's four edges filleted
(r 3), the bottom removed, 2 inward, the Arc join: refused, the offset
shell empty. At each corner of the dome two fillets meet in a mitre and
both meet the dome tangentially; their offsets' section ended a hair
outside one of them and was given no edge, and the mitres were never cut.
A pave filler fix (`e9ded0215d`, `../boolean/`, "A section's tangent end at
a corner"): valid, 20254.4308, as booleans give (20254.4292).

| Case | Model | What it covers |
|------|-------|----------------|
| `dome_tangent_corner_in`, `_in_inter` | `../boolean/models/dome_fillet_r3.brep`, face 4 removed, -2; the Arc join, without and with intersection | 20254.4308; refused before |

1 inward is valid now too (10416.5544). Still refused, as before: outward
(the next section), 4 inward (past the fillets' radius), and the dome
itself removed.

**Validation** as `../boolean/README.md` gives it: thickness PASS=400
XFAIL=4, the thickness sweep right in all 928 runs, not one changed.

## A filleted dome, outward (`8097862fb0`, 2026-10-29)

**What was broken.** The same shape, the bottom removed, 1, 2 or 3 outward,
the Arc join: refused (`BRepOffset_UnknownError`), the offset shell dropped
for a free edge. At each corner of the dome the mitre between two fillets
is a crease, convex, and it fades out where both fillets meet the dome
tangentially. The Arc join puts a tube on a convex crease, its section an
arc of the angle between the faces, so the tube closes to nothing at the
dome's corner. `BRepOffset_Offset` makes that end a degenerated edge when
the two faces' offsets share the vertex there -- and they did not.
`MakeOffsetFaces` shares a vertex among the offset faces only where every
edge at it is tangential, and the mitre is not: each fillet's offset made a
vertex of its own at the corner, 1.8e-6 from the other's (the faces 1 to
2e-6 rad off tangent there, within the vertex's tolerance, 1.9e-5). The
tube's end became an edge of no length that no other face shared.

**The fix.** The offset faces also share a vertex where the offsets of it
by every face around it -- the vertex moved along each face's normal by its
offset -- lie within the vertex's tolerance of each other: where the faces
are tangent at the vertex, whatever their edges are elsewhere. A face
whose normal is not defined there (a pole) never counts as meeting. Then
the tube's end is degenerated, a point, and the corner closes.

| Case | Model | What it covers |
|------|-------|----------------|
| `dome_crease_fades_out`, `_out_inter` | `../boolean/models/dome_fillet_r3.brep`, face 4 removed, +2; without and with intersection | 22546.8215 (booleans 22546.8191); refused before |
| `dome_crease_fades_out_1`, `_out_3` | the same, +1 and +3 | 10990.0549 and 34682.8741 (booleans 10990.0527, 34682.8715); refused before |

`models/dome_crease_fades.cpp` runs the three against the volumes booleans
give: the part above z = 0 of the offset of the shape carried down to
z = -10, less the shape. Still refused then: the dome itself removed
(inward since the next section), 4 inward, and the Intersection join
either way (inward since sec 30, outward from fix level 1 since sec 31).

![A filleted dome outward: the tubes close to a point](models/pictures/dome_crease_fades.png)

**Validation** (against the kernel before it, `f80ed3ac78`): Part 390 and
PartDesign 486 tests OK; thickness PASS=404 XFAIL=4 (with these cases),
fillet 815, draft 105, boolean 43; the fillet and draft sweeps not one
result changed; the thickness sweep right in all 928 runs, not one
changed.

## A filleted dome, the dome removed (`6004240f16`, 2026-10-29, sec 34)

**What was broken.** The same shape with the dome itself removed, 0.5, 1,
2 or 2.5 inward, the Arc join: refused (`BRepOffset_UnknownError`), the result
the input itself, unhollowed. The dome meets each fillet tangentially, and
a removed face tangent to its neighbour along an edge is closed by a tube
round the edge (`ToContext`, the filleted box's sec 6); none was built here,
and four faults lay behind that one:

1. The edges were not taken as tangent. The dome and its B-spline fillets
   meet 2e-6 rad off, and the test was the angular precision (1e-12) where
   the analysis works to the angle the tolerance allows over half the offset
   -- which `TreatTangentCaps`, the Intersection join's counterpart, already
   used. Now the tube's test uses it too (a helper, `analyseTolAngle`).
2. The tube's edge on the dome had no pcurve for two of the four edges: its
   projection onto the dome came back empty, and the edge was never cut into
   the dome. The pcurve is now fitted through the points' parameters on the
   dome, which the intersection that finds them gives anyway (and the same
   for the corner arc on the dome outward, `TangentCornerArcOnCap`).
3. That edge ended where the dome's edge does, short of the dome's next edge
   at each corner (the lines and circles of the box and the sphere cases run
   on): the corner of the rim was never cut off. It now runs on past each
   end until it has left the dome, and a step further.
4. Two tubes meet at a corner of the dome along a curve that should end on
   both tubes' edges on the dome where they cross, and at the vertex both
   tubes start from on the fillets' offsets. It ended 7e-6 off one of the
   edges -- the 2D intersection works to 1e-7 and missed it, and the edge was
   not cut -- and 3e-4 to 1e-3 off the vertex, where the tubes all but touch
   and their section is ill-conditioned. `EdgeInter` (`BRepOffset_Inter2d`)
   now takes an end of one edge lying on the other within their tolerances
   as an intersection (at an end of the other, the two ends meeting), and
   `PipeInter` (`BRepOffset_Tool`) ends the section at a vertex both tubes
   have when it ends that near it (within a thousandth of the tubes' size),
   the end poles of its curve and pcurves moved onto the vertex.
   Where the two touch to within 1e-7 the 2D intersection found nothing on
   purpose, and that stays as it was: a vertex put there broke the wire of
   a half dome's offset.

| Case | Model | What it covers |
|------|-------|----------------|
| `dome_cap_removed_in`, `_in_0_5`, `_in_1`, `_in_2_5` | `../boolean/models/dome_fillet_r3.brep`, face 9 (the dome) removed, -2, -0.5, -1 and -2.5 | 21141.1736, 5536.3514, 10903.6446, 26016.1291; refused before |

The volumes are the rule the tube follows, worked numerically (to about
1e-5): the input less the points more than the thickness from every face
kept -- the input shrunk by the thickness (a closed offset), and the
channel under the dome, the points within the thickness below it and
further than that from its edges (near the dome a kept face's nearest point
is on the dome's edge, the fillets meeting it tangentially). A Gauss-rule
integral over a grid on the dome, it gives 21141.268, 5536.421, 10903.572
and 26016.161 at 1200 x 800; at 600 x 400 it moves by 0.5 (0.11 at 0.5).
`models/dome_cap_removed.cpp` runs the four against those to 1e-4. The mitre between the fillets'
offsets ends up to 1e-3 off the vertex at the dome's corner (1.04e-3 at
0.5 inward: the thinner, the closer to tangent the two cross there), where
the two all but touch; the vertex's tolerance covers it, and the cases allow it, as
for the bottom removed.

Still refused: 3 and 4 inward (the fillets' radius). Outward, which was
refused too, has its own section below ("A filleted dome, the dome removed,
outward").

![A filleted dome, the dome removed: tubes round its tangent edges](models/pictures/dome_cap_removed.png)

**Validation** (against the kernel before it, `047a9e432d`): Part 390 and
PartDesign 486 tests OK; thickness PASS=407 XFAIL=4 (with these cases),
plain and frozen, fillet 815, draft 105, boolean 43; the fillet and draft
sweeps not one result changed; the thickness sweep right in all 928 runs,
plain and frozen, not one changed.

## Two adjacent top fillets, the Intersection join (`779e6acceb`, 2026-10-29, sec 28)

A box with two adjacent top edges filleted, the bottom removed, the
Intersection join: the fillets' offsets meet on an ellipse, which the
filler cut at its origin. At three corners of the four that origin is
where the section crosses the fillet's tangent line with the wall, and the
run-on beyond it was an edge of its own outside the faces, walked out and
back by the loops. `Inter3D` joins such pieces again between elementary
faces (`models/Thickness.md` sec 28).

| Case | Model | What it covers |
|------|-------|----------------|
| `mitrebox_x0y0_join_in`, `_out` | box 10 x 8 x 6, the top edges at x = 0 and y = 0 filleted r2, the bottom removed, Intersection join, -1 and +1 | 228.2242 and 334.7817, worked out by hand; right before too (the ellipse's origin lies off the section) |
| `mitrebox_x0y8_join_*`, `mitrebox_x10y0_join_*`, `mitrebox_x10y8_join_*` | the same at the other three corners | the same volumes; invalid inward and refused outward before |

Still refused then: all four top edges filleted (the next section), and
the filleted dome, with the Intersection join.

**Validation** (against `047a9e432d`): Part 397 and PartDesign 499 tests
OK; thickness PASS=412 XFAIL=4 unfrozen and frozen (FAIL=6 before), fillet
815/1, boolean 43, draft 104 with `new_roof_L_a-30` failing on this box with
the kernel from before as well; the thickness sweep right in all 928 runs,
not one changed.

## A top whose every edge is tangent, the Intersection join (`9e58e47a29`, 2026-10-29, sec 29)

The same box with all four top edges filleted: the top's offset met no
section, was not extended, and kept the edges its offset was made with,
while the fillets' faces were rebuilt with new ones along the same lines --
the shell held each of the top's edges once, refused. A face that meets no
section is extended, and rebuilt, with a neighbour across a tangent edge
that is (`models/Thickness.md` sec 29).

| Case | Model | What it covers |
|------|-------|----------------|
| `roundtop_join_in`, `_out` | box 10 x 8 x 6, all four top edges filleted r2, the bottom removed, Intersection join, -1 and +1 | 217.7906 and 313.2065, worked out by hand; refused before |

Still refused then: the filleted dome with the Intersection join (inward,
the next section).

## The filleted dome inward, the Intersection join (`09d6ab9ac2`, `ad76ead2ad`, 2026-10-29, sec 30)

Two faults. The offset of a tangent edge between a wall and a B-spline
fillet was given a range past the ends of its curve, a B-spline that does
not go there, and came out under a tolerance of 1.87; it goes no further
than its curve now. And at each corner of the dome's top the end of one offset edge was
stored on the next where they cross without a parameter on it, which the
loops threw on; `TrimEdge` keeps the parameter it projected it to
(`models/Thickness.md` sec 30).

| Case | Model | What it covers |
|------|-------|----------------|
| `dome_join_in`, `dome_join_in_2` | `../boolean/models/dome_fillet_r3.brep`, face 4 removed, Intersection join, -1 and -2 | 10416.5477 and 20254.4292, by the volume booleans, as the Arc join gives; refused before |

Still refused then: the dome outward with the Intersection join (the next
section).

**Validation** (against `193f97a680`): Part 397 and PartDesign 499 tests
OK; thickness PASS=416 XFAIL=4 unfrozen and frozen (FAIL=2 before), fillet
815/1, boolean 43, draft 104 with `new_roof_L_a-30` failing as before; the
thickness sweep right in all 928 runs, not one changed. The first fix
alone changes none of these.

## The filleted dome outward, the Intersection join, from fix level 1 (`b68a0320fa`, `e87e3c2289`, 2026-10-29, sec 31)

A fix that changes a shape some input already had is made only at a level
the caller sets (`BRepOffset_SetFixLevel`, 0 by default on every thread);
FreeCAD sets it from each feature's `_OffsetFixLevel`, the latest for an
object made now, 0 for one an older file brings. The dome outward needs
four, all level 1: the wall-to-fillet edges go past their B-spline curves,
made again from the pcurve; a vertex where two edges cross is as far from
them as it is where it lies, not their whole tolerance; a vertex at the
top corners, where three faces share one normal and the edges meet
nowhere; and `TrimEdge` keeps a projected end's parameter and lets a
trimmed edge's tolerance take in how far it ends from its vertices
(`models/Thickness.md` sec 31).

| Case | Model | What it covers |
|------|-------|----------------|
| `dome_join_out`, `dome_join_out_2` | `../boolean/models/dome_fillet_r3.brep`, face 4 removed, Intersection join, +1 and +2, at every level since sec 32 | 11010.6637 and 22629.5034 since sec 33 (11009.9518 and 22626.4034 before), the results; the Arc join's solid plus the Intersection join's less it gives 11010.25 and 22628.7 for both; refused before |
| `dome_join_out_level0` | the same, +1, level 0 | what a document saved before gets: `XFAIL`, refused, until sec 32; made since, 11010.6637 since sec 33 |

**Validation** (against `92cc9effb6`): the thickness suite PASS=418
XFAIL=5 unfrozen and frozen, at level 0 and at level 1, and the sweep, all
928 runs: at level 0 the same as before case for case and run for run; at
level 1 the same but for `dome_join_in_2`'s last place (20254.6086 for
20254.6087). Fillet 815/1, boolean 43 and draft 104 with
`new_roof_L_a-30` failing as before, the same at both levels. FreeCAD with
`_OffsetFixLevel` (Sketch3D `719e37a112`): its Python suite 4064 tests OK
and its gtests 1085 of 1085, frozen and unfrozen.

## The dome outward at every fix level (`8b5beb449a`, 2026-10-29, sec 32)

What sec 31's four fixes move in the cases the suite had lies within those
shapes' tolerances, measured to full precision over the suite and the sweep:
no status, no topology, tolerances tighter in 526 of 529, volumes 9e-7 at
most but `dome_join_in_2`'s -1.05e-4, a strip 1.2e-7 wide on one face, the
two shapes within 2e-6 of each other but at two corners inside their
tolerance. A fix within tolerance needs no level, so they are made at every
one; level 1 makes nothing differently (`models/Thickness.md` sec 32).

| Case | Model | What it covers |
|------|-------|----------------|
| `dome_join_out_level0` | as above, +1, level 0 | made, 11009.9518, as at level 1 |

The +2 dome's tolerance of 1.16e-2 is found, not fixed: the wall-to-fillet
edges end 0.011 short of their corners, the fillet's pcurve and the curve
made again from the wall's running at different speeds past the old end.
The exact volumes of `dome_join_out` and `dome_join_out_2` are likely low by
about 0.7 and 3.1 for it (sec 32; 0.30 and 2.25, sec 33). Fixed in sec 33.

**Validation** (against `7543d139db`): the thickness suite PASS=419
XFAIL=4 unfrozen and frozen (FAIL=3 before), the same as level 1 before
case for case and to full precision but for `dome_join_out_level0`; the
sweep, all 928 runs, the same; fillet 815/1, boolean 43, draft 104 with
`new_roof_L_a-30` failing as before.

## The dome outward's edges reach their corners (`35036a8034`, `6847e84646`, 2026-10-29, sec 33)

`ExtentEdge` makes a prolonged B-spline edge's other pcurves again, its
new curve projected on their surfaces: the wall-to-fillet edges of the
dome outward end at their corners, where they ended 0.0027 (+1) and 0.011
(+2) short under a tolerance that took the gap in. And
`BRepLib::UpdateTolerances` pads a vertex tolerance it sets to a gap, so
the vertex still covers it after a BRep text write and read (15 digits for
points and ranges), which one corner of the +2 dome did not.

Every passing thickness case is now written and read back and checked
again (`round_trip`), and the outward domes hold their widest curve-end
gap to 0.002 (`max_gap`, `../loose_ends.py`'s `widest`).

| Case | Model | What it covers |
|------|-------|----------------|
| `dome_join_out`, `dome_join_out_level0`, `dome_join_out_2` | as above | widest gap 0.0012 and 0.0015 (0.00271 and 0.0111 before); +2's widest tolerance 2.42e-3, from 1.16e-2 |

Only the five dome cases move, within their tolerances: no vertex, the
shapes within 1.4e-3 of each other beside edges of 1.4e-3 to 2.8e-3; the
exact volumes by 0.71 and 3.10 outward, which booleans show to be the
integration round pcurves a tolerance off their edges, not the shape
(`models/Thickness.md` sec 33).

**Validation** (against `6847e84646`): the thickness suite PASS=419
XFAIL=4 unfrozen and frozen (PASS=416 FAIL=3 before), every case valid
after the round trip; the sweep, all 928 runs, the same to full precision;
fillet 815/1, boolean 43, draft 104 with `new_roof_L_a-30` failing as
before, case for case; FreeCAD's Python suite 4064 OK and C++ tests 1086 of
1086, frozen and unfrozen.

## A filleted dome, the dome removed, outward (`c8e8866490` to `ec6c703cfc`, 2026-10-30, sec 35)

**What was broken.** The dome removed as above, but outward, 0.5 to 4, the
Arc join: refused (`BRepOffset_UnknownError`). Outward the tubes round the
dome's edges stand above the dome, and two of them touch at each corner of
it; their section is tangent at its end to the one tube's end and to the
other's edge on the dome. Five faults, one after the other:

1. `ToContext` built the outward corner sphere (`72267e6608`) at each corner:
   the convex edge it found ending there is the mitre between the two
   fillets, whose tube closes to a point, and the sphere came out a sliver
   with an arc on the dome 1.1 off it. Where another tangent edge of the same
   cap ends at the vertex, the two tubes meet each other, as inward, and no
   sphere is built now.
2. `PipeInter` gave the section a second line 3.4e-4 long whose two ends both
   took the vertex the tubes share: an edge of no length, and a construction
   error. Such a line is dropped; the section's other line reaches the vertex.
3. `BRepAlgo_Loop::CutEdge`, keeping every piece, put the section's own first
   vertex after the vertex its end on the tube's edge had been cut at, both at
   the one parameter: the piece kept started on the section's own vertex, and
   the tube's wire did not close there. The first vertex now goes first.
4. `FindLoopsByAngle` orders the edges leaving a vertex by their end tangents
   in (u, v). The section's pcurve ends 3.9 deg the wrong side of the tube's
   end at 1 outward (6.1 deg at 2.5; 0.9 deg of the other tube's edge),
   though the curve runs on the right side of it, and two faces of the tube
   were walked as one: the tube came out a triangle. Directions closer than
   0.2 rad now go by the chords a tenth along each, as exact ties did; one
   leaving all but the way the walk came in goes first or last, on its
   chord's side.
5. Where the two fillets' mitre shrinks to nothing, `MakeLoops::BuildFaces`
   merged its end into the corner vertex and replaced it on its own faces'
   edges only: the tube's edge on the dome took the new vertex, the section
   kept the old, and the tube's wire came apart
   (`BRepCheck_NotConnected`). The replacement now runs over every face built.

Fault 2's line threw at 3 inward too, which was what refused it: without it
3 inward came back done, invalid, the input's skin round two scraps of the
offset, each bounded by one edge from a vertex back to it. After
`SelectShells` an offset with none of the faces built round the removed
ones, open or with a wire that does not close, is now refused
(`ec6c703cfc`); a cavity sealed below a removed face (FreeCAD's
`test_thickness_sealed_below_a_removed_face`) is closed and stays.

| Case | Model | What it covers |
|------|-------|----------------|
| `dome_cap_removed_out`, `_out_0_5`, `_out_1`, `_out_1_5`, `_out_2_5`, `_out_3`, `_out_4` | `../boolean/models/dome_fillet_r3.brep`, face 9 (the dome) removed, 2, 0.5, 1, 1.5, 2.5, 3 and 4 | 25087.1916, 5783.3046, 11891.1761, 18325.2602, 32178.6178, 39601.1865, 55446.3703; refused before |
| `dome_cap_removed_in_3_refused`, `_in_4_refused` | the same, -3 and -4 | refused, as before (3 answered invalid without `ec6c703cfc`) |

The volumes are the same rule as inward, the input grown and the channel
above the dome away from its edges, at 1200 x 800: 25087.299, 5783.383,
11891.124, 18325.236, 32178.671, 39601.142 and 55446.448, within 1.4e-5 of
the results (0.5) and within 4.4e-6 for the rest; at 400 x 400 they move
by up to 0.9. 5 outward comes out valid too (72635.996, the rule's 72636.049
at its default grid). Every curve end is within 2.8e-5 of its vertex.
`models/dome_cap_removed.cpp` runs these with the inward four, to 1e-4.

![A filleted dome, the dome removed, outward: two tubes touch at each corner](models/pictures/dome_cap_removed_outward.png)

**Validation** (on `eebc4a98b5`, then again merged with `c4fe0d5bd6` and
`ee8f75c149`): Part 390 and PartDesign 486 tests OK; thickness PASS=432
XFAIL=4 at fix levels 0 and 1, plain and frozen, the nine cases above
among them (PASS=423 before them); fillet 815/1, draft 105, boolean 43;
the thickness sweep right in all 928 runs at both levels, plain and
frozen, not one changed; the fillet sweeps (vertex, edge, flat, big radii,
chamfer) and the draft sweeps (1222 valid, 500 refused, 114 chains) the
same as before, case for case.

## A grooved cylinder's bottom away from the groove's seam (`1b6b556d93`, 2026-10-30, sec 36)

**What was broken.** #363's grooved cylinder with the groove one face whose
own seam lies on its edge with one bottom, the other bottom removed, 1
inward, the Arc join: valid and wrong, 2142.0698 for 5600.5842; the issue's
own base the same way, -3798.5363 (inside out) for 5933.2710. The groove's
offset and the kept bottom's were missing, and a plane on the removed
bottom's level closed the solid under them.

The side's offset is walked in (u, v) (sec 8): the removed bottom's arc on
it, stretched round the whole circle, runs on under the groove's offset and
the kept bottom's, and the walk makes wires of the pieces down there as
well as the side's own face. Those pieces run past the span the arc's
intersections gave it, and a wire through such a piece loses to the wire
inside that shares an edge with it (`DropOutsideWires`) -- unless it has a
piece of the seam, which is left to the seam bands. With the groove in two
faces that never mattered: the piece under the groove is one wire, the
strip under the kept bottom another, which runs through the side's seam
and is dropped later as hanging. With the groove one face, its loop
cuts the section with the side first and keeps it only down to where the
kept bottom's offset cuts it; the short piece below, which parts the two
regions, never reaches the side's loop, and they became one wire, through
the seam: kept. Its arc pieces cut the removed face, which
then had a piece under it too, and with that the shell held it, while the
groove's offset and the bottom's were dropped as hanging.

On a face walked in (u, v) a piece of the seam is a border like any other,
the walk parting a region where it crosses the seam: such a wire is no
longer exempt there (`BRepAlgo_Loop`). The result is the same solid the
groove in two faces gives -- each boolean difference with it is 0 -- at
5600.4573 (5600.5842 integrated over the other faces) and 5933.3055.

| Case | Model | What it covers |
|------|-------|----------------|
| `issue363_groove5_groove_seam_left_bottom_in`, `_thickness001_left_bottom_in` | the groove a single face with its seam on the right bottom's edge, the left bottom removed, -1 | 5600.5842, 5933.2710; `XFAIL` before, valid and wrong |

![issue363_groove5_groove_seam_left_bottom_in](models/pictures/issue363_groove5_groove_seam_left_bottom_in.png)

![issue363_thickness001_left_bottom_in](models/pictures/issue363_thickness001_left_bottom_in.png)

**Validation** (on `1b6b556d93`): Part 390 and PartDesign 486 tests OK;
thickness PASS=434 XFAIL=2 at fix levels 0 and 1, plain and frozen, the two
cases above among them (PASS=432 XFAIL=4 before); fillet 815/1, draft 105,
boolean 43; the thickness sweep right in all 928 runs at both levels, plain
and frozen, not one changed; the fillet sweeps (vertex, edge, flat, big
radii, chamfer) and the draft sweeps (1222 valid, 500 refused, 114 chains)
the same as before, case for case.

## A cylinder with a step cut off its side, the Intersection join (`6eb5f7566e`, 2026-10-31, sec 37)

**What was broken.** #363's Thickness001 with the Intersection join is
invalid (`issue363_thickness001_in_join`), and so is any cylinder with
something cut across the edge of its end, upstream too. The simplest: the
cylinder r 25.807914 h 14 with a square step cut off its side (x <
-10.062591, z < 10.062591), 1 in or out, any one face removed: refused
(`CannotFuseVertices`, or nothing to say), inside out (the ceiling removed
outward), or valid and wrong -- 656.1071 for 5501.2992 with the step's wall
removed inward, in two shells, 10008.8856 for 4443.8934 with the top removed
outward. Three faults, in `BRepOffset_Inter3d` and `BRepOffset_MakeOffset`.

The side meets the step's wall in two edges apart, one at each end of the
step. The Intersection join intersected each pair of offset faces once, for
the first edge of theirs it met (`ConnexIntByInt`), keeping the section's
piece nearest it, and the second edge then took that piece too: the side's
offset was cut by the same line at both ends of the step. The Arc join had
the same fault, fixed in #363's first fix (the section on #363 above); here
every edge of one type the two faces share is given, and each takes the
pieces nearest it -- all of them where the section is one piece, a whole
circle the two arcs of a bottom the side's seam splits lie on. A removed
face meeting a face in two edges -- the step's wall removed -- is
intersected the same way (`ContextIntByInt`), where the second edge had no
section at all.

The side's section with the bottom is a whole circle, and the Intersection
join extends each offset face as far as it goes: the circle runs on under
the step and closes a piece of the side's offset there, and one of the
bottom's, as well as their own -- both kept, and the solid came out inside
out. Of the pieces an extended face is split into, the ones a point inside
lies off the face's own offset, and that a point inside the face's offset
does not lie on, are dropped (`PiecesOnTheFace`) -- all of
them, if none lies on it: the face's own piece was never made, and what the
rest closed was valid and wrong (Thickness001's base, the bottom beside the
groove removed: the solid less a pocket, 22819.0551 for 5933.3055); a removed face's rim, which may run past its face (the
step's wall removed: up its plane to the ceiling's offset), is held not to
its face but to the solid (where the shape is one solid), and a piece on
the side of it away from the thickness is dropped; and a section's piece that only a dropped piece is
bounded by goes to no rim.

The volumes are exact: the solid less its offset by 1 with sharp corners,
open through the face removed.

| Case | Model | What it covers |
|------|-------|----------------|
| `step_top_in_join`, `_wall_in_join`, `_ceiling_in_join`, `_bottom_in_join` | the step, each face removed but the side, -1, the Intersection join | 4028.4994, 5501.2992, 5434.6552, 4555.7822; refused or wrong before |
| `step_top_out_join`, `_wall_out_join`, `_ceiling_out_join`, `_bottom_out_join` | the same, +1 | 4443.8934, 6205.8133, 6148.6061, 4996.9311; refused or wrong before |

![step_wall_in_join](models/pictures/step_wall_in_join.png)

![step_ceiling_out_join](models/pictures/step_ceiling_out_join.png)

Still wrong: the groove with the Intersection join -- #363's own
(`issue363_thickness001_in_join`, now refused; made in sec 42), the groove of radius 5 in
two faces (the side's offset walked in (u, v) and cut by the offsets of the
groove's two faces, which are one cylinder once extended), a slot with flat
sides across the end (the side's loop gives the slot ceiling's offset two
of the four arcs of its circle). Some of these, refused at once before, are
refused after up to a minute now: they get past the vertices, and the
side's loop spends its search's steps (`THE_LOOP_SEARCH_STEPS`) before
giving up. Over eight shapes of the kind (the step, the slot, grooves of
radius 5 and 10, with chamfers, on a box, Thickness001's base), each face
removed alone, +/-1 and +/-0.5, 224 runs: 88 right for 72 before, none valid
and wrong for 12 (the input solid among them), 12 invalid for 27, 124
refused for 113. Four runs refused before come out invalid now:
Thickness001's base with its right bottom removed, outward (1 and 0.5), and
the slot with its top removed, inward (1 and 0.5). The Arc join is wrong on
the step with its ceiling removed (refused inward, -12745.7787 outward), as
it was before.

**Validation** (on `6eb5f7566e`): Part 390 and PartDesign 486 tests OK,
with shape values frozen and not; thickness PASS=442 XFAIL=2 at fix levels
0 and 1, plain and frozen, the eight cases above among them; fillet 815/1
and draft 105, plain and frozen; boolean 43; the thickness sweep right in
all 928 runs at both levels, plain and frozen, not one changed; the fillet
sweeps (vertex, edge, flat, big radii, chamfer) and the draft sweeps (1222
valid, 500 refused, 114 chains) the same as before, case for case (run
before the piece test was made two-way -- a change neither fillet nor draft
reaches). A first form of the piece test, one-way, refused six outward runs
of the sweep that were right (a box with a hole, a cone's hole, a T, the
Intersection join): a piece grown past its face had its point there.

## #521: a three-quarter cylinder on a box's edge, the Intersection join (`79eb149f50`, 2026-10-31, sec 38)

**What was broken.** The issue's Connect -- a box 10 fused with a cylinder
r 2 h 10 standing on its corner edge, refined: three quarters of the
cylinder stand out of the box -- given a Thickness of -0.5 with the
Intersection join and its top removed: refused. So was any of its faces
removed but the two walls beside the cylinder; the wall x = 0 came out valid
and wrong (315.4663 for 270.4120), and the wall y = 0 invalid, with the Arc
join too. Upstream gives the top removed valid and wrong (324.75) and hands
either wall's back unhollowed.

The Intersection join extends each offset face before it is cut by its
neighbours'. A periodic face is taken round a tenth of the turn it leaves
free on each side -- here a tenth of the missing quarter, 9 degrees. The
cylinder's offset, r 1.5, meets the walls' offsets, x = 0.5 and y = 0.5,
19.5 degrees past its own ends (the angle whose sine is 0.5 over 1.5), so
the extended face did not reach them: the crossings found were the ones on
the far side, and the loops failed. A face of the Intersection join that
covers more than half a turn is now taken round half of what it leaves free
each way, a whole turn (`BRepOffset_Tool::EnLargeFace`, a new extension
mode 3, from `ConnexIntByInt` and `ContextIntByInt`); a face of less than
half a turn -- a groove of two quarters -- taken so far would reach into its
neighbour's turn, and keeps the tenth. (0.45, tried first, reached the walls
up to an offset of 0.78 here; half, up to 0.83.)

The wall y = 0 removed -- the other wall beside the cylinder, where its
seam ends -- was invalid with either join. The issue's cylinder is
left-handed (its axis down, the Pad's way) and its face reversed, and the
edge it shares with that wall is closed on it: two pcurves, u = 0 and
u = 2 pi, of which the face runs to the second only. The wall's rim cut the
edge in three, and the cylinder's face was rebuilt with the pieces
(`BRepAlgo_Loop`): its wires, made on the face as reversed, went to the
face's forward copy as they were, and a closed edge picks its pcurve by its
orientation on the face -- each piece took u = 0, and the face came out as
the quarter of the cylinder inside the box. On a reversed face the wires go
to the forward one reversed now (`WiresToFaces`), every edge keeping the
pcurve it had. A right-handed cylinder, its face forward, was right.

The volumes are exact: the box and the cylinder less their offset by 0.5
with sharp corners, open through the face removed.

| Case | Model | What it covers |
|------|-------|----------------|
| `issue521_connect_top_in_join`, `_bottom_in_join` | the Connect, the top (the issue's Face6) or the bottom removed, -0.5, the Intersection join | 262.7776; refused before |
| `issue521_connect_wall_x10_in_join`, `_wall_y10_in_join` | the same, a wall away from the cylinder removed | 266.0392; refused before |
| `issue521_connect_wall_x0_in_join` | the same, the wall x = 0 beside the cylinder removed | 270.4120; 315.4663 before |
| `issue521_connect_wall_y0_in_join`, `issue521_connect_wall_y0_in` | the same, the wall y = 0 at the seam's end removed; and with the Arc join | 270.4120, 269.8020; invalid before, both |

![issue521_connect_top_in_join](models/pictures/issue521_connect_top_in_join.png)

![issue521_connect_wall_y0_in_join](models/pictures/issue521_connect_wall_y0_in_join.png)

(The red line down the cylinder's edge with the wall y = 0, in the pictures,
is the input's own: the edge closed on the cylinder, which the drawing
counts as used the wrong way round; upstream's panel, the input handed
back, has it too.)

Still wrong: the cylinder removed is refused (the Arc join's invalid). The
crossing moves round as the offset grows, 45 degrees past the ends at about
0.83 here and the whole free quarter at 1, where the cylinder's offset only
touches the walls'; past 0.83 the top, the bottom and the walls away from
the cylinder are refused, as before, and either wall beside the cylinder
removed comes out valid and wrong (483.0689 at 0.9, the Arc join 449.4422)
-- as the wall x = 0 did before; the wall y = 0 was invalid. Outward nothing
changes; it was right.

**Validation** (on `79eb149f50`): Part 390 and PartDesign 486 tests OK,
with shape values frozen and not; thickness PASS=449 XFAIL=2 at fix levels
0 and 1, plain and frozen, the seven cases above among them; fillet 815/1
and draft 105, plain and frozen; boolean 43; the thickness sweep right in
all 928 runs at both levels, plain and frozen, not one changed. Over the 224
runs of the groove, slot and step shapes of sec 37 nothing changed but two
invalid runs, invalid still (the box with the groove, its far wall removed,
outward). The fillet and draft sweeps were not run: neither reaches the
offset or `BRepAlgo_Loop`. A whole turn at first took the groove of
Thickness001's base too, half a turn by its bounds and a hair over, and
twelve of its runs (three faces, four offsets) threw where they were
refused or invalid: a face must be more than half a turn by a margin now.

## A step cut off a cylinder, its ceiling removed, the Arc join (`36d0345d8e`, 2026-10-31, sec 39)

**What was broken.** The step of sec 37 with its ceiling removed, the Arc
join: refused inward, inside out outward (-12745.7787); upstream invalid
inward and the input handed back outward. Found by the corpus of sec 37,
where it was the reference.

The ceiling meets the side in an arc of 137 degrees. `ContextIntByArc`
stretches the offset of each edge a removed face shares with a kept one
before the removed face is cut by its neighbours' offsets (`ExtentEdge`); a
periodic edge was stretched until it closed, a whole circle. The circle cut
the side's offset all the way round, z = 10.06, the ceiling's rim came out
a disc of radius 26.81, and the solid closed above it. An arc of less than
half a turn is stretched 0.45 of what it leaves free each way now, short of
closing; a whole circle, a half (a seam's two arcs), and the three
quarters of #521 are stretched as they were.

| Case | Model | What it covers |
|------|-------|----------------|
| `step_ceiling_in`, `step_ceiling_out` | the step, its ceiling removed, -1 and +1, the Arc join | 5434.6552 (the Intersection join's: no concave edge is left to round), 6078.0044; refused and inside out before |

![step_ceiling_out](models/pictures/step_ceiling_out.png)

Over the corpus of sec 37 with the Arc join, the eight runs of the ceiling
(+/-1, +/-0.5) change and nothing else (one 1e-4 in the volume of
Thickness001's base, its left bottom removed, +1).

**Validation** (on `36d0345d8e`): Part 390 and PartDesign 486 tests OK,
with shape values frozen and not; thickness PASS=451 XFAIL=2 at fix levels
0 and 1, plain and frozen, the two cases above among them; fillet 815/1 and
draft 105, plain and frozen; boolean 43; the thickness sweep right in all
928 runs at both levels, plain and frozen, not one changed (464 of them the
Arc join). The fillet and draft sweeps were not run: neither reaches the
offset.

## #346: an offset inward where a dome comes to a point (`e306bb1ae4`, 2026-10-31, sec 40)

**What was broken.** The issue's Revolve -- a shell, a cone and a dome
turned about y -- given a Part Offset of -2 with the Arc join: "Unknown OCC
exception" (`StdFail_NotDone` from a projection); +2 was fine. Upstream too.

The dome's meridian is an arc whose centre is 1.05 off the axis: it rises
past its own top and comes down to the axis, 0.015 below the flat -- the top
is a dimple, 0.9 degrees deep. The offset of a face coming to a point is
trimmed where its meridians cross the axis, or extended to it where they
fall short (`BRepOffset_Offset`), and which of the two was told by the sign
of the offset alone: a cone point is crossed inward and falls short outward.
At a dimple it is the other way round: inward the offset's meridians end
0.03 short of the axis, and the trim looked for their crossing beyond the end
of the surface. Such a gap is told by where the generatrix meets the axis
now, and with the Arc join left open, as one is outward: the sphere round the
apex closes it (`BRepOffset_MakeOffset::CorrectConicalFaces`), of radius
|offset| and reversed inward, where it took the offset as its radius and
threw on a negative one.

Where the apex is crossed -- a peak inward, or a dimple on a solid inward,
its outside being the other side -- the face is trimmed there, and that was
invalid with any such surface of revolution: the seam trimmed at the apex
got its second curve on the face after its range was set, a new
representation with none, and ran from -2e100 to 2e100. The range is set
on the pair now.

| Case | Model | What it covers |
|------|-------|----------------|
| `issue346_revolve_in`, `_in_0.5`, `_in_10` | the Revolve (`models/issue346_revolve.brep`), -2, -0.5, -10, the Arc join | areas 5966.6887, 5626.8200, 7949.8995, every face at the offset distance from the input's; refused before |
| `issue346_revolve_out` | the same, +2 | 5002.0810, as before |
| `issue346_peak_shell_in` | the profile with its arc centred 1.05 to the other side (a peak), -2 | 5991.6768; invalid before |
| `issue346_dimple_solid_in`, `issue346_peak_solid_in` | each profile closed by the axis and a disc, a solid, -1 and -0.5 | 14455.0033, 18078.0821 (volumes); invalid and refused before |
| `issue346_dimple_solid_thick`, `issue346_peak_solid_thick` | the same, a thickness with the disc removed, -1 and -0.5 | 5287.5411, 2712.9873; invalid and refused before |

The offset cases (`offset_case`) are new to the suite: an offset of the
whole shape, its area (a shell) or volume (a solid), and the points inside
each of its faces at the offset distance from the input's faces, to 1e-4.

![issue346_revolve](models/pictures/issue346_revolve.png)

Still wrong: the Intersection join on the dimple, -2: refused, as before
(its gap is extended to the axis, and the extension threw where the trim
did); +2 valid and wrong, as before -- the dome's offset never gets its
section with the cone's, and the two share no edge. (Both made in sec 43.) A shell of revolution
with its apex cut off is refused with that join either way (an iso line of
the offset evaluated off its surface, `BRepOffset_Inter2d`). Offsets past a
solid's own thickness at the axis (2.78 at the dimple) cross the far side:
valid and wrong, as anywhere.

**Validation** (on `e306bb1ae4`): Part 390 and PartDesign 486 tests OK,
with shape values frozen and not; thickness PASS=460 XFAIL=2 at fix levels
0 and 1, plain and frozen, the nine cases above among them; the thickness
sweep right in all 928 runs at both levels, plain and frozen, not one
changed; the issue's document recomputes, its Offset valid. Fillet, draft
and boolean were not run: none reaches `BRepOffset_Offset`.

## #613 outward: a whole turn enlarged a hair off its seam (`894ce673c9`, `79b1a21718`, 2026-11-01, sec 41)

**What was broken.** #613's part (above) with its ridge's top and bottom
removed, thickness +2 with the Arc join: invalid, inside out, -14917.4397;
the top alone, +2: invalid, two shells. Upstream inside out both.

The cap at the ridge's top is cut by its neighbours' offsets enlarged, and
inward the cone's gave no section with it until the pave filler's fix
(`59ca72bbcc`). Outward it still gave none, now in `ExtentFace`: the
enlarged cone offset is a whole turn, and its u bounds came out of
`CompactUVBounds` at 2.1e-8 to 2 pi + 2.1e-8 -- a hair off the seam, where
the circle cut by the cap's plane starts. That start fell outside the face,
the filler made no paves to bound the curve, and no section edge came of
it: the cone's offset top was left 0.05 above the plane, and the face
between collapsed. A whole turn that `EnLargeFace` makes within 1e-6 of
its seam starts at the seam now (`BRepOffset_Tool`).

With that, the part's top blend removed and +0.5 with the Intersection
join, no longer throwing, came back as the input itself -- the blend split
in two, valid, at the input's volume -- and was taken for a thick solid.
A skin outward reaches past the shape by the offset wherever a face stays,
so a result whose bounds are the input's, to 1e-3 of the offset, is
unhollowed now (`BRepOffset_MakeOffset`), and refused as before.

| Case | Model | What it covers |
|------|-------|----------------|
| `issue613_fillet_top_bottom_out`, `_top_out` | #613's part, faces 7 and 16 (or 7) removed, +2, Arc | 11247.7097, 14889.3719: every face on the input or 2 outside it, but the rim; invalid before |
| `issue613_fillet_top_bottom_out_half` | the same, faces 7 and 16, +0.5 | 2713.3574 |

![issue613_fillet_top_bottom_out](models/pictures/issue613_fillet_top_bottom_out.png)

![issue613_fillet_top_out](models/pictures/issue613_fillet_top_out.png)

Over 1088 runs -- thicknesses of each face and offsets of the whole, +/-1
and +/-0.5, both joins, on the groove, step and #521 shapes of secs 36
to 39, the apex corpus of sec 40 and #613's part -- 82 change, all on #613's
part, 80 of them refused before and 2 invalid: 10 come out valid (the 2
invalid among them), 64 are still refused, and 8 refusals throw now, in an
evaluation of a surface or a trim. None comes back unhollowed.

Still wrong: the same window in the face-face intersection itself --
`IntTools_FaceFace` loses the curves of a whole turn bounded 0 to 2 pi +
eps for eps of 1e-9 to 1e-7. Nothing in the suite reaches it now.

**Validation** (on `79b1a21718`): Part 390 and PartDesign 486 tests OK,
with shape values frozen and not; thickness PASS=463 XFAIL=1 at fix levels
0 and 1, plain and frozen, the three outward #613 cases among them; the
thickness sweep right in all 928 runs at both levels, plain and frozen, not
one changed. Fillet, draft and boolean were not run: none reaches
`EnLargeFace` or the unhollowed check.

## #363 with the Intersection join: a circle the two bottoms' arcs lie on (`a151b3b0df`, 2026-11-03, sec 42)

**What was broken.** #363's Thickness001 -- the chamfered cylinder with a
groove across its end, both bottoms removed -- with the Intersection join:
refused at -1 and -0.5, invalid at +1 and +0.5 (28082.3223, 26668.3828);
upstream too. It was the suite's last `XFAIL`.

Each removed bottom is cut by the offsets of the faces it meets, the side's
among them, and with the Intersection join that cut is the section of the
bottom's plane, enlarged, with the side's offset enlarged: the whole circle,
r 24.81. Each bottom's edges on the side were given all of it -- the right
bottom's two arcs (the side's seam splits its arc) and the left bottom's one
-- and on the side's offset the two circles lay on each other. The side's
loops took the slivers between them: its image kept a wire of the top
circle alone and the two pieces under the groove, the parts that are cut
away, and the shell builder dropped every face as hanging. The Arc join had
the same overlap with the arcs' offsets, each stretched round, and shares
the circle out (`ShareTurns`, sec 36): each arc stretched to the middle of
the gap on either side of it, to a vertex the arc beyond takes too. The
Intersection join's sections are shared out the same way now
(`ShareSection`, `BRepOffset_Inter3d`): where a bottom's section is one
closed edge and each of its edges on that face has a share, each gets its
piece of the circle -- the right bottom two quarters meeting at the seam,
the left one half, all three ending on the same vertices at the middles of
the gaps. Only a circle the arcs of two caps or more lie on: one cap's arc
that the seam splits keeps the whole circle, which the step cut off a
cylinder (sec 37) needs -- shared out there, its bottom removed came out
invalid or refused at three offsets that are made.

Inward the results are the Arc join's to the digit, every edge between kept
faces convex there; outward the Intersection join's square corners hold
more: 27.2932 at +1 and 7.0707 at +0.5, a quarter of it, the Arc join's
result inside the Intersection join's (their boolean difference that way
0), the extra within 1.8 of the kept faces' edges and corners.

| Case | Model | What it covers |
|------|-------|----------------|
| `issue363_thickness001_in_join`, `_in_half_join` | Thickness001, both bottoms removed, -1 and -0.5, the Intersection join | 5495.9827, 2792.2176 (the Arc join's); refused before |
| `issue363_thickness001_out_join`, `_out_half_join` | the same, +1 and +0.5 | 5843.3934, 2879.0411; invalid before |

![issue363_thickness001_in_join](models/pictures/issue363_thickness001_in_join.png)

![issue363_thickness001_out_join](models/pictures/issue363_thickness001_out_join.png)

Over the 224 runs of the Intersection join corpus of sec 37 -- the step,
the slot, the grooves of radius 5 and 10, the chamfered one, #363's base
and two more, each face removed alone, +/-1 and +/-0.5 -- not one changes:
none has two caps on one circle.

Still wrong: the same groove built in FreeCAD -- the grooves of radius 5
and 10 and the chamfered one, their side a right-handed cylinder, both
bottoms removed -- refused as before at all four offsets. The circle is
shared out there too; what fails is another fault: the groove is two faces,
and the side's offset image comes out unbounded (z to 1e7). And #363's base
with one bottom removed, the Intersection join, invalid or refused: sharing
its one bottom's seam-split circle out made it valid, at the cost of the
step's three runs above.

**Validation** (on `a151b3b0df`): Part 390, PartDesign 486 and ShapeStorage
63 tests OK, with shape values frozen and not; thickness PASS=467 at fix
levels 0 and 1, plain and frozen, the four cases above among them (PASS=463
XFAIL=1 before); the thickness sweep right in all 928 runs at both levels,
plain and frozen, not one changed. Fillet, draft and boolean were not run:
none reaches `ContextIntByInt` or `ShareTurns`.

## #346 with the Intersection join: the dimple's apex closed by a sphere (2026-11-03, sec 43)

**What was broken.** #346's Revolve (sec 40) with the Intersection join:
inward (-2, -1, -0.5) a throw, the projection sec 40 took out of the Arc
join's way; outward (+2, +1, +0.5) valid and wrong, area 6965.7364 at +2
where the right one is 5002.0810. Thickened with the cone removed, refused
or a throw. Upstream too.

At the dimple the offset's meridians fall short of the axis inward and cross
it outward. Sec 40 left the gap open for the Arc join, for the sphere round
the apex; the Intersection join still extended the offset to the axis
outward and trimmed it inward, both the wrong way round at a dimple: the
extension ran on 8 past the axis and folded the dome's offset over itself,
never cut by the cone's. Decided 2026-11-03: the apex is left open with
either join and closed by the sphere, as the Arc join does --
`BRepOffset_Offset` opens it where the generatrix meets the axis on the
other side from a cone point's, and `CorrectConicalFaces` runs for both
joins. Three more faults stood behind it:

- The open apex is a circle 0.06 across that keeps the degenerated flag
  (`CorrectConicalFaces` finds it by it). `BRepAlgo_Loop` held it back as a
  pole, for a wire through its vertex, and the dome's face came out a
  sliver along the rim. A degenerated edge that is no point in 3D bounds the
  face as any closed edge does now.
- The Intersection join enlarges the dome's offset, its surface of
  revolution made a rational B-spline, and the offset of that B-spline is
  unstable at its pole: a hair either side of it, the normal came out
  along the parallel, 2 off. The result was valid as made, and invalid once
  written and read back: the topology section of a BRep file was written to
  15 digits (the curves and surfaces to 17), and the seam's range, ending on
  the pole, came back 1.5e-15 past it. `TopTools_ShapeSet` and
  `TopTools_LocationSet` write 17 digits now -- every double reads back as
  it was. That is any BRep text file, FreeCAD's documents among them.
- The same instability gave `CorrectConicalFaces` the two ends of the
  apex circle 3e-5 apart, taken off the surface at u 0 and 2 pi, and the
  sphere stopped short of a whole turn: its seam two edges, each on one
  face, the thickness invalid. A circle on one vertex ends where it starts.

Outward the Intersection join gives the Arc join's area to 6e-3 in 5002
(the rim between cone and dome is concave there, a sharp corner with
either join; the dome's offset is a B-spline with this join). Inward the rim
is convex, a sharp corner where the Arc join rounds it, every point at 2
from the input but the corner's, at most 1.263 times the offset away. The
thicknesses with the cone removed are the dome's area and its offset's,
averaged, times the thickness, to 0.1%. With the Arc join they stay refused.

| Case | Model | What it covers |
|------|-------|----------------|
| `issue346_revolve_in_join`, `_in_0.5_join` | the Revolve, -2 and -0.5, the Intersection join | areas 6053.7243, 5648.2105; a throw before |
| `issue346_revolve_out_join` | the same, +2 | 5002.0869; 6965.7364 before |
| `issue346_revolve_thick_out_join`, `_thick_in_join` | the Revolve, the cone (face 1) removed, +2 and -1, the Intersection join | volumes 6198.1628, 2896.5118; refused and a throw before |

![issue346_revolve_thick_out_join](models/pictures/issue346_revolve_thick_out_join.png)

![issue346_revolve_thick_in_join](models/pictures/issue346_revolve_thick_in_join.png)

Over 952 runs -- sec 41's corpus (thicknesses of each face and offsets of
the whole, +/-1 and +/-0.5, both joins, on the groove, step and #521 shapes,
the apex corpus of sec 40 and #613's part) and #346's Revolve -- 87 change,
all on the Revolve and the apex corpus: 55 are made, valid, that were
refused (31), threw (16) or were invalid (8); 14 that were valid and wrong
(the dome's offset folded over the axis, up to 7.7 from the input at an
offset of 1) are right now (6) or invalid (8); 12 refused or throwing are
invalid now, and 6 stay invalid. All the invalid ones are the Intersection
join on the apex corpus's dimples and peaks made otherwise than the
issue's file -- the dimpled shell, the dimpled solid outward and the
peaked shell, offsets and thicknesses -- where the dome's face comes out of
`BRepAlgo_Loop`'s angle loops turned over, its wire open in (u, v). Still
wrong, those (made in sec 44); and with the Arc join, #346's Revolve with
the cone removed stays refused.

**Validation** (on `3dc75258b5`): Part 390, PartDesign 486 and
ShapeStorage 63 tests OK, with shape values frozen and not; thickness
PASS=472 at fix levels 0 and 1, plain and frozen, the five cases above among
them (PASS=467 before); the thickness sweep right in all 928 runs at both
levels, plain and frozen, not one changed; fillet PASS=815 XFAIL=1, draft
105 and boolean 65, as before, fillet and draft frozen too -- run for the
17-digit writing, which every BRep text file goes through, and for
`BRepAlgo_Loop`.

## #346's apex made otherwise, the Intersection join: a seam walked by angle, a peak's end not a point (2026-11-04, sec 44)

**What was broken.** Sec 43 made the issue's Revolve with the Intersection
join; the apex corpus of sec 40, the same profile made in FreeCAD, still
came out invalid with it: the dimpled shell and the peaked shell, both
ways, and the dimpled solid outward (valid before sec 43, and wrong, its
dome's offset 7.6 from the input). Two faults:

- The Intersection join enlarges the dome's offset into a B-spline closed
  in u and not periodic, and `BRepAlgo_Loop` searches a face that is not
  periodic by walking its edges by angle in (u, v). The walk takes an
  edge's one pcurve both ways, and a seam's other side is its other pcurve:
  the dome's face came out with the seam's two sides each where the other
  should be, its wire open in (u, v) whichever way it was turned, or -- the
  dome ending at a pole -- with no wire at all. A seam across a face, from
  one vertex to another, now makes its search the periodic one, seam bands
  and the walk in (u, v) that knows a seam's two sides. A closed edge lying
  on a seam does not: an Arc join thickness of #346 cut its enlarged dome
  only far out on the extension, and that face is left out as before.
- The dimpled solid's top is a peak of the solid, and outward the dome's
  offset is rightly carried on to the axis. The extension is an
  approximation, and it ended round a loop 1.3e-3 across where the face
  ends at the apex: `CorrectConicalFaces`, which runs for the Intersection
  join since sec 43, took it for an open apex and closed it by a sphere the
  dome's edge did not lie on. The end row of the extension's poles is made
  the apex point now, and the end is that point.

The areas run in step across the corpus: outward at +1, peaked shell
5278.6022, flat top 5266.8614, dimpled 5255.6140; the dimpled solid's dome
at 1 from the input to 2e-4 (the offset's approximation).

| Case | Model | What it covers |
|------|-------|----------------|
| `issue346_dimple_shell_out_join`, `_in_join` | #346's profile, a dimple, a shell, +1 and -1, the Intersection join | areas 5255.6140, 5782.0144; invalid before (and a throw before sec 43) |
| `issue346_peak_shell_out_join`, `_in_join` | the same with a peak | 5278.6022, 5810.5123; invalid before |
| `issue346_dimple_solid_out_join`, `_in_join` | the dimple closed by a disc, +1 and -1 | volumes 34447.9224, 14455.0033; invalid before |
| `issue346_dimple_solid_thick_out_join` | the same, the disc (face 3) removed, +1 | 5749.7112; invalid before, refused before sec 43 -- upstream makes it, the fork had lost it |

![issue346_dimple_solid_thick_out_join](models/pictures/issue346_dimple_solid_thick_out_join.png)

Over sec 43's 952 runs (thicknesses of each face and offsets of the whole,
+/-1 and +/-0.5, both joins, on the groove, step and #521 shapes, the apex
corpus and #613's part, and #346's Revolve) 38 change, all on the apex
corpus and all to valid: 32 that were invalid -- every Intersection join
offset of the dimpled and peaked shells and of the dimpled solid, and the
dimpled solid's disc removed -- and 6 refused, the dimpled solids' cone
removed (two solids, the dome's and the disc's, as with the Arc join). Not
one is worse. Still invalid on the apex corpus, as before: a shell with its
dome removed, thickened inward, with either join, and the flat-topped
shell's cone removed with the Arc join.

**Validation** (on `b7774e0a77`): Part 390, PartDesign 486 and
ShapeStorage 63 tests OK, with shape values frozen and not; thickness
PASS=479 at fix levels 0 and 1, plain and frozen, the seven cases above among
them (PASS=472 before); the thickness sweep right in all 928 runs at both
levels, plain and frozen, not one changed; fillet PASS=815 XFAIL=1, draft
105 and boolean 65, as before, fillet and draft frozen too -- run for
`BRepAlgo_Loop`.

## #521 with the cylinder removed, inward (2026-11-04, sec 45)

**What was broken.** #521's Connect -- a box 10 with a three-quarter
cylinder r 2 at a corner (sec 38) -- thickened inward with the cylinder
removed: invalid with the Arc join (990.5 at -0.5, near the solid's whole
volume: the inner walls ran on across the cylinder), refused with the
Intersection join. Four faults, each needed:

- The removed face is the stop the neighbours' offsets are extended to, and
  it was enlarged a tenth of the quarter it leaves free, 9 degrees each way.
  The walls' offsets cross the three-quarter cylinder past its ends, by the
  angle whose sine is the thickness over the radius -- 14.5 degrees at 0.5,
  30 at 1 -- and the crossing found was the one on the far side. The
  removed face is taken round as the Intersection join's own offset faces
  are (`EnLargeFace` mode 3: half the free part each way), in
  `BRepOffset_Tool::ExtentFace` (Arc) and
  `BRepOffset_Inter3d::ContextIntByInt` (Intersection).
- The cylinder's edge at 2 pi is closed on it -- two pcurves, at 0 and at
  2 pi -- and the face uses it once. Its pieces, cut by the inner top and
  bottom, kept both, and made the removed face's lips a seamed face and its
  search a periodic one, which found ten cylinder faces lying over each
  other. In `BRepAlgo_Loop` a piece cut from such an edge keeps the pcurve
  the face reaches, when the face is at most a period round.
- At 1 the lips span 330 degrees, and `IsInOnePeriod` gave up past nine
  tenths of a turn; a hundredth short is enough for the sampling.
- With the Intersection join the inner top's section ran from 75 degrees on
  past 2 pi to 375, and the 2D intersection read the edge at 2 pi at 0 and
  never met it: the section was not cut there and the lip past it never
  closed. `BRepOffset_Inter2d` tries two edges of a periodic face that do
  not cross again a period apart, and takes what it finds only when every
  crossing is inside both edges: one at an end is the two's common vertex
  read across the seam, and #363's Thickness001 with both bottoms removed
  and the Intersection join (sec 42), whose bottoms' quarter arcs end on the
  side's seam line, was cut there and lost its shell -- refused inward,
  invalid outward, until the shift was held to that.

Both joins now give the volume worked out by hand -- the box less the hollow
9 high over its inner square and the disc: 264.8641 at 0.5, 484.2380 at 1.
Outward the cylinder removed stayed invalid: there the edge at 2 pi is not
cut, it is the input's own, and taken for no seam of the face (its other
pcurve beyond the face) it put a groove's quarter cylinders' lips inside
out -- tried and dropped here, made in sec 50.

| Case | Model | What it covers |
|------|-------|----------------|
| `issue521_connect_cylinder_in`, `_in_1` | #521's Connect, the cylinder (face 4) removed, -0.5 and -1, the Arc join | 264.8641, 484.2380; invalid before |
| `issue521_connect_cylinder_in_join`, `_in_1_join` | the same, the Intersection join, intersection on | the same; refused before |

![issue521_connect_cylinder_in](models/pictures/issue521_connect_cylinder_in.png)

![issue521_connect_cylinder_in_join](models/pictures/issue521_connect_cylinder_in_join.png)

Over the 952 runs of sec 44's corpus 4 change: these, #521's cylinder
removed inward at 0.5 and 1 with both joins, from invalid or refused to
valid. Not one other moves.

**Regression** (`5aa0a2e5ff`): Part 390, PartDesign 486 and ShapeStorage 63
OK, plain and frozen; thickness PASS=483 at fix levels 0 and 1, plain and
frozen, the four cases above among them (PASS=479 before); the thickness
sweep right in all 928 runs at both levels, plain and frozen, not one
changed; fillet PASS=815 XFAIL=1, draft 105 and boolean 65, as before,
fillet and draft frozen too. The first run, the shift taken at an end too,
failed Thickness001's four Intersection join cases; the corpus, one face
removed at a time, had not caught them.

## #363's Thickness001 and the slotted cylinder with the Intersection join, whole or one face removed (2026-11-04, sec 46)

**What was broken.** Thickness001's base -- the chamfered cylinder with a
groove across its end -- with the Intersection join: offset whole a null
shape at all four offsets; one face removed refused or invalid in all 24
runs. The same cylinder with a square slot across its end instead: offset
whole a shell of two faces, the rest dropped; a face removed refused or
invalid. Upstream too. Sec 42 made Thickness001 with both bottoms removed;
that was all. Four faults:

- The side's offset and the groove's cross in a loop on either side, split
  in two at the groove's seam; the bottoms' offset crosses each piece once,
  and a piece with one vertex of its own was not trimmed (`TrimEdge` needs
  two): neither was cut, and the side lost its notch over the groove. A
  piece of a section split at a seam -- the two a period apart there on a
  periodic surface they lie on -- each piece crossed, is trimmed between its
  vertex and the end the two share. Not at the edge between a groove's two
  quarter cylinders: there each quarter's section runs on over the other's,
  and trimmed to it lay on it, cut at thousands of points (FreeCAD's grooves
  of two faces took four times as long to be refused).
- The right bottom's section with the side is the whole circle, starting on
  the side's seam where the bottom's two arcs meet; trimmed from the least
  of its vertices' parameters to the greatest it stayed whole, on under the
  groove and over the left bottom's arc. A closed section whose vertices
  span all of it so keeps the run of spans between them that the edges it
  is the image of lie on, across its start if that is where they lie. One
  whose vertices span less is left as it was: #521's circle round the
  removed cylinder starts inside the span kept, and is trimmed right.
- The top removed, at 1: the chamfer's piece from the side's offset up to
  the top's plane, 14.41 to 15, lies only in part on the chamfer's offset,
  14.71 to 15.71, neither one's point inside the other, and it was dropped
  as off the face (`PiecesOnTheFace`, sec 37). Points over the piece are
  tried too, any of them on the face.
- The slot's ceiling removed meets the side at both ends of the slot, and
  its section with the side's offset is the whole circle. Sec 42 shares
  such a circle out among the arcs of two caps or more on it
  (`ShareArcs`), not one cap's: one arc that the seam splits keeps the
  whole circle. A cap's arcs apart from each other are shared out too now;
  given whole, the arc across the left bottom made a face over it, and
  inward the thickness came out valid and wrong (9476.6104 for 5519.7372).

Every volume made is the one worked out by hand to the digit: the offset
with the removed face left in place -- each face's surface moved, the
removed one not -- less the input outward, taken from it inward
(Thickness001's revolved profile less the groove's offset cylinder, the
slot's cylinder less its box). Still refused: the side or the chamfer of
Thickness001 removed, and the slotted cylinder's side, which leave the
faces in two parts, nothing between them (upstream too); and the slot's
left wall removed inward, its right wall made (made in sec 48).

| Case | Model | What it covers |
|------|-------|----------------|
| `issue363_thickness001_offset_out_join`, `_out_half_join`, `_in_join`, `_in_half_join` | Thickness001's base offset whole, +1, +0.5, -1, -0.5, the Intersection join | 30406.3251, 26730.8567, 16885.7222, 19976.4777; a null shape before |
| `issue363_thickness001_bottom_out_join`, `_bottom_in_join` | the right bottom (face 3) removed, +1 and -1 | 6496.7206, 5933.2689; invalid and refused before |
| `issue363_thickness001_groove_out_join`, `_groove_in_join` | the groove (face 4) removed, +1 and -1 | 5491.6348, 4891.6354; refused before |
| `issue363_thickness001_top_out_join`, `_top_out_half_join`, `_top_in_join` | the top (face 6) removed, +1, +0.5 and -1 | 5071.2208, 2471.8739, 4576.7300; refused before |
| `slot_offset_out_join`, `slot_offset_in_join` | the slotted cylinder offset whole, +1 and -1 | 26534.8013, 12532.8398; two faces before |
| `slot_top_*_join`, `slot_ceiling_*_join`, `slot_wall_*_join`, `slot_bottom_*_join` | the top, the ceiling, the right wall, the right bottom removed, +1 and -1 | the hand volumes; refused or invalid before |

![issue363_thickness001_groove_out_join](models/pictures/issue363_thickness001_groove_out_join.png)

![issue363_thickness001_top_out_join](models/pictures/issue363_thickness001_top_out_join.png)

![slot_ceiling_in_join](models/pictures/slot_ceiling_in_join.png)

Over the 952 runs of sec 44's corpus 46 change, all to valid -- 30
refused before, 16 invalid: Thickness001's 20 (offset whole, faces 3 to 6
removed, at +/-1 and +/-0.5) and the slotted cylinder's 26; every one the
hand value. Not one other moves. Two first cuts did: the joint taken at the
edge between two quarter cylinders slowed FreeCAD's grooves of two faces
to four times as long to be refused, and the closed section's run taken
whatever its vertices spanned refused #521's cylinder removed and the
step's ceiling, inward (sec 45, sec 37).

**Regression** (`3f21992bf2`): Part 390, PartDesign 486 and ShapeStorage 63
OK, plain and frozen; thickness PASS=504 at fix levels 0 and 1, plain and
frozen, the 21 cases above among them (PASS=483 before, unchanged with the
fix before the cases went in); the thickness sweep right in all 928 runs at
both levels, plain and frozen, not one changed; fillet PASS=815 XFAIL=1,
draft 105 and boolean 65, as before, fillet and draft frozen too.

## #363's groove of two faces with the Intersection join (2026-11-04, sec 47)

**What was broken.** The grooved cylinder as FreeCAD's Groove makes it --
the groove two quarter cylinders, tangent where they meet -- with the
Intersection join: offset whole a null shape, a face removed refused, at
both radii (5 and 10.062591) and with the chamfer; upstream too.
Thickness001 (sec 46) has its groove one face.

Each quarter's offset meets the side's in a loop, and the loop is split
where the quarters meet: the quarter's own piece, cut once by the bottoms'
offset, and a piece on over the other quarter, crossed by nothing -- the
vertex on it lies on its end, another vertex at the same point, and was
taken for a crossing. The own piece was never trimmed (one vertex), the
side's offset image came out unbounded, and the shape null. `TrimEdges`
counts a vertex at a piece's end as that end, trims the crossed piece to
the end it shares with an uncrossed one -- matched by point, the two
pieces' vertices there not the same -- and drops the uncrossed piece, which
would lie on the other quarter's own. Only a section of an edge between two
kept faces: beside a removed face the lips took it inside out (both
quarters removed, invalid).

Every volume made is the hand value, as in sec 46: whole offsets, the top
removed, one bottom removed. Still refused: a quarter removed, both
quarters, the side; both bottoms removed come out valid at 1 (5805.6776)
and invalid at three offsets, refused before -- PartDesign's Thickness
refuses an invalid result as it does a failed one.

| Case | Model | What it covers |
|------|-------|----------------|
| `issue363_groove10_offset_out_join`, `_in_join`, `issue363_groove5_offset_*_join`, `issue363_groove10_chamfer_offset_out_join` | the grooves of two faces offset whole, +1 and -1 | 28356.1872, 14965.5810, 34357.3848, 21003.0681, 30406.3251 (Thickness001's); a null shape before |
| `issue363_groove10_top_*_join`, `issue363_groove5_top_*_join`, `issue363_groove10_chamfer_top_out_join` | the top removed, +1 and -1 | the hand volumes; refused before |
| `issue363_groove10_bottom_*_join`, `issue363_groove10_both_bottoms_out_join` | one bottom removed, +1 and -1; both, +1 | 6459.0048, 5840.9880, 5805.6776; refused before |

![issue363_groove10_top_out_join](models/pictures/issue363_groove10_top_out_join.png)

The red line along the groove's top is the input's own edge: the groove
cylinder's seam, where the cut split it into the two quarters, each using
it once -- the picture's check takes an edge with two pcurves on a face's
surface for a seam of that face.

![issue363_groove10_bottom_out_join](models/pictures/issue363_groove10_bottom_out_join.png)

Over the 952 runs of sec 44's corpus 52 change, all to valid -- 40
refused before, 12 invalid -- the grooves of two faces' (radius 5, 10 and
the chamfered one; whole, the top, a bottom removed, and the chamfer
removed, two parts then); every one the hand value, the chamfer removed
inward the Arc join's. Not one other moves. Two first cuts did worse:
dropping the piece run on beside a removed face took both quarters'
lips inside out (invalid, refused before), and holding it off wherever a
neighbour was removed lost the top and the bottoms removed again.

**Regression** (`4d2a9f941a`): Part 390, PartDesign 486 and ShapeStorage 63
OK, plain and frozen; thickness PASS=517 at fix levels 0 and 1, plain and
frozen, the 13 cases above among them (PASS=504 before); the thickness
sweep right in all 928 runs at both levels, plain and frozen, not one
changed; fillet PASS=815 XFAIL=1, draft 105 and boolean 65, as before,
fillet and draft frozen too.

## The slotted cylinder's left wall removed inward (2026-11-04, sec 48)

**What was broken.** Sec 46's slotted cylinder with its left wall removed,
inward, the Intersection join: refused, at -1 and -0.5, its mirror -- the
right wall -- made; upstream too.

The ceiling's offset meets the side's in a circle, the image of the
ceiling's two arcs, and it is trimmed to one span from the right wall's
offset round over the far side to the right wall's offset again: the arc
between the two ends of the slot, over the left bottom, splits the side's
offset in two. The first piece holds the right wall's edges, the second
the left's. With the right wall removed its lip's edges -- cut where the
lip meets the ceiling -- are the first piece's, and `MakeFaces` rebuilt
that piece with the cuts; with the left wall removed they are the second's,
and `MakeFaces` went over each face's first piece only. The second kept the
lip's edges whole, the lip had free edges there, and it was dropped as
hanging. Each piece is gone over now.

The volumes are the hand values, the right wall's to the digit: the offset
with the removed face left in place, taken from the input.

| Case | Model | What it covers |
|------|-------|----------------|
| `slot_left_wall_in_join`, `slot_left_wall_in_half_join` | the slotted cylinder, the left wall removed, -1 and -0.5 | 6128.2407, 3160.6653; refused before |

![slot_left_wall_in_join](models/pictures/slot_left_wall_in_join.png)

Over the 936 runs of sec 44's corpus 2 change, both to valid: these, the
left wall removed inward at 1 and 0.5, refused before, the hand values.
Not one other moves. (The corpus is 936 runs, not 952: #613's model had
dropped out of it since sec 44 -- sec 49.)

**Regression** (`9e7dcb27bd`): Part 390, PartDesign 486 and ShapeStorage 63
OK, plain and frozen; thickness PASS=519 at fix levels 0 and 1, plain and
frozen, the 2 cases above among them (PASS=517 before); the thickness sweep
right in all 928 runs at both levels, plain and frozen, not one changed;
fillet PASS=815 XFAIL=1, draft 105 and boolean 65, as before, fillet and
draft frozen too.

## #363's groove of two faces, both bottoms removed, with the Intersection join (2026-11-04, sec 49)

**What was broken.** The groove of two faces (sec 47) with both bottoms
removed and the Intersection join: valid only at 1, invalid at 0.5 (both
radii) and at 1 with radius 5, refused inward; refused before sec 47,
upstream too.

Each bottom's section with the side's offset is the circle the bottoms'
plane cuts from it, split at the side's seam into two halves that share
one curve. The seam's vertex holds its parameter on that curve from the
first half, 2 pi; `FindParameter` gave the second half -- its range from 0
to pi/2 -- that parameter, and `TrimEdge` trimmed it from its crossing with
the groove's offset round to 2 pi, the long way, over the first half. The
side's offset then had two edges along the same arc, its loops closed on
them and on the top's circle alone, and the shell came out inside out. A
parameter a period outside the edge's range on a periodic curve is brought
into it now when that lands inside.

Every volume is the hand value -- the offset with the bottoms left in
place, against the input (`grvexp`).

| Case | Model | What it covers |
|------|-------|----------------|
| `issue363_groove10_both_bottoms_in_join`, `_out_half_join`, `_in_half_join` | radius 10.062591, both bottoms removed, -1, +0.5, -0.5 | 5403.7018, 2853.0372, 2752.5724; refused or invalid before |
| `issue363_groove5_both_bottoms_out_join`, `_in_join`, `_out_half_join`, `_in_half_join` | radius 5, both bottoms removed, +1, -1, +0.5, -0.5 | 5245.5567, 4927.2864, 2583.1450, 2503.5899; invalid or refused before |

![issue363_groove10_both_bottoms_out_half_join](models/pictures/issue363_groove10_both_bottoms_out_half_join.png)

Over sec 44's corpus nothing moves -- the both-bottoms cases remove two
faces, the corpus one at a time. The corpus is 936 runs, not the 952 the
sections since sec 44 give: the scratch copy of #613's model had been
purged, and its 16 lines ran nothing. Its runs on the suite's own copy
(`models/issue613_fillet.brep`, 176: every face of 21 and the whole, +/-1
and +/-0.5, both joins), with sec 47's library and with this one: not one
changes.

The red along the groove's top in the cut is the input's own seam edge,
as in sec 47.

**Regression** (`427507ac59`): Part 390, PartDesign 486 and ShapeStorage 63
OK, plain and frozen; thickness PASS=526 at fix levels 0 and 1, plain and
frozen, the 7 cases above among them (PASS=519 before); the thickness sweep
right in all 928 runs at both levels, plain and frozen; fillet PASS=815
XFAIL=1, draft 105 and boolean 65, as before, fillet and draft frozen too.

## #521 with the cylinder removed, outward (2026-11-05, sec 50)

**What was broken.** #521's Connect with its three-quarter cylinder removed,
outward: invalid with both joins, at 0.5 and 1 (sec 45 made it inward).

The cylinder's edge at 2 pi is closed on its surface -- pcurves at 0 and at
2 pi -- and the cylinder uses it once, reaching only the one at 2 pi.
Inward the lips cut it and its pieces keep the pcurve the face reaches
(sec 45); outward nothing cuts it, it is the input's own edge, and
`BRepAlgo_Loop` took it for a seam of the lips: doubled in the edge map,
and no single period for the search, which closed the lips inside out. An
edge of the face itself, closed on its surface, is no seam of it now when
the face, at most a period round, reaches only one of its pcurves
(`IsSeamOfFace`), for `IsInOnePeriod` and the edge map. Cut pieces are left
to sec 45's rule: taken so too, the wall at y = 0 removed inward turned
invalid.

The groove of two quarter cylinders (sec 47) shares such an edge between
its quarters, each using one pcurve. With a quarter removed, its lip's wire
was reversed for `MakeTest`'s test face, the edge took its other pcurve
and the test face ran round the whole cylinder (inward, refused). The test
face takes a copy whose such edges carry the face's pcurve both ways, and
the wire is kept as it was walked.

By hand: the box grown -- with sharp edges for the Intersection join,
rounded for the Arc join -- with the disc left in place, less the input:
688.9322 and 315.9061 (Intersection), 664.0403 and 310.0678 (Arc), at 1
and 0.5. Every one made to the digit.

| Case | Model | What it covers |
|------|-------|----------------|
| `issue521_connect_cylinder_out`, `_out_1` | #521's Connect, the cylinder removed, +0.5 and +1, the Arc join | 310.0678, 664.0403; invalid before |
| `issue521_connect_cylinder_out_join`, `_out_1_join` | the same, the Intersection join, intersection on | 315.9061, 688.9322; invalid before |

![issue521_connect_cylinder_out_join](models/pictures/issue521_connect_cylinder_out_join.png)

The red edge in the result, the vertical one at (2, 0), is the input's own:
it is closed on the cylinder it bounds, two pcurves, and the marks count such
an edge both ways (upstream's unhollowed input carries the same mark).

Over the corpus (1072 runs, sec 44's with #613's model back) 12 change:
these 4 to valid; the box with a groove of two faces, one quarter removed
outward (`bg10` face 7), 4 from invalid to valid -- the Intersection join's
volumes the hand value with the kept quarter's offset carried a thickness
into the removed one before its wall, as the tangent caps make it
(8212.2444 at 1, 3971.0866 at 0.5), the Arc join's not worked out by hand;
and its mirror (face 6) 4 from invalid to invalid. Not one other moves.

**Regression** (`a697362c0f`): Part 390, PartDesign 486 and ShapeStorage 63
OK, plain and frozen; thickness PASS=530 at fix levels 0 and 1, plain and
frozen, the 4 cases above among them (PASS=526 before); the thickness sweep
right in all 928 runs at both levels, plain and frozen; fillet PASS=815
XFAIL=1, draft 105 and boolean 65, as before, fillet and draft frozen too.

## The groove's other quarter removed, outward (2026-11-05, sec 51)

**What was broken.** The box with #363's groove of two quarter cylinders
across its bottom, the left quarter (x < 0) removed, outward: invalid with
both joins, at 0.5 and 1. The right quarter, its mirror, was made in sec 50.

The kept quarter's offset goes on a thickness into the removed one (the
tangent caps' strip) and the loop of that face finds the strip, the face
beyond it over the removed quarter, and the rest. The edge at the groove's
top, where the quarters meet, is closed on the cylinder, each quarter
reaching one of its pcurves (sec 50). The walk by angle took each edge's
pcurve FORWARD on the face, and on the left the offset face is reversed:
FORWARD there is the pcurve at 0 where the face lies by 2 pi. The angles at
the vertices are the same on either pcurve, the areas are not: the strip's
loop came out negative and was dropped, the outline round the strip and
the face beyond it positive, and the two became one face, the strip's
inside the other's hole. An edge closed on the surface and no seam of the
face (`IsSeamOfFace`) is walked with the pcurve the face reaches now
(`ReachedPCurve`, the test `IsSeamOfFace` made, factored out).

That alone let the same quarter on #363's grooved cylinder further than
before, outward with the Arc join, where both quarters are refused: its
offset's faces all hang there, and the one left was the removed quarter's
face built round the other three quarters -- the wire, run the way that
takes the edge's far pcurve, made the face it leaves free -- and the
thickness of it invalid (vol 32189.9992, from refused). A face that runs
further round a period than its wires do, measured as walked, is dropped
now, and those come out refused again, like their mirrors. The cylinder
with a quarter removed outward stays open.

By hand, the Intersection join (the tangent caps' design, the reference
since 2026-11-05): the offset with the removed quarter left in place, the
quarters stepped at x = 0 (8159.5179 at 1, 3958.0416 at 0.5), plus the
strip between the groove and the kept quarter's offset, the integral of
sqrt(r^2 - x^2) - (r - t) over 0..t times the groove's length 2 R + 2 t
(52.7265, 13.0450): 8212.2444 and 3971.0866, to the digit, both quarters.
The Arc join not worked out by hand: the two quarters agree to the digit.

| Case | Model | What it covers |
|------|-------|----------------|
| `issue363_box_groove10_left_out`, `_out_half` | the grooved box, the left quarter removed, +1 and +0.5, the Arc join | 8085.1319, 3940.0897; invalid before |
| `issue363_box_groove10_left_out_join`, `_out_half_join` | the same, the Intersection join | 8212.2444, 3971.0866; invalid before |
| `issue363_box_groove10_right_out` ... `_out_half_join` | the right quarter, the four the same | made in sec 50, cased here |

![issue363_box_groove10_left_out_join](models/pictures/issue363_box_groove10_left_out_join.png)

Over the corpus (1072 runs) 4 change: these, the left quarter, invalid to
valid. The grooved cylinders' quarters stay refused, with the walk alone 6
of them had turned invalid. Not one other moves.

**Regression** (`b0fe073f00`): Part 390, PartDesign 486 and ShapeStorage 63
OK, plain and frozen; thickness PASS=538 at fix levels 0 and 1, plain and
frozen, the 8 cases above among them (PASS=530 before); the thickness sweep
right in all 928 runs at both levels, plain and frozen; fillet PASS=815
XFAIL=1, draft 105 and boolean 65, as before, fillet and draft frozen too.

## The groove's quarter removed from the cylinder, the Intersection join (2026-11-06, sec 52)

**What was broken.** #363's cylinder with its groove of two quarter
cylinders across the bottom, one quarter removed, the Intersection join:
refused, inward and outward, at 0.5 and 1, either quarter, on the groove
of radius 10 and of 5 and on the chamfered cylinder -- 24 runs. The box
with the same groove was made in secs 50 and 51.

The kept quarter meets the removed one tangentially at the groove's top,
and the tangent caps close that edge (`BRepOffset_Analyse::TreatTangentCaps`,
the design taken as the reference on 2026-11-05): a strip, the kept
quarter's tangent plane there, carried a thickness into the removed
quarter, and a wall across it down to the removed quarter. On the box the
strip ends on the box's sides, planes; on the cylinder both its ends are
on the side, a cylinder. Two things went wrong there, and a third once
it was made.

- The strip's end edges are lines and have no pcurve on the side: they
  were given no type, and `BRepOffset_Inter3d` skips an edge that is neither
  convex nor concave -- the strip was intersected with the side by neither
  end, its wall's loop found nothing to close on and kept the grown plane
  (`WallOutOfBand`). The wall's end edges had the same want on a sphere and
  were typed by hand, by where the wall runs against the face's normal;
  the strip's are now typed the same way.
- Typed, the strip, a plane grown across the whole shape, met the side's
  offset in one circle. Both its ends share the pair of faces and the pair
  is intersected once: the whole circle went to the first end, the second
  had none, and the result came out invalid or refused. The strip is held
  in its band now (`KeepStripInItsBand`, as a sphere cap's wall is): a
  polygon on its own surface, a tenth of the band wider each side, along
  the edge its length and a hundred bands. The circle comes out in two
  arcs, one at each end. (Grown as far as the plane was, forty million,
  the polygon's edges lose the section altogether.)
- Made, the right quarter outward came back right with its input edited:
  the two vertices at the removed quarter's bottom corners, (10.06,
  +-23.77, 0), grown from 3.760e-7 to 3.906e-7 (the suite's check of the
  input). The side's edge with the removed quarter is cut at x = t, where
  the strip ends; the piece from there to the corner is the edge's curve
  copied and trimmed, and `UpdateTolerance` (`BRepOffset_MakeOffset`)
  measured it again: over the shorter range its samples fall elsewhere and
  find the gap a little wider than the whole edge's, and the piece's
  vertices were grown to it -- the corner is the input's. The caps' own
  edges are not measured again there (upstream's rule); a piece of one,
  the same curve under the same parameters, is not either now, and keeps
  the tolerance it was copied with. The left quarter's corners happen to
  measure no wider.

By hand, in the tangent caps' design: the offset with the removed quarter
left in place, the quarters stepped at x = 0, then outward the strip
between the kept quarter's tangent plane at the apex, offset, and the
removed quarter's arc, x in 0..t, inside the side's offset, added; inward
the band between the arc and that plane taken off; the chamfer's offset
the half-space r + z <= R + 14 + o sqrt 2. Every run is the hand value,
both quarters (the left 1e-4 off at two of them).

| Case | Model | What it covers |
|------|-------|----------------|
| `issue363_groove10_left_out_join`, `_in_join`, `_out_half_join`, `_in_half_join` | the grooved cylinder, r 10, the left quarter removed, +-1 and +-0.5 | 6335.8399, 5589.2394, 3058.4144, 2872.1103; refused before |
| `issue363_groove10_right_out_join` ... `_in_half_join` | the right quarter, the four the same | refused before |
| `issue363_groove5_left_out_join`, `_in_join` | the groove of radius 5 | 6702.6587, 5950.5199; refused before |
| `issue363_groove10_chamfer_left_out_join`, `_in_join` | the chamfered cylinder | 6373.5557, 5681.5203; refused before |

![issue363_groove10_left_in_join](models/pictures/issue363_groove10_left_in_join.png)

Over the corpus (1072 runs) 24 change: these, all the grooved cylinders'
quarters with the Intersection join, refused to valid at the hand values.
Not one other moves; the box's eight stay as they were. Still open there:
a quarter removed outward with the Arc join (the side's loop cuts the edge
it shares with the kept quarter's offset at a vertex not the edge's own,
and the two hold the edge in two copies, each free), and the side removed
with the Intersection join.

**Regression** (`55418a9ae2`): Part 390, PartDesign 486 and ShapeStorage 63
OK, plain and frozen; thickness PASS=550 at fix levels 0 and 1, plain and
frozen, the 12 cases above among them (PASS=538 before); the thickness sweep
right in all 928 runs at both levels, plain and frozen; fillet PASS=815
XFAIL=1, draft 105 and boolean 65, as before, fillet and draft frozen too.

## The groove's quarter removed from the cylinder, outward, the Arc join (2026-11-06, sec 53)

**What was broken.** #363's grooved cylinder with one quarter of its
groove removed, outward, the Arc join: refused, at 0.5 and 1, either
quarter, on the groove of radius 10 and of 5 and on the chamfered
cylinder -- 12 runs. Inward they were made already; sec 52 made the
Intersection join.

The kept quarter meets the removed one tangentially along the groove's
crown, and with the Arc join that edge is closed by a tube round it,
turning into the removed quarter, with an eighth of a ball at each end
where it meets the tube round the kept quarter's edge with the side (sec
6). That design is kept here (chosen on 2026-11-06 over a ball rolled on
along the side's edge, which would change sec 6's own results). On the box
(sec 51) the side is a plane square to the crown; on the cylinder it is
round. Two things went wrong.

- `ToContext` rebuilds the side's offset beside the removed quarter, with a
  new edge for its boundary with the tube round the kept quarter's edge
  with the side. That tube ends at the crown's end, a tangent edge's
  vertex, and is not rebuilt: `BuildOffsetByArc` gave it the edge whole
  beside the face's new one, two copies, each free, every face hanging. A
  tube now takes the pieces the face was cut into, where they run on the
  edge's own curve under its parameters, given the tube's pcurve of the
  edge.
- The crown's tube has its edge on the removed quarter a thickness off the
  crown, square-ended at the crown's ends. On the box the removed
  quarter's edge with the side runs through that end; on the cylinder the
  side bends in, and that edge crosses the tube's 0.019 short of its end
  (y = -25.789 at x = -1, against -25.808). Nothing put a vertex there: the
  cap's loop, its own edges taken whole, left them hanging and closed the
  removed quarter over -- done, invalid, 3137.0, the opening's rim free. The
  crossing goes on the tube's section with the cap now, as its ends do
  (`CutAtCapEdgeCrossings`, `BRepOffset_Inter3d.cxx`): the tube and the cap
  are cut there, and the cap's loop cuts its edge at the vertex as it does
  where a section ends on it. The strip of the removed quarter under the
  tube, the rim round the opening and the opening come out three faces.

By booleans, in sec 6's design: the input offset by the ball (the Arc
join, no face removed), with the kept faces' offsets beside the removed
quarter stretched to its cylinder -- the side's ring, the bottom's slab and
the round between them, as `ToContext` stretches them -- less the input and
the removed quarter's side of its cylinder, plus the tube round the crown
between the crown's ends and an eighth of a ball at each. (The ball offset
alone leaves a notch along the removed quarter's edges with the side; with
the top removed, whose plane the side already ends on, it is the result
exactly, 4782.0194.) Every run is that solid: the boolean differences are
nil both ways, the volumes within 3e-6, both quarters alike.

| Case | Model | What it covers |
|------|-------|----------------|
| `issue363_groove10_left_out`, `_out_half` | the grooved cylinder, r 10, the left quarter removed, +1 and +0.5, the Arc join | 6238.2052, 3034.5634; refused before |
| `issue363_groove10_right_out`, `_out_half` | the right quarter | the same; refused before |
| `issue363_groove5_left_out` ... `_right_out_half` | the groove of radius 5 | 6605.4533, 3216.9085; refused before |
| `issue363_groove10_chamfer_left_out` ... `_right_out_half` | the chamfered cylinder | 6304.7451, 3067.6649; refused before |

![issue363_groove10_left_out](models/pictures/issue363_groove10_left_out.png)

Over the corpus (1072 runs) 12 change: these, refused to valid at the
boolean values. Nothing else moves; inward the same runs are as they were.
Still open on these shapes: the side removed with the Intersection join.

**Regression** (`c722c6e42b`): Part 390, PartDesign 486 and ShapeStorage 63
OK, plain and frozen; thickness PASS=562 at fix levels 0 and 1, plain and
frozen, the 12 cases above among them (PASS=550 before); the thickness sweep
right in all 928 runs at both levels, plain and frozen; fillet PASS=815
XFAIL=1, draft 105 and boolean 65, as before, fillet and draft frozen too.

## The side removed beside a step or a slot, the Intersection join (2026-11-06, sec 54)

**What was broken.** #363's cylinder with a square step cut off its end
(sec 37) or a square slot across it (sec 46), its side removed, the
Intersection join: refused, in and out, at 1 and 0.5 -- 8 runs. The Arc
join made them. (The grooved cylinders' side removed stays refused: the
groove's two quarters' offsets, one cylinder, are not trimmed by the side.)

The step's bottom meets the side's cylinder, offset, in a whole circle.
The side's seam splits the bottom's edge with it into two arcs, and the
circle is given to both as one compound (it is left whole: sec 37's step
with its bottom removed needs it so); the wall's offset meets the side in
a line, given to the side's two edges with the wall alike. Two things went
wrong.

- `ContextIntByInt` stores a removed face's sections on the face itself,
  and `ConnexIntByInt` looked them up on the face's enlarged copy, which
  holds none: a compound of one section edge was none of the copy's, and
  its corner with the section beside it was never intersected. The bottom's
  offset was left whole, its piece under the step taken for it and dropped
  as off the face. Such a section, none of it found on the copy, is looked
  up on the face (`GetEdgesOrientedInFace`). Sections in pieces are left as
  they were: with a groove's quarter removed (sec 52) the side's sections
  beyond the groove's ends are built without that corner, and intersected
  they were refused. The corner such a section makes with one of the
  face's own edges that is offset itself is taken as made but not
  intersected: that edge's section bounds the face in its place, and where
  the two cross is no vertex of it. #363's Thickness001 with both tops
  removed inward (sec 46) is that case: the circle the inner wall makes
  with a top crossed the trough's edge past its corner with the trough's
  section, and the circle's piece, reaching there, left the result invalid.
  The side's seam, not offset, still cuts the circle the bottom makes with
  the side.
- Outward, the circle starts at the seam, where the bottom's two arcs meet;
  the wall's offset crosses it twice, and `TrimEdge` kept the span from the
  lesser crossing to the greater -- the arc under the step, not the one
  round the other way the arcs lie on. A closed section took the run of
  spans its edges lie on only when a vertex lay at its start (#363's
  Thickness001, sec 46); it does so now too when the span from the least to
  the greatest holds none of them.

By booleans: the profile across the step (or the slot), its offset with
sharp corners (`makeOffset2D`, the Intersection join), extruded across,
inside the side's cylinder, less the input outward or taken from it
inward. Every run is that solid: nil boolean difference both ways, the
volumes to the digit. Two solids each: the top's plate, the disk under it
(pi r^2 times the thickness, 2092.4528 at 1), is apart from the rest.

| Case | Model | What it covers |
|------|-------|----------------|
| `step_side_out_join`, `_out_half_join` | the step, its side removed, +1 and +0.5, the Intersection join | 2566.3058 + 2092.4528, 1284.2815 + 1046.2264; refused before |
| `step_side_in_join`, `_in_half_join` | the same, -1 and -0.5 | 2574.8315 + 2092.4528, 1286.4121 + 1046.2264; refused before |
| `slot_side_out_join`, `_out_half_join` | the slot, its side removed, +1 and +0.5 | 3057.2102 + 2092.4528, 1526.5977 + 1046.2264; refused before |
| `slot_side_in_join`, `_in_half_join` | the same, -1 and -0.5 | 3040.1587 + 2092.4528, 1522.3365 + 1046.2264; refused before |

![step_side_out_join](models/pictures/step_side_out_join.png)

Over the corpus (1072 runs) 8 change: these, refused to valid at the
boolean values. Nothing else moves. Still open: the grooved cylinders' side
removed with the Intersection join.

**Regression** (`5cf9b386ac`): Part 390, PartDesign 486 and ShapeStorage 63
OK, plain and frozen; thickness PASS=570 at fix levels 0 and 1, plain and
frozen, the 8 cases above among them (PASS=562 before; #363's Thickness001
cases unchanged); the thickness sweep right in all 928 runs at both levels,
plain and frozen; fillet PASS=815 XFAIL=1, draft 105 and boolean 65, as
before, fillet and draft frozen too.

The corpus itself now lives here, in `corpus/` (its README says how to build
its tools and run it); `corpus/baseline.txt` is the result with this fix.

## The grooved cylinders' side removed, the Intersection join (2026-11-06, sec 55)

**What was broken.** #363's grooved cylinders -- the groove of radius 10.06
or 5 across the bottom, two quarter cylinders, and the one under a chamfered
top -- and #363's Thickness001 base (its groove one half cylinder), their
side removed, the Intersection join: refused, in and out, at 1 and 0.5 --
16 runs. The Arc join made them.

The groove's two quarters are one cylinder, so their offsets are one
cylinder too: each quarter's offset, grown, is the other's surface. Its
section with the side runs on over the other quarter, and comes split in
two where the quarters meet: its own piece, crossed by the bottom's offset,
and the piece beyond, over the other quarter, crossed by nothing and lying
on the other's own piece. Two things went wrong.

- On the side, removed, the corner of each quarter's section with the
  bottom's was looked up on the side's enlarged copy, which holds none of
  it (sec 54); a section in pieces is not looked up on the side itself
  (sec 52's sections beyond a removed quarter's ends need that), and
  `GetEdgesOrientedInFace`, ordering the empty set found, took the closed
  set's way and looked up its first vertex, null: `Standard_NoSuchObject`.
  None found returns none now, and the corner is left as the caller leaves
  any it finds no section for.
- Sec 47 trims such a pair -- the crossed piece to the end it shares with
  the uncrossed one, which is dropped -- only for the section of an edge
  between two kept faces: beside a removed face the section is a lip's,
  and with the groove's two quarters removed the trim took the lips inside
  out. Here the edge is beside the removed side, and nothing was trimmed:
  the quarters' offsets came out unbounded along the groove (1e7 each way)
  and every face was dropped as hanging. The trim is made now also for an
  edge beside a removed face whose kept face runs on, tangent, into another
  kept face at the edge's end (`TrimEdges`): there the piece beyond is the
  other kept face's own.

Thickness001's base needed only the first: its groove is one face, and its
section with the side, split at the groove's own seam, has no piece run on.

By booleans: the cross-section across the groove, widened past the side,
its offset with sharp corners (`makeOffset2D`, the Intersection join), the
band between extruded across, inside the side's cylinder; the top's (with
the chamfer) the same, revolved. Every run is that solid: nil boolean
difference both ways, the volumes to the digit. Two solids each: the top's
plate (with the chamfer's ring) is apart from the rest.

| Case | Model | What it covers |
|------|-------|----------------|
| `issue363_groove10_side_out_join`, `_out_half_join`, `_in_join`, `_in_half_join` | the groove of radius 10.06, its side removed, +1, +0.5, -1, -0.5 | 2674.0809 + 2092.4528, 1330.3737 + 1046.2264, 2626.3101 + 2092.4528, 1318.4968 + 1046.2264; refused before |
| `issue363_groove5_side_*_join` | the groove of radius 5, the same | 2409.5300 + 2092.4528, 1197.4376 + 1046.2264, 2363.0471 + 2092.4528, 1186.0962 + 1046.2264; refused before |
| `issue363_groove10_chamfer_side_*_join` | the 10.06 groove under a chamfered top, the same | 2674.0809 + 2144.8725, 1330.3737 + 1075.8071, 2626.3101 + 2171.6161, 1318.4968 + 1082.4930; refused before |
| `issue363_thickness001_side_*_join` | #363's Thickness001 base (the groove one face), the same | as the chamfered one; refused before |

![issue363_groove10_side_out_join](models/pictures/issue363_groove10_side_out_join.png)

Over the corpus (1072 runs) 16 change: these, refused to valid at the
boolean values. Nothing else moves.

**Regression** (`6d01a232c8`, on Linux): Part 390, PartDesign 486 and
ShapeStorage 63 OK, plain and frozen; thickness PASS=586 at fix levels 0 and
1, plain and frozen, the 16 cases above among them (PASS=570 before); the
thickness sweep right in all 928 runs at both levels, plain and frozen;
fillet PASS=815 XFAIL=1, draft 104 + 1 FAIL (`new_roof_L_a-30`, Linux's
standing one, sec 54's run there the same) and boolean 67, as before,
fillet and draft frozen too. `corpus/baseline.txt` takes these 16 lines.

## #346's shell with its cone removed, the Arc join (2026-11-06, sec 56)

**What was broken.** #346's Revolve -- a shell of a cone and a dome whose
top comes to a point on the axis -- with the cone removed and the Arc join:
refused at +-1 and +-0.5 for the issue's dome (a dimple) and every peaked or
dimpled one of the corpus, and the sphere's dome (the profile's centre on
the axis) valid and wrong, 14436.7916 at 1. The Intersection join made
them all but the peaks inward.

`ToContext` stretches the dome's offset to the removed cone
(`BRepOffset_Tool::ExtentFace`), and its rim, a whole circle, takes the
section of the offset with the cone. A closed edge's section is laid on it
by its orientation alone -- its one vertex says nothing of which way round
it runs -- and `Inter3D` orients a section as if the removed face met the
offset one at a convex edge. Here it came the wrong way round: the rim ran
the same way as the apex's edge across the face, the face could not be
oriented, and healed (`ShapeFix_Shape`) it had edges of tolerance 1.5e3,
which the loops could not close; both faces were dropped as hanging. The
section of a closed edge now runs as the edge it replaces, from the two
curves' tangents where they come nearest, as `ContextIntByInt` turns its
sections with the Intersection join.

By booleans: the dome's meridian and its mirror, run on past the rim, the
region toward the cone offset in 2D (`makeOffset2D`; both joins give the
same, the apex is no convex corner of it), the band revolved, inside the
cone's solid. Inwards every run is that solid, within 6e-7. Outwards the
fork is 2e-6 over it, as the Intersection join already was: the rim's
corner on the cone lies 2e-4 to 9e-4 off (the dome's offset stretched past
its rim), and at a dimple a sphere round the apex reaches 0.033 below the
band. Both are the Intersection join's too, and are left for their own
section; the cases take the boolean values, within the suite's tolerance.

| Case | Model | What it covers |
|------|-------|----------------|
| `issue346_revolve_thick_out`, `_out_half`, `_in`, `_in_half` | #346's Revolve, the cone removed, +1, +0.5, -1, -0.5, the Arc join | 3030.5493, 1498.3352, 2896.5118, 1464.8258; refused before |
| `issue346_peak_shell_thick_*` | the profile's arc centred 1.05 off the axis the other way: a peak | 3056.3047, 1511.2079, 2922.2257, 1477.6882; refused before |
| `issue346_steep_peak_shell_thick_*` | centred 3 off: a steeper peak | 3082.1592, 1524.1143, 2947.9117, 1490.5524; refused before |
| `issue346_sphere_shell_thick_*` | centred on the axis: a sphere | 3043.1491, 1504.6350, 2909.1096, 1471.1251; valid and wrong before |

![issue346_revolve_thick_in](models/pictures/issue346_revolve_thick_in.png)

Over the corpus (1072 runs) 36 change: these and the other peaks and
dimples of `breps/apex/`, with and without their sphere, refused or wrong
to valid. Nothing else moves. (On Linux 40: the mirrored `rev3` runs it
refused there, as the corpus README says, are made too.)

**Regression** (`a8c10c303f`, on Linux): Part 390, PartDesign 486 and
ShapeStorage 63 OK, plain and frozen; thickness PASS=602 at fix levels 0 and
1, plain and frozen, the 16 cases above among them (PASS=586 before); the
thickness sweep right in all 928 runs at both levels, plain and frozen;
fillet PASS=815 XFAIL=1, draft 104 + 1 FAIL (Linux's standing
`new_roof_L_a-30`) and boolean 67, as before, fillet and draft frozen too.

Still open on this shell: the peaks inward with the Intersection join
(refused: the dome's offset is left whole and dropped as hanging), the dome
removed (refused, or inside out inward), and the two outward deviations
above.

## A revolution stretched on its own meridian, from fix level 2 (2026-11-07, sec 57)

**What was off.** #346's shell offset outward with the cone removed, either
join: the rim's corner on the cone lay 5.4e-4 off its place along the cone,
under a vertex tolerance of 2e-7 (Intersection join), the volume 3030.5581
for 3030.5493. And the whole shell offset with the Intersection join: the
sharp corner at the rim off with it, the area up to 0.63 off (5782.0139 for
5782.6449 at -1). The offset faces are stretched past their outline before
they are cut (`BRepOffset_Tool::EnLargeFace`), and a surface of revolution
was stretched by `GeomLib::ExtendSurfByLength`, a B-spline continuation:
its meridian, a circle here, left the circle past the rim.

**The fix.** A revolution whose meridian is a trimmed piece of a conic or a
line is trimmed wider on that same curve, by the same lengths. Not past a
circle's origin: the revolution keeps a copy of its meridian, and the copy
takes a range from below the origin into the next period, away from the
face's own parameters -- those are stretched as before. (#346's file has its
arc from 1.13 rad; the corpus's `rev*` and the profiles `run_tests.py`
builds start theirs at the circle's origin, and do not change.)

It moves shapes some input already had beyond their tolerance, so it is
made from the fork's offset fix level 2 only (sec 31's rule): a document
saved before recomputes as it did. FreeCAD gives new objects the level its
`OCCTOffsetFixLevelLatest` names.

By booleans and by hand: the thicknesses are sec 56's boolean values to the
digit (3030.5493, 1498.3352, both joins), the corner within 1e-6 of where
the grown arc crosses the cone's line; the whole offsets the meridian
section offset in 2D as an open wire with sharp corners, revolved
(5782.6449, 5648.3666, 5255.6121, 5384.8599), to the digit.

| Case | What it covers |
|------|----------------|
| `issue346_revolve_rim_corner_out_level2`, `_out_join_level2`, `_out_half_level2` | the rim's corner, +1 both joins and +0.5, within 1e-6 at fix level 2 |
| `issue346_revolve_rim_corner_out_level0` | the same at level 0, within 1e-3: as before |

At level 2 six cases the suite had move, every one to its exact value and
within the suite's tolerance of the value it holds (captured at level 0):
`issue346_revolve_in_join` 6053.7243 to 6056.3025, `_in_0.5_join`
5648.2105 to 5648.3666, `_out_join` 5002.0869 to 5002.0810,
`issue346_revolve_thick_out_join` 6198.1628 to 6198.0920, and sec 56's
`issue346_revolve_thick_out`, `_out_half` to 3030.5493, 1498.3352.

![issue346_revolve_thick_out_join_level2](models/pictures/issue346_revolve_thick_out_join_level2.png)

Over the corpus (1072 runs, the tools at level 0) nothing changes, and the
baseline stands. Run at level 2 (tools that set it), 8 change: #346's file,
the cone removed, +1 and +0.5, both joins, and its whole offset with the
Intersection join, all four: each to the exact value.

**Regression** (`f641986a36`, on Linux): Part 390, PartDesign 486 and
ShapeStorage 63 OK, plain and frozen; thickness PASS=606 at fix levels 0, 1
and 2, plain and frozen, the four cases above among them (602 before, levels
0 and 1 otherwise line for line as they were); the thickness sweep right in
all 928 runs at levels 0, 1 and 2, plain and frozen; fillet PASS=815 XFAIL=1,
draft 104 + 1 FAIL (Linux's standing `new_roof_L_a-30`) and boolean 67, as
before, fillet and draft frozen too.

## #346's peaked shells inward, the Intersection join (2026-11-07, sec 58)

**What was broken.** #346's profile with its arc centred off the axis the
other way -- the dome rising to a peak -- as a shell, the cone removed,
inward with the Intersection join: refused, or valid 0 and 8525.0624 for
2947.9117 (the steeper peak at -1). The Arc join made them (sec 56).

Inward the dome's offset meridian crosses the axis before its end, and the
face is cut there (sec 40), short of its basis's apex. Before the faces are
cut each offset is stretched past its outline (`EnlargeGeometry`), and a
revolution was kept from being stretched at an end only where the face's
own iso there is a point: here the face stops at the crossing, a whole
circle of the basis further on, and the basis was stretched past its apex.
Its meridian turned back up across the axis, the dome's offset was never
trimmed by the loops, and it was dropped as hanging. A revolution is not
stretched past an end of the surface on its axis now.

By booleans (sec 56's: the meridian and its mirror run on past the rim,
offset in 2D, the band revolved inside the cone): every run within 6e-7,
the Arc join's volumes.

| Case | Model | What it covers |
|------|-------|----------------|
| `issue346_peak_shell_thick_in_join`, `_in_half_join` | the peak (arc centred 1.05 off), the cone removed, -1 and -0.5, the Intersection join | 2922.2257, 1477.6882; refused before |
| `issue346_steep_peak_shell_thick_in_join`, `_in_half_join` | the steeper peak (3 off), the same | 2947.9117, 1490.5524; invalid (8525.0624) and refused before |

![issue346_peak_shell_thick_in_join](models/pictures/issue346_peak_shell_thick_in_join.png)

Over the corpus (1072 runs) 8 change, at fix levels 0 and 2 alike: these
and their twins closed by a sphere (`breps/apex/rev-1.05`, `rev-3`,
`revs-1.05`, `revs-3`, -1 and -0.5), refused or wrong to valid. Nothing
else moves, so no level: the fix lands plainly. The last two of the Linux
and macOS corpus differences (`rev-3` -1) go with it.

**Regression** (`02fba5930a`, on Linux): Part 390, PartDesign 486 and
ShapeStorage 63 OK, plain and frozen; thickness PASS=610 at fix levels 0, 1
and 2, plain and frozen, the four cases above among them (606 before, the
rest line for line as they were); the thickness sweep right in all 928 runs
at all three levels, plain and frozen, unchanged; fillet PASS=815 XFAIL=1,
draft 104 + 1 FAIL (Linux's standing `new_roof_L_a-30`) and boolean 67, as
before, fillet and draft frozen too.

## #346's dome removed, and the apex outward, from fix level 3 (2026-11-09, sec 59)

**What was broken.** Four things on #346's shell (a cone and a dome
coming to a point on the axis) and the corpus's profiles like it:

- **The dome removed, inward**: valid 0, -15929.7133 -- the shell itself.
  The cone's offset never met the dome and was dropped as hanging; what was
  left was the dome's own image, and the solid glued from it was the input.
  Outward it was refused. With the dome gone the cone's top edge is free and
  no removed face covers it, a cup with its bottom removed, which the fork
  refuses (an open box the same): refused now inward too. An offset of the
  removed faces' rims alone is no thick solid.
- **A dimple outward**: its offset's meridians cross the axis before their
  end. The Arc join never looked at the apex outward, and the Intersection
  join left the crossing open since sec 43; the face ran on past the axis to
  a circle 0.015 across and a sphere round the apex closed it -- a face
  crossing itself. BRepCheck passes it; BOP's argument check does not, and a
  cut of the boolean reference from it gave 5519 (the reference is 3030).
  The steeper dimple (the arc centred 3 off the axis) was 3.9e-3 off. Now
  the offset is trimmed where it crosses, with either join: both give the
  crossing, a concave corner, and a sharp one.
- **Sec 57's origin**: the stretch of a revolution on its own meridian
  stopped at a circle's origin, where a copy of the meridian takes its
  range a period on. The corpus's profiles and the suite's start there, and
  their rims stayed 6.6e-4 off. Such a range is taken a period on now, and
  the face's pcurves with it (`EnLargeFace`, and `ExtentFace`'s own copy):
  the same points, kept through a copy and a BRep write and read. The face's
  own offset surface is no longer changed in place for it: a trimmed surface
  round it keeps its bounds.
- **A peak outward, the Intersection join**: its offset falls short of the
  axis and is extended there, by GeomLib as a B-spline of the whole offset,
  9.1e-4 off at the tip, the thickness 0.042 over. A revolution of a circle
  is carried to the axis on the concentric circle now.

The first moves only results that were not answers, so it lands at every
level. The other three move shapes some input already had beyond their
tolerance, so they come from the fork's offset fix level 3 (sec 31's
rule); FreeCAD's `OCCTOffsetFixLevelLatest` names it for new objects.

By booleans, sec 56's for the thicknesses (the band of the meridian section
offset in 2D, revolved, inside the cone) and sec 57's for the whole offsets
(the section offset as an open wire, revolved): every run below to the
digit, every face within 6.3e-7.

| Case | Model | What it covers |
|------|-------|----------------|
| `issue346_dome_removed_in_refused`, `_in_half_`, `_in_join_`, `_in_half_join_` | #346's Revolve, the dome (face 2) removed, -1 and -0.5, both joins | refused; the shell itself before |
| `issue346_revolve_apex_thick_out_level3`, `_out_join_`, `_out_half_` | the Revolve, the cone removed, +1 both joins, +0.5 | 3030.5493, 1498.3352, no sphere, the axis reached by the dome and its offset alone |
| `issue346_steep_dimple_shell_apex_thick_out*_level3` | the arc centred 3 off the axis, a steeper dimple, +1 and +0.5, both joins | 3008.6805, 1487.3880; 3008.6925 and 1487.3895 before |
| `issue346_peak_shell_apex_thick_out*_join_level3`, `issue346_steep_peak_shell_...` | the peaks, +1 and +0.5, the Intersection join | 3056.3047, 1511.2079; 3082.1592, 1524.1143; 0.04 over before |
| `issue346_*_apex_out*_level3` | the whole offsets: the Revolve +1, the steeper dimple +1 and -1 with the Intersection join, the peaks +1 with it | 5255.6121, 5236.1734, 5758.1468, 5278.6402, 5301.8746 |
| `issue346_revolve_apex_out_level0` | the Revolve at level 0 | as before: the sphere, and the offset across the axis under it |

![issue346_dome_removed_in_refused](models/pictures/issue346_dome_removed_in_refused.png)

![issue346_steep_dimple_shell_apex_thick_out_level3](models/pictures/issue346_steep_dimple_shell_apex_thick_out_level3.png)

Over the corpus (1072 runs) 36 change at levels 0 and 2: these refusals,
on #346's file and every profile of `breps/apex/`, invalid to refused.
Nothing else moves, and the baseline takes them. At level 3, 76 more
(against level 2), all on the apex corpus and #346's file, each to its
boolean value: the dimples' thicknesses and offsets outward, the peaks'
with the Intersection join, and the profiles that start at their circle's
origin, sec 57's stretch now reaching them.

Found on the way, left: the rim's section of the cone and the dome's
offset, a B-spline, lies 1.27e-7 from its pcurves under a tolerance of
1.02e-7 (BOP's argument check calls it `InvalidCurveOnSurface`; BRepCheck
passes it), at every level.

**Regression** (`6b8ecdcf9f`, on Linux): Part 390, PartDesign 486 and
ShapeStorage 63 OK, plain and frozen; thickness PASS=631 at fix levels 0, 1,
2 and 3, plain and frozen, the 21 cases above among them (610 before, the rest
line for line as they were); the thickness sweep right in all 928 runs at
all four levels, plain and frozen; fillet PASS=815 XFAIL=1, draft 104 + 1
FAIL (Linux's standing `new_roof_L_a-30`) and boolean 67, as before, fillet
and draft frozen too.

## #360: walls thinner than twice the thickness, a second way to the loops' wires (2026-11-10, sec 60)

**What was broken.** #360's Thickness -- a plate 10 thick with square
holes 4.3 apart and 2.5 from its outline, the top removed, 4 inward, the Arc
join, Intersection on -- was refused; upstream makes it, 38747.1395, and so
did the build the document was saved by. Bisected over the chain's 125
commits to its first, `dfce6bbb3b` (2024, "keep every piece of a cut
edge"): at that one it throws, the commits after it search for the wires
until memory is gone (62 GB, twice, with the machine), and since the search
has a limit it gives up and the thickness is refused.

It is not this plate alone. Two holes nearer each other than twice the
thickness, or one hole nearer the outline, a face removed inward: the fork
refused every one of them or gave an invalid solid, and upstream makes them
(with Intersection on).

Inward, the offset of a wall moves into the material. Where the wall
between two holes is thinner than twice the thickness the two offsets pass
each other, and between them lies a strip (two square holes) or a lens (the
rounded corners of the Arc join) that is no pocket: it is material. An edge
has what is left of its face on one side, the side its orientation gives,
and round that strip two edges say one thing and two the other. Upstream
cuts each edge by the orientation of the vertices on it and never makes the
strip's pieces. The fork keeps every piece (the fix for #1's concave
removed face, where that orientation is wrong) and chooses among the
regions the pieces bound by what they share with each other, the edges'
orientations unread: the strip is a region like any other. On the offset
bottom it became a pocket's floor; on the removed face, whose own edges the
fork stretches far past their ends, the stretched sides of the holes cut
the rim into dozens of pieces -- 2406 pieces of edges on #360's top, 1200
of them lying on another (the sides of a row of holes are one line, a notch
and its mirror image another) -- and what stood out among the regions was
the openings of the holes.

**The fix.** Nothing is changed in what was made: a thick solid is made as
before, and where that gives no valid answer -- refused, or invalid -- it
is made once more with the loops' wires on planar faces taken by the way
their edges run (`BRepAlgo_LoopByOrientation`, `BRepAlgo_Loop.cxx`
`FindRegionWires`). The regions come from the walk as before, the pieces of
stretched edges lying on another left out but one. Then:

- on an offset face, a region is of the face where every edge round it has
  it on its face's side: the strip, two for and two against, is not;
- on a removed face, a region is of the face where it lies within the face
  as it was (a point of it, classified) and is not an opening -- every edge
  round it, and round the regions it runs on into across stretched pieces,
  against. The strip stays, and the walls that stood round it, their tops
  now inside the face, hang and are dropped;
- the wires are those of the edges between a region of the face and one
  that is not, walked again; a part of the network inside a region of
  another (a hole no side of which is stretched through the rest) counts
  from that region.

The second answer is taken only where it is valid and passes through
itself nowhere (BOP's self-intersection check; BRepCheck alone passed #360's
plate 2 inward as the whole plate with eight closed boxes in it). A
removed face whose own edges say the offset is outward is left as it was:
no such case came here.

Since what was refused or invalid needs no level (sec 31's rule), there is
none. `BRepExtrema_DistanceSS` no longer throws on a vertex with no
parameter on the edge it is asked about (`isOnBoundary`: #360's loop gave
such vertices to edges not yet cut).

A plate is a prism, so its skin is the plate less the top eroded by the
thickness, as deep as the plate less the thickness; the erosion worked as a
polygon's gives every volume below to 1e-3, upstream's where it has one to
the digit.

| Case | Model | What it covers |
|------|-------|----------------|
| `issue360_plate_top_in4_inter`, `_bottom_` | #360's plate (`models/issue360_plate.brep`), Face5 or Face4 removed, -4 | 38747.1395: four pockets in the corners; refused before |
| `issue360_plate_top_in1_inter` | the same, -1 | 24071.6589: one pocket round the plate; refused before |
| `plate_row2_top_in4_inter`, `plate_row3_` | 80 x 30 x 10, two and three square holes 4.3 apart, the top removed, -4 | 15869.0119, 16365.0709; refused before |
| `plate_two6_`, `plate_two7.9_` | two holes 6 and 7.9 apart | 16057.5879, 16241.9608; refused before |
| `plate_staggered_top_in4_inter` | two holes 4.3 apart, not in line | 15683.8564; invalid before, and upstream refuses it |
| `plate_edge6_`, `plate_edge3_`, `plate_edge3_top_in4` | one hole 6 and 3 from the outline; the last with Intersection off | 15165.1911, 14802.1564; invalid and refused before (upstream, Intersection off: 22462.4, valid and wrong) |

![issue360_plate_top_in4_inter](models/pictures/issue360_plate_top_in4_inter.png)

![plate_row2_top_in4_inter](models/pictures/plate_row2_top_in4_inter.png)

![plate_staggered_top_in4_inter](models/pictures/plate_staggered_top_in4_inter.png)

![plate_edge6_top_in4_inter](models/pictures/plate_edge6_top_in4_inter.png)

**Still broken then** (the first and the last of these are sec 61's): four
holes in a square, 4.3 apart both ways
(`plate_grid_top_in4_inter`, 21014.47), refused; two round holes 4.3 apart
(`plate_round2_top_in4_inter`, 15826.15), invalid -- the walls are
cylinders, and the second way reads planar faces only; #360's plate 2
inward (`issue360_plate_top_in2_inter`, twelve pockets, 33212.8), refused.
Without Intersection the rows of holes are refused as upstream refuses
them. #360's plate with the Intersection join is refused at -4 (upstream
gives the plate back, unhollowed) and at -2 (upstream's is invalid).

#360's plate takes 70 s where a second is its due: the first way's search
runs to its limit before the second is asked.

Over the corpus (1072 runs) none changes, and the sweep is right in 928 of
928: nothing they refuse has an answer the second way either.

**Regression** (`75bce7e802`, on Linux): thickness PASS=642 XFAIL=3 at fix
levels 0 and 3, and frozen at 3, the 11 cases above among them (631 before,
line for line as they were, at 0 and 3); the thickness sweep right in all
928 runs (level 0, plain); the corpus's 1072 runs as before; fillet
PASS=824 XFAIL=1, boolean 67 and draft 104 + 1 FAIL (Linux's standing
`new_roof_L_a-30`), as before. Not run: FreeCAD's own Part and PartDesign
tests, levels 1 and 2, the sweep frozen and placed.

## Four holes in a square, and #360's plate 2 inward: regions on cylinders, sampled off the edge (2026-11-11, sec 61)

Two of sec 60's three open cases, two faults in its second way.

**Four holes in a square**, 4.3 apart one way and 7.6 the other, the top
removed 4 inward: refused. The walls between the holes pass each other
both ways; what is left in the middle is a pocket between the four rounded
corners, 0.69 in area. The removed top came out right the second way --
eight wires, as the erosion has it -- and so did the floor and twelve of
the sixteen walls. The other four had no outline: of the edge each shares
with the rounded corner at its far end it was handed, as an edge already
cut, the piece below the floor only. The corner had been cut first, and
the corner is a cylinder: the second way read planar faces only, the
search had the corner, and the search kept that piece. A cylinder taken
less than a turn round is read by regions now, as a plane is
(`IsRegionSurface`).

**#360's plate 2 inward** (twelve pockets), and 3: refused. On the removed
top a region is of the face where it lies within the face as it was, told
by a point just inside the region -- a hundredth of a side off the middle
of a chord of the region's polygon. The plate's opening has rounded
corners, and between a chord and its arc lies a sliver of the other side:
the rim's point fell in the opening, the rim was read as outside the face,
55 of its edges then said the offset was outward, and the face was left to
the search. The point is taken off the middle of the edge itself now,
along its normal there.

Nothing that was made changes: the second way is still asked only where
the first has no valid answer, and what it answers is still kept only
where it is valid and crosses itself nowhere.

| Case | Model | What it covers |
|------|-------|----------------|
| `plate_grid_top_in4_inter` | 60 x 55 x 10, four square holes in a square, 4.3 and 7.6 apart, the top removed, -4 | 21014.4693, the erosion's and upstream's; refused before |
| `issue360_plate_top_in2_inter` | #360's plate, Face5 removed, -2 | 33213.1056: twelve pockets (33213.03 by the erosion); refused before, and upstream's is invalid (21741.36) |
| `issue360_plate_top_in3_inter` | the same, -3 | 36527.3399: four pockets (36527.29 by the erosion); refused before |

![plate_grid_top_in4_inter](models/pictures/plate_grid_top_in4_inter.png)

![issue360_plate_top_in2_inter](models/pictures/issue360_plate_top_in2_inter.png)

**Still broken then** (the first is sec 62's): two round holes 4.3 apart
(`plate_round2_top_in4_inter`, 15826.15), invalid -- their walls are whole
cylinders, seam and all, and the second way reads a cylinder only where
it is taken less than a turn round. Not in the suite: #360's plate 5
inward (four pockets, 40288.27 by the erosion) is refused both ways, the
removed top right and something after it not.

#360's plate takes 22 s at 4 inward and 42 s at 2 on this box, run alone:
the first way's search still runs to its limit before the second is asked.

Over the corpus (1072 runs) none changes, and the sweep is right in 928 of
928.

**Regression** (`3e7a7cfd5e`, on Linux): thickness PASS=645 XFAIL=1 at fix
levels 0, 1, 2 and 3, and frozen at 3 (642 + 3 before, the same lines but
for the two cases made and the one added); the thickness sweep right in
all 928 runs (level 0, plain); the corpus's 1072 runs as before; fillet
PASS=824 XFAIL=1, boolean 67 and draft 104 + 1 FAIL (Linux's standing
`new_roof_L_a-30`), as before. Not run: FreeCAD's own Part and PartDesign
tests, the sweep frozen and placed.

## Round holes: regions on a cylinder with its seam (2026-11-11, sec 62)

The last of sec 60's open cases, and the commonest: **two round holes
nearer each other than twice the thickness**, a face removed inward, came
out an invalid solid (14518.74 for 15826.15), and upstream makes it. A
round hole's wall is a whole cylinder with its seam; its offset is one
too, and sec 61 read a cylinder by regions only where it is taken less
than a turn round. Three things:

- `FindRegionWires` works on the pieces either walk took: the walk by
  angle's edges, or the (u, v) walk's (`FindLoopsInUV`), where a seam is
  two pieces a period apart with the face between them. On an offset face
  with its seam a region runs on across the seam into the region within
  the seam's other piece, and the seam says nothing of the face's side.
  Where the face lies along the seam it is parted there, the seam in the
  wire of each part: the second hole's wall, whose seam lies away from the
  first hole, is two faces.
- Those wires are made on the face taken forward, and `WiresToFaces`
  reverses the wires of a reversed face, as made on the face as it is
  oriented: the seam took its other pcurve there, and one of the two parts
  came out as what its wire leaves free of the turn. A wire through the
  seam is handed over reversed.
- A round hole nearer the outline than the thickness (3 from it, 4
  inward): the wall's offset leaves the plate, and its section with the
  floor is two arcs of one circle, from the seam to the outline and from
  the outline back to the seam. The vertex the first starts at has its
  parameter on that circle from the first, 0; the second ends there at
  2 pi, and cut at 0 it had a piece from 0 to its own start, the long way
  round and over the first. `CutEdge` brings a vertex given a whole turn
  off the edge's range onto the edge -- with the wires by orientation
  only, so that what was made without them is made as it was.

A removed face with a seam is still left to the search: what lies within
it is told on a face taken once round.

| Case | Model | What it covers |
|------|-------|----------------|
| `plate_round2_top_in4_inter` | 80 x 30 x 10, two round holes r 6.2, 4.3 apart, the top removed, -4 | 15826.1480; invalid before |
| `plate_round3_`, `plate_round2stag_`, `plate_round2far_` | three in a row; two not in line; two 7.9 apart | 16402.8165, 15765.0693, 16002.1518 |
| `plate_round2x2_top_in4_inter` | 60 x 55 x 10, four round holes in a square, 4.3 and 7.6 apart | 20983.4068 |
| `plate_roundsq_top_in4_inter` | a round hole 4.3 from a square one | 15885.6196 |
| `plate_roundedge6_`, `plate_roundedge3_` | one round hole 6 and 3 from the outline | 15150.3404, 14876.6460 |
| `plate_round2_top_in2.5_inter`, `plate_round2small_top_in3_inter` | the two holes, -2.5; two holes r 2, 4 apart, -3 | 11071.8809, 12359.0046 |

Every volume is upstream's to the digit, and the erosion's to 1.2 (its
circles are polygons).

![plate_round2_top_in4_inter](models/pictures/plate_round2_top_in4_inter.png)

![plate_roundedge3_top_in4_inter](models/pictures/plate_roundedge3_top_in4_inter.png)

**Still broken then**, not in the suite (sec 63's): #360's plate 5 inward.

Over the corpus (1072 runs) four change, all from refused to made:
#363's Thickness001 base (`t001`) with its Face2 removed, the
Intersection join, at +1, -1, +0.5 and -0.5 (6627.9587, 6357.2578,
3288.2522, 3240.4163; `corpus/baseline.txt` has them). Each is what the
same solid with its groove in two quarter cylinders (`chg10`, f2) gave
already, to 1e-4. Upstream refuses all four. (This said "each upstream's
to the digit" until 2026-11-11: the corpus tool had been run with
upstream's libraries named by `LD_LIBRARY_PATH` in a directory without
the names the loader asks for, and had loaded the fork's. Corrected in sec
63, where the same was found.) The sweep is right in 928 of 928.

**Regression** (`d468af23e2`, on Linux): thickness PASS=655, nothing
marked known broken, at fix levels 0, 1, 2 and 3, and frozen at 3 (645 + 1
before, the same lines but for the one case made and the nine added); the
thickness sweep right in all 928 runs (level 0, plain); fillet PASS=824
XFAIL=1, boolean 67 and draft 104 + 1 FAIL (Linux's standing
`new_roof_L_a-30`), as before. Not run: FreeCAD's own Part and PartDesign
tests, the sweep frozen and placed.

## #360's plate 5 inward: an edge taken whole, then cut (2026-11-11, sec 63)

The last of #360's open cases: **the plate 5 inward, half its thickness**,
refused both ways (four pockets, 40288.27 by the erosion), where upstream
makes it. The second way
had every face's wires right; the offset then came apart, every face of it
dropped as hanging but the removed top's rim.

- Where a hole corner's offset -- a quarter cylinder -- meets the removed
  top it leaves an arc. The corner's own loop takes the arc whole, and it
  is its own image. The top's rim, built after, cuts the arc in two, at
  the point where the stretched side of a hole crosses it.
  `BRepOffset_MakeLoops` added the two pieces to the arc's image beside
  the arc, and `MakeFaces`, which hands a face built earlier the pieces of
  an edge cut since, gave the corner all three: the arc twice over in its
  wire, one of them free, and with it everything hanging went. The pieces
  now take the place of the edge whole (`AddCutImage`).
- That is the first way's fault as much as the second's, and mended it
  let through what it had held back by accident: #363's cylinder with a
  slot, the slot's ceiling removed outward with the Arc join, came out of
  the first way a closed shell of one side's offsets and half the
  cylinder's, valid to `BRepCheck`, of a volume of -819.3205. A thick
  solid of a volume below nothing is no answer (`IsInsideOut`, beside
  `IsRunaway`), and the second way then makes it. With a face removed
  only: with none the solid shrunk is the void of a hollow, asked for as
  such (FreeCAD's thickness to both sides with no opening, which its
  `testNoOpeningIsACentredHollow` holds).

| Case | Model | What it covers |
|------|-------|----------------|
| `issue360_plate_top_in5_inter` | #360's plate, Face5 removed, -5 | 40288.2902: four pockets (40288.27 by the erosion), upstream's to the digit; refused before |
| `slot_ceiling_out_arc`, `slot_ceiling_out_half_arc` | the cylinder with a slot, the slot's ceiling removed, +1 and +0.5, the Arc join | 6362.5515, 3085.7956; refused before; upstream gives the input back, invalid |

The slot's are checked by booleans: the cylinder's offset less the
cylinder, less what of it lies under the ceiling between the walls'
offsets, is 6363.8420 and 3085.9608; the result lies within it, short of
it by four corners of 0.3226 t^3 where the rim closes the opening.

![issue360_plate_top_in5_inter](models/pictures/issue360_plate_top_in5_inter.png)

![slot_ceiling_out_arc](models/pictures/slot_ceiling_out_arc.png)

Over the corpus (1072 runs) six change, all from refused to made: the
slot's ceiling (`cslot`, f4) at +1 and +0.5 with the Arc join, as above,
and #613's model (`t613`) with either flat side of its ridge removed (f18,
f19), the Arc join, at +1 and +0.5 (7338.5623, 3587.9401). Upstream gives
the input back, invalid, for all six. #613's are checked less closely
than the slot's: valid, clean by BOP's check, the input and the skin
fused weigh what the two do apart, and the model's offset less the model
less a prism over the face is 7333.94 and 3586.74 -- the result differs
from that by a strip along each long edge of the face (29.70 and 34.29;
7.56 and 8.74 at 0.5, a quarter), where the rim closes the opening and
the fillet's offset below passes before the face.
`corpus/baseline.txt` has them. No run has a volume below nothing.

An earlier text of this section said the slot's -819.3205 was upstream's
too, and #613's four upstream's to the digit. Neither was so: the corpus
tool had loaded the fork's libraries, not upstream's (`LD_LIBRARY_PATH`
at a directory holding `libTKOffset.so.8.0.1` but no `libTKOffset.so.8.0`).
Upstream's results here are from `LD_PRELOAD`, checked with `ldd`; the
plate's is from the pictures, which preload too.

#360's plate takes 160 s at 5 inward on this box, run alone: the first
way's search runs to its limit before the second is asked (sec 61).
Sec 64 brings it to 8 s.

**Regression** (`7abaafc952`, on Linux): thickness PASS=658, nothing marked
known broken, at fix levels 0, 1, 2 and 3, and frozen at 3 (655 before,
the same lines but for the three added); the thickness sweep right in all
928 runs (level 0, plain); fillet PASS=824 XFAIL=1, boolean 67 and draft
104 + 1 FAIL (Linux's standing `new_roof_L_a-30`), as before. FreeCAD on
it: its Python suite 4359 OK, and of its C++ tests Tests 656, Part 117,
PartDesign 20, Sketcher 148 and TopoShapeEx 90. Not run: the sweep frozen
and placed.

## A search that will give up is not begun (2026-11-11, sec 64)

No result changes; the time does. **#360's plate took 146 s at 5 inward**
(sec 63), 23 s at 4, 44 s at 2, where upstream takes under a second
(invalid at 2) -- almost all of it in one function, giving up.

The first way's loops are found by a walk by angle and, where the walk
cannot describe the network, by `FindAllLoops`: every path through the
face's edges, with a million steps to spend (`378f5f83cd`, 2026-10-02). A search that
spends them all has no answer, and what it found is thrown away. But it
made a wire of every loop it found on the way, and on a face with enough
pieces those are long and many: the plate's removed top, 5 inward (1040
vertices), took 122 s and 5 GB to give up, and a wall after it 23 s; then
the second way made the solid in 3 s.

On a face that is not periodic the same paths are now walked first with
numbers for the vertices and edges, counting the same steps and making no
wire (`IsLoopSearchOutOfSteps`, a tenth of a second). Out of steps there,
the search is given up as it would have been; otherwise it runs as
before. (A periodic face's search is left as it is: its seam wires are
made between the starts, and take part in which edges are started along.)

![issue360_plate_search_time](models/pictures/issue360_plate_search_time.png)

| #360's plate, top removed | before | after | memory before | after | upstream |
|---|---|---|---|---|---|
| 1 inward | 16.0 s | 2.0 s | 0.5 GB | 46 MB | 0.8 s |
| 2 inward | 43.6 s | 2.4 s | 2.4 GB | 42 MB | 0.8 s, invalid |
| 3 inward | 20.3 s | 3.6 s | 1.7 GB | 42 MB | 0.7 s |
| 4 inward | 23.0 s | 3.6 s | 1.8 GB | 43 MB | 0.7 s |
| 5 inward | 145.9 s | 5.1 s | 5.2 GB | 45 MB | 0.7 s |

Each run alone on the dev box, `corpus/tools/thk` (Arc join, intersection
on); "before" is the libraries of `5110153daf` preloaded for 1 to 4 and
the fork at `7b20287a74` for 5, upstream its libraries preloaded and
checked with `ldd`. `pictures/search_time.py` draws the figure.

The search alone brought these to 3.8, 5.9, 6.7, 6.1 and 7.5 s
(`0beda9ad94`). The rest is a second change (`f35d92d6ef`): two passes of
`BRepAlgo_Loop::Perform` take every edge of the face against every other
(`BRepExtrema_DistShapeShape`, for crossings with no vertex) and every
vertex against every edge (a projection) -- tens of thousands of each on
the plate's top, nearly all between things nowhere near each other. A
piece of a line or of a circle has an exact box: two such edges whose
boxes, their vertices in them, are farther apart than the tolerance, and
a vertex farther from an edge's box than its own tolerance, are not
measured. Other curves are, as before.

What is left is the first way run to its end, its walk by angle failing
on the pieces that lie over each other, and the second way after it;
upstream is still three to seven times faster on this plate.

**Regression** (`0beda9ad94` and `f35d92d6ef`, each, on Linux): thickness
PASS=658, nothing marked
known broken, at fix levels 0, 1, 2 and 3, and frozen at 3, every line as
before; the thickness sweep right in all 928 runs and the same line for
line; the corpus (1072 runs) as its baseline; fillet PASS=824 XFAIL=1,
boolean 67 and draft 104 + 1 FAIL (Linux's standing `new_roof_L_a-30`).
FreeCAD on it: its Python suite 4359 OK, and of its C++ tests Part 117,
PartDesign 20 and TopoShapeEx 90. Not run: the sweep frozen and placed.

## A refusal that took 80 s (2026-11-11, sec 65)

No result changes; the time of a refusal does. **#613's model with its
side removed** (corpus `t613 thk f1`, eight runs) is refused by upstream at
once -- the faces that stay fall in two pieces, a shell not connected -- and
by the fork too, which makes each piece on its own (sec 11) and cannot
make the first: the model's top, two slopes and a ridge with B-spline
fillets against the removed side. But the fork took 20 to 80 s to say so,
both ways each time. Three causes, none in the loops:

- **The walls' check measured faces far apart**
  (`BRepOffset_MakeOffset.cxx`, `WallsCrossAtRemovedFace`, sec 10). It asks
  whether the inward offsets of two faces beside a removed one meet, by
  `BRepExtrema_DistShapeShape`, 0.3 to 1.4 s a pair of offsets of
  B-splines; the side has sixteen neighbours, 53 pairs, and 31 of them are
  17 and more apart. Pairs whose boxes are farther apart than the
  tolerance are not measured: 9 s of each attempt to 1.6 s.

- **A projection searched for its start before the curve's own**
  (`ProjLib_CompProjectedCurve.cxx`, upstream's). Where a curve does not
  project at its first parameter, the projector steps on, takes a point
  from the curve-surface extrema within the step, and seeks the exact
  bound between that point and one a step back from it -- which can be
  before the curve's start. A B-spline there is its end span carried on:
  the edge's curve projected on the offset of a corner fillet was given a
  part from -0.0193 where the curve starts at -0.0097, 0.38 off the
  surface at that end. The bound is now sought no further back than the
  curve's start. The pcurve that came of it missed its tolerance by
  0.012; it is 4e-9 off now.

- **The segments were doubled to no gain** (`ProjLib_ProjectedCurve.cxx`,
  the fork's own, `3c35c64037`). A pcurve of a curve of more spans than
  16 that misses its tolerance is approximated again in 32, 64, 128 and
  256 segments, the best kept. On the part above nothing could follow
  the jump at its start: the error stayed the same to six digits at every
  count, each point of it found by a search of the whole surface, 43000 of
  them, 28 s. The error does fall in steps -- the suite has curves that
  gain nothing at 32 and reach 1.4e-9 at 64 -- so two doublings in a row
  that gain nothing end it. With the bound mended this projection needs
  one doubling.

| run (`thk breps/t613.brep <offset> <join> 0 1`) | before | after |
|---|---|---|
| 1 outward, Arc | 0.4 s | 0.4 s |
| 1 inward, Arc | 20.3 s | 3.4 s |
| 0.5 outward, Arc | 0.5 s | 0.5 s |
| 0.5 inward, Arc | 24.2 s | 3.4 s |
| 1 outward, Intersection | 60.6 s | 4.0 s |
| 1 inward, Intersection | 80.6 s | 5.4 s |
| 0.5 outward, Intersection | 3.4 s | 3.9 s |
| 0.5 inward, Intersection | 27.2 s | 6.6 s |

Each run alone, Linux; all eight "not done" before and after, as upstream
(0.01 s). `pictures/refusal_time.py` draws the figure,
`models/pictures/issue613_side_refusal_time.png`.

The projection's two changes (`d75d827fba`; the walls' is `2b06c6870f`) are
in TKGeomBase, under every pcurve made by projection, so the whole set was
run: thickness PASS=658 at fix levels 0
to 3 and frozen at 3; the sweep 928 of 928, the same line for line; the
corpus as its baseline; fillet 824 + 1 XFAIL, boolean 67 (#617's pcurve
among them, its error falling at every doubling as before: 0.021, 0.012,
2e-5, 6e-10), draft 105; FreeCAD's Python suite 4360 OK, its C++ tests as before.

**Open**: the top piece itself. Its offset comes apart (every face of it
hangs and is dropped), inward and outward; no reference worked for it yet.

## A rim round a wall whose edge lies on the seam (2026-11-11, sec 66)

**#363's `Thickness002`**: the Cut's groove wall removed, 1 outward. Once
FreeCAD finds the wall again (FreeCAD `f3f19634fb`, `../occ-issues/`) the
thickness runs, and gave an invalid solid, 2098.8735, where the Cut as the
file stores it gives 3678.0197. Upstream throws with the Arc join and
gives the input back with Intersection, on either.

The two Cuts are one solid written two ways. The wall is half of the
cutting cylinder, and its straight edges lie in the bottom's plane, where
the cylinder's seam is. Made again, the Cut keeps the edge on the seam
with both of a seam's pcurves, at u = 0 and at 2 pi; the wall runs from 0
to pi and uses the first. (The stored Cut has that edge with one pcurve.)

Outward, the rim of a removed face is a ring on the face's own surface:
the new edges outside -- here from -0.125 to pi + 0.125 -- and the face's
outline its hole. The hole runs the outline the other way round, and an
edge with two pcurves the other way round is its other pcurve: the edge
came into the ring at 2 pi, a period away from everything else in it.
`BRepAlgo_FaceRestrictor` made of the two wires a face running round the
cylinder, or two faces, the hole's the one running round; either is dropped
(`goesRound`, sec 51), the wall is left with no image, and
`BRepOffset_MakeLoops::BuildFaces` builds it again from the new edges
alone: the whole wall's surface back in the offset, a second shell.

No face on that surface holds the ring as it is: the strip of it beyond
the seam is on the other side of the edge from the wall, and on that side
the edge is its second pcurve, at 2 pi, whatever the face. So the ring is
made in two (`BRepAlgo_Loop.cxx`, `SplitRingAtOwnClosedEdge`, `b62de1a33a`):
the seam's
line crosses it beyond each end of the edge, and where it meets the outer
wire at vertices two new edges are laid on it there, each with a seam's
two pcurves. The part on the wall's side keeps its place, with the hole's
other edges; the strip beyond is moved a period on, to where the edge's
second pcurve is. Its outer edges are the offset's own, not the input's:
the input is left as it was, text for text. Where the line does not meet
the outer wire at vertices, nothing is done and the ring is dropped as
before.

| Case | Before | Now |
|------|--------|-----|
| `issue363_cut_remade_wall_out{1,0.5,2}` | invalid (2098.8735, 214.1733, 6221.9936) | 3678.0197, 1783.0366, 7821.7054 |
| `issue363_cut_remade_wall_out{1,0.5,2}_join` | refused | 3704.4064, 1789.4711, 7932.6620 |
| `issue363_cut_stored_wall_out{1,0.5,2}`, `..._join` | the same six volumes | the same |
| `groove_tool_turned{90,270}_wall_out`, `..._join`, `..._half` | invalid, or refused (270, Intersection) | 3795.0668, 3844.0843, 1840.6349 |
| `groove_tool_turned180_wall_out`, `..._join`, `..._half` | the same three volumes | the same |

The volumes are checked three ways. The stored Cut, which never had the
fault, gives the remade one's to the digit. The built cylinder gives one
volume with the tool's seam in the bottom's plane on either side (90,
270) and away from it (180). And by booleans -- the solid's offset, less
the solid and the groove's column -- the Arc join's 1 is 3677.8013, wholly
inside the result; what the result has over it, 0.2183, is two slivers
along the rim, where the reference's own pipes are approximated to 1e-3.
The result does not cross itself (`BOPAlgo_ArgumentAnalyzer`), mirrored and
reversed copies give the same, and inward (3223.6398) is as it was.

Regression (`b62de1a33a`, Linux): thickness PASS=679 (21 new) at fix levels
0 to 3, frozen at 3; sweep 928 of 928, the same line for line; the corpus
as its baseline; fillet 824 + 1 XFAIL, boolean 67, draft 105; FreeCAD's
Python suite 4360 OK. Pictured: `issue363_cut_remade_wall_out1`,
`issue363_cut_remade_wall_out1_join`, `groove_tool_turned90_wall_out`.

## An edge left in the pieces a discarded wall cut it in (2026-11-11, sec 67)

**#360's plate again**: the thickness is right (38747.1395 at 4 inward,
sec 60) but came out of the second way with **642 edges and 496 vertices**
where the issue's file, the first way wherever it can make the plate, and
upstream all have **438 and 292** for the same 152 faces. 204 of the
vertices lay between two edges of one curve and nothing else.

The second way keeps every piece of an edge and chooses among them by the
way they run (sec 60). The offset of a hole's wall crosses the edges of
the walls it passes, and cuts them there; that offset is then thrown away,
having passed its neighbour's, and the edges it cut stay in two, three or
four pieces with a vertex at each crossing. The solid is valid and its
volume right, but it is not the solid a document was saved with: in the
issue's file `Sketch004` holds an edge of the plate 17.5 long as external
geometry, found three pieces of it (1.0, 10.8 and 5.7), and stopped the
recompute there ("Missing external geometry reference").

`BRepOffset_MakeOffset::JoinEdgePieces` (`ac01b0d63e`) joins them once the second
way has its solid: where a vertex has just two edges, they lie on the same curve
(by its handle) and, in each of their faces, on the same pcurve (the same
object, or one that is the other over its range -- a piece may carry a
copy on one face), and their ranges meet at the vertex. A run of pieces
becomes one edge on that curve, with a pcurve defined over all of it on
each face. Not at a vertex of the input, nor round a closed run, nor
where an edge is closed on a face. The faces are made again with the edge
whole (`BRepTools_ReShape`), the result is taken only if it is valid with
the faces it had, and the images follow, so that `Generated` and
`Modified` answer with the joined edges and the faces made again.

| Case | Before | Now | Upstream |
|------|--------|-----|----------|
| `issue360_plate_top_in4_inter_edges` | 642 edges, 496 vertices, 204 between two edges | 438, 292, none | 438, 292 |
| `issue360_plate_top_in3_inter_edges` | 630, 484, 192 | 438, 292, none | 438, 292 |
| `issue360_plate_top_in5_inter_edges` | 740, 594, 302 | 438, 292, none | 438, 292 |
| `issue360_plate_top_in2_inter_edges` | 668, 466, 62 | 606, 404, none | invalid |

Volumes as before (38747.1395, 36527.3399, 40288.2902, 33213.1056).
`pictures/edge_pieces.py` draws the figure,
`models/pictures/issue360_plate_edge_pieces.png`: the result's edges from
above, the vertices between two pieces marked.

In the issue's file every feature from the Thickness on (`Pocket002`,
`LinearPattern`, `Mirrored002`) now has the stored shape's faces, edges
and vertices to the count, and `Sketch004` finds its edge.

Regression (`ac01b0d63e`, Linux): thickness PASS=683 (4 new) at level 0, and 679
at fix levels 0 to 3 and frozen before the 4 were added; sweep 928 of 928,
the same line for line; the corpus as its baseline; fillet 824 + 1 XFAIL,
boolean 67, draft 105; FreeCAD's Python suite 4361 OK.

## A mended face that comes back in several (2026-11-12, sec 68)

**An exception where a refusal was due.** #613's model with face 6 or
face 12 removed, 1 mm either way with arcs, did not answer "not done": it
threw `Standard_TypeMismatch` ("TopoDS::Face") out of the whole offset,
past the second way (sec 60) and past the caller's `IsDone()`. So did the
model's top piece with its side removed (sec 65), which is what the
piecewise thickness (sec 11) hands on there.

Two places of the chain mend an invalid face with `ShapeFix_Shape` and
cast the result back to a face: the extended face in
`BRepOffset_MakeOffset::ToContext`, and the test face a loop is classified
against in `BRepAlgo_Loop`'s `SplitWires`. Where the face's bounds cross
-- on the top piece two corner blends' offsets meet on the extended top
face; in `SplitWires` the loop crosses itself -- the fix hands back the
face cut in several, a compound, and the cast throws.

The face is now kept as it was made unless the fix hands back a face
(`ff1dfd11f2`). It is as invalid as it was, and what follows refuses it
as it refuses everything else it cannot make.

| Run (`corpus/`, `t613`) | Before | Now | Upstream |
|-------------------------|--------|-----|----------|
| face 6 removed, 1 out, arcs | threw | not done | done, invalid |
| face 12 removed, 1 out, arcs | threw | not done | done, invalid |
| face 6 removed, 1 in, arcs | threw | not done | throws |
| face 12 removed, 1 in, arcs | threw | not done | throws |

No result changes and nothing new is made, so there is no figure: the
four lines of `corpus/baseline.txt` are the record. Making these four is
still open -- upstream does not make them either.

Regression (`ff1dfd11f2`, Linux): thickness PASS=683 at level 0, and at
level 3 frozen; sweep 928 of 928, the same line for line; the corpus as
its baseline but for these four lines; fillet 824 + 1 XFAIL, boolean 67,
draft 105.

## A wall made again says what it was (2026-11-12, sec 69)

**What a thick solid tells of the faces that stay in it.** No shape
changes; this is the history a caller asks for afterwards (`Modified`,
`Generated`, `IsDeleted`), which FreeCAD names the result's elements by.

A wall that shares an edge with the removed face is made again wherever
that edge is cut: `BRepOffset_MakeOffset::MakeFaces` rebuilds every face
that holds an edge the removed face's rim took in pieces, on the wall's own
surface, and records what it became in the images (`myImageOffset`), from
which the solid is glued. But `Generated` answers with a face's offset,
and `Modified` answered with a removed face's rim and nothing else. The
wall as it was is not in the result, the wall made again is, and no
element of the input answered for it. The same holds for the edge the wall
shares with the removed face, in its pieces or joined again (sec 67).

On #360's plate, the top removed 4 inward (sec 60), that was 78 of the
result's 152 faces and 78 of its 438 edges, each lying on the surface or
the curve of an input element that was gone. FreeCAD, with no history for
them, named those faces from their own edges and the edges from one face
and a number: in its name stability corpus 117 of the 191 references that
silently found another element after a change were on this plate (FreeCAD
`docs/TopoNamingEnhance.md` sec 9).

`BRepOffset_MakeOffset::Modified` now answers for a face or an edge of the
shape that is not a removed face, is not in the result, and has an image
there: its last image, of its own kind, where that is in the result.
`BRepOffsetAPI_MakeThickSolid::Modified` asks it for every face but a
removed one, and `IsDeleted` follows.

| #360's plate, inward | faces of the result that are the input's own | faces no input element answered for | edges on an input curve, the same | now |
|------|------|------|------|------|
| 2 | 95 of 216 | 22 | 22 | none, none |
| 3 | 61 of 152 | 56 | 56 | none, none |
| 4 | 39 of 152 | 78 | 78 | none, none |
| 5 | 7 of 152 | 110 | 110 | none, none |

The edges that are still told of by nothing (64 at 3, 4 and 5 inward) lie
on no input curve: they are where two offsets, or an offset and the rim,
meet.

What this does not change: the same wall is the input's own face at one
thickness and a face made again at another (61, 39 and 7 stay at 3, 4 and
5 inward), though the face made is the wall as it was. A caller sees
"unchanged" in one run and "modified" in the next.

The check is in FreeCAD's C++ tests, since no history is seen from Python:
`tests/src/Mod/Part/App/ThickSolidHistory.cpp`, a plate with two square
holes 2.5 from its outline, the top removed 4 inward, where one wall is
made again. There is no figure: nothing new is made.

Regression (`3bae7e462a`, Linux): thickness PASS=683 at fix levels 0 and 3,
frozen at 3; sweep 928 of 928; the corpus as its baseline; fillet 824 + 1
XFAIL, boolean 70, draft 104 + 1 FAIL (FreeCAD's SheetMetal branch, before
its `f2d9db811e`); FreeCAD's Python suite 5302 OK, and its
`ThickSolidHistory` check, which fails without this.

## #613: a flat of the roof removed (2026-11-14, sec 70)

**Where it was met.** The corpus (`corpus/`): #613's part with each of its
21 faces removed in turn, 1 and 0.5 either way, both joins -- 168 runs, of
which 133 were refused and 8 threw. Two faces are a pair: the flats of the
roof, face 15 and face 21, mirror images of each other but for the blend
below them, which is one face under 21 (face 12) and two under 15 (faces 2
and 6). With the Arc join face 21 was made at 1 outward and refused at the
other three; face 15 was refused at all four. (At 0.25 to 2 either way,
`models/issue613_roof_flat.cpp`: face 21 made at 1 and 2 outward and at 2
inward, refused at the other five; face 15 refused at all eight.)

Every edge of a flat is tangent to the face beside it -- the blend down to
the cone, a B-spline, and the blend up to the ridge, a cylinder -- so
nothing of a neighbour's offset reaches the flat, and the wall is closed by
a tube round each edge: a quarter turn from the neighbour's offset edge
down to the flat, where the rim starts (`BRepOffset_MakeOffset::ToContext`,
the filleted dome of sec 34 and 35).

**What was broken, face 15.** Its edge along the blend is two edges, one
going on from the other in the same direction where the blend's halves
meet. A tube is made round each, and each ends there in the same quarter
circle -- its own edge, with its own vertex on the flat. Two tubes that
meet at a corner of the flat cut each other; these two are tangent, nothing
cuts one by the other, and nothing made the two arcs one. The shell stayed
open along them, every face of the offset hung from there and was dropped
in turn, and what was left was the rim alone: refused (`OffsetRimOnly`), at
any value, either way.

**The fix** (`40ddbee82b`). `ShareTubeEnds()` in `BRepOffset_MakeOffset.cxx`:
before a tube is made, the tubes already made for the same removed face are
asked for an end arc that starts at the vertex this tube's upper edge ends
in and ends, within the tolerance, where its edge on the flat does. The
edge on the flat then takes that arc's vertex for its own, and the tube is
made with the arc for its end (`BRepOffset_Offset::Init` with a first or a
last edge, as the tubes of convex edges are given the arcs of the spheres
at their ends).

**What was broken, face 21.** At each corner of the flat its two tubes
touch -- they start from one vertex, with one normal -- and their section
runs from there down to where their edges on the flat cross. On the spline
tube that section's pcurve runs straight to its end: its direction is the
same to 5e-4 over the last hundredth of it. Its derivative at the end
parameter itself is another: (0.167, 0.748) for (-0.931, 1.260), 48 deg
off, and on the other side of the tube's own upper edge. The loop sorts
the edges at a vertex by the direction each leaves it in
(`FindLoopsByAngle()` in `BRepAlgo_Loop.cxx`), took the section for an edge
leaving outside the tube, and of the three regions of the tube -- the
strip and its two ends beyond the sections -- found one, an end. The strip
was not made, the edge on the flat lost the piece under it, and the rim
came out as the flat less a corner. Outward at 1 the same derivative is
(-0.298, 0.016), as far off but to the right side, which is why that
value was made. A guard for end tangents that stray was there already
(sec 35): it sends two directions closer than 0.2 rad to their chords,
and these two were 0.22 apart.

**The fix** (`575b0f6c53`). `DartAngle()`: the direction an edge leaves a
vertex in is the pcurve's derivative there, unless the chord to a point a
thousandth of the way along it differs from that by more than 0.05 rad;
then it is the chord. A curve that turns that much in a thousandth of its
length turns eight times round in all.

**The results.** `models/issue613_roof_flat.cpp` (16 runs) and
`run_tests.py`, `issue613_flat_split_blend_*` (face 15) and
`issue613_flat_whole_blend_*` (face 21):

| Removed | Offset | Before | Now |
|---------|--------|--------|-----|
| face 15 | 0.25, 0.5, 1, 2 | refused | 1617.8851, 3286.0136, 6773.6378, 14358.7727 |
| face 15 | -0.25, -0.5, -1, -2 | refused | 1575.4511, 3116.4126, 6096.2692, 11657.5021 |
| face 21 | 0.25, 0.5, 1, 2 | refused, refused, 6773.6496, 14358.8004 | 1617.8873, 3286.0189, 6773.6496, 14358.8004 |
| face 21 | -0.25, -0.5, -1, -2 | refused, refused, refused, 11657.5105 | 1575.4539, 3116.4171, 6096.2767, 11657.5105 |

All valid, one solid. The two flats agree to 2e-6 of the volume (the
blend is modelled twice). Each result is also read by points: 1500 at
random within the thickness of the part's skin and more than 1.6 times the
thickness from the removed flat, each inside the result exactly where it
is outside the part (inside, for an inward one) and nearer than the
thickness to it -- 11 of the 16 results read (`f15` and `f21` at 1 and 2
either way, `f15` at 0.5 either way, `f21` at -0.5), not a point wrong.
The rule near the flat is the tube's (sec 34), and is not read here.

![#613's part, a flat of its roof removed](models/pictures/issue613_roof_flat.png)

Each case three ways -- upstream, the fork before, the fork now -- as the
other sections have them: upstream answers seven of the eight with an
invalid solid and one (face 21, 0.5 outward) with the part itself.

![issue613_flat_split_blend_in](models/pictures/issue613_flat_split_blend_in.png)
![issue613_flat_whole_blend_out_half](models/pictures/issue613_flat_whole_blend_out_half.png)

**What is left of the corpus' 168.** 126 refused and 8 throwing. Looked at and not mended:

- *The cylinder below the cone (face 3).* The cone leans 1.5 deg. Outward
  the cylinder, carried on upward, meets the cone's offset 38 above the
  cone's foot -- above the part; inward it never does, and the floor is
  cut loose from the rest. There is no answer of this kind.
- *The blends up to the ridge (faces 17 and 20), at 1.* They are 1.81
  wide: the rims from their two sides, each 1 wide, would overlap. At 0.5
  face 17 is made and face 20 is not: the offsets of the blend below and
  of a corner blend (faces 12 and 14) come out with an edge each along
  their common one, the same curve twice. (Mended: sec 71.)
- *The blends made as B-splines (faces 2, 4 to 6, 8 to 14).* A tube's edge
  on the removed face is found by a circle round each point of the edge
  meeting the face's surface. The surface of such a blend ends where the
  face does, and at a corner that is not square the circle passes 0.02 to
  0.05 outside it: no edge, no tube (`TangentTubeNoEdge`). Face 12's long
  tubes are made and its two end tubes are not.
- *The cone (face 1)*: 22 tubes; not looked into.
- *The Intersection join*: nothing was made but the top, the bottom and
  (outward) one flat before, and nothing more is now.

**What it moved.** Seven lines of the corpus, from refused to made
(`corpus/baseline.txt`). Nothing else: not a case line of the suites, not a
line of the sweep.

**Validation** (`575b0f6c53` against `7b79d5b639`, on Linux): thickness
PASS=691 (683 + these 8) at level 0 and at level 3 frozen, every other case
line the same; boolean 103, draft 105, fillet 827 + 1 XFAIL, the same line
for line; the corpus as its baseline but for the seven lines made here;
sweep 928 of 928, the same line for line; FreeCAD's Python suite 4388 OK
(`b4ff77d741`). Not run: macOS, thickness levels 1 and 2.

## #613: the blend up to the ridge, on the other side (`bdeae6c4e2`, 2026-11-14, sec 71)

**Where it was met.** Sec 70's list of what is left: the two blends up to
the ridge, faces 17 and 20, are mirror images, a quarter cylinder 1.81
wide. At 1 neither can be made (the rims from its two sides, each 1 wide,
would overlap). At 0.5, either way, face 17 was made and face 20 refused.

**What was broken.** With face 20 removed the offsets of the blend below
it (face 12) and of a corner blend (face 14) came out with an edge each
along their common one: the same curve, the same range, the same two
vertices, twice. The shell was open there, the two faces hung, and
everything went with them (`OffsetRimOnly`).

`BRepOffset_MakeLoops::BuildFaces` rebuilds a face when one of its edges
has an image, going over the faces until none is rebuilt. The loop of
the corner blend's offset renews the vertex at one end of that common
edge and with it the edge -- a copy, the same curve and range, with the
new vertex -- and the copy is the edge's image. The blend's offset, on
the other side of the edge, takes the copy if it is rebuilt after that.
Here it had been rebuilt before, with the common edge as it was, and a
face once rebuilt is not gone over again. At the end the renewed vertices are put back for the old ones
(`myVerVerMap`), and the copy then differs from the edge in nothing but
being another edge. With face 17 removed the faces come in the other
order and the blend's offset takes the copy.

**The fix.** After the vertices are put back, a face still holding an
edge whose image is one edge on the same curve, over the same range,
between the same vertices is given that edge.

| Case | What |
|------|------|
| `issue613_ridge_blend_left_out_half`, `_in_half` | face 20 removed, 0.5 and -0.5, Arc: 3629.8323 and 3453.5477 (refused before) |
| `issue613_ridge_blend_right_out_half`, `_in_half` | face 17, the mirror image: the same two volumes, made before too |

Read by points as in sec 70 (1500 at random, away from the removed
face): both of face 20's, not a point wrong. Upstream throws on the one
outward and answers the one inward with an invalid solid.

![issue613_ridge_blend_left_out_half](models/pictures/issue613_ridge_blend_left_out_half.png)
![issue613_ridge_blend_left_in_half](models/pictures/issue613_ridge_blend_left_in_half.png)

Of the corpus' 168 runs on this part 124 are refused now and 8 throw.

**What it moved.** Two lines of the corpus, from refused to made
(`corpus/baseline.txt`). Nothing else: not a case line of the suites, not a
line of the sweep.

**Validation** (`bdeae6c4e2` against `39599b9791`, on Linux): thickness
PASS=695 (691 + these 4) at level 0 and at level 3 frozen, every other case
line the same; boolean 103, draft 105, fillet 829 + 1 XFAIL, the same line
for line; the corpus as its baseline but for the two lines made here; sweep
928 of 928, the same line for line; FreeCAD's Python suite 4388 OK
(`b4ff77d741`). Not run: macOS, thickness levels 1 and 2.

## An offset's vertex in one of two places, by the run (`6a0d5260bf`, 2026-11-15, sec 72)

**Where it was met.** The check of the boolean suite's README, "The same
looked for elsewhere": seventeen operations on each sweep shape, each in
three processes, every result's faces, edges and vertices compared. One
differed from run to run: `makeOffsetShape(0.2, 1e-3)` of #474's coil with
its fillet (`../draft/sweep/shapes/issue474_Fillet.brep`), an offset that
is invalid in every run, had one vertex at x = -12.9985 in five runs of
eight and at x = -13.0000 in three. Everything else was the same.

**What was broken.** Four edges of the offset end there, at the foot of
the coil's first turn: the line where the tube round a vertical edge
touches an offset plane and a short edge of the tube end at x = -13; the
long edge of the turn's offset and an edge of 4 on the same plane end at
x = -12.9985, 0.0015 beside it. The intersections made a vertex at each,
and the loops bound each of the two to the other in the map of vertices to
replace (`BRepAlgo_Loop`'s, handed on from face to face).
`BRepOffset_MakeLoops::Build` compresses that map's chains, so that every
vertex is bound to the last of its chain, and of two vertices bound to
each other it keeps the one it starts from. It started from the map's own
order, which is the order of the addresses the vertices happen to have:
with the address space randomised, another one from one run of the same
program to the next. How the two came to be bound to each other was not
traced.

**The fix.** The compression starts from the vertices in the order the
faces' images hold them, and from the ones no face holds after that. What
comes out is one of the two results that came out before -- here the
vertex on the line -- and the same in every run (twenty of twenty).

![issue474_coil_offset_vertex](models/pictures/issue474_coil_offset_vertex.png)

The case is `issue474_coil_offset_vertex_same_every_run`: one vertex
within 0.05 of the place, on the line. It does not ask the offset to be
valid, which it is not, before or now; before the fix it failed in five
runs of eight. On arm64 (macOS) this offset is not made at all -- "Null
shape", eight tries of eight at `6a0d5260bf` and four of four with the
file as it was before it -- and the case, with no vertex to look at,
passes saying so.

**What it moved.** Nothing else: not a case line of the suites, not a line
of the corpus or the sweep, not a model of the issues.

**Validation** (`6a0d5260bf` against `121087d66c`, on Linux): thickness
PASS=696 (695 + this one) at level 0 and at level 3 frozen, boolean 106,
draft 105, fillet 911 + 1 XFAIL at fix levels 0, 1, 2 and 3, every other
case line the same; the corpus as its baseline (1073 lines); the sweep 928
of 928, the same line for line; the 29 issue models recompute as before;
FreeCAD's Python suite 4388 OK (`7e8a9fdad3`). Not run: macOS, thickness
levels 1 and 2.

## #613: an exception where a refusal is due (`28112588a2`, 2026-11-15, sec 73)

**Where it was met.** Sec 70's list of what is left of the corpus on
#613's part: 8 of the 168 runs threw. All eight are with the
Intersection join, a flat of the roof or a blend removed: faces 15, 17
and 20 at 1 and 0.5 outward, faces 11 and 14 at 1 inward.

**What was broken.** `BRepOffset_MakeOffset::MakeThickSolid` computes the
thick solid and, where that gives no valid answer, computes it again with
the loops' wires taken by the way their edges run (sec 60). An exception
out of the first computation went straight on to the caller: no error
set, the second way untried, and for a message the kernel's class and
function -- in FreeCAD "Geom_TrimmedCurve::parameters out of range" or
"Geom_OffsetSurface::EvalD0" for a thickness that cannot be made. The
eight throw from four places, all in the Intersection join's own path
(`BuildOffsetByInter`):

| Removed | Thrown | From |
|---------|--------|------|
| face 15, 1 | `Geom_TrimmedCurve::parameters out of range` | `TrimEdge`, the edge's `BRepLib::SameParameter`: a pcurve trimmed to no range |
| face 15, 0.5 | the same | `PiecesOnTheFace`, a point sought in a face (`IntTools_Context::Hatcher`) |
| faces 17 and 20, 1 and 0.5 | `GeomAdaptor_Surface::EvalD0`, `EvalD2` | `BRepOffset_Inter2d`'s `EdgeInter`: a curve on a surface evaluated outside it |
| faces 11 and 14, -1 | `Geom_OffsetSurface::EvalD0` | `BRepOffset_Inter2d::FuseVertices`, a vertex's tolerance read on an offset surface that has no normal there |

**The fix.** The exception is caught at the outermost computation: not
done, `BRepOffset_UnknownError`, and the second way is tried as after any
other refusal. What made each state that threw is not mended: with this
join nothing is made on this part but its top, its bottom and (outward)
one flat (sec 70).

**The results.** The eight are refused: the second way makes none of
them. In FreeCAD they fail as a thickness that cannot be made
("Thickness failed"), not with the kernel's exception. `run_tests.py`,
`issue613_inter_join_f<face>_<way><value>_refused` (8), which take a
refusal of the offset's own and not an exception handed on.

No picture: nothing is made before or now.

**What it moved.** Eight lines of the corpus, from threw to refused
(`corpus/baseline.txt`). Nothing else: not a case line of the suites, not
a line of the sweep.

Of the corpus' 168 runs on this part 132 are refused now and none
throws.

**Validation** (`28112588a2` against `fd614fc070`, on Linux): thickness
PASS=704 (696 + these 8) at level 0 and at level 3 frozen, every other
case line the same; boolean 111, draft 105, fillet 919 + 1 XFAIL at fix
levels 0 to 4, the same line for line; the corpus as its baseline but for
the eight lines; sweep 928 of 928, the same line for line; the 29 issue
models as before; FreeCAD's Python suite 4388 OK (`763d0acadb`). Not run:
macOS, thickness levels 1 and 2.

## #613: a crease taken for tangent, from fix level 4 (`313767fc27`, 2026-11-16, sec 74)

**Where it was met.** Sec 41's cases on the issue's own shape pass with a
loose end of 0.05 allowed (`loose_ok=0.06`): the edge between the offsets
of the part's cylinder and of the cone above it has a tolerance of 0.055.
Asked what that looseness holds, the answer was a wrong volume.

**What was broken.** The part's side is a cylinder of radius 22.5 up to
z = 8 and above it a cone that leans in by 1.5 deg: a crease of 1.5 deg
all round. `BRepOffset_Analyse` gives every edge the way its two faces
meet -- convex, concave or tangent -- and the offset is built by it: the
offsets of faces that meet at an angle are cut by each other (or joined by
a tube, outward with the Arc join), the offsets of tangent faces are
joined as they are, along the offset of their edge. Tangent is decided
twice: by the angle the tolerance allows over the offset
(`analyseTolAngle`), and, for two faces that are not both planes, by a
"weak condition", `ChFi3d::IsTangentFaces` at its default of 0.1 rad --
5.7 deg, whatever the offset. The crease passed the second.

The crease's offset by the cylinder's normal and its offset by the cone's
are 2 x 2 sin(0.75 deg) = 0.052 apart at a thickness of 2. Inward the two
walls ran 0.052 past each other, outward they ended 0.052 apart, and the
edge between them was given the tolerance to hold either (0.055). Such a
solid is valid, by BRepCheck and by BOP's check, and a point asked of it
is answered right (6000 at random about the side, in the way of sec 70:
none wrong, at 2 and at 0.5, either way). Its volume is not: summed over
the faces, the band both walls cover is counted twice, and the band
neither covers not at all. That is 2/3 pi r^2 x 0.052 -- 46.09 at the
inner wall's 20.5 and 65.82 at the outer wall's 24.5 -- and the wall
between z = 2 and z = 12 came out 46.10 and 65.84 short of its value by
hand (the whole solid 10194.83 for 10240.23 and 11247.71 for 11312.65);
at 0.5 the whole was 13.08 and 14.30 short.

**The fix.** From the fork's offset fix level 4 the weak test's angle is
the one at which the two offsets miss each other by 0.001 -- the offset
times the angle; 0.001 is the distance within which that test takes the
faces to meet at all -- and no more than 0.1 rad nor less than 0.001. At a
thickness of 1 and more that is 0.001 rad, at 0.05 it is 0.02, at 0.01
and below the 0.1 of before. The offset is told to the analysis for the
calling thread while the offset is made
(`BRepOffset_Analyse::SetTangencyOffset`, a static function: the class
keeps its layout). Below level 4 nothing changes.

The lower bound is where faces that are tangent by their making end; past
it are blends that miss tangency (0.006 to 0.016: #962's, and #613's long
blends against its corner ones, sec 75) and the creases. Over the
29 issue models and the suites' own shapes, of 1539 edges between two
faces within 0.2 rad of each other and not both planes:

| Angle between the faces | Edges | Where |
|-------------------------|-------|-------|
| up to 5.3e-5 | 1221 | two B-splines 729, a cylinder and a torus 124, two cylinders 115, a B-spline and a plane 106, a B-spline and a cylinder 85 |
| 5.6e-4 | 3 | two B-splines of #474's model |
| 0.0058 to 0.0088 | 9 | #962's model: a B-spline against a plane and against a cylinder |
| 0.012 to 0.084 | 246 | 17 models: #613's cone (0.026), #662's (0.077), #876's (0.017), #474's coil (0.025 and 0.084) |
| 0.10 to 0.18 | 60 | |

(An edge is counted once for each feature of a model that still has it.)
A pair meant to be tangent misses by its offset times its angle whatever
is done with it; a pair past 0.001 rad whose offsets miss by more than
0.001 is a crease.

**A refusal kept.** With the crease cut, 20 of the corpus' runs on this
part that were refused came back "done" -- a blend of the roof removed
inward, both joins. Of the offsets only the bottom's and the cylinder's
are made in them (the roof's fail as before, sec 70), and the cone's with
the crease alone for its bounds: a face of no area that closes the two
into a void. The removed blend is back whole; the result is invalid, 21192
for a wall of some 3400. Below level 4, the crease not cut, a result of as
many faces weighs no less than the part and is refused for that.
`MakeThickSolid` keeps an invalid answer when its second way (sec 60) has
no sound one; from level 4 it does not keep one that opens through none
of the removed faces -- each of them still whole on the result's faces, by
a grid of its points. By points, not by areas: a T's arm top removed
outward leaves, of its plane, a rim of 12 round the opening and a strip of
4 under the stem's wall, the 16 of the face, which is open. The corpus'
other invalid answers (#363's slot, #521's) open, and stay.

**The results**, at level 4 (`run_tests.py`):

| Case | What |
|------|------|
| `issue613_fillet_top_bottom_in_level4`, `_top_in_`, `_top_bottom_in_half_` | top and bottom (or top) removed, 2 and 0.5 inward: 10240.2303, 12880.7391, 2660.6365; no end more than 0.001 off its vertex (0.052 before) |
| `issue613_fillet_top_bottom_out_level4`, `_top_out_`, `_top_bottom_out_half_` | outward: 11312.6514, 14954.3397, 2727.6577; no end more than 0.002 off |
| `issue613_wall_by_hand_<in, out, in_half, out_half>_level4` | the wall between z = 2 and z = 12, where the part is its side alone, against its value by hand (the meridian is a line and a line): 2699.4907, 2950.8840, 698.4409, 714.1529, each to four places |
| `issue613_wall_by_hand_in_level3`, `_out_level3` | the same below level 4: 46.0976 and 65.8383 short |
| `issue613_flat_<split, whole>_blend_<way>_level4` (8), `issue613_flat_..._wall_by_hand_..._level4` (8) | sec 70's flats: their volumes with the crease cut, and their walls by hand to four places |
| `issue613_ridge_blend_<right, left>_<way>_level4` (4) | sec 71's blends: 3644.1299 and 3466.6297 |
| `issue662_quarter_<out, in>_<arc, join>_level4` | #662's outer shape, a cone 4.4 deg off a cylinder, a quarter turn, 1.2 either way with both joins: the whole volume by hand to four places, nothing loose (below level 4 some 9.2 and 9.3 short outward, 6.7 and 2.7 inward, with an end 0.061 or 0.046 off) |
| `issue613_blend_f5_in1_join_refused_level4`, `_f12_in0.5_join_` | two of the twenty: refused (faces 11 and 14 at 0.5 inward with the Arc join were cases too, until sec 76 made them) |

The cases of sec 41, 70 and 71 run at the suite's level, 3 at most, with
the volumes they had.

![issue613_crease](models/pictures/issue613_crease.png)

The figure is drawn from numbers (`pictures/crease_dump.py`, under
FreeCADCmd, writes each face's section with the plane y = 0;
`pictures/crease_draw.py` draws them): the skin at the crease, 2 inward
and 2 outward, up to level 3 and at level 4. The panels of
`make_pictures.sh` look alike in their last two columns, the crease being
0.05 across on a part of 45:

![issue613_fillet_top_bottom_in_level4](models/pictures/issue613_fillet_top_bottom_in_level4.png)
![issue613_fillet_top_bottom_out_level4](models/pictures/issue613_fillet_top_bottom_out_level4.png)

**The issue models.** An object a file holds keeps its level. Made at
level 4, of the ten objects of the 29 models that offset, two change:
#613's Thickness as above, and #662's (1.2, the Intersection join):
1918.1739 with no end loose for 1908.1731 with an end 0.046 off, its wall
between z = 1 and z = 8 the value by hand (271.5077; 8.42 short before).
The other eight are the same to the digit.

**What it moved.** At level 4: the 18 cases of sec 41, 70 and 71 as
above; 44 lines of the corpus against level 3, all on #613's part and all
valid before and now (36 thicknesses, 8 offsets); not a line of the
sweep. At the levels below: nothing, not a case line of the suites, not a
line of the corpus or the sweep.

The corpus runs at a level now (`THICK_FIX_LEVEL=4 corpus/corpus.sh`),
and `corpus/baseline_level4.txt` is its result there.

**Validation** (`313767fc27` against `28112588a2`, on Linux): thickness
PASS=744 (704 + these 40) at level 0, at level 3 frozen and at level 4,
every other case line the same; boolean 111, draft 105, fillet 919 + 1
XFAIL at fix levels 0 to 4, the same line for line; the corpus as its
baseline at level 0 (1073 lines) and, at level 4, 126 lines from it
(`baseline_level4.txt`, made here); the sweep 928 of 928 at level 0 and at
level 4, the same line for line; the 29 issue models recompute as before;
FreeCAD's Python suite 4388 OK and its C++ test of the level with
`OCCTOffsetFixLevelLatest` at 4 (`d171a04be6`). Not run: macOS, thickness
levels 1 and 2.

## #613: the blends and the cylinder removed (`9bdefb1d40`, `e09fe137e3`, 2026-11-16, sec 75)

**Where it was met.** Sec 70's list of what is left of the corpus on
#613's part: the eleven blends made as B-splines (faces 2, 4 to 6, 8 to
14), each removed alone with the Arc join, were refused at 0.5 and at 1,
either way, and so was the cylinder under the cone (face 3).

**What was broken, the blends** (`9bdefb1d40`). A blend is tangent to the
faces beside it, so the wall is closed by a tube round each of its edges,
and a tube's edge on the removed face is found point by point: a circle
round each point of the edge, in its normal plane, met with the face's
surface (`TangentTubeEdgeOnCap`, sec 34). These blends are B-splines that
end where their faces do. At the two ends of a blend's end edge, where the
corner is not square, the circle passes 0.02 to 0.05 outside the long edge
beside it, off the surface: 19 points of the 21 found, two not, and the
edge given up -- no tube, the shell open there, refused. The two points
lie past where the next tube's edge crosses this one, and are cut off in
the end.

**The fix.** Where the surface is a B-spline or a Bezier that is not
periodic and the circle meets it nowhere, the point is found on the
surface carried on past its bounds, by Newton's steps from the point found
next to it. Carried on by the surface's own last span, not by an extension
of it (`GeomLib::ExtendSurfByLength` keeps the parameters inside the
bounds and has others outside): the edge's pcurve then stays one on the
removed face. No further off the surface than half the radius.

**What was broken, the nearly tangent edges** (`e09fe137e3`). An edge of
a removed face is closed by a tube where the face and its neighbour are
tangent within the analysis' tolerance -- the tolerance over half the
offset: wider for a thin wall than for a thick one. Past it the
neighbour's offset is carried on to the removed face's surface, which a
degree off tangent it reaches 57 thicknesses on, if at all. The part's
long blends meet its corner blends 0.9 deg off (0.0158 rad): tangent by
that tolerance at 0.5 and not at 1. Its cylinder meets the cone 1.5 deg
off, and the cone's offset carried on down never comes to the cylinder's
surface -- sec 70 had it that there is no answer of this kind. There is
one of the tubes' kind: the wall is what lies within the thickness of the
faces that stay, and round the crease that is a tube.

**The fix.** `MakeThickSolid`, refused both ways of the loops (sec 60),
and a removed face having an edge within 0.1 rad of tangent (the
analysis' weak tangency) that is not within its tolerance: once more with
such edges closed by a tube, either way of the loops, and the answer taken
only where it is sound -- valid and nowhere through itself (BOP's check).
After a refusal only: what had an answer keeps it, at every level.

**The results** (`run_tests.py`; each at the suite's level, 3 at most, and
at level 4, where the volumes are others for sec 74's crease):

| Case | Removed | Up to level 3 | Level 4 |
|------|---------|---------------|---------|
| `issue613_blend_f2_out0.5`, `_in0.5` (and `f6`, its other half) | half the long blend on the right | 3614.0645, 3453.1586 | 3628.3739, 3466.2519 |
| `issue613_blend_f12_out0.5`, `_in0.5` | the long blend on the left | 3581.5236, 3429.3979 | 3595.8266, 3442.4798 |
| `issue613_blend_f4_out0.5`, `_in0.5` (and `f8`) | a corner blend | 3643.9898, 3474.7121 | 3658.2869, 3487.7925 |
| `issue613_blend_f11_out0.5`, `issue613_blend_f14_out0.5` | the corner blends on the other side | 3644.0083 | 3658.3075 |
| `issue613_blend_f5_in0.5`, `_in1` (and `f9`, `f10`, `f13`) | a blend beside the top | 3474.3593, 6774.2630 | 3487.4382, 6799.2378 |
| `issue613_blend_f8_out1`, `_in1` | a corner blend at 1, by the last attempt | 7451.2253, 6774.4527 | 7481.0829, 6799.4308 |
| `issue613_cylinder_out0.5`, `_in0.5`, `_out1`, `_in1` | the cylinder, by the last attempt: two solids, the upper part and the bottom, a disc of pi 22.5^2 by the thickness | 2293.6306, 2197.8106, 4736.4219, 4351.5662 and the disc | the same |

All valid. Each of the 26 is read by points, at level 0 and at level 4
(the cylinder's are the same solids at both): 1500 at random about the
removed face, each in the wall exactly where it
is on the right side of the part and nearer than the thickness to a face
that stays -- which is the tubes' rule too, a tube being what lies within
the thickness of an edge. Not a point wrong. (Outward, a point whose
nearest kept point lies on an edge where the removed face's neighbour
stands at an angle is not read: there the wall ends flush with the removed
face's surface. That is the cylinder's edge with the bottom.) The 20 of
the first fix are read over the whole part as well, in the way of sec 70:
1200 points each, none wrong. And sec 74's results, the top and the bottom
removed at level 4, where the blends' 0.9 deg creases are cut too: 3000
points each over the whole part, at 2 and 0.5 either way, none wrong.

![issue613_blend_f12_out0.5](models/pictures/issue613_blend_f12_out0.5.png)
![issue613_blend_f4_in0.5](models/pictures/issue613_blend_f4_in0.5.png)
![issue613_blend_f8_out1](models/pictures/issue613_blend_f8_out1.png)
![issue613_cylinder_in1](models/pictures/issue613_cylinder_in1.png)

**What is left of the corpus' 168.** 106 refused, none throwing; 62 made
(36 before).

- *The long blends at 1 (faces 2, 6, 12).* A long blend is 3.21 wide at
  its ends and narrows to 1.75 at its lowest point: under 2 over the
  middle third of face 12's length (faces 2 and 6 are the two halves of
  the one on the right and narrow the same way toward their common end).
  At 1 the two rims overlap there. With the
  end edges closed by tubes (the last attempt) face 12 comes out valid,
  its two long tubes through each other and their edges on the blend
  crossed (BOP's check; 29 points of 2942 about the place wrong, a sliver
  0.7 x 2.6 x 0.4): nothing cuts a tube by one that is not its
  neighbour. Not taken, by the soundness test.
- *The corner blends (faces 4, 8, 11, 14)*, four mirror images, 3.2 to
  3.4 wide: an opening is left at 1. Made: all four at 0.5 outward, 4 and
  8 at 0.5 inward, 8 at 1 either way. Not made: 11 and 14 at 0.5 inward
  (face 11: a tube's end arc at a corner is left free and the shell is
  open there), 4 at 1, 11 and 14 at 1. The
  faces differ in their orientation and in what lies beside them (the
  long blend in one face or in two). Not traced further.
- *The blends beside the top (faces 5, 9, 10, 13), outward.* Their edge
  with the top stands at a right angle, and where its tube ends the corner
  between the two tubes and the removed face is a piece of sphere whose
  arc on the removed face is not found (`TangentCornerNoArc`): from its
  4th to 10th point of 21 on, the arc has left the blend's surface, and
  with the surface carried on by its own span (tried) it is still not
  found. Not traced further.
- *The blends up to the ridge (faces 17, 20) at 1*: 0.90 from the faces
  that stay at their furthest, so the rims close over them: the answer
  would be of the sealed kind. Refused.
- *The cone (face 1)*: 22 tubes; not looked into.
- *The Intersection join*: nothing is made but the top, the bottom and
  (outward) one flat.
- *One edge.* Face 6 removed, 0.5 inward: the section of two tubes lies
  6.0e-5 off one of its pcurves under a tolerance of 4.9e-5. BRepCheck
  takes it, BOP's check names it (`BOPAlgo_InvalidCurveOnSurface`). Its
  mirror image (face 2) has none, nor have the other 45 results looked at
  (25 of these 26 and 20 of those made before).

**What it moved.** 26 lines of the corpus at level 0 and the same 26 at
level 4, from refused to made (`corpus/baseline.txt`,
`corpus/baseline_level4.txt`). Nothing else: not a case line of the
suites, not a line of the sweep.

**Validation** (`e09fe137e3` against `313767fc27`, on Linux): thickness
PASS=792 (744 + these 48) at level 0, at level 3 frozen and at level 4,
every other case line the same; boolean 111, draft 105, fillet 919 + 1
XFAIL at fix levels 0 to 4, the same line for line; the corpus as its
baselines at level 0 and at level 4 but for the 26 lines made here; the
sweep 928 of 928 at level 0 and at level 4, the same line for line; the 29
issue models recompute as before; FreeCAD's Python suite 4388 OK
(`d171a04be6`). Not run: macOS, thickness levels 1 and 2.

## #613: the corner blends, a section's end beside the corner (`544d3a920a`, 2026-11-16, sec 76)

**Where it was met.** Sec 75's list of what is left: the four corner
blends (faces 4, 8, 11, 14) are mirror images of each other, and of the
sixteen runs on them eight were made: all four at 0.5 outward, 4 and 8 at
0.5 inward, 8 at 1 either way.

**What was broken.** A corner blend is closed by four tubes, and two
tubes that start from one corner of the blend -- from one vertex of the
offset, where the offsets of the two faces beside the blend meet -- have
their section run from that vertex down to where their edges on the blend
cross. The tubes all but touch there, so the section's end is found a
little off the vertex, and `BRepOffset_Tool::Inter3D` puts it on the
vertex where it is within a thousandth of the smaller face's size of it
(the filleted dome's corners, sec 35). At the corner where a corner blend,
the long blend beside it and the cone meet -- where the long blend stands
0.9 deg off the corner blend (sec 75) -- with face 11 removed 0.5 inward
the section ends 0.0033 off the vertex, a thousandth of the smaller tube
being 0.0032. Left where it was, it cut a piece 0.0033 long off the upper
edge of one tube in that tube's loop alone (`BRepAlgo_Loop`'s `CutEdge`):
the pieces were in one face each, the shell open along them, and every
face of the offset was dropped in turn. On the mirror side the section is
put on the vertex -- it ends within the thousandth there. The long blend
is one face on this side (face 12) and two on the other (2 and 6):
modelled twice, a little otherwise.

**The fix.** The last attempt of sec 75 -- after a refusal both ways of
the loops -- is made also where a section ended between one and five
thousandths of the smaller face's size from a vertex both faces have, and
puts such an end on the vertex (`BRepOffset_Tool::SetWideSectionSnap`,
`HasNearSectionEnd`, static functions for the calling thread). After a
refusal only: what had an answer keeps it.

**The results** (`run_tests.py`, `issue613_blend_f<face>_<way><value>` at
the suite's level, 3 at most, and `_level4`):

| Removed | Offset | Up to level 3 | Level 4 |
|---------|--------|---------------|---------|
| face 4 | 1, -1 | 7451.2254, 6774.4527 | 7481.0830, 6799.4308 |
| faces 11 and 14 | -0.5 | 3474.7235 | 3487.8039 |
| faces 11 and 14 | 1, -1 | 7451.2691, 6774.4680 | 7481.1316, 6799.4462 |

All valid and nowhere through themselves (BOP's check), no edge further
from its pcurve than its tolerance, and the volumes those of their mirror
images to 6e-6 (faces 4 and 8 to the last digit but one; 11 and 14
against them by what the two models of the long blend differ). Each is
read by 1500 points about the removed face, as in sec 75, at level 0 and
at level 4: not a point wrong.

No picture: the four are face 8's (sec 75), mirrored.

**What is left of the corpus' 168.** 98 refused; 70 made. Sec 75's list
without the corner blends. Two of sec 74's four refusal cases (faces 11
and 14 at 0.5 inward, the Arc join, at level 4) are made now, and are
cases of this section.

**What it moved.** 8 lines of the corpus at level 0 and the same 8 at
level 4, from refused to made. Nothing else: not a case line of the
suites, not a line of the sweep.

**Validation** (`544d3a920a` against `e09fe137e3`, on Linux): thickness
PASS=806 (792, less the two refusal cases that are made, plus these 16) at
level 0, at level 3 frozen and at level 4, every other case line the
same; boolean 111, draft 105, fillet 919 + 1 XFAIL at fix levels 0 to 4,
the same line for line; the corpus as its baselines at level 0 and at
level 4 but for the 8 lines made here; the sweep 928 of 928 at level 0
and at level 4, the same line for line; the 29 issue models recompute as
before; FreeCAD's Python suite 4388 OK (`d171a04be6`). Not run: macOS,
thickness levels 1 and 2.

## A box with its top edges filleted, the top removed: a tube that closes to a point (`56dbb35957`, 2026-11-16, sec 77)

**Where it was met.** A probe of plain shapes beside #613's part: a box
with its four top edges filleted, a cylinder with its top edge filleted,
a box with its upright edges and then its top edges filleted, a slot
shape likewise -- the top removed, 0.5 and 1 either way, both joins. With
the Arc join fifteen of the sixteen were right; the box with four
fillets, outward, was not.

**What was broken.** The result was an invalid solid at any thickness
(four faces `BRepCheck_UnorientableShape`), its volume right. Two fillets
of the box meet in a mitre, a sharp edge that fades out at the corner of
the top: there both fillets' normals are the top's. Outward the mitre is
rounded by a tube, and the tube closes to a point at that corner, between
the ends of the two fillets' offset edges -- two vertices at one point.
`BRepOffset_Offset::Init` flags a tube's end degenerated where its two
edges end in one vertex; with two it built an edge of no length. The
loops then rebuilt the tube's face with one of the two vertices merged
into the other, the edge of no length went with it, and the face's wire
was left open at the pole of its surface: three edges where there are
four in (u, v).

**The fix.** Three places. `BRepOffset_Offset::Init`: an end the tube is
given no edge for, whose two vertices are one point, is degenerated as
the end on one vertex is. `BRepOffset_MakeLoops`: such an edge is not cut
at the vertex one of its two was rebuilt on; it goes to the loop as it
is. `BRepAlgo_Loop`: the pole's edge, put on the vertex its wire reaches
the pole at, takes the way round the wire wants of it where that is plain
(turned it closes the wire in (u, v), as it is it does not) -- the edge
has the orientation its face gave it, and the wire may have been walked
the other way round. No fix level: the result was invalid.

**The results.** Worked out by hand (`run_tests.py`, `_roundtop_top_out`,
`_roundtop_top_in`). The box with its top edges rounded is convex, so
grown by t it gains A t + M t^2 + 4 pi t^3 / 3 (Steiner's formula; A its
area, M the integral of its mean curvature, along a mitre half the angle
between the fillets' normals, acos(sin^2), by the length). Outward the
skin is that less the column over the top plus the lip the tubes leave
round the opening; inward it is the box less the box shrunk by t, less
the same column, plus the same lip.

| Case | By hand | Before | Upstream 8.0.1 |
|------|---------|--------|----------------|
| `roundtop_top_out0.5`, `_out1` (10 x 8 x 6, r 2) | 181.3999, 407.5290 | the same, invalid | 165.2711, 353.0728, valid |
| `roundtop_top_in0.5`, `_in1` | 142.9159, 254.8319 | the same, valid | 147.3223, 257.7906, invalid |
| `roundtop_20x30x10_top_out1`, `_out2` | 1947.9537, 4406.1158 | the same, invalid | 1744.1127 at 1, valid |
| `roundtop_20x30x10_top_in1` | 1551.8938 | the same, valid | 1765.9203, invalid |

![roundtop_top_out1](models/pictures/roundtop_top_out1.png)

**What is left.** The same probe with the Intersection join: refused
where the top is tangent to its neighbours all round (the box with four
fillets either way; the box with its upright edges filleted too either
way; the cylinder and the slot shape inward), made outward on the
cylinder and the slot shape. Upstream gives the solid back unhollowed
inward (5917.2271 for the box of 20 x 30 x 10). The closure of a tangent
edge the Intersection join has (sec 9, `BRepOffset_Analyse::
TreatTangentCaps`) is made for a straight edge that ends on faces across
it, not for one that meets another tangent edge at a corner nor for a
curved one.

**What it moved.** Nothing made before: not a case line of the suites,
not a line of the corpus or of the sweep.

**Validation** (`56dbb35957` against `544d3a920a`, on Linux): thickness
PASS=813 (806 + these 7) at level 0, at level 3 frozen and at level 4,
every other case line the same; boolean 111, draft 105, fillet 919 + 1
XFAIL at fix levels 0 to 4, the same line for line; the corpus as its
baselines at level 0 and at level 4; the sweep 928 of 928 at level 0 and
at level 4, the same line for line; the 29 issue models recompute as
before; FreeCAD's Python suite 4388 OK (`d171a04be6`). Not run:
thickness levels 1 and 2. On Intel macOS (2026-11-16, `d075006c59`) the
suite is PASS=813 at the three levels with the seven cases at these
volumes, and the corpus as both baselines.

## Plain shapes with blends: a probe, and four faults of a tube and a box (2026-11-16, sec 78)

**Where they were met.** Sec 77's fault was found on the first plain shape
tried beside #613's part, so the same was done on more: 22 shapes as a
FreeCAD user makes them -- boxes, cylinders, a slot shape, a hexagon, a
tube, a boss, a pocket, an L bracket, a wedge, a cone, with edges filleted
or chamfered -- every face removed in turn, 0.5 and 1 either way, both
joins, at FreeCAD's tolerance (1e-7): 1792 runs (`probe/`). Each result with the Arc
join is read by 400 random points in the shape's box: a point is in the
wall where it is on the right side of the part and nearer than the
thickness to a face that stays; not read at an edge of the removed face
its neighbour stands at an angle to, nor beyond the removed face's
surface unless the nearest kept point is on a tangent edge of it (the
wall is cut off flush there, but for the tubes' lips). And the shape
given is compared with itself before and after: every edge of every face
with its range, tolerance and pcurve's ends, the vertices, validity.

**What was found, with the Arc join** (896 runs): 632 right by the
points; 2 valid and wrong; 12 invalid; 250 refused. With the Intersection
join (896): 483 valid, not read (the points' rule is the Arc join's); 27
invalid; 385 refused; one that did not return. One run left its input
changed. Four faults are fixed here -- after them 640 right, 2 wrong
below level 5 and refused from it, 4 invalid, 250 refused with the Arc
join, 386 with the other -- and the rest is listed below.

**1. A thick solid that did not return** (`cbba4ea216`,
`IntPatch_Intersection::CheckSingularPoints`). The tube (10 and 6 in
radius, 12 high, its two top edges filleted at 1) with the inner fillet
removed 1 inward, the Intersection join. The fillet's offset by its own
radius is a surface with no derivative across it, and the intersection's
check for singular points walks each boundary of a face in five points
until the surface has a derivative, `t += dt`: a boundary of no length in
its parameter has `dt = 0`, and the loop never ended. It ends after one
point there. Upstream's code, any client's: refused now, at once.

**2. A refusal that left the shape given invalid** (`d8047fb86e`,
`BRepAlgo_Loop`, `BRepOffset_MakeLoops::BuildOnContext`). The same tube,
the outer fillet removed 1 inward with the Intersection join: refused --
and afterwards the tube had eight vertices for six and two faces
`BRepCheck_UnorientableShape`, so that every thick solid made of the same
shape object after it was invalid (the bottom removed 0.5 outward:
701.8818, invalid). That is a script that keeps its shape; FreeCAD on
this fork freezes a property's shape value by default
(`ImmutableShapeValues`), and the suite runs unfrozen to see such
edits. The loops on a removed face take the face's own edges
as they are -- the shape's, shared with the faces beside it -- and where
a vertex of the new edges lay on the vertex of such an edge, the loop put
the shape's edge on the new vertex, as it does with any edge it stores
later (`StoreInMVE`): the fillet's two closed edges were on new vertices
and the seams beside them on the old. An edge of the shape given keeps
its vertex now and the edges stored on the other one take it
(`BRepAlgo_LoopInputEdges`, a set for the calling thread, which
`BuildOnContext` fills with the removed faces' edges).

**3. The box of sec 77 with a side removed outward** (`bef684f080`,
`BRepAlgo_Loop`). Invalid at 0.5 and at 1, each of the four sides: the
mitre's tube ends on the removed face there, and its pole's edge, kept
in the wire that holds its own vertex, went in as its face had it -- the
other of the two ways sec 77 turned it. One rule for both now.

**4. Two tubes through each other: offset fix level 5** (`7846725cda`,
`BRepOffset_MakeOffset::ToContext`). The tube with either fillet removed
1 outward, the Arc join: a valid solid of 6476.7086 (the inner fillet:
6489.9569) where the whole tube is 2391.1690. The fillet is tangent to
the faces on both sides, each of its two edges is closed by a tube that
turns into the fillet, and each tube is cut by the fillet alone. The
fillet is 1.57 wide: each tube's edge on it lies under the other tube
(60 deg round the fillet from its own edge, the two together 120 of the
fillet's 90), and the two tubes pass through each other. Nothing cuts a
tube by one it meets at no vertex (sec 75, the long blends at 1). From
level 5 that is refused: a point of a tube's edge on the removed face,
on that face, nearer than the thickness less a thousandth to another
tangent edge of the face that has a tube and shares no vertex with this
one. A point under the tube of an edge that does share a vertex with
this one is not counted, for that tube cuts this one off there: #613's
corner blends at 1, 1.81 wide at one end, are made right (sec 76), the
two long tubes meeting under the end's -- the first form of the test
refused those eight runs of the corpus. Two tubes that just touch are no
answer either: the tube's top, 2 wide, removed 1 outward was an invalid
solid at every level, and is refused from level 5 (the nearness is the
thickness and a thousandth of it). Below level 5 nothing changes; an
object a document holds keeps its level.

**The cases** (`run_tests.py`):

| Case | What |
|------|------|
| `tube_fillet_inner_in1_join_refused` | refused; it did not return |
| `tube_fillet_outer_in1_join_input_kept` | the fillet refused, the tube as it was, and its bottom removed 0.5 outward after it: 701.8818, valid |
| `roundtop_20x30x10_long_side_out0.5`, `_out1` | 979.4700, 2048.0806; invalid before |
| `roundtop_20x30x10_short_side_out0.5`, `_out1` | 1019.4700, 2128.0806; invalid before |
| `tube_fillet_outer_out1_refused_level5`, `_inner_` | refused at level 5 |
| `tube_fillet_outer_out0.5_level5`, `_inner_` | 788.1723, 801.1296 as at every level: the fillet is wide enough |
| `tube_fillet_top_out1_refused_level5` | the top, 2 wide, removed 1 outward: refused at level 5 (invalid below) |
| `tube_fillet_top_out0.5_level5` | 791.6257 as at every level |

The four sides are read by 3000 points each: not a point wrong.

![roundtop_20x30x10_long_side_out1](models/pictures/roundtop_20x30x10_long_side_out1.png)
![tube_fillet_outer_out1_refused_level5](models/pictures/tube_fillet_outer_out1_refused_level5.png)

**What is left of the probe**, the Arc join first:

- *A corner of the removed face where three faces that stay meet*: 136
  of the 250 refusals are the two chamfered boxes with a side or a
  chamfer removed (the box with every edge chamfered: all 104). At such
  a corner the offsets of two faces that share only that vertex must cut
  each other, and the Arc join intersects faces across an edge only;
  upstream throws there or gives the part back unhollowed (sec 79 makes
  36 of them, the inward ones). The fillets
  of the boxes (`box_top4` 16, `box_all12` 33, `box_round` 9, `hex_top`
  24) and the pocket's walls (24) are refused likewise; not traced one
  by one.
- *Invalid*: the box with its upright edges and its top edges filleted,
  an upright fillet removed (three runs, several faces unorientable);
  the tube's top removed 1 outward (BRepCheck's analyzer says invalid,
  FreeCAD's check names nothing). Not traced.
- *The Intersection join*: refused where the removed face is tangent to
  its neighbours along a curved edge or along two edges that meet (sec
  77, what is left); 27 invalid, 25 of them the box with every edge
  chamfered. The valid ones are not read: the points' rule is the Arc
  join's.
- With a tolerance of 1e-3, as the sweep passes it, one more run did not
  return in five minutes (the pocket with its floor's edges filleted, a
  side face removed 1 outward, the Intersection join: the loops' faces
  are sorted one against every other, `BRepAlgo_FaceRestrictor`). Not at
  1e-7, where it is refused in a second. Not traced.

**What it moved.** Nothing made before: not a case line of the suites,
not a line of the corpus or of the sweep, at levels 0 to 4. At level 5
the suite, the corpus and the sweep are as at level 4 but for the cases
above.

**Validation** (`7846725cda` against `56dbb35957`, on Linux): thickness
PASS=825 (813 + these 12) at level 0, at level 3 frozen, at level 4 and
at level 5, every other case line the same and level 5's lines those of
level 4; boolean 111, draft 105, fillet 919 + 1 XFAIL at fix levels 0 to
4, the same line for line; the corpus as its baselines at level 0 and at
level 4, and at level 5 as at level 4; the sweep 928 of 928 at levels 0,
4 and 5, the same line for line; the 29 issue models recompute as before;
FreeCAD's Python suite 4388 OK with new objects at level 5 (`82896672ef`);
the probe with the four fixes differs from the one before in the runs
named here and no other. Not run: macOS, thickness levels 1 and 2.

## A chamfered box: two offsets that meet at a vertex alone (`f683997bb8`, 2026-11-16, sec 79)

**Where it was met.** Sec 78's probe, the largest group of what it left:
of the box with its four top edges chamfered (20 x 30 x 10, chamfers of
2) and the box with all twelve, 136 of the 144 runs with the Arc join
were refused, and with the Intersection join 25 of the second box's were
invalid (a long side removed 0.5 inward: 4730.3015 for 844.9916).

**What was broken.** A side of the first box has, at each end of its top
edge, a corner where three faces that stay meet: the next side and two
chamfers. Inward the offsets of the next side and of the chamfer above
the removed side -- two faces that share that vertex and no edge -- cut
each other from the corner's offset to the removed face. The Arc join
intersects the offsets of faces across an edge (`ConnexIntByArc`), and
each offset with the removed face at that face's vertices
(`ContextIntByArc`); not two offsets that meet at a vertex alone. The
two came out whole, the shell open along them, and every face of the
offset was dropped in turn. Traced on the first box, a long side 0.5
inward: the next sides' offsets 20 x 8 and the chamfer's whole. Upstream
throws there outward and gives the box back unhollowed inward.

**The fix.** `MakeThickSolid`, after its other ways: where every face of
the shape is a plane and the caller did not ask for Intersection, once
more with it -- every pair of faces intersected -- either way of the
loops. An answer is taken where it is valid and crosses itself nowhere,
opens through the faces removed (`OpensNowhere`) and weighs no more than
a skin can: half the thickness times its area (`IsNoHeavierThanASkin`;
a wall between a surface and its offset is the thickness times the mean
of the two areas, less where two offsets cut each other, no more where a
tube or a piece of sphere joins them, by Steiner's formula). An invalid
answer is replaced so too -- made on another object first, so that it
stays where the new one is none. No fix level: what was made validly is
made as it was.

Of planes only. Tried on any shape, the corpus had three of #613's
blends at 1 back as valid solids of 43667, clean by BOP's check, where
the part is 21192, and one run past its two minutes; the weight above
would have refused the three, and is kept for that.

**The results.** Worked out by booleans (`run_tests.py`,
`_polyhedron_wall_in`): inward the skin of a convex polyhedron is the
polyhedron less what is left of it with every plane that stays moved in
by the thickness -- half spaces, cut one after another.

| Case | By booleans | Before |
|------|-------------|--------|
| `chamferbox_top4_long_side_in0.5`, `_in1` | 882.7938, 1696.4934 | refused |
| `chamferbox_top4_short_side_in0.5`, `_in1` | 918.0083, 1757.3513 | refused |
| `chamferbox_top4_long_chamfer_in0.5`, `_short_` | 959.1025, 968.6735 | refused |
| `chamferbox_top4_long_chamfer_in1_refused`, `_short_` | refused: the chamfer is 2.83 wide and the rims of the top and of the side reach 1.41 into it each | refused |
| `chamferbox_all_bottom_in0.5`, `_in1` | 719.5627, 1388.0285 | refused |
| `chamferbox_all_bottom_join_in0.5`, `_in1` | the same | invalid, 718.2264 and 1382.5471 |
| `chamferbox_all_long_side_join_in0.5` | 844.9916 | invalid, 4730.3015 |
| `chamferbox_all_corner_in0.5_refused` | refused: a corner's facet is covered whole by the rim | refused |

On the probe: the Arc join 36 runs from refused to right by its points
(all inward: 12 of the first box, 24 of the second); the Intersection
join ten from invalid and two from refused to valid, at the Arc join's
volumes; every other run as it was.

![chamferbox_top4_long_side_in0.5](models/pictures/chamferbox_top4_long_side_in0.5.png)
![chamferbox_all_long_side_join_in0.5](models/pictures/chamferbox_all_long_side_join_in0.5.png)

**What is left.** With the Arc join 100 runs of the two boxes stay
refused: the 68 outward, where every pair intersected finds no sound
answer either (sec 80 makes the first box's sixteen), and 32 inward -- the sixteen chamfers at 1
and the eight corner facets at 0.5 and at 1, whose opening the skin
closes. The shapes that
are not all planes (the fillets of the boxes, the pocket's walls) are as
sec 78 left them.

**What it moved.** Nothing made validly before: not a case line of the
suites at any level, not a line of the corpus (levels 0, 4 and 5) or of
the sweep (levels 0, 4 and 5).

**Validation** (`f683997bb8` against `7846725cda`, on Linux): thickness
PASS=839 (825 + these 14) at level 0, at level 3 frozen, at level 4 and
at level 5, every other case line the same; boolean 111, draft 105,
fillet 919 + 1 XFAIL at fix levels 0 to 4, the same line for line; the
corpus as its baselines at levels 0 and 4, and at level 5 as at level 4;
the sweep 928 of 928 at levels 0, 4 and 5, the same line for line; the 29
issue models recompute as before; FreeCAD's Python suite 4388 OK
(`82896672ef`); the probe differs from sec 78's in the 48 runs above and
no other. Not run: macOS, thickness levels 1 and 2.

## The chamfered box outward: two tubes at one vertex of the removed face (`27e8923907`, 2026-11-16, sec 80)

**Where it was met.** Sec 79's list of what is left: the box with its
four top edges chamfered, a side or a chamfer removed outward with the
Arc join -- sixteen runs of the probe, every face but the top and the
bottom, refused. Upstream throws there (`BRepAlgo_Image::Bind`). Boxes
whose sides lean (5 and 20 deg) and a wedge are made valid, every face,
either way, both joins, and seven of those runs read by 1500 points each
are right: there one convex edge ends at each vertex of the removed
face, askew, and its tube is cut by that face.

**What was broken.** At each end of the removed side's top edge two
convex edges of the faces that stay end on the removed face: the next
side's edge with its chamfer, and the mitre of the two chamfers. Each is
rounded by a tube, and the vertex has the two tubes' ends for images
(`BuildOffsetByArc`, "Particular processing if V is at least a free
border"). Three places took such a vertex to have one image.

- `BRepOffset_Inter3d::ContextIntByArc` gave every tube at the vertex
  the first image for its trace on the removed face. The second tube's
  own was not on it, it was passed over, and that tube was never cut by
  the removed face: its end stood 0.35 beyond it.
- Where the new edges replace the old (`BuildOffsetByArc`'s tables,
  `MakeOffsetShape`'s images), every other image of what a new edge came
  from was replaced by it: for an edge its older states, for a vertex the
  other tube's end. With the first place mended, the first tube had the
  second's trace for its end, and the edges' intersection met an edge
  with no curve on the face it was asked on.
- The mitre's tube is stretched to the removed face (`ExtentFace`) and
  has its edge with the chamfer made again, on a vertex of its own. The
  chamfer's offset touches the removed face in a vertex only, is cut by
  nothing, and kept the old edge: the two copies in one face each, the
  shell open along them (`BRepOffset_MakeLoops::BuildFaces` rebuilt a
  face only where one of its edges had been cut).

**The fix.** Each tube takes the image of the vertex that lies on it; a
vertex's images are not replaced by each other; a face that is to have
an edge it was not built with is rebuilt. No fix level: nothing made
before changes.

**The results.** Worked out by booleans (`run_tests.py`,
`_polyhedron_wall_out`): the box grown by the thickness -- its faces
pushed out, a cylinder round every edge, a ball at every vertex -- cut
off at the removed face's plane, less the box.

| Case | By booleans | Before |
|------|-------------|--------|
| `chamferbox_top4_long_side_out0.5`, `_out1` | 948.4371, 1958.5756 | refused |
| `chamferbox_top4_short_side_out0.5`, `_out1` | 992.6323, 2055.3566 | refused |
| `chamferbox_top4_long_chamfer_out0.5`, `_out1` | 1030.6271, 2126.3932 | refused |
| `chamferbox_top4_short_chamfer_out0.5`, `_out1` | 1049.2327, 2172.5315 | refused |

On the probe each of the sixteen is right by its points too, and every
other run is as it was.

![chamferbox_top4_long_side_out0.5](models/pictures/chamferbox_top4_long_side_out0.5.png)

**What is left.** The box with all twelve edges chamfered stays refused
outward (52 runs). At a corner of a removed side the corner's facet
touches that side in a vertex only and its offset passes through the
side's plane; the shell is open round it. Sec 81.

**What it moved.** Nothing made before: not a case line of the suites at
any level, not a line of the corpus (levels 0, 4 and 5) or of the sweep
(levels 0, 4 and 5).

**Validation** (`27e8923907` against `f683997bb8`, on Linux): thickness
PASS=847 (839 + these 8) at level 0, at level 3 frozen, at level 4 and at
level 5, every other case line the same; boolean 111, draft 105, fillet
919 + 1 XFAIL at fix levels 0 to 4, the same line for line; the corpus
as its baselines at levels 0 and 4, and at level 5 as at level 4; the
sweep 928 of 928 at levels 0, 4 and 5, the same line for line; the 29
issue models recompute as before; FreeCAD's Python suite 4388 OK
(`82896672ef`); the probe differs from sec 79's in the sixteen runs
above and no other. Not run: macOS, thickness levels 1 and 2.

## The box with every edge chamfered, outward: a facet beyond the removed face's corner (`f30bae47f5`, 2026-11-16, sec 81)

**Where it was met.** Sec 80's list of what is left: the box with all
twelve edges chamfered, any face removed outward with the Arc join, 52
runs of the probe refused.

**What was broken.** At a corner of a removed side the corner's facet --
a triangle, its normal along the box's diagonal -- touches the side in
one vertex, and its offset passes through the side's plane: beyond the
side's own outline, past its corner, 0.29 through at a thickness of 0.5.
`ContextIntByArc` intersects the offset of every face at a vertex of
the removed face with that face as it is (`CFV_E_Inter_`), not carried
on: no section. The tubes on either side of the facet were cut by the
removed face (sec 80) and the facet's offset was not: its two edges
with them stood whole beside the tubes' cut ones, and the shell was open
round it.

**The fix.** Where that intersection finds nothing, the face touches
the removed one at the vertex alone, both are planes, and the face's
offset of the vertex lies beyond the removed face's plane, the offset is
intersected with that plane carried on (`EnLargeFace`), and the section
that passes the vertex as near as the two planes' line does is taken.
No fix level: nothing made before changes.

**Why so narrowly.** The first form took any two surfaces and every
section the enlarged face gave. It made the 52 -- and of the probe's
other runs with the Arc join 153 that were right came back refused
(111), wrong by the points (37) or invalid (5), the corpus changed in 18
lines and the sweep in 32: sections of the removed face's surface with
offsets far from the vertex. The cases of this section and the booleans'
volumes passed with either form; the probe, the corpus and the sweep are
what told them apart.

**The results.** By booleans (`_polyhedron_wall_out`, sec 80):

| Case | By booleans |
|------|-------------|
| `chamferbox_all_long_side_out0.5`, `_out1` | 904.2196, 1866.8908 |
| `chamferbox_all_bottom_out0.5`, `_out1` | 769.7561, 1589.0368 |
| `chamferbox_all_short_side_out1` | 1944.7447 |
| `chamferbox_all_chamfer_out0.5` (the chamfer of a long side with the bottom) | 946.7135 |
| `chamferbox_all_corner_out0.5` | 992.5678 |

On the probe the 52 are right by its points, and every other run is as
it was. With the Arc join the probe now stands at 744 right, 2 wrong
below level 5 and refused from it, 4 invalid and 146 refused, for 632,
2, 12 and 250 at the start of sec 78.

![chamferbox_all_long_side_out0.5](models/pictures/chamferbox_all_long_side_out0.5.png)

**What is left of the probe, with the Arc join.** The 146 refusals:
blend faces themselves removed (the boxes' fillets and corner spheres,
the hexagon's and the pocket's fillets, a fillet of the slot shape and
the countersink at 1: 100), the pocket's walls inward (8), the chamfers
and corner facets whose opening the skin closes (32), and the tube 1
inward, the radius of its fillets (6). None is traced. The 4 invalid: an upright
fillet of the box with all its edges rounded (3) and the tube's top
removed 1 outward below level 5.

**What it moved.** Nothing made before: not a case line of the suites at
any level, not a line of the corpus (levels 0, 4 and 5) or of the sweep
(levels 0, 4 and 5).

**Validation** (`f30bae47f5` against `27e8923907`, on Linux): thickness
PASS=854 (847 + these 7) at level 0, at level 3 frozen, at level 4 and at
level 5, every other case line the same; boolean 111, draft 105, fillet
919 + 1 XFAIL at fix levels 0 to 4, the same line for line; the corpus
as its baselines at levels 0 and 4, and at level 5 as at level 4; the
sweep 928 of 928 at levels 0, 4 and 5, the same line for line; the 29
issue models recompute as before; FreeCAD's Python suite 4388 OK
(`82896672ef`); the probe differs from sec 80's in the 52 runs above and
no other. Not run: macOS, thickness levels 1 and 2.

## Convex polyhedra held against booleans, and the Intersection join where it is the Arc join (`e5637b606b`, 2026-11-16, sec 82)

**A bench.** The probe reads an Arc result by random points, which
passes a small fault and says nothing of the Intersection join. For a
convex polyhedron the skin is known exactly, by booleans that share
nothing with the offset (`probe/poly.py`, `probe/poly.sh`):

- inward, either join: the polyhedron less what is left of it with
  every plane that stays moved in by the thickness;
- outward, the Intersection join: every plane that stays moved out, the
  removed face's as it is, less the polyhedron;
- outward, the Arc join: the polyhedron grown by the thickness (its
  faces pushed out, a cylinder round every edge, a ball at every
  vertex), cut off at the removed face's plane, less the polyhedron --
  where no face beside the removed one stands at less than a right
  angle to it. At a sharper edge the neighbour's offset is carried on
  to the removed face's plane, t^2 (tan b - b) / 2 a length more than
  the cylinder's sector (b the angle short of a right one), and the
  bench gives such a run no reference: a prism on a triangle read 0.32
  over at 0.5 for that, and is not wrong.

Fifteen shapes -- a box; boxes with chamfers of 2, of 2 by 1 and of 1
by 3 on the top edges, on every edge, on one edge and on two; two boxes
whose sides lean; a wedge; prisms on a triangle, a pentagon and a
hexagon; a box with a corner cut off; a hexagon with its top edges
chamfered -- every face, 0.5 and 1, either way, both joins: 1088 runs.

**What it found.** With the Arc join nothing wrong that has a
reference. With the Intersection join inward 28 invalid and a number
refused where the Arc join is right: the box with every edge chamfered
(15), chamfers of 1 by 3 (a side or an end removed: 4 invalid, 4
refused), the chamfered hexagon (a side: 8 invalid, 4 refused).

**The fix.** The two joins differ at an edge between two faces that
stay which the Arc join rounds with a tube (a concave one inward, a
convex one outward) and at an edge where a removed face is tangent to
its neighbour. A shape that has neither has one skin for both.
`MakeThickSolid`, asked for the Intersection join and left with no
valid answer on such a shape, makes the Arc join's -- as that join
makes it, with every pair of faces intersected where the shape is all
planes (sec 79) -- on another object first, so that this one keeps what
it has where there is none. No fix level: what was valid is as it was.

**The cases** (`run_tests.py`, `_same_join_cases`; the references by
`_polyhedron_wall_in`):

| Case | By booleans | Before, the Intersection join |
|------|-------------|-------------------------------|
| `chamfer1x3_end_in0.5`, `_in1`, and `_join_` | 925.4189, 1769.1707 | invalid |
| `chamfer1x3_side_in0.5`, `_in1`, and `_join_` | 885.1375, 1698.0449 | refused |
| `hexchamfer_side_in0.5`, `_in1`, and `_join_` | 413.9746, 778.5125 | invalid |

No picture: the solids are the Arc join's.

**Where the bench stands.** 960 right of 1088 (928 before), and 30
with the Arc join outward that have no reference (the leaning boxes,
the prism on a triangle, the wedge). 4 invalid: a chamfer of the box
with every edge chamfered removed 1 inward with the Intersection join
(3), where the Arc join refuses, and the one chamfer of a box removed 1
inward with the Arc join. 94 refused: 90 inward, chamfers at 1 and
corner facets, by both joins alike (the skin closes the opening where
looked at, sec 79); and 4 outward that are made at 1 and refused at
0.5, the chamfers of 2 by 1 with the Arc join -- not traced.

**What it moved.** Nothing made validly before: not a case line of the
suites at any level, not a line of the corpus (levels 0, 4 and 5) or of
the sweep (levels 0, 4 and 5); of the probe's two sets (3352 runs) the
twelve runs of the box with every edge chamfered that were invalid with
the Intersection join, valid now.

**Validation** (`e5637b606b` against `f30bae47f5`, on Linux): thickness
PASS=866 (854 + these 12) at level 0, at level 3 frozen, at level 4 and
at level 5, every other case line the same; boolean 111, draft 105,
fillet 919 + 1 XFAIL at fix levels 0 to 4, the same line for line; the
corpus as its baselines at levels 0 and 4, and at level 5 as at level 4;
the sweep 928 of 928 at levels 0, 4 and 5, the same line for line; the 29
issue models recompute as before; FreeCAD's Python suite 4388 OK
(`82896672ef`). Not run: macOS, thickness levels 1 and 2.

## Two ends a hair apart: a chamfer removed outward (`d8c16903eb`, `1617767b34`, 2026-11-16, sec 83)

Found by the bench of sec 82: a box of 30 x 20 x 10 with chamfers of 2
by 1 on its top edges, a chamfer removed 0.5 outward with the Arc join,
refused -- and made at 1. A scan of four chamfered boxes (chamfers of
2 by 1, of 2, of 1 by 3 on the top edges; of 2 on every edge), two
chamfer faces each removed outward at 30 thicknesses from 0.05 to 1.5,
had 232 made of 240: chamfers of 2 by 1 refused from 0.45 to 0.55, and
chamfers of 1 by 3 at 0.05 (by hand: 0.04 too; made at 0.02 and 0.06).

**The first.** The tube round the box's upright edge and the tube round
the next chamfer's lower edge both end on the removed face, at one
point; their sections with it have a vertex each there. At 0.4 the two
are the same point to the last digit. At 0.5 one is 1.5e-7 above the
other, each vertex good to 1e-7. `BRepAlgo_Loop`, looking for vertices
of other edges that lie on an edge, passes over one at the edge's own
end -- by that vertex's tolerance alone, so that this one was not
passed over, and the section was taken as cut there: its piece (all of
it but 1.5e-7) put on the other vertex. The tube's other edges stayed
on its own vertex, and the shell had a free edge up the box's corner.
The end test now takes both vertices' tolerances (`d8c16903eb`).

**The second.** An edge two faces share, renewed in the loop of one of
them because a vertex at its end was, is given to the face still
holding the old one (`BRepOffset_MakeLoops::BuildFaces`, sec 71) --
where the two have the same curve, the same vertices and the same range
to 1e-9. The copy ends at the parameter of the vertex it was given,
which the loop had taken for the old one from 2e-7 away: with chamfers
of 1 by 3 at 0.05 the tube's upright edge was 9 long and its copy
9.0000002, the plane beside the tube kept the old edge, and the shell
was open along it. At 0.06 the faces come the other way round and the
plane is rebuilt after the tube. The ranges now agree where their ends
are within the loop's own tolerance for two vertices being one, and
nearer than half the edge in parameter (`1617767b34`).

No fix level: both make what was refused.

**The cases** (`run_tests.py`, `_chamfer_hair_cases`; each against the
volume booleans give, `_polyhedron_wall_out`). "Short" and "long" are
the chamfers over the box's short and long sides.

| Case | Volume | Before |
|------|--------|--------|
| `chamfer2x1_short_chamfer_out0.4` | 853.2113 | the same |
| `chamfer2x1_short_chamfer_out0.45`, `0.5`, `0.55` | 963.0755, 1073.6573, 1184.9579 | refused |
| `chamfer2x1_long_chamfer_out0.4` | 841.0104 | the same |
| `chamfer2x1_long_chamfer_out0.45`, `0.5`, `0.55` | 948.8915, 1057.3885, 1166.5025 | refused |
| `chamfer1x3_short_chamfer_out0.04`, `0.05` | 82.6375, 103.3647 | refused |
| `chamfer1x3_short_chamfer_out0.06` | 124.1189 | the same |
| `chamfer1x3_long_chamfer_out0.04`, `0.05` | 81.3334, 101.7222 | refused |
| `chamfer1x3_long_chamfer_out0.06` | 122.1332 | the same |

![chamfer2x1_short_chamfer_out0.5](models/pictures/chamfer2x1_short_chamfer_out0.5.png)

**What it moved.** Nothing made before: not a case line of the suites
at any level, not a line of the corpus (levels 0, 4 and 5) or of the
sweep (levels 0, 4 and 5), not a run of the probe's two sets (3352).
The scan: 240 made of 240. The bench of sec 82: 964 right of 1088 (960),
the four runs refused there with the Arc join outward made, each the
booleans' volume; 90 refused, all inward; 4 invalid and 30 without a
reference as they were.

**Validation** (`1617767b34` against `e5637b606b`, on Linux): thickness
PASS=880 (866 + these 14) at level 0, at level 3 frozen, at level 4 and
at level 5, every other case line the same; boolean 111, draft 105,
fillet 919 + 1 XFAIL at fix levels 0 to 4, the same line for line; the
corpus as its baselines at levels 0 and 4, and at level 5 as at level 4;
the sweep 928 of 928 at levels 0, 4 and 5, the same line for line; the 29
issue models recompute as before; FreeCAD's Python suite 4388 OK
(`82896672ef`). Not run: macOS, thickness levels 1 and 2.

## A scan over the thickness, and a crossing a period off (`4b348c4a11`, 2026-11-16, sec 84)

**The scan.** Sec 83's two faults showed at some thicknesses and not at
their neighbours, and the probe asks for 0.5 and 1 only. So every face
of 49 shapes -- 42 of the probe's 43, the three chamfered boxes of sec
83, a box with a notch across a corner, two frustums and a wedge, 466
faces -- was removed at 30 thicknesses from 0.05 to 1.5, either way,
with the Arc join (27960 runs), and read for islands: a thickness
refused or invalid between two that are made, and a volume out of line
with its neighbours'. It had 24507 made, 3252 refused, 201 invalid, and
92 islands on six shapes. This section and the next take the first three
causes found. The scan was made with a scratch driver on saved shapes;
`probe/scan.py`, `scan.sh` and `islands.py` are the same in the tests'
own terms, over the probe's two sets and `probe/shapes3.py` (the
chamfered boxes and the notched one; the frustums and the wedge had no
island and were not kept).

**The notched box.** A box of 30 x 20 x 10 with a notch across a corner
(a triangle of 6 by 9, 4 deep), any outer face removed 1.45 or 1.46
outward: refused; made at 1.44 and at 1.47.

The notch's wall, offset, is cut by the tube round the edge of the
notch's floor in an ellipse, an edge from 3.73 to 3 pi / 2. Its crossing
with the next edge of the wall's outline fell 6e-8 past that end, and
`Geom2dInt_GInter` gave it at - pi / 2, a period down. The vertex was
stored on the edge there: the edge's end on the ellipse, nowhere near
it on a pcurve that is not periodic, and not seen by the test for a
crossing at an end (within 1e-7 of the range's end). When the vertex
was fused with its neighbours, the new one was measured against the
edge's curves at that parameter and took a tolerance of 5.98; the loops
then merged what lay within it.

**The fix.** `BRepOffset_Inter2d`'s `EdgeInter` and `RefEdgeInter` take
a crossing's parameter on a periodic pcurve a period nearer the curve's
range where that is nearer (`NearRange`). No fix level.

**The last digits.** The box that shows it has its notch cut by a prism
extruded down from the top. Cut by the same prism extruded up from the
notch's floor -- the same eight faces, the same eighteen edges -- it was
made at 1.45 and 1.46 before the fix as after: the crossing falls the
other side of the range's end. The cases and the picture build it the
first way.

**The cases** (`run_tests.py`, `_notch_box_cases`; each against the
volume booleans give, `_polyhedron_wall_out` -- the notched box grown
by the thickness, cut at the removed face's plane, less the box):

| Case | Volume | Before |
|------|--------|--------|
| `notchbox_side_out1.4` | 2917.7561 | the same |
| `notchbox_side_out1.45`, `1.46` | 3031.3550, 3054.1545 | refused |
| `notchbox_top_out1.4` | 2477.4899 | the same |
| `notchbox_top_out1.45`, `1.46` | 2574.4436, 2593.9063 | refused |

![notchbox_side_out1.45](models/pictures/notchbox_side_out1.45.png)

**What it moved.** The scan: the five runs of the notched box at 1.45
made (five faces), no other run changed, none made before different.
The bench of sec 82, the probe's two sets (3352 runs), the corpus at
levels 0 and 5 and the sweep as they were.

## Two tubes' section: an exception, and a curve gone astray (`bb59eaae9a`, `a444240f89`, 2026-11-16, sec 85)

The scan's islands on the filleted shapes. A stadium (two half
cylinders and two flats, 8 high, its top edge filleted 1.5), an end
fillet removed outward: up to 1.15, refused at 0.2, 0.25, 0.3, 0.45,
0.6, 0.65, 0.8, 0.9, 1.05 and 1.1 and made at the thicknesses between
(the other end's fillet, its mirror image: at 0.25, 0.6, 0.7, 0.75, 1.0,
1.05 and 1.1). A box of 20 x
30 x 10 with all twelve edges filleted, 2: an edge's fillet or a
corner's ball removed, refused at most thicknesses either way.

A removed fillet is tangent to the faces beside it all round, and each
of its edges is closed by a tube. Two tubes that meet at a corner of
the fillet are intersected with each other (`BRepOffset_Tool::PipeInter`,
`GeomInt_IntSS`), and both faults are in that intersection.

**An exception.** Cutting the walked line where it leaves a surface's
bounds, `GeomInt_LineTool`'s `FindPoint` looks for the boundary point in
line with the last two points. Where the last point lies on the
boundary already, the vector from it to that point has no length, and
`gp_Vec2d::Angle` threw `gp_VectorWithNullMagnitude` -- the stadium at
0.45. Such a candidate is now passed over (`bb59eaae9a`), which is what
the test made on it says of a vector of no length. `IntTools_WLineTool`
has the same lines and is left as it is, no case having been met there.

**A curve gone astray.** At 0.2 one of the stadium's four sections,
0.396 long, came back from the approximation 3.46 long and up to 10.5
off the tubes, its two ends in place; its mirror image across the part
was right to 3e-8, and the same line asked for without approximation
right to 2.8e-7. The loops could close no wire with it. `PipeInter` now
measures each section against the two surfaces at 15 points, and where
one is further off than a thousandth of the smaller face's size -- what
a section's end is snapped by -- takes the lines as walked: a curve
fitted to the walked points where that lies as near the surfaces as the
points joined, the points joined otherwise; the pcurves by projection
(`a444240f89`).

No fix level: both make what was refused.

**How the results were judged.** No boolean gives these skins. By the
probe's random points (sec 78): the stadium, every face at 0.2, 0.25,
0.45, 0.6, 0.65 and 0.9 outward, 60 runs, valid and not a point wrong of
the 172 to 400 read in each; the rounded box's 36 newly made probe runs
likewise. And by symmetry: the stadium's two end fillets are mirror
images and have one volume to the last digit, as have its two side
fillets, its two half cylinders and its two flats; the rounded box's
eight corners have one volume, and the fillets along one axis -- where
one of a pair was made before and the other refused, the one now made
has the volume the other had.

**The cases** (`run_tests.py`, `_stadium_cases` and `_rounded_box_cases`;
the volumes are the kernel's own, the same for both faces of a pair):

| Case | Volume | Before |
|------|--------|--------|
| `stadium_left_end_fillet_out0.2`, `_right_` | 215.5817 | the left refused |
| `stadium_left_end_fillet_out0.45`, `_right_` | 501.9640 | the left refused |
| `stadium_left_end_fillet_out0.6`, `_right_` | 683.0455 | both refused |
| `stadium_left_end_fillet_out0.9`, `_right_` | 1066.6306 | the left refused |
| `roundedbox_first_x_fillet_out0.5`, `_in0.5`, `_out1`, `_in1`, and `_last_` | 1018.5897, 936.0100, 2137.6125, 1803.9267 | Face14 refused, all four; Face19 the same before |
| `roundedbox_first_y_fillet_out0.5`, `_in0.5`, `_out1`, `_in1`, and `_last_` | 1005.0539, 925.9839, 2115.7278, 1794.3955 | Face20 refused, all four; Face3 the same before |
| `roundedbox_first_corner_out0.5`, `_in0.5`, and `_last_` | 1037.1089, 950.1744 | Face26 refused at 0.5 outward; Face6 the same before |

![stadium_left_end_fillet_out0.2](models/pictures/stadium_left_end_fillet_out0.2.png)

![roundedbox_first_x_fillet_out0.5](models/pictures/roundedbox_first_x_fillet_out0.5.png)

**What it moved.** The exception: 25 of the scan's refused runs made
(the stadium 12, an enclosure 7, a box with rounded uprights 6), and
three of the probe's; nothing else. The section: 536 of the scan's
refused runs made (the rounded box 480, the box with rounded uprights
38, the enclosure 9, the stadium 9) and 6 invalid ones; 8 invalid ones
refused; one that was valid and wrong refused -- the rounded box with a
corner's ball removed 1.35 outward, 5804.7114 between 2645.2770 at 1.2
and 3391.2594 at 1.5; 36 of the probe's refused runs made. Nothing made
before is different. Left worse in kind: 14 of the scan's refused runs
come back invalid -- 13 of them the corner blend of the box with
rounded uprights removed outward, invalid at the other 17 thicknesses
as it was (a fault of its own, still open), and one an island among
valid neighbours (the rounded box, a fillet removed 0.65 outward) --
and two of the probe's, that corner blend again. The bench of sec 82,
the corpus at levels 0 and 5 and the sweep as they were.

**Where the scan stands** (the three fixes): 25078 made, 2681 refused,
201 invalid. Not looked at yet: the stadium's end fillets are refused
from 1.2 outward on, and at 1.15 come back valid at 5798.4033, between
1338.6259 at 1.1 and nothing -- wrong, as it was before these fixes,
and the first thing to take next.

**Validation** of secs 84 and 85 together (`a444240f89` against
`1617767b34`, on Linux): thickness PASS=914 (880 + sec 84's 6 and these
28) at level 0, at level 3 frozen, at level 4 and at level 5, every other
case line the same; boolean 111, draft 105, fillet 919 + 1 XFAIL at fix
levels 0 to 4, the same line for line; the corpus as its baselines at
levels 0 and 4, and at level 5 as at level 4; the sweep 928 of 928 at
levels 0, 4 and 5, the same line for line; the 29 issue models recompute
as before; FreeCAD's Python suite 4388 OK (`82896672ef`). Not run:
macOS, thickness levels 1 and 2.

## Valid and no skin: a thick solid that holds its own shape (2026-11-17, sec 86)

The scan's other reading, a volume out of line with its neighbours'.
A tube with its rim filleted 1, a rim fillet removed outward: from 0.8
on, one closed valid shell of 6098.8545 and more where the whole tube
is 2391.1690 -- the skin and the tube with it, the cavity counted as
material. Sec 78 refused it, from fix level 5, where the two closing
tubes pass through each other; at 1.45 and 1.5 that test does not see
it, and level 5 gave 7410.0423 and 7521.4676. The stadium of sec 85 the
same below level 5: an end fillet 1.15 outward 5798.4033 (1338.6259 at
1.1), a side fillet 1.4 outward 6157.8056, the stadium being 2194.8516.

**The check.** A skin made outward lies outside the shape it is made
of. `MakeThickSolid` now reads each answer at points a tenth of the
thickness behind the faces that stay, inside the shape: where two or
more of them, and most, are in the result, the answer is dropped like
one that runs away or is inside out (`HoldsItsShape`), and the other
attempts go on. At every fix level: nothing is released that a document
could have been saved with (the user, 2026-11-17).

**The cases** (`run_tests.py`, `_holds_its_shape_cases`): refusals,
`tube_fillet_outer_out1.5_refused`, `tube_fillet_inner_out1.5_refused`,
`stadium_end_fillet_out1.15_refused`, `stadium_side_fillet_out1.4_refused`.
No picture: nothing is made.

**What it moved** (`probe/scan.py` over the probe's two sets and
`shapes3.py`, 27420 runs, and the probe, at level 0 and at level 5,
against the same build with the check off). At level 0: 46 runs that
were made refused -- the tube 40, the stadium 6, every one a volume
between 5798 and 7521 for a part of 2194.85 or 2391.17 -- and 27
invalid ones refused (an enclosure's blend 25, 35527 to 41250 for a
skin; the box with rounded uprights 2); of the probe two wrong runs and
two invalid ones refused. At level 5: the four tube runs at 1.45 and
1.5. No run made and right by the probe's points is refused; nothing
else changes; the corpus at levels 0 and 4 and the sweep at levels 0
and 5 as they were.

**What it costs.** Every face of eight of the probe's shapes removed
0.5 outward, 85 runs of which 81 are made, alone on the machine, three
passes twice over: 3.16 to 3.28 s with the check, 3.07 to 3.19 s with
it compiled out -- 0.09 s, 3 per cent, a millisecond a thickness.

**Validation** (on Linux): thickness PASS=918 (914 + these 4) at level
0, at level 3 frozen, at level 4 and at level 5, the 914 as they were;
boolean 111, draft 105, fillet 919 + 1 XFAIL; the corpus as its
baselines at levels 0 and 4; the sweep 928 of 928 at levels 0 and 5;
FreeCAD's Python suite 4388 OK (`82896672ef`). Not run: the 29 issue
models (their comparison logs were lost with the scratch directory),
macOS.

## A corner blend that starts on its torus' seam (`aa55f2567b`, 2026-11-17, sec 87)

Sec 85 left it: a box of 20 x 30 x 10 with its uprights filleted 4 and
its top edge 2, one corner blend of the four removed with the Arc join,
invalid outward at every thickness -- 100 faces -- and refused inward;
the other three corners made.

The blend is a patch of a torus, a quarter turn by a quarter turn, and
the first of the four starts on the torus' seam, u = 0. The tubes that
close its edges have their sections with it carried across that seam
and cut there; the pieces on the face keep the whole section's pcurve,
past the seam, at 2 pi to 2 pi + 0.2. `BRepAlgo_Loop` then saw a face
spanning more than a period, searched its loops where it walks them,
and made 54 faces of nine regions.

**The fix.** Before a periodic face's loops are made, an edge that lies
within the box of the face's own outline once moved by whole periods,
and not before, has its pcurve moved there. No fix level.

**The cases** (`run_tests.py`, `_rounded_uprights_cases`): the first
corner and the last, each with the volume the last had before.

| Case | Volume | Before, the first corner |
|------|--------|--------------------------|
| `roundeduprights_first_corner_out0.5`, `_last_` | 1048.7017 | invalid, 1258.3886 |
| `roundeduprights_first_corner_in0.5`, `_last_` | 958.9712 | refused |
| `roundeduprights_first_corner_out1`, `_last_` | 2190.7156 | invalid, 2374.5917 |
| `roundeduprights_first_corner_in1`, `_last_` | 1830.1308 | refused |

![roundeduprights_first_corner_out0.5](models/pictures/roundeduprights_first_corner_out0.5.png)

**What it moved** (against the build before, `probe/scan.py` at level
0, 27420 runs): 236 runs made that were invalid (132) or refused (104),
on this box and on an enclosure with the same corners; none made before
is different. The probe at levels 0 and 5: 16 runs right at every point
read that were invalid or refused. The bench of sec 82, the corpus at
levels 0 and 4 and the sweep at levels 0 and 5 as they were. The scan
at level 0 now: 24728 made, 2648 refused, 44 invalid.

**What it costs.** The 85 thicknesses of sec 86, with and without by
turns, three times: 3.28 to 3.55 s and 3.27 to 3.47 s -- nothing to
measure.

**Validation** (on Linux): thickness PASS=926 (918 + these 8) at level
0, at level 3 frozen, at level 4 and at level 5, the 918 as they were
and the four of the first corner failing on the library of before;
boolean 111, draft 105, fillet 919 + 1 XFAIL; FreeCAD's Python suite
4388 OK (`82896672ef`). Not run: the 29 issue models, macOS.

## #613: the long blends at 1, two tubes cut by each other (`800e939eaa`, 2026-11-19, sec 88)

**Where it was met.** Sec 75's list of what is left of the corpus on
#613's part: the long blends (faces 2, 6 and 12), each removed alone at 1
with the Arc join, either way, refused.

**What was broken.** A long blend is 3.21 wide at its ends and 1.75 at
its lowest point. Removed, it is closed by a tube round each of its
edges, and each tube's edge on the blend runs one thickness inside the
blend's own edge. At 1, over the middle third of the blend, the two long
tubes' edges have passed each other: each lies under the other tube. A
tube is cut by the tubes it meets at a vertex and by the removed face,
and by nothing else, so the two went through each other. The first
attempts lost every offset and were refused (the removed face's rims
alone were left); the last attempt of sec 75 made a solid that is valid
and through itself, which is not taken. From fix level 5 the two tubes
are found before anything is built and the thickness refused for that
(sec 78).

**The fix.** Two tubes of one removed face that share no vertex and pass
through each other are found at every level now (`ToContext`, the test
of sec 78: a point of one tube's edge on the removed face, on that face
and not under a neighbour's tube, nearer than the thickness to the other
tube's edge). Found, they send a refused thickness to its last attempt,
and there each is cut by the other (`Intersection3D`, the two tubes'
faces intersected as two neighbours' are). The rims then close over the
middle of the blend and the solid opens at its two ends. From level 5
the last attempt refuses where the two tubes have no section. After a
refusal only: what had an answer keeps it, at every level.

**Not made: a removed face the rims close over altogether.** The blends
up to the ridge (faces 17 and 20) are 1.8 wide all along. With their two
tubes cut by each other the answer at 1 is the part hollow, the removed
face back whole, with no way in: valid, sound, right at every point read
(2822 to 2933 points each), and not a thick solid of the face removed.
The last attempt does not take an answer made with two tubes cut that
opens through none of the removed faces (`OpensNowhere`, sec 79's test).
Refused, as before; two cases hold that.

**The results** (`run_tests.py`, `issue613_blend_f<face>_<way>1` at the
suite's level, 3 at most, and `_level4`):

| Removed | Offset | Up to level 3 | Level 4 |
|---------|--------|---------------|---------|
| face 12, the long blend on the left | 1, -1 | 7369.4553, 6747.1344 | 7399.3349, 6772.1238 |
| face 2, half the long blend on the right | 1, -1 | 7411.4308, 6761.4043 | 7441.3026, 6786.3975 |
| face 6, its other half | 1, -1 | 7411.4368, 6761.3972 | 7441.3063, 6786.3943 |

All valid, one shell, and nowhere through themselves (BOP's check). Each
is read by points at level 4: 4000 about the removed face (6000 for face
12 outward) and, for face 12, 3000 over the whole part, each in the wall
exactly where it is on the right side of the part and nearer than the
thickness to a face that stays. Not a point wrong.

**Face 12 was wrong as first pushed** (`c7ac0b7073`, the same day). The
two tubes were cut by each other and the loops left to choose the
pieces. They keep them all: every edge of a piece within the other tube
is shared, the section by the four pieces of the two tubes, and no face
of the rim is made between the tubes' two edges on the removed face.
The solid was valid, nowhere through itself by BOP's check, and had a
groove along the middle of its rim down to the section, the section on
four faces: 7368.7620 and 6744.6532 (7398.6431 and 6769.6442 at level
4), short of the wall by the groove. The 6000 points of the first
reading did not meet it; read by points within 0.7 of the removed face,
4 of 541 were wrong inward. It was seen in the picture, where an edge
not used once each way is drawn red. Now, after the faces are made, a
piece of one tube with a point nearer than the thickness to the other
tube's edge is dropped and the rim closed between the edges the dropped
pieces had on the removed face (left as it was where that face cannot
be made). The volumes in the table are the new ones; every edge is on
two faces (`issue613_blend_f12_out1_two_faces_an_edge`, `_in1_`,
failing before), and 541 and 394 points about the removed face read
right. Faces 2 and 6, where the tubes cross once at the blend's end,
had no such edge and are as they were.

![issue613_blend_f12_out1](models/pictures/issue613_blend_f12_out1.png)

**One edge.** Face 2 removed 1 outward: an edge 2.12 long at the blend's
end, where the corner blend's tubes meet, lies 9.6e-5 off one of its
pcurves under a tolerance of 2.8e-5, at one end. BRepCheck takes it,
BOP's check names it (`BOPAlgo_InvalidCurveOnSurface`), as it does one
edge of face 6 at 0.5 inward (sec 75). Its mirror image (face 6) has
none, nor have face 12's two. Not an edge of the new section.

**What is left of the corpus' 168 on #613's part.** With the Arc join 16
of 84 refused:

- *The blends up to the ridge (faces 17, 20) at 1*, either way: the
  sealed answer above. Four runs.
- *The blends beside the top (faces 5, 9, 10, 13), outward*, at 0.5 and
  at 1: eight runs. The corner between a tube and the top's rounded edge
  is a piece of sphere whose arc on the removed face is not found
  (`TangentCornerNoArc`). Traced now: the arc runs from the tube's foot
  up to one thickness above the blend's top edge, and leaves the blend's
  surface at its 6th to 8th point of 21 -- the B-spline ends there (u
  from 0 to 4.1151, the face's whole range, and the removed face's image
  has the same bounds: it is not carried on). It wants the removed
  face's surface extended by the thickness and the arc built on the
  extension.
- *The cone (face 1)*: four runs. Its edge with the top is two arcs
  0.022 long, at the end of a tongue of the cone 0.022 wide and 3 long
  between the blends beside the top: the two tubes there pass through
  each other from end to end. And where a long blend meets a corner
  blend the cone's boundary turns by 1.32 deg: the two tubes' ends on
  the cone lie 0.006 apart (0.5 inward), and one of the two tubes comes
  out a sliver of 0.006. With the tubes of the tongue
  cut by each other and the ends shared (tried) the cone's own rim still
  comes out wrong (914.7 for a band of some 85). Not solved.

With the Intersection join 76 of 84, as they were.

**What it moved.** 6 lines of the corpus at level 0 and the same 6 at
level 4, from refused to made (`corpus/baseline.txt`,
`corpus/baseline_level4.txt`). At level 5, 12 runs of the scan
(`probe/scan.py`, the first set): a tube with its rim filleted at 1, a
fillet removed 1.05 to 1.30 inward, refused there since sec 78 and made
at level 0 all along -- made now with the volumes of level 0 (1445.6753
to 1729.6753), and two of them read by 3946 and 3953 points over the
whole part at both levels, none wrong. The scan's first set at level 5
now: 11821 made, 1614 refused, 5 invalid. Nothing else: not a case line
of the suites at levels 0, 3 frozen, 4 and 5, not a line of the sweep
(levels 0 and 5), of the probe's two sets (levels 0 and 5), of the scan's
three sets at level 0 or its other two at level 5, of the bench of sec
82.

**What it costs.** The 85 thicknesses of sec 86, with and without by
turns, twice, three passes each: 3.70 to 4.15 s without and 3.65 to 4.08
s with -- nothing to measure.

**Validation** (on Linux): thickness PASS=940 (926 + these 14) at level
0, at level 3 frozen, at level 4 and at level 5, the 926 as they were
line for line and the twelve of the long blends failing on the library
of before; boolean 111, draft 105, fillet 962 + 1 XFAIL, the same line
for line; FreeCAD's Python suite 4388 OK (`67936c97e3`). Not run: the 29
issue models, macOS.

## The same solid as B-splines: its analytic twin (`39fe3506da`, `cd3a8ab47e`, 2026-11-19, sec 89)

**Where it was met.** A box of 10 x 8 x 6 with its uprights filleted,
turned to B-splines (`Shape.toNurbs`), a flat side removed 0.5 outward
with the Arc join: invalid, where the box as it is comes out right. The
same solid, the same thick solid -- and a solid comes to be B-splines
easily: scaled unevenly, transformed, or read from a file written so.

**A bench** (`probe/nurbs.py`, `probe/nurbs.sh`): the 47 shapes of the
probe (`shapes.py`, `shapes2.py`, `shapes3.py`) turned to B-splines,
every face removed 0.5 either way with the Arc join, each run held
against the same run on the shape as it is. 914 runs; in 67 the analytic
run is no reference. Of the other 847, at level 0: 388 the same volume,
457 refused and 2 invalid, with the first fix here in. Most shapes with
a cylinder are refused whole, and polyhedra too: a box with its top
edges chamfered has 16 runs of 20 refused.

**What was broken, the invalid ones** (`39fe3506da`). A face whose
B-spline surface is a plane is offset through a twin on that plane
(`IsPlanar`, upstream's), and where an edge it shares with a removed
face is cut -- by the ends of the tubes round the removed face's other
edges -- the face rebuilt with the pieces is the twin's image. The thick
solid is put together of the shape's faces and their images, the image
looked up under the face itself: the B-spline face went in as it was,
its edge whole beside the rim's three pieces, and the solid had free
edges. The image is looked up under the twin.

**What was broken, the refused ones.** Not one thing. A tube round an
edge whose line is a B-spline is swept along it and comes out a B-spline
(`GeomFill_Pipe`), not a cylinder, and its sections with the offsets
beside it are found by approximation. The one traced: the box with its
top edges chamfered, a side removed 0.5 outward -- the tube between two
chamfers that ends at the removed side has three edges free, the two
chamfers' offsets have the same edges as others, free too, and every
offset is dropped. The paths a B-spline takes through the offset are
made for surfaces that are no plane or cylinder; the same solid in
analytic form takes the others.

**The fix** (`cd3a8ab47e`). `BRepOffset_Tool::AnalyticTwin` makes the
solid again in analytic form: each face whose B-spline or Bezier surface
is a plane, a cylinder, a cone, a torus or a sphere to 1e-7 on that
surface, each edge between such faces whose curve is a line or a circle
on that curve, the pcurves made anew. A cylinder's, cone's, torus' or
sphere's seam is put where the face has its seam edge, or away from the
face where it has none; a sphere's axis through the pole the face has a
degenerated edge at; a torus only for a face within one turn round its
tube. The twin is taken where it is valid and has the solid's volume and
area to 1e-6 of them. No face to convert, no twin.

`MakeThickSolid` makes the thick solid of the shape as given
(`MakeThickSolidAsGiven`, what it was), and, refused or invalid, of the
twin; the twin's answer is taken where it is valid and nowhere through
itself, its images given back under the faces and edges of the shape
given (`TakeThickSolidOf`, what a solid split or joined was taken by
already). After a refusal or an invalid answer only: what had a
valid answer keeps it, at every level. The faces of such an answer that
stay are the twin's, analytic.

**A twin's answer that was wrong** (`24df802bf9`, the same day). The bench at
a thickness of 1 (`TS="1 -1"`): a shaft in two steps with a fillet
between them, its end removed 1 inward, came back from its twin valid,
nowhere through itself and 4131.4075 where the analytic shape gives
1424.3925 -- the shaft with a dent, every offset dropped and the rim's
faces left; refused before there was a twin. The twin's answer is now
also to open through the faces removed (`OpensNowhere`, as sec 88's)
and to have in it the offset of a face that stays. At 0.5 and 1 either
way, 1828 runs: 1643 the analytic volume, 13 refused, none of another
volume, 172 with no reference. Of the 13: the two below, and two more
on the wedge at 1; this shaft; three of a revolved cup at 1 inward, two
of them a face of its bottom, where the analytic shape answers with a
solid through itself (2509.0262 for a wall of 2433.39, BOP's check);
and five where the twin's answer opens nowhere -- a chamfer's cone or a
fillet's torus narrower than twice the thickness, which the analytic
shape as given still answers sealed (two of the five looked at).
A case holds the shaft refused
(`nurbs_stepped_shaft_fillet_f1_in1_dent_refused`, failing on
`cd3a8ab47e`); thickness PASS=953 at level 0, and 952 at levels 0, 3
frozen, 4 and 5 before the case, every line as it was. The gate was not
run again whole: with the twin it had not a line of another outcome, and
this only takes answers of the twin's away.

**The twin's faces had no history** (`b22f42a9d3`, the same day). The
faces and edges of the twin that stay are in the result for the shape's
own, and `Modified()` said nothing of them: FreeCAD, which names a
result's faces by that history, left them unnamed -- a stadium as
B-splines, a side removed, 9 faces of 32 with no name and 101 names for
the analytic shape's 134. They are now bound under the shape's own
faces and edges (`myImageOffset`, which `Modified()` reads), and the
names are the analytic shape's, 134 of them. `Modified()` also looks a
face made planar up under its plane, so that a B-spline plane rebuilt
for a cut edge is named as its face modified, as a plane is.

**The bench now**, at level 0 and at level 5 alike: 845 the same volume
as the analytic run, 2 refused, none invalid, none of another volume.
The two: a wedge with a fillet, its slope removed outward, and the
enclosure of sec 87, one of its upright fillets removed outward -- the
twin is made, and its own thick solid is refused (the wedge's) or not sound
(the enclosure's), where the shape as modelled is right.

**The two, traced** (`e06b98c1ff`). The wedge: its twin had the slope left
a B-spline. The slope is a plane, its four poles 4e-15 off one, and
neither conversion took it for one at 1e-7: `GeomLib_IsPlanarSurface`
holds the root of the least moment of inertia of its sample points
against the tolerance, and that root is 6e-8 for the four poles by
rounding alone on a face 27 long. The twin now asks the poles themselves
(`planeOfPoles`: each within 1e-7 of the plane through their centre),
after the other two have declined; the wedge is made, 669.1214 at 0.5 and
1403.7863 at 1 as the analytic one (`nurbs_wedge_fillet_f1_out0.5`,
`_out1`, refused before).

The enclosure: the twin's thick solid is valid and of the right volume,
2121.4539, and not sound. The section of the tube round the removed
fillet's edge with the offset of the torus under it ends at the vertex
five edges meet at (40.5, 5, 2) with a hook: its last thousandth runs
0.0002 along the edge beside it, and the two edges are found through each
other. On the analytic shape the same curve ends straight -- and with the
shape turned half round an axis it has the hook too (valid, the same
volume, not sound; it is no refusal there, a first answer is not asked
for soundness). Where the seams of the twin's cylinders and tori are put
changes nothing. Open: the end of that section.

Validation of `e06b98c1ff` against `c7ac0b7073` (on Linux): thickness 957
at levels 0, 3 frozen, 4 and 5, the two new lines the only ones moved;
boolean 111, draft 105, fillet 962 and 1 XFAIL; not a line of the corpus
(levels 0 and 4), the sweep (levels 0 and 5), the probe's two sets, the
scan's three (levels 0 and 5) or the bench of sec 82. The bench of this
section: at 0.5, level 5, 846 the same and 1 refused; at 0.5 and 1,
level 0, 1646 the same, 10 refused, none of another volume. Cost: the
bench of three shapes, with and without by turns, three times: the wedge
5.28 to 5.32 s without and 5.19 to 5.21 s with, the box chamfered 2 by 2
14.23 to 14.27 and 14.18 to 14.40 s, the stadium 6.55 to 6.59 and 6.57 to
6.59 s.

**The cases** (`run_tests.py`; `nurbs_<shape>_f<face>_<way><value>`, the
probe's shapes as B-splines, each with the analytic shape's volume):

| Case | Volume | Before |
|------|--------|--------|
| `nurbs_chamfer_2x2_f1_out0.5`, `_in0.5` (all planes) | 992.6323, 918.0083 | refused |
| `nurbs_stadium_f2_out0.5`, `_in0.5` (a cylinder removed) | 523.8603, 464.2097 | refused |
| `nurbs_stadium_f7_out0.5`, `_in0.5` (a torus removed) | 561.5438, 495.9301 | refused |
| `nurbs_box_all12_f6_out0.5`, `_in0.5` (a corner's sphere removed) | 1037.1089, 950.1744 | refused |
| `nurbs_capsule_f2_out0.5`, `_in0.5` (half a sphere removed) | 250.1816, 216.6554 | refused |
| `nurbs_filletbox_side_out`, `nurbs_filletbox_top_out` (the first fix) | 182.3593, 175.5739 | invalid, the same volume |

No picture: each is its analytic twin's solid.

**What it moved.** Nothing made before: not a case line of the suites
at levels 0, 3 frozen, 4 and 5, not a line of the corpus (levels 0 and
4), of the sweep (levels 0 and 5), of the probe's two sets, of the
scan's three (levels 0 and 5), of the bench of sec 82 -- with either
commit. #613's part has B-spline faces that are analytic, and so a twin;
its refusals stay refusals.

**What it costs.** The 85 thicknesses of sec 86, with and without by
turns, twice, three passes each: 3.42 to 4.30 s without and 3.67 to 4.25
s with -- nothing to measure, 81 of them being made. A refusal of a
shape that has a twin is asked a second time: #613's part, each of its
21 faces removed 1 outward with the Intersection join (19 refused), with
and without by turns, twice, two passes each: 17.04 to 17.72 s without
and 26.83 to 27.34 s with. Making the twin is 0.035 s of each.

**Validation** (on Linux): thickness PASS=952 (940 + these 12) at level
0, at level 3 frozen, at level 4 and at level 5, the 940 as they were
line for line; the ten twin cases failing with the first fix alone, and
the two of the box with its uprights filleted too on the library before
it. Boolean 111, draft 105, fillet 962 + 1 XFAIL, the same line for
line; FreeCAD's Python suite 4388 OK (`67936c97e3`). The first fix was
gated on its own, the same gate, nothing moved. Not run: the 29 issue
models, macOS.

## An edge on more than two faces: no solid (`7ca358fa78`, level 5, 2026-11-19, sec 90)

**Where it was met.** #613's long blend (sec 88) came back with an edge
on four faces that 6000 points and BRepCheck had passed, seen in its
picture. So every result of the probe's 47 shapes was asked: each face
removed 0.5 and 1 either way, both joins, level 0 -- 2955 made, 2947
with every edge on two faces, 5 invalid ones of the Intersection join,
and 3 valid with an edge on four:

- a cylinder with its top chamfered, the chamfer removed 1 inward, with
  either join: 988.5545;
- a shaft in two steps with a fillet between them, its end removed 1
  inward, with the Arc join: 1424.3925.

Both are of two shells, the cavity closed -- it reaches no removed face
-- and touching the skin along a circle, the edge the four faces share.
Two sheets of the boundary touch along such an edge and what they bound
is no solid; BRepCheck does not ask.

![edge_on_four_faces](models/pictures/edge_on_four_faces.png)

**The decision** (the user's, 2026-11-19): such an answer is refused. A
cavity closed below the removed face (sec 10) stays an answer where it
is a solid: its two shells apart, every edge on two faces --
`conehole_top_in_sealed_*`, as they were at every level.

**The fix** (`7ca358fa78`). From level 5 `MakeThickSolid` refuses an
answer with an edge on more than two faces, a seam counted twice on its
face (`HasEdgeOnMoreThanTwoFaces`); one of the shape as given is first
asked of its analytic twin (sec 89) where it has one. Below level 5
nothing changes.

**The cases**: `cyl_chamfer_top_f2_in1_edge_on_four_faces_refused`,
`stepped_shaft_fillet_f1_in1_edge_on_four_faces_refused` (level 5; both
answered on the build before).

**What it moved.** At level 5: the probe's three results above, and of
the scan five runs from made to refused -- the cylinder's chamfer at
-1.00, the shaft's end at -1.00, and a cylinder chamfered at both ends,
either chamfer at -0.75 (844.6243); and of the corpus at level 5 (not
run then; found on macOS, the same on Linux) six runs from made to
refused -- `chg10` and `t001`, face 2 removed 0.5 inward with either
join, valid and two solids touching along a circle (3240.416), and
`cslot`, face 4 removed 1 and 0.5 inward with the Arc join, invalid
before. Nothing else: not a case line of the
suites at levels 0, 3 frozen, 4 and 5 but the two new ones (thickness
959, boolean 111, draft 105, fillet 962 and 1 XFAIL), not a line of the
corpus (levels 0 and 4), of the sweep (levels 0 and 5), of the probe and
the scan at level 0, of the bench of sec 82; the bench of sec 89 as it
was (846 and 1 at level 5; 1646 and 10 at level 0).

**What it costs.** The bench of sec 89 on three shapes at level 5, with
and without by turns, three times: the box with every edge filleted
30.00 to 31.35 s without and 30.11 to 31.38 s with, the enclosure 32.01
to 33.59 and 32.05 to 33.20 s, the stadium 6.78 to 7.24 and 6.75 to 7.15
s. Nothing to measure.

**Open, found by the same kind of audit.** Of 1658 results of the Arc
join at level 0, 64 are valid, every edge on two faces, and named by
BOP's check of a shape against itself: the box with every edge filleted
26, the hexagon with its top filleted 12, the enclosure 9, the rounded
box 6, the stadium 6, three others 5. One is traced (sec 89, the
enclosure: a section ending in a hook where two tubes are tangent); the
others are not looked at.

## An edge a hair off its pcurve: the tolerance it has (`df9e5429e1`, level 5, 2026-11-19, sec 91)

**Where it was met.** The audit sec 90 ends with: of 1658 results of the
probe's shapes with the Arc join at level 0, 64 valid, every edge on two
faces, and named by BOP's check of a shape (`Shape.check(True)`). By
what it names:

| Named for | Results |
|-----------|---------|
| an edge off one of its pcurves by more than its tolerance (`BOPAlgo_InvalidCurveOnSurface`) | 50 |
| edges too small (the hexagon with its top filleted, four in each) | 12 |
| an edge through a face (`BOPAlgo_SelfIntersect`: the revolved cup, faces 1 and 5 removed 1 inward) | 2 |

**The 50.** The edges are sections, B-splines 0.8 to 2.4 long, and lie
off the pcurve by a hair more than the tolerance: 1.4e-7 under 1.4e-7,
1.2e-7 under 1.1e-7. A section's tolerance is what its curve and pcurves
part by at the points they were fitted or compared at, and between those
they part by a little more. BRepCheck takes them; BOP's check measures
finer (`BOPTools_AlgoTools::ComputeTolerance`).

**The fix** (`df9e5429e1`). From level 5 `MakeThickSolid` gives each edge
of its answer that is not the given shape's, and lies off a pcurve by
more than its tolerance and by no more than 1e-6 -- by the check's own
measure -- that distance and 5 per cent for its tolerance, and its
vertices' no less (`SettleEdgeTolerances`). Nothing of the geometry
changes. An edge further off than 1e-6 is no rounding and is left named.
Below level 5 nothing changes.

**The 64 at level 5:** 49 of the 50 clean. One stays named: the
enclosure, a fillet along its floor (face 14) removed 1 outward, named
twice still -- further off than 1e-6: a section 2.12 long, 4.8e-6 off
its pcurve near one end (measured at 2001 points, 2026-11-20). The 12
and the 2 as they were; not looked at.

**The cases** (`<shape>_f<face>_<way><value>_bop_clean`, level 5: the
volume and BOP's check clean; each named for
`BOPAlgo_InvalidCurveOnSurface` on the build before):
`box_all12_f2_out1` 2159.4971, `box_all12_f6_in0.5` 950.1744,
`box_top1_f3_out0.5` 1091.8779, `stadium_f2_out1` 1118.2745,
`enclosure_f3_out1` 4427.1741, `box_round_f9_in1` 1830.1308.

No picture: not a point of any result moves.

**What it moved.** Nothing but the six new lines: thickness 965 at
levels 0, 3 frozen, 4 and 5, boolean 111, draft 105, fillet 962 and 1
XFAIL; not a line of the corpus (levels 0 and 4), of the sweep (levels 0
and 5), of the probe's two sets and the scan's three (levels 0 and 5),
of the bench of sec 82; the bench of sec 89 as it was.

**What it costs.** Every edge of the answer is measured on each of its
faces. The bench of sec 89 on three shapes at level 5, the build before
sec 90 and this one by turns, three times: the box with every edge
filleted 30.67 to 30.68 s before and 32.70 to 33.04 s now, the enclosure
31.75 to 32.78 and 32.49 to 33.68 s, the stadium 6.67 to 7.04 and 6.79
to 7.12 s -- some 2 s of 31 on the box, under 1 s of 32 on the
enclosure, 0.1 s of 7 on the stadium (sec 90's test alone: nothing to
measure).

## A face's offset on the wrong side of it (`5a30bcf665`, level 5, 2026-11-19, sec 92)

**Where it was met.** The two results of sec 91's table that BOP's check
names for an edge through a face: a cup turned of a wall 1.955 thick (the
probe's `revolve_cup`), its bottom (face 1) or its floor (face 5) removed
1 inward. Both valid, every edge on two faces, 2509.0262 and 2494.6529.

**What is wrong.** The thickness is more than half the wall, and the
offsets of the wall's two sides pass each other inside it without
meeting. Both are kept: a slit up the wall, bounded by the two offsets
and closed under the rim by a ring that faces up, the wall's material
between them counted inside out. By the definition -- the points of the
cup within 1 of a face that stays -- the bottom removed leaves the cup
less a pocket in its bottom, 2438.3 worked out by hand; the result has
70.7 more. Read by random points over the cup's box (within 0.02 of a
boundary not read, nor those nearest to an edge of the removed face,
where an offset ends flush):

| Run | Result | Points wrong |
|-----|--------|--------------|
| face 1, -1.00 | 2509.0262 | 199 of 2940 |
| face 1, -1.05 | 2627.7023 | 206 of 2938 |
| face 1, -1.10 | 2745.7524 | 188 of 2939 |
| face 5, -1.00 | 2494.6529 | 254 of 2920 |
| face 5, -1.05 | 2606.3191 | 250 of 2922 |
| face 5, -1.10 | 2716.7631 | 225 of 2921 |
| face 1, -0.90 (the wall wide enough) | 2269.7849 | 0 of 2916 |
| face 5, -0.90 (the same) | 2267.6413 | 4 of 2901 |

![the cup's wall in section](models/pictures/cup_wall_slit.png)

**The fix** (`5a30bcf665`). The wall between a face and its offset lies
behind the offset: the face is one thickness back along the offset's
normal. From level 5 `MakeThickSolid` takes a point of each face of its
answer that is the image of a face that stays (`Generated`), and where
the face that stays lies one thickness in front of it (to a thousandth
of the thickness) and not behind (further than half the thickness), the
answer is refused. Below level 5 nothing changes.

A refusal, not the answer: the right one has the wall solid and a pocket
in the bottom, and needs the offsets that passed each other dropped --
the thickness-over-half-a-wall problem of sec 86, open.

**The cases**: `revolve_cup_f1_in1_offset_on_the_wrong_side_refused`
(gone with sec 93, which makes that run),
`revolve_cup_f5_in1_offset_on_the_wrong_side_refused` (level 5; both
answered on the build before).

**What it moved.** At level 5: the six runs of the table from made to
refused, the two at -1.00 with the Intersection join too (2518.1827 and
2494.6529), and of the scan a box with two of its edges chamfered
(`chamfer_2x1`), faces 1, 2, 5 and 6 removed 1.15 to 1.50 outward, 32
runs from invalid to refused -- which face of those is caught not
traced; and of the corpus at level 5 two runs from invalid to refused,
`i521` with face 3 or 5 removed 1 inward and the Intersection join.
Nothing else: not a case line of the suites at levels 0, 3
frozen, 4 and 5 but the two new ones (thickness 967, boolean 111, draft
105, fillet 962 and 1 XFAIL), not a line of the corpus (levels 0 and 4),
of the sweep (levels 0 and 5), of the probe and the scan at level 0, of
the bench of sec 82; the bench of sec 89 as it was (846 and 1 at level
5; 1646 and 10 at level 0). No right answer is refused that these hold.

**What it costs.** A point of each offset face projected on the face it
is the offset of, and a second time only where the first finds the face
in front. The bench of sec 89 on three shapes at level 5, the build
before and this one by turns, three times: the box with every edge
filleted 31.18 to 31.38 s before and 32.01 to 32.18 s now, the enclosure
31.69 to 31.96 and 31.78 to 32.01 s, the stadium 6.44 to 6.62 and 6.49
to 6.71 s -- some 0.8 s of 31 on the box as B-splines (52 runs, a
projection on a B-spline surface each face), nothing to measure on the
others.

The four points of the table's last line lie just under the floor's
plane beside the wall's foot (r 10.87 to 10.98, z 1.93 to 1.98), nearer
to the wall than to the floor's edge by 0.0002 to 0.006: the wedge
between the removed face's plane, where the result's wall ends, and the
normals at the wall's foot, where the measure's does. The measure's, not
the result's.

**Open.** The hexagon's 12 results with edges too small (sec 91): not looked at.

## Two walls nearer than twice the thickness: every pair of faces (`413b17c600`, level 5, 2026-11-20, sec 93)

**Where it was met.** Sec 92 refuses the cup's bottom or floor removed 1
inward, and leaves two things: the right answer, and the same runs at
0.95 -- valid, 2389.7212 and 2381.7613, and not caught. The wall is 1.887
thick at its foot and 1.955 at the rim: at 0.95 the two offsets cross by
0.014 near the foot and are apart at the rim, and no face lies wholly
on the wrong side.

**A second test** (`HasVertexInAWall`). A vertex of the answer inside the
wall of a face that stays: nearer to the face than its thickness (by a
thousandth of it, or ten times the vertex' tolerance), on the wall's
side, the foot of its normal within the face -- on the face's seam is
within it. The wall is material, and no boundary passes through it. Not
a vertex on a removed face's surface with every edge it has: the walls
end there, and where two have closed over the removed face the rim is
all there is (the cup's rim removed 1 inward: the cup whole with a void
at the foot, 2819.3897, right by 2932 points -- its rim vertices lie in
the outer wall).

**The answer.** The offsets of two walls that pass each other share no
edge, and only faces across an edge are intersected. An answer either
test names is made again with every pair of faces intersected (the
caller's Intersection, not asked for), and taken where it is valid, has
no edge on more than two faces and passes both tests; refused
otherwise. From level 5; below it nothing changes.

| Run | Before | Now | Points wrong |
|-----|--------|-----|--------------|
| bottom, -0.95 | 2389.7212, valid, 48 of 2929 wrong | 2388.3108 | 0 of 2929 |
| bottom, -1.00 | refused (sec 92; 2509.0262 before it) | 2433.3864 | 0 of 2940 |
| bottom, -1.05 | refused (2627.7023) | 2458.0166 | 0 of 2938 |
| bottom, -1.10 | refused (2745.7524) | 2481.7323 | 0 of 2939 |
| bottom, -1.00, Intersection join | refused (2518.1827) | 2438.2885 | 1 of 2940 (read for the Arc join) |
| floor, -0.95 | 2381.7613, valid, 53 of 2910 wrong | refused | |
| floor, -1.00 to -1.10 | refused (sec 92) | refused | |

The three Arc results of the bottom at -0.95, -1.00 and -1.10 are clean
by BOP's check of a shape too.

![the cup's bottom removed 1 inward, before and now](models/pictures/cup_bottom_in1.png)

**Not solved: the floor.** With the floor removed the two offsets of the
wall meet nowhere -- one lies wholly beyond the other from the removed
face's plane up -- and intersecting them cuts nothing: the same wrong
solid, refused. The right answer needs the buried offset dropped. Nor
the bottom at -1.2: refused before either test is asked (right with the
caller's Intersection, 2527.0493, 0 of 2942 points).

**The cases** (level 5): `revolve_cup_f1_in0.95_bop_clean`,
`revolve_cup_f1_in1_bop_clean`, `revolve_cup_f1_in1.1_bop_clean` (the
volume and BOP's check), `revolve_cup_f5_in0.95_vertex_in_a_wall_refused`;
sec 92's `revolve_cup_f1_in1_offset_on_the_wrong_side_refused` is gone,
that run being made.

**What it moved.** At level 5 the cup's runs of the table: of the probe
the bottom at -1 with either join from refused to made, of the scan the
bottom at -0.95 from 2389.7212 to 2388.3108 and at -1.00, -1.05 and
-1.10 from refused to made, the floor at -0.95 from made to refused.
Nothing else: not a case line of the suites at levels 0, 3 frozen, 4 and
5 but those above (thickness 970, boolean 111, draft 105, fillet 962 and
1 XFAIL), not a line of the corpus (levels 0, 4 and 5), of the sweep
(levels 0 and 5), of the probe and the scan at level 0, of the bench of
sec 82; the bench of sec 89 as it was (846 and 1 at level 5; 1646 and 10
at level 0). The second test alone, refusing, moved the two runs at
-0.95 and nothing else.

**What it costs.** One projector a face, not one a point, for both
tests. The probe's shapes as modelled, every face of four of them
removed 0.5 and 1 either way, twice (992 thicknesses), the build before
sec 92 and this one by turns, three times: the box with every edge
filleted 16.31 to 16.55 s before and 16.36 to 16.76 s now, the enclosure
8.51 to 8.69 and 8.58 to 8.65 s, the stadium 3.88 to 3.96 and 3.89 to
3.93 s, the hexagon 25.07 to 25.43 and 25.08 to 25.15 s -- nothing to
measure. On B-spline surfaces a projection is dear: the bench of sec 89
on three shapes, the same two builds, twice: the box 30.19 to 30.66 s
before and 33.86 to 33.96 s now, the enclosure 31.11 to 31.73 and 31.61
to 32.17 s, the stadium 6.45 to 6.49 and 6.60 to 6.79 s -- some 3.3 s of
30.5 on the box as B-splines for the two tests together (sec 92's alone
0.8), 0.5 s on the enclosure.

## #613: the blends up to the ridge at 1, sealed (`51f25cc685`, level 5, 2026-11-20, sec 94)

**Where it stood.** Sec 88 cuts two tubes of one removed face by each
other, and refuses the answer where it opens through none of the faces
removed: the blends up to the ridge (faces 17 and 20), 1.8 wide all
along, at 1 either way -- the two rims close over the whole face and the
part is hollow with no way in. Four of the 16 runs the Arc join still
refused on #613's part.

**What it is.** A valid solid of two closed shells apart, the part's
skin whole (43667.1290) and its offset (51146.3764 outward, 36887.2032
inward), no edge on more than two faces: a manifold, and by the
definition the answer -- no point within the thickness of a face that
stays is left out, none further is in (5956 random points each of the
four, none wrong). The user's rule of 2026-11-19 keeps a sealed answer
where it is a valid manifold (sec 90).

**The change** (`51f25cc685`). From level 5 it is the answer. Below
level 5 refused as before.

| Run | Volume |
|-----|--------|
| face 17 or 20, 1 outward | 7479.2419 |
| face 17 or 20, 1 inward | 6779.9264 |

![the ridge blend removed 1 either way, in section](models/pictures/t613_ridge_sealed.png)

**The cases** (level 5): `issue613_ridge_blend_f17_out1_sealed`,
`_in1_sealed`, `issue613_ridge_blend_f20_out1_sealed`, `_in1_sealed`
(two closed shells of those volumes);
`issue613_ridge_blend_f17_out1_sealed_refused` and `_in1_` stay, at
level 4.

**What it moved.** At level 5: the corpus' four lines from refused to
made, and of the scan 20 runs from refused to made, each read by some
2850 random points with none wrong where read -- the stadium's end
fillets (faces 3 and 10) at -1.20 to -1.45 (1090.2771 to 1268.7550; read
at -1.20, -1.30, -1.45) and the tube's rim fillets (faces 2 and 6) at
-0.80 to -0.95 (1136.6662 to 1325.0666; read at -0.80 and -0.95).
Nothing else: not a case line of the suites at levels 0, 3 frozen, 4 and
5 but the four new ones (thickness 974, boolean 111, draft 105, fillet
962 and 1 XFAIL), not a line of the corpus at levels 0 and 4, of the
sweep (levels 0 and 5), of the probe (levels 0 and 5), of the scan at
level 0, of the bench of sec 82; the bench of sec 89 as it was.

**What it costs.** Nothing: a test less.

**What is left of #613's 84 with the Arc join: 12.** The blends beside
the top (faces 5, 9, 10, 13) outward, eight runs: the corner arc on the
removed face runs past the face's B-spline (sec 88). Tried here: the
surface carried on by twice the thickness (`GeomLib::ExtendSurfByLength`)
gives the arc all its 21 points, but the arc then has no pcurve on the
removed face's surface, which everything after expects -- a crash. It
wants the removed face's image rebuilt on the extended surface. And the
cone (face 1), four runs, as in sec 88.

## The section of two tubes that touch, and a shape with a location (`4282092ecd`, `d55d67ebd4`, level 5, 2026-11-20, sec 95)

**Where it was met.** Sec 89 left one of the bench's solids refused as
B-splines, the enclosure with an upright fillet (face 11) removed 0.5
outward: its twin's thick solid valid, 2121.4539, and not sound, a
section "ending in a hook where two tubes are tangent". The same solid
in analytic form turned half round an axis has the hook too; and the
enclosure's face 14 at 1 outward has an edge 4.8e-6 off a pcurve (sec
92).

**The hook, traced.** The tubes round the fillet's straight edge (a
cylinder) and its round edge (a torus) touch at the vertex the two edges
meet at, (40.5, 5, 2) on the shape as made: there they have one tangent
plane, and their section runs through the point. The walk of the section
ends 7.2e-5 beside the vertex, on the bound of a tube, and a second line
7.2e-5 long joins the two; every walked point but the last lies on a
straight course to the vertex. The curve the intersection fits to the
walk leaves the walked points before its end -- 2.5e-4 off them 5e-4
from the end, and 1.1e-6 off the torus where it was asked for 1e-7 --
and `PipeInter` puts its end pole on the vertex: the last 1e-4
of the edge lies 37 deg off the rest, along the round edge's tube
beside it.

**The change** (`d55d67ebd4`, `BRepOffset_Tool::PipeInter`). From level
5, between tubes that are cylinders and tori: a section with an end
snapped onto a vertex the two tubes share, off the tubes by more than
`Precision::Confusion()` (read at 16 points along it and six within the
last 3 hundredths at such an end), is fitted to the walked points of the
same line, its end points on the vertices, and taken where that lies
nearer the tubes. Two bounds, both measured: fitted so whatever the
curve, a stadium's end fillets at 1.25 to 1.45 inward (sec 94) were
refused again, their section 1.7e-8 off the tubes with an end 1.2e-7 off
the vertex -- where it helped the curve was 1.5e-6 to 4.1e-6 off; and
between the B-spline tubes of #613's blends it lost 18 of the corpus'
answers, which the moved end pole has.

![the section's end at the vertex, before and from level 5](models/pictures/enclosure_section_hook.png)

**A shape with a location** (`4282092ecd`). Found by the turned
enclosure: at level 5 it was refused before the hook was looked at, by
the test of sec 92 -- which took the offset's normal from the surface
`BRep_Tool::Surface(face)` gives, already where the face is, and moved
it by the face's location again. Every case, the corpus, the sweep, the
probe and the scan run shapes with no location, and none showed it. The
probe has a switch for it now (`TURN=1`: every shape turned half round
an axis and moved). With the Arc join at level 5, 1676 runs:

| | right | wrong | refused |
|-|-------|-------|---------|
| the shapes as made, before and now | 1513 | 2 | 161 |
| turned, before (`e7be9451ca`) | 416 | 1 | 1259 |
| turned, now | 1513 | 2 | 161 |

1098 runs refused for the location alone, none made that is refused
now. The fault was in the fork from `5a30bcf665` (2026-11-20), at level
5 only.

**The cases** (level 5): `enclosure_turned_f11_out0.5_bop_clean`
(2121.4539; refused before), `enclosure_f14_out1_bop_clean` (4405.2895;
named by BOP's check before), `nurbs_enclosure_f11_out0.5` (2121.4539;
refused before).

**What it moved.** At level 5 only. The scan: 12 runs, 8 from invalid at the same volume to valid and 4
from refused to made --
the box with every edge filleted: face 14 at +0.65 (1343.5896), face 21
at +0.05 and +0.35 (98.9945, 712.5930) valid now; face 20 at +0.15
(290.7175), face 21 at +0.30, -0.05 and -0.10 (607.9767, 98.1379,
195.4911) made; the enclosure: face 2 at +0.85 (3685.7849), face 3 at
+1.10 and +1.35 (4900.9382, 6110.6536), face 12 at +0.45 and -0.45
(1903.3528, 1802.9654) valid now. Each of the twelve read by random
points (547 to 3000 read, `ONLY=` of the probe): none wrong.
The bench of sec 89 at level 5: 847 the same, none refused (846 and 1).
Nothing else: not a case line of the suites at levels 0, 3 frozen, 4 and
5 but the three new ones (thickness 977, boolean 111, draft 105, fillet
962 and 1 XFAIL), not a line of the corpus (levels 0, 4 and 5), of the
sweep (levels 0 and 5), of the probe (levels 0 and 5), of the scan at
level 0, of the bench of sec 82, of the bench of sec 89 at level 0.

**What it costs.** Nothing measured. Against `e7be9451ca` built the same
way, with and without by turns, three times each, at level 5: every face
of the box with every edge filleted, the enclosure, the stadium and the
hexagon with its top filleted at 0.5 and 1 either way, 8.16 to 8.30 s
for 8.15 to 8.17, 4.29 to 4.38 for 4.32, 1.96 to 1.97 for 1.95 to 1.96,
12.53 to 12.70 for 12.51 to 12.60; the bench of sec 89 on the first
three as B-splines, 33.74 to 33.89 s for 33.77 to 33.89, 31.55 to 32.11
for 31.63 to 32.18, 6.62 to 6.69 for 6.67 to 6.72. In the first bench
the walked line is asked for once (0.002 s) and fitted once (0.003 s).
(A library copied out of the install tree runs that bench in 6.7 s for
the 8.2 of one in the build tree: compare two built the same way.)

**Left.** Why the intersection's fitted curve leaves the walked points
at such an end is not traced; the walked line is taken in its place. The
B-spline tubes are left as they were.

## The Intersection join where it differs nowhere from the Arc join (`4b1c61c106`, level 5, 2026-11-20, sec 96)

**Where it was met.** The probe at level 5, 1676 runs a join: the Arc
join refuses 161, the Intersection join 523 and makes 2 invalid. The
bulk of them has one cause: a removed face tangent to the face beside it
along a curved edge. The fork closes such a rim with a square corner
made for straight edges only; a curved edge, or a corner where
several meet, is refused.

**The change** (`BRepOffset_MakeOffset::MakeThickSolid`). From level 5,
where the Intersection join has no valid answer and has nothing of its
own to build, the thick solid is made with the Arc join, and refused
where that is not valid. Nothing of its own, read on the shape given
(`JoinsDifferNowhere`): no edge between two kept faces that would have a
tube (none convex outward, none concave inward, none of a type not
read), and beside each tangent edge of a removed face a kept face whose
offset, carried on, never comes to the removed face -- across the edge
no more convex than the removed face outward, no less inward, by the
normal curvature of the two surfaces square to the edge at its middle.

**What the answer is, and is not.** The Arc join's: the wall ends flush
at the tangent edge. Where the edge is straight the fork's Intersection
join adds its square corner (a box with one edge filleted: 927.75 for
the Arc join's 926.19), so the answer is a sound thick solid and not
what square corners made for curved edges would give. Chosen over
refusing by the rule that a valid manifold solid is an answer.

![four of the runs answered: the face removed, the result, cut open](models/pictures/intersection_join_as_arc.png)

**The cases** (level 5, the Intersection join; each refused before, run
on the library before the change): `box_all12_f1_in0.5_join_as_arc`
(885.5000), `box_all12_f10_out0.5_join_as_arc` (1037.1089),
`cyl_both_f4_in1_join_as_arc` (862.7796), `stadium_f8_in1_join_as_arc`
(804.8242), `cone_fillet_f4_in1_join_as_arc` (764.8528),
`tube_fillet_f4_in0.5_join_as_arc` (707.2754),
`enclosure_f8_in0.5_join_as_arc` (1596.9152); and
`tube_fillet_f3_in1_join_refused`, an invalid solid of 161.2666 before,
which the Arc join refuses too.

**What it moved.** At level 5 only, the Intersection join only. The
probe: 1151 valid, 2 invalid and 523 refused before; 1244 valid and 432
refused now. 93 from refused to valid, each with the volume of the Arc
join's answer for the same face and thickness, which random points read
right (box with every edge filleted 28, the enclosure 10, the cylinder
with both rims filleted 10, the rounded box 10, the stadium 6, eleven
other shapes 2 to 4 each); the tube's fillet faces 3 and 5 at 1 inward
from invalid to refused. Not an Arc run moved. The corpus: six of #613's
runs from not done to valid, faces 3, 17 and 20 at 0.5 and 1 inward,
each with the Arc join's volume (2993.0177, 3466.6297, 3466.6297,
5941.9857, 6779.9264, 6779.9264). Nothing else: not a case line of the
suites at levels 0, 3 frozen, 4 and 5 but the eight new ones (thickness
985, boolean 111, draft 105, fillet 962 and 1 XFAIL), not a line of the
corpus at levels 0 and 4, of the sweep (levels 0 and 5), of the probe at
level 0, of the scan (levels 0 and 5), of the bench of sec 82, of the
bench of sec 89 (levels 0 and 5).
The probe with every shape turned (`TURN=1`, sec 95), level 5, both
joins: every run as on the shapes as made but one, the stadium's face 8
at 1 outward with the Intersection join, valid (1089.8837) as made and
refused turned -- so too on the library before this change. Not traced.

**What it costs.** With the Arc join nothing measured; with the
Intersection join the Arc join's attempt where the first failed. The
library before the change and after by turns, three times each, twice
over, at level 5, on a machine with other work running: every face of
the box with every edge filleted, the enclosure, the stadium and the
hexagon with its top filleted at 0.5 and 1 either way. The Arc join:
8.05 to 10.02 s for 8.02 to 9.51, 4.20 to 5.20 for 4.09 to 4.99, 1.92 to
2.12 for 1.87 to 2.23, 12.51 to 14.44 for 12.11 to 14.40. The
Intersection join: the box 12.95 to 15.95 s for 10.12 to 11.53 (28
answers for none), the enclosure 19.21 to 25.96 for 19.46 to 23.03 (14
for 4), the stadium 3.14 to 3.87 for 2.96 to 3.70 (12 for 6), the
hexagon 6.25 to 7.42 for 6.33 to 7.68 (16 for 14).

**Left.** 432 of the probe's runs with the Intersection join: square
corners for curved tangent edges are not made. The stadium's face 8
turned.

## A polyhedron hollow with no way in (`e236d4c4fb`, level 5, 2026-11-21, sec 97)

**Where it was met.** The probe's refusals with the Arc join at level 5,
161: 28 of them the box with every edge chamfered, a chamfer or a corner
facet removed inward. They are one case. A chamfer is 2.83 wide, and the
walls of the two faces beside it reach 1.41 a unit of thickness into it
each: at 1 they touch along its middle, beyond 1 they pass each other
and the chamfer is covered whole. A corner facet is covered from 0.47.
Nothing opens: the part is hollow with no way in.

**Traced.** On a shape of planes alone the last attempt intersects every
pair of faces (sec 79). It builds that solid -- with the caller's
Intersection on, the same thick solid comes back, two shells, valid --
and took an answer only where it opens through the faces removed.

**The change** (`BRepOffset_MakeOffset::MakeThickSolidAsGiven`). From
level 5 that attempt takes a solid that opens nowhere too, where it is
sound and weighs no more than a skin can. By the rule that a sealed
solid is an answer where it is a valid manifold (sec 94; said again on
2026-11-20). The walls touching along a line (the chamfers at 1 exactly)
stay refused.

![a facet and a chamfer covered whole, and a chamfer that still opens](models/pictures/chamferbox_sealed.png)

From outside such an answer is the part as given: the removed face is
whole again.

**The cases.** `chamferbox_all_corner_in0.5_refused` holds below level 5
(asked at level 4 now). At level 5, each two closed shells, the part's
skin and the faces that stay moved in, by the half spaces:
`chamferbox_all_corner_in0.5_sealed` (908.4755),
`chamferbox_all_corner_in1_sealed` (1730.7592),
`chamferbox_all_chamfer_in1.1_sealed` (1881.1957) -- each refused on the
library before the change; and `chamferbox_all_chamfer_in1_refused`,
before and now.

**What it moved.** At level 5 only. The probe: the eight corner facets
of the box with every edge chamfered at 0.5 and 1 inward, 16 runs of the
Arc join (908.4755 and 1730.7592; 400 points read each, none wrong) and
the same 16 of the Intersection join, from refused to made. The Arc
join's refusals: 145 of 1676 (161). The scan: 508 runs from refused to
made -- the box with every edge chamfered 288, the box with its top
edges chamfered 40, the scan's boxes `chamfer_1x3`, `chamfer_2x1` and
`chamfer_2x2` 68, 72 and 40 -- each against the part less the half spaces of the faces
that stay, moved in: none differs by more than the scan's four decimals.
The same check on the box with every edge chamfered, every face at 0.47,
0.5, 1, 1.1 and 1.4 inward: 118 made, none wrong. The bench of sec 89 at
level 5: eight runs that had nothing to compare now have, and differ:
the box as B-splines stays refused where its analytic form is answered
(below). Nothing else: the suites at levels 0, 3 frozen, 4 and 5 but the
case above and the four new ones (thickness 989, boolean 111, draft 105,
fillet 962 and 1 XFAIL), the corpus (levels 0, 4 and 5), the sweep
(levels 0 and 5), the probe and the scan at level 0, the bench of sec
82, the bench of sec 89 at level 0. The probe with every shape turned
(sec 95), level 5, both joins: as on the shapes as made, but the
stadium's run of sec 96.

**What it costs.** Nothing measured: the library before and after by
turns, three times each, level 5, the Arc join, every face at 0.5 and 1
either way -- the box with every edge filleted 8.26 to 8.32 s for 8.22
to 8.27, the enclosure 4.36 to 4.38 for 4.32 to 4.36, the stadium 1.98
to 2.01 for 1.97 to 1.98, the hexagon 12.69 to 12.70 for 12.59 to 12.71,
the box with every edge chamfered 12.40 to 12.45 for 12.29 to 12.35 (92
answers for 76).

**Left.** A shape of B-spline planes is answered on its analytic twin
(sec 89), and the twin's answer is taken only where it opens: a twin's
thick solid that opened nowhere was once the part with a dent (sec 89),
and that test is left as it is. The chamfers at 1 exactly.

## Every pair of faces, on analytic shapes (`1dd1dce51c`, level 5, 2026-11-21, sec 98)

**Where it was met.** The probe's refusals with the Arc join at level 5,
145 after sec 97: none of them a matter of the thickness -- a face
refused at 1 is refused at 0.05. Sixteen are the flat faces of a box
with its bottom edges filleted and its top edges chamfered, removed
inward: at a top corner of the removed face three faces that stay meet
(the next side, its chamfer, the removed side's own chamfer), and the
offsets of two that share only that vertex must cut each other. The Arc
join intersects faces across an edge only. Sec 79 gave shapes of planes
alone a last attempt with every pair of faces intersected; this box has
four fillets.

**The change** (`BRepOffset_MakeOffset::MakeThickSolidAsGiven`). From
level 5 that last attempt is made for the Arc join on any shape whose
faces lie on planes, cylinders, cones, spheres and tori. Its answer is
taken as before: sound, no heavier than a skin can be.

**Two bounds, both measured.** Made on any shape: #613's part (B-spline
blends) gained no answer, and the corpus' 198 refusals took 545 s for
266, one of #613's 308 s for 1.5. Made for the Intersection join too:
21 of the probe's runs came back valid with volumes unlike the Arc
join's (a fillet removed inward: the rounded box 962.0784 for 958.9712,
the stadium 501.5376 for 495.9301), with nothing to read them by.

![a side, a longer side and a chamfer removed inward](models/pictures/filletbox_chamfertop_sides.png)

**The cases** (level 5; each refused on the library before the change,
and at level 4 now, which the `_refused_level4` cases hold):
`filletbox_chamfertop_f1_in0.5` (909.2060),
`filletbox_chamfertop_f2_in1` (1699.6035),
`filletbox_chamfertop_f3_in0.5` (952.3278).

**What it moved.** At level 5 only. The probe: the sixteen runs, from
refused to made, 400 points read each, none wrong (the Arc join's
refusals: 129 of 1676); the same sixteen with the Intersection join,
which takes the Arc join's answer there (sec 96), the same volumes. The
scan: 296 runs from refused to made -- that box 232, the rounded box 16,
the box with every edge filleted 13, the enclosure 11, the countersink
10, the tube with a fillet 10, the stadium 4. Each read by random
points (400): none wrong in 294; in two, the box's long side at 1.35
and 1.4 inward, one point each, and one of 6000. At 1.35 it lies 0.157
inside the removed face, 1.551 from the nearest face that stays and
1.286 from the plane of the removed side's chamfer, whose offset runs on
to the removed face: wall, by the planes; the reading takes the nearest
face and misses it. The bench of sec 89 at level 5: 855 the same (847),
the eight new ones that box as B-splines. Nothing else: the suites at
levels 0, 3 frozen, 4 and 5 but the six new cases (thickness 995,
boolean 111, draft 105, fillet 962 and 1 XFAIL), the corpus (levels 0, 4
and 5; its refusals at level 5 263 s for 267), the sweep (levels 0 and
5), the probe and the scan at level 0, the bench of sec 82, the bench of
sec 89 at level 0. The probe with every shape turned (sec 95), level 5,
both joins: as on the shapes as made, but the stadium's run of sec 96.

**What it costs.** A refusal on such a shape, with the Arc join, takes
half as long again; an answer nothing. The library before and after by
turns, three times each, level 5, every face at 0.5 and 1 either way.
The Arc join: the box with every edge filleted (none refused) 7.85 to
8.03 s for 7.91 to 8.04, the enclosure (none) 4.15 to 4.20 for 4.08 to
4.22, the stadium (none) 1.87 to 1.94 for 1.85 to 1.91; the hexagon with
its top filleted (24 of 56 refused) 18.98 to 19.24 for 12.22 to 12.37,
the box with its top edges filleted (16 of 40) 2.53 to 2.60 for 1.52 to
1.57, the pocket with a filleted floor (24 of 60) 4.28 to 4.36 for 2.74
to 2.83, the box of this section (16 refused of 56 now, 32 before) 4.80
to 4.93 for 2.66 to 2.74. The Intersection join: nothing measured on six of
the seven (the enclosure 17.30 to 17.47 s for 17.21 to 17.56, the
stadium 2.80 to 2.86 for 2.76 to 2.78); that box 6.62 to 6.75 for 5.57
to 5.71 (20 answers for 4).

**Left.** The probe's 129: a fillet removed beside the fillets it
mitres with (the hexagon 24, the box with its top edges filleted 16, the
pocket's floor fillets 16, this box 16), where the offset comes apart
and only the rim's faces are left at every attempt; the two pockets'
walls inward (24); a chamfer at 1, its neighbours' walls touching (16,
sec 97); the tube with a fillet (9), the plate's slot (4), four more.
Not traced further.

## The corner between two tubes, inward (`f626894b0f`, level 5, 2026-11-21, sec 99)

**Where it was met.** The probe's refusals with the Arc join at level 5,
129 after sec 98: 24 are the walls of two pockets removed inward -- the
pocket with rounded corners (its four flat walls and its four corners,
16) and the pocket with a filleted floor (its four walls, 8). A plain
pocket's wall is made, at every level. Refused are the faces with a tangent edge and a concave edge meeting at
a vertex: the flat wall is tangent to the rounded corner along an
upright line and meets the floor in a concave edge, and at the foot of
the line the corner meets the floor in a concave arc.

**What was broken.** Inward, the two faces that stay at a concave edge
move apart and a tube closes the gap. So a tube round the corner's arc
with the floor ends at that vertex, and so does the tube round the
tangent edge. Between the two ends and the removed face a
piece is missing: the points nearer than the thickness to the vertex
itself. Outward the same corner, between the tangent edge's tube and
the tube round a convex edge, has been a piece of sphere since the
tubes were made; inward it was left out, the rim stayed open there, the
removed face was not joined to the rest and the thick solid refused.

**The change** (`BRepOffset_MakeOffset::ToContext`). From level 5 the
corner is made inward as well.

![a flat wall, a rounded corner and a wall above a filleted floor removed inward](models/pictures/pocket_wall_tube_corner.png)

**The cases** (level 5; each refused on the library before the change,
and at level 4 now, which the `_refused_level4` cases hold):
`pocket_round_f8_in0.5_tube_corner` (1983.5855),
`pocket_round_f7_in1_tube_corner` (3893.5055),
`pocket_fillet_f1_in1_tube_corner` (3015.8343).

**How it was read.** The probe's points (400 a run) leave out a point
whose nearest kept point lies on a sharp edge of the removed face, and
every point of the new corner is one. So the corner was read apart, on
three runs (the flat wall at 0.5, the corner at 1, the wall above the
filleted floor at 0.5): of the points in the part round each such
vertex whose nearest kept point is on the sharp edge alone and whose
nearest point of the tangent edge is its end, those nearer than the
thickness to the vertex are all in the result (41 to 61 a vertex),
those farther all out of it (339 to 359).

**What it moved.** At level 5 only. The probe: the 24 runs, from refused
to made, 400 points read each, none wrong (the Arc join's refusals: 105
of 1676). The scan: 360 runs from refused to made, the pocket with
rounded corners 240 and the other 120, each read by 400 points, none
wrong. The bench of sec 89 at level 5: 867 the same (855), the twelve
new ones the pockets' walls as B-splines. Nothing else: the suites at
levels 0, 3 frozen, 4 and 5 but the six new cases (thickness 1001,
boolean 111, draft 105, fillet 962 and 1 XFAIL), the corpus (levels 0, 4
and 5), the sweep (levels 0 and 5), the probe and the scan at level 0,
the bench of sec 82, the bench of sec 89 at level 0. The probe with
every shape turned (sec 95), level 5: the same 24.

**What it costs.** Nothing measured. The library before and after by
turns, three times each, level 5, the Arc join, every face at 0.5 and 1
either way: the box with every edge filleted 7.93 to 7.98 s for 7.80 to
7.97, the enclosure 4.08 to 4.22 for 4.07 to 4.19, the stadium 1.88 to
1.92 for 1.86 to 1.92, the hexagon with its top filleted 18.75 to 18.91
for 18.80 to 19.04, the box with its top edges filleted 2.53 to 2.59
for 2.53 to 2.54, the tube with a fillet 0.59 for 0.58 to 0.60, the
plate with a slot 1.85 to 1.91 for 1.82 to 1.86; the pocket with a
filleted floor (44 made for 36) 4.15 to 4.29 for 4.25 to 4.34, the
pocket with rounded corners (60 for 44) 2.23 to 2.28 for 2.73 to 2.80.

## A fillet that mitres with its neighbours, without the tubes (`ed6d80b701`, level 5, 2026-11-21, sec 100)

**Where it was met.** The probe's refusals with the Arc join at level 5,
105 after sec 99: 72 are fillets removed that mitre with the fillets
beside them (a box with its four top edges filleted, a hexagon with its
top edges filleted, a box with fillets below and chamfers above, a
pocket with a filleted floor).

**What was broken.** The removed fillet is tangent to the flat it rounds
along one edge and to the side along the other, and a tube closes
each. At the vertex where the mitre fades out the tube ends, the
next fillet's offset carried on to the removed one begins, and the two
only touch: the rim stays open there at every attempt.

**The change** (`BRepOffset_MakeOffset::MakeThickSolidAsGiven`,
`ToContext`). From level 5, after every other attempt has refused, the
Arc join, a removed face with a tangent edge, a shape of planes,
cylinders, cones, spheres and tori: once more with no tube. The offset of
the face beside a tangent edge is carried on to the removed face's
surface, as at any other edge, and the wall is cut off flush there; with
every pair of faces intersected (sec 98). The two ways of the loops
without the pairs were tried first and dropped: they made none of the
416 scan runs below, and cost #613's part 8.6 s on a refusal of 14.1.

![fillets removed that mitre with their neighbours, and a tube's flat end](models/pictures/flush_rims.png)

**It is another answer at the tangent edges.** With the tubes the wall
is the points nearer than the thickness to a face that stays; without
them, beside a tangent edge, it is what lies beyond the neighbour's
offset carried on: inward thicker than the thickness there, outward
without the lip the tube leaves on the removed face. Away from the
tangent edges the two are the same. Where a face is made with the tubes
at one thickness and without at the next the volume steps: the box with
one top edge filleted, the fillet removed inward, 2601.2845 at 1.4 with
the tubes, 2684.0368 at 1.45 and 2761.2478 at 1.5 without (82.16 from
1.35 to 1.4, then 82.75 and 77.21); the tube's flat end, 2 wide, outward, 1605.3510 at
0.95 with its two lips nearly closed over it and 1499.2407 at 1 without
them.

**The cases** (level 5; each refused on the library before the change,
and at level 4 now but the last, invalid there as it was):
`box_top4_f3_in0.5_flush_rim` (990.3334),
`pocket_fillet_f3_out0.5_flush_rim` (1707.6374),
`box_top4_f3_in1_flush_rim_sealed` and
`hex_top_f3_in0.5_flush_rim_sealed` (two closed shells, sec 97: the
offsets of the two faces beside the fillet meet before they come to it;
1898.7699 and 445.8396), `tube_fillet_f4_out1_flush_rim` (1499.2407,
which was `tube_fillet_top_out1_refused_level5`). The volumes are those
of the part less the kept faces' offsets carried on, built with
booleans.

**How it was read.** The probe's points take the wall with the tubes for
right, so a run made without them has wrong points at the lips. The
probe now counts, of a run's wrong points, those off the lips: the
nearest kept point not on a tangent edge of the removed face, and no
face beside such an edge with its surface, carried on, within the
thickness. Every run made here has none.

**Where the face is not opened (2027-01-01, with sec 133).** The flat's
offset comes to the round only while the wall is under 0.293 of the
fillet's radius (the two flats' offsets meet at the radius less the wall
from the edge, and the round is left at sqrt(r^2 - (r - t)^2)): 0.439 for
the hexagon's fillets of 1.5, 0.586 for the box's of 2. Over that, sec
133's rule asks the tubes -- and the answer made here carries the flats
on all the same: they meet under the round, the hollow is closed off as a
second shell, and the face asked for is not opened at all. It is a sealed
answer and stands as those do (sec 90, 94, 97), but it is not the exact
one: in a cut through the middle of the removed round, square to it, the
wall's area is 23.1671 by the tubes and 23.5694 as answered for the
hexagon at 0.5 inward, 45.5578 and 45.7290 at 1, and 53.7593 and 54.4978
for the box with four top fillets at 1 (at 0.5 the box is led on, opened,
and right: 27.7811). The areas are made from the outline's own lines by
cuts in the plane, without an offset. The mend is the piece named under
"What is left".

The probe's 400 points in the whole box met those lips by chance: the
hexagon's six rounds at 0.5, one answer, had 3, 1, 0, 0, 2 and 0 wrong.
It aims points at the lips now (`lips N wrong M` at the end of a line,
the older fields as they were). At level 5, 26 Arc runs are wrong there
and nowhere else: the hexagon's six rounds at 0.5 and 1 and the box's four
top fillets at 1 inward (16, all of two shells), the pocket's four floor
fillets at 0.5 and 1 outward (8, without the lips), and the boss's side at
0.5 and 1 (sec 133: led on by the shape, the tubes by the kernel). At
level 0, the boss's two alone.

**What it moved.** At level 5 only. The probe: 31 runs from refused to
made (the box with four top fillets 8, the hexagon 6, the pocket's floor
fillets outward 8, the box with fillets below 8, the tube's flat end at
1), 10 of them with wrong points, all at the lips. The scan: 416 runs
from refused to made (108, 72, 108, 108, 11, and 9 on three boxes with
fillets), 117 with wrong points, all at the lips. The bench of sec 89 at
level 5: 881 the same (867) with sec 101's two, 14 refused as B-splines
and made as they are (8): the hexagon's six fillets at 0.5 inward.
Nothing else: the suites at levels 0, 3 frozen, 4 and 5 but the new
cases, the corpus (levels 0, 4 and 5), the sweep (levels 0 and 5), the
probe and the scan at level 0, the bench of sec 82, the bench of sec 89
at level 0. The probe with every shape turned (sec 95), level 5: the
same runs.

**What it costs.** A refusal on a face with a tangent edge, on a shape of
planes, cylinders, cones, spheres and tori, takes one attempt more,
whether it then is made or not. The library before (before sec 99 and after
it) and now by turns, three times each, level 5, the Arc join, every face at 0.5
and 1 either way: the hexagon with its top filleted (38 made for 32)
21.12 to 21.20 s for 18.85 to 19.76, the box with its top edges filleted
(32 for 24) 3.39 to 3.46 for 2.51 to 2.75, the pocket with a filleted
floor (52 for 44) 5.67 to 5.76 for 4.19 to 4.48, the box with fillets
below (48 for 40) 5.78 to 6.05 for 4.84 to 5.21, the tube with a fillet
(16 for 15) 0.80 to 0.86 for 0.60 to 0.63; with no such refusal the same:
the box with every edge filleted 8.06 to 8.33 for 7.81 to 8.29, the
enclosure 4.22 to 4.38 for 4.13 to 4.36, the stadium 1.93 to 1.99 for
1.89 to 1.99, the pocket with rounded corners 2.20 to 2.37 for 2.29 to
2.40; the plate with a slot, with sec 101 (40 for 36), 1.36 to 1.45 for
1.81 to 1.95. The Intersection join, where it
takes the Arc join's answer, twice each: the tube with a fillet 0.54 to
0.57 for 0.35 to 0.36, the hexagon 5.54 to 5.79 for 5.38 to 5.54, the
box with its top edges filleted 4.12 to 4.26 for 4.10 to 4.13, the
pocket with a filleted floor 5.31 to 5.48 for 5.26 to 5.29, the box with
fillets below 6.76 to 7.13 for 6.67 to 6.70, the box with every edge
filleted 11.78 to 11.84 for 11.88 to 11.97, the enclosure 17.53 to 17.65
for 17.25 to 17.49, the stadium 2.82 to 2.97 for 2.82 to 2.86, the
pocket with rounded corners 1.89 to 2.01 for 1.87 to 1.88, the plate
with a slot 1.06 to 1.11 for 1.05 (the higher of each pair now with the
machine no longer quiet; a third pass on a busy machine told nothing).
The corpus at level 5, its 198 refusals timed: 252.0 s in all for 252.4,
#613's part at 1 inward 14.1 s for 14.1.

**What is left.** Of the 72, 42: the fillets of the box with four top
fillets and of the box with fillets below outward (16), the pocket's
floor fillets inward (8), the hexagon's outward and at 1 inward (18 --
at 1 the part less the offsets carried on is 833.3323). There the offset
of the flat runs away from the fillet's surface or the offsets carried
on leave a gap at the vertex where the mitre fades: a piece to close it
is not built.

## A tube's edge on a cap across the seam (`6399a3d04d`, level 5, 2026-11-21, sec 101)

**Where it was met.** Sec 100's first gate: a plate with a slot, the
slot's rounded end removed outward at 0.5, came back 1233.5735 made
without the tubes and 1228.5358 as B-splines -- and 1228.5358 is what
the slot's other end, its mirror image, has always made. One end was
refused at every thickness and level, the other made.

**What was broken.** The slot's end is half a cylinder. The one that
lies across the cylinder's seam is cut in two by it when the slot is
made and put together again (`removeSplitter`) as one face from -pi/2
to pi/2. The tubes round its two tangent edges have their edges on the
removed face beyond its ends (`TangentTubeEdgeOnCap`), and those edges'
pcurves, projected onto the cylinder, come in the cylinder's own period,
from 0 on: the one beyond -pi/2 lay at 3pi/2, a period off the face.
The wires of the rim were taken wrong -- the removed face's own area
came back as a face of the rim -- every offset face hung from there and
was dropped, and the thickness was refused.

**The change** (`IntoCapPeriod`). From level 5 a pcurve projected onto a
periodic removed face, the tube's edge and the corner's arc (sec 99), is
moved by whole periods to where its middle is nearest the middle of the
face.

![the slot's end across the seam removed outward and inward](models/pictures/slot_seam_end.png)

**The cases** (level 5; refused on the library before the change, and
at level 4 now): `plate_slot_seam_end_out0.5` (1228.5358), `_in0.5`
(1078.2841), `_out1` (2595.8041), `_in1` (1994.1625), each with
`_other_end`, the mirror image at the same volume at every level.

**What it moved.** At level 5 only. The probe: the 4 runs, from refused
to made, none wrong (the Arc join's refusals: 70 of 1676 with sec
100's). The scan: 60 runs from refused to made, none wrong. The bench
of sec 89: the end at 0.5 either way, the same. Gated with sec 100.

**What it costs.** Nothing: no check is added.

## The vertex where a removed fillet's mitre fades out (`ae974e62e1`, level 5, 2026-11-22, sec 102)

**Where it was met.** The 42 runs sec 100 left: a fillet removed that
mitres with the fillets beside it, where the next fillet's offset passes
over the removed one -- the box with four top fillets, the box with
fillets below and chamfers above and the hexagon outward, the pocket's
floor fillets inward.

**What was broken.** As in sec 100: at the vertex where the mitre fades
out, every face tangent, the tube round the removed fillet's tangent
edge ends, the next fillet's offset carried on to the removed fillet
begins, and the two only touch, in the offset of the vertex. Sec 100's
retry without the tubes does not make these: the next fillet's offset
passes over the removed face, and carried on alone it leaves a gap at
that vertex.

**The change** (`ToContext`: `MitreFadePatches`,
`CornerPastTangentLine`). From level 5, the Arc join. What is between
the tube and the next fillet's wall is flat, two faces at the vertex V
with its offset V':
- the tube's end, in the plane square to the tangent edge at V: between
  the tube's end arc, the removed face and the line from V to V';
- the end of the next fillet's wall, in the plane through V, V' and the
  removed face's tangent line at V (a cylinder's ruling): between the
  line from V to V', the removed face and the next fillet's offset. The
  wall is cut by the removed face's surface as far as that surface goes,
  to the tangent line, and by this plane from there.

`ExtentFace` has already joined V' to the section of the next fillet's
offset with the removed face by a step, and where the two fillets are
square to each other that step is the second face's third edge as it
is. Where they are not (the hexagon, 120 deg) the step ends at the
section's nearest point, short of the tangent line, and is no plane
curve: the section is taken on to the line (`SectionEndIntoPlane`) and
the step replaced by the plane's cut of the offset (`StepIntoPlane`).
At the mitre's other, sharp end the hexagon has the same trouble in the
corner sphere of the tube: the section ends 1.155 thicknesses from the vertex, off the
sphere, and the sphere was built through it all the same, with an edge
of tolerance 0.16 at a thickness of 1. There the sphere now ends on the
removed face's tangent line, at the thickness from the vertex, and a
flat face in the plane of the line and the step goes on to the
section's end.

![fillets removed that mitre with their neighbours: tube end and flat faces](models/pictures/mitre_fade.png)

With it:
- `ContextIntByArc` stores the edges of every face made at a vertex of
  the removed face; it took one.
- `HasVertexInAWall` (sec 93) refused these results, valid and equal to
  the reference: the tube's end on the removed face, carried on beyond
  the mitre, lies inside the next fillet's wall by distance alone. A rim
  edge at the thickness from an edge of the removed face now counts as
  one of the rim.
- `UpdateTolerance` measured anew the tolerance of an input vertex a new
  edge ends on (2.78e-7 to 2.02e-7: the probe's "input changed", 12
  runs at the first gate); at level 5 the removed faces' vertices are
  left as given. And the second face's plane is put through its three
  corners: the section's end is a computed point 2e-7 off the plane
  through the tangent line, the line to it had its tolerance raised to
  that and the input vertex's with it (6 runs at the second gate).

**How it was judged.** `probe/mitre_exact.py` builds the solid with
booleans: the closed offset less the part (inward the part less the
offset), cut off beyond the removed cylinder between its two tangent
lines, but for the tubes round its tangent edges and the balls at their
sharp ends. 72 runs -- four fillets of each box, the hexagon's six, the
pocket's four, at 0.25, 0.5, 0.75 and 1 -- every one valid and the
same: both differences of volume 0.000000. And every scan run that
changed (662, below) read by the probe's random points: none wrong.

**The cases** (level 5; each refused on the library before the change
and at level 4 now, `_refused_level4`): `box_top4_f3_out0.5_mitre_fade`
(1062.0422), `box_top4_f10_out1_mitre_fade` (2230.9308),
`hex_top_f3_out0.5_mitre_fade` (499.2644), `hex_top_f3_out1_mitre_fade`
(1062.8165), `pocket_fillet_f3_in0.5_mitre_fade` (1572.9441),
`filletbox_chamfertop_f8_out0.5_mitre_fade` (1015.2484); the volumes are
the reference's.

**What it moved.** At level 5 only. The probe: 36 runs from refused to
made, none wrong (the box with four top fillets 8, the hexagon 12, the
pocket 8, the box with fillets below 8); the Arc join's refusals 34 of
1676 for 70. The scan: 482 runs from refused to made (782 to 416 of
13440 and 164 to 48 of 11700), none refused or invalid that was made.
And 180 more changed in the fifth digit, the hexagon's sides removed
outward (474.4709 to 474.4667 at 0.5, 1005.0768 to 1005.0599 at 1):
the corner sphere above. The old result had edges of tolerance 0.08
and 0.16 there and errors of the boolean checker (too small an edge);
the new one has none, 1e-5, and the two are the same solid by cuts
either way at 1. The bench of sec 89 at level 5: 899 the same (881), 14
refused as B-splines, 1 with no reference (19). Nothing else: the
suites at levels 0, 3 frozen, 4 and 5 but the new cases, the corpus
(levels 0, 4 and 5), the sweep (levels 0 and 5), the probe and the scan
at level 0, the bench of sec 82, the bench of sec 89 at level 0. The
probe with every shape turned (sec 95), level 5: the same 36 runs, no
input changed.

**What it costs.** No check is added to a run without such a vertex.
The library before and now by turns, three times each, level 5, the Arc
join, every face at 0.5 and 1 either way; the shapes it makes are
quicker, the attempts that refused no longer run: the hexagon (50 made
for 38) 5.13 to 5.25 s for 20.59 to 21.22, the box with its top edges
filleted (40 for 32) 2.55 to 2.61 for 3.23 to 3.35, the pocket with a
filleted floor (60 for 52) 4.40 to 4.58 for 5.43 to 5.67, the box with
fillets below (56 for 48) 4.90 to 5.02 for 5.54 to 6.13; the others the
same: the box with every edge filleted 7.79 to 8.47 for 7.99 to 8.15,
the enclosure 4.12 to 4.43 for 4.17 to 4.25, the stadium 1.91 to 2.16
for 1.90 to 1.95, the pocket with rounded corners 2.20 to 2.25 for 2.19
to 2.36, the tube with a fillet 0.81 to 0.82 for 0.80 to 0.84, the
plate with a slot 1.39 to 1.41 for 1.37 to 1.44. The Intersection join,
twice each, the same: the hexagon 5.45 and 5.53 for 5.44 and 5.46, the
box with every edge filleted 11.90 and 12.08 for 11.86 and 12.04, the
enclosure 17.41 and 17.46 for 17.21 and 17.47, the others within 0.2.
The corpus at level 5, its 198 refusals timed, twice each by turns:
246.7 and 257.5 s in all for 245.3 and 246.4; #613's part at 1 inward
the same.

**What is left.** Of the probe's 34 Arc refusals: the hexagon's six
fillets at 1 inward (the attempt without the tubes throws; not
traced), the tube with a fillet 8, the chamfered boxes 16, rightly, four
single runs.

## The piece of a section on the far side of a seam (`ffa6d8cf03`, level 5, 2026-11-22, sec 103)

![the hexagon's top fillet removed inward](models/pictures/seam_piece.png)

The hexagon of sec 100 (circumradius 10, height 8, its six top edges
filleted 1.5), one fillet removed inward at 0.8 and more: refused, where
0.5 gave the sealed answer of sec 100.

**The cause, traced.** The attempt without the tubes stretches the
offset of each face beside the removed one up to the removed face's
surface (`BRepOffset_Tool::ExtentFace`): for each edge of the offset
face it takes the section of the stretched face with the stop face and
rebuilds the edge on it. The next fillet's offset is a cylinder, 0.5 in
radius at 1, and the removed fillet's surface cuts it in two pieces
parted at the cylinder's seam (z = 6.5), where the edge begins. Of
several pieces `SelectEdge` took the one whose ends lie nearest the
edge's, by the sum of the two distances and nothing else -- and here
that was the short piece below the seam, nearer by 2.24 to 2.38, which
shares nothing of the edge's span round the cylinder. The edge's vertex
(5.767, 7.16, 7) then had no parameter on the rebuilt edge,
`BRep_Tool::Parameter` threw and the thickness was refused. At 0.5 the
other piece is the nearer one.

**The fix.** From level 5, where the section has more than one piece
and the stretched face is periodic, the span of the edge round the face
(by its pcurve) is compared with each piece's, a whole number of
periods apart at most: a chosen piece that shares none of it (less than
1e-6 of a period) gives way to the piece that shares most. Where the
chosen piece shares any, or no other does, nothing changes.

**The results.** Each of the six fillets, at 0.5, 0.9, 1, 1.1 and 1.25
inward: valid, two closed shells, 445.8396, 760.6321, 833.3323,
903.7034 and 1004.9703 -- the part less the inset prism with five of
its top edges filleted 1.5 less the thickness, built with booleans:
three of the faces at the five thicknesses, 15 runs, each the same
solid as the kernel's, both differences 0.000000.

**Cases.** `hex_top_f3_in1_seam_piece_sealed`, `..f12_in1..` and
`..f3_in1.25..`, each with `_refused_level4`: 1039 at levels 0, 3
frozen, 4 and 5. The three fail on the library before the fix
(refused).

**The gate.** The probe at level 5: the hexagon's six refusals made,
none wrong off the lips (the Arc join's refusals 28 of 1676 for 34),
no input changed. The scan: 84 runs from refused to made (416 to 332
of 13440), the hexagon's six fillets from 0.8 to 1.45 inward; read
again by random points, 77 right and 7 with points wrong at the lips
alone (the flush convention of sec 100). Nothing else changed: the
suites at levels 0, 3 frozen, 4 and 5 but the new cases, the boolean,
draft and fillet suites, the corpus (levels 0, 4 and 5), the sweep
(levels 0 and 5), the probe and the scan at level 0, the second and
third scan sets at level 5, the bench of sec 82, the bench of sec 89 at
levels 0 and 5, the probe with every shape turned but the same six
runs.

**What it costs.** The check runs only where a section has several
pieces on a periodic face: nine points on a pcurve for each. The
library before and now by turns, three times each, level 5, the Arc
join, every face at 0.5 and 1 either way: the hexagon (56 made for 50)
4.69 to 4.80 s for 4.98 to 5.24; the others the same: the box with
every edge filleted 7.85 to 8.05 for 7.87 to 8.26, the enclosure 4.04
to 4.27 for 4.14 to 4.22, the stadium 1.83 to 1.87 for 1.89 to 1.91,
the box with its top edges filleted 2.55 to 2.58 for 2.51 to 2.59, the
pocket with a filleted floor 4.41 to 4.53 for 4.42 to 4.52, the box
with fillets below 4.91 to 5.05 for 5.03 to 5.04, the pocket with
rounded corners 2.16 to 2.26 for 2.18 to 2.26, the tube with a fillet
0.80 to 0.82 for 0.81 to 0.84, the plate with a slot 1.34 to 1.39 for
1.39 to 1.45. The Intersection join, twice each, the same: the hexagon
5.35 and 5.50 for 5.34 and 5.44, the box with every edge filleted 11.50
and 11.57 for 11.75 and 11.89, the enclosure 16.98 and 17.21 for 17.11
and 17.32, the others within 0.25.
The corpus at level 5, its 198 refusals timed, twice each by turns:
245.3 and 250.4 s in all for 245.0 and 248.0, and the same results.

**What is left.** Of the probe's 28 Arc refusals: the tube with a
fillet 8, the chamfered boxes 16, rightly, four single runs (the cup's
f5, the countersink's f2, the stepped shaft's f1 at 1 inward, the
cylinder with a chamfered top), none traced.

## The sealed thick solid, outward (`9af0016de1`, level 5, 2026-11-22, sec 104)

![the tube's top fillet removed outward](models/pictures/sealed_out.png)

The tube of sec 78 (10 and 6 in radius, 12 high, its two top edges
filleted 1), a top fillet removed outward at 0.8 and more: refused.

**The cause, traced.** The fillet is a quarter, 0.7654 from either
tangent edge to its middle. The tubes round the two tangent edges,
wider than that, cut each other before they come to the fillet
(`theTubePairs`, sec 88): nothing of the rim ends on the removed face,
and the offset is one closed shell round the part. The answer is the
sealed one of sec 94 -- the part's skin whole, the removed face in it,
and the offset -- but `MakeSealedThickSolid` put that together inward
only. Outward the skin was glued without the removed face: a solid of
two shells, one open (12 edges on one face), which the soundness test
refused.

**The fix.** From level 5 the outward case is put together as well:
where every offset face is in one closed shell, no face that stays has
an image, and the skin with the removed faces closes, the solid is the
offset's shell outside and the skin for a void.

**The results.** The outer and the inner fillet at 0.8, 1 and 1.5:
1316.3208, 1686.4931, 2663.1977 and 1331.6908, 1702.6459, 2682.9667,
each the same solid as the wall built with booleans (the part's closed
offset less the part, less what lies beyond the removed fillet outside
the two tubes): both differences 0.000000. The flat top between the
fillets, 2 wide, removed outward past 1 comes to the same answer, where
the attempt without the tubes (sec 100) answered before: 1798.1287 at
1.05 for 1577.9361, 2691.2589 at 1.5 for 2303.5044 -- the new ones the
same solids as the wall with the tubes built with booleans, so that the
volume goes on from 1510.1997 at 0.9 where it stepped down. At 1
exactly, the two tubes touching, it is still sec 100's 1499.2407 (the
wall with the tubes would be 1701.6867).

**Cases.** `tube_fillet_outer_out0.8_sealed`, `..inner_out0.8..`,
`..top_out1.05..`, `..top_out1.5..`, each with `_refused_level4`. And
four that said refused: `tube_fillet_outer_out1_refused_level5` and
`..inner..` (sec 78) are `..out1_sealed` now, and
`tube_fillet_outer_out1.5_refused` and `..inner..` (sec 86: the result
that had the inside of the tube for material, 7521.4676, refused at
every level) are refused at levels 0 and 4 and `..out1.5_sealed` at 5.
1051 at levels 0, 3 frozen, 4 and 5. The eight sealed cases fail on the
library before the fix.

**The gate.** The probe at level 5: the tube's two fillets at 1 made
and right (the Arc join's refusals 26 of 1676 for 28), no input changed.
The scan: 30 runs from refused to made (332 to 302 of 13440), the two
fillets from 0.8 to 1.5, and 10 changed, the top from 1.05 to 1.5; the
40 read again by random points, none wrong. Nothing else changed: the
suites but these cases, the boolean, draft and fillet suites, the
corpus (levels 0, 4 and 5), the sweep (levels 0 and 5), the probe and
the scan at level 0, the second and third scan sets at level 5, the
bench of sec 82, the bench of sec 89 at levels 0 and 5, the probe with
every shape turned but the same two runs.

**What it costs.** Outward, the offset's faces are glued once more to
see whether they close. The library before and now by turns, level 5,
every face at 0.5 and 1 either way. The Arc join, three times each: the
tube (18 made for 16) 0.77 to 0.83 s for 0.81 to 0.87; the others the
same: the box with every edge filleted 8.08 to 8.40 for 8.24 to 8.29,
the enclosure 4.18 to 4.38 for 4.24 to 4.49, the stadium 1.90 to 2.01
for 1.96 to 2.02, the hexagon 4.85 to 5.19 for 4.85 to 5.22, the box
with its top edges filleted 2.56 to 2.78 for 2.53 to 2.75, the pocket
with a filleted floor 4.49 to 4.86 for 4.56 to 4.80, the box with
fillets below 4.99 to 5.36 for 5.10 to 5.34, the pocket with rounded
corners 2.26 to 2.41 for 2.25 to 2.40, the plate with a slot 1.39 to
1.48 for 1.39 to 1.46. The Intersection join, four times each, the
same: the box with every edge filleted 11.74 to 12.14 for 11.69 to
11.96, the enclosure 17.39 to 17.65 for 17.18 to 17.68, the hexagon
5.42 to 5.61 for 5.51 to 5.55, the others within 0.1. The corpus at
level 5, its 198 refusals timed, twice each by turns: 255.0 and 245.6 s
in all for 244.0 and 247.2, and the same results.

**What is left.** Of the probe's 26 Arc refusals: the chamfered boxes
16, rightly; the tube 6, every face at 1 inward -- the fillets' offsets
are circles there (radius 1 less 1), and past 1 a face beside a fillet
(the sides, the top) is refused where the bottom is made (1345.3957 at
1.05, the fillets gone): the fillet tangent to the removed face has no
offset to carry on to it, and the face beyond it is not carried on in
its place -- a construction not there; and four single runs, three of
them at 1 exactly and nowhere else in the scan (the cylinder with a
chamfered top, the countersink, the stepped shaft with a fillet), the
fourth the cup's flat from 0.95 inward, about half its wall (2 thick).
None of these traced further.

## A face beside a fillet, removed inward past the fillet's radius (`0cd1f3f871`, `26a5df35b0`, level 5, 2026-11-23, sec 105)

![the tube's walls and top removed 1.5 inward](models/pictures/tube_fillet_past.png)

The tube of sec 78 (10 and 6 in radius, 12 high, its two top edges
filleted 1), a face beside a fillet -- the outer wall, the top, the
inner wall -- removed inward by more than 1: refused, where the bottom
was made (sec 104, what is left).

**The causes, traced.** Past its radius a fillet's offset is turned
inside out and not kept, and the removed face's rim there is the tube
round its tangent edge, built from the edge of that offset.

1. `Geom_OffsetSurface::Surface()` gives the "equivalent surface" its
   points are taken from. For a cylinder offset past its axis, a sphere
   past its centre and a torus past the centre of its tube it gave the
   surface of the opposite radius with its X axis reversed -- that
   surface mirrored, so that the point of (u, v) was not on the normal
   of the basis surface at (u, v): up to 0.09 off for a cylinder of
   radius 1 at 1.05, and the fillet's offset in the opposite quarter of
   its tube. The tube was built from an edge 0.1 off, and every attempt
   failed. (The branch for the torus is new in OCCT 8; the mirror is
   upstream's.)
2. With that right, the wall's tube has still to be cut by the offsets
   of the faces beyond the vanished fillet (the top for a wall, the
   walls for the top), which share no edge with it: nothing asked for
   those sections.
3. Cut by two closed sections, a tube has three bands; the loop builder
   gave each closed edge to the first band it found alone, and the band
   between the two was never made.
4. The top removed, its two tubes (2 apart, wider than 1) pass through
   each other in a circle and each is cut by its wall in another: the
   rim between them is a ring between two closed edges, where the tube
   pairs' lens (sec 88) made one wire of all the edges.
5. And the first attempt, without the tubes, answered the top with a
   valid solid not hollowed at all (2390.0910 for the part's 2391.1690).

**The fix.** (1) at every level: the cylinder's frame is turned half
round its axis, the sphere's has its three directions reversed, which
give the point at the same parameters; the torus past its tube's
centre has no equivalent surface and is evaluated as an offset. No
result of the suites, the corpus, the sweep, the probe or the scan
changed with it at level 0 or 4. The rest from level 5: a tube beside a
face that stays and has no offset is intersected with the offsets of
the faces beyond that face; when that gives edges, every band of a
periodic face between closed edges is made (`BRepAlgo_LoopEverySeamBand`),
and the bands left with an edge no other piece uses are dropped; the
rim between two tubes whose edges are each closed is a face with a wire
an edge; and the attempt with the tubes cut by each other is taken only
when the result weighs no more than a skin can (sec 79's bound).

**The results.** The outer wall at 1.05, 1.2, 1.5 and 1.9: 875.6851,
992.0264, 1215.2986, 1492.7581; the inner wall 1052.4201, 1177.7218,
1408.7679, 1678.2275; the top 1426.0916, 1603.2132, 1928.1325,
2306.1712, two shells: the two tubes close the cavity under the top,
and the answer is the sealed one of sec 94. Each is the part less the
cavity revolved from its profile, built with booleans
(`probe/tube_exact.py`): the same volume to 1e-4 and no random point of
4000 on the other side, for every one of the scan's 30 runs from 1.05
to 1.5. These are the Arc join's own answers, the lip round the
tangent edge a quarter tube -- not sec 100's flush convention. At 1
exactly, the fillet's offset a circle, the three are refused as before.

**Cases.** `offset_surface_past_centre` (the point of an offset surface
of a cylinder, a sphere and a torus is on the basis surface's normal,
0.5 and 1.05 inward of radius 1),
`tube_fillet_outer_wall_in1.05_past_fillet`, `..in1.5..`,
`tube_fillet_inner_wall_in1.05_past_fillet`, `..in1.5..`,
`tube_fillet_top_in1.05_sealed`, `..in1.5..`, the six each with
`_refused_level4`. 1064 at levels 0, 3 frozen, 4 and 5. The seven fail
on the library before the fix: the surface 0.0296, 0.0932 and 0.0272
off in its first three points, the six refused.

**The gate.** The scan at level 5: 30 runs from refused to made (302 to
272 of 13440), the tube's faces 1, 4 and 5 from 1.05 to 1.5 inward,
all read against the boolean wall as above; three islands more, the
three faces refused at 1 alone now. Nothing else changed: the suites
but these cases, the boolean (111), draft (105) and fillet (962 and 1)
suites, the corpus (levels 0, 4 and 5), the sweep (levels 0 and 5), the
probe (levels 0 and 5: the Arc join's refusals still 26), the scan at
level 0, its second and third sets at level 5, the bench of sec 82, the
bench of sec 89 at levels 0 and 5, the probe with every shape turned;
no input changed. FreeCAD's Python tests pass (31 modules).

**What it costs.** The library before and now by turns, level 5. Every
face of the probe's first set at 0.5 and 1 either way, the Arc join,
three times each: 49.54, 52.03 and 48.89 s before, 49.22, 49.84 and
49.23 now, the same 872 made and 24 refused. The tube's nine runs at
1.05, 1.2 and 1.5, three times each: refused in 0.02 to 2.64 s before
(the top at 1.2 the longest, 2.63 to 2.64), made in 0.32 to 0.46 now.
The corpus, its refusals timed, twice each by turns with another
session's tests running beside: level 5 (198 refusals) 255.0 and 250.0
s before, 253.2 and 296.7 now -- the second run slower by a third on
every one of its last, longest lines against the first run of the same
library; level 4 (200) 362.3 and 249.7 before, 347.8 and 253.3 now. The
same results in all.

**What is left.** Of the probe's 26 Arc refusals: the chamfered boxes
16, rightly; the tube 6, every face at 1 inward exactly (the fillets'
offsets circles); and the four single runs of sec 104. One random
point of 20000 read outside the top's result at 1.5 where the boolean
wall has it inside -- (5.8447, -6.8010, 11.8800), a box of 0.02 round
it all material and the same point inside in turned copies: the point
classifier's, not the result's -- traced and fixed after this section
(`2fa004b0b5`; boolean/README.md, "A line that crosses a face nearer its
border than the facets' sag").

## A fillet offset inward by exactly its radius (`f1d5ff86ab`, level 5, 2026-11-24, sec 106)

![the tube's outer wall, bottom and outer fillet removed 1 inward](models/pictures/tube_fillet_at_radius.png)

The tube of sec 78, its two top edges filleted 1, any face removed 1
inward: refused, six runs of the probe (sec 105, what is left). And not
at 1 alone: the outer wall is made at 0.99999 and at 1.002 and refused
between, the top from 0.9999.

**The cause, traced.** `BRepOffset::Surface` offsets a torus by its minor
radius: within 1e-7 of nothing left it gives no surface and the status
`BRepOffset_Degenerated`, and `BuildOffsetByArc` keeps no offset face
for the fillet -- there is none, its offset is the circle at radius 9
(or 7) and height 11. The faces either side of the fillet meet on that
circle. Each makes the image of its own edge with the fillet
(`BRepOffset_Offset`), the same circle twice, and a tangent edge's image
is shared only between the two faces of that edge (`ShapeTgt` in
`MakeOffsetFaces`): nothing joined the wall's circle to the top's, the
shell stayed open along it, and every attempt after that was refused.

**The fix.** In `MakeOffsetFaces`, from fix level 5: a torus or cylinder
face whose offset is degenerated, with two long edges (no seam, not
degenerated), has them for twins, and the image made for one is bound
for the other too, with its vertices. Only where the two run alike: the
same range, and at five parameters the same point once moved by the
offset along the face's normal.

**What it makes.** At the tube, 1 inward: the outer wall 836.2104, the
inner wall 1009.1555, the bottom 1285.3284, either fillet 1385.8594 --
the fillet removed, the cavity under it does not reach it (the material
under the fillet is within 1 of the wall and the top) and is a void, as
it is at 0.999 already. The walls against `probe/tube_exact.py` (the
part less the cavity revolved from its profile), the bottom and the
fillets against the part less the ring between radius 7 and 9 from 0 or
1 up to 11: the same volume to four decimals, the same shells, and none
of 20000 random points on another side. With the Intersection join the
bottom is 1285.3284 too (`tube_fillet_f3_in1_join_as_arc`, a refusal
case before).

The scan (13440 runs) refuses 255 for 272: these five, and twelve the
same way on fillets of 1.5 at 1.5 -- the boss with both its edges
filleted, nine of its ten faces, and the filleted cone, three of four.
Each is valid and read right by 4000 points of the probe; those that
are two solids (the boss' f1, f3, f5, the cone's f1) are two solids at
1.49 and 1.51 as well, the volumes in line.

**The top is refused still, and rightly.** The tubes round its two
edges, 2 apart, are 1 in radius: at 1 they touch along the circle at
radius 8 on the top itself, and the void under them would meet the
outside along a line. `tube_fillet_top_in1_rims_touch_refused`.

**The cases** (19): `tube_fillet_{outer_wall,inner_wall,bottom}_in1_at_fillet_radius`,
`tube_fillet_{outer,inner}_fillet_in1_sealed`,
`cone_fillet_f{3,4}_in1.5_at_fillet_radius`,
`boss_fillet_both_f{4,10}_in1.5_at_fillet_radius`, each with its
`_refused_level4`; the top's refusal. On the libraries before the fix
all six faces of the tube are refused at 1 at level 5.

**The cost**, old and new by turns: the thickness bench of the probe
shapes 48.94, 49.18, 49.23 s before and 49.67, 49.44, 48.55 s now (877
made for 872); the corpus at level 5 449.2, 516.5 s before and 454.4,
536.1 s now, at level 4 504.5, 426.9 s and 484.2, 439.6 s, on a box
that was not quiet. Nothing beyond the noise of the turns.

**Validation** (against `2fa004b0b5`, on Linux): thickness PASS=1083
(1064 + 19) at levels 0, 4 and 5 (level 3 frozen not run with the
new cases; 1064 there in the gate but the one case below); boolean 112, draft 105, the fillet
suite PASS=962 XFAIL=1, every other case line the same but the one
refusal case that is an answer now; the corpus at levels 0, 4 and 5 and
the sweep at 0 and 5 line for line as before; the probe at level 0 the
same, at level 5 the tube's Arc runs 22 right and 1 refused for 17 and
6, turned the same, no input changed; the NURBS bench the same.
FreeCAD's Python suite 4388 OK in 31 modules. Not run: macOS.

**What is left.** Of the probe's 21 Arc refusals: the chamfered boxes
16, rightly; the tube's top at 1, rightly; and the four single runs of
sec 104. Either side of a fillet's radius, where its offset is a hair
of a torus or the step past it a hair high, the refusals were not gone
into: before the fix the tube's outer wall was refused at 0.9999999 and
at 1.0005 as at 1, and made at 0.99999 and 1.002; after it 0.999, 1 and
1.002 were run, and made.

## Two walls nearer than twice the thickness: the floor (`c5ff5854d8`, level 5, 2026-11-24, sec 107)

![the cup's floor removed 0.9, 0.95 and 1 inward](models/pictures/cup_floor_in1.png)

Sec 93 left the cup's floor (face 5) unsolved: removed 0.95 inward or
more it is refused, where the bottom is made. It is the one refusal of
sec 106's list that is no touching shape.

**The right answer** first, by booleans (`probe/cup_exact.py`): the part
less the cavity revolved from its profile -- deeper than the thickness
from the bottom and the outer side, and either under the floor's plane,
where the inner side's wall ends cut off flush, or deeper than the
thickness from the inner side and the top. It is the kernel's answer at
0.5 and 0.9 to four decimals and by 20000 random points, so it is the
convention the kernel has; and it gives 2380.6611 at 0.95 (the wall
keeps a void above the pocket), 2423.2202 at 1, 2639.6807 at 1.5.

**The cause, traced.** From the floor's plane up the two offsets of the
wall meet nowhere at 1 (11.521 and 11.406 in radius on the plane, 13.813
and 13.763 at the top's offset), so intersecting every pair of offset
faces (sec 93) cuts nothing. The pocket under the floor is bounded by
the outer side's offset, and its roof beside the floor is the floor's
plane from the floor's edge (10.5) out to that offset (11.406): the end
of the inner side's wall, cut off flush. A removed face is intersected
with the offsets of its neighbours only (`ContextIntByArc`), so the
plane was never cut by the outer side's offset: the rim on it ran to
the inner side's own offset, 11.521, inside the outer wall, and the
inner offset, the ring under the top and the whole of the outer offset
stood as a slit up the wall -- 2494.6529, valid, through a wall, refused
(sec 92).

**The fix.** From fix level 5, with the Arc join, where every pair of
offset faces is intersected (`Intersection3D`):

- a removed face is intersected with the offset of every face that is
  no neighbour of it, its surface carried on
  (`BRepOffset_Inter3d::ContextInter`). The section is kept where it
  lies within the wall of a neighbour of the removed face (five points
  nearer to that face than the thickness): there it cuts that wall's
  end off. Elsewhere it lies in the void and is left out -- at 0.9 the
  outer side's offset crosses the plane at 11.508, beyond the inner
  side's at 11.419 (by the cones' angles), and the answer is as it was;
- with one kept, a section of the removed face with a neighbour's
  offset that lies within the wall of that face further off is left out
  of the removed face's loops. The neighbour's offset then hangs and
  goes, as a piece with a free edge does.

And `HasVertexInAWall` (sec 93): a vertex on a removed face's surface is
in no wall of a face beside that removed face -- such a wall ends
there. The new rim's outer circle is 0.887 from the inner side at 1 and
was named by it.

Tried first and not enough: the plane cut by the outer offset alone.
The loops then pair three circles about one centre by how they nest --
the ring between the two offsets and the floor's own disc -- and the
whole offset came apart (the rims alone left, refused).

**What it makes.** The floor against `probe/cup_exact.py`, 20000 points
a run: 0.5, 0.9 and 0.94 as before; 0.95 and 0.96 (two shells), 0.98,
1, 1.05, 1.1 and 1.9 made now, each the exact volume to four decimals
with no point on another side. Refused still: 1.2 and 1.5 (2513.7533
and 2639.6807), before this is reached -- with the caller's
Intersection 1.5 is made, of the exact volume; not traced, as the
bottom at 1.2 in sec 93.

The probe reads the run at 1 by distance and names 8 of 6000 points,
all just under the floor's plane beside the inner side: nearer than the
thickness to that side, and in the pocket, its wall ending flush on the
plane. It names 4 and 6 of 6000 the same way at 0.5 and 0.9, before and
after: the convention at a sharp edge of the removed face, not this
change.

**The three runs at 1 alone** (sec 104, what is left) were gone into
too, and are rightly refused -- the shape there is two pieces or a
piece and a void that touch along a circle. The gap between the
result's two shells either side of 1: the cylinder with its top
chamfered 2, the chamfer removed, 0.00283 at 0.999 and 0.00141 at
1.001; the shaft's shoulder 0.00200 and 0.06325; the countersink one
shell below 1 and 0.00141 at 1.001, 0.00707 at 1.005. All in line to
nothing at 1.

**The cases**: `revolve_cup_f5_in0.95_bop_clean`, `_in1_`, `_in1.1_`
(the exact volume and BOP's check); gone, being answers now,
`revolve_cup_f5_in1_offset_on_the_wrong_side_refused` and
`revolve_cup_f5_in0.95_vertex_in_a_wall_refused`. On the libraries
before the fix the three are refused at level 5.

**The cost**, old and new by turns: the thickness bench of the probe
shapes 49.31, 48.69, 48.27 s before and 48.49, 48.35, 48.56 s now; the
cup, every face from 0.5 to 1.5 inward in steps of 0.05 (105 runs),
1.77, 1.78, 1.79 s and 1.84, 1.76, 1.82 s (89 made for 85); the corpus
at level 5 452.5, 448.2 s and 449.3, 449.8 s, at level 4 420.8, 413.3 s
and 413.9, 415.3 s. Nothing to measure.

**Validation** (against `f1d5ff86ab`, on Linux): thickness PASS=1084
(1083, less the two refusals, and these 3) at levels 0, 3 frozen, 4 and
5; boolean 112, draft 105, the fillet suite PASS=962 XFAIL=1, every
other case line the same; the corpus at levels 0, 4 and 5 and the sweep
at 0 and 5 line for line as before; the probe at level 0 the same, at
level 5 the cup's floor at 1 from refused to made and nothing else,
turned the same, no input changed; of the scans at level 5 the cup's
floor at 0.95, 1, 1.05 and 1.1 from refused to made (44 refused for 48
of 11700) and nothing else; the NURBS bench the same. FreeCAD's Python
suite 4388 OK in 31 modules. Not run: macOS.

**What is left.** Of the probe's 20 Arc refusals: the chamfered boxes
16, the tube's top at 1 and the three runs above, all rightly. The
cup's floor and bottom from 1.2 inward (sec 108).

## A part thinner than twice the thickness stays solid (`8667c6b468`, level 5, 2026-11-24, sec 108)

Sec 107 left the cup's floor refused from 1.2 inward, and sec 93 its
bottom: "before either test is asked".

**The cause, traced.** Both are refused both ways of the loops and come
to the last attempt, every pair of faces intersected (sec 80, sec 98).
That attempt makes them, and right: 2513.7533 for the floor at 1.2 and
2639.6807 at 1.5, 2527.0493 for the bottom at 1.2, the volumes of the
walls made by booleans. It then weighs its answer -- no more than half
the thickness times its area (sec 80: a wall between a surface and its
offset) -- and throws it away. The bound is that of a part hollowed all
over. Where the part is thinner than twice the thickness the walls of
its two sides fill it, and it stays solid, up to twice a wall thick: the
cup's wall is 1.9, and at 1.2 the cup is whole but for the pocket in its
bottom, 2513.7533 of 2824.2918.

**The fix.** From fix level 5 the answer of that attempt may weigh the
thickness times its area. What is through a wall, on the wrong side of
an offset or holds its shape is refused after it as before (secs 86, 92,
93).

**What it makes.** Of the scans at level 5 sixteen runs, refused to
made, and nothing else: the cup's bottom and its floor from 1.15 to 1.5
inward in steps of 0.05. Each against the wall made by booleans
(`probe/cup_exact.py` for the floor, `probe/cup_bottom_exact.py`, new,
for the bottom -- the same as the kernel at 0.5 and 0.9, where nothing
changed): the same volume to four decimals and no point of 10000 or
20000 on another side. The same again at 1.7, 1.9 and, the floor, 1.95.
Every face of the cup from 0.5 to 1.5 inward in steps of 0.05 is made
now, 105 runs of 105.

**The cases** (level 5, the exact volume and BOP's check):
`revolve_cup_f5_in1.2_bop_clean`, `_in1.5_`, `revolve_cup_f1_in1.2_bop_clean`,
`_in1.5_`.

**The cost**, old and new by turns: the thickness bench of the probe
shapes 47.85, 48.61, 47.79 s before and 47.38, 48.19, 47.51 s now; the
cup's 105 runs 1.74, 1.74, 1.75 s and 1.54, 1.54, 1.55 s; the corpus at
level 5 442.1, 441.2 s and 441.1, 441.7 s, at level 4 414.7, 417.2 s
and 415.7, 413.0 s. Nothing to measure, the cup the quicker for being
made.

**Validation** (against `c5ff5854d8`, on Linux): thickness PASS=1088
(1084 + 4) at levels 0, 3 frozen, 4 and 5; boolean 112, draft 105, the
fillet suite PASS=962 XFAIL=1, every other case line the same; the
corpus at levels 0, 4 and 5, the sweep at 0 and 5, the probe at levels 0
and 5 and turned, the NURBS bench all line for line as before; of the
scans at level 5 the sixteen runs above (28 refused for 44 of 11700)
and nothing else. FreeCAD's Python suite 4388 OK in 31 modules. Not
run: macOS.

**What is left.** The probe's 20 Arc refusals, all rightly (sec 107).

## A shape frozen as a document's value is; slivers at a fillet's radius (`3976decf4c`, `eb83ca026f`, `fc3d21a682`, 2026-11-25, sec 109)

**Where it was met.** A scan of the filleted probe shapes, every face,
a hair either side of the fillets' radius. The hexagon with its top
edges filleted 1.5 (`hex_top`), a side removed 1.4998 or 1.49995
inward: an invalid solid -- the right shell, 28 faces, and six closed
shells of two faces round one edge, 0.0004 across, of no volume, at the
top corners, where the fillets' offsets are tubes of the hair.

And a fillet of it removed exactly 1.5 inward: refused, and a vertex of
the shape given moved 1.5 down with a tolerance of 1.5. A loop's wire
(`BRepLib_MakeWire`, from `BRepAlgo_Loop`) merged it with an offset
vertex it found within the other's tolerance. The shape was broken for
the next operation on it: a scan that reused it went on refusing every
face and stopped without a word a few runs later. On the libraries of
sec 105 and since, at fix level 5 only.

**What that showed.** FreeCAD freezes a shape stored in a document
(Part's ImmutableShapeValues, on with this fork; the TKBRep Immutable
flag): what would change it changes a copy, and the hexagon frozen came
through untouched. The suites build their shapes in Python and never
store them, so they ran unfrozen -- THICK_FREEZE=1 turns the preference
on, and freezes nothing the suite makes. Run with every input frozen
in place (`../frozen_run.py`: a Part::Feature takes each shape before
its thickness, fillet, chamfer or boolean), the libraries as
pushed (`3426496ae7`) failed 24 of 1088 thickness cases at level 5,
where they pass unfrozen: the lune ball (18 -- its spheres, one or both,
and its flat with the Intersection join, refused but for one flat
inward, 88.5482 for 89.0272), the rounded box's corners (4), the box
with every edge filleted (2). The boolean, draft and fillet suites ran
frozen as they run unfrozen. A document's user got the refusals; the
gates measured the answers.

**The causes, traced.** Three, each a change refused on a frozen shape
(`TopoDS_LockedShape`), the thickness refused with it:

- `BRep_Builder`: the check of a change to a frozen shape compared the
  tolerance an edge holds, raw, with the one asked for. Under 1e-7 it
  is reported as 1e-7 by `BRep_Tool`, so a caller handing back what it
  was told was refused. The sphere turned off its pole (sec 78) gave
  each edge of its face a pcurve on the turned sphere with that
  tolerance: the boxes with a corner ball. The held tolerance is read
  as reported (`3976decf4c`, TKBRep, every level).
- `BRepLib::BuildCurve3d` brings an edge's pcurves to one range before
  it builds the edge a 3d curve, and a degenerated edge gets none: a
  sphere's pole, the lune ball's one sphere removed. A frozen
  degenerated edge is left as it is (`eb83ca026f`, TKTopAlgo, every
  level).
- `MakeThickSolidOfSplit` (level 5) merges a sphere's pieces with
  `ShapeUpgrade_UnifySameDomain`, which writes on the edges it is given:
  the lune ball's two spheres. A frozen shape is merged as a copy, the
  copy's history before the merge's (`fc3d21a682`).

And the slivers: `MakeSolid` drops a closed shell smaller than a
thousandth of the thickness, or within its vertices' tolerance, where
another stays (`fc3d21a682`, level 5). The hexagon's side at 1.4998 is
the one shell, 1119.8150, as at 1.49 (1113.8843) and 1.499; every face
of the hexagon at 1.49, 1.4998 and 1.49995 is one valid shell, read
right by 4000 points of the probe, or refused. The corner keeps an edge
ending about 1.5 hairs from its vertex (0.0003 at 1.4998, 0.00008 at
1.49995; none at 1.499), under the vertex's tolerance.

**The cases** (level 5): `frozen_luneball_spheres_out`,
`frozen_luneball_sphere1_out`, `frozen_box_all12_f6_in0.5`, their
shapes frozen in place (`../freeze.py` `frozen_in_place`: a copy frozen,
as `frozen_copy` makes, hid all three), and
`hex_top_side_in1.4998_no_slivers`. All four fail on the libraries
before.

**The gate** runs the thickness suite at level 5, the boolean, draft
and fillet suites a second time with every input frozen (`thick5fz`,
`boolfz`, `draftfz`, `filletfz`), and compares each with its plain run. The
thickness suite at level 5 frozen, from the OCCT source root:

    SUITE=tests/fork/thickness/run_tests.py THICK_FIX_LEVEL=5 THICK_FREEZE=1 \
      FreeCADCmd tests/fork/frozen_run.py

and likewise `FILLET_FREEZE=1` for the fillet suite, `DRAFT_FREEZE=1` for
the draft suite, nothing more for the boolean suite.

**Validation** (against `3426496ae7`, on Linux): thickness PASS=1092
(1088 + 4) at levels 0, 3 frozen, 4 and 5, and at level 5 with every
input frozen; boolean 114, draft 105, the fillet suite PASS=962 XFAIL=1,
each the same frozen; every other case line the same; the corpus at
levels 0, 4 and 5, the sweep at 0 and 5, the probe at 0 and 5 and
turned, the scans and the NURBS bench line for line as before. Frozen
and plain differ in one line: `issue613_blend_f2_in1` 6761.4042 for
6761.4043. FreeCAD's Python suite 4388 OK in 31 modules. Not run:
macOS.

**The cost**, old and new by turns: the thickness bench of the probe
shapes 48.94, 49.03, 49.66 s before and 48.84, 49.14, 51.26 s now; the
cup's 105 runs 1.71, 1.70, 1.73 s and 1.70, 1.70, 1.70 s; the corpus at
level 5 455.3, 443.0 s and 470.6, 441.6 s, at level 4 415.9, 414.9 s and
419.2, 415.1 s. Nothing to measure; the changes run on frozen shapes
and on closed shells.

**What is left.** The hexagon's fillet removed 1.5 inward changes the
shape given, unfrozen, and four runs are refused frozen: sec 110. And
from a fillet's radius up to at least a thousandth above it most faces
of the filleted shapes are refused; not gone into.

## The shape given frozen while the thick solid is made (`eb943cf260`, `6a5642778f`, level 5, 2026-11-25, sec 110)

Sec 109 left two things, one behind the other.

**A vertex the loops widen, frozen.** Where an offset edge takes a
vertex of another in its place (`BRepOffset_MakeLoops::Build`,
`BuildFaces`), the vertex it takes is widened to the other's tolerance
and takes its parameters. When that vertex is one of the shape given
and the shape is frozen, the widening throws and the thickness is
refused. Four runs, refused frozen and made unfrozen: the cylinder with
both ends chamfered 2 (`cyl_chamfer_both`), either chamfer removed 1.5
inward, 1602.8449 with a sealed void beside the wall; and #613's
corpus `chg10` and `t001`, face 2 at 1 inward. Now a frozen vertex has
a thawed copy widened in its place (`BRepLib_ThawedVertex`), and the
copies are put in the shells once they are made (`BRepLib_PutThawed`,
as `ChFi3d_Builder` does for the fillets):
`eb943cf260`, every level, frozen shapes only. The copies are kept in a
list behind a free function (`BRepOffset_MakeLoops_ThawedVertices`):
no class changes its layout.

**The shape given changed.** The hexagon with its top edges filleted
1.5, a fillet removed 1.5 inward: refused, and a vertex of the hexagon
moved 1.5 down with a tolerance of 1.5 (sec 109). From fix level 5
`MakeThickSolid` freezes every sub-shape of the shape given not frozen
already and thaws them after (`6a5642778f`): what would change one
changes a copy, the shape given is as it was, and an unfrozen shape is
made by the frozen path a document's takes. Tried in sec 109 before the
fix above, it cost the four runs; with it, nothing.

**The cases** (level 5): `hex_top_fillet_in1.5_input_kept` (refused,
the hexagon as it was), `frozen_cyl_chamfer_both_f2_in1.5` and `_f3_`
(the shape frozen in place, 1602.8449, two shells). All three fail on
the libraries before.

**Validation** (against `4b608e389d`, on Linux): thickness PASS=1095
(1092 + 3) at levels 0, 3 frozen, 4 and 5, and at level 5 with every
input frozen; boolean 114, draft 105, the fillet suite PASS=962
XFAIL=1, each the same frozen; every other case line the same; the
corpus at levels 0, 4 and 5, the sweep at 0 and 5, the probe at 0 and 5
and turned, the scans and the NURBS bench line for line as before.
FreeCAD's Python suite 4388 OK in 31 modules. Not run: macOS.

**The cost**, old and new by turns: the thickness bench of the probe
shapes 47.86, 48.18, 47.66 s before and 48.36, 47.12, 47.82 s now; the
cup's 105 runs 1.59, 1.58, 1.59 s and 1.60, 1.60, 1.61 s; the corpus at
level 5 440.7, 442.9 s and 447.0, 450.2 s, slower in both turns by 6 to
7 s (1.5%); at level 4, where nothing changed, 425.1 and 483.2 s
before, 575.0 and 507.7 s now -- turns that far apart cannot tell 1.5%
from the noise. Freezing the shape given walks its sub-shapes once to
freeze them and once to thaw them, a thick solid.

## A hair over a fillet's radius (`533b1c1163`, level 5, 2026-11-26, sec 111)

Sec 106 made a fillet offset by exactly its radius. Just over it the
thickness was refused: the tube with its top edges filleted 1
(`tube_fillet`), its outer wall, its outer fillet or its bottom removed
inward, from 1.0000001 to 1.001, and made again from 1.0013.

**The cause.** Past its radius a fillet's offset turns inside out and
is dropped (`BRepOffset_Reversed`), and the offsets of the faces beside
it meet each other. With the outer wall removed 1.0005 inward, the
offset of the top cuts the offset of the inner wall at z = 10.9995,
0.0005 below the edge at z = 11 where the fillet's offset had ended
that wall. The two vertices on the wall's seam are 0.0005 apart, and
`BRepAlgo_Loop` takes two vertices within 0.001 for one (`myTolConf`,
set in its constructor and by nothing else, upstream's too): the wall
was never cut back, the top's offset kept slivers, the shells did not
close and every attempt ended with nothing but the removed face's rim.

**The fix.** That distance smaller for every loop is no answer: at
1e-4 the suite's `dome_join_in_2` came out with a loose end 0.000656,
`dome_join_out_2` was refused and #474's coil lost its offset -- the
loops need it elsewhere. From fix level 5 `MakeThickSolid`, refused,
is made once more with the distance at 100 x `Precision::Confusion()`
(`BRepOffset_MakeLoops_TolConf`, a thread's value behind a free
function: no class changes its layout), and only where a face kept is
a cylinder, a torus or a sphere whose offset turns inside out by less
than 0.001. An attempt with an answer, valid or not, keeps it. Tried
for every refusal first, the corpus at level 5 took 1089 s for 882 s
and 665 s for 510 s, old and new by turns.

**What is made.** The outer wall and the bottom removed from 1.0001 to
1.001; the outer fillet removed, where the cavity is sealed as it is at
the radius itself (sec 104's answer: the skin and a void). The outer
wall at 1.0005 is 836.6068; the tube less its cavity revolved -- the
rectangle from R = 6 + t to 10 and z = t to 12 - t, less the disc of
radius t round the removed wall's edge at (10, 11) -- integrates to
836.6068 too (836.60683 for 836.60675). Six results, each held to 1500
random points that are inside where they are in the tube and within the
thickness of a face kept: none differs.

**What is left.** Within 1e-5 of the radius, refused still: see the
second follow-up below. (The inner wall removed was refused to 1.0013
for another cause: the first follow-up.)

**The cases** (level 5): `tube_fillet_f1_in1.0005_hair_over_radius`,
`_f3_in1.0005_`, `_f1_in1.0001_` and
`tube_fillet_f2_in1.0005_hair_over_radius_sealed`. All four fail on the
libraries before.

**Validation** (against sec 110's gate, on Linux): thickness PASS=1099
(1095 + 4) at levels 0, 3 frozen, 4 and 5, and at level 5 with every
input frozen; boolean 114, draft 105, the fillet suite PASS=962
XFAIL=1, each the same frozen; every other case line the same; the
corpus at levels 0, 4 and 5, the sweep at 0 and 5, the probe at 0 and 5
and turned, the scans and the NURBS bench as before. FreeCAD's Python
suite 4388 OK in 31 modules. Not run: macOS.

**The cost**, old and new by turns: the thickness bench of the probe
shapes 47.98, 48.16, 48.16 s before and 47.96, 47.20, 47.45 s now; the
cup's 105 runs 1.58, 1.58, 1.58 s and 1.60, 1.59, 1.55 s; the corpus at
level 5 449.6, 446.2 s and 447.3, 447.7 s; at level 4, where nothing
changed, 417.6, 414.6 s and 414.4, 416.3 s.

**The inner wall removed (`27246fdeae`, the follow-up).** Refused still
to 1.0013 and made from 1.0016. `BRepAlgo_Loop::CutEdge` has a second
fixed 0.001 of its own: a piece of a cut edge whose two ends are within
it in the face's (u, v) is dropped. The tube round the removed wall's
edge is cut that close to its end, the piece of its seam between the cut
and the end was dropped, and the tube's end circle was left a wire of
its own. That limit is the smaller of 0.001 and the loop's distance now,
so it moves only where `SetTolConf` lowered it, in the retry above; and
the retry's precondition reaches 0.002 over the radius for 0.001, the
(u, v) limit reaching further in space. Every face of the tube (1, 2,
3, 5, 6) is made from 1.0001 to 1.002 without a gap. The inner wall at
1.0005 is 1009.5920 and at 1.0013 1010.2901; the tube less its cavity
revolved integrates to 1009.59195 and 1010.29004 (1009.59201 and
1010.29010 made). Five results, each held to 1500 random points: none
differs.

The cases (level 5): `tube_fillet_f5_in1.0005_hair_over_radius` and
`tube_fillet_f5_in1.0013_hair_over_radius`, both refused on the
libraries before; `tube_fillet_f6_in1.0005_hair_over_radius_sealed`, a
guard -- the inner fillet removed was sealed so by the libraries before
too.

Validation (against the gate above, on Linux): thickness PASS=1102
(1099 + 3) at levels 0, 3 frozen, 4 and 5, and at level 5 with every
input frozen; boolean 114, draft 105, the fillet suite PASS=962
XFAIL=1, each the same frozen; every other case line the same; the
corpus at levels 0, 4 and 5, the sweep at 0 and 5, the probe at 0 and 5
and turned, the scans and the NURBS bench as before. FreeCAD's Python
suite 4388 OK in 31 modules. Not run: macOS.

The cost, old and new by turns: the thickness bench 48.13, 48.77,
47.80 s before and 48.33, 47.76, 48.01 s now; the cup's 105 runs 1.57,
1.59, 1.59 s and 1.62, 1.59, 1.58 s; the corpus at level 5 444.9,
447.2 s and 447.9, 448.5 s; at level 4 415.2, 418.6 s and 415.2,
417.3 s.

**Within 1e-5 of the radius (`d017e4459f`, the second follow-up).** The
retry's distance is 1e-5, and within 1e-5 of the radius the two vertices
it must tell apart are closer than that. Refused so, the attempt is made
a third time with the loops' distance at `Precision::Confusion()`; what
the first distance made stays as it was made. The tube's bottom and its
two fillets removed (faces 3, 2, 6) are made at 1e-5 and 1e-6 over the
radius: the bottom 1285.3405 and 1285.3296, on the line of 1285.3284 at
the radius and 1285.4491 at 1.0001; the fillets 1385.8714 and 1385.8606,
sealed. Six results, each held to 1500 random points: none differs.

Left: every face at 1e-7 over the radius, and the walls removed (faces
1 and 5) within 1e-5. Their cause is not found: every attempt ends with
the removed face's rim alone, at any distance of the loops, and
`BRepOffset_Inter2d`'s least tolerance of 1e-5 made smaller changed
nothing.

The cases (level 5): `tube_fillet_f3_in1.00001_hair_over_radius`,
`tube_fillet_f3_in1.000001_hair_over_radius` and
`tube_fillet_f2_in1.00001_hair_over_radius_sealed`. All three are
refused on the libraries before.

Validation (against the first follow-up's gate, on Linux): thickness
PASS=1105 (1102 + 3) at levels 0, 3 frozen, 4 and 5, and at level 5
with every input frozen; boolean 114, draft 105, the fillet suite
PASS=962 XFAIL=1, each the same frozen; every other case line the same;
the corpus at levels 0, 4 and 5, the sweep at 0 and 5, the probe at 0
and 5 and turned, the scans and the NURBS bench as before. FreeCAD's
Python suite 4388 OK in 31 modules. Not run: macOS.

The cost, old and new by turns, the box otherwise idle (a first run
beside another session's tests scattered by 10 s and is not counted):
the thickness bench 48.14, 47.83, 48.44, 47.93, 47.90 s before and
48.02, 47.21, 48.34, 47.87, 47.90 s now; the cup's 105 runs 1.68, 1.68,
1.71 s and 1.69, 1.68, 1.71 s; the corpus at level 5 448.0, 444.9 s and
446.9, 446.4 s; at level 4 415.3, 415.5 s and 417.0, 414.4 s.

## Tubes that are apart are not tubes that touch (`ac48b359aa`, level 5, 2026-11-26, sec 112)

The scan's list of volumes out of line has the tube's flat top between
its fillets, 2 wide, removed outward (`tube_fillet`, face 4): 1605.3510
at 0.95, 1499.2407 at 1, 1798.1287 at 1.05. At 1 the tubes round the
top's two edges touch, and the answer is the one without tubes (sec
100, sec 104). But it was that answer from 0.9999 on, where level 4
has the one with the tubes: 1499.0837 for 1701.4929 at 0.9999,
1499.2250 for 1701.6673 at 0.99999.

**The cause.** From fix level 5 two tubes of one removed face that pass
through each other or just touch are refused (sec 78), and the thick
solid is made another way. They were taken for touching where a point
of one's edge on the face is nearer than the thickness and a thousandth
of it to the other's edge. At 0.9999 the two tubes are 0.0002 apart,
each ends on the face, and nothing is wrong with the answer.

**The fix.** From level 5 the margin is ten times the tolerance.
Below it nothing is refused and the margin, which finds the pairs to
cut by each other in the last attempt, is as it was.

**What is made.** 1701.4929, 1701.6673 and 1701.6848 at 0.9999,
0.99999 and 0.999999, on the line of 1699.7484 at 0.999 and 1700.7175
at 0.9995 and the same as level 4's.

**What is left.** At 1 exactly, and to 1.0001, the answer without
tubes still (1499.2407 to 1499.3977); with the tubes it is from 1.0005
(1702.6550, sealed). At 1 there is no sound solid with the tubes: they
meet on the removed face along a circle, the closed offset touches the
part's skin there, and the wall is of no thickness along it (tried:
the two tubes' ends made one edge and the offset closed, valid, and
through itself by `IsSoundSolid`). At 1.0001 the last attempt cuts each
tube by the other and the solid is not sound; not looked into.

**The cases** (level 5): `tube_fillet_f4_out0.9999_tubes_apart` and
`tube_fillet_f4_out0.99999_tubes_apart`; the first allows the loose
ends its two rims are, 0.0002 apart. Both have the volume without
tubes on the libraries before.

**Validation** (against sec 111's last gate, on Linux): thickness
PASS=1107 (1105 + 2) at levels 0, 3 frozen, 4 and 5, and at level 5
with every input frozen, every other case line the same (the gate ran
before the first case allowed its loose ends, PASS=1106 and that case
failing by them; the suites again after it, on the build merged with
the other sessions' work);
boolean 114, draft 105, the fillet suite PASS=962 XFAIL=1, each
the same frozen; the corpus at levels 0, 4 and 5, the sweep at 0 and 5,
the probe at 0 and 5 and turned, the scans and the NURBS bench as
before, no line differing. FreeCAD's Python suite 4388 OK in 31
modules. Not run: macOS.

**The cost**, old and new by turns: the thickness bench 48.12, 48.12,
48.24 s before and 48.21, 47.71, 48.22 s now; the cup's 105 runs 1.58,
1.61, 1.58 s and 1.60, 1.61, 1.59 s; the corpus at level 5 448.7,
447.8 s and 446.0, 450.3 s, the box otherwise idle.
Level 4, where nothing changed, was timed beside another session's
tests and is not given.

## A walked section between a cylinder tube and a corner tube (`8105130994`, level 5, 2026-11-26, sec 113)

The scan had two invalid results, both on the box with its upright and
top edges rounded (`box_round`): a top fillet, face 15 or 18, removed
outward by the scan's `17 * 0.05`, which is 0.8500000000000001. At
0.85 both are valid with the same volumes, and it is so at every fix
level.

**The cause.** The tube round the fillet's straight edge is a cylinder
and the tube round its end, at the box's corner, is a B-spline
surface; they are tangent where they meet at the shared vertex. The
intersection's walk ended 9.5e-6 beside that vertex, and the curve
fitted to the walked points, its end then snapped to the vertex, lay
5.7e-5 off the two tubes there. It crossed the end of the cylinder
tube, and that face's wire crossed itself.

**The fix.** From level 5 a walked line whose fitted curve strays
from the tubes near a snapped end is fitted again from the plain
walk (sec 95). That was done where both tubes are a cylinder or a
torus; it is now done where either is. The curve fitted again lies
3.3e-8 off the tubes. Two B-spline tubes are left out as before.

**What is made.** 1825.6254 (face 15) and 1805.6246 (face 18), valid,
the volumes the invalid results had and those at 0.85.

**The cases** (level 5): `box_round_f15_out17x0.05_walked_section` and
`box_round_f18_out17x0.05_walked_section`. Both are invalid on the
libraries before.

**Validation** (against sec 112's gate, on Linux): thickness PASS=1109
(1107 + 2) at levels 0, 3 frozen, 4 and 5, and at level 5 with every
input frozen, every other case line the same; boolean 114, draft 105,
the fillet suite PASS=962 XFAIL=1, each the same frozen; the corpus at
levels 0, 4 and 5, the sweep at 0 and 5, the probe at 0 and 5 and
turned and the NURBS bench as before, no line differing; the scan at
level 5 has the two runs made and nothing else differing (made 13185,
refused 255, invalid none; islands 43 for 45), the scan at level 0 as
before. FreeCAD's Python suite 4388 OK in 31 modules. Not run: macOS.

**The cost**, old and new by turns, the box otherwise idle: the
thickness bench 48.25, 47.83, 48.15 s before and 48.49, 48.39, 48.40 s
now; the cup's 105 runs 1.58, 1.60, 1.55 s and 1.59, 1.56, 1.60 s; the
corpus at level 5 445.6, 450.6 s and 446.2, 444.6 s, at level 4 415.4,
414.5 s and 413.6, 416.4 s. The bench is slower by 0.2 to 0.6 s in
each turn, about half a percent.

## A sphere of a far corner rising past the removed face (`1f91d49e20`, level 5, 2026-11-27, sec 114)

The scan's one invalid result left: the box chamfered 1 down and 3
across (`chamfer_1x3`), its top, face 8, removed outward by
`21 * 0.05`. A scan in finer steps had the result invalid from 1.028
to 1.05 and refused from 1.054. The exact wall, made by booleans (the
offset of the whole shape, cut off below the top's plane, less the
shape), is valid all the way, with 43 faces up to 1.027 and 47 from
1.028.

**The cause.** The chamfers' lower corners are 1 below the top. Past
1.027 the sphere round such a corner rises above the top's plane,
where the tube between two chamfers ends on it. A removed face was
intersected with its neighbours' offsets and with the tubes that end
on it, not with a tube or sphere round a neighbour's far edge or
vertex: the tube's face kept the whole of its end, an arc, and the
whole of its section with the plane, an ellipse, and the two cross
twice. Two more things were in the way once the sphere was cut: of
the two crossings one lay 5e-7 in parameter from the arc's end, and
was dropped by the rule that a crossing at an end takes the others
with it (1.04); at 1.03 the 2D intersection missed one, and the
fallback by extrema skipped a touch closer than 1e-7.

**The fix.** From level 5 a thick solid made with the Arc join that
is not valid is asked once more, with (a) each removed face's surface
intersected with the tubes and spheres round its neighbours' edges
and vertices that are not on it, a section kept where five points of
it lie at the thickness from the shape, and (b) in the intersection
of two edges on a face, a crossing within 10 x confusion of an end
in 3D taken as at that end, and the touch at the other end allowed
in the fallback. Not valid so too, the first answer is made again as
it was. The validity is looked at only where a far edge or vertex is
within the thickness of a removed face's surface, the only place a
far tube or sphere can reach it.

Both parts stay inside the retry for a reason the first gate showed.
With (a) on in every run #613's cylinder under a cone 1.5 deg off it,
removed 1 outward, was refused: the cylinder carried on runs within
the cone's wall to a tube 30 above the removed face, and its section
there is no border of the rim. With (b) on in every run about 20
valid scan results moved in the seventh digit of the volume, no
nearer to the exact wall than before.

**What is made.** Equal to the exact wall in volume to four decimals
and in the count of faces, 47, from 1.028 to 1.05: 1883.7287 at 1.03,
1902.4221 at 1.04, 1921.1213 at 1.05.

**Left.** From 1.054 it is refused as before: there the tubes round
the upright and chamfer edges cross the top's plane too and the
chamfers' offsets lie wholly above it; the exact wall has 39 and then
35 faces.

**The cases** (level 5): `chamfer_1x3_f8_out1.03_sphere_past_the_cap`,
`..._out1.04_...` and `..._out21x0.05_...`. All three are invalid on
the libraries before.

**Validation** (against sec 113's gate, on Linux): thickness PASS=1112
(1109 + 3) at levels 0, 3 frozen, 4 and 5, and at level 5 with every
input frozen, every other case line the same; boolean 114, draft 105,
the fillet suite PASS=962 XFAIL=1, each the same frozen; the corpus at
levels 0, 4 and 5, the sweep at 0 and 5, the probe at 0 and 5 and
turned and the NURBS bench as before, no line differing; the scan at
level 5 has the one run made and nothing else differing, the scan at
level 0 as before. FreeCAD's Python suite 4388 OK in 31 modules. Not
run: macOS.

**The cost**, old and new by turns, the box otherwise idle. With the
validity looked at after every thick solid made at level 5 the
thickness bench took 50.28, 50.72, 50.41 s for 48.06, 47.75, 48.78 s
before, about 5 percent more; that is why it is looked at only where a
far edge is within reach. So: the bench 48.30, 47.60, 48.46 s before
and 49.03, 48.16, 48.12 s now; the cup's 105 runs 1.62, 1.60, 1.62 s
and 1.61, 1.60, 1.60 s; the corpus at level 5 448.8, 446.5 s and
448.4, 447.9 s, at level 4 418.5, 414.2 s and
415.2, 415.9 s.

## Scraps of a tube on the shell of a hollow (`366971678f`, level 5, 2026-11-27, sec 115)

The scan refused the stadium with its top edge filleted 1.5
(`stadium`), a straight fillet, face 3 or 10, removed 1.15 inward,
between results at 1.1 and at 1.2. In finer steps: made to 1.146 with
32 faces, refused from 1.148 to 1.155, made from 1.1555 with 23.

**What happens there.** The fillet is tangent to both its
neighbours, so the wall beside it ends in the tubes round its two
long edges. The middle of the fillet is 1.14805 from either edge:
past that the two tubes cover the whole fillet, the walls close over
it, and the answer is the part hollow with no way in, the removed
face left whole (sec 104). That answer is put together with every
pair of faces intersected.

**The cause.** A shell is cleared of the faces that hang on it by an
edge no other face has, but only as long as it keeps a piece of a
removed face, its rim; otherwise it is left as it came. The hollow's
shell has no such piece. From 1.148 to 1.155 the tubes cover the
fillet by less than 0.02, the lines they cut in it reach the tube
round the fillet's end, and three scraps of that tube stayed on the
closed shell of the hollow, which was then refused. From 1.1555 the
scraps are apart from the shell and it was made.

**The fix.** From level 5 a shell that had no piece of a removed
face to begin with is cleared of its hanging faces too, as long as
any face is left.

**What it changes**, all of it in the scan at level 5: 94 runs. 81
refused are made: 16 of the stadium (the two straight fillets at
1.15 inward, and the end fillets at 1.2 to 1.5 either way), 61 of the
box with all twelve edges filleted (`box_all12`), 4 of `enclosure`.
13 runs that were made changed their volume: 6 of the box with one or
two top edges filleted, a fillet removed 1.45 or 1.5 inward (2684.0368
is 2682.3697 and so on), and 7 of `box_all12`. Every one of the 94 is
valid, of two closed shells, and read by the probe's random points
(in the wall where nearer than the thickness to a face that stays)
has no point wrong. The 13 by what they were before:

- `box_all12`, a corner removed 1.35 inward (three runs) or outward
  (one): the shell that should be the part's skin was not the part,
  0.1523 short of it inward and 0.0153 over outward. It is the part
  now. The four other corners at 1.35 inward are as they were, with
  that dent, and seven outward.
- `box_all12`, a corner removed 1.25, 1.45 and 1.5 inward: one corner
  of the eight was made and the others refused; all eight are made
  and equal now, the one's hollow larger by 0.0255 at 1.25.
- the top fillets at 1.45 and 1.5: the hollow is larger by 1.09 at 1.5
  (3214.0903 for 3213.0000). Two of these runs had a point wrong
  before -- 1.531 from the faces that stay and read as wall -- and
  they were among the scan's volumes out of line, which are 9 for 12.

In several of these the removed face, left whole, comes in two to
four pieces (the skin of `box_all12` 28 or 30 faces for the part's
26): the lines the tubes cut in it stay. `tube_fillet`'s inner fillet
1 inward with the Intersection join, refused, is the Arc join's
answer now, 1385.8594.

**Left.** At 1.1481, a hair past where the walls close, the stadium
is made valid and right by points with 26 faces, an edge of it
ending 0.000108 past its vertex; no other of the runs has a loose
end, the widest tolerance in them 6e-5.

**The cases** (level 5): `stadium_f3_in1.15_...`,
`stadium_f10_in23x0.05_...` and `stadium_f3_in1.154_walls_closed_over_the_fillet`,
`box_all12_f10_in1.25_walls_closed_no_scrap` (all refused on the
libraries before), `box_top1_f3_in1.5_walls_closed_no_scrap` (the
hollow 1.09 smaller before) and `tube_fillet_inner_in1_join_sealed_level5`;
`tube_fillet_inner_in1_join_refused` is held at level 4.

**Validation** (against sec 114's gate, on Linux): thickness PASS=1118
(1112 + 6) at levels 0, 3 frozen, 4 and 5, and at level 5 with every
input frozen, every other case line the same; boolean 114, draft 105,
the fillet suite PASS=962 XFAIL=1, each the same frozen; the corpus at
levels 0, 4 and 5, the sweep at 0 and 5, the probe at level 0 and
the NURBS bench as before, no line differing; the probe at level 5,
plain and turned, has the one `tube_fillet` line; the scan at level 5 has the 94
runs (made 13262, 11676 and 2201, refused 178, 24 and 79 in its three
sets, for 255, 28 and 79), the scan at level 0 as before. FreeCAD's
Python suite 4388 OK in 31 modules. Not run: macOS.

**The cost**, old and new by turns, the box otherwise idle: the
thickness bench 49.14, 48.13, 48.63 s before and 48.88, 49.11, 48.96 s
now; the cup's 105 runs 1.56, 1.56, 1.56 s and 1.55, 1.56, 1.60 s; the
corpus at level 5 446.1, 447.2 s and 449.5, 448.8 s, at level 4 416.5,
416.9 s and 418.2, 415.0 s. The corpus at level 5 is slower by 1.6 to
3.5 s in each turn, under one percent; level 4, which the change does
not reach, differs by as much one way and the other.

## Far tubes cut by the removed face where the neighbours' offsets pass beyond it (`0ac835bd98`, `a268ede697`, `9463d82efd`, level 5, 2026-11-27, sec 116)

What sec 114 left: the box chamfered 1 down and 3 across
(`chamfer_1x3`), its top removed outward, refused from 1.054. The
exact wall by booleans has 47 faces to 1.05, 39 at 1.054 and 35 from
1.055.

**What happens there.** A chamfer's lower edge is 1 below the top and
0.316 of the thickness out from it, 0.949 up: from 1.054 the offset
of the chamfer lies wholly above the top's plane. The wall then ends
in the tube round the chamfer's lower edge, where the top's plane
cuts it, and in the spheres at its ends; the chamfer's offset is no
part of it.

**The cause**, in the retry of sec 114 once it was tried after a
refusal (it ran after an invalid answer only): the section of the
plane with such a tube was oriented as the section of two offset
faces across an edge is, and of the tube the part above the plane was
kept, the part below, from the side's offset up to the plane, left
out. And the plane's section with the chamfer's offset, a line
outside the tube's, stayed among the rim's edges: the rim was the
strip between the two lines and the opening's own border hung.

**The fix.** From level 5 the retry runs after a refusal too, where
a far edge or vertex is within the thickness of a removed face's
surface, as before, and the offset of a face beside a removed face,
a plane, lies wholly beyond that plane (each vertex of the
neighbour, moved by the offset along the neighbour's normal, on the
far side). In it

- the section keeps, of a far tube or sphere, the part on the
  solid's side of the removed face;
- a section of the removed face with a neighbour's offset of which
  no point (of nine) is at the thickness from the shape is
  forgotten, in the removed face and in the neighbour's offset.

Refused so too, the refusal stands as it was. The second condition
is for the cost: after every refusal with a far edge in reach, two
refusals of #613's part in the corpus took 30.6 and 31.3 s for 12.9
and 13.9 s, and nothing was made there.

**What is made.** The top of `chamfer_1x3` from 1.06 outward, and in
the scan 41 runs that were refused: that top at 1.1 to 1.5 (9), and
four sides of the box chamfered 2 down and 1 across (`chamfer_2x1`,
faces 1, 2, 5 and 6) at 1.15 to 1.5 (32). Each of the 41 against the
whole offset cut at the removed face's plane, less the part: the
same volume to four decimals, the same count of faces, and the two
solids differing by 0.000009 at most.

**Left.** 1.054 and 1.055 are refused: at 1.054 the chamfer's offset
dips 0.00005 under the plane, a sliver the exact wall has 4 more
faces for.

**The cases** (level 5): `chamfer_1x3_f8_out1.06_...`, `..._out1.1_...`
and `chamfer_1x3_f8_out1.4_tubes_cut_by_the_cap`. All three are
refused on the libraries before.

**Validation** (against sec 115's gate, on Linux): thickness PASS=1121
(1118 + 3) at levels 0, 3 frozen, 4 and 5, and at level 5 with every
input frozen, every other case line the same; boolean 114, draft 105,
the fillet suite PASS=962 XFAIL=1, each the same frozen; the corpus at
levels 0, 4 and 5, the sweep at 0 and 5, the probe at 0 and 5 and
turned and the NURBS bench as before, no line differing; the scan at
level 5 has the 41 runs and nothing else differing (its third set
made 2242, refused 38, for 2201 and 79), the scan at level 0 as
before. The 41 again against the exact wall, the thickness suite at
levels 0 and 5 and the cost on the last build. FreeCAD's Python suite
4388 OK in 31 modules (run on the merge with the DE commits of
`160593461e`, before the two later commits, which change no answer).
Not run: macOS.

**The cost**, old and new by turns, the box otherwise idle: the
thickness bench 49.23, 48.24, 48.66 s before and 49.54, 48.52, 49.39 s
now; the cup's 105 runs 1.67, 1.65, 1.66 s and 1.68, 1.70, 1.73 s; the
corpus at level 5 479.6, 470.0 s and 463.2, 451.5 s, at level 4 414.8,
415.5 s and 415.0, 418.1 s (the cup and the corpus before the last
commit, which only takes work away; the box was not idle during the
level 5 turns). The bench is slower by 0.3 to 0.7 s in each turn,
about one percent. With the validity looked at before the far edges
(`a268ede697` alone) it was 51.50, 51.29, 50.01 s for 49.25, 49.44,
48.81 s: 0.002 to 0.013 s more on every run made.

## The skin of a hollow part with a pit in the removed face (`81f04cfd7f`, level 5, 2026-11-28, sec 117)

The box with all twelve edges filleted 2 (`box_all12`) has eight
corners alike, each a piece of a sphere between three fillets. In
the scan a corner removed 1.35 inward was 2375.4048 at three corners,
2375.2525 at four and refused at one; outward 3014.0137 at one and
3013.9983 at seven.

**What happens there.** The corner is tangent to all three fillets
round it, so the wall ends in the tubes round its three edges. Its
middle is 1.21 from each edge: from that thickness the tubes cover
the corner whole, the walls close over it, and the answer is the part
hollow with no way in, the corner left whole.

**The cause.** The three tubes cut each other and the corner into
pieces, and which pieces the loops keep is another at one corner than
at the next -- all eight answer in the first attempt, by the same
way. Where the corner's pieces came out a shell of their own they
were dropped and the skin was the part; where they stayed joined to
the tubes the skin had a pit in the corner between the three, 0.1523
of the part gone inward and 0.0153 added outward. The hollow was the
same and right at all of them (3429.2913 at 1.35 inward: by 1195
points in its corner none wrong).

Two rules that refuse such an answer were tried first and dropped:
one by the distance of the answer's faces from the faces that stay
(it refused about a thousand answers of the scan that are right --
in a sealed or pocketed answer not every face of the hollow is at
the thickness), one by the tubes covering the removed face (the
attempts that follow a refusal made nothing better of it).

**The fix.** From level 5, with the Arc join and one face removed:
where the answer has two shells, the one with the part's faces in it
is not of the part's volume, every edge of the removed face is
tangent to the face across it, and every point of the removed face
(a grid of 9 by 9) is nearer than the thickness, less a hundredth,
to one of its edges -- the shell with the part's faces is replaced by
the part's own shell. The hollow stays as it was made.

**What it changes**, all of it in the scan at level 5: 26 runs of
`box_all12`, corners at 1.3 (2), 1.35 (4) and 1.4 (3) inward and at
1.35 (7), 1.4 (2) and 1.5 (8) outward. After it the eight corners agree at every thickness
of the scan from 1.3 to 1.5 either way, but for those refused (one
at 1.35 inward, two each at 1.3, 1.4 and 1.45 outward).

**The cases** (level 5): `box_all12_f10_in1.35_skin_is_the_part`,
`box_all12_f26_in1.35_...` and `box_all12_f6_out1.35_...`. On the
libraries before the three have the pit.

**Validation** (against sec 116's gate, on Linux): thickness PASS=1124
(1121 + 3) at levels 0, 3 frozen, 4 and 5, and at level 5 with every
input frozen, every other case line the same; boolean 114, draft 105,
the fillet suite PASS=962 XFAIL=1, each the same frozen; the corpus at
levels 0, 4 and 5, the sweep at 0 and 5, the probe at 0 and 5 and
turned and the NURBS bench as before, no line differing; the scan at
level 5 has the 26 runs and nothing else differing, the scan at level
0 as before. FreeCAD's Python suite 4388 OK in 31 modules. Not run:
macOS.

**The cost**, old and new by turns, the box otherwise idle: the
thickness bench 48.73, 49.00, 49.36 s before and 48.23, 49.15, 48.92 s
now, and by the time of each of its 896 runs 48.65 s before and
48.27 s now, no run more than 0.009 s apart. Not measured idle: the
cup's 105 runs and the corpus, taken while other work loaded the box
(the corpus at level 5 657, 533 s before and 537, 547 s now, at level
4 441, 438 s and 434, 430 s); the change adds two volumes to an
answer of two shells and nothing to any other.

## A hollow that faces the wrong way (level 5, 2026-11-28, sec 118)

The box with all twelve edges filleted 2, a corner removed: from 1.2
inward and 1.25 outward the tubes round the corner's three edges cover it
and the answer is a skin and a hollow, two closed shells that share no
edge. The scan had seven such runs refused among the made ones (f10 at
+1.3, +1.4, +1.45; f12 at -1.35, +1.3, +1.4, +1.45), and a thickness 1e-9
from a made one was refused as often as not (f10 +1.40 made, +1.400000001
refused; f12 the other way round).

**The cause.** The solid is glued of the part's faces and the offset's
(`BRepTools_Quilt`), and the quilt orients each shell by the faces it met
first: two shells that share no edge each come out one way or the other,
whatever the other is. With the hollow the same way round as the skin the
solid counts it as material -- 9233.8 for 2375.4 inward, the part and the
hollow -- which is invalid, and every later attempt fails too. Which faces
the quilt meets first follows the loops, and those a comparison below any
tolerance (a piece of a section against its edge's span, 5e-9 apart in
parameter): hence the 1e-9. Found by running a made and a refused
thickness 1e-9 apart side by side and looking for the first difference:
the loops differ in one wire of one face, the glued solids are the same
two shells with the same areas, one of them turned.

**The fix.** From fix level 5, where the glued result is several closed
shells, the largest is the outside and each of the others is turned to
face the other way from it. One shell, or an open one: nothing is looked
at.

**What was tried on the way and dropped.** The hollow built another way --
the part less the whole part's offset, or less the offset of the part with
the removed face defeatured -- is not the answer the kernel gives beside
these values (0.04 to 0.05 off inward, 2.7 to 10 outward): either would
step. And the loops' comparison made tolerant, either way, only moves the
luck: the flag it sets was not the fault.

**Results.** The scan at level 5: the seven refused runs made, each on the
line of the values beside it (+1.3 2890.1453 between 2767.2345 and
3014.0137; -1.35 2375.4048 as the other corners), and one made run moved,
f12 at +1.25 from 2767.2341 to 2767.2345, the value f10 has. Nothing else
of the scans differs. Left refused in the scan of this class: the
stadium's nine islands, another fault -- there the hollow stays joined to
scraps of the removed fillet by an edge of more than two faces, before any
orienting.

**Validation** (on Linux, with the first version, which measured a single
shell too): thickness PASS=1124 at levels 0, 3 frozen, 4 and 5 and at 5
with every input frozen, before the six cases added here, every case line
the same as before; boolean 114, draft 105, fillet 984 + 1 XFAIL, each the
same frozen; the corpus at levels 0, 4 and 5, the sweep at 0 and 5, the
probe at 0 and 5 and turned, the bench and the NURBS bench: no line
differing; the scans at level 0 as before, at level 5 the 16 lines above.
With the version here: thickness PASS=1130 at levels 0, 4 and 5 and at 5
frozen; on the libraries before, the six new cases fail (refused) and
nothing else differs; the scan of the box and the stadium at level 5 line
for line as the first version's; FreeCAD's Python suite 4388 OK (FreeCAD
branch OcctFix at 67936c97e3, not main). Not run: macOS.

**The cost**, old and new by turns, the thickness bench of 896 runs at
level 5: 48.56, 49.39, 49.61 s before and 50.04, 49.27, 49.03 s now (load
1 to 2.5 from other jobs). The first version measured the volume of a
single shell too and cost 4 % (49.17, 49.45, 49.10 before; 51.64, 51.42,
50.85): two volumes now where the result is two shells, nothing else.

## The hollow taken out by itself (level 5, 2026-11-29, sec 119)

The stadium of sec 85 (30 x 10 x 8, its top edge filleted 1.5), one fillet
of the top removed. From about 1.2 the tubes round the fillet's edges
cover it whole and the answer is as in sec 117 and 118: the part's skin,
the fillet in it, and a hollow of its own. The scan had it refused at 27
of the values where the walls close: an end fillet (faces 7 and 9) in
islands among made values (+1.25 to +1.35, +1.45, -1.2, -1.25, -1.35 on
face 7; one less on face 9), a side fillet (faces 3 and 10) at every value
outward from 1.2.

**The cause.** The hollow's faces are all there among the offset's faces
when they are glued. But the loops also cut the removed fillet by the
tubes' lines on it -- differently at one end than at the other, as
comparisons below any tolerance fall -- and the fillet's pieces, with
scraps of the tubes between them, hang on the hollow by edges of three
faces. Unwinding them (the faces with a free edge, one after the other)
either takes the hollow along or leaves them on, and every attempt is
refused. The end fillet's made values are those where the pieces happen to
come off. Found by the method of sec 118: a made and a refused thickness
side by side, the shapes of each stage written out and compared.

**The fix** (`MakeCoveredThickSolid`). From fix level 5, after a refusal,
with one face removed, the Arc join, and the tubes covering the face (the
test of sec 117: every edge of the face tangent to its neighbour, no point
of the face farther from its edges than 0.99 of the thickness), the thick
solid is asked once more and the hollow taken out of the glued offset
faces by itself: the removed face's own pieces dropped, then every face
with a free edge, until none has one. What is left has to be closed shells
with no edge on more than two faces, or nothing is made. The solid is the
part's skin with them for voids -- outward the one shell, larger than the
part, with the part's skin for its void. The result has to be valid.

**The measure.** On two values the kernel makes without it, the same
construction on the shapes written out gives the kernel's volume (face 7
at +1.2 1479.5268, at -1.3 1163.8262). Each newly made value has the
volume of the mirror face (7 and 9, 3 and 10) and lies on the line of the
values beside it: face 3 outward 1333.0226 at 1.1, then 1474.3689,
1546.0911, 1618.5093, 1691.6391, 1765.4923, 1840.0783, 1915.4047 from 1.2
to 1.5, steps of 71.7 to 75.3. Against the offset of the whole stadium
less the stadium (1789.3542 at 1.4), by booleans: a made result lies
wholly in it and nowhere in the part, and what it lacks is over the
removed fillet only (23.8619 for face 3 at +1.4, 19.4113 for face 7; the
kernel's own answer for face 7 at +1.2 lacks 19.2821 the same way).

**The cases** (`run_tests.py`): ten, `stadium_*_hollow_alone`, two closed
shells of the part's volume and the hollow's. `stadium_side_fillet_out1.4_
refused` of sec 86 is asked at level 4 at most: from level 5 it is one of
the answers here, 1765.4923 where the wrong answer refused there was
6157.8056.

**Left refused** in the stadium's scan after this: +1.15 on the four faces
and -1.15 on face 9, made by the follow-up below, and -1.5 (the thickness
is the fillet's radius).

**Follow-up, the same day: 1.15.** Face 7 was made at 1.15 inward and its
mirror, face 9, refused, in a band of at least 1e-6 either side; outward
all four fillets were refused there. The answer is two shells from 1.15
(one, with a slit, at 1.14: the farthest point of the fillet is 1.1481
from its edges, the chord of half its arc), but the attempt above was not
made: its entry test is that of sec 117, 0.99 of the thickness, and 1.1481
is more than 1.1385. For this attempt the test is the thickness itself
now; the test of sec 117, which changes a made answer, is as it was. The
five runs are made, each with its mirror's volume and in step with the
values beside it (face 9 at -1.15 1052.8101 as face 7; outward 1408.7000
on the ends between 1394.6183 at 1.14 and 1422.8108 at 1.16, 1403.3185 on
the sides), and by booleans as above: wholly in the whole offset less the
stadium (1428.0517), nothing in the part, 19.3517 and 24.7332 lacking over
the removed fillet. Four cases more, `stadium_*1.15_hollow_alone`;
`stadium_end_fillet_out1.15_refused` of sec 86 is asked at level 4 at
most, like the side fillet's: at level 5 it is made, 1408.7000 where the
wrong answer refused there was 5798.4033.

Tried first and dropped: 1.05 of the thickness. The full gate had the five
runs and one more, a box with its uprights filleted 5 and its bottom edges
2 (`enclosure`), a bottom corner fillet removed, 1.5 inward: made with
5711.9737 where the three other corners give 5711.9630. There the tubes
do not cover the corner yet (farthest point 1.53) and the answer has a pit
in the skin, 0.0107, that this construction fills: not the same answer,
and so not made.

**Open, found on the way** (in the libraries before these sections too):
the same four corners of `enclosure` disagree with one another off the
scan's grid, 1.52 to 1.7 inward -- at 1.52 two give 5780.2083 (a skin with
a pit of 0.0012, the hollow 11787.4888) and two 5780.3954 (the skin whole,
the hollow 11787.3030); the like at 1.58, 1.6, 1.62 and 1.7. Not traced.

**Results.** The scan at level 5: 27 refused runs made (13296 of 13440
made, 144 refused, 24 islands; 13269, 171 and 28 before), no made value
moved. Nothing else differs. With the follow-up: five more (13301 made, 139
refused, 19 islands), the three scans at level 5 otherwise line for line.

**Validation** (on Linux): thickness PASS=1140 at levels 0, 4 and 5 and at
5 with every input frozen; on the libraries before, nine of the ten new
cases fail (refused) and nothing else differs -- the tenth, face 7 at
+1.4, was made before with the same volume and is here for the values
beside it. With the kernel change and the tests
before these cases: thickness at levels 0, 3 frozen, 4 and 5 and at 5
frozen every case line as before but the one of sec 86 above; boolean
114, draft 105, fillet 984 + 1 XFAIL, each the same frozen; the corpus at
levels 0, 4 and 5, the sweep at 0 and 5, the probe at 0 and 5 and turned,
the bench and the NURBS bench: no line differing; the scans at level 0 as
before, at level 5 the 27 runs above. FreeCAD's Python suite 4388 OK
(FreeCAD branch OcctFix at 67936c97e3, not main). Not run: macOS. With
the follow-up: thickness PASS=1144 at levels 0, 4 and 5 and at 5 frozen;
on the libraries before it the four new cases fail (refused) and nothing
else differs; the three scans at level 5; FreeCAD's Python suite 4388 OK.
The full gate was run with 1.05 of the thickness, not again with the
thickness itself, which admits less: every line of it as before but the
six runs named above.

**The cost**, measured before the follow-up, which changes one threshold;
old and new by turns (another job on one core throughout):
the thickness bench of 896 runs at level 5 51.97, 52.45, 52.30 s before
and 52.51, 52.58, 52.38 s now; the cup's scan 1.70, 1.69, 1.72 and 1.73,
1.72, 1.72; the corpus at level 5 469.8, 472.7 s before and 473.6, 468.8
now, at level 4 439.0, 480.3 and 439.4, 431.8. The extra attempt is made
only after a refusal where the tubes cover the one removed face.

## Mirror corners that disagreed: no flush rim where the walls close (level 5, 2026-11-29, sec 120)

A box with its uprights filleted 5 and its bottom edges 2 (`enclosure` of
the probe's second set), a bottom corner fillet removed inward: one of
four faces that mirror one another (6, 9, 16, 17). Off the scan's grid,
from 1.52 to 1.8, they gave two answers, which corner which changing with
the thickness: at 1.6 three corners 6051.1771 and the fourth 6051.0797; at
1.52 two corners 5780.2083 and two 5780.3954. All valid, two closed
shells, the skin the part's. Found beside sec 119; in the libraries before
it too.

**Which is right.** The two differ in the hollow, 17 faces or 21. At 1.6
the larger holds the smaller and 0.0975 more, and of 40 points taken in
that difference each is farther than the thickness from every face that
stays (1.6024 to 1.68) and nearer than it to the removed one: hollow, by
what a wall is. And the larger hollow's volumes go on from those before
the walls close (differences of 34.14, 34.09 per 0.01, then 33.99 to
33.88), where the smaller steps. The answer with the larger hollow is
right; the other counts a part of the hollow as wall.

**The cause.** The smaller hollow is the answer of the attempt of sec 100,
made last when all else is refused: no tube round the removed face's
tangent edges, the neighbours' offsets carried on and the wall cut off
flush by the removed face's surface. That is for a rim; here there is
none, the walls close over the face, and the carried-on offsets close a
hollow of their own short of the one the tubes bound. It answered where
the attempts before it happened to fail, at one corner and not at its
mirror; where it failed too the hollow taken out by itself (sec 119) gave
the right one. Traced by the stack of the last construction of each
answer.

**The fix.** From fix level 5 the attempt of sec 100 is not made where the
tubes cover the one removed face (sec 117's test) or all but cover it, to
1.05 of the thickness. Where they cover it the hollow is then taken out by
itself; just short of that the run is refused.

**Tried first and dropped:** as well as this, an answer of that attempt
that opens nowhere refused. The full gate had 358 runs of the scans made
before and refused -- the box with its top edges filleted, the hexagon,
the pocket, the box filleted below and chamfered above, sec 100's own
sealed cases: their walls do close, rightly.

**What moved.** `enclosure`'s four corners, 1.45 to 1.8 inward in steps of
0.01: from 1.54 on every corner the answer with the larger hollow, at
every step the same on the four (57 of the 108 values there moved, by
0.011 to 0.16; 6051.0797 at 1.6, 5882.1734 at 1.55, 6385.0502 at 1.7). At
1.52 and 1.53 the four answers that were of the other kind are refused,
beside the two corners that have at 1.52 the answer with a pit left in the
skin (5780.2083); the refusals at 1.46, 1.5 and 1.51 are as they were. On
the scan's grid one run: the tube's flat end between its fillets, 2 wide,
1 outward (`tube_fillet`, face 4), made 1499.2407 and now refused. That
value was sec 100's, known out of line since (sec 104, sec 112: 1701.6848
at 0.999999, 1702.6550 at 1.0005), and the probe had 7 of its 400 points
wrong; at 1 the tubes touch along a circle and there is no sound solid
with them (sec 112). The same at 1.00001 and 1.0001 (1499.2564,
1499.3977). The case `tube_fillet_f4_out1_flush_rim` is
`tube_fillet_f4_out1_tubes_touch_refused` now.

**The cases** (`run_tests.py`): `enclosure_f6/f9/f16/f17_in1.6_hollow_of_
the_tubes`, `enclosure_f9_in1.55_..`, `enclosure_f6_in1.7_..`, and two
refusals, `enclosure_f16_in1.52_not_without_tubes_refused` and
`enclosure_f6_in1.53_..`.

**Validation** (on Linux): thickness PASS=1152 at levels 0, 4 and 5 and at
5 with every input frozen (1144, the tube's case turned to a refusal, and
eight new); on the libraries before, seven of those nine fail -- the
tube's is answered, three corners at 1.6 and one at 1.7 have the other
volume, the two refusals are answered -- and two pass, corners that had
the right answer already (face 16 at 1.6, face 9 at 1.55). The full gate
on this build, against the one before (sec 119's follow-up): thickness at
levels 0, 3 frozen, 4 and 5 and at 5 frozen every case line the same but
the tube's; boolean 114, draft 105, fillet 984 + 1 XFAIL, each the same
frozen; the corpus at levels 0, 4 and 5, the sweep at 0 and 5, the bench
and the NURBS bench: no line differing; the scans at level 0 as before, at
level 5 the tube's one run; the probe at level 5 and turned that run,
nothing else. FreeCAD's Python suite 4388 OK (FreeCAD branch OcctFix at
67936c97e3, not main). The gate's suites ran on the account's own profile
until this section; run again on an empty profile each, on the same build,
the thickness, fillet and boolean suites are line for line the same but
the cases changed here. Not run: macOS.

**The cost**, old and new by turns (another job on one core throughout):
the thickness bench of 896 runs at level 5 50.01, 49.15, 51.13 s before
and 49.91, 50.87, 50.89 s now (876 made for 877: the tube's run); the
cup's scan 1.68, 1.69, 1.67 and 1.68, 1.69, 1.69; the corpus at level 5
474.9, 451.5 s before and 474.2, 450.6 now, at level 4 420.4, 417.2 and
419.8, 422.8.

## A section edge without its curve on a face: a crash (2026-11-29, sec 121)

The determinism check (`../determinism`) had one case that gave no answer
in any of its three runs: #474's helix with its second fillet
(`../draft/sweep/shapes/issue474_Fillet002.brep`), its first face removed,
a thick solid outward by 0.004 of the shape's diagonal. A segmentation
fault after 1.6 s, at every fix level, and on the libraries of 2026-11-23
and 2026-11-28 as well.

**The cause.** `BRepOffset_Tool::OrientSection`, called from
`BRepOffset_Inter3d::ContextIntByArc`, reads the section edge's curve and
its curve on each of the two faces and uses them unlooked at; here none of
the three is there.

Where the edge comes from (traced the same day, after the fix): it is the
fork's own path, not upstream's. At a vertex where a removed face's
tangent edge ends, `BRepOffset_MakeOffset::ToContext` builds a piece of
sphere and gives the vertex that sphere for its face image and the
sphere's arc on the removed face for its edge image, taking the image the
vertex had away first -- the first one. This vertex had more than one;
with one taken away it is still bound, binding the arc throws
(`BRepAlgo_Image::Bind`), and the failure is caught there with the sphere
already bound. `ContextIntByArc` then finds a vertex with a face image and
an edge image, takes the first edge image for the sphere's arc on the cap
and has it oriented: one of the vertex's old images, an edge with no curve
of its own and none on either face. (Upstream's own call of
`OrientSection` in that function looks for the two curves first.)
Left as it is: the corner is not made and the thick solid is refused,
which the throw now says cleanly; building that corner where a vertex has
several images is a construction of its own.

**The fix.** The function throws (`Standard_ConstructionError`) where the
edge has no curve, or none on one of the faces, or a face has no surface.
The thick solid is refused, 1.6 s. Nothing else can change by it: where it
throws now it read a null handle before. At every level.

**The case** (`run_tests.py`): `issue474_fillet002_f1_out_refused_not_a_
crash`. On the libraries before it ends the suite.

**Validation** (on Linux): thickness PASS=1153 at levels 0 and 5, every
other case line as before; the determinism check on the same build, 425
cases, none differing, none without an answer. Not run: the other suites,
the scans and the corpus (see the fix), macOS.

## A normal asked at an apex (2026-12-30, sec 122)

Not a fix of an answer: a guard. `BRepOffset_Analyse`, making the strip of a
removed face that is tangent to its neighbour, asked for the neighbour's
normal at both ends of the tangent edge with
`BOPTools_AlgoTools3D::GetNormalToFaceOnEdge()`, which makes a direction of a
null derivative and throws -- at the apex of a cone, a pole of a sphere, a
revolution's point on its axis. Found by reading the fork's callers of that
function after the boolean's (`../boolean/README.md`, "A face's normal at a
pole"). It answers "none" there now and the edge is left without a strip; and
three places that dropped `GetNormalToSurface()`'s "none" and went on with a
direction never set (`BOPAlgo_PaveFiller_6` normalAt, `BRepOffset_MakeOffset`
twice) heed it.

A shape that brings a pole there: a cone of radius 5 and height 10 with its
side in two halves, one half removed, 0.5 either way -- the removed half is
tangent to the kept one along two lines that end at the apex. Reached 16
times in one run (traced). The thick solid is refused before and after
(upstream 8.0.1 gives the cone itself back), so the rows
`cone_in_halves_half_side_*_refused` hold the refusal and do not tell the
guard from the throw. No other row of the four suites reaches one of the four
places (run with a trace at each): thickness 1153, fillet 1022 and 1 expected
failure, draft 105, boolean 144, no line changed but the times.

## No solid comes back inside out (every level, 2026-12-30, sec 123)

**The symptom.** A solid shrunk past what it has room for came back done: a
closed shell facing inward, of a volume below nothing, which BRepCheck calls
valid. A box of 10 offset by -5.5, -6, -8: -1.0, -8.0, -216.0, where upstream
8.0.1 has no result (which change of the fork's made it one is not traced).
Of the public brep-bench (github.com/bmander/brep-bench at 51575ef), where
upstream answers all three:
`fillet/rectangular-pyramid-all-edges` (-15.5378),
`offset/tapered-block-shrunk-to-a-ridge` (-334.5680) and
`offset/rounded-hemisphere-shrunk-past-its-round` (-2.3073, which the bench's
mesher then did not come back from). The simple offset the same: a box of 10
by -6, -200.

**The rule.** Such a result is no result. Where the result has a closed solid
of negative volume -- each solid by itself, so one inside out is not made good
by a larger one beside it -- and the input is closed solids facing outward
and nothing else. With a face, an open shell or a wire beside the input's
solids, with an open solid, or with a solid given inside out, there is no
volume to compare, and the answer comes out as it did. Asked of the offset
(`BRepOffset_MakeOffset::MakeOffsetShape`, the outermost one that is no
thickening; `BRepOffsetAPI_MakeOffsetShape::PerformBySimple`) and of a fillet
and a chamfer (`BRepFilletAPI_MakeFillet::Build`, `MakeChamfer::Build`). At
every fix level: it is a refusal in place of an answer that was never right,
as `HoldsItsShape` (sec 86) is. The thick solid has had it since #363 where a
face is removed; with none removed the shrunk solid is the void of a hollow,
asked for as such, and stays.

It is a net, not the answer: the bench's three cases are refused now where
the right solid exists (848.6910, 339.6538, 18.4690 with upstream). Those are
on the list.

**The cases.** `run_tests.py`: `box10_offset_in*_no_room_refused` (three
values, and the Intersection join), with `box10_offset_in4` (8.0, what has
room), `box10_open_shell_offset_in6` (a shell: area 36, as before) and
`box10_given_inside_out_offset_in2` (-2610.5014: the box grown by 2, still
inside out, as before). `inside_out.cpp`, built against an install as its
header says: the join, the simple offset, two boxes of which one comes out
inside out, a box beside a free face, a box given inside out -- three of its
ten rows fail without the rule. No fillet or chamfer inside out was found (a
box, a cylinder and a pyramid past their room are refused already); the test
is in place there without a row.

**Validation** (on Linux; the three steps of this line together -- the
boolean's normal at a pole, sec 122 and this -- on `8a9cfe7320`, in Thundereal
`c6072b2a93`): thickness 1162 (1153, the two cone rows, the seven here),
fillet 1022 and 1 expected failure, draft 105, boolean 144. Against
`8a9cfe7320` itself the four `box10_*_refused` rows differ, which fail there,
and no other line of the four. The corpus (`corpus/corpus.sh`, 1072 runs) at
levels 0 and 5: no line differs, and level 0 is `baseline.txt`. Exported
symbols and the layout of upstream's records: as before, no installed header
touched. Thundereal's Python suite with the shapes frozen as a user has
them, 7251 tests in 644 parts: 641 parts pass, and the three that do not
(MeshServiceTest, TestSteady, ExportsKeepTheFile) fail in the same tests on
`8a9cfe7320`. Not run: the sweep, the probe and the scans, macOS, Windows.

**The cost.** One volume of the result for every offset that is no thickening
and for every fillet and chamfer: 1.2 to 2.1 ms on a box with all its edges
rounded, where the fillet takes 8 to 16 ms. Whole, in processor seconds,
before and after, both run side by side: the corpus 782.0 and 780.6 at level
0, 1011.0 and 1011.5 at level 5; the thickness suite 924.1 and 929.8; the
fillet suite 944.9 and 971.2, about 3 in a hundred. No row was found a second
longer: seven that looked it were run again in turn twice and none held (the
machine was busy, and one row gave 88.6 and 152.9 s on the same libraries, so
nothing finer was read).

No picture: the fix is a refusal.

## A face that shrinks to a ridge and beyond (every level, 2026-12-30, sec 124)

**The symptom.** brep-bench's `fillet/rectangular-pyramid-all-edges` and
`offset/tapered-block-shrunk-to-a-ridge`: a pyramid of 20 x 12, 12 high,
shrunk by 1.5 with every pair of faces intersected came back a closed solid of
-15.5378, a block of 24 x 16, 20 high, its sides leaning 15 deg, shrunk by 4
one of -334.5680. Upstream 8.0.1 has 848.6910 for the pyramid shrunk and grown
again and 339.6538 for the block. Sec 123's net refuses them.

**The cause**, as far as it is traced (the three libraries TKBool, TKFillet
and TKOffset built together at steps of the fork's history, in the kernel
`8a9cfe7320`; the two cases, the bench's rounded half ball and the box of 10
by -6 judged at every step, and they go together at every one): upstream's
sources of the three are right, the fork's first change (the wire offset)
too; from `1789444318`, the port of the thick solid's fixes, they are as
today. Between lie three steps that do not compile, and among them
`dfce6bbb3b` (2024), the fork's oldest fix here: `CutEdge` keeps every piece
of an edge and leaves the choice to the loops, where upstream keeps only the
pieces between a FORWARD and a REVERSED vertex. Alone on upstream's sources
it already turns all four (the box by -6: done, +8.0, invalid). Upstream's
rule put back in today's code mends nothing: today's loops are the fork's
own, they choose among the regions the pieces bound, and where the offsets of
two faces have passed each other that region is one like any other to them --
the face that should be gone stays, turned over. Which line of `FindLoop`
takes it is not traced.

**The fix** (`f3d3d4d1c4`): with the wires taken by the way their edges run
(`BRepAlgo_LoopByOrientation`) the passed-over region is dropped on a plane
and a cylinder. A thick solid without a valid answer has had that second
attempt since sec 60's plate; the plain offset of a solid had none. Where the
net finds the plain offset inside out, it is made once more so, and that
answer is taken where it is a solid facing outward, valid, lighter than the
shape for an offset inward and heavier outward, and has no vertex nearer to
the shape's faces than the offset (`BRepOffset_MayBeTheOffset`); with offsets
of both signs on the faces never. Else it is refused as before. At every
level: it runs only where the answer was a solid inside out before the net
and a refusal with it. The second attempt is a part of the same progress: a
user's stop is heard in it, and an offset stopped has no result and the error
of a stop, not of a refusal; a lack of memory in it is not caught.

**The cases.** `pyramid20x12x12_offset_in1.5_all_pairs` (245.7431),
`pyramid20x12x12_offset_in0.5_inter_join` and `_in3.2_` (651.9496, 7.3324:
upstream has -0.0106 and -2.7872 there, invalid), `tapered_block_offset_in4_
all_pairs` (339.6538) and `_in2_` (1605.9968, made before as well). Four of
the five are refused without the fix. The figures are exact: the planes moved
and cut again, without an offset (`probe/shrunk.py`). In the kernel's driver
`inside_out.cpp`: the pyramid by the kernel's own classes, and stopped at a
half, as the first attempt ends and in the second -- the last came back done
while the second attempt had no progress of its own.

**The scan** (`probe/shrunk.py`, results in `probe/results/`): 15 solids of
which a part runs out of room, 8 depths, both joins, with and without every
pair intersected -- 480 plain offsets, 256 of them with an exact figure.

| of 256 | right | wrong | an answer where nothing is left | refused, a solid is right | refused, rightly |
|---|---|---|---|---|---|
| `8a9cfe7320` | 172 | 18 | 28 | 10 | 28 |
| with secs 123 and 124 | 185 | 4 | 13 | 11 | 43 |

On the kernel alone (the same shapes by OCCT's own makers, 448 runs, three
kernels and the fix): the second attempt is reached 21 times, 13 taken and
every one of them the exact figure, 8 refused. In brep-bench's 697 cases it
is reached three times: the two above taken, the half ball refused -- its
second answer is valid, faces outward and is not the offset. In the corpus
(1072 runs, levels 0 and 5) never.

**What is left, and the scan is its list.** (1) The sign of the volume finds
a solid turned over only sometimes: one turned along one axis weighs above
nothing or below it by how its faces are held -- a box of 20 x 12 x 6 from
OCCT's maker by -3.2 comes back +30.4640, valid, where nothing is left; a
trapezoid prism by -2.6 comes back -5.9411 extruded and +5.9411 sewn from its
faces. The 13 answers where nothing is left are of this kind. (2) The net
looks at solids: a post on a block by -5.5 comes back a closed shell of
-375.1239 and no solid, a frustum by -3.2 with every pair intersected an
open shell. (3) Valid and wrong: a block with a fin of 2, Arc join, every
pair intersected, by -1.2 and -1.6: 921.3893 and 634.8211 where upstream has
949.2299 and 711.5914 (the first worked by hand: the block alone 946.176 and
the ridge under the fin, about 3.05). (4) A first answer that is a refusal
where a solid is right does not reach the second attempt: the pyramid with
the Arc join at every depth, the frustum by -3.2 and -4, the stepped block,
the post by -4.

**Validation** (on Linux, kernel `8a9cfe7320` with line-1406 and this, in
Thundereal's build of 2026-12-30): thickness 1167 (1162 and the five),
fillet 1022 and 1 expected failure, draft 105, boolean 144; against
line-1406 no other line. The corpus at levels 0 and 5: no line differs.
brep-bench case by case against line-1406: the two cases, no other. The
library's exported symbols: none differs. Not run: the sweep, the probe of
thick solids, the scans, macOS, Windows.

![the pyramid shrunk by 1.5](pictures/sec124_pyramid_in1.5.png)
![shrunk and grown again](pictures/sec124_pyramid_in1.5_out1.5.png)
![the tapered block shrunk by 4](pictures/sec124_tapered_block_in4.png)

## An answer that is done and is none (every level, 2026-12-30, sec 125)

**The symptom.** Sec 123's net looks at the sign of a solid's volume, and
that finds a solid turned over only sometimes: one turned along one axis
weighs above nothing or below it by how its faces are held. The same
trapezoid prism, 5 deep, shrunk by 2.6 -- nothing is left -- came back
-5.9411 extruded from its outline (refused since sec 123) and +5.9411, valid,
sewn from its faces. A box of 20 x 12 x 6 by 3.2 came back +30.4640, a
cylinder 3 high by 1.6 came back 7.2634, a cone of 6, 10 high, by 4 two open
shells. In sec 124's scan these were the 13 answers where nothing is left.

**The fix** (`ce7b904e44`), for the plain offset of closed solids. An answer
that is done is looked at once more:

- *No solid where one is due.* Given a solid the offset makes a solid of
  every closed shell, so none at all is an open shell. Given a compound it
  answers shells, as upstream does, and one that is not closed is none
  either. A closed shell for a compound stays the answer it is upstream.
- *Two signs that cost nothing*, by the images of the faces. Faces passed:
  an edge between the images of two faces that share an edge in the shape,
  the image lying on the other side of it than the face lies of its own --
  for straight edges and for circles, and only where it lies as none of the
  edges the two faces share does (a slot's wall meets the cylinder it is cut
  in at both its ends, lying either way: `slot_offset_out_join`). No room: a
  cylinder, a sphere or the tube of a torus moved towards its own axis by
  its radius or more, and its image still there -- a post of radius 1.5 on a
  block shrunk by 1.6 is left standing mirrored through its axis and lies on
  the right side of every edge: 709.8833 where the block alone is 709.6320,
  upstream too.
- *Where a sign speaks, the vertices:* none nearer to the shape than the
  offset (sec 124's test).

Such an answer is not taken. It is made once more by orientation as in sec
124, taken on the same terms and where it is a solid, and refused otherwise.
With offsets of both signs on the faces, or none for the shape as a whole, a
second answer has no judge and an open shell is refused; with faces taken
away the answer is an open shell by its nature and is left alone. At every
level: what changes is an answer that was no solid, or had a vertex nearer to
the shape than the offset.

**What the signs do not see** keeps its answer: an edge that is neither
straight nor a circle (brep-bench's elliptic cylinder shrunk past its
curvature: 14.7067, invalid), a spline past its curvature, a cone past its
tip that still gives a solid, a solid of one face.

**The cases.** Refused, nothing being left: `trapezoid_prism_extruded_` and
`_sewn_offset_in2.6_no_room_refused`, `box20x12x6_offset_in3.2_no_room_
refused` with both joins, `cylinder_r5_h3_offset_in1.6_`, `cone_r6_h10_
offset_in4_`. Made by the second attempt: `block_fin2_offset_in1.2_all_
pairs` and `_in1.6_` -- a fin 2 wide on a block, gone from 1 on: 949.2299 and
711.5914 (they were 921.3893 and 634.8211, valid), the block alone and the
ridge the two rounds leave under the fin, 2 (t - (sqrt(t^2 - 1) + t^2
asin(1/t)) / 2) in section and 12 - 2 t long. Refused where a solid is right:
`block_post_r1.5_offset_in1.6_inter_join_refused` (the block alone, 709.6320)
and `block_pocket2_offset_out1.2_inter_join_refused` (a pocket 2 wide in the
block's top, closed from 1 on: the block grown, 3354.6240, which upstream
makes; ours was 3348.8640, valid). Nine of the ten fail without the fix. In
`inside_out.cpp`: the box and the cylinder by the kernel's own classes, and
the box by 2.9, where there is room, made as before.

**The scan** (`probe/shrunk.py`, grown by a slot and a pocket 2 wide offset
outward: 520 plain offsets, 276 with an exact figure; the three files in
`probe/results/` are of this script):

| of 276 | right | wrong | an answer where nothing is left | refused, a solid is right | refused, rightly |
|---|---|---|---|---|---|
| `8a9cfe7320` | 180 | 21 | 28 | 19 | 28 |
| with secs 123 and 124 | 193 | 7 | 13 | 20 | 43 |
| with sec 125 | 196 | 0 | 0 | 24 | 56 |

On the kernel alone (448 runs by OCCT's own makers, 224 with a figure):
upstream 132 right, 6 wrong, 3 answers where nothing is left; with sec 124
135, 3, 12; with sec 125 137, 0, 0. The signs speak 47 times there and the
vertices say "not the offset" all 47 times; on the 189 answers the vertices
pass no sign speaks. In brep-bench (697 cases, 73 plain offsets that are
done) a sign speaks once, and two cases come to upstream's figures by the
second attempt: `offset/dumbbell-split` (278.7942, invalid -> 295.4405) and
`offset/rounded-block-shrunk` (an open shell of 24 plane pieces, 58.6667 ->
48.0000, the box of 6 x 4 x 2). The cost: the two signs 6.8 ms summed over
the bench's 73 offsets; the vertices' test 2040 ms over the same, 738 ms of it
on one spline face, which is why it is asked only where a sign speaks.

**What is left to the loops** -- every line of it a refusal where a solid is
right, none an answer: the pocket and the slot closing outward with the
Intersection join (upstream makes both); the post gone and the block alone;
the frustum by 5.5 with the Arc join (it was 31.3166, valid, where 23.5488 is
right); and sec 124's list, the pyramid with the Arc join at every depth
before all.

**Not made, before as now:** a compound of two solids apart, offset as one
shape, is refused (two boxes, on `8a9cfe7320` and with this alike). A
compound of one solid, as a fuse or a cut gives it, is made, and the program
hands it back as a solid.

**Validation** (on Linux, kernel `8a9cfe7320` with line-1406, sec 124 and
this, in Thundereal's build of 2026-12-30): thickness 1167 as before
and the ten new rows by themselves, fillet 1022 and 1 expected failure, draft
105, boolean 144;
against sec 124 no other line of the four. The corpus at levels 0 and 5: no
line differs. brep-bench case by case against sec 124: the two cases above,
and a plate of ten thousand holes that ran out of its 300 s before and not
now, by the machine's load. The library's exported symbols: none differs;
`abi/symbols.py` and `abi/layouts.py` as before (0 strong lacking, 0 records
differing). Not run: the Python suite, the sweep, the probe of thick solids,
the scans, macOS, Windows; the times of the bench's largest plain offsets
before and after are owed.

![the block with a fin 2 wide](pictures/sec125_block_fin2.png)
![shrunk by 1.2, before: the fin left standing, turned over](pictures/sec125_block_fin2_in1.2_before.png)
![shrunk by 1.2: the ridge the two rounds leave](pictures/sec125_block_fin2_in1.2.png)
![brep-bench's dumbbell shrunk by 1.5, before: the neck left standing](pictures/sec125_dumbbell_in1.5_before.png)
![the dumbbell shrunk by 1.5: two bodies](pictures/sec125_dumbbell_in1.5.png)

## A sheet moved by more than its bend's radius (every level, 2026-12-31, sec 126)

**The symptom.** A cup, turned about an axis: a floor out to 4, a bend of
radius 2, a wall of radius 6. Thickened 3 to the inside (the kernel's maker,
every pair of faces intersected, the Arc join) it came back a shell that does
not close, 931.6836 for 903.1013; offset by the same, a valid shell of
153.9380 for 160.2212. Upstream 8.0.1 makes both. Three of brep-bench's cases
are such cups (`thicken/cup-past-its-bend`,
`narrow-cup-thickened-twice-its-bend`, `pan-thickened-three-times-its-bend`),
all three wrong and called valid.

**The cause.** Moved by more than its radius the bend turns inside out, a
torus of tube radius -1, and is no part of the answer: the moved floor and
the moved wall meet in a new circle, of radius 3 at z = 3, and each ends
there. The kernel knows the bend's image is turned (its status: reversed)
and does not store it, and yet gives the floor and the wall the images of
the tangent edges they had shared with it (`BuildOffsetByArc`, upstream's
code). The floor then holds two circles, the image of radius 4 and the new
one of radius 3 within it, both whole, both outlines. Upstream's loops take
what their order makes of two such wires, and it happens to be the disk; the
fork's walk every loop the same way round and nest them, and made the ring
between the two. Neither is told which of the two bounds the face.
`cyl_top_in` of the collection hands the loops the same two whole circles,
one within the other, and wants the ring: the sense of the edges does not
tell the cases apart (of the 392 faces of the collection where two nested
whole circles on a plane make a ring, the stored senses are opposite in
261, equal in 26 and were not read in 105). What tells them apart is where
the image comes from: across a face that is gone.

**The fix** (`16c79a6339`, `BRepOffset_MakeOffset.cxx` alone). The images a
face is given across a tangent edge whose other face is reversed or
degenerated are noted. After the faces are intersected in pairs those of them
are taken from their face that are known to bound nothing:

- uncut, and held by this face alone;
- each wholly on the side that one new edge of the face cuts away, a new
  edge that is closed and whole -- read in the face's parameters, where the
  face keeps what is on the left of its edges: 12 points of the image
  against 48 of the new edge, the periods of a closed surface taken off;
- and closing their loop among themselves: a whole circle, or the two halves
  a sewn rim comes in.

An image that ends on other edges stays, as before. Decided where the new
edges are known, before the loops; the loops are as they were. It works at
every level: no shape of the collections moves by it.

**Cases.** `bend_past_its_radius.cpp`, by the kernel's own maker, the sheet
thickened: the three cups; the first cup sewn of three faces whose surfaces
are each turned about the axis by another angle, so that the seams of the
bend and of the wall, a cylinder, lie away from the rim's ends (70 and 200
deg, 180 and 90 deg); a bowl whose wall is an arc of radius 5, so that the
moved wall is an offset surface and the new edge a spline, 554.1948 by its
section turned about the axis; and that bowl sewn, its wall a torus whose
seam along the profile lies inside the piece of the moved wall that is cut
away (the piece from 350 to 13.86 deg, the seam at 0) and its rim in two
halves. All seven fail on `10fc40ab55` and pass (with the two slot cups of
the final form, nine). The sewn bowl is what
changed "one whole circle" into "a loop closed among themselves": the first
trial left its floor's two half circles alone. Upstream makes the cups and
gives each bowl as two shells (536.7 and 539.0). The cup by 1, within the
bend's radius: 400.6040 on both. In `run_tests.py`, the plain offset as the
program asks for it: `cup_bend2_offset_in3_past_its_bend_all_pairs`
(160.2212), `_in2.5_` (203.4181), `narrow_cup_bend2_offset_in4_` (40.8407),
`pan_bend1_offset_in3_` (122.5221), each the disk and the cylinder that are
left, and `cup_bend2_offset_in1_all_pairs` (347.3545) as before. The same
calls by `../occ-issues/models/local18_cup_offset_past_its_bend.py`: four of
four wrong on `10fc40ab55` (153.9380, 176.7146, 62.8319, 144.5133), none
now.

**The final form** (`9a31a5dbe6`, on the first; no row above changes by it).

- *The noted images go with their computation.* They are kept by maker in
  a list of the thread's own. The list is emptied when the computation ends,
  however it ends, and once more where the next one begins. In the
  collection four computations ended with images still noted (a traced
  build); without this they would have stayed for a maker that came to the
  same address.
- *A face periodic both ways* (a torus). A sample of an image is judged
  against the nearest sample of the new edge in the face's parameters, the
  periods taken off; where that nearest one is still more than a quarter
  period away in either parameter the two are not on one sheet of the face,
  nothing is said, and the image stays. No row of the collection and none of
  the 18 cases of brep-bench with a noted image comes to that (a traced
  build; the fillet, draft and boolean collections note no image at all).
- *A new edge that is no circle.* `slot_cup_bend1_in2.1` and
  `_outline_run_back`: a cup whose outline is a rounded slot -- sides 10
  long, the floor out to 1.3 from the middle line, a bend of 1, the wall at
  2.3 and up to 6, one face whose outline is one closed BSpline -- thickened
  2.1 to the inside, the outline run either way. The moved floor and wall
  meet in one closed edge, a slot with ends of radius 0.2. A shell on
  `10fc40ab55` (349.9228, its area 422.6734), the solid now, 352.5319 /
  399.6154. Upstream 8.0.1 gives no solid either: two shells, 358.0156 one
  way and 357.2316 the other.
- *To the outside*, where no face turns inside out:
  `slot_cup_bend1_out2.1` and `_outline_run_back`, 747.5411 / 807.3824 on
  `10fc40ab55` and now alike. Upstream 8.0.1 gives 757.4836 with the outline
  run one way and 758.6981 with it run the other: two different volumes for
  one solid, both wrong and both called valid.
- *The slot's sheet on Windows.* Built with MSVC the check calls the sewn
  sheet with its outline run forward not valid before anything is done to
  it (its wall face, not orientable), and so every thickening of it, at
  0.5 as at 2.1, on `52a78982a7` as on this; with the outline run back it
  is valid. On Linux the same sheet, face for face and curve for curve as
  far as the two were printed, is valid. The sheet is right on both: the
  check asks the wall's surface a step of rounding below the start of its
  outline, a periodic spline, and the kernel's evaluator answers a point
  4.4355 away there -- upstream's fault, met on Linux as well once the
  outline's knots are shifted, and mended after this fix by one of its own
  (`periodic-ends-1550`; with it the sheet is valid on Windows). The driver
  therefore asks the check of the sheet first: of a row whose sheet is not
  valid it says so, and judges the answer by its solid, its shell, its
  volume and its area.

**How often it speaks.** In the collection, 42 of the 1177 rows have such
an image; in 16 one is taken (the tube and its fillets past and at the
fillet's radius, a hair over it, the sealed ones) and in 26 none, the image
staying as before: the face has no new edge that is closed and whole, or
none that cuts the image away. None of the 16 changes its shape (faces,
shells, volume and area to four places): followed in one of them,
`tube_fillet_f3_in1.0005_hair_over_radius`, the loops had already left the
two images out and made the ring of the two new edges. In brep-bench, of
the 422 cases of the groups that reach the offset, 18 have such an image,
12 with one taken.

**brep-bench** (714 cases, the whole of it against `10fc40ab55` case by
case): 562 pass where 556 did, one more than upstream. The three cups pass,
and three plain offsets that were refused
(`offset/frustum-top-rounded-shrunk-past-its-round`,
`rounded-frustum-shrunk-past-its-rounds`, `rounded-frustum-shrunk-to-a-stub`).
`shell/rounded-frustum-hollowed-past-its-rounds` and
`shell/rounded-puck-hollowed-past-its-rounds` ended in the bench's "no
shell" and come back as solids of the volume and the area the cases state
(316.7393 and 325.3668, 957.9726 and 666.8517); the bench calls them wrong
for loops along seams that run the wrong way round in their STEP, as it
does upstream's answers to the same two and, on every kernel, those to
`shell/frustum-bottom-rounded-shelled-open-past-its-round` and
`puck-bottom-rounded-shelled-open-past-its-round`. No other case changes.
The final form gives the same table, case by case (one case at the time
limit under load, passed when run alone). Those four cases were right as
solids and wrong as files: with the STEP writer's fix
(`../exchange/README.md`, "The outline of a round on a left-handed torus")
they pass, 567 in all (`../brep-bench/README.md`).

**Not made, before as now.** The same profile pushed straight, 10 long, by
3: the moved floor and wall meet in a line, the loops are of several edges
each, and the rule leaves them alone. Thickened it is a shell that is not
valid, 15 faces with the fork and 13 with upstream (the driver's OPEN row,
which fails the day the answer is right). Offset, upstream gives the two
rectangles, 100, and the fork two shells of four faces, 120, valid:
`../occ-issues`, local19. With only the faces beside each other intersected
(the program's default) the cup by 3 is two shells, 201.0619, on upstream
and on the fork alike.

**Validation** (on Linux, kernel `10fc40ab55` with the final form
`9a31a5dbe6`, in Thundereal's build `6d37899704`): thickness 1177 as before and the five new rows, fillet 1022
and 1 expected failure, draft 105, boolean 144; against `10fc40ab55` no
other line of the four (boolean's lines carry their times; without them
none). The corpus at levels 0 and 5: no line differs from `10fc40ab55`.
The driver: 12 rows pass and the OPEN row is as it was. `abi/symbols.py`
on the libraries with this and the STEP writer's fix: upstream exports
83784 symbols, the fork lacks 1 (none strong) and adds 716, the same line
as `10fc40ab55`; `abi/layouts.py`: 61 headers, 4765 records, none differs.
No header is touched. With both fixes (`70d291aef7`), on Linux: the
program's Python suite, 671 parts and 7481 tests, none failing; the sweep
(`sweep/`), 929 runs, no line differing from `10fc40ab55`; the probe
(`probe/`), 22 shapes, no line of any shape differing. On macOS: this
driver and the STEP writer's, thickness 1182, fillet 1022 and 1 expected
failure, draft 105, boolean 144, and the program's Part, PartDesign, PMI
and export suites. On Windows (MSVC): the kernel's C++ tests, 1738 passed
and 8 skipped; thickness 1182, fillet 1428, draft 105, boolean 144; the
program's Part (656), PartDesign (1115), PMI (327) and three export
suites; of this driver the seven cups and bowls and the slot run back
pass, and the two rows of the slot run forward have every figure right on
a sheet the check there calls not valid (above). No time was taken: the
rule's work is done only where an image was noted.

![the cup's sheet](pictures/sec126_cup.png)
![thickened by 3, before: a shell, the floor a ring](pictures/sec126_cup_in3_before.png)
![thickened by 3: one solid](pictures/sec126_cup_in3.png)
![the sewn bowl thickened by 3, before](pictures/sec126_bowl_in3_before.png)
![the sewn bowl thickened by 3: one solid](pictures/sec126_bowl_in3.png)

## A piece that begins at its surface's first parameter (every level, 2026-12-31, sec 127)

**The symptom.** A quarter of a torus of 20 and 5, offset 1 outward with every
pair of faces intersected and the Intersection join: "done", and no shape. A
half, three quarters: a scrap of 26.1286, not valid. 3779.35, 7332.41 and
10885.47 are due and are what upstream 8.0.1 gives; OCCT's own
`tests/offset/shape_type_i/C1` is the quarter. Found by running that suite's
offset group on the fork (register 1596): the collections had no such piece.

**The cause.** `737eb09241` (2026-10-02) prolongs a circle's pcurve on a
sphere as the circle runs, and holds the stretched edge to the pcurves' first
and last parameters where those are finite, since past a prolonged pcurve
there is none (`BRepOffset_Inter2d`, ExtentEdge). But those are finite for
every line and circle in a surface's (u, v), by the surface's bounds; so no
edge on a periodic curve was stretched past a surface's first parameter any
more. A piece of a torus begins there: the offset of its face never reached
the offset of the plane at its end.

**The fix** (`15eb04ae62`, `BRepOffset_Inter2d.cxx` alone). The edge is held
to that range only where a pcurve was prolonged on a sphere.

**The rows.** `torus20_5_turn90|180|270_offset_out1_join`; by hand, the slice
at each end taken straight, 2 pi^2 20 6^2 a / 360 + 2 pi 6^2 = 3779.25,
7332.31 and 10885.37, the kernel's figures 3e-5 more since the slices follow
the ring. `pipe_bent_between_straights_offset_out1_join`, pi 6^2 (62 + 10 pi)
= 10565.0924, and `cylinder_quarter_offset_out1_join`, 494.6225, were right
and are held. Inward and with the Arc join none of them differed.

## A shape of planes alone, a face off its own offset (every level, 2026-12-31, sec 128)

**The symptom.** A prism of an L, the wall of its notch moved 5 and the rest
1, the Intersection join: 343 for 441. A prism with a dovetail notch whose
mouth closes: 213.6143 for 216.363; moved further, with two steps, with two
notches that close: "done", and no shape. 18 cases of OCCT's
`tests/offset/shape_type_i_c` and 9 of `shape_type_i_c_multi`, every one
right upstream.

**The cause.** The pieces of an enlarged offset face are made in two ways.
Of a shape of planes alone, with the Intersection join, upstream's
`BuildSplitsOfExtendedFaces` makes and chooses them, and a face there may
stand off the place of its own offset altogether and rightly: beside a notch
that closes, or where a neighbour is moved further than it. Of any other
shape the loops make them, and there `6eb5f7566e` (2026-10-31) drops a piece
that lies off its face's own offset (`PiecesOnTheFace`: a step cut off a
cylinder's side, the piece under the step, sec 37). It dropped them after
either way. Measured with a switch for each of that commit's three parts:
this one alone is the cause.

**A second rule, which the first had hidden.** With the first rule off there,
a box's top in nine faces in one plane (OCCT's `shape_type_i_c_multi` B4:
cut at 4 and at 6 both ways), eight moved out by 1 and the middle one told
to stay, came out 600 for 596 and valid; the middle by 0.5, 600 for 598; the
middle and a corner staying, 584 for 580. Upstream is right on all three,
and so was the fork with the first rule on, which dropped the neighbours'
pieces over the middle as lying off their own faces. The cause is older:
`c13b1e5540` (2026-10-02, sec 18), its block in
`BRepOffset_Inter3d::ConnexIntByInt` by which, of two faces meeting at a
vertex alone, one on the plane of a face the other is cut by already takes
that edge and is not intersected. The loops need that -- a second edge on
the same line leaves no wire closed (a box fused of two, a piece of its top
removed). The splits want every pair of faces that meet intersected itself.
Found by halving over the fork's commits with the first rule off (right at
that commit's parent), and by a switch for each of its parts.

**A third rule, which the second had hidden.** With those two off, a U in
bands (OCCT's `shape_type_i_c_multi` B9: each side face split in four along
its height), one band's outer faces moved by 3 and its inner ones by 2, was
not made at all, and with the first rule alone off its volume was 16 for
584. The cause is the same commit's other part in the same function: at a
vertex where the faces otherwise share edges, a face that only carries on,
in its own plane, a face the other meets along an edge is not intersected
again. Each of the two rules mended what the other broke on the loops' way;
on the splits' way either one alone leaves a case wrong (the second alone,
B9; the third alone, the top in nine faces), and with neither all are right.
Found by a switch for each of that commit's parts.

**The fix** (`2e90d0068b`). Where the splits make the pieces none of the
three rules acts. `ConnexIntByInt` keeps upstream's arguments and is told
which way it is by a flag of the thread, said by `BRepOffset_MakeOffset` for
the length of the call (`BRepOffset_BySplits.pxx`, a private header).

**The rows.** `prism_dovetail_notch_offset_out0.6|1.2_join`,
`prism_two_steps_offset_out2_join`, `prism_two_notches_offset_out1.5_join`,
`prism_slanted_step_offset_out3_join`, the values the tests' own; and the
kernel's rows of `offsets_of_faces.cpp`, where faces are moved each by its
own value, which the program's Python does not reach with every pair of
faces intersected: the L (441), a thin L (60), a slanted step with its inner
edges removed (504), a T on a plate with four faces moved (640, 890, 1392).
All six failed on `456879b774`. And the top in nine faces
(`top_in_nine_...`): eight by 1 and the middle staying (596), the middle and
a corner staying (580), the middle by 2 (604) and by 0.5 (598). These four
pass on `456879b774`; three of them fail where the first rule alone is taken
off. And the U in bands, made without the data file (`u_split_...`): the
band's outer faces by 3 and its inner by 2 (584), all eight of the band by 2
(544) -- neither made on `456879b774` -- and two bands that overlap, by 3
(499). `c13b1e5540`'s own shape, the box fused of two with each of its faces
removed in turn, both ways, the intersection on and off, gives line by line
what it gave (176 answers at levels 0 and 5).

**What is not made.** The same prisms with one far edge rounded are no
shapes of planes alone and go by the loops. Nobody makes them: upstream ends
"done" with no shape on the seven tried, and without the rule four of them
came out valid and wrong (the L 367.62 for 437.62). The rule stays there;
the two last rows of the driver ask for the right volume or "not done"
(register 1605).

**What the fix loses.** One answer that was right, in a case no program of
ours comes to. OCCT's `shape_type_i_c_multi` B7 is a plate whose top lies in
strips in one plane, the strips moved by different values; the suite marks
it as a known problem, and upstream has none of its 14 operations right.
With faces 7, 8, 10, 12 and 13 moved by 1, 3, 3, 3 and 1 the fork was right
on `456879b774`, area 424 and volume 244; with the fix it gives upstream's
answer, 392 and 260, and valid. The other 13 ended "done" with no shape on
`456879b774` and are upstream's shapes now, valid, every one with a wrong
volume: 252 for 244, 276 for 244, 292 for 268, 292 for 276, 316 for 292, 244
for 236, 300 for 292, and with all the rest moved by 1 as well 770 for 766,
768 for 752, 786 for 776, 796 for 784, 660 for 656, 792 for 786. Measured
with a switch: the first rule alone decides it, the other two change
nothing here. With the first rule back over the splits that one answer is
right and the 13 are refused, and 37 right answers of seven other cases of
that folder are lost again (B6 12 of its 46, B8 2 of 3, B9 3 of 4; A3, A5,
A6 and A7 the rest). "Neighbours in one plane moved by different values"
does not tell them apart: that holds in every operation of B6, B8 and B9
too. So the rule stays off there, and B7 is open as it is upstream. The
program's one call that gives each face its own value, `Solid.offsetFaces()`,
does not intersect every pair of faces and so never goes by the splits; a
Thickness or a 3D Offset has one value, and the kernel's own inner builds
hand on only the values they were given (read in the code, seven places).

![each shape with the moved faces in magenta, the answer before and now](pictures/sec128_planes.png)

**Beside upstream.** `../flat/`: 680 made cases on 34 solids of plane faces
alone, 320 of them with an exact volume got another way. None that upstream
has right is wrong with the fix.

## A face of most of a turn is not taken round a whole turn (every level, 2026-12-31, sec 129)

**The symptom.** Three quarters of a slice of a torus whose tube is as wide
as its ring (10 and 10, the slice from the equator up to 45 degrees), offset
1 outward with the Intersection join: refused, 8951.52 is due. Its two end
faces removed, a wall of 1 outward: refused, 993.90 is due. OCCT's
`tests/offset/shape_type_i/F9` and `faces_type_i/K8`, right upstream.

**The cause.** `79eb149f50` (2026-10-31, #521, sec 38) takes the Intersection
join's offset face that covers more than half a turn round by half of what
it leaves free each way: a three-quarter cylinder on a box's edge meets the
walls' offsets 19.5 degrees past its ends, and the tenth it had reached 9.
Half each way is a whole turn, a closed face, and with it this torus piece
is refused. Why the closed face fails there is NOT traced: the same slice of
a torus of 20 and 5 is right with it and without.

**The fix** (`cc5e1690f0`, `BRepOffset_Tool.cxx`; the mode's comment in
`BRepOffset_Tool.hxx`). 0.45 of what the face leaves free each way, the
factor a sphere turned off its pole has: 40.5 degrees for the three-quarter
cylinder, and never a closed face.

**The rows.** `torus10_10_slice45_turn270_offset_out1_join` and
`torus10_10_slice45_turn270_ends_out1_join`; #521's six rows are held.
Moved besides: three quarters of a ball offset 1 outward, not valid at
13572.05 before, is refused (a TODO of the same tests).

## Done, and no shape (every level, 2026-12-31, sec 130)

**The symptom.** `MakeOffsetShape` ended with `IsDone()` true and a null
`Shape()`: the last lines, upstream's, are "done" where the shells came to
nothing. A caller that asks `IsDone()` alone holds nothing; the program's
`makeOffsetShape` said "Null shape" and nothing of a refusal. Fifteen of
the 30 cases of `shape_type_i_c` that need no data file ended so on
`456879b774`, and the quarter torus and the torus slice of sec 127 and 129;
upstream ends so on the prisms with a far edge rounded.

**The fix** (`41d33221d7`, `BRepOffset_MakeOffset.cxx` alone). Not done, with
`BRepOffset_UnknownError` where no error was set. A thick solid went on with
the null shape to its own "not done" a few lines further, and ends at once
now with the same error.

**The rows.** `l_notch_wall_5_rest_1_far_edge_rounded_or_not_done` and
`thin_l_notch_wall_3_rest_1_far_edge_rounded_or_not_done` of
`offsets_of_faces.cpp`: the right volume, or not done; "done" with no shape
fails.

## A piece of a moved face beyond the line two offsets meet in (level 5, 2027-01-01, sec 131)

**The symptom.** An open sheet -- a floor, a bend of inner radius 2, a wall,
the profile pushed straight 10 long -- offset to the inside of the bend by 3,
more than the radius, every pair of faces intersected, the Arc join
(`../occ-issues`, local19). The moved floor and the moved wall meet in a line
and end there: two rectangles, 3 x 10 and 7 x 10, area 100. The fork gave
four faces in two shells, area 120, valid: each moved face ran on past the
line as a flap 1 wide. Upstream 8.0.1 gives the 100.

**The cause, traced.** Per moved face the end edges are cut at the new line
and both pieces of each are kept (the fork's loops keep every piece of a cut
edge), and the loop search closes every wire it can whatever the edges'
senses. Two wires come out that share the new edge: the right rectangle, and
the flap beyond. Upstream's loops walk each edge once in its own sense, so
only the first closes there. A rule about the senses was tried first and was
no mend: 19 rows of this suite hold right answers built of such wires.

**The fix** (`ef9b64d545`, `BRepOffset_MakeOffset.cxx` alone, right after
the loops; fix level 5, the Arc join). Of a moved face the loops built in several pieces, a
piece is taken away when

- it hangs: it has an edge no other piece of any moved face runs along; and
- it is too near: at a point inside it and at points over it, five at the
  least, each point's foot on another moved face's surface lies in that
  face, nearer than that face is moved, on the side that face is moved to
  (slack: ten times the tolerance, 1e-6 at the least).

Never all pieces of a face. The face's own offset is not asked, nor a face
that is taken out and not moved. It is a truth of the offset and no rule
about senses: no point of an offset lies in the room another face's move
sweeps. Where a piece was taken and the answer is done and not valid, the
answer is refused.

"Hangs", because on a solid the pieces beyond mostly close into a lump of
their own, which the kernel takes away whole for being inside out; with some
of the lump's faces gone the others would hang. "On the side that face is
moved to", because a sheet is moved to one side only and the back of another
layer of it takes no room: asked on both sides, one of two right pieces of a
wall went, and the shell left was valid (the row
`wall_finger_and_back_out2`).

**The rows.** `pieces_beyond_the_offset.cpp`, by the kernel's own maker:

| row | before | after |
|---|---|---|
| `straight_bend2_in3` | 2 shells, 4 faces, 120.0000, valid | 1 shell, 2 faces, 100.0000 |
| `straight_bend2_in3_level4` | 120.0000 | the same: no old document moves |
| `bend_and_wall_gap0.003_in3`, `..gap0.3_in3` | 150.0300, 153.0000 | 140.0300, 143.0000: the true pieces, just over the offset from the other wall, stay |
| `wall_and_finger_out2` | 2 faces of 105.3590 on the wall's plane | the same |
| `wall_finger_and_back_out2` | 2 faces of 105.3590 | the same |
| `stair_of_10_in3` | 11 shells, 51 faces, 2465.3982 | 1 shell, 31 faces, 2265.3982 |
| `dumbbell_skin_in1.5` (OPEN) | 416.3321, wrong | the same: its pieces beyond are closed in by others |
| `straight_bend2_thick_in3` (OPEN) | a shell that is not valid, 15 faces | refused; one solid of 381.4159 is due |

In the program: `everyday/`'s box with its uprights rounded by 2 and a
thicker wall (PartDesign Thickness) is made, 1981.663706, where it was
refused; 39 of the 77 are right now.

**What is not made.** The two OPEN rows. With the Intersection join nothing
changes: there the face the offset turns inside out stays, and the answer
without the strips is wrong another way. The thickened sheet's end walls
are built edge by edge and overlap.

![the straight bend offset past its radius](models/pictures/straight_bend_offset_past_its_radius.png)

## Two cuts as near as each other on a removed face (every level, 2027-01-01, sec 132)

**The symptom.** A capsule -- a cylinder of radius 5 and height 10 with half
a ball on it -- its dome removed, a wall of 1 inward, the Intersection join:
276.4602, valid, where the wall led on into the dome gives 389.5575 (by the
formula, and upstream's answer). The wall ended below the dome's edge.

**The cause, traced.** The offset of a face beside a removed face cuts that
face's surface twice, as far from their common edge on either side: the
capsule's wall cuts the dome's sphere in a circle in the dome and in one as
far below the edge; a box's wall cuts the cylinder of a round in a line on
the round and in one inside the box. Of the blocks of section the one
nearest the common edge is kept; of two as near as each other the first
found was, or the one nearest the face that stays (sec 16's rule, right
outward and left so).

**The fix.** Inward the tie goes to the block on the removed face itself
(`BRepOffset_Tool.cxx`, the choice of blocks; the face is handed over by a
private header, `BRepOffset_SectionTie.pxx`). A tie is two distances within
1e-6 of each other, relative from 1 on.

**The rows.** `capsule_dome_join_in0.3`, `..1`, `..2` by the formula, and
`bulletsplit_seam_f2_join_in`, which held the wrong 69.8169 and asks
113.1809 now (the formula's; sec 133 for the Arc join's row beside it).

## The wall runs up to a curved opening (every level, 2027-01-01, sec 133)

**The symptom.** A cylinder 10 by 20, its rim rounded 2, the top and the
round removed, a wall of 1 inward, the Arc join: 1370.9176, valid, where the
wall led on up to the round gives 1401.5211 -- which is what "open here"
means, and what upstream makes. Since the tubes went on curved removed faces
too (sec 60) the wall beside a removed round ended at the round's edge,
rounded off inside the part.

**The fix** (`BRepOffset_MakeOffset.cxx`, `ToContext` and `MakeThickSolid`;
inward, the Arc join). Where the removed faces are curved and the offsets of
the faces beside them, led on along their own surfaces over the edges they
share smoothly, reach the removed faces at every such edge, no edge has a
tube: the offsets are carried on to the removed faces as at any other edge.
Whether one reaches is found by geometry before anything is built
(`IsReachedLedOn`): from points of the edge the offset surface is walked
across the edge in steps of an eighth of the wall, up to 25 walls far; it
reaches where it passes through a removed face, and does not where the
surface ends or where it comes nearer than the wall to another face that
stays. All edges or none, for each piece of the part as it is made. Beside
a removed plane the tubes stay. Where the answer so made is no sound solid
that opens through the removed faces, it is made once more with the tubes:
what had an answer keeps one.

A box 20 x 14 x 10, one upright edge rounded 5 and the round removed: the
two walls reach the round while they are thinner than 0.293 of its radius
and meet each other first from there on, where the round keeps its tubes --
the form of the rim changes between a wall of 1.46 and one of 1.47.

**Where the right cut is not there.** A plate 30 x 30 x 5 with a boss of
radius 6 and height 8, the foot rounded 2 -- a hollow round -- the boss's
side removed. The round's offset, led on up over the edge, meets the side a
wall and a half above it: 1183.4885 at wall 0.5 and 2272.0662 at wall 1,
reckoned in the plane through the axis. But it cuts the side's cylinder as
far below the edge too, inside the round's own wall, and that cut alone is
found: one block of section, the wrong one (traced; why the cut above is
not found was not -- the offset face would have to be carried on 37 degrees
round the tube to hold it at wall 0.5), and the wall was cut off inside the
boss, valid, 1146.2603 and 2163.2018. Found by this suite's probe
once its judge was taught the rule. So: where, at an edge the offset face
and the removed face share smoothly, no section made for that edge comes to
the removed face itself, the attempt is dropped and the answer made with the
tubes, as before -- 1172.0148 and 2245.1484. A truth of the shape: a cut
back along the face that stays is never where the wall led on ends. The
pocket with a hollow round at its floor, its side removed, is the same
inside out.

**The rows.** In `run_tests.py`: the rim (`rim_round2_in0.5`, `..1`, `..1.5`,
and outward with its tubes), the capsule's dome with the Arc join, the box
with one round of 5 or 2 on both sides of the change (`box_round5_in1.46`,
`box_round5_in1.47_tubes`), turned and placed, four rounds of two radii
removed in one go, a prism on twenty sides, a half ball's flat (a plane: the
tubes), and the boss and the pocket with their rounds at the foot, the top,
the floor and the mouth, each by the tubes' figures. Three rows that held
the tubes' answer ask the wall led on now: `nurbs_capsule_f2_in0.5`
(216.6554, now 232.5614), `bulletsplit_seam_f2_in` (97.2749, now 113.1809)
and, by sec 132, `bulletsplit_seam_f2_join_in`.

**The probe.** `probe/probe.py` reads an Arc answer by random points, and
its judge knew the tubes alone. It is taught the rule from the shape, by a
walk of its own: where every smooth edge of a curved removed face is led on,
a point is wanted in the wall when it is nearer than the wall to a face that
stays or to one carried on, and the run is marked "led on". 21 of its 1792
runs move, each to the figure of the wall led on, reckoned apart from the
kernel by cuts of flat faces in a plane of symmetry (`probe/two_walls.py`;
the tubes' figure and the other, to four decimals):

| the probe's run | before | now | tubes | led on |
|---|---|---|---|---|
| `capsule` face 2, wall 0.5 and 1, Arc | 216.6554, 411.0952 | 232.5614, 446.1062 | 216.6554, 411.0952 | 232.5614, 446.1062 |
| the same, Intersection (sec 132) | 189.1974, 333.0088 | 232.5614, 446.1062 | | 232.5614, 446.1062 |
| `cyl_top` face 2, `cyl_both` faces 2 and 3, wall 0.5 | 508.3429, 484.6223 | 539.1999, 515.4793 | 508.3429, 484.6223 | 539.1999, 515.4793 |
| `box_top1` face 3, `box_top2` faces 3 and 7, wall 0.5 | 1000.1748, 988.4253 | 1015.6837, 1003.9342 | 1000.1748, 988.4253 | 1015.6837, 1003.9342 |
| `box_upright4` faces 3, 4, 8, 9, wall 0.5 and 1 | 975.2276, 1860.3765 | 983.5595, 1877.4898 | 975.2276, 1860.3765 | 983.5595, 1877.4898 |
| `lbracket` face 3, wall 0.5 | 810.2448 | 818.4573 | 810.2448 | 818.4573 |
| `wedge_fillet` face 3, wall 0.5 and 1 | 760.8977, 1442.5381 | 771.3500, 1463.8335 | 760.8977, 1442.5381 | 771.3500, 1463.8335 |
| `boss_fillet` face 7, wall 0.5 and 1 | 1172.0148, 2245.1484 | the same | 1172.0148, 2245.1484 | 1183.4885, 2272.0662 |

The last line is the boss: led on by the shape, the tubes by the kernel, and
the judge says so (two runs wrong at the lips).

**What is not made.** The boss's and the pocket's wall led on (the offset
face would have to be carried on as far as the walk says). A hollow round
beside a removed plane: its offset carried on does meet the plane again, and
it keeps its tubes as every face beside a removed plane does. The box with
the Intersection join (533.3098 for 542.0983).

**Stopped by the user.** Where the wall led on gives no sound answer the
thick solid is made once more with the tubes, and that second pass has no
progress range: no one can stop it. Stopped in the first pass, it is not
begun: no answer, `BRepOffset_UserBreak`. `stopped_by_the_user.cpp`, by the
kernel's own maker: the boss's side removed 0.5 inward, the indicator saying
stop from the 0th, 1st, 5th and 25th time it is asked -- answered 1172.0148
all the same before. Asked of the new pass alone: the maker's older attempts
go on after a stop as they did (the capsule is answered, stopped or not).

![the wall up to a curved opening](models/pictures/wall_up_to_a_curved_opening.png)

## A cut back along the face that stays, the Intersection join (level 5, 2027-01-01, sec 134)

The boss of sec 133 with the Intersection join: the same single cut back
along the round, and no tubes to go back to -- 1146.2603 and 2163.2018,
valid and wrong, before sec 133 as after it; the pocket with its floor
rounded, 1440.0571 and 2741.3175. From fix level 5 the Intersection join
inward gives no answer where an offset face is cut so
(`BRepOffset_Inter3d.cxx`, `ContextIntByInt`, by sec 133's test;
`MakeThickSolid`). Upstream refuses the boss in both joins.

**The rows.** `boss_foot_round2_side_join_in0.5_refused`, `..in1_refused`,
`pocket_floor_round2_side_join_in0.5_refused`, `..in1_refused`, at level 5.
Below level 5 the wrong answer stays: an old document keeps its shape.

## A wall as thick as a round (level 5, 2027-01-01, sec 135)

**The symptom.** A box 20 x 14 x 10 with its four uprights rounded 2, the
top removed, a wall of 2 inward: the wall is as thick as the round, the
round's offset is a line, and the hollow is the sharp box 16 x 10 x 8 --
1485.6637, the part less 1280. Refused with the Arc join at every level,
where 1.9 and 2.1 are made; refused so at level 5 for each of the ten faces
of that box, for six of the seven of a box with one upright rounded, and
for each of the 18 of one with its bottom edges rounded too.

**The cause**, three things in `BRepOffset_MakeOffset.cxx`, traced on the
box with one and with four rounds:

1. Sec 106 gives the two long edges of a face that the offset shrinks to a
   line one image. It took a face for such where it has two edges and no
   more, which is the cup's bend: a whole ring. A round between two flats
   has four, the two arcs at its ends besides, and each of those shrinks to
   a point.
2. `ToContext` leads the faces beside a removed face on to it, the shrunk
   round among them. Its offset face has no surface to lead on: the
   extension threw (a curve of no length), and the whole answer went with
   it.
3. The ends of the second long edge were bound to the ends of the first
   one's image without asking anything. At the corner of a box that gave
   the floor's offset a vertex 2.8 away from where it lies, with a
   tolerance of 2.8.

**The fix** (`longEdgesOfVanishedFace`, `MakeOffsetFaces`, `ToContext`; the
Arc join, from fix level 5). An edge of the shrunk face whose points, moved
by the offset along the face's normal, fall in one point is no long edge,
and the face may have any number of them beside its two long ones. Not
where such an edge is one a tube would be built round -- see the L below.
`ToContext` passes the shrunk face over. The ends of the second long edge
are bound only where the kernel binds the ends of any tangent edge: all the
edges at the vertex tangent, or the offsets of the faces round it meeting
in one point.

| The box 20 x 14 x 10, rounds 2, wall 2 inward | Before | Now |
|---|---|---|
| four uprights rounded, the top (or the bottom) removed | refused | 1485.6637 = the part less 1280 |
| a side 14 wide removed (two rounds beside it) | refused | 1723.3628 = the part less 1080, plus 12 pi |
| a side 20 wide removed | refused | 1651.3628 = the part less 1152, plus 12 pi |
| one upright rounded, the top removed | refused | 1511.4159 |
| the side beside that round | refused | 1730.2655 |
| the side away from it | refused | 1639.4159 |
| uprights and bottom edges rounded (ball corners), the top removed | refused | 1432.6489 = the part less 1280 |
| four uprights rounded, one of the rounds removed | refused | 1805.6637, sealed: the part less 960 |

![the box cut through, before and after](models/pictures/wall_as_thick_as_a_round.png)

The figures are the part less the sharp hollow, by hand; where a side is
removed the wall keeps its thickness round the end of each round beside
it, a quarter of a tube of radius 2 and 6 high, 6 pi each (the tubes stay
beside a removed flat face, sec 133). The
probe's judge agrees on the same shapes: 132 runs with the Arc join at 2
inward and outward, 38 of them moved from refused, no point wrong and no
point at the lips wrong (`probe/probe.py` over these shapes). The box
turned 17 degrees about z and 31 about the diagonal of x and y and moved
off the origin gives the same figures: no seam or axis helped.

A round removed where the wall is as thick as the round: the two walls
beside it meet in a line, nothing is left to open, and the answer is the
part with the hollow closed (two shells), as sec 100 says for the wall
thicker than that. Four vertices of that hollow carry a tolerance of
0.001, on its top and bottom edges 2 from the corner; so does the one such
answer the kernel made before (the box with one round); where from was not
traced.

**Every answer made before is the same.** The probe's 22 shapes, every
face, four walls, both joins, at level 5: 1474 of 1792 runs made before,
all 1474 with the same volume (to 1e-6), the same number of faces and the
same largest vertex and edge tolerance. The shapes above, the cup of sec
106 and the L below at six walls: 509 of 792 made before, all the same; 62
from refused to made, none invalid, none made before and refused now.
Level 0: 232 runs on those shapes, none moved.

**The Intersection join.** The rule for the end arcs is the Arc join's
only. With the Intersection join a shrunk round stays in the construction
as a face of no area, and what comes of it hung on which corner it was:
of the four rounds of the box, each removed in turn, one was made and its
three mirrors refused, on each of two runs (pieces appeared beside the rounds at
x = 20 and not beside those at x = 0; not traced further). An answer that
hangs on which of four like corners it is has no place: all four are
refused, as they are at 1.9 and 2.1. The runs with that join that are one
shell come out at the Arc join's figures (the top removed: 1485.6637).

**The inner round of an L, outward.** An L 20 x 20 x 10, its arms 8 wide,
with its inner corner rounded 2, 2 outward: the round shrinks to a line again, but the
arcs at its ends are edges a tube is built round, and with one image for
the long edges those tubes were faces of no area -- 2996.6462, invalid.
No image there, and the L stays refused as before, at every face and with
both joins, at level 0 and 5.

**A hair either side.** The round counts as shrunk to a line within the
kernel's tolerance of its radius (1e-7). Sampled from 2 - 0.001 to 2 +
0.001 inward, 19 walls, the top, a side and a round removed, one round and
four, 114 runs: the only ones that changed are ten at the walls of 2 and of
2 + 1e-7, made now. At 2 + 1e-7 the hollow's corner edge is the image of
one of the two long edges, which lie 1.4e-7 apart there: the volume comes
out 2.2e-5 off the figure by hand with four rounds and the top removed,
2.8e-6 with one, 1.4e-5 with four and a round removed. From 2 - 0.0005 to
2 - 1e-7 and at 2 + 1e-6 the top stays refused as before; nothing in the
window is invalid, and nothing was made before and is refused now.

**The rows.** `box_round2_four_uprights_{top,bottom,side_beside_two_rounds,long_side_beside_two_rounds}_in2_wall_as_round`,
each with `_off_the_axes` and, below level 5, `_refused_level4`;
`box_round2_one_upright_{top,bottom,side_beside_the_round,side_away_from_it}_in2_wall_as_round`;
`box_round2_ball_corners_top_in2_wall_as_round`;
`box_round2_four_uprights_round_<x>_<y>_in2_sealed` for each of the four
rounds, with `_off_the_axes` and `_join_refused`;
`box_round2_four_uprights_top_join_in2_wall_as_round`;
`ell_inner_round2_wall_out2_level0_refused`, `..level5_refused` and the
two with `_join_`. 22 of them fail on the kernel before.

**Left.** Bottom edges rounded with the uprights sharp: the rounds mitre at
the corners, the wall's long edge is the whole side and the floor's is
shorter by the rounds, so the two have no one image; refused at 2, made at
1.9 and 2.1 -- sec 136. The bottom rounds of the box with ball corners,
removed: refused at 2 and 2.1. The L outward, above.

**The cost** is measured with sec 136, under it.

## A wall as thick as a round that mitres with the next (level 5, 2027-01-01, sec 136)

**The symptom.** The box 20 x 14 x 10 with its four bottom edges rounded 2
and its uprights sharp -- the rounds mitre at the corners --, the top
removed, a wall of 2 inward: refused after sec 135 as before it, where 1.9
and 2.1 are made. Each round shrinks to a line as in sec 135, but its two
long edges differ in length: the wall's runs the whole side, past the rounds
at either end, and the floor's ends at them. The two do not run alike and
get no one image.

**The cause** (traced on that box). Every face of the answer is built, and
right: four walls, the floor, the rim. But the wall's offset and the
floor's each keep their own edge along the line the round shrank to -- two
edges on one line, from the same corner to the same corner once the walls
beside them have cut both -- and the shell is open along the four bottom
edges of the hollow.

**The fix** (`BRepOffset_MakeOffset.cxx`: `isMitredVanishedRound`,
`sewAlongShrunkRounds`, `MakeShells`; the Arc join, from fix level 5). Where
the offset faces are made the line of each such round is noted: a face of a
cylinder that the offset shrinks to its axis, with two straight edges along
the axis of different length and no other edge that a tube is built round
(the L of sec 135 is none: its long edges are alike, and the arcs at its
ends get tubes). Where the shells are made, the edges held by one face
alone that lie on a noted line are sewn, the two on a line made one
(`BRepBuilderAPI_Sewing`, which the maker already uses for thick solids),
with a tolerance of twice the largest among those edges and their vertices
-- 5.6e-7 on the box -- and no wider. The sewing is held to those lines:

- a face that the sewing made again must touch one of those edges;
- none of them may be left with one face;
- every other edge with one face must be the same edge after as before.
  (There are such edges, and rightly: the rim of an opening, which the
  part's own faces come to later, and the offset of a face that its
  neighbours' offsets have passed, which lies loose among the faces until
  the shells are chosen.)

Otherwise nothing is taken from the sewing and the answer is refused as it
was; so too where the sewing throws. An answer that was sewn is given only
where it is a sound solid, valid and passing through itself nowhere
(`IsSoundSolid`, as `MakeOffsetShape` ends; an answer that cannot be looked
at is none).

| The box, bottom edges rounded 2, wall 2 inward | Before | Now |
|---|---|---|
| the top removed | refused | 1464.6962 = the part (2744.6962) less 1280 |
| a side 14 wide removed | refused | 1696.1121 = the part less 1080, plus 10 pi |
| a side 20 wide removed | refused | 1642.9616 = the part less 1152, plus 16 pi |

![the box cut through, before and after](models/pictures/wall_as_thick_as_a_mitred_round.png)

By hand as in sec 135: the part less the sharp hollow, and where a side is
removed, the floor keeps its thickness round the end of the round below the
opening, a quarter of a tube of radius 2 along that edge. With the
Intersection join the same figures. The probe's judge on these shapes
(`probe/probe.py`, the Arc join, 2 inward and outward, 132 runs): the five
runs above moved from refused, 400 points each and the points at the lips,
none wrong; nothing else moved. Every answer made before sec 136 is the
same in volume, number of faces and largest vertex and edge tolerance: 1474
of the probe's 1792 runs, and 571 of 792 on the shapes of sec 135 and this
one at six walls, where 10 moved from refused to made (these five, both
joins), none is invalid and none went the other way. At level 0 nothing
moves (232 runs).

**Small edges stay.** The tolerance of the sewing is that of the two edges
it is for, and cannot take a small edge elsewhere. Two parts with an edge
of 0.01 near a corner, the top removed, 2 inward, both refused before:

- one upright edge chamfered by 0.01. The chamfer's offset is passed by
  the walls' and lies loose among the faces until the shells are chosen;
  1464.695747, the part less 1280 to 1e-6, and the chamfer's end, 0.01414
  long, is the shortest edge of the answer as of the part;
- a step of 0.01 in one wall from the height 2.3 up. The step's inner edge
  gets a tube, which the hollow's wall runs into 0.2 under the step (the
  close-up in the picture); 1464.401474, the figure by hand to 1e-6 (the
  box less the step's 0.01 over its height and less the sliver between the
  wall and the tube), and the step's edges of 0.01 are in the answer.

**What the names do.** A program finds a face or an edge of the answer
again by what the maker says it came from (`Generated`, `Modified`), so the
sewing tells the maker's images what every face and edge became.
`names_at_a_shrunk_round.cpp` asks the kernel's maker at walls of 1.9, 2
and 2.1 (the top removed):

| | 1.9 | 2 | 2.1 |
|---|---|---|---|
| each flat that stays generates | one face | one face | one face |
| the removed face is modified into | | one face, the rim | |
| each round generates | one face, the hollow's round | nothing | nothing |
| the faces of the two flats beside a round share | no edge (the round's face lies between) | one edge, the hollow's bottom edge, 16 or 10 long at z = 2 | one edge, 15.8 or 9.8 long at z = 2.1 |

A tangent edge generates nothing at any wall, before this as after: the
two long edges of a round are found by the faces that hold them. At 2 the
two long edges of 1.9 have become one, the edge between the faces of the
two flats -- which is how 2.1 has it.

In the program (`fillet_after_thickness.py`: a PartDesign Thickness on the
box, the top open, then a Fillet of 0.05 on one edge of the hollow, the
wall changed under it): put on the upright edge where two walls of the
hollow meet, the fillet stays on that edge from 1.9 to 2 to 2.1 and back
to 2 and 1.9. Put on the hollow's bottom edge at 2, it stays on it at 2.1
and back at 2; at 1.9, where that edge is not there (the hollow has a round
of 0.1 between two edges), the fillet gives no answer and says "missing
reference"; back at 2 it is on its edge again.

**The rows.** `box_low_round2_{top,side_above_a_round,long_side_above_a_round}_in2_wall_as_round`,
each with `_off_the_axes` and, below level 5, `_refused_level4`;
`box_low_round2_top_join_in2_wall_as_round`;
`box_low_round2_bottom_in2_refused`, `box_low_round2_round_in2_refused`;
`ell_inner_round2_face<n>_out2_refused` and `.._join_refused` for each of
the L's nine faces; `box_low_round2_upright_chamfer0.01_top_in2`,
`box_low_round2_wall_step0.01_top_in2`. The kernel's rows of
`names_at_a_shrunk_round.cpp` and the program's of
`fillet_after_thickness.py` are run by hand (their headers say how).

**The cost** of secs 135 and 136 together, on a still machine, the kernel
before (`aebc8960f8`) and this one by turns. What was made before takes the
time it took: the sweep at level 5 (928 runs, one process), median of five,
27.48 s before and 27.47 s now, every line the same. One thickness of the
boxes above, the top removed, median of 15, in seconds:

| wall | bottom edges rounded, before | now | uprights rounded, before | now |
|---|---|---|---|---|
| 1.9 | 0.018 | 0.018 | 0.017 | 0.017 |
| 2 | 0.019, refused | 0.012 | 0.003, refused | 0.012 |
| 2.1 | 0.033 | 0.033 | 0.033 | 0.033 |

The sewn answer takes less than its neighbours either side. The 232 runs
of these shapes at walls of 2 in and out, of which 58 are made now that
were refused: 59.4 s before, 37.5 s now (median of three; which runs are
the shorter was not looked for).

**The bench** (`brep-bench`, 714 cases) runs the kernel with its fix
levels at 0 and shows nothing of sec 135 or 136: no case changes, and
`shell/round-shrunk-to-an-edge`, the plate of sec 135 shelled as thick as
its rounds, stays refused there. At level 5 that shape is the first row of
sec 135.

**What is left.** The bottom of that box removed: the opening's rim is the
rounds themselves, the faces built are not the answer's, and the sewing is
not for it; refused. A round removed where it mitres with the next:
refused. The L outward (sec 135).

## The offset of a consumed face left in the answer (level 5, 2027-01-02, sec 137)

A face is consumed by an offset that goes beyond its radius of curvature on
the side it moves to: a round of 1 moved more than 1 inward. Its own offset
is then nearer to it than the offset is and belongs to no right answer. In
most shapes the face vanishes and the answer is right. Not in this one:

| half the ball of 5, rim rounded 1, shrunk by | before | right |
|---|---|---|
| 1.1 | 72.9770, called valid | 73.0693 |
| 1.5 | 33.2974, called valid | 35.6047 |
| 2 | 0.8515, called valid | 8.3776 |
| 2.4 | 17.7706, called valid | 0.3183 |

with either join (right: the cap of the ball of 5 - d above z = d). The
round's face was kept, turned inside out.

**The fix** (`9071a06f24`, level 5): the finished answer is asked, for every
face of the shape given that is consumed at each of its samples, whether an
image of it made of its own offset holds the offset of a sample. Then the
offset is not done. The eight calls are refused
(`half_ball5_rim_round1_offset_in*_round_consumed_refused`); at level 4 the
answer is what it was (`..._in1.5_level4_as_it_was`).

**Not asked, and right as before:** a face consumed in part. The round
moved by less than itself and by exactly itself
(`..._offset_in0.5`, `..._in1_round_to_a_circle`, the cap of the ball of 4
above z = 1), the same shape open at its flat with a wall of 1
(`half_ball5_rim_round1_flat_in1`), a cone open at its base whose tip is
consumed (`cone_r6_h8_base_in1_tip_consumed`).

**Made where it was refused:** a cylinder of 4 by 6, bottom rim rounded 1,
open at its top, walls of 1.2 and 2 with the Intersection join
(`cylinder_r4_h6_rim_round1_top_in*_inter_join`, 178.2761 and 246.2351,
the body less the cylinder of 4 - t from z = t up). The first answer of
that join held the round's offset (178.43) and was called valid, so the
Arc join's answer was never asked and a later test refused; now the first
answer is refused where it is made.

**Not in it:** the right answer for the eight calls, which is the sharp
solid's offset. The rounds removed first and the rest offset gives it
exactly in every case tried; that is for after the release.

**Cost:** a plane is not sampled, nor a cylinder, ball or ring moved by
less than its least radius; another face costs 49 evaluations of its
curvature.

**Open, not this fix** (`ring_r10_r3_offset_out10_hole_closed`, xfail): a
face consumed in part whose answer is wrong. A ring of 10 and 3 grown by
more than 7 closes its hole; the answer is one face, called valid, and
short of the right one (the disc of 3 + d about (10, 0) right of the axis,
turned about it):

| grown by | answer | right |
|---|---|---|
| 7 | 19739.2088 | 19739.2089 |
| 7.1 | 20135.9669 | 20136.0145 |
| 8 | 23884.4427 | 23900.0064 |
| 10 | 33359.2629 | 33618.9272 |

the same at every level and with either join. The ring is consumed only
where it faces the axis, so it is not asked here, and a face consumed in
part has no sign yet that tells a wrong answer from a right one.

## Determinism cases (intersection mode, Arc join)

`arc_inter_boss_same_every_run`, `arc_inter_lbox_same_every_run`,
`arc_inter_boxhole_same_every_run` run one thickness (intersection on,
join=Arc, +1) eight times on freshly built shapes and require one result.
`BuildOffsetByArc` iterated its offsets (`MapSF`, a DataMap) in hash order,
and a shape's hash is its TShape's address, so the order -- and with it the
result -- changed from run to run: up to four results in eight runs of the
same input. The offsets are now taken in the shape's topological order
(models/Thickness.md sec 1). The cases check that the result is
the same every run, not that it is right. The boss and the box with a blind
hole settled on an invalid solid until sec 2's loop fixes; all three are
valid now, the boss and the box with the hole at upstream's volumes.

## The sweep (2026-10-02, sec 16, 19 and 20)

The suite pins chosen cases; the sweep covers the ground between them: 24
solids, every face removed in turn, +1 and -1, intersection off and on, the
Arc and the Intersection join -- 928 runs. It is what found most of the
faults above, and it lived in a scratch directory until sec 16. Six
solids are sec 19's: a ball cut by its equator and by planes through
its axis, a face of a sphere at a pole with flat neighbours. The last two
are sec 20's: a third and half of a ball from pole to pole.

```
sweep/sweep.sh out.txt            # the fork as built; about three minutes
sweep/sweep.sh up.txt <libdir>    # another build's TKBool/TKOffset (and TKTopAlgo, TKGeomBase) preloaded
python3 sweep/check.py out.txt    # exit 1 unless every run is right
SWEEP_PLACE=placed sweep/sweep.sh placed.txt   # every solid under a location
SWEEP_PLACE=baked sweep/sweep.sh baked.txt     # every solid's geometry turned and moved
SWEEP_PLACE=baked SWEEP_PLACEMENT="-7 2 11 -2 1 0.5 137" sweep/sweep.sh baked2.txt   # elsewhere
```

A solid weighs the same wherever it lies, so `reference.txt` judges the
placed and the turned sweep as it does the plain one. Sec 20 added the
two: placed, 144 of 228 probe runs on pole solids differed from plain
before it, and turned, six of the sweep's did. (`baked` is FreeCAD's
`transformShape` with a copy: the geometry is turned, and the shape is left
with a location that is the identity -- not none, which is its own case.)

`check.py` judges a run by `sweep/reference.txt`: the volume to 2e-3, the
number of solids and of shells, or a refusal, and the input left alone. The
sweep used to be judged by a ratio -- valid, closed, a volume plausible for
a skin -- which passed what it should not have: a lip of 382.017 where
422.796 is right, 577.918, and 307.955 beside 307.1946. Every reference
line says where its value comes from:

| | Runs | The value is |
|---|---|---|
| `U` | 492 | what upstream's chain gives too: two implementations agree |
| `H` | 296 | worked by hand in `sweep/hand.py`, from the closing and join rules the fixes settled; the formulas are there. The pole solids' 146 are worked numerically by `sweep/polehand.py` (its table is `polehand.txt`), which at a thickness of 0.5 gives the 76 volumes the suite had for the first six of them |
| `S` | 120 | the reference volume of a case of `run_tests.py`, worked by hand there (matched by value, not by case) |
| `R` | 20 | a ruling: a sphere's or a torus's one face removed is refused (16); the holed cone's top inward is a skin and a sealed void (4) |

The fork is right on 928 of 928 -- plain, frozen, placed and turned;
upstream's chain on 494 (the 492, and the sealed void with intersection
on). `check.py out.txt --write-ref up.txt`
rebuilds the reference from a sweep of the fork and one of upstream, and
refuses a run none of the four confirms: a changed value needs a hand value
or a suite case before it can become the reference.

The sweep has no cone with its apex, no shape cut across a seam, and no
ball wedge from pole to pole on more than half a turn (its sphere removed,
wrong at sec 21, is right since sec 22 and in the suite as `ball270_*`);
what it does not cover it does not vouch for (sec 14, sec 16).

Since 2026-10-21 a valid run with an edge whose curve ends short of its
vertex (`loose_ends.py`) is reported `LOOSE:<gap>` in place of `OK`, and
`check.py` counts it wrong as it does `BAD`. Run so the same day: 928 of
928 right, none `LOOSE` (the fillet sweep, which has marked `LOOSE` since
2026-10-15, has such results; the thickness one has none).

## Pictures

`models/pictures/<case>.png` shows, for each case a fix turned from failing
to passing, the shape given with its removed faces in magenta and three
results beside it -- upstream's chain files at `91be8c4c71`, the fork just
before the fix, the fork now -- each whole and cut open. `models/Thickness.md` walks through them fix by fix and says
how to read them. `pictures/make_pictures.sh` makes them again (scratch
libraries for upstream and for each stage, the cases run on each, rendered
under Xvfb, or on the screen on macOS); add a case to `pictures/cases.py`,
with its stage, to picture it, and `ONLY="<case> ..."` draws just those.
`pictures/mkpage.py` then makes the "Thickness Before and After" page from
them, published again after every fix.
Sec 72's picture is drawn otherwise, from numbers:
`pictures/vertex_dump.py` and `pictures/vertex_draw.py`; so is sec 74's
figure, by `pictures/crease_dump.py` and `pictures/crease_draw.py`.

## Layout

```
tests/fork/thickness/
  README.md          this file
  run_tests.py       the suite (FreeCADCmd script)
  inside_out.cpp     the kernel's rows of sec 123 (a C++ driver)
  bend_past_its_radius.cpp  the kernel's rows of sec 126 (a C++ driver)
  offsets_of_faces.cpp  the kernel's rows of sec 128 and 130 (a C++ driver)
  pieces_beyond_the_offset.cpp  the kernel's rows of sec 131 (a C++ driver)
  stopped_by_the_user.cpp  the kernel's rows of sec 133's second pass (a C++ driver)
  names_at_a_shrunk_round.cpp  the kernel's rows of sec 136: what faces and edges become (a C++ driver)
  fillet_after_thickness.py    the program's rows of sec 136: a fillet on the hollow, the wall changed
  models/            captured user models, one per reported issue
    Thickness.md     the fixes, before and after, in pictures
    pictures/        before and after, one PNG per fixed case
  pictures/          the tools that make them (make_pictures.sh)
    sliver/          the Arc join's sliver face, a figure of its own (sec 25)
  sweep/             the 928-run sweep, its reference and its hand values,
                     the two surveys (survey.sh), and one run looked into
                     (probe.py)
```
