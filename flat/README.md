# Flat-faced solids, offset with the Intersection join

Of a shape of planes alone, offset with the Intersection join and every pair
of faces intersected, the kernel makes the pieces of the offset faces by
upstream's `BuildSplitsOfExtendedFaces` and not by the loops. Rules the fork
wrote for the loops have hurt on that way three times without a case of our
own showing it (`../thickness/README.md`, sec 128). This set is the measure
against a fourth: many small cases, upstream beside the fork, and an exact
figure where one can be had.

## The cases

34 solids, made by the script with fixed numbers: three boxes; four wedges
and wedge frusta; prisms of an L, a U, a T, a Z, a cross, a dovetail notch,
a V notch, a trapezoid and stairs; boxes fused and cut at odd places, two of
them fused and left unrefined; a box with a blind pocket and one with a
square hole through; pyramids of 3 to 6 sides and a leaning one; frusta of
4 to 6 sides; a house.

Each by +1, +0.35, -0.35 and -0.8, in five ways:

| mode | |
|---|---|
| `plain` | the offset of the whole |
| `open1` | a thick solid, the first face removed |
| `opentop` | a thick solid, the highest face removed |
| `own` | the offset, the highest face moved by twice the value |
| `stay` | the offset, the highest face told to stay |

680 cases.

## The files

- `flat.py` -- makes and runs the cases with OCP; a line a case: status,
  valid or not, solids, faces, volume, area.
- `truth.py` -- for the 16 convex shapes (320 cases) the exact volume, got
  another way: a big box cut down by the half-spaces of the faces' planes,
  each moved by its face's value. For the Intersection join that body is the
  offset itself, and a thick solid is the space between it and the shape
  with the removed face's plane left where it is. Each shape's own volume is
  checked the same way first (the `shape` lines). Its output is `truth.tsv`.
- `judge.py <run> [against]` -- a run judged by `truth.tsv` and case by case
  against another run, `fork.tsv` by default. Exit 1 when a case that was
  right or valid is not, or is another answer.
- `fork.tsv`, `upstream.tsv` -- the fork with sec 128's fix, and upstream
  8.0.1.

```
python3 flat.py > run.tsv        # a Python with the OCP built on the kernel to be judged
python3 judge.py run.tsv
```

## Where it stands (2027-01-01)

| the 320 with an exact figure | right | refused | invalid |
|---|---|---|---|
| upstream 8.0.1 | 314 | 6 | 0 |
| upstream's `TKOffset` sources in the fork's kernel | 314 | 2 | 4 |
| the fork before sec 128 (`456879b774`) | 318 | 0 | 2 |
| the fork with it | 318 | 0 | 2 |

No case that upstream has right is wrong on the fork. Right on the fork and
refused upstream: a pyramid of 5 and of 6 sides, a side removed, inward
(68.5486, 135.8525; 74.7905, 148.7088).

Of all 680 the fork differs from upstream in 23:

- two boxes fused and left unrefined, a piece of the top removed (8):
  upstream hands the input back (2000, 1600; outward and called invalid);
  the fork makes the thick solids (for the first 1048 at +1 and 645.248 at
  -0.8, both checked by hand);
- the same two, the highest face moved by twice the value, inward (4):
  upstream "done" with no shape, the fork "not done" (sec 130);
- the box with a blind pocket, its top removed (4): upstream not done, the
  fork the thick solid in its two pieces;
- the pyramids above (4);
- and three that are open on the fork (register 1617): the leaning pyramid
  of 5 sides with a side removed, inward (2) -- the right volume, 70.2824
  and 138.1948, and not valid, where upstream refuses; the box with a square
  hole, its top removed, +1 (1) -- invalid on both, with other face counts.
