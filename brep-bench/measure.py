#!/usr/bin/env python3
"""measure.py <bench> <case>: what the kernel's own check says of the shape
that the bench's OCCT solution of the case builds: "valid" or "invalid"
(BRepCheck_Analyzer); "refused" where the solution throws; "none" where
there is no solution or no shape. With -v also the volume.

Runs the bench's code, as its harness does: the bench is not part of this
repository (README.md).
"""

import importlib.util
import os
import sys


def main():
    bench, case = sys.argv[1], sys.argv[2]
    kernel = os.path.join(bench, "kernels", "occt")
    path = os.path.join(kernel, "cases", case.replace("-", "_") + ".py")
    if not os.path.exists(path):
        print("none")
        return
    sys.path.insert(0, kernel)
    from OCP.BRepCheck import BRepCheck_Analyzer
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps

    spec = importlib.util.spec_from_file_location("case", path)
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
        shape = module.build()
        shape = getattr(shape, "shape", shape)
    except Exception as failure:  # (whatever the solution or the kernel throws)
        print("refused" + (" " + str(failure)[:80] if "-v" in sys.argv else ""))
        return
    if shape is None or shape.IsNull():
        print("none")
        return
    word = "valid" if BRepCheck_Analyzer(shape).IsValid() else "invalid"
    if "-v" in sys.argv:
        props = GProp_GProps()
        BRepGProp.VolumeProperties_s(shape, props)
        word += " %.4f" % props.Mass()
    print(word, flush=True)


if __name__ == "__main__":
    main()
