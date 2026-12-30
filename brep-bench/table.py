#!/usr/bin/env python3
"""table.py make <bench> <outputs> <table> <seconds> | compare <before> <after>
            | join <upstream> <fork> [limit] | summary <upstream> <fork>

make:    the outputs of the bench's harness (run.sh) -> one line for each
         case: its result, and the seconds and the CPU seconds of its timed
         run, as the harness says them. A case the harness calls wrong is built
         once more by measure.py and asked of the kernel's own check
         (BRepCheck_Analyzer): "wrong, called valid" or "wrong, invalid".
compare: the lines that differ between two tables, and nothing else. Exit
         status 1 where a case that passed does not pass, or one turned into
         "wrong, called valid". Of results/cases.tsv the fork's columns are
         taken.
join:    two tables side by side, as results/cases.tsv has them; with
         "limit" the seconds only of the cases at the limit.
summary: the counts by result and by group, what the second lost against
         the first and what it won, as Markdown.

A case that took nine tenths of the time limit or more in either table, or
did not end in one, is "at the limit": whether it ends is the load of the
machine as much as the kernel. Such a case is neither lost nor won nor
worse; it is printed with its seconds in both, so that a kernel that has
become slower is seen there.

Results: pass; wrong, called valid; wrong, invalid; refused; crashed (an
exception out of the kernel or an assertion of the bench's solution: a
program would take either for a refusal); not ended (over the time or the
memory, or no line of the harness for it); built, not judged (the bench has
no measure for the case); locked by the bench; no solution in the bench
(its OCCT implementation has none).
"""

import collections
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
LINE = re.compile(
    r"occt\s+(pass|wrong|refused|built|crashed|timeout|missing|locked)\s+(\S+)( @ .*?)?(?:\s+([\d.]+) s\s+([\d.]+) cpu\s|\s{3,}|$)"
)
WORD = {
    "pass": "pass",
    "refused": "refused",
    "crashed": "crashed",
    "timeout": "not ended",
    "built": "built, not judged",
    "locked": "locked by the bench",
    "missing": "no solution in the bench",
}
ORDER = [
    "pass",
    "wrong, called valid",
    "wrong, invalid",
    "refused",
    "crashed",
    "not ended",
    "built, not judged",
    "locked by the bench",
    "no solution in the bench",
]


def cases_of(bench):
    """Every case the bench has: cases/<group>/<name>.md."""
    out = []
    top = os.path.join(bench, "cases")
    for group in sorted(os.listdir(top)):
        if os.path.isdir(os.path.join(top, group)):
            out += [
                group + "/" + n[:-3]
                for n in sorted(os.listdir(os.path.join(top, group)))
                if n.endswith(".md")
            ]
    return out


def make(bench, outputs, table, seconds):
    got = {}
    for name in sorted(os.listdir(outputs)):
        for line in open(os.path.join(outputs, name), errors="replace"):
            m = LINE.match(line)
            if m and not m.group(3):  # (a line with " @ " is a probe of the case, not the case)
                got[m.group(2)] = (m.group(1), m.group(4) or "", m.group(5) or "")
    rows = []
    for case in cases_of(bench):
        word, took, cpu = got.get(case, (None, "", ""))
        if word == "wrong":
            try:
                said = subprocess.run(
                    [sys.executable, "-I", os.path.join(HERE, "measure.py"), bench, case],
                    capture_output=True,
                    text=True,
                    timeout=float(seconds),
                ).stdout.strip()
            except subprocess.TimeoutExpired:
                said = ""
            result = {"valid": "wrong, called valid", "invalid": "wrong, invalid"}.get(
                said, "wrong, not checked"
            )
        else:
            result = WORD.get(word, "not ended")
        rows.append((case, result, took, cpu))
    with open(table, "w") as out:
        out.write("# time limit %g s\ncase\tresult\tseconds\tcpu seconds\n" % float(seconds))
        for row in rows:
            out.write("%s\t%s\t%s\t%s\n" % row)
    counts = collections.Counter(row[1] for row in rows)
    print(
        "%d cases: %s"
        % (
            len(rows),
            ", ".join(
                "%s %d" % (k, counts[k])
                for k in ORDER + sorted(set(counts) - set(ORDER))
                if counts[k]
            ),
        )
    )


class Table:
    """A run's own table (case, result, seconds) or, of results/cases.tsv, one kernel's columns
    (`who`: "upstream" or "fork")."""

    def __init__(self, path, who="fork"):
        self.result = collections.OrderedDict()
        self.seconds = {}
        self.cpu = {}
        self.limit = 300.0
        head = None
        for line in open(path):
            m = re.match(r"# time limit ([\d.]+) s", line)
            if m:
                self.limit = float(m.group(1))
            f = line.rstrip("\n").split("\t")
            if line.startswith("#") or len(f) < 2:
                continue
            if head is None:
                head = f
                name = "result" if "result" in f else who
                r = f.index(name)
                t = f.index("seconds" if name == "result" else who + " seconds")
                u = f.index("cpu seconds" if name == "result" else who + " cpu seconds")
                continue
            self.result[f[0]] = f[r]
            for into, at in ((self.seconds, t), (self.cpu, u)):
                try:
                    into[f[0]] = float(f[at])
                except (ValueError, IndexError):
                    into[f[0]] = None

    def at_limit(self, case):
        took = self.seconds.get(case)
        return self.result.get(case) == "not ended" or (
            took is not None and took >= 0.9 * self.limit
        )

    def took(self, case):
        took = self.seconds.get(case)
        return "no time" if took is None else "%.0f s" % took


def at_limit(a, b):
    return [c for c in a.result if a.at_limit(c) or b.at_limit(c)]


