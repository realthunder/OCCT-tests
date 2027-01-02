# Regression tests for the fork's fixes met through the general fuse and the
# booleans (BOPAlgo and what it calls).
#
# Run with any FreeCAD build linked against this OCCT:
#
#     FreeCADCmd tests/fork/boolean/run_tests.py
#
# Exit code is 0 when no case fails. See README.md for what each case covers;
# models/ has a C++ driver of each fix, run against an install.

import math
import os
import subprocess
import sys
import time
import traceback

import FreeCAD as App
import Part

V = App.Vector
HERE = os.path.dirname(os.path.abspath(__file__))


def emit(line):
    # FreeCAD redirects sys.stdout into its own console, which swallows
    # script output under FreeCADCmd - write straight to fd 1.
    os.write(1, (line + "\n").encode())


# Every case here pins what the fork does. On another OCCT -- upstream's, as
# FreeCAD can load it -- they fail for want of the fork, so the suite says so
# and runs nothing. The fork is found as FreeCAD finds it, by a C function of
# its TKBRep; a FreeCAD from before Part.hasOCCTFunction runs the suite.
if hasattr(Part, "hasOCCTFunction") and not Part.hasOCCTFunction("TKBRep", "SetFuncShowTopoShape"):
    emit("SKIP: not the OCCT fork (TKBRep has no SetFuncShowTopoShape)")
    emit("summary: SKIP=1")
    sys.stdout.flush()
    os._exit(0)

results = []


def report(name, ok, what):
    results.append(ok)
    emit("%-44s %s  %s" % (name, "PASS" if ok else "FAIL", what))


def guarded(fix):
    # a fix's cases; an exception among them is a FAIL, not the end of the
    # suite (FreeCADCmd ends a script that raises with exit code 0)
    try:
        fix()
    except Exception:
        report(fix.__name__, False, "raised: " + traceback.format_exc().splitlines()[-1])


# #64: a cylinder (r 25, h 35) split by the plane y = k (z - 34.36), tilted
# off its axis, with a fuzzy value; the cylinder's seam at the cut (x = 25,
# y = 0) or turned 90 deg away. Two valid solids each time; with the seam
# away, each within 1% of its volume at no fuzzy value. (With the seam at
# the cut a fuzzy value merges the plane's crossing of the top rim into the
# seam's vertex there, valid within tolerances but read short by the volume
# integrals: only the two valid solids are asked. README.md, #64.)
def split(k, fuzzy, angle):
    cyl = Part.makeCylinder(25, 35)
    cyl.rotate(V(), V(0, 0, 1), angle)
    zc = 34.36
    pts = [V(-40, k * (-5 - zc), -5), V(-40, k * (40 - zc), 40), V(40, k * (40 - zc), 40),
           V(40, k * (-5 - zc), -5)]
    plane = Part.Face(Part.makePolygon(pts + pts[:1]))
    res = cyl.generalFuse([plane], fuzzy)[0]
    return res if res.isValid() else None, sorted(s.Volume for s in res.Solids)


def issue064():
    for k in (0.1, 0.35, 1.0):
        for angle in (0, 90):
            ref = split(k, 0.0, angle)[1]
            for fuzzy in (0.0, 0.1, 0.5, 1.0):
                res, vols = split(k, fuzzy, angle)
                ok = res is not None and len(vols) == 2 and len(ref) == 2
                if ok and not (angle == 0 and fuzzy > 0):
                    ok = all(abs(v - r) <= 1e-2 * r for v, r in zip(vols, ref))
                report("issue064_k%g_seam%d_fuzzy%g" % (k, angle, fuzzy), ok,
                       ("invalid " if res is None else "") + " ".join("%.4f" % v for v in vols))


guarded(issue064)


# #580: #580's Pad003, whose planar face 19 holds a degenerated edge with no
# 3D curve, mirrored and moved with a copy, and fused with its mirror: each
# valid, the copies of its volume, the fuse twice it less the common. The
# copy used to drop that edge's pcurve (README.md, #580).
def solid_case(name, shape, want):
    ok = shape.isValid() and abs(shape.Volume - want) <= 1e-6 * want
    invalid = "" if shape.isValid() else "invalid "
    report(name, ok, "%svol %.4f (want %.4f)" % (invalid, shape.Volume, want))


def issue580():
    pad = Part.read(os.path.join(HERE, "models", "issue580_pad003.brep"))
    v0 = pad.Volume
    mirrored = pad.mirror(V(0, 0, 0), V(0, 1, 0))
    solid_case("issue580_mirror", mirrored, v0)
    moved = pad.copy()
    move = App.Placement(V(1, 2, 3), App.Rotation(V(1, 0, 0), math.degrees(0.7))).toMatrix()
    moved.transformShape(move, True)
    solid_case("issue580_moved_copy", moved, v0)
    solid_case("issue580_fuse_mirror", pad.fuse(mirrored), 2 * v0 - pad.common(mirrored).Volume)


guarded(issue580)

# #613: a cylinder's or a cone's face, a whole turn with its seam d off
# u = 0, cut by the plane z = 0: the section is the whole circle. With the
# seam's vertex within tolerance of the circle's end (d 1e-8, 2e-8) the
# section was empty (README.md, #613).
def seam_surface(kind):
    if kind == "cylinder":
        s = Part.Cylinder()
        s.Radius = 21.2
    else:
        s = Part.Cone()
        s.SemiAngle = 0.2
        s.Radius = 21.2
    s.Center = V(0, 0, -5)
    s.Axis = V(0, 0, 1)
    return s


def issue613():
    for kind, want in (("cylinder", 2 * math.pi * 21.2),
                       ("cone", 2 * math.pi * (21.2 + 5 * math.tan(0.2)))):
        surf = seam_surface(kind)
        for d in (0.0, 1e-9, 1e-8, 2e-8, 5e-8, 1e-6):
            face = surf.toShape(d, d + 2 * math.pi, 0.0, 10.0)
            plane = Part.makePlane(100, 100, V(-50, -50, 0))
            sec = face.section(plane)
            length = sum(e.Length for e in sec.Edges)
            ok = sec.Edges and abs(length - want) <= 1e-6 * want
            report("issue613_%s_seam_%g" % (kind, d), bool(ok),
                   "%d edge(s), length %.6f (want %.6f)" % (len(sec.Edges), length, want))


guarded(issue613)

# A box under a B-spline dome, the dome's four edges filleted (r 3): the
# offsets (-2) of two fillets meeting in a mitre at a corner of the dome,
# each made alone, cut each other in one edge. Both meet the dome
# tangentially there, so the offsets are tangent at the corner's offset; the
# section passed the corner at a hair's distance and ended outside one of
# them -- no vertex there, no edge (README.md, "A section's tangent end at a
# corner").
def dome_tangent_corner():
    dome = Part.Shape()
    dome.importBrep(os.path.join(HERE, "models", "dome_fillet_r3.brep"))
    for i, j in ((3, 8), (3, 10), (7, 8), (7, 10)):
        o1 = dome.Faces[i - 1].makeOffsetShape(-2, 1e-7)
        o2 = dome.Faces[j - 1].makeOffsetShape(-2, 1e-7)
        sec = o1.section(o2)
        length = sum(e.Length for e in sec.Edges)
        ok = len(sec.Edges) == 1 and abs(length - 1.7038) <= 1e-3 * 1.7038
        report("dome_tangent_corner_mitre_%dx%d" % (i, j), ok,
               "%d edge(s), length %.4f (want 1.7038)" % (len(sec.Edges), length))


guarded(dome_tangent_corner)


# #617: the pad's two prisms on the cut of the revolution by z = 0 -- degree
# 8 B-splines of 29 spans, the knots bunched where the cut turns. The volume
# and area integrals gave a point or two a span: 92341 for 71191. Held
# against what does not come from them: each lobe's area by the shoelace
# over a dense polygon of its curve, the curve's length (README.md, "#617: a
# volume integrated a point or two a span").
def issue617_gprop():
    prisms = Part.Shape()
    prisms.importBrep(os.path.join(HERE, "models", "issue617_prisms.brep"))
    vol, area = 0.0, 0.0
    for solid in prisms.Solids:
        top = max(solid.Faces, key=lambda f: f.CenterOfMass.z)
        edge = top.OuterWire.Edges[0]
        pts = edge.discretize(Number=200001)
        lobe = 0.5 * abs(sum(p.x * q.y - q.x * p.y for p, q in zip(pts, pts[1:] + pts[:1])))
        height = top.CenterOfMass.z - min(f.CenterOfMass.z for f in solid.Faces)
        vol += lobe * height
        area += 2 * lobe + edge.Length * height
    ok = (len(prisms.Solids) == 2 and abs(prisms.Volume - vol) <= 1e-7 * vol
          and abs(prisms.Area - area) <= 1e-7 * area)
    report("issue617_gprop_bspline_prisms", ok, "vol %.4f (want %.4f), area %.4f (want %.4f)"
           % (prisms.Volume, vol, prisms.Area, area))


guarded(issue617_gprop)


# #617: the pad's prisms and the revolution they stand on. The revolution's
# profile is a closed B-spline, not periodic, and the prisms' bottom edges --
# its cut by z = 0 -- start and end on its seam circle. Their pcurves on it
# ran back across the whole v range on the last step (the trap guard's fresh
# search took the bound the walk had not come to) and were approximated in 16
# segments, too few for 29 spans: every general fuse of the two carried an
# edge of tolerance 36 to 39, and the plain one took 184 s (README.md, "#617:
# the pad's bottom edge projected across the revolution's seam").
def issue617_seam_pcurve():
    for fuzzy in (0.0, 1e-5):
        rev = Part.Shape()
        rev.importBrep(os.path.join(HERE, "models", "issue617_revolution.brep"))
        prisms = Part.Shape()
        prisms.importBrep(os.path.join(HERE, "models", "issue617_prisms.brep"))
        res, _ = rev.generalFuse([prisms], fuzzy)
        tol = max(e.Tolerance for e in res.Edges)
        report("issue617_seam_pcurve_fuzzy%g" % fuzzy, tol <= 1e-3,
               "largest edge tolerance %.3g (want <= 1e-3), %d edges" % (tol, len(res.Edges)))


guarded(issue617_seam_pcurve)


