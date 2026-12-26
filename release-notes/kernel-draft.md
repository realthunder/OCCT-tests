# Kernel release note -- DRAFT (2026-11-29)

Draft by the Linux fix session for the user to read; not published
anywhere. Everything here is from the fork's test ledger
(realthunder/OCCT-tests, mounted at tests/fork) as of OCCT branch
thickness-sec120 (5ee398e6d5), which waits for a second-box run before it
lands on LinkVibe-801. Numbers are this box's (Linux x86_64). Where a
statement is not measured it says so.

## What this is

The geometry kernel is realthunder/OCCT, branch LinkVibe-801: upstream
OCCT 8.0.1 plus the fork's fixes. It keeps upstream's ABI: no exported
signature changed, no member added to a class FreeCAD embeds
(tests/fork/abi checks both against an upstream build). A fix that changes
a result an older document could have been saved with sits behind a "fix
level" that FreeCAD stores per feature: an old file recomputes to what it
had, a new feature gets the latest level (fillet and chamfer: 4; thickness
and offset: 5).

## What you get over upstream 8.0.1

Each line is a class of cases the fork's suites hold. Every case was
refused, invalid, wrong or a crash on the kernel before its fix. The
suites do not run against upstream (they skip on it), so "upstream" below
means "8.0.1 as the fork started from it", checked case by case when each
fix was made, not re-measured for this note.

- **Thickness** (1153 cases at every level). Thick solids of filleted and
  chamfered boxes, cylinders, cones, spheres and tori, both ways and with
  both joins; faces tangent to their neighbours closed by a tube round the
  edge; several faces removed; B-spline (NURBS) twins of analytic shapes
  answered as the analytic shape is; parts whose walls close over the
  removed face answered as the part with a hollow; shapes left unchanged
  when an attempt fails (the input used to be edited in place).
- **Offset** (in the thickness suite). Offsets that came out inside out,
  with loose edge ends, or differing from run to run are fixed.
- **Fillet and chamfer** (984 cases + 1 known failure, at every level).
  Fillets across cylinder seams and beside narrow ledges; corners where
  three and four edges meet; chamfers of two edges at one vertex, including
  vertices of four sharp edges (made one after the other); crashes in the
  corner code turned into refusals.
- **Boolean** (114 cases). Cuts, fuses and sections that were wrong or
  empty near seams, tangent contacts and shared faces; point-in-solid
  classification errors that made valid-looking wrong results; inputs no
  longer modified in non-destructive mode; results that depended on memory
  addresses made repeatable.
- **Draft** (105 cases).
- **STEP and other exchange, surfaces, math**: fixes with a driver each
  under tests/fork/exchange, surface, math, g3d (other sessions' work; not
  summarised here).
- **Repeatable results.** 17 operations on each of the issues' 25 shapes,
  three processes each: no result differs between runs (425 cases,
  2026-11-29; tests/fork/determinism, to be rerun before each release
  candidate).
- **The issue models.** 25 of the 29 ledger models recompute clean on main
  (2026-11-30, FreeCAD main `bfe3915a83`; #580's chamfer, which failed on
  main for a while after a renaming of faces in FreeCAD, is made again
  since `0c92f5d283`). Each recomputed in three processes: no model's
  shapes differ between runs (tests/fork/determinism/models.sh).

## Refused on purpose

A refusal is the kernel saying it has no sound answer; these are deliberate.

- A thick solid that comes out through its own wall, inside out, heavier
  than a skin can be, or with the part counted as hollow.
- A thick solid whose thickness equals a fillet's radius, or within about
  1e-5 of it; and where two closing tubes exactly touch.
- Two chamfers at a vertex where the corner between them cannot be built
  soundly (see limits).
- A chamfer larger than the edge it is put on.
- Results with edge ends loose from their vertices, even when the standard
  validity check passes them.

## Known limits

- **Chamfer pairs**: 25 pairs of the sweeps are refused at vertices of
  three sharp edges, each for its own reason; four of them are chamfers
  larger than a 0.05 edge and rightly refused.
- **Thickness just before the walls close**: in a band about 5% of the
  thickness wide, some of a part's mirror corners are refused where others
  are made (the made ones are right).
- **Thickness of the #613 part**: 70 of its 168 corpus runs are made; the
  rest need constructions the kernel does not have (mitred fillets and
  others; thickness README sec 75).
- **#273**: a fillet strip wider than the land it runs on is refused.
- **#631**: 22 corner chamfers are as upstream makes them.
- **Prisms within 0.0007 of a torus surface** (#617 family): not sound.
- **Two cylinders of exactly one radius crossing**, both as free-form
  (B-spline) surfaces: their common, cut and fuse can come out wrong with no
  error. Plain cylinders, one plain and one free-form, and free-form ones
  whose radii differ by 0.1% are right. Upstream's 8.0.1 has it too.
- **One corner construction** (a tangent edge ending at a vertex with
  several stored images) is not made; the thick solid is refused. It
  crashed until 2026-11-29.
- **Four issue models do not recompute clean**, none for a kernel reason by
  the ledger: #64 (the file's own 3 mm tolerance), #172 (a sketch whose
  chord and arc cross twice 0.008 apart), #474 Fillet003 (a reference to an
  edge 9e-7 long), #613 (two face references 0.025 from where the file has
  them).

## Not verified for this note

- macOS and Windows numbers: other boxes run the suites; their counts are
  with the coordinating session, not here.
- Any comparison run against stock upstream 8.0.1 binaries.
- The released conda packages still link OCCT 7.7.2; packaging 8.0.1 is a
  separate decision (list sent to the coordinating session 2026-11-29).