def limit_lines(a, b, names):
    out = []
    for c in at_limit(a, b):
        out.append(
            "`%s`: %s %s (%s), %s %s (%s)"
            % (c, names[0], a.result[c], a.took(c), names[1], b.result.get(c), b.took(c))
        )
    return out


def compare(before, after):
    a, b = Table(before), Table(after)
    edge = set(at_limit(a, b))
    worse = changed = 0
    for case in sorted(set(a.result) | set(b.result)):
        x, y = a.result.get(case, "not in the table"), b.result.get(case, "not in the table")
        if x == y or case in edge:
            continue
        changed += 1
        bad = (x == "pass" and y != "pass") or (y == "wrong, called valid")
        worse += bad
        print("%s %-58s %s -> %s" % ("WORSE " if bad else "      ", case, x, y))
    for line in limit_lines(a, b, ("before", "after")):
        print("LIMIT  " + line.replace("`", ""))
    print(
        "%d cases, %d changed, %d of them worse; %d at the time limit (%g s), not counted"
        % (len(set(a.result) | set(b.result)), changed, worse, len(edge), b.limit)
    )
    return 1 if worse else 0


def join(first, second, times="all"):
    """`times` "limit": the seconds only of the cases at the limit (the others' were taken with
    other work beside them, and are kept out of a table that is published)."""
    a, b = Table(first, "upstream"), Table(second)
    edge = set(at_limit(a, b))
    print("# time limit %g s" % b.limit)
    print(
        "case\tupstream\tfork\tupstream seconds\tfork seconds\tupstream cpu seconds\tfork cpu seconds"
    )
    for case in a.result:
        cells = [case, a.result[case], b.result.get(case, "")]
        for x in (a.seconds.get(case), b.seconds.get(case), a.cpu.get(case), b.cpu.get(case)):
            cells.append("" if x is None or (times == "limit" and case not in edge) else "%g" % x)
        print("\t".join(cells))


NOT_RUN = ("locked by the bench", "no solution in the bench")


def summary(first, second):
    a, b = Table(first, "upstream"), Table(second)
    ra, rb = a.result, b.result
    edge = set(at_limit(a, b))
    run = [c for c in ra if ra[c] not in NOT_RUN]
    groups = sorted({c.split("/")[0] for c in run})
    print(
        "%d cases, %d of them run. Of the others, %d: locked by the bench (open only to a kernel that"
        " passes another case first); %d: no OCCT solution in the bench.\n"
        % (
            len(ra),
            len(run),
            sum(1 for c in ra if ra[c] == NOT_RUN[0]),
            sum(1 for c in ra if ra[c] == NOT_RUN[1]),
        )
    )
    print("| result, of %d | upstream | fork |\n|---|---|---|" % len(run))
    ca, cb = collections.Counter(ra[c] for c in run), collections.Counter(rb.get(c) for c in run)
    for k in ORDER + sorted((set(ca) | set(cb)) - set(ORDER)):
        if ca[k] or cb[k]:
            print("| %s | %d | %d |" % (k, ca[k], cb[k]))
    short = ["pass", "wrong, called valid", "wrong, invalid", "refused"]
    rest = "crashed or not ended"
    print("\n| group | run | " + " | ".join(short + [rest]) + " |\n|---|---|" + "---|" * 5)
    for g in groups:
        mine = [c for c in run if c.split("/")[0] == g]
        cell = []
        for k in short + [rest]:
            n = [
                sum(
                    1
                    for c in mine
                    if (t.get(c) == k if k != rest else t.get(c) in ("crashed", "not ended"))
                )
                for t in (ra, rb)
            ]
            cell.append("%d / %d" % tuple(n) if n[0] != n[1] else "%d" % n[0])
        print("| %s | %d | %s |" % (g, len(mine), " | ".join(cell)))
    lost = [c for c in run if ra[c] == "pass" and rb.get(c) != "pass" and c not in edge]
    won = [c for c in run if ra[c] != "pass" and rb.get(c) == "pass" and c not in edge]
    print("\nLost, %d:\n" % len(lost))
    for c in lost:
        print("- `%s`: %s" % (c, rb.get(c)))
    print("\nWon, %d:\n" % len(won))
    for c in won:
        print("- `%s`: upstream %s" % (c, ra[c]))
    other = [
        c for c in run if ra[c] != rb.get(c) and c not in lost and c not in won and c not in edge
    ]
    print("\nAnother result, and a pass on neither, %d:\n" % len(other))
    for c in other:
        print("- `%s`: upstream %s, fork %s" % (c, ra[c], rb.get(c)))
    print(
        "\nAt the time limit of %g s on one of the two, neither lost nor won, %d:\n"
        % (b.limit, len(edge))
    )
    for line in limit_lines(a, b, ("upstream", "fork")):
        print("- " + line)
    timed = [c for c in run if a.cpu.get(c) and b.cpu.get(c) and c not in edge]
    if timed:
        ratios = sorted(b.cpu[c] / a.cpu[c] for c in timed)
        print(
            "\nTime, as the CPU seconds of the timed runs over the %d cases timed on both and not at the"
            " limit: the fork took %.2f times upstream's in sum, %.2f times in the middle case."
            % (
                len(timed),
                sum(b.cpu[c] for c in timed) / sum(a.cpu[c] for c in timed),
                ratios[len(ratios) // 2],
            )
        )


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else ""
    if what == "make" and len(sys.argv) == 6:
        make(*sys.argv[2:6])
    elif what == "compare" and len(sys.argv) == 4:
        sys.exit(compare(sys.argv[2], sys.argv[3]))
    elif what == "join" and len(sys.argv) in (4, 5):
        join(*sys.argv[2:])
    elif what == "summary" and len(sys.argv) == 4:
        summary(sys.argv[2], sys.argv[3])
    else:
        sys.exit(__doc__)