# A prism on an ellipse (height 8) offset by d with the Intersection join:
# its wall the offset surface of the prism's, its caps planes. The volume
# and area integrals of an offset took one rule of 18 points over the turn,
# 0.08% to 18% off as the ellipse narrows. Held against Steiner: the offset
# region pi a b + L d + pi d^2, its curve L + 2 pi d, L the ellipse's length
# (README.md, "An offset surface integrated at 18 points").
def offset_surface_gprop():
    for a, b, d in ((10, 5, 1), (10, 5, -1), (10, 2, 1), (6, 5, 1), (10, 1, 1), (30, 1, 1)):
        base = Part.Face(Part.Wire(Part.Ellipse(V(0, 0, 0), a, b).toShape()))
        solid = base.extrude(V(0, 0, 8)).makeOffsetShape(d, 1e-7, join=2)
        # the ellipse's length: the trapezoid sum of a periodic integrand
        n = 4000
        ts = [2 * math.pi * k / n for k in range(n)]
        length = sum(math.hypot(a * math.sin(t), b * math.cos(t)) for t in ts) * 2 * math.pi / n
        region = math.pi * a * b + length * d + math.pi * d * d
        vol, area = region * (8 + 2 * d), 2 * region + (length + 2 * math.pi * d) * (8 + 2 * d)
        walls = [f for f in solid.Faces if f.Surface.__class__.__name__ == "OffsetSurface"]
        ok = (solid.isValid() and len(walls) == 1 and abs(solid.Volume - vol) <= 1e-7 * vol
              and abs(solid.Area - area) <= 1e-7 * area)
        report("offset_surface_gprop_%gx%g_%+g" % (a, b, d), ok,
               "vol %.6f (want %.6f), area %.6f (want %.6f)"
               % (solid.Volume, vol, solid.Area, area))


guarded(offset_surface_gprop)


# A prism on an ellipse (height 8), and spheroids, half an ellipse revolved
# about its axis: the area element of an extrusion or a revolution carries
# the curve's speed under a square root, one rule of 18 points over the
# turn: 1.8e-5 to 0.45% off. Held against closed forms (README.md, "An
# ellipse's extrusion: its area integrated at 18 points").
def ellipse_length(a, b, n=4000):
    ts = [2 * math.pi * k / n for k in range(n)]
    return sum(math.hypot(a * math.sin(t), b * math.cos(t)) for t in ts) * 2 * math.pi / n


def extrusion_area_gprop():
    for a, b in ((10, 5), (10, 2), (6, 5), (10, 1), (30, 1)):
        base = Part.Face(Part.Wire(Part.Ellipse(V(0, 0, 0), a, b).toShape()))
        solid = base.extrude(V(0, 0, 8))
        vol, area = 8 * math.pi * a * b, 2 * math.pi * a * b + 8 * ellipse_length(a, b)
        ok = abs(solid.Volume - vol) <= 1e-9 * vol and abs(solid.Area - area) <= 1e-9 * area
        report("extrusion_area_gprop_prism_%gx%g" % (a, b), ok, "area %.6f (want %.6f), vol %.6f"
               % (solid.Area, area, solid.Volume))
    # a across the axis, c along it
    for a, c in ((10, 2), (10, 5), (2, 10), (5, 10)):
        if a > c:
            ell, t1, t2 = Part.Ellipse(V(a, 0, 0), V(0, 0, c), V(0, 0, 0)), -math.pi / 2, math.pi / 2
            e = math.sqrt(1 - c * c / (a * a))
            area = 2 * math.pi * a * a + math.pi * c * c / e * math.log((1 + e) / (1 - e))
        else:
            ell, t1, t2 = Part.Ellipse(V(0, 0, c), V(a, 0, 0), V(0, 0, 0)), 0, math.pi
            e = math.sqrt(1 - a * a / (c * c))
            area = 2 * math.pi * a * a * (1 + c / (a * e) * math.asin(e))
        arc = ell.toShape(t1, t2)
        p1, p2 = arc.Vertexes[0].Point, arc.Vertexes[-1].Point
        face = Part.Face(Part.Wire([arc, Part.makeLine(p2, p1)]))
        solid = Part.Solid(Part.Shell(face.revolve(V(0, 0, 0), V(0, 0, 1), 360).Faces))
        vol = 4 / 3 * math.pi * a * a * c
        ok = abs(abs(solid.Volume) - vol) <= 1e-9 * vol and abs(solid.Area - area) <= 1e-9 * area
        report("extrusion_area_gprop_spheroid_%gx%g" % (a, c), ok,
               "area %.6f (want %.6f), vol %.6f (want %.6f)" % (solid.Area, area, abs(solid.Volume), vol))


guarded(extrusion_area_gprop)


# A B-spline integrated across its knots: an ellipse's exact rational
# B-spline (four quarters, its knots C1) -- the rule of an edge on it, or of
# the face it is extruded or revolved from, ran across the knots: 1e-3 off.
# Held against closed forms (README.md, "A B-spline integrated across its
# knots").
def bspline_ellipse(a, b, quarters=4, periodic=False, plane="xy", knots=None):
    w = math.sqrt(0.5)
    pts = [(a, 0), (a, b), (0, b), (-a, b), (-a, 0), (-a, -b), (0, -b), (a, -b), (a, 0)]
    pts = pts[: 2 * quarters + 1]
    weights = [1 if i % 2 == 0 else w for i in range(len(pts))]
    if plane == "xy":
        poles = [V(x, y, 0) for x, y in pts]
    else:  # xz, from -z to +z about x >= 0 for a half
        poles = [V(y, 0, -x) for x, y in pts]
    knots = knots or list(range(quarters + 1))
    curve = Part.BSplineCurve()
    if periodic:
        curve.buildFromPolesMultsKnots(poles[:-1], [2] * (quarters + 1), knots, True, 2,
                                       weights[:-1])
    else:
        curve.buildFromPolesMultsKnots(poles, [3] + [2] * (quarters - 1) + [3], knots, False, 2,
                                       weights)
    return curve


def bspline_knots_gprop():
    def check(name, solid, vol, area):
        ok = abs(abs(solid.Volume) - vol) <= 1e-9 * vol and abs(solid.Area - area) <= 1e-9 * area
        report("bspline_knots_gprop_" + name, ok, "area %.6f (want %.6f), vol %.6f (want %.6f)"
               % (solid.Area, area, abs(solid.Volume), vol))

    for a, b, periodic in ((10, 5, False), (10, 2, False), (10, 1, False), (10, 2, True)):
        base = Part.Face(Part.Wire(bspline_ellipse(a, b, periodic=periodic).toShape()))
        check("prism_%gx%g%s" % (a, b, "_periodic" if periodic else ""), base.extrude(V(0, 0, 8)),
              8 * math.pi * a * b, 2 * math.pi * a * b + 8 * ellipse_length(a, b))
    # a plate with the ellipse cut through it: the B-spline edge reversed on its faces
    rect = Part.makePolygon([V(-15, -10, 0), V(15, -10, 0), V(15, 10, 0), V(-15, 10, 0),
                             V(-15, -10, 0)])
    plate = Part.makeFace([rect, Part.Wire(bspline_ellipse(10, 5).toShape())],
                          "Part::FaceMakerBullseye").extrude(V(0, 0, 8))
    cap = 600 - 50 * math.pi
    check("plate_hole_10x5", plate, 8 * cap, 2 * cap + 8 * (100 + ellipse_length(10, 5)))
    # an oblate spheroid 10 x 2: half the B-spline revolved, its knots
    # GeomConvert's, the middle one on the seam's middle sample
    a, c = 10, 2
    arc = bspline_ellipse(c, a, quarters=2, plane="xz",
                          knots=[1.5 * math.pi, 2 * math.pi, 2.5 * math.pi]).toShape()
    p1, p2 = arc.Vertexes[0].Point, arc.Vertexes[-1].Point
    face = Part.Face(Part.Wire([arc, Part.makeLine(p2, p1)]))
    solid = Part.Solid(Part.Shell(face.revolve(V(0, 0, 0), V(0, 0, 1), 360).Faces))
    e = math.sqrt(1 - c * c / (a * a))
    check("spheroid_%gx%g" % (a, c), solid, 4 / 3 * math.pi * a * a * c,
          2 * math.pi * a * a + math.pi * c * c / e * math.log((1 + e) / (1 - e)))


guarded(bspline_knots_gprop)


# #280: the Pocket's cut. The tool's cylinder has its rim in the plane the
# part is mirrored about; the section of the cylinder with a revolved end of
# the part runs into the corner where the rim leaves the part, tangent there
# to the arc that end meets the plane in, and stopped 0.0051 short of it. No
# solid was split: the cut was the part unchanged, the common and the fuse
# empty, with no error. The volumes wanted are those of the tool moved 0.001
# up and down, halved (README.md, "#280: a section that stops short of the
# corner it runs into").
def issue280():
    part = Part.read(os.path.join(HERE, "models", "issue280_part.brep"))
    tool = Part.read(os.path.join(HERE, "models", "issue280_tool.brep"))
    for name, want in (("cut", 70554.63), ("common", 28084.41), ("fuse", 156253.74)):
        res = getattr(part, name)(tool)
        solids = len(res.Solids)
        vol = res.Volume if solids else 0.0
        ok = res.isValid() and solids == 1 and abs(vol - want) <= 1e-5 * want
        report("issue280_pocket_%s" % name, ok,
               "%s, %d solid(s), volume %.4f (want %.2f)"
               % ("valid" if res.isValid() else "invalid", solids, vol, want))


guarded(issue280)

# #617's Pad on a torus (the model's _simple variant): the torus and the pad's
# prism, which stands on it along its own profile -- the torus' cut by
# x = 0 as the sketch keeps it, 6.1e-5 off the torus and saying so (7.3e-5):
# the profile's edge and the vertices alone ("edge"), or the wall as well, as
# FreeCAD makes the pad ("wall"). The wall is tangent to the torus at two
# points of that edge, where the second branch of their section leaves it,
# and the walking lines lose their way there. "edge" came back unfused: two
# solids, the common nothing, the cut the torus, with no error; "wall" one
# solid with a vertex of 0.041, an edge going nowhere and the fuse 3.4 short.
# The volumes wanted are those of the prism moved 0.01 along x either way,
# halved; no vertex may be looser than the profile says, and no edge has a
# face missing (README.md, "#617: a pad standing on a torus along its own
# cut").
def issue617_torus_pad():
    torus = Part.read(os.path.join(HERE, "models", "issue617_torus.brep"))
    for kind, model in (("edge", "issue617_torus_pad_edge.brep"),
                        ("wall", "issue617_torus_pad.brep")):
        pad = Part.read(os.path.join(HERE, "models", model))
        issue617_torus_pad_runs(torus, pad, kind)


def issue617_torus_pad_runs(torus, pad, kind):
    for name, want in (("cut", 70020.56), ("common", 7959.79), ("fuse", 122396.04)):
        res = getattr(torus, name)(pad)
        solids = len(res.Solids)
        vol = res.Volume if solids else 0.0
        tol = max(v.Tolerance for v in res.Vertexes) if solids else 0.0
        loose = 0
        for e in res.Edges:
            faces = res.ancestorsOfType(e, Part.Face)
            # a seam is on its one face twice; in the cut the profile is on
            # four, where the hole reaches the torus' skin along it
            if (not e.Degenerated and len(faces) % 2
                    and not (len(faces) == 1 and e.isSeam(faces[0]))):
                loose += 1
        ok = (res.isValid() and solids == 1 and abs(vol - want) <= 1e-5 * want
              and tol <= 1e-4 and loose == 0)
        report("issue617_torus_pad_%s_%s" % (kind, name), ok,
               "%s, %d solid(s), volume %.4f (want %.2f), largest vertex tolerance %.2g "
               "(want <= 1e-4), %d edge(s) with a face missing"
               % ("valid" if res.isValid() else "invalid", solids, vol, want, tol, loose))


