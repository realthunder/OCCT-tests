# TKMath checks

`trig_roots.cpp` -- `math_TrigonometricFunctionRoots`, the solver of
a cos^2 + 2b cos sin + c cos + d sin + e = 0 between two bounds, which the
extrema of a point on an ellipse use (and through them BOP's projection of
a point on an edge). 200000 random equations of every form the solver has
a branch for, against the changes of sign of a dense sampling, and a point
projected on an arc of ellipse running from -PI/2 to 0. Build and run as
its header says; it exits 1 on a failure.

Upstream's solver, and the fork's before `5c531f4938`, brought the roots to
a lower bound below zero by no period at all and dropped every root
between the bound and zero: 72891 of the 196622 changes of sign have no
root, and the point on the arc does not project on it. The fork's finds
them all. The case that showed it, and the fix: `../fillet/README.md`,
"The roots of a trigonometric equation below zero".

## A periodic spline asked a step below its start (2026-12-31)

`periodic_ends.cpp` -- the cached evaluators of a periodic BSpline, the
cache of `BSplCLib` and `BSplSLib` that every adaptor of a curve or a
surface asks, and the grid evaluators, asked at the ends of the period.

**What was broken.** A periodic spline may be asked anywhere; a parameter
outside its knots is brought back by whole periods. One step of rounding
below the first knot, with a period added, a parameter can come out one
step ABOVE the last: the sum is rounded. Two places then went wrong, in
upstream 8.0.1 as in the fork:

- `BSplCLib_CacheParams::PeriodicNormalization` handed that value on. The
  span finder wraps a parameter above the last round to the first span;
  the cache kept the span, normalized the parameter once more when asked
  for the point, and evaluated the first span's polynomial a whole period
  outside its piece.
- `BSplCLib::LocateParameter` handed such a parameter back above the last
  together with the last span. That is right for the span; but the grid
  evaluators build their cache with the parameter, the cache then took the
  first span, and the grid asked it with the last span's local parameter.

How it was found: built with MSVC, the check called a sewn sheet not valid
whose wall is the surface a closed outline makes pushed up
(`../thickness/README.md`, sec 126). One edge of that wall begins, in the
wall's parameters, two steps of rounding below the outline's first knot;
the check asked the wall's adaptor there and got a point 4.4355 from the
edge. On Linux the same outline's knots come out a few last digits
different, and there the adaptor is right at each of those steps; with the
knots scaled or shifted it is wrong on Linux as well.

**The fix** (fork `5e43cb2e01`): the normalization returns a value within
the first and the last parameter -- from below the end of the last span at
most, from above the start of the first at least -- and the span finder
hands back the last parameter at most. Both lines are in the branch a
parameter outside the knots of a periodic spline takes; a parameter within
them takes no new step. The code of both is in `TKMath` alone: the inline
of the header is called by `BSplCLib_Cache.cxx` and `BSplSLib_Cache.cxx`
and by nothing else, in the kernel or in the program. The header itself
is read by many files, through the caches' headers and the adaptors', so
a build compiles those again (836 steps on Windows), to objects with no
code of it.

Upstream's cache has it since its parameters were moved into
`BSplCLib_CacheParams` (`0a96e0bbc4`, 2018, first in 7.4.0): until then
the two tests "below the first" and "above the last" followed each other,
so that a value thrown above the last was brought back down; since then
the second is the first's else. Read at the commit and its parent, not
run on a kernel that old.

**The cases**, made at random with a fixed seed: 5000 periodic curves in
space and 5000 in the plane (degree 1 to 6, 3 to 8 knots, each knot's
multiplicity 1 to the degree, half of them rational), the slot's outline
with its knots scaled and shifted 5000 times, 500 of the curves pushed
along a line and turned about an axis, 600 surfaces periodic along u, 600
along v, 600 along both. Each is asked at its first and last parameter and
whole periods away, 0 to 6 steps of rounding to either side: by a new
adaptor, by one asked before in the middle or just inside either end, by
one over a range wider than the period, by the cache itself, and by the
grid evaluators with their parameters going up. Every such parameter is
the start of the curve but for the rounding, so the point must be the
start's and a derivative that of just inside the start or just inside the
end. The cache is also asked which span it took: the last at the last
parameter and a step below the first, the first a step above the last.

