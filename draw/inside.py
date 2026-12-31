#!/usr/bin/env python3
"""What differs INSIDE the cases of two runs of OCCT's own test suite (README.md).

    python3 inside.py BEFORE AFTER [-v]

BEFORE and AFTER are the folders testgrid was given by -outdir, with a log for each case in
GROUP/GRID/CASE.log. From each log the lines of values, errors and shape checks are taken, not
its verdict alone, and compared as they stand, numbers to five digits. Every case with a
difference is named, in this order; a case may be both LOST and WRONG:

    LOST   a value that was as expected is not any more, or there are more errors than before
    WRONG  an operation that was refused, or ended in an exception, gives a wrong value now:
           the errors are as many, but a wrong shape is taken for an answer
    other  the lines differ in another way: a gain, another value of what was wrong before

-v writes all the lines gone and new, else the first three of each.
Ends with 1 if a case is LOST or WRONG or was run in one of the two only, else with 0.
"""
import argparse
import collections
import os
import re
import sys

KEEP = re.compile(
    r"\s*(Mass :|Error|OK:|Faulty|Tcl Exception|An exception|Number of|Tolerance|BRepCheck"
    r"|This shape|(SOLID|SHELL|FACE|WIRE|EDGE|VERTEX)\b)"
)
# what differs from run to run, and paths
DROP = re.compile(r"CPU|ELAPSED|MEMORY|Cannot start thread|0x[0-9a-f]+|\.(png|log|brep)\b")
REAL = re.compile(r"-?\d+\.\d+(e[-+]?\d+)?")
GOOD = re.compile(r"OK:|This shape seems to be valid")
BAD = re.compile(r"Error|Faulty|Tcl Exception|An exception|BRepCheck")
REFUSED = re.compile(
    r"Tcl Exception|An exception|Error ?: .*(has failed|(can ?not|can't) be (built|performed)"
    r"|not done)"
)
VALUE = re.compile(r"Error ?: (The (area|volume|length) of|number of )")


def lines(path):
    with open(path, errors="replace") as f:
        found = [l for l in f if KEEP.match(l) and not DROP.search(l)]
    return [REAL.sub(lambda m: "%.5g" % float(m[0]), " ".join(l.split())) for l in found]


def verdict(path):
    with open(path, errors="replace") as f:
        found = re.findall(r"^CASE \S+ \S+ \S+: (.*)", f.read(), re.M)
    return found[-1] if found else "no verdict"


def cases(folder):
    found = {}
    for where, _, names in os.walk(folder):
        case = os.path.relpath(where, folder)
        if case.count(os.sep) == 1:
            for name in names:
                if name.endswith(".log"):
                    found[os.path.join(case, name[:-4])] = os.path.join(where, name)
    return found


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("before")
    parser.add_argument("after")
    parser.add_argument("-v", action="store_true", help="all the lines gone and new")
    args = parser.parse_args()
    before, after = cases(args.before), cases(args.after)
    both = sorted(set(before) & set(after))
    if not both:
        sys.exit("no case is in both folders: GROUP/GRID/CASE.log is looked for")
    lost, wrong, other = [], [], []
    for case in both:
        old, new = collections.Counter(lines(before[case])), collections.Counter(lines(after[case]))
        gone, come = list((old - new).elements()), list((new - old).elements())
        if gone or come:
            # an error in another's place, as a wrong value for a wrong one, is no loss
            worse = sum(1 for l in come if BAD.match(l)) > sum(1 for l in gone if BAD.match(l))
            is_lost = worse or any(GOOD.match(l) for l in gone)
            # what was right and is gone, and what is wrong and new, first
            gone.sort(key=lambda l: not GOOD.match(l))
            come.sort(key=lambda l: not BAD.match(l))
            is_wrong = any(REFUSED.match(l) for l in gone) and any(VALUE.match(l) for l in come)
            if is_lost:
                lost.append((case, list(gone), list(come)))
            if is_wrong:
                # here the refusals gone and the values in their place first
                gone.sort(key=lambda l: not REFUSED.match(l))
                come.sort(key=lambda l: not VALUE.match(l))
                wrong.append((case, list(gone), list(come)))
            if not is_lost and not is_wrong:
                other.append((case, gone, come))
    most = None if args.v else 3
    for word, found in (("LOST ", lost), ("WRONG", wrong), ("other", other)):
        for case, gone, come in found:
            print("%s %s: %s -> %s" % (word, case, verdict(before[case]), verdict(after[case])))
            for sign, which in (("-", gone), ("+", come)):
                for line in which[:most]:
                    print("      %s %s" % (sign, line[:110]))
    for case in sorted(set(before) ^ set(after)):
        print("ONLY  %s, in %s" % (case, args.before if case in before else args.after))
    groups = collections.Counter(case.split(os.sep)[0] for case in both)
    print("compared: %d (%s)" % (len(both), ", ".join("%s %d" % g for g in sorted(groups.items()))))
    alone = len(set(before) ^ set(after))
    counts = (len(lost), len(wrong), len(other), alone)
    print("lost %d, wrong %d, other %d, in one only %d" % counts)
    return 1 if lost or wrong or alone else 0


if __name__ == "__main__":
    sys.exit(main())