guarded(issue617_torus_pad)


# The same pad on a torus cut through a plane of symmetry (R 30, r 12 about
# y, the plane x = 10; both curves of the cut, each its own mirror image in
# y = 0): towards +x ("forward"), towards -x ("back"), and towards +x with
# each curve cut in two near y = 0 ("split"), as FreeCAD's face maker had
# them until 2026-11-13. Several walking lines of one wall go by one tangent
# point: forward gave one solid with a vertex of 0.028 and the fuse 11.4
# short, split an invalid fuse with a vertex of 11 and half the common, and
# back was right at more than 100 s a boolean. The volumes wanted are those
# of the prism moved 0.01 along x either way, halved; the solids are counted
# (what is left of the torus beyond the plane touches the rest along the
# profile only), no vertex may be looser than the profile says (a section
# curve of "split" is given as 2.2e-4), no edge has a face missing, and none
# takes a minute (README.md, "#617: the same line more than once past a
# tangent point").
#
# And the pad on a torus about a tilted axis, on both curves of its cut by
# x = 0 (mirror images of each other only): towards +x ("tilt") and towards
# -x ("tiltback"), where two lines of one wall go by one tangent point, one of
# them given as 1.1e-3 and swinging 0.018 out of its wall past the point --
# valid, a vertex of 0.0135, the fuse 4.6 short.
def issue617_symtorus_pad():
    sym = Part.read(os.path.join(HERE, "models", "issue617_symtorus.brep"))
    tilted = Part.read(os.path.join(HERE, "models", "issue617_tilttorus.brep"))
    forward = (("cut", 68644.34, 2), ("common", 16629.04, 2), ("fuse", 126823.24, 1))
    back = (("cut", 50970.12, 4), ("common", 34303.27, 2), ("fuse", 109149.01, 1))
    tilt = (("cut", 46379.70, 2), ("common", 32890.45, 2), ("fuse", 108216.35, 1))
    tiltback = (("cut", 63229.37, 2), ("common", 16040.78, 2), ("fuse", 125066.03, 1))
    for torus, kind, model, runs, tolmax in (
            (sym, "forward", "issue617_symtorus_pad.brep", forward, 1e-4),
            (sym, "back", "issue617_symtorus_pad_back.brep", back, 1e-4),
            (sym, "split", "issue617_symtorus_pad_split.brep", forward, 3e-4),
            (tilted, "tilt", "issue617_tilttorus_pad.brep", tilt, 1e-4),
            (tilted, "tiltback", "issue617_tilttorus_pad_back.brep", tiltback, 1e-3)):
        pad = Part.read(os.path.join(HERE, "models", model))
        for name, want, nsolids in runs:
            start = time.time()
            res = getattr(torus, name)(pad)
            took = time.time() - start
            solids = len(res.Solids)
            vol = res.Volume if solids else 0.0
            tol = max(v.Tolerance for v in res.Vertexes) if solids else 0.0
            loose = 0
            for e in res.Edges:
                faces = res.ancestorsOfType(e, Part.Face)
                if (not e.Degenerated and len(faces) % 2
                        and not (len(faces) == 1 and e.isSeam(faces[0]))):
                    loose += 1
            ok = (res.isValid() and solids == nsolids and abs(vol - want) <= 1e-5 * want
                  and tol <= tolmax and loose == 0 and took < 60.0)
            report("issue617_symtorus_pad_%s_%s" % (kind, name), ok,
                   "%s, %d solid(s) (want %d), volume %.4f (want %.2f), largest vertex "
                   "tolerance %.2g (want <= %.0e), %d edge(s) with a face missing, %.1f s "
                   "(want < 60)"
                   % ("valid" if res.isValid() else "invalid", solids, nsolids, vol, want,
                      tol, tolmax, loose, took))


guarded(issue617_symtorus_pad)


# One half of the +x prism with the torus, the two moved together -- by k, 2k
# and 3k mm for an even k, turned k degrees about z for an odd one, which
# changes nothing but the last bits of the coordinates. A walking line that
# comes to one of the two points where the wall is tangent to the torus goes
# on along the profile or on the other branch, by rounding; one that took the
# profile at the first point and the other branch at the second was dropped
# for a line already there, and the first branch with it: the common empty,
# the cut the whole torus and the fuse two solids, valid and with no error, at
# 17 of the first 64 (x86 Linux: 15 of these 16 places in one half or both;
# which ones is another matter on another machine). The three volumes are wrong together, so no sum of them
# tells: each is compared (README.md, "One line for two branches of a
# section").
def issue617_moved_pad():
    torus = Part.read(os.path.join(HERE, "models", "issue617_symtorus.brep"))
    pads = Part.read(os.path.join(HERE, "models", "issue617_symtorus_pad.brep")).Solids
    places = (0, 2, 3, 7, 8, 10, 11, 12, 16, 17, 20, 22, 23, 26, 27, 28)
    wants = (("common", 8314.5195, places), ("cut", 76958.8626, (3, 8, 12, 27)),
             ("fuse", 106048.3119, (3, 8, 12, 27)))
    for half, pad in enumerate(pads):
        for name, want, ks in wants:
            bad, tol = [], 0.0
            for k in ks:
                a, b = torus.copy(), pad.copy()
                for s in (a, b):
                    if k % 2:
                        s.rotate(V(0, 0, 0), V(0, 0, 1), k)
                    else:
                        s.translate(V(k, 2 * k, 3 * k))
                res = getattr(a, name)(b)
                tol = max([tol] + [v.Tolerance for v in res.Vertexes])
                if not (res.isValid() and len(res.Solids) == 1
                        and abs(res.Volume - want) <= 1e-5 * want):
                    bad.append("%d: %s, %d solid(s), %.4f" % (
                        k, "valid" if res.isValid() else "invalid", len(res.Solids), res.Volume))
            report("issue617_moved_pad_%d_%s" % (half, name), not bad and tol <= 3e-4,
                   "%d of %d places wrong (want one solid, %.4f)%s, largest vertex tolerance "
                   "%.2g (want <= 3e-04)"
                   % (len(bad), len(ks), want,
                      " [" + "; ".join(bad) + "]" if bad else "", tol))


guarded(issue617_moved_pad)


# A line walked one way only. The walk of a section starts at a point of it,
# goes to its end, and back at the start goes the other way; where it turned
# back on itself at a point where the faces are tangent it stopped there, and
# what lies the other way of the start was never walked. A sphere and a
# cylinder that touch in one point (Viviani's curve, an eight through that
# point), as B-spline surfaces so that the section is walked, moved together
# as above, in both orders: the section's length, 4 R sqrt(2) E(1/sqrt(2)),
# was 13.67 to 18.88 at 9 of these 48 -- short, and long where a line went
# round for the missing piece. And the prism of issue617_symtorus_pad_back,
# whose line began 0.24 short of its corner at 12 of 192 places: the common
# empty (README.md, "A section walked from its start one way only"). And the
# two bodies turned by whole degrees about (1,2,3), where the walk starts at a
# pole of the sphere: a step in U was measured by the coordinates' rounding,
# grew to 1.4e21, and no section came of it at all, at 20 of 720 on x86 Linux
# (README.md, "A step without bounds at a pole").
def section_walked_both_ways():
    want = 15.2808
    sphere = Part.makeSphere(2).toNurbs()
    cyl = Part.makeCylinder(1, 6, V(1, 0, -3)).toNurbs()
    for order in ("sphere first", "cylinder first"):
        bad = []
        for k in range(24):
            a, b = sphere.copy(), cyl.copy()
            for s in (a, b):
                if k % 2:
                    s.rotate(V(0, 0, 0), V(1, 2, 3), 7 * k)
                else:
                    s.translate(V(k, 2 * k, 3 * k))
            sec = a.section(b) if order == "sphere first" else b.section(a)
            if abs(sec.Length - want) > 1e-3:
                bad.append("%d: %.4f" % (k, sec.Length))
        report("section_walked viviani, %s" % order, not bad,
               "%d of 24 places wrong (want length %.4f)%s"
               % (len(bad), want, " [" + "; ".join(bad) + "]" if bad else ""))

    # those that had none on x86 Linux and on arm64 macOS
    degrees = (5, 15, 18, 21, 30, 42, 46, 88, 118, 124, 146, 151, 155, 159, 177, 183, 194, 220,
               228, 229, 238, 278, 328, 341, 344, 350, 353, 356)
    for order in ("sphere first", "cylinder first"):
        bad = []
        for k in degrees:
            a, b = sphere.copy(), cyl.copy()
            for s in (a, b):
                s.rotate(V(0, 0, 0), V(1, 2, 3), k)
            sec = a.section(b) if order == "sphere first" else b.section(a)
            if abs(sec.Length - want) > 1e-3:
                bad.append("%d: %.4f" % (k, sec.Length))
        report("section_walked viviani by degrees, %s" % order, not bad,
               "%d of %d places wrong (want length %.4f)%s"
               % (len(bad), len(degrees), want, " [" + "; ".join(bad) + "]" if bad else ""))

    torus = Part.read(os.path.join(HERE, "models", "issue617_symtorus.brep"))
    pads = Part.read(os.path.join(HERE, "models", "issue617_symtorus_pad_back.brep")).Solids
    want = 17151.6331
    for half, pad in enumerate(pads):
        bad = []
        for k in (0, 1, 5, 14, 19, 35, 38, 41, 61, 77, 78, 87):
            a, b = torus.copy(), pad.copy()
            for s in (a, b):
                if k % 2:
                    s.rotate(V(0, 0, 0), V(0, 0, 1), k)
                else:
                    s.translate(V(k, 2 * k, 3 * k))
            res = a.common(b)
            if not (res.isValid() and len(res.Solids) == 1
                    and abs(res.Volume - want) <= 1e-5 * want):
                bad.append("%d: %s, %d solid(s), %.4f" % (
                    k, "valid" if res.isValid() else "invalid", len(res.Solids), res.Volume))
        report("section_walked pad back %d" % half, not bad,
               "%d of 12 places wrong (want one solid, %.4f)%s"
               % (len(bad), want, " [" + "; ".join(bad) + "]" if bad else ""))


guarded(section_walked_both_ways)


