# The fork's ABI against upstream OCCT

The rule (the user, 2026-11-27): a binary built against upstream OCCT loads
against the fork. So nothing upstream exports is gone or renamed, and no class
of upstream's changes its layout. What the fork adds lives in new functions and
new classes; a class of upstream's that needs more data gets it in a fork-only
derived class the fork's own code makes (XCAFDimTolObjects_*ObjectEx), never in
the class itself.

## Exports (Windows)

Upstream 8.0.1 built as the fork is (`tools\build-occt-upstream.cmd` on fcad-a2,
in `C:\works\sw\occt-upstream`); `dumpbin /exports` of each upstream DLL against
the fork's: every upstream export must be in the fork's under the same decorated
name. MSVC decorates a function's return type too, which the Itanium symbols on
Linux do not carry: a changed return type is a break Windows sees and Linux not.

The two lists are not the same size, and neither is the whole break alone. MSVC
exports only what is marked Standard_EXPORT; gcc exports every symbol not
hidden, private member functions and free functions included. Before the STEP/
XCAF repair (2026-11-30) Windows lacked 2 upstream exports and Linux 6
(symbols.py): run both.

## Layouts

`layout_probe.cxx`, built against upstream's headers, prints the size of every
class in `layout_members.inc` and the offset of each of its members, as
`layout_expected_<platform>.h`. `layout_check.cxx`, built against the fork's
headers, static_asserts them. On Windows (from an x64 developer prompt):

    cl /nologo /EHsc /std:c++17 /I <upstream>\inc ... layout_probe.cxx
    layout_probe > layout_expected_msvc_x64.h
    cl /nologo /EHsc /std:c++17 /c /I <fork install>\inc ... layout_check.cxx

On Linux and macOS the same with c++ (`-fsyntax-only` for the check);
`layout_expected_linux_x86_64.h` and `layout_expected_macos_arm64.h` come from
the probe built there against upstream.
