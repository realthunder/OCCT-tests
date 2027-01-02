# brep-bench on the fork and on upstream

[brep-bench](https://github.com/bmander/brep-bench) is a public collection of
modelling tasks for B-rep kernels: booleans, fillets, chamfers, offsets,
shells, sweeps, lofts and more, 714 cases at the commit used here
(`51575ef`), of which 697 are run: one is locked by the bench, and for 16
its OCCT implementation has no solution. Every count below is of those 697.
Each case states a solid in words and numbers; a kernel's solution builds
it, and the bench's harness measures what was built -- from the STEP file
the solution wrote, by its own measurer -- against the volume and the area
the case states. Its OCCT solutions drive the kernel through the Python
bindings (conda-forge's `ocp` 8.0.1).

This folder holds what the bench says of upstream OCCT 8.0.1 and of this
fork, case by case, and is brought up to date with every kernel that lands
on `LinkVibe-801`. It is one half of a pair. The fork's own collections
(`../thickness`, `../fillet`, `../draft`, `../boolean`) are shapes the fork
set out to mend, and say little of what it may have broken elsewhere; the
bench is somebody else's choice of cases, most of which upstream already
solves, and says just that. Both are run after every fix to the kernel.

Nothing of the bench is in this repository: no case, no solution, none of
its text. The run fetches it by its commit. Its harness, cases and
solutions are licensed MIT OR Apache-2.0. The tables here name its cases by
their identifiers and give our own reading of each result.

## How it is run

```
brep-bench/run.sh <work dir> <name> <environment> [<lib dir>]
```

One command (`run.sh` says what it wants): it fetches the bench at its
commit, puts the kernel's libraries into a copy of the environment, runs
every case under a limit of time (300 s) and of memory (6 GB of address
space) with no network, and writes one line for each case, with the
seconds its timed run took. With `BASE=<table>` it then prints the lines
that differ from that table and nothing else, and its exit status is 1
where a case that passed does not pass any more, or a case turned into a
wrong answer the kernel calls valid.

A case that took nine tenths of the time limit or more on either side, or
did not end on one, is "at the limit": whether it ends is the load of the
machine as much as the kernel. Such a case counts neither as lost nor as
won; it is listed with its seconds on both sides, so that a kernel that has
become slower shows there.

Nothing is set in the kernel for the run: the fork's fix levels
(`BRepOffset_SetFixLevel`, `ChFi3d_SetFixLevel`) stay at 0, which is what a
program that knows nothing of the fork gets.

## How a line is read

| result | what it means |
|---|---|
| pass | the solid measures as the case states, to the bench's 1e-6 |
| wrong, called valid | a shape came back that is not the solid asked for, and the kernel's own check (`BRepCheck_Analyzer`) finds no fault in it: the worst result, nothing tells the user |
| wrong, invalid | not the solid asked for, and the kernel's check says so |
| refused | the kernel declined, or the bench's solution states that OCCT has no such operation |
| crashed | the bench's word for a run that ended without an answer: an exception out of the kernel, an assertion of the bench's solution on what came back (no shell, more than one shell), or a shape its writer could not put into a file. A program takes the first two for a refusal |
| not ended | over the time or the memory |
| built, not judged | the bench has no measure for the case yet |
| locked by the bench | open only to a kernel that passes another case first |
| no solution in the bench | its OCCT implementation has none for the case |

"wrong, called valid" and "wrong, invalid" are our split of the bench's one
word "wrong": `measure.py` builds the case once more and asks the kernel's
check.

## What it says (2027-01-02)

Upstream: OCCT 8.0.1 as conda-forge packages it (`occt 8.0.1`, with
`ocp 8.0.1.2`). Fork: its kernel at `0e947a3700`, the head of
`LinkVibe-801` (nine commits on `ef9b64d545`: seven in the offset of a
shape, on the wall at a curved opening and at a round as thick as itself,
and two in chamfers), its
libraries put into the same environment; they were built here with `-O2` and without link-time
optimization, where the package of either kernel is built with `-O3` and
with it. Both by the one command, one case at a time, on one Linux
computer; upstream's run is of 2026-12-30. `results/cases.tsv` has every case.

714 cases, 697 of them run. Of the others, 1: locked by the bench (open
only to a kernel that passes another case first); 16: no OCCT solution in
the bench.

| result, of 697 | upstream | fork |
|---|---|---|
| pass | 561 | 569 |
| wrong, called valid | 34 | 26 |
| wrong, invalid | 5 | 3 |
| refused | 82 | 87 |
| crashed | 9 | 6 |
| built, not judged | 6 | 6 |

By group, the cases run. A cell with two numbers is upstream / fork; one
number is both:

| group | run | pass | wrong, called valid | wrong, invalid | refused | crashed or not ended |
|---|---|---|---|---|---|---|
| boolean | 50 | 49 | 0 | 0 | 0 | 0 |
| chamfer | 50 | 43 | 0 / 1 | 1 / 0 | 5 | 0 |
| cnc | 5 | 3 | 0 | 0 | 1 | 1 |
| draft | 17 | 16 | 0 | 0 | 1 | 0 |
| edit | 60 | 51 | 7 | 0 | 2 | 0 |
| feature | 4 | 4 | 0 | 0 | 0 | 0 |
| fill | 2 | 2 | 0 | 0 | 0 | 0 |
| fillet | 65 | 43 / 44 | 9 | 0 | 10 | 1 / 0 |
| geometry | 22 | 21 | 0 | 0 | 1 | 0 |
| integration | 2 | 1 | 1 | 0 | 0 | 0 |
| loft | 9 | 8 | 0 | 0 | 0 | 0 |
| nurbs | 14 | 12 | 2 | 0 | 0 | 0 |
| offset | 81 | 63 | 2 / 1 | 0 | 10 / 11 | 5 |
| parts | 12 | 12 | 0 | 0 | 0 | 0 |
| primitives | 8 | 8 | 0 | 0 | 0 | 0 |
| scale | 16 | 12 | 0 | 0 | 4 | 0 |
| sew | 2 | 2 | 0 | 0 | 0 | 0 |
| shell | 58 | 42 / 47 | 10 / 4 | 2 / 1 | 2 / 6 | 2 / 0 |
| singular | 14 | 13 / 14 | 1 / 0 | 0 | 0 | 0 |
| spline | 8 | 8 | 0 | 0 | 0 | 0 |
| sweep | 17 | 17 | 0 | 0 | 0 | 0 |
| swept | 102 | 54 / 55 | 2 / 1 | 0 | 46 | 0 |
| tangent | 53 | 53 | 0 | 0 | 0 | 0 |
| thicken | 26 | 24 | 0 | 2 | 0 | 0 |

What the fork lost against upstream: cases upstream passes and the fork
does not.

- `offset/rounded-hemisphere-shrunk-past-its-round`: refused
- `shell/frustum-too-thick-to-hollow`: refused
- `shell/round-consumed`: wrong, called valid

One of these is wrong and called valid, the kind that tells a user
nothing; it comes first in the work that is open. What the fork won:

- `fillet/nearly-flat-ridge`: upstream crashed
- `offset/oblate-spheroid-grown`: upstream wrong, called valid
- `shell/cylinder-side-open`: upstream refused
- `shell/frustum-bottom-rounded-shelled-open-past-its-round`: upstream wrong, called valid
- `shell/l-block-open-at-its-step-outward-sharp`: upstream wrong, invalid
- `shell/l-block-open-at-its-step-sharp`: upstream wrong, called valid
- `shell/puck-bottom-rounded-shelled-open-past-its-round`: upstream wrong, called valid
- `shell/rounded-frustum-hollowed-past-its-rounds`: upstream wrong, called valid
- `shell/rounded-puck-hollowed-past-its-rounds`: upstream wrong, called valid
- `singular/sectors-sharing-an-apex-ten-times-larger`: upstream wrong, called valid
- `swept/ring-lying-flat-turned-whole`: upstream wrong, called valid

Another result on each kernel, and a pass on neither:

- `chamfer/half-round-groove-knife-edges`: upstream wrong, invalid, fork refused
- `chamfer/octahedron-all-edges`: upstream refused, fork wrong, called valid
- `shell/box-walls-meeting`: upstream wrong, invalid, fork refused
- `shell/frustum-sealed-below-its-opening`: upstream wrong, called valid, fork refused
- `shell/round-shrunk-to-an-edge`: upstream crashed, fork refused
- `shell/rounded-hemisphere-hollowed-past-its-round`: upstream crashed, fork wrong, invalid
- `shell/tall-frustum-sealed-below-its-opening`: upstream wrong, called valid, fork refused

In one of these the fork is worse in kind: `chamfer/octahedron-all-edges`,
which upstream refuses and the fork answers with a shape that is wrong and
called valid.

At the time limit, neither lost nor won: none in these two runs. One case
reaches it when other work runs beside it:

- `scale/plate-drilled-with-ten-thousand-holes`: it passes on both whenever
  it ends, in 159 s on upstream and 253 s on the fork in this run, which
  had other work beside it (167 s at `10fc40ab55` the day before; `52a78982a7`
  took 280 s in its whole run, and 216 and 177 s when run in turn with
  upstream's 273 and 230 s). In the whole run of `9a31a5dbe6`, made beside
  this one, it did not end in 300 s; run alone after, it passed in 266 s.

Against the kernel before (`10fc40ab55`), eleven cases pass that did not.
Six by the sheet moved past its bend (`../thickness/README.md`, sec 126):
the three cups thickened past their bend (`thicken/cup-past-its-bend`,
`narrow-cup-thickened-twice-its-bend`, `pan-thickened-three-times-its-bend`,
wrong and called valid before) and three plain offsets that were refused
(`offset/frustum-top-rounded-shrunk-past-its-round`,
`rounded-frustum-shrunk-past-its-rounds`, `rounded-frustum-shrunk-to-a-stub`).
Five by the STEP writer (`../exchange/README.md`, "The outline of a round
on a left-handed torus"): `shell/frustum-bottom-rounded-shelled-open-past-its-round`,
`shell/puck-bottom-rounded-shelled-open-past-its-round`,
`shell/rounded-frustum-hollowed-past-its-rounds`,
`shell/rounded-puck-hollowed-past-its-rounds` and
`swept/ring-lying-flat-turned-whole`. The bench measures the STEP file a
kernel writes, by the standard; in these five the file had the outline of a
round the wrong way round, and upstream's files to the same five have it
still. The first two were right as solids on every kernel; the two
"hollowed" ended without an answer on `10fc40ab55` (the bench's "no shell")
and are solids since the first of the three commits. No other case changes:
the first commit alone gave 562, the second the same table case by case,
the third these five.

Against `456879b774` one more passes, `offset/oblate-spheroid-grown`, wrong
and called valid before and on upstream. It passes with the seven exchange
commits alone (`../exchange/README.md`, from "A turned conic that meets its
axis" on) as with the whole line; which of the seven does it was not asked.
No other case of the 714 changes, in the offset of shapes of planes neither
(`../thickness/README.md`, sec 127 to 130; `../flat/README.md`).

Against `9db802ad6d` one more passes, `shell/capsule-open-at-its-dome`,
wrong and called valid before and a pass on upstream: the fourth of the
cases the fork had lost. It passes from the first four of the nine on
(`../thickness/README.md`, sec 132 to 134), and in every whole run since;
which of the four does it was not asked. No other case of the 714 changes
over the nine commits.

**How stable the lists are.** Every case named above, and the four that
pass since `10fc40ab55`, was run three more times on the fork: the same
result each time in all of them (the lists' cases on `16c79a6339`, the five
of the STEP writer on `70d291aef7`). On upstream, run three more times as
well, all but two were the same each time. `offset/grooved-drum-grown` is
not stable on upstream: of eight runs it passed five and was wrong in three
(a seam's loops the wrong way round); the fork passed it in every run. It
is in none of the lists. `offset/elliptic-cylinder-shrunk-past-its-curvature`
ends on upstream now as "crashed", now as "not ended"; it passes on neither.
Upstream 8.0.1 built here with the fork's compiler flags gave upstream's
results in a whole run, these two cases and the plate aside.

No times are given beyond the case at the limit. The whole runs were made
with other work beside them on the computer, and their seconds say more of
the hour than of the kernel: a comparison of times wants the kernels run
in turn and built alike, and is not part of this table yet.

## The other half: the fork's own collections on upstream

`results/own-collections.tsv` has the rows of `../boolean`, `../fillet`,
`../thickness` and `../draft` on upstream 8.0.1 and on the fork, in one
build of the program they run in with only the kernel's libraries swapped
(2026-12-30, fork `8a9cfe7320`):

| collection | rows | fork passes | upstream passes | upstream fails | not judged on upstream |
|---|---|---|---|---|---|
| boolean | 144 | 144 | 27 | 92 | 25 |
| fillet | 1023 | 1022 and 1 expected failure | 115 | 858 and the expected failure | 49 |
| thickness | 1153 | 1153 | 139 | 1009 | 5 |
| draft | 105 | 105 | 83 | 18 | 4 |

Those rows are what the fork set out to mend, and what it pinned on the
way: a row that fails on upstream may be a shape upstream gets wrong or
refuses, or a figure the fork's fix changed and the row now holds. They are
no measure of upstream; the bench above is no measure of the fork's mends.
Read together they say what was gained and what it cost.

## When it is run, and the history

After every fix to the kernel, before it lands: the one command with
`BASE=results/cases.tsv` (the fork's column is taken) beside the four
collections.
No case that passed may fail, and none may turn into "wrong, called valid".
The table and the line below are brought up to date with each kernel that
lands on `LinkVibe-801`; a branch that waits to land carries its own.

| date | kernel | passes, of 697 | upstream 8.0.1 | lost | won | at the limit |
|---|---|---|---|---|---|---|
| 2026-12-30 | `52a78982a7` | 552 | 561 | 14 | 5 | 1 |
| 2026-12-30 | `10fc40ab55` | 556 | 561 | 10 | 5 | 0 |
| 2026-12-31 | `16c79a6339` | 562 | 561 | 4 | 5 | 0 |
| 2026-12-31 | `70d291aef7` | 567 | 561 | 4 | 10 | 0 |
| 2026-12-31 | `5e43cb2e01` | 566 | 561 | 4 | 10 | 1 |
| 2026-12-31 | `456879b774` | 567 | 561 | 4 | 10 | 0 |
| 2027-01-01 | `9db802ad6d` | 568 | 561 | 4 | 11 | 0 |
| 2027-01-02 | `0e947a3700` | 569 | 561 | 3 | 11 | 0 |

Each of these kernels was run before it landed; all of them are in
`LinkVibe-801` now, and `0e947a3700` is its head. `ef9b64d545`, one
commit on `9db802ad6d`, gave the same line for every case as that one.

The one at the limit in the run of `5e43cb2e01` is
`scale/plate-drilled-with-ten-thousand-holes`: 253 s in the run of
`70d291aef7`, not ended at 300 s in this one, on a computer busy with
other work. By itself under a limit of 900 s it passes on all of them:
on `70d291aef7` in 157 to 256 s over four runs of that afternoon, on
`5e43cb2e01` in 211 to 251 s over four, on that kernel's math library
built again without the fix in 223 and 227 s; and on `456879b774` in
132 s within the whole run and in 179 s by itself. No other case of the
714 has another result in either run than on `70d291aef7`.