# A walk that stands. Near a point where two B-spline surfaces are all but
# tangent the walk of their section went to and fro in one place, in steps
# under the tolerance, until its 250000th point; the curve made of that had
# 25891 knots for 0.0007 of length, and the first projections of a vertex on
# it were not through after 17 minutes. The two faces are one of #876's part and the sliver a fillet
# of 0.3 leaves beside it (README.md, "A walk that stands"). And two that lie
# on each other for a length, one mirrored: there the line is led on through
# the tangent zone, which had no limit of points at all, and took gigabytes
# (README.md, "A walk that stands in a tangent zone"). In a process of its
# own, so that it ends on a kernel that does not. The loops beside them are
# small closed sections, which are not to be taken for a walk that stands.
def walk_that_stands():
    exe = sys.executable  # the program that runs this, by whatever name
    limit = 120
    t = time.time()
    try:
        out = subprocess.run([exe, os.path.join(HERE, "standing_walk.py")], timeout=limit,
                             stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT).stdout.decode("utf-8", "replace")
    except subprocess.TimeoutExpired:
        report("walk_that_stands issue876", False, "not back after %d s" % limit)
        return
    got = {}
    for line in out.replace("\r", "\n").split("\n"):
        if line.startswith("RESULT "):
            name, edges, length, knots = line[7:].split("|")
            got[name] = (int(edges), float(length), int(knots))
    for name in ("two", "two back", "mirrored", "mirrored back"):
        edges, length, knots = got.get(name, (0, 0.0, 0))
        report("walk_that_stands issue876, %s" % name, edges > 0 and knots <= 100,
               "%d edge(s), %.4f long, at most %d knots (want some, and <= 100), %.0f s"
               % (edges, length, knots, time.time() - t))
    bad = ["%s: %.3f" % (n, got.get("loop " + n, (0, 0.0, 0))[1]) for n in ("0.0001", "0.001", "0.01")
           if abs(got.get("loop " + n, (0, 0.0, 0))[1] / 9.156 - 1) > 0.05]
    report("walk_that_stands small loops", not bad,
           "%d of 3 wrong (want 9.156 of the radius within 5%%)%s"
           % (len(bad), " [" + "; ".join(bad) + "]" if bad else ""))


guarded(walk_that_stands)


# The prism of cut curves moved into the symmetric torus, 0.003, 0.01 and
# 0.05 along -x. Its bottom edge crosses the torus at a grazing angle near
# each tangent point; the vertex made there had its tolerance stretched to
# 0.3, the length the edge lies on the torus each way, and was put on a
# section line that only passes it, 0.046 off. Five edges in one vertex
# 0.046 wide, a face of the torus not made: the common nothing, the cut the
# torus less 31 and the fuse 38 short, valid and with no error. The volumes
# wanted are the prism of whole curves' own at the same places, which was
# right (README.md, "A vertex stretched onto a line that passes it"). The
# prism's own tolerance is 8.07e-5 and the results' vertices have 8.08e-5 on
# x86; on arm64 one section edge of the cut and the common at 0.01 ends
# 3.7e-5 from its vertex, which gets 1.24e-4 (the volumes the same). The
# fault was vertices of 0.0023, so the limit is 2e-4.
def issue617_symtorus_sunk():
    torus = Part.read(os.path.join(HERE, "models", "issue617_symtorus.brep"))
    split = Part.read(os.path.join(HERE, "models", "issue617_symtorus_pad_split.brep"))
    for depth, wants in ((0.003, (68641.43, 16631.95, 126820.33)),
                         (0.01, (68634.65, 16638.73, 126813.55)),
                         (0.05, (68595.89, 16677.49, 126774.79))):
        pad = split.copy()
        pad.translate(App.Vector(-depth, 0, 0))
        for name, want, nsolids in zip(("cut", "common", "fuse"), wants, (2, 2, 1)):
            res = getattr(torus, name)(pad)
            solids = len(res.Solids)
            vol = res.Volume if solids else 0.0
            tol = max(v.Tolerance for v in res.Vertexes) if solids else 0.0
            ok = (res.isValid() and solids == nsolids and abs(vol - want) <= 1e-5 * want
                  and tol <= 2e-4)
            report("issue617_symtorus_sunk_%g_%s" % (depth, name), ok,
                   "%s, %d solid(s) (want %d), volume %.4f (want %.2f), largest vertex "
                   "tolerance %.2g (want <= 2e-4)"
                   % ("valid" if res.isValid() else "invalid", solids, nsolids, vol, want, tol))


guarded(issue617_symtorus_sunk)


# #617's Pad itself: the revolution fused with the two prisms padded from its
# cut by z = 0 (README.md, "#617: a pad's wall standing on a revolution along
# its bottom edge"). The right volume is 127114 (the prisms 0.01 above or
# below the cut give 127121 and 127107). The tangent points are no longer
# reached by growing their vertices to the walking lines (0.0023): a curve is
# made from each line to its point.
def issue617_pad_fuse():
    rev = Part.read(os.path.join(HERE, "models", "issue617_revolution.brep"))
    prisms = Part.read(os.path.join(HERE, "models", "issue617_prisms.brep"))
    res = rev.fuse(prisms)
    solids = len(res.Solids)
    vol = res.Volume if solids else 0.0
    tol = max(v.Tolerance for v in res.Vertexes) if solids else 0.0
    ok = res.isValid() and solids == 1 and abs(vol - 127114) <= 20 and tol <= 1e-4
    report("issue617_pad_fuse", ok,
           "%s, %d solid(s), volume %.4f (want 127114 +- 20), largest vertex tolerance %.2g "
           "(want <= 1e-4)" % ("valid" if res.isValid() else "invalid", solids, vol, tol))


guarded(issue617_pad_fuse)

# #474's Helix002, a helical thread: points outside it that
# BRepClass3d_SolidClassifier said inside (a line crossing a B-spline flank
# just inside its rim was lost by IntCurvesFace_Intersector, whose polyhedron
# of the flank measured how far its border chords are from the rim on even
# steps it does not have), and the common of a line through the solid with it,
# which kept the part outside (README.md, "#474: a point outside a helix said
# inside it").
def issue474_helix_classify():
    helix = Part.read(os.path.join(HERE, "models", "issue474_helix.brep"))
    points = [(10.875, -12.661, 17.151), (12.7236, -7.6476, 12.1118), (12.5155, -12.1097, 29.2421),
              (13.2945, -8.6270, 28.0298), (12.7915, -7.0546, 25.2969), (12.5694, 7.2925, 24.5869),
              (13.1348, -10.5992, 29.5003)]
    said = [q for q in points if helix.isInside(V(*q), 1e-7, True)]
    report("issue474_helix_points", not said,
           "%d of %d points outside the solid said inside (want 0)" % (len(said), len(points)))
    p, d = V(10.875, -12.661, 17.151), V(-0.047987, 0.971357, -0.232727)
    com = helix.common(Part.makeLine(p - d * 0.001, p + d * 60))
    report("issue474_helix_line_common", len(com.Edges) == 1 and abs(com.Length - 6.7904) <= 1e-3,
           "%d edge(s), length %.4f (want 1, 6.7904)" % (len(com.Edges), com.Length))


guarded(issue474_helix_classify)


# #474's coil with the upright edge at its foot filleted: points said on the
# wrong side of it, and the common of a line with it, which kept the part
# outside. The coil's first helical face ends 1.7e-8 past a knot of its
# surface, and the polyhedron IntCurvesFace_Intersector made of it had a
# last row of triangles that wide for its border: a line crossing the face
# near its edge was lost (README.md, "A face that ends a hair past a knot of
# its surface").
def issue474_coil_classify():
    coil = Part.read(os.path.join(HERE, "models", "issue474_coil_edge_filleted.brep"))
    outside = [(-12.958, -0.347, 9.870), (-12.883, -0.886, 9.834)]
    inside = [(-12.896, -0.814, 11.676), (-12.885, -0.931, 11.869)]
    wrong = ([q for q in outside if coil.isInside(V(*q), 1e-7, True)]
             + [q for q in inside if not coil.isInside(V(*q), 1e-7, True)])
    report("issue474_coil_points", not wrong,
           "%d of %d points said on the wrong side of the solid (want 0)"
           % (len(wrong), len(outside) + len(inside)))
    p, d = V(-12.958, -0.347, 9.870), V(-0.001308, 0.061261, 0.998121)
    com = coil.common(Part.makeLine(p - d * 0.3, p + d * 2.0))
    report("issue474_coil_line_common", len(com.Edges) == 1 and abs(com.Length - 0.8509) <= 1e-3,
           "%d edge(s), length %.4f (want 1, 0.8509)" % (len(com.Edges), com.Length))


guarded(issue474_coil_classify)


# The prisms padded from #617's cuts, their walls extrusions of B-splines:
# points outside them said inside. The point's line passed through a bulge
# of a wall, crossing it twice close by, a few degrees off its tangent
# plane or less, and IntCurvesFace_Intersector returned the second crossing
# alone, going out. A line whose first crossing grazes the face is not
# believed alone (README.md, "A line that grazes a face").
def issue617_grazing_classify():
    for tag, name, points in (
            ("tilt", "issue617_tilttorus_pad.brep",
             [(24.190250, 31.107302, -26.782223), (10.668823, 30.842055, -25.857114),
              (-4.417922, 5.393937, -38.464740), (5.556987, 29.908879, -22.223268),
              (61.275644, 5.484870, -35.884340)]),
            ("tiltback", "issue617_tilttorus_pad_back.brep",
             [(-64.417922, 5.393937, -38.464740), (-56.791860, 30.220370, -23.466659),
              (-18.876547, 31.332908, -27.669281), (-16.536926, 31.875933, -29.833540),
              (-16.616102, 31.442742, -28.171500), (1.275644, 5.484870, -35.884340),
              (-19.710294, 29.986907, -22.564094), (-35.809750, 31.107302, -26.782223)]),
            ("sym", "issue617_symtorus_pad_split.brep", [(22.792941, 13.425282, 29.594097)])):
        pads = Part.read(os.path.join(HERE, "models", name))
        said = [q for q in points if pads.isInside(V(*q), 1e-7, True)]
        report("issue617_%s_pad_points" % tag, not said,
               "%d of %d points outside the prisms said inside (want 0)"
               % (len(said), len(points)))


guarded(issue617_grazing_classify)


# #631's Fillet001 with two edges at a vertex chamfered at 1, the corner set
# back and closed by a patch with edges of tolerance 0.011: points inside
# the solid that BRepClass3d_SolidClassifier said outside. Its line from the
# point passed such an edge within the edge's tolerance, 0.008 from its
# curve, and the pass was taken for a crossing into the solid, as of a line
# through the edge (README.md, "A line that passes an edge within its
# tolerance").
def issue631_chamfer_classify():
    solid = Part.read(os.path.join(HERE, "models", "issue631_chamfer_corner.brep"))
    points = [(46.955725, 37.499967, 94.849289), (45.004238, 36.470048, 92.334427),
              (46.088384, 37.300863, 93.738921), (47.028547, 38.460188, 95.627670),
              (45.918066, 38.248505, 94.513218), (46.490766, 38.643030, 95.362799),
              (47.462874, 37.663013, 95.246202), (46.673168, 37.377404, 94.545603),
              (46.843711, 37.733031, 94.788969), (47.461501, 37.914552, 95.870643),
              (45.799292, 37.038818, 93.248019), (45.665392, 38.194349, 94.241543),
              (46.968651, 38.873260, 95.988404)]
    said = [q for q in points if not solid.isInside(V(*q), 1e-7, True)]
    report("issue631_chamfer_points", not said,
           "%d of %d points inside the solid said outside (want 0)" % (len(said), len(points)))
    # #962 with two edges chamfered at 0.3, the corner set back, a patch with
    # edges of 0.0024: the line passes one of them 0.0008 from its curve and
    # crosses the edge's two faces a thousandth either side of the pass, in
    # and then out; the first crossing made the point outside.
    solid = Part.read(os.path.join(HERE, "models", "issue962_chamfer_corner.brep"))
    points = [(38.409, 26.466, 14.86), (38.428167, 26.430298, 14.902213)]
    said = [q for q in points if not solid.isInside(V(*q), 1e-7, True)]
    report("issue962_chamfer_points", not said,
           "%d of %d points inside the solid said outside (want 0)" % (len(said), len(points)))


