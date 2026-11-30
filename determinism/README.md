# The same input, the same result: a determinism check

Two runs of one operation on one shape have to give the same result: the
same faces, edges and vertices in the same order. A result that depends on
where the allocator happened to put things (a map keyed by address walked
in its order, say) differs from run to run, and every comparison built on
values breaks with it. This check looks for such results. It is not a
suite: it knows no right answers, only whether the runs agree.

## What it runs

`det.sh <outdir> [runs]` takes every shape of `../draft/sweep/shapes` (25,
the issues' models) through 17 operations (`det.py`): a fillet and a
chamfer of three edges, a thick solid of two faces inward and of one
outward, an offset outward and inward, the cut, fuse, common, section and
general fuse with a moved copy, the fuse refined, the common with a box, a
solid of the general fuse's faces, a slice, the fuse with a mirror image,
an extrusion of two faces. Each case in `runs` processes of its own
(default 3), the address space randomised as it is by default, six at a
time. Each process writes one line: a digest of the result's faces, edges
and vertices in order (area, length or point to 1e-6, tolerance,
orientation), or `refused: ...`. A process that writes nothing -- a crash,
or more than `TMO` seconds (180) -- counts as `no answer`.

    FCBUILD=<FreeCAD build tree> determinism/det.sh /some/new/dir

It prints every case whose runs differ (`DIFFER`), every case with no
answer, and the counts. It needs no baseline and changes nothing; FreeCADCmd
runs on a profile of its own under the output directory. On Linux (20
threads, six processes at a time) it takes 10 minutes. It uses no
`timeout` and no `wait -n`, which macOS lacks; `JOBS` sets how many
processes run at a time.

## Results

| Date | OCCT | Cases | Differing | Refused | No answer |
|------|------|-------|-----------|---------|-----------|
| 2026-11-15 (an earlier script, lost; `../boolean/README.md`, "The same looked for elsewhere") | after `1f8bc54aec` | 414 | 1: the offset of #474's coil, a vertex at x -12.998 or -13.000; fixed, `6a0d5260bf`, `../thickness/README.md` sec 72 | 76 | - |
| 2026-11-29 | `fe3b4971b1` (thickness sec 120) | 425 | 0 | 72 | 1: a crash, below |
| 2026-11-29 | the same with the fix of sec 121 | 425 | 0 | 73 | 0 |
| 2026-11-29, macOS arm64 (the mini, with a shim for `timeout` and `wait -n`, three at a time) | `0ea7cd444b` | 425 | 0 | 73 | 0 |
| 2026-11-30, Linux, the script as it is now (no `timeout`, no `wait -n`; 8 min 34 s) | `4e8419cfde` with the repair of `BRep_CurveRepresentation` (`../abi/README.md`) | 425 | 0 | 73 | 0 |

The one case with no answer was a segmentation fault, the same in the
three runs: #474's helix with its second fillet, its first face removed, a
thick solid outward. Fixed, `../thickness/README.md` sec 121.

To be run again before each release candidate.

## The documents: a file recomputed twice

`models.sh <outdir> [runs]` is the same question for what a user has: each
`.FCStd` of `../occ-issues/models` (29, the issues' own documents) opened,
every object touched, the document recomputed whole (`models.py`), in
`runs` processes of its own (default 3, `JOBS` at a time, default 4), each
on a profile of its own; a line for every object that has a shape -- its
state and the digest of its shape as above -- and the runs compared file
by file. The models are opened and never saved.

    FCBUILD=<FreeCAD build tree> determinism/models.sh /some/new/dir

| Date | FreeCAD, OCCT | Models | Objects with a shape | Models differing |
|------|---------------|--------|----------------------|------------------|
| 2026-11-30, Linux | main `b4ce1e2ea1`, `f568acc2a7` | 29 | 792 | 0 |
| 2026-11-30, Linux | main `bfe3915a83` (#580's chamfer made again), `082e9fe3a9` | 29 | 792 | 0 |

Of the 792, 761 were up to date after the recompute on `b4ce1e2ea1` (769
on `bfe3915a83`, with #580's eight); the others were not made
again and carry the shape the file has -- each is in error or depends on
an object in error (the ledger's four files: #64, #172, #474, #613), and
says nothing either way. It takes 1 min 45 s on Linux, four models at a time.