| asked through | upstream 8.0.1 and the fork before | the fork now |
|---|---|---|
| curves in space, the adaptor | 2178 of 5000 curves wrong, 41841 of 4875000 questions | none |
| curves in the plane, the adaptor | 2133 of 5000, 40860 questions | none |
| curves in space, the cache by itself | 2178 of 5000, 20810 of 2250519 | none |
| curves in space, the grid | 2 of 5000, 108 of 2925000 | none |
| curves in the plane, the grid | 7 of 5000, 378 of 2925000 | none |
| the slot's outline | 3004 of 5000, 62868 of 4875000, the point 4.4355 off | none |
| a curve pushed along a line | 222 of 500, 2882 of 325000 | none |
| a curve turned about an axis | 222 of 500, 8646 of 975000 | none |
| surfaces periodic along u | 265 of 600, 3110 of 390000 | none |
| surfaces periodic along v | 254 of 600, 3110 of 390000 | none |
| surfaces periodic along both | 492 of 1200 askings, 26295 of 2340000 | none |
| surfaces periodic along both, the grid | 17 of 1200 askings, 556 of 234000 | none |

Upstream and the fork before give the same output, line for line, on
Linux; the counts are of that system, since which sums round up is a
matter of the last digit: built with MSVC the fork before fails 11 of the
12 kinds, the grid of the curves in space passing, and the fork now none.
With the fix the slot's sheet of `../thickness/README.md` is valid on
Windows. A
spline with no more poles than its degree is left out: its two ends are
two points in `Geom_BSplineCurve` itself, it does not close.

Build and run as the header says; it takes five seconds and exits 1 on a
failure.

*The price, and the second commit.* Timed with `periodic_time.cpp`
here (four million points a row, one pinned core, nothing else running,
the libraries in turn, least of nine rounds; ns), against the same
sources built without the fix:

| a periodic spline | without the fix | the fix alone (`5e43cb2e01`) | with the second commit (`456879b774`) |
|---|---|---|---|
| the adaptor, parameters going up (a cache hit) | 11.41 | 12.65 | 11.46 |
| the adaptor, parameters at random | 82.04 | 83.96 | 83.29 |
| the span finder | 35.34 | 35.38 | 35.78 |
| the adaptor, outside the knots | 98.35 | 99.06 | 100.69 |
| the span finder, outside the knots | 46.98 | 47.44 | 48.25 |

The fix alone added no instruction to the ordinary question, within the
knots, and still cost it 11 percent on a cache hit: with the bounds in it
the compiler (gcc, -O2) laid the case "below the first knot" on the
straight way of `BSplCLib_Cache::IsCacheValid` and of its `D0` to `D3`,
and the ordinary case jumped away and back, twice a call. The second
commit marks the two tests as seldom true (`__builtin_expect` with GCC
and clang, by a macro that begins and ends with the header; with any
other compiler the test itself), and both functions come out as before
the fix. The arithmetic is not touched. A spline that is not periodic:
11.64 / 11.61 / 11.78, 80.01 / 81.77 / 81.77 and 34.04 / 34.36 / 34.71
for the same three.

*Validation (Linux).* Of `5e43cb2e01` against `70d291aef7`, and of
`456879b774` against `5e43cb2e01`, each time with no row changed: the
four collections (thickness 1182, fillet 1022 and 1 expected failure,
draft 105, boolean 144; the logs line for line but the times), the
thickness sweep (929 runs), the bench whole (714 cases, 567 passing; in
the first of the two runs one case at its time limit, `../brep-bench/`).
The program's Python suite on `5e43cb2e01`: 671 parts, 7481 tests, none
failing. The exported symbols and the layouts against upstream 8.0.1 are
what they were (`../abi/`): no symbol, no member, no signature. On
Windows (MSVC) `5e43cb2e01`: the kernel's C++ tests 1738 passed and 8
skipped, thickness 1182, fillet 1428, draft 105, boolean 144, the
program's Part, PartDesign, PMI, Sketcher and export suites.
