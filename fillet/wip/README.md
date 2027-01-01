# Work in progress, not applied

`split-edge-end-walk.diff` (against occt LinkVibe-801 `339f5add5c`):
`PerformIntersectionAtEnd`'s walk round a stripe's end when the faces there
have edges split by vertices of no other face. Two fixes:

- `cherche_edge1` took the first edge two faces share; two faces sharing two
  collinear edges (split at a vertex of theirs only) got the far one. With
  the vertex the walk passed, the one through it.
- one face met twice along a split edge was added twice, the edge "between"
  them any edge of it; now the walk goes on with the same face.

Found on #631's ramp drafted by the cell draft (fcad docs/NewDraft.md section
20), whose output had such split edges: with the patch the end at the moving
wall filleted at every radius (before: from r=8 up it failed). Not applied:
fcad now joins those edges before making the fillet again, after which the
patch changes nothing there.

Vetted 2026-10-09 on `../sweep` (edge and vertex, 16163 cases): every result
the same as without it -- volumes, face counts and tolerances included. It
is neutral there; what it fixes takes split edges at a stripe's end, which
none of the sweep's inputs has.

## chamfer-pairs-refused-2026-11-17.txt

The chamfer sweep at every vertex (`sweep/drive.py vertex`, `OP=chamfer`,
`FILLET_FIX_LEVEL=4`) at OCCT `ede9c6c5c5`: 12242 cases, 9111 made, 3131
refused. The file lists the 145 pairs of edges refused where each of the
two alone is chamfered at that size, with the number of edges at the
vertex and how many of them are sharp or smooth: 103 at a vertex of four
sharp edges (refused by rule, `3ee86acb22`), 23 at a vertex of three
sharp edges, 12 at four edges one of them smooth, 7 at five edges. Not
triaged further.

## patch-survey.diff, patch-survey-2027-01-01.txt

A print, not a fix (against occt `0e947a3700`, side branch `chamfer-1584-b`):
`ComputeSetbackFallback` writes a line to the file named by
`PATCH_SURVEY_FILE` for every answer of chamfers it is about to keep -- the
result's volume, the fix level, the step it set back with, the size, whether
the input's faces at the vertex are planes alone (`flat`), the chamfers,
fillets and edges at the vertex, and for each face of the result near it that
is not flat and lies on no surface of the input its reach from the vertex and
how far it stands off the nearest of the chamfers' and the input's planes,
both in sizes of the chamfer. `planar 1` marks a face that is flat on a
surface of its own: not a patch.

The `.txt` is its output over the chamfer sweep at every vertex
(`sweep/drive.py vertex`, `OP=chamfer`, `FILLET_FIX_LEVEL=4`, 12242 cases):
209 lines, 186 of patches, 102 of them at vertices of planes. The sweep's own
lines are the same with the print as without. What it showed is in
`../README.md`, "Open: a corner of planes closed by a patch". To find the
sweep's case for a line, look for its volume in the sweep's output.