guarded(issue631_chamfer_classify)


# The filleted tube's top removed 1.5 inward (thickness sec 105): the wall
# with a sealed cavity, the cavity's roof two tubes as B-splines, each a
# strip 0.58 wide of a surface 50 round. Points in the material above the
# cavity said outside: the line from the point crossed a strip 0.03 from its
# edge, and the polyhedron IntCurvesFace_Intersector looks for crossings on
# -- 20 samples either way, its facets 0.1 off the surface round, its rows
# 0.03 across -- ended at the face's bounds, so the line passed its last
# facet by. The polyhedron reaches past the bounds by its sag now
# (README.md, "A line that crosses a face nearer its border than the
# facets' sag").
def tube_cavity_classify():
    solid = Part.read(os.path.join(HERE, "models", "tube_sealed_cavity.brep"))
    points = [(5.844742553333418, -6.800981997991345, 11.879971117546765),
              (-8.787711054101528, 1.142866258707752, 11.936822531014494),
              (-8.120154, -0.688250, 11.153003), (5.685867, -6.660454, 11.609178),
              (-8.606669, 0.391817, 11.826856), (5.929184, -6.700331, 11.823056),
              (-8.332290, 0.007389, 11.397841), (-8.210914, -0.601261, 11.322987),
              (-8.789280, 1.259816, 11.916995)]
    said = [q for q in points if not solid.isInside(V(*q), 1e-7, True)]
    report("tube_cavity_points", not said,
           "%d of %d points inside the solid said outside (want 0)" % (len(said), len(points)))


guarded(tube_cavity_classify)


# The tube with its top edges filleted, its inner wall removed 1.002 inward
# (thickness sec 105): the rim round the wall's tangent edge is a tube as a
# B-spline, 20 samples round it, the facets of its polyhedron 0.09 inside
# it. A line 8 degrees off that surface, crossing it 0.37 from the tube's
# end, crosses the facets' planes beyond the last facet, where the surface
# ends and no facet can be added: the interference of a segment with the
# facets through a grid of their boxes looked for a crossing of the facet
# alone, where the one without a grid allows the facets' deflection. Five
# points in the material under the top, said outside (README.md, "A line
# that passes the last facet within the facets' deflection").
def tube_rim_classify():
    solid = Part.read(os.path.join(HERE, "models", "tube_inner_wall_in.brep"))
    points = [(-7.297521750703828, 0.6405514836882666, 11.680413377932933),
              (-7.124092, -0.079036, 11.338356), (-7.127454, -0.117618, 11.346981),
              (-7.368267, 0.906140, 11.793830), (-7.251724, 0.493717, 11.594139)]
    said = [q for q in points if not solid.isInside(V(*q), 1e-7, True)]
    report("tube_rim_points", not said,
           "%d of %d points inside the solid said outside (want 0)" % (len(said), len(points)))


guarded(tube_rim_classify)


# #617's revolution, a solid of one face: the classifier's lines from a
# point are aimed at points of the faces, one a face, and here there is one
# face. From seven points outside the solid that line touches the face
# 0.00 to 0.03 degrees off its tangent plane, its two crossings 0.002 to
# 0.02 apart; one is found, and the point was IN. A grazing first crossing
# was settled by the next line, and there was none. Now the classifier
# takes lines of its own then (README.md, "A solid of one face: a grazing
# line with none to settle it").
def revolution_grazing_classify():
    solid = Part.read(os.path.join(HERE, "models", "issue617_revolution.brep"))
    points = [(8.147271, -49.760056, -43.372026), (18.149499, -42.189966, -44.058360),
              (39.847692, -27.005943, -35.422112), (22.841670, -40.121910, -32.318908),
              (-0.512306, -55.940896, -45.477254), (8.61304, -51.56203, -25.43012),
              (38.39618, -28.03468, -36.27586)]
    said = [q for q in points if solid.isInside(V(*q), 1e-7, True)]
    report("issue617_revolution_grazing_points", not said,
           "%d of %d points outside the solid said inside (want 0)" % (len(said), len(points)))


guarded(revolution_grazing_classify)


# A solid made of a compsolid (BRepLib_MakeSolid): the faces met once, in
# the order they are met. They came out of a map keyed by the shape, in the
# order of the addresses the faces happened to have -- another from one run
# to the next (FreeCAD's Connect of a box and a cylinder, #523: an edge of
# the result Edge3 in one run and Edge6 in the next). Here the pieces of a
# box and a cylinder's general fuse, as Connect merges them (README.md, "A
# solid of a compsolid, its faces in another order every run").
def makesolid_face_order():
    box = Part.makeBox(10, 10, 10)
    cyl = Part.makeCylinder(2, 10)
    pieces = box.generalFuse([cyl])[0].Solids
    comp = Part.CompSolid(pieces)
    met, count = [], []
    for sh in comp.Shells:
        for f in sh.Faces:
            for k, g in enumerate(met):
                if g.isSame(f):
                    count[k] += 1
                    break
            else:
                met.append(f)
                count.append(1)
    want = [f for f, n in zip(met, count) if n % 2]
    solid = Part.makeSolid(comp)
    got = solid.Faces
    ok = len(got) == len(want) and all(a.isSame(b) for a, b in zip(got, want))
    report("makesolid_face_order", ok and solid.isValid(),
           "%d faces (want %d), %s the order they are met in, %s" % (
               len(got), len(want), "in" if ok else "NOT in",
               "valid" if solid.isValid() else "invalid"))


guarded(makesolid_face_order)


# What the pieces of an edge generate comes in the order of the pieces: a 2D
# offset widens an open wire, cuts an arc of it into pieces first, and gave
# what they made in the order of their addresses, another one from recompute
# to recompute. FreeCAD's names of the result count along that list, so they
# changed places. One map of names to places in 40 recomputes, for each wire.
# The last five came in one order before as well.
def offset_wire_generated_order():
    def arc(r, a, b, c=(0, 0, 0)):
        return Part.makeCircle(r, V(*c), V(0, 0, 1), a, b)

    def line(a, b):
        return Part.makeLine(V(*a), V(*b))

    def rounded(w, h, r):
        return [line((r, 0, 0), (w - r, 0, 0)), arc(r, 270, 360, (w - r, r, 0)),
                line((w, r, 0), (w, h - r, 0)), arc(r, 0, 90, (w - r, h - r, 0)),
                line((w - r, h, 0), (r, h, 0)), arc(r, 90, 180, (r, h - r, 0)),
                line((0, h - r, 0), (0, r, 0)), arc(r, 180, 270, (r, r, 0))]

    spline = Part.BSplineCurve()
    spline.interpolate([V(0, 0, 0), V(5, 4, 0), V(10, -3, 0), V(16, 5, 0)])
    ellipse = Part.Arc(Part.Ellipse(V(), 9, 4), 0, 2.2)
    # name, edges of the wire, offset, edges and length of the result
    wires = [("arc 90 deg", [arc(5, 0, 90)], 1, 6, 21.9911),
             ("arc 90 deg, -1", [arc(5, 0, 90)], -1, 6, 21.9911),
             ("arc 45 deg", [arc(5, 0, 45)], 1, 6, 14.1372),
             ("spline", [spline.toShape()], 0.5, 10, 60.3001),
             ("arc of an ellipse", [ellipse.toShape()], 0.5, 8, 35.0697),
             ("arc 270 deg", [arc(5, 0, 270)], 1, 4, 53.4071),
             ("two arcs in a row", [arc(5, 0, 90), arc(5, 180, 270, (0, 10, 0))], 1, 6, 37.6991),
             ("arc and line", [arc(5, 0, 90), line((0, 5, 0), (-10, 5, 0))], 1, 6, 41.9911),
             ("closed, outward", rounded(30, 20, 4), 2, 8, 105.6991),
             ("closed, inward", rounded(30, 20, 4), -2, 8, 80.5664)]
    doc = App.newDocument("OffsetOrder")
    held = []  # so that the addresses are not the same each time
    for name, edges, value, count, length in wires:
        source = doc.addObject("Part::Feature", "Source")
        source.Shape = Part.Wire(Part.__sortEdges__(edges))
        offset = doc.addObject("Part::Offset2D", "Offset")
        offset.Source = source
        offset.Value = value
        maps = set()
        for i in range(40):
            held.append(bytearray(1000 + 137 * len(held)))
            offset.touch()
            doc.recompute()
            shape = offset.Shape
            maps.add(tuple(sorted(
                (n, tuple(round(x, 3) + 0.0 for x in shape.getElement(e).CenterOfMass))
                for n, e in shape.ElementMap.items() if e.startswith("Edge"))))
        got = len(shape.Edges), shape.Length
        ok = len(maps) == 1 and got[0] == count and abs(got[1] - length) < 1e-3
        report("offset_order " + name, ok,
               "%d maps of names in 40 recomputes (want 1), %d edges (%d), length %.4f (%.4f)" % (
                   len(maps), got[0], count, got[1], length))
    App.closeDocument(doc.Name)


guarded(offset_wire_generated_order)

# A face's normal asked for at a point where it has none. 11d03d433c splits
# an edge that lies on a face of the other argument where its own face is
# tangent to that face, and for it took the own face's normal along the edge
# with BOPTools_AlgoTools3D::GetNormalToFaceOnEdge(), which throws where the
# surface is singular: a revolution's point on its axis, a sphere's pole, a
# cone's apex. The throw ended the intersection and the boolean was refused
# (BOPAlgo_AlertIntersectionFailed), where upstream answers. Three of the
# public brep-bench (github.com/bmander/brep-bench at 51575ef), the arguments
# as its solutions pass them: a ball swung across its own centre line and a
# disc turned about a line through its rim (fused with what their faces
# sweep), a Meissner body (the Reuleaux tetrahedron less an edge's bite).
# The volumes are upstream 8.0.1's.
def normal_at_a_pole():
    def model(name):
        return Part.read(os.path.join(HERE, "models", "bench_" + name + ".brep"))

    for name, tools, cut, want in (
        ("ball_swung", 2, False, 59.3332),
        ("coin_turned", 3, False, 46.5470),
        ("meissner", 1, True, 421.3918),
    ):
        base = model(name + "_a0")
        others = [model("%s_t%d" % (name, i)) for i in range(tools)]
        try:
            made = base.cut(others) if cut else base.fuse(others)
            got = made.Volume
            ok = abs(got - want) < 1e-3
            detail = "volume %.4f (%.4f)" % (got, want)
        except Exception as e:
            ok = False
            detail = "refused: %s" % str(e)[:80]
        report("pole_normal " + name, ok, detail)


guarded(normal_at_a_pole)


