#!/usr/bin/env python3
"""judge.py <run.tsv> [against.tsv]

A run of flat.py judged twice: by truth.tsv, the exact volumes of the cases
on convex shapes (truth.py), and case by case against another run -- by
default fork.tsv, the fork's own answers as they stood when the set was last
looked through.

Exit status 1 when a case with an exact figure that was right in the other
run is not right now, or when a case the other run had valid is now refused,
invalid, in another number of solids or of another volume. Cases that have
turned right or valid are listed and do not fail.
"""

import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def load(path):
    d = {}
    for line in open(path):
        w = line.rstrip("\n").split("\t")
        if len(w) >= 4 and w[1] != "shape":
            d[(w[0], w[1], w[2])] = w[3]
    return d


def answer(text):
    """(valid, solids, volume) or None for a refusal"""
    m = re.match(r"valid (\w+) solids (\d+) faces \d+ volume ([-\d.]+)", text)
    return (m.group(1) == "True", int(m.group(2)), float(m.group(3))) if m else None


def right(text, want):
    a = answer(text)
    if a is None:
        return want <= 1e-9
    return a[0] and abs(a[2] - want) <= 1e-4 * max(1.0, abs(want))


def main():
    run = load(sys.argv[1])
    other = load(sys.argv[2] if len(sys.argv) > 2 else os.path.join(HERE, "fork.tsv"))
    truth = {k: float(v) for k, v in load(os.path.join(HERE, "truth.tsv")).items()}
    lost, won = [], []
    n_right = sum(1 for k, w in truth.items() if k in run and right(run[k], w))
    for key in sorted(other):
        if key not in run:
            lost.append((key, "not run"))
            continue
        a, b = answer(run[key]), answer(other[key])
        if key in truth:
            was, now = right(other[key], truth[key]), right(run[key], truth[key])
            if was and not now:
                lost.append((key, "by hand %.4f, was right, now: %s" % (truth[key], run[key])))
            elif now and not was:
                won.append((key, "by hand %.4f, now right, was: %s" % (truth[key], other[key])))
            continue
        if b is not None and b[0]:
            same = (
                a is not None
                and a[0]
                and a[1] == b[1]
                and abs(a[2] - b[2]) <= 1e-4 * max(1.0, abs(b[2]))
            )
            if not same:
                lost.append((key, "was: %s | now: %s" % (other[key], run[key])))
        elif a is not None and a[0]:
            won.append((key, "was: %s | now: %s" % (other[key], run[key])))
    print("%d cases, %d of the %d with an exact figure right" % (len(run), n_right, len(truth)))
    for title, rows in (("lost", lost), ("new answers, to be looked at", won)):
        print("%s: %d" % (title, len(rows)))
        for key, text in rows:
            print("  %-42s %-8s %-6s %s" % (key[0], key[1], key[2], text))
    return 1 if lost else 0


if __name__ == "__main__":
    sys.exit(main())
