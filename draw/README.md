# Two runs of OCCT's own test suite, compared inside the cases

OCCT's own suite (`tests/` in the fork, run by `testgrid` in DRAW) gives each case one
verdict: OK, FAILED, BAD (a known problem), IMPROVEMENT or SKIPPED. A case may hold many
operations, and a known problem (`TODO`) in it covers them all. So two runs with the same
verdicts, or better ones, may still differ in what they computed.

`inside.py` compares what the cases wrote: values, errors, counts and shape checks.

```
testgrid -outdir before ...      # DRAW of the one kernel
testgrid -outdir after ...       # DRAW of the other
python3 draw/inside.py before after
```

It names every case that differs, in this order:

- LOST: a value that was as expected is not any more, or there are more errors than before;
- WRONG: an operation that was refused, or ended in an exception, gives a wrong value now.
  The errors are as many as before, but a wrong shape is taken for an answer;
- other: a gain, or another value of what was wrong before.

A case may be both LOST and WRONG. It ends with 1 if there is one of either, or if a case
was run in one of the two only. `-v` writes all the lines. 14015 cases take seconds.

What it cannot see: a case that writes no value, or has no expected one, and what a case
does not check. A faulty shape that became a valid one with a wrong value is "other": the
kernel's check of the shape had named it before, and now only the value does. A case may
also differ from run to run by itself (the order of threads' output); compare a kernel with
itself first, or run such a case again.

## Why

2027-01-01, `9db802ad6d` against `456879b774`, eleven groups of 14015 cases. By the
verdicts none was worse and 31 were better. Inside `offset/shape_type_i_c_multi/B7`
(FAILED to BAD), `r0_07` had given area 424 and volume 244 as expected and gave 392 and
260, called valid; the other 13 operations had been refused and gave wrong shapes. It is
the one case `inside.py` calls LOST or WRONG there, and it is both.

It also showed a gain the verdict hides: `offset/shape_type_i/C3` (FAILED to BAD) gives
10885.5, which is right by calculation; the case expects 0 since it never worked.
