"""The Windows halves of the fork's ABI audit against upstream OCCT (README-msvc.md).

  msvc_audit.py exports <upstream bin> <fork bin>
      Every export of each upstream OCCT DLL must be in the fork's DLL of the same
      name, under the same decorated name. Prints what the fork lacks; exit 1 if any.

  msvc_audit.py imports <upstream bin> <application tree> [allowed ...]
      The other side: what a binary built against the fork asks of OCCT. Every OCCT
      symbol each .dll/.pyd under the tree imports must be exported by upstream's
      DLL, or that binary does not LOAD on upstream. The names given as allowed
      (FreeCAD: PMIStep.pyd, its STEP GD&T exchange) may need the fork; exit 1 when
      any other binary does.

dumpbin and undname come from PATH (an x64 developer prompt) unless DUMPBIN names
dumpbin.exe.
"""
import os
import re
import shutil
import subprocess
import sys

DUMPBIN = os.environ.get("DUMPBIN") or shutil.which("dumpbin") or "dumpbin"
UNDNAME = os.path.join(os.path.dirname(DUMPBIN), "undname.exe")


def dumpbin(flag, path):
    return subprocess.run([DUMPBIN, "/nologo", flag, path], capture_output=True, text=True,
                          errors="replace").stdout


def exports(dll):
    names = set()
    started = False
    for line in dumpbin("/exports", dll).splitlines():
        if re.match(r"\s+ordinal\s+hint\s+RVA\s+name", line):
            started = True
            continue
        if not started:
            continue
        # A forwarded export has no RVA
        m = re.match(r"\s+\d+\s+[0-9A-F]+\s+(?:[0-9A-F]{8}\s+)?(\S+)", line)
        if m:
            names.add(m.group(1))
        elif line.strip().startswith("Summary"):
            break
    return names


def undecorate(name):
    if not name.startswith("?") or not os.path.exists(UNDNAME):
        return name
    out = subprocess.run([UNDNAME, name], capture_output=True, text=True,
                         errors="replace").stdout
    m = re.search(r'is :- "(.*)"', out)
    return m.group(1) if m else name


def occt_dlls(folder):
    return {f.lower(): os.path.join(folder, f) for f in os.listdir(folder)
            if f.upper().startswith("TK") and f.lower().endswith(".dll")}


def audit_exports(up, fork):
    total, report = 0, []
    for dll in sorted(f for f in os.listdir(up) if f.lower().endswith(".dll")):
        mine = os.path.join(fork, dll)
        if not os.path.exists(mine):
            report.append("%s: MISSING DLL in the fork" % dll)
            total += 1
            continue
        missing = sorted(exports(os.path.join(up, dll)) - exports(mine))
        if missing:
            report.append("%s: %d upstream exports missing" % (dll, len(missing)))
            for n in missing:
                report.append("    %s\n        %s" % (undecorate(n), n))
            total += len(missing)
    print("\n".join(report))
    print("TOTAL upstream exports missing from the fork: %d" % total)
    return 1 if total else 0


def occt_imports(binary):
    """{dll: [symbol]} for the TK*.dll a binary imports from"""
    out, cur = {}, None
    for line in dumpbin("/imports", binary).splitlines():
        # Every imported module's header ends the list before it: an application's
        # own modules may be .pyd
        m = re.match(r"\s{4}(\S+\.(?:dll|pyd))\s*$", line, re.I)
        if m:
            name = m.group(1)
            cur = name if name.upper().startswith("TK") and name.lower().endswith(".dll") \
                else None
            continue
        if cur:
            m = re.match(r"\s+[0-9A-F]+\s+(\S+)\s*$", line)
            if m:
                out.setdefault(cur, []).append(m.group(1))
    return out


def audit_imports(up, tree, allowed):
    allowed = {a.lower() for a in allowed}
    upstream = {dll: exports(path) for dll, path in occt_dlls(up).items()}
    if not upstream:
        print("no TK*.dll in " + up)
        return 2
    binaries = []
    for root, _, files in os.walk(tree):
        if "CMakeFiles" in root:
            continue
        for f in files:
            if f.lower().endswith((".dll", ".pyd")) and not f.upper().startswith("TK"):
                binaries.append(os.path.join(root, f))
    checked, bad = 0, 0
    for b in sorted(binaries):
        imps = occt_imports(b)
        if not imps:
            continue
        checked += 1
        missing = []
        for dll, syms in imps.items():
            have = upstream.get(dll.lower())
            if have is None:
                missing.append("%s (no such library upstream)" % dll)
            else:
                missing += ["%s!%s" % (dll, s) for s in syms if s not in have]
        if not missing:
            continue
        ok = os.path.basename(b).lower() in allowed
        bad += 0 if ok else 1
        print("%s: %s imports %d symbols upstream lacks"
              % ("allowed" if ok else "DEFECT", os.path.relpath(b, tree), len(missing)))
        if not ok:
            for m in missing[:20]:
                print("    " + undecorate(m.split("!", 1)[-1]) + "\n        " + m)
    print("%d binaries import OCCT; upstream libraries: %d" % (checked, len(upstream)))
    print("LOAD AUDIT: %s" % ("FAIL" if bad else "OK"))
    return 1 if bad else 0


if __name__ == "__main__":
    if len(sys.argv) >= 4 and sys.argv[1] == "exports":
        sys.exit(audit_exports(sys.argv[2], sys.argv[3]))
    if len(sys.argv) >= 4 and sys.argv[1] == "imports":
        sys.exit(audit_imports(sys.argv[2], sys.argv[3], sys.argv[4:]))
    sys.exit(__doc__)