# Defeaturing: a round removed, the faces beside it run on until they meet
# again (README.md, "Defeaturing: the piece of a face beyond"). Each case is a
# plain solid, some of its edges rounded, and the rounds removed again: the
# solid as it was, within 1e-6 of its volume and valid. Before the fix the
# kernel gave the whole ball for half a ball, a ball for a domed post, a plain
# hole for a countersunk one, and left a cone with a tip as it was, all
# without a word; official OCCT does so still.
def defeaturing_rounds():
    V = App.Vector

    def mid(e):
        return e.valueAt((e.FirstParameter + e.LastParameter) / 2)

    def rim(z, r):
        return lambda e: abs(mid(e).z - z) < 1e-6 and abs(math.hypot(mid(e).x, mid(e).y) - r) < 1e-6

    def edges(s, test):
        out = []
        for e in s.Edges:
            try:
                if not e.Degenerated and test(e):
                    out.append(e)
            except Exception:
                pass  # a pole's edge has no curve
        return out

    def new_faces(q, s):
        # the faces the rounding (or the chamfer of a cone's edge) made: of a
        # kind of surface the solid had none of
        return [
            f for f in q.Faces if not any(f.Surface.TypeId == g.Surface.TypeId for g in s.Faces)
        ]

    def case(name, s, r, test, right=None, turn=None, keep=None, chamfer=False, pick=None):
        name = "defeature " + name
        try:
            es = edges(s, test)
            q = s.makeChamfer(r, es) if chamfer else s.makeFillet(r, es)
            fs = [f for f in q.Faces if pick(f)] if pick else new_faces(q, s)
            if turn:
                q = q.copy()
                q.rotate(V(0, 0, 0), turn[0], turn[1])
                fs = new_faces(q, s)
            if keep:
                fs = [f for f in fs if keep(f)]
            want = s.Volume if right is None else right
            if not fs:
                report(name, False, "no face to remove")
                return
            d = q.defeaturing(fs)
            ok = abs(d.Volume - want) <= 1e-6 * max(1.0, want) and d.isValid()
            report(
                name,
                ok,
                "%d removed: %.6f (%.6f), valid %s, %d faces"
                % (len(fs), d.Volume, want, d.isValid(), len(d.Faces)),
            )
        except Exception as e:
            report(name, False, "raised: " + " ".join(str(e).split())[:70])

    ball = Part.makeSphere(5)

    def half_ball(axis=None, ang=0.0):
        b = ball.copy()
        if axis:
            b.rotate(V(0, 0, 0), axis, ang)
        return b.common(Part.makeBox(20, 20, 10, V(-10, -10, 0)))

    # half a ball, its rim rounded; the ball's seam and poles turned several ways
    for tag, axis, ang in (
        ("", None, 0),
        ("_seam_z40", V(0, 0, 1), 40),
        ("_axis_x30", V(1, 0, 0), 30),
        ("_axis_x90", V(1, 0, 0), 90),
        ("_axis_x180", V(1, 0, 0), 180),
        ("_axis_xy45", V(1, 1, 0), 45),
        ("_axis_y137", V(0, 1, 0), 137),
    ):
        case("half_ball_rim" + tag, half_ball(axis, ang), 1, rim(0, 5))
    case("ball_cap_rim", ball.common(Part.makeBox(20, 20, 20, V(-10, -10, 3))), 0.5, rim(3, 4))
    case(
        "ball_flat_below_rim",
        ball.common(Part.makeBox(20, 20, 20, V(-10, -10, -3))),
        0.5,
        rim(-3, 4),
    )
    case(
        "ball_flat_above_rim", ball.cut(Part.makeBox(12, 12, 6, V(-6, -6, 2))), 0.5, rim(2, 21**0.5)
    )

    # a post with a cap of a ball (the bench's): the sphere meets the cylinder
    # a second time, at the post's foot
    cyl = Part.makeCylinder(4, 6)
    cap = Part.makeSphere(5, V(0, 0, 3)).common(Part.makeBox(20, 20, 10, V(-10, -10, 6)))
    post = cyl.fuse(cap).removeSplitter()
    case("domed_post_rim", post, 1, rim(6, 4))
    for a in (57.3, 143.0, 301.0):
        case("domed_post_rim_turned_%g" % a, post, 1, rim(6, 4), turn=(V(0, 0, 1), a))
    cap2 = cap.copy()
    cap2.rotate(V(0, 0, 0), V(0, 0, 1), math.degrees(1.5))
    case("domed_post_cap_turned_rim", cyl.fuse(cap2).removeSplitter(), 1, rim(6, 4))

    # a ball flat on both sides: one rim, both rims with one round removed,
    # both removed at once; the flats alike and not alike
    barrel = ball.common(Part.makeBox(20, 20, 6, V(-10, -10, -3)))
    both = lambda e: rim(3, 4)(e) or rim(-3, 4)(e)
    case("barrel_top_rim", barrel, 0.5, rim(3, 4))
    case("barrel_both_rims_both_removed", barrel, 0.5, both)
    one = barrel.makeFillet(0.5, edges(barrel, rim(-3, 4)))
    case(
        "barrel_both_rims_top_removed",
        barrel,
        0.5,
        both,
        right=one.Volume,
        keep=lambda f: f.CenterOfMass.z > 0,
    )
    barrel2 = ball.common(Part.makeBox(20, 20, 5, V(-10, -10, -1)))
    case("barrel_unlike_both_removed", barrel2, 0.4, lambda e: rim(4, 3)(e) or rim(-1, 24**0.5)(e))

    # cones with a tip: the face is not run on past it
    case("flat_cone_foot", Part.makeCone(6.5, 0, 3.5), 0.15, rim(0, 6.5))
    case("flat_cone_foot_r0.5", Part.makeCone(6.5, 0, 3.5), 0.5, rim(0, 6.5))
    case("tall_cone_foot", Part.makeCone(5, 0, 10), 1, rim(0, 5))
    case("tall_cone_foot_turned_200", Part.makeCone(5, 0, 10), 1, rim(0, 5), turn=(V(0, 0, 1), 200))
    case("cone_tip_down_top_rim", Part.makeCone(0, 5, 10), 1, rim(10, 5))
    pencil = Part.makeCylinder(4, 6).fuse(Part.makeCone(4, 0, 6, V(0, 0, 6))).removeSplitter()
    case("pencil_with_a_tip_shoulder", pencil, 0.5, rim(6, 4))
    case("pencil_with_a_tip_foot", pencil, 0.5, rim(0, 4))
    # a cone cut by a slanted plane through its tip, one of the cut's two
    # edges chamfered: the face removed ends at the tip itself
    slab = Part.makeBox(40, 40, 40, V(-20, 0, -20))
    slab.rotate(V(0, 0, 10), V(1, 0, 0), -20)
    wedge = Part.makeCone(5, 0, 10).common(slab)
    straight = lambda e: e.Curve.TypeId == "Part::GeomLine" and mid(e).z > 1e-6 and mid(e).x < -1e-6
    case("cone_cut_through_the_tip_chamfer", wedge, 0.5, straight, chamfer=True)

    # a countersunk hole: the cone meets the hole's cylinder again on its
    # other nappe
    csk = (
        Part.makeBox(20, 20, 10, V(-10, -10, 0))
        .cut(Part.makeCylinder(3, 12, V(0, 0, -1)))
        .cut(Part.makeCone(3, 6, 3, V(0, 0, 7)))
    )
    case("countersink_inner_rim", csk, 0.4, rim(7, 3))
    case("countersink_outer_rim", csk, 0.4, rim(10, 6))

    # right before and after
    case("cone_stump_foot", Part.makeCone(6.5, 3, 8), 0.5, rim(0, 6.5))
    case("cone_stump_top", Part.makeCone(6.5, 3, 8), 0.5, rim(8, 3))
    halfcone = Part.makeCone(5, 0, 10).common(Part.makeBox(20, 10, 20, V(-10, 0, -5)))
    case(
        "half_cone_foot_arc",
        halfcone,
        0.5,
        lambda e: abs(mid(e).z) < 1e-6 and e.Curve.TypeId == "Part::GeomCircle",
    )
    stump_pencil = Part.makeCylinder(4, 6).fuse(Part.makeCone(4, 1, 3, V(0, 0, 6))).removeSplitter()
    case("pencil_stump_shoulder", stump_pencil, 0.5, rim(6, 4))
    case("cylinder_rim", Part.makeCylinder(4, 6), 1, rim(6, 4))
    case(
        "box_edge",
        Part.makeBox(10, 10, 10),
        1,
        lambda e: mid(e).distanceToPoint(V(10, 10, 5)) < 1e-6,
    )
    corner = lambda e: any(v.Point.distanceToPoint(V(20, 20, 10)) < 1e-6 for v in e.Vertexes)
    case("box_corner_three_edges", Part.makeBox(20, 20, 10), 2, corner)
    plate = Part.makeBox(20, 20, 5, V(-10, -10, -5))
    case("boss_foot", plate.fuse(Part.makeCylinder(4, 6)), 1, rim(0, 4))
    case("ball_on_a_plate_foot", plate.fuse(Part.makeSphere(5)), 1, rim(0, 5))
    half_torus = Part.makeTorus(8, 2).common(Part.makeBox(30, 30, 10, V(-15, -15, 0)))
    case("half_torus_outer_rim", half_torus, 0.5, rim(0, 10))

    # a whole rim removed: the face inside it keeps no edge of its own, and the
    # faces round it, run on, cut it into several pieces that are all wanted
    def level(z):
        return lambda e: abs(mid(e).z - z) < 1e-6 and all(
            abs(v.Point.z - z) < 1e-6 for v in e.Vertexes
        )

    def band(z0, z1):
        # the rounds of a rim: not flat, and wholly between the two heights
        return lambda f: (
            f.Surface.TypeId != "Part::GeomPlane"
            and f.BoundBox.ZMin > z0 - 1e-6
            and f.BoundBox.ZMax < z1 + 1e-6
        )

    both = lambda f: band(7, 8)(f) or band(0, 1)(f)
    rims = lambda e: level(8)(e) or level(0)(e)
    box = Part.makeBox(20, 12, 8)
    upright = lambda e: abs(e.Vertexes[0].Point.z - e.Vertexes[-1].Point.z) > 1
    rbox = box.makeFillet(3, edges(box, upright))
    case("rounded_box_top_rim_chain", rbox, 1, level(8), pick=band(7, 8))
    case("rounded_box_both_rim_chains", rbox, 1, rims, pick=both)
    low = rbox.makeFillet(1, edges(rbox, level(0))).Volume  # the lower rim's rounds alone
    case("rounded_box_both_rims_top_removed", rbox, 1, rims, pick=band(7, 8), right=low)
    case("box_top_rim_four_edges", box, 1, level(8), pick=band(7, 8))
    case("box_both_rims_eight_edges", box, 1, rims, pick=both)
    case("cylinder_both_rims", Part.makeCylinder(4, 8), 1, rims, pick=both)
    slot = box.fuse(Part.makeCylinder(6, 8, V(20, 6, 0))).removeSplitter()
    case("stadium_end_top_rim_chain", slot, 1, level(8), pick=band(7, 8))
    ell = box.cut(Part.makeBox(12, 6, 10, V(8, 6, -1)))
    case("ell_top_rim_chain", ell, 1, level(8), pick=band(7, 8))
    # the rim's round nearly as large as the corners': the top's pieces in
    # the corners lie wholly where the round was, so no point of theirs is on
    # the face as it was; the removal without the pieces beyond makes no
    # solid, and the one with all pieces takes over
    for big, small in ((1, 1), (1, 0.9), (2, 1.9), (3, 2.9)):
        rb = box.makeFillet(big, edges(box, upright))
        case(
            "rounded_box_r%s_top_rim_%s" % (big, small),
            rb,
            small,
            level(8),
            pick=band(8 - small, 8),
        )

    # the tip within rounding: a cone's face that ends at the tip may end a
    # hair beyond it, as after a STEP round trip (some 4e-12 here), or where
    # it was trimmed there
    def rounds_removed(name, q, want):
        name = "defeature " + name
        try:
            fs = [
                f for f in q.Faces if f.Surface.TypeId not in ("Part::GeomCone", "Part::GeomPlane")
            ]
            d = q.defeaturing(fs)
            ok = len(fs) == 1 and abs(d.Volume - want) <= 1e-6 * want and d.isValid()
            report(
                name,
                ok,
                "%d removed: %.6f (%.6f), valid %s, %d faces"
                % (len(fs), d.Volume, want, d.isValid(), len(d.Faces)),
            )
        except Exception as e:
            report(name, False, "raised: " + " ".join(str(e).split())[:70])

    import shutil
    import tempfile

    tmp = tempfile.mkdtemp()
    try:
        for tag, cone, r, radius in (
            ("flat", Part.makeCone(6.5, 0, 3.5), 0.15, 6.5),
            ("tall", Part.makeCone(5, 0, 10), 1, 5),
        ):
            path = os.path.join(tmp, tag + ".step")
            cone.makeFillet(r, edges(cone, rim(0, radius))).exportStep(path)
            back = Part.Shape()
            back.read(path)
            rounds_removed(tag + "_cone_foot_after_step", back.Solids[0], cone.Volume)
    except Exception as e:
        report("defeature cone_foot_after_step", False, "raised: " + " ".join(str(e).split())[:70])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    try:
        tall = Part.makeCone(5, 0, 10)
        side = [f for f in tall.Faces if f.Surface.TypeId == "Part::GeomCone"][0]
        foot = [f for f in tall.Faces if f.Surface.TypeId == "Part::GeomPlane"][0]
        u0, u1, v0, v1 = side.ParameterRange
        for hair in (1e-8, 5e-8, -1e-8):
            solid = Part.Solid(Part.Shell([side.Surface.toShape(u0, u1, v0, v1 + hair), foot]))
            rounds_removed(
                "tall_cone_foot_face_ends_%+g_from_the_tip" % hair,
                solid.makeFillet(1, edges(solid, rim(0, 5))),
                tall.Volume,
            )
    except Exception as e:
        report(
            "defeature tall_cone_foot_face_ends", False, "raised: " + " ".join(str(e).split())[:70]
        )

    # two features removed in one call, each decided on its own: the top
    # rim's rounds of a rounded box (the removal with all pieces takes over)
    # and, on a domed post hanging under the box, the round between post and
    # cap (removed without the piece beyond)
    name = "defeature two_features_one_call"
    try:
        hung = post.copy()
        hung.rotate(V(0, 0, 0), V(1, 0, 0), 180)
        wide = Part.makeBox(40, 30, 10, V(-20, -15, 0))
        body = wide.makeFillet(3, edges(wide, upright)).fuse(hung).removeSplitter()
        q = body.makeFillet(2.9, edges(body, level(10)))
        q = q.makeFillet(1, edges(q, rim(-6, 4)))
        fs = [f for f in q.Faces if band(7.1, 10)(f)]
        fs += [f for f in q.Faces if f.BoundBox.ZMax < -1 and f.Surface.TypeId.endswith("Surface")]
        d = q.defeaturing(fs)
        ok = len(fs) == 9 and abs(d.Volume - body.Volume) <= 1e-6 * body.Volume and d.isValid()
        report(
            name,
            ok,
            "%d removed: %.6f (%.6f), valid %s, %d faces"
            % (len(fs), d.Volume, body.Volume, d.isValid(), len(d.Faces)),
        )
    except Exception as e:
        report(name, False, "raised: " + " ".join(str(e).split())[:70])

    # the right solid, called not valid until the step that unifies faces at
    # the end kept a sphere's seam edge its flags (unify_with_edges below)
    tdome = Part.makeCylinder(5, 10).fuse(Part.makeSphere(5, V(0, 0, 10))).removeSplitter()
    case("tangent_dome_foot", tdome, 1, rim(0, 5))
    case("domed_post_foot", post, 1, rim(0, 4))


