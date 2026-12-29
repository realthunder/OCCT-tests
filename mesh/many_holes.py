# A flat plate with round holes, meshed: run_tests.py runs this in a process of
# its own (many_holes), to know the memory that this mesh alone takes. Says
# "RESULT nodes|triangles|area|megabytes at most|seconds".
import math
import os
import sys
import time

import FreeCAD as App
import Part

V = App.Vector
HOLES, TOLERANCE, PITCH, RADIUS = 400, 0.01, 10.0, 3.0


def most():
    # the most memory this process ever had, in MB
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [
                (n, ctypes.c_size_t)
                for n in (
                    "PeakWorkingSetSize",
                    "WorkingSetSize",
                    "QuotaPeakPagedPoolUsage",
                    "QuotaPagedPoolUsage",
                    "QuotaPeakNonPagedPoolUsage",
                    "QuotaNonPagedPoolUsage",
                    "PagefileUsage",
                    "PeakPagefileUsage",
                )
            ]

        got = Counters()
        got.cb = ctypes.sizeof(got)
        ask = ctypes.WinDLL("psapi").GetProcessMemoryInfo
        ask.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
        here = ctypes.WinDLL("kernel32").GetCurrentProcess
        here.restype = wintypes.HANDLE
        return got.PeakWorkingSetSize / 1048576 if ask(here(), ctypes.byref(got), got.cb) else -1
    import resource

    size = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return size / (1048576 if sys.platform == "darwin" else 1024)


side = int(math.ceil(math.sqrt(HOLES)))
size = PITCH * (side + 1)
wires = [Part.makePolygon([V(0, 0, 0), V(size, 0, 0), V(size, size, 0), V(0, size, 0), V(0, 0, 0)])]
for k in range(HOLES):
    at = V(PITCH * (k % side + 1), PITCH * (k // side + 1), 0)
    wires.append(Part.Wire([Part.Circle(at, V(0, 0, -1), RADIUS).toShape()]))
plate = Part.Face(wires)
t = time.time()
nodes, triangles = plate.tessellate(TOLERANCE)
t = time.time() - t
area = sum(abs((nodes[b] - nodes[a]).cross(nodes[c] - nodes[a]).z) / 2 for a, b, c in triangles)
os.write(
    1, ("RESULT %d|%d|%.6f|%.1f|%.1f\n" % (len(nodes), len(triangles), area, most(), t)).encode()
)
os._exit(0)