guarded(defeaturing_rounds)


# ShapeUpgrade_UnifySameDomain with edges gave a right solid that is called
# not valid: the unifier's context copies an edge whose vertex it replaces,
# and the copy of a sphere's seam above the middle (a circle whose range
# begins at the end of its period, or beyond) lost SameRange and
# SameParameter; nothing put it right after the last step. README.md,
# "UnifySameDomain: an edge left without its flags".
def unify_with_edges():
    V = App.Vector

    def above(R, zc, zcut):
        far = Part.makeBox(4 * R, 4 * R, 4 * R, V(-2 * R, -2 * R, zcut))
        return Part.makeSphere(R, V(0, 0, zc)).common(far)

    def below(R, zc, zcut):
        far = Part.makeBox(4 * R, 4 * R, 4 * R, V(-2 * R, -2 * R, zcut - 4 * R))
        return Part.makeSphere(R, V(0, 0, zc)).common(far)

    def row(name, s, faces, edges):
        name = "unify " + name
        try:
            u = Part.ShapeUpgrade.UnifySameDomain(s, True, True, False)
            u.build()
            r = u.shape()
            ok = (
                r.isValid()
                and abs(r.Volume - s.Volume) <= 1e-6 * s.Volume
                and (len(r.Faces), len(r.Edges)) == (faces, edges)
            )
            report(
                name,
                ok,
                "%.6f (%.6f), valid %s, %d faces %d edges (%d %d)"
                % (r.Volume, s.Volume, r.isValid(), len(r.Faces), len(r.Edges), faces, edges),
            )
        except Exception as e:
            report(name, False, "raised: " + " ".join(str(e).split())[:70])

    c1 = Part.makeCylinder(5, 4)
    c2 = Part.makeCylinder(5, 6, V(0, 0, 4))
    row("two_cylinders_half_ball_up", c1.fuse(c2).fuse(above(5, 10, 10)), 3, 5)
    c2t = Part.makeCylinder(5, 6, V(0, 0, 4))
    c2t.rotate(V(0, 0, 0), V(0, 0, 1), 70)
    row("two_cylinders_seams_apart_half_ball_up", c1.fuse(c2t).fuse(above(5, 10, 10)), 3, 8)
    # the half below the middle: the seam's range begins inside the circle's
    row("two_cylinders_half_ball_down", c1.fuse(c2).fuse(below(5, 0, 0)), 3, 5)
    e1 = Part.makeCylinder(4, 3)
    e2 = Part.makeCylinder(4, 3, V(0, 0, 3))
    row("two_cylinders_cap_up", e1.fuse(e2).fuse(above(5, 3, 6)), 3, 5)
    row("two_cylinders_cap_down", e1.fuse(e2).fuse(below(5, 3, 0)), 3, 5)
    low = Part.makeCylinder(4, 3, V(0, 0, -6))
    slab = above(5, 0, -3).common(Part.makeBox(20, 20, 6, V(-10, -10, -3)))
    top = Part.makeCylinder(4, 3, V(0, 0, 3))
    row("cylinder_ball_slice_cylinder", low.fuse(slab).fuse(top), 5, 7)
    b = Part.makeBox(10, 10, 5, V(-10, -5, 0)).fuse(Part.makeBox(10, 10, 5, V(0, -5, 0)))
    row("two_boxes_half_ball_up", b.fuse(above(3, 5, 5)), 7, 15)
    row("two_boxes_ball_sunk", b.fuse(Part.makeSphere(3, V(0, 0, 6))), 7, 15)
    for ang in (40, 180):
        hb = above(5, 10, 10)
        hb.rotate(V(0, 0, 0), V(0, 0, 1), ang)
        row("two_cylinders_half_ball_up_turned_%d" % ang, c1.fuse(c2).fuse(hb), 3, 6)
    t = Part.makeTorus(8, 2).common(Part.makeBox(40, 40, 10, V(-20, -20, 0)))
    ring = Part.makeCylinder(10, 3, V(0, 0, -3)).cut(Part.makeCylinder(6, 3, V(0, 0, -3)))
    ring2 = Part.makeCylinder(10, 3, V(0, 0, -6)).cut(Part.makeCylinder(6, 3, V(0, 0, -6)))
    row("two_rings_half_torus_up", ring.fuse(ring2).fuse(t), 4, 7)
    row("two_cylinders_cone_up", c1.fuse(c2).fuse(Part.makeCone(5, 0, 6, V(0, 0, 10))), 3, 5)


guarded(unify_with_edges)

# The box of a ring. BndLib took each circle about a ring's axis by a polygon
# laid around it (1 / cos(pi/8) of its radius) and the tube by points at the
# multiples of 45 degrees: a ring's box was 8% of its radius too large, and
# too small where the ring is fat and turned; a ring whose tube reaches
# across its axis had the box of one along Z whichever way it lay. A boolean
# asks the box of each piece a face is split into and takes a piece for
# inside a solid only where the two boxes meet (BOPAlgo_Tools::ClassifyFaces):
# the cap a tool bites out of a ring between two multiples of 45 degrees
# around the tube had the box of its rim, without its bulge, so the common
# came out empty, the cut took nothing and the fuse lost the tool, each
# called valid. README.md, "The box of a ring".
def ring_box():
    import math
    import random

    V = App.Vector

    def far(face, axis):
        # the farthest point of a face along an axis: samples of its surface,
        # then four finer passes about the best
        u1, u2, v1, v2 = face.ParameterRange
        cu, cv, du, dv = (u1 + u2) / 2, (v1 + v2) / 2, u2 - u1, v2 - v1
        best = None
        for n in (40, 20, 20, 20, 20):
            for i in range(n + 1):
                u = min(max(cu - du / 2 + du * i / n, u1), u2)
                for j in range(n + 1):
                    v = min(max(cv - dv / 2 + dv * j / n, v1), v2)
                    val = face.valueAt(u, v).dot(axis)
                    if best is None or val > best[0]:
                        best = (val, u, v)
            cu, cv, du, dv = best[1], best[2], du / 10, dv / 10
        return best[0]

    def sampled(faces):
        lo, hi = [], []
        for k in range(3):
            axis = V(*[1.0 if i == k else 0.0 for i in range(3)])
            hi.append(max(far(f, axis) for f in faces))
            lo.append(-max(far(f, axis * -1) for f in faces))
        return lo + hi

    def box_row(name, shape, want, tol=1e-7):
        name = "ring box " + name
        b = shape.BoundBox
        got = [b.XMin, b.YMin, b.ZMin, b.XMax, b.YMax, b.ZMax]
        worst = max(abs(g - w) for g, w in zip(got, want))
        report(
            name,
            worst <= tol,
            "%.6f x %.6f x %.6f (%.6f x %.6f x %.6f), off by at most %.2g"
            % (
                b.XLength,
                b.YLength,
                b.ZLength,
                want[3] - want[0],
                want[4] - want[1],
                want[5] - want[2],
                worst,
            ),
        )

    def whole(Ra, Ri, at, z):
        # a whole ring reaches Ra hypot(a, b) + Ri to either side along an
        # axis of which its own two in-plane axes have a and b
        z = V(z).normalize()
        half = [Ra * math.sqrt(max(0.0, 1 - c * c)) + Ri for c in (z.x, z.y, z.z)]
        return Part.makeTorus(Ra, Ri, at, z), [
            at.x - half[0],
            at.y - half[1],
            at.z - half[2],
            at.x + half[0],
            at.y + half[1],
            at.z + half[2],
        ]

    box_row("ring_along_z", *whole(20, 5, V(0, 0, 0), V(0, 0, 1)))
    box_row("ring_turned", *whole(20, 5, V(3, -4, 5), V(1, 2, 3)))
    t = math.radians(67.5)
    box_row("fat_ring_turned", *whole(10, 9, V(0, 0, 0), V(math.sin(t), 0, math.cos(t))))
    box_row("ring_standing", *whole(20, 5, V(0, 0, 0), V(1, 0, 0)))
    box_row("tube_to_the_axis_turned", *whole(10, 10, V(0, 0, 0), V(math.sin(t), 0, math.cos(t))))
    box_row("spindle_along_x", *whole(5, 10, V(0, 0, 0), V(1, 0, 0)))
    box_row("spindle_turned", *whole(5, 10, V(1, 2, 3), V(math.sin(t), 0, math.cos(t))))

    # parts of a ring: the ring's face alone against its own sampled points
    rnd = random.Random(1692)
    for k in range(8):
        Ra = 5 + 15 * rnd.random()
        Ri = Ra * (0.1 + 0.85 * rnd.random())
        a1 = -180 + 300 * rnd.random()
        a2 = a1 + (3 + 50 * rnd.random() if k % 2 else 40 + 200 * rnd.random())
        ang = 5 + 40 * rnd.random() if k % 3 == 0 else 60 + 280 * rnd.random()
        z = V(rnd.uniform(-1, 1), rnd.uniform(-1, 1), rnd.uniform(-1, 1))
        s = Part.makeTorus(
            Ra, Ri, V(rnd.uniform(-9, 9), rnd.uniform(-9, 9), 0), z, a1, min(a2, 180), ang
        )
        f = [f for f in s.Faces if f.Surface.TypeId == "Part::GeomToroid"][0]
        box_row("part_%d" % k, f, sampled([f]))

    b = Part.makeBox(100, 70, 30)
    b = b.makeFillet(
        8, [e for e in b.Edges if abs(e.Vertexes[0].Point.z - e.Vertexes[1].Point.z) > 29]
    )
    b = b.makeFillet(3, [e for e in b.Edges if all(abs(v.Point.z) < 1e-9 for v in e.Vertexes)])
    box_row("rounded_box", b, [0, 0, 0, 100, 70, 30])
    bt = b.copy()
    bt.rotate(V(0, 0, 0), V(1, 2, 3), 40)
    # a rounded box is convex: along any axis its farthest point is on a
    # round face or at a corner
    curved = [f for f in bt.Faces if f.Surface.TypeId != "Part::GeomPlane"]
    want = sampled(curved)
    for v in bt.Vertexes:
        c = (v.Point.x, v.Point.y, v.Point.z)
        want = [min(w, x) for w, x in zip(want[:3], c)] + [max(w, x) for w, x in zip(want[3:], c)]
    box_row("rounded_box_turned", bt, want)

    # the cap: a ring turned about Y and a block reaching `depth` into it at
    # its farthest point along X, and the same two turned back together so
    # that the ring lies along Z. The volume the two share by a count of
    # random points in the block, tested by the ring's closed form.
    # What the cut takes and what the fuse shares are asked to be the common's
    # volume within `same`. For the thin ring that is wide: there the two are
    # up to 0.012 above the common on either kernel, in either frame, which is
    # another matter and open (README.md).
    def cap_rows(name, Ra, Ri, deg, depth, same=1e-5):
        t = math.radians(deg)
        p = V(Ra * math.cos(t) + Ri, 0, -Ra * math.sin(t))
        at = V(p.x - depth, -1, p.z - 1)
        rnd = random.Random(int(deg * 10) + int(Ra))
        count, inside = 400000, 0
        ct, st = math.cos(t), math.sin(t)
        for _ in range(count):
            # only the slab of the block that can reach the ring
            x, y, z = (
                at.x + 2 * depth * rnd.random(),
                at.y + 2 * rnd.random(),
                at.z + 2 * rnd.random(),
            )
            xr, zr = x * ct - z * st, x * st + z * ct
            if (math.hypot(xr, y) - Ra) ** 2 + zr * zr <= Ri * Ri:
                inside += 1
        slab = 2 * depth * 4.0
        counted = slab * inside / count
        sigma = slab * math.sqrt(max(inside, 1) * (1 - inside / count)) / count
        ring0 = Part.makeTorus(Ra, Ri)
        ring = ring0.copy()
        ring.rotate(V(0, 0, 0), V(0, 1, 0), deg)
        tool = Part.makeBox(2, 2, 2, at)
        tool0 = tool.copy()
        tool0.rotate(V(0, 0, 0), V(0, 1, 0), -deg)
        tol = 5 * sigma + 1e-6
        for frame, r, b in (("along_z", ring0, tool0), ("turned", ring, tool)):
            try:
                c, k, f = r.common(b), r.cut(b), r.fuse(b)
                took, shared = r.Volume - k.Volume, r.Volume + b.Volume - f.Volume
                ok = (
                    c.isValid()
                    and k.isValid()
                    and f.isValid()
                    and abs(c.Volume - counted) <= tol
                    and abs(took - c.Volume) <= same
                    and abs(shared - c.Volume) <= same
                )
                report(
                    "ring cap %s_%s" % (name, frame),
                    ok,
                    "common %.6f, the cut takes %.6f, the fuse shares %.6f (counted %.6f +- %.6f)"
                    % (c.Volume, took, shared, counted, sigma),
                )
            except Exception as e:
                report(
                    "ring cap %s_%s" % (name, frame),
                    False,
                    "raised: " + " ".join(str(e).split())[:70],
                )

    cap_rows("fat_ring_67", 10, 9, 67.5, 0.14)
    cap_rows("fat_ring_22", 10, 9, 22.5, 0.1)
    cap_rows("thin_ring_67", 20, 5, 67.5, 0.1, 0.02)
    cap_rows("thin_ring_12", 20, 5, 12.0, 0.1, 0.02)
    cap_rows("fat_ring_80", 10, 9, 80.0, 0.05)


guarded(ring_box)

# The optimal box of a spline surface holds the surface: a ball r 5 stretched
# (1, 2, 3) along the axes is 10 x 20 x 30 about the origin, and its optimal
# box began at x -4.956576. The search for the true extreme was not started
# where the extreme by samples lies midway between two equal grid points.
# Against the exact size, and turned a quarter about Z (then it was y that
# was short). README.md, "The optimal box of a surface is not short";
# models/optimal_box_surface.cpp counts 2000 spline surfaces.
def optimal_box():
    V = App.Vector
    stretch = App.Matrix()
    stretch.scale(V(1, 2, 3))
    for name, turn in (("along_x", 0.0), ("quarter_turn", 90.0)):
        ball = Part.makeSphere(5)
        ball.rotate(V(0, 0, 0), V(0, 0, 1), turn)
        b = ball.transformGeometry(stretch).optimalBoundingBox(False, False)
        got = (b.XMin, b.YMin, b.ZMin, b.XMax, b.YMax, b.ZMax)
        want = (-5.0, -10.0, -15.0, 5.0, 10.0, 15.0)
        short = max(
            max(g - w for g, w in zip(got[:3], want[:3])),
            max(w - g for g, w in zip(got[3:], want[3:])),
        )
        wide = max(
            max(w - g for g, w in zip(got[:3], want[:3])),
            max(g - w for g, w in zip(got[3:], want[3:])),
        )
        report(
            "optimal box stretched_ball_" + name,
            short < 1e-6 and wide < 1e-5,
            "x %.6f..%.6f y %.6f..%.6f z %.6f..%.6f, short by %.6f (10 x 20 x 30 about the origin)"
            % (got[0], got[3], got[1], got[4], got[2], got[5], max(short, 0.0)),
        )


guarded(optimal_box)

# LAST, because a kernel before the fix does not get past them (no FAIL is
# printed): a shape of splines that carries a mesh, converted to splines again
# or stretched again by a general transformation. The conversion took the
# copy of the mesh for a new face, which was made without a surface: a box
# came back with six faces that have none, a cylinder, a ball and a ring
# did not come back at all. Each is asked valid and to measure as the same
# run without the mesh does. README.md, "A face that only gets a new mesh";
# models/nurbs_mesh_face.cpp has the same runs and a face that is a mesh only.
def nurbs_with_a_mesh():
    V = App.Vector
    stretch = App.Matrix()
    stretch.scale(V(1, 2, 3))
    back = App.Matrix()
    back.scale(V(1, 0.5, 1.0 / 3.0))

    def row(name, got, want):
        ok = (
            got.isValid()
            and len(got.Faces) == len(want.Faces)
            and abs(got.Volume - want.Volume) <= 1e-9 * want.Volume
            and abs(got.Area - want.Area) <= 1e-9 * want.Area
        )
        report(
            "nurbs mesh " + name,
            ok,
            "volume %.6f (%.6f) area %.6f (%.6f) valid %s, %d faces (%d)"
            % (
                got.Volume,
                want.Volume,
                got.Area,
                want.Area,
                got.isValid(),
                len(got.Faces),
                len(want.Faces),
            ),
        )

    for name, prim in (
        ("box", Part.makeBox(4, 5, 6)),
        ("cylinder", Part.makeCylinder(3, 8)),
        ("ball", Part.makeSphere(5)),
        ("ring", Part.makeTorus(8, 2)),
    ):
        plain = prim.transformGeometry(stretch)
        meshed = prim.transformGeometry(stretch)
        meshed.tessellate(0.05)
        row(name + "_converted_again", meshed.toNurbs(), plain.toNurbs())
        row(name + "_stretched_back", meshed.transformGeometry(back), plain.transformGeometry(back))


guarded(nurbs_with_a_mesh)

failed = results.count(False)
emit("---")
emit("summary: PASS=%d%s" % (results.count(True), "  FAIL=%d" % failed if failed else ""))
sys.stdout.flush()
os._exit(1 if failed else 0)
