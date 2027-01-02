# Regression tests for the MakeThickSolid / offset fix chain.
#
# Run with any FreeCAD build linked against this OCCT:
#
#     FreeCADCmd tests/fork/thickness/run_tests.py
#
# Exit code is 0 when no expected-pass case fails.  Known-broken cases are
# declared XFAIL below; when one starts passing the suite prints
# UNEXPECTED-PASS so its expectation (and README.md) can be updated.
#
# See README.md for what each case covers and the history of each problem.

import math
import os
import sys
import traceback

import FreeCAD as App
import Part

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from loose_ends import loose, widest  # noqa: E402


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

MODELS = os.path.join(HERE, "models")
RELTOL = 1e-3

# FreeCAD freezes shape values (Immutable TShapes, copy-on-write) when it finds
# this fork; a frozen input is protected from an algorithm that edits it. Run
# unfrozen by default, the way any other build of FreeCAD runs it, so an edit
# of the input shows (THICK_FREEZE=1 for the frozen path). The user's own
# value is back when the run ends (../freeze.py).
from freeze import frozen_in_place, set_for_run  # noqa: E402
set_for_run(os.environ.get("THICK_FREEZE", "0") != "0")

# THICK_FIX_LEVEL=<n> runs the suite at the fork's offset fix level n
# (BRepOffset_SetFixLevel); unset, at the library's default, 0.
sys.path.insert(0, os.path.join(HERE, ".."))
from fix_level import from_env as _fix_level_from_env  # noqa: E402
from fix_level import set_offset_fix_level  # noqa: E402

FIX_LEVEL = _fix_level_from_env() or 0


def signature(shape):
    """What a thickness must leave of its input: the shape valid, the volume,
    and no tolerance grown -- a vertex of a moved cylinder came back with a
    tolerance as large as the move, valid and of the same volume, and the
    next thickness of that shape was wrong."""
    tol = max([0.0] + [x.Tolerance for x in shape.Vertexes + shape.Edges + shape.Faces])
    return (shape.isValid(), round(shape.Volume, 6), round(tol, 9))


def loose_end(shape, given, loose_ok=0.0):
    """['loose end ...'] when an edge's curve ends past its vertex by more
    than any gap of the input <given>'s own and than <loose_ok>
    (../loose_ends.py: BRepCheck lets the vertex's tolerance cover the
    gap)."""
    gap, i = loose(shape, max(widest(given), loose_ok))
    return ["loose end %.3g at Edge%d" % (gap, i)] if gap else []


def round_trip(shape):
    """['invalid after a BRep round trip'] when the shape, written as BRep text
    and read back, is not valid: the text keeps a vertex's point and an edge's
    range to 15 digits, and a vertex whose tolerance is exactly the gap to an
    edge's end is left a few 1e-14 short of it (Thickness.md sec 33)."""
    t = Part.Shape()
    t.importBrepFromString(shape.exportBrepToString(), 0)
    return [] if t.isValid() else ["invalid after a BRep round trip"]


def input_problems(shape, before):
    after = signature(shape)
    if after == before:
        return []
    return ["input changed: valid=%s vol=%.4f tol=%g" % after]

results = []  # (name, verdict, detail); verdict in PASS/FAIL/XFAIL/UNEXPECTED-PASS


def report(name, ok, expect_fail, detail):
    if ok and not expect_fail:
        verdict = "PASS"
    elif ok and expect_fail:
        verdict = "UNEXPECTED-PASS"
    elif not ok and expect_fail:
        verdict = "XFAIL"
    else:
        verdict = "FAIL"
    results.append((name, verdict, detail))
    emit("%-32s %-16s %s" % (name, verdict, detail))


# ---------------------------------------------------------------------------
# Document cases: recompute the captured model, everything must stay valid.
# ---------------------------------------------------------------------------

def document_case(name, filename, volumes=None):
    """Open models/<filename>, force a full recompute and require every
    feature to recompute without error into a valid shape.  `volumes` maps
    object Name -> expected volume of its shape."""
    try:
        doc = App.openDocument(os.path.join(MODELS, filename))
        try:
            for obj in doc.Objects:
                obj.touch()
            doc.recompute()
            bad = []
            for o in doc.Objects:
                states = [str(s) for s in o.State]
                if "Invalid" in states or "Error" in states:
                    bad.append("%s:%s" % (o.Name, states))
                if hasattr(o, "Shape") and not o.Shape.isNull():
                    try:
                        if not o.Shape.isValid():
                            bad.append("%s:invalid-shape" % o.Name)
                        elif loose(o.Shape)[0]:
                            bad.append("%s:loose-end %.3g" % (o.Name, loose(o.Shape)[0]))
                    except Exception:
                        bad.append("%s:check-threw" % o.Name)
            if not bad and volumes:
                for oname, vol in volumes.items():
                    got = getattr(doc, oname).Shape.Volume
                    if abs(got - vol) > RELTOL * abs(vol):
                        bad.append("%s:volume %.4f != %.4f" % (oname, got, vol))
            report(name, not bad, False, "; ".join(bad) if bad else "ok")
        finally:
            App.closeDocument(doc.Name)
    except Exception:
        report(name, False, False, traceback.format_exc().splitlines()[-1])


def placed(shape):
    """The shape under a location: an object's placement."""
    moved = shape.copy()
    moved.Placement = App.Placement(App.Vector(3, 4, 5), App.Rotation(App.Vector(1, 2, 3), 40))
    return moved


# ---------------------------------------------------------------------------
# Programmatic cases: thickness of simple solids, removing one face at a time.
# ---------------------------------------------------------------------------

def thickness_case(name, shape, face_index, value, expect, ref_volume=None, inter=False, join=0,
                   loose_ok=0.0, fix_level=None, max_gap=None):
    """makeThickness(mode=Skin, join=Arc unless given) removing 1-based face `face_index`
    (or the faces of a list of them), at the fork's offset fix level `fix_level` if given
    (BRepOffset_SetFixLevel), else at the suite's (THICK_FIX_LEVEL, 0 unset). A library
    without the level runs the case as it is, and shows what it does without.

    expect='pass':  result must be a valid solid, one closed shell, and match
                    ref_volume (captured from a verified-good run); valid still
                    after a BRep text round trip, and, given max_gap, no edge's
                    curve ending farther than that from its vertex, however
                    loose the edge (loose_ends.widest).
    expect='xfail': known broken (see README.md); any exception, invalid
                    shape, or open shell counts as the expected failure.
    """
    detail = ""
    previous = None if fix_level is None else set_offset_fix_level(fix_level)
    try:
        indices = face_index if isinstance(face_index, list) else [face_index]
        faces = [shape.Faces[i - 1] for i in indices]
        before = signature(shape)
        r = shape.makeThickness(faces, value, 1e-7, inter, False, 0, join)
        problems = input_problems(shape, before)
        if r.ShapeType != "Solid":
            problems.append("type=%s" % r.ShapeType)
        if not r.isValid():
            problems.append("invalid")
        else:
            problems += loose_end(r, shape, loose_ok)
            problems += round_trip(r)
            if max_gap is not None and widest(r) > max_gap:
                problems.append("gap %.3g > %.3g" % (widest(r), max_gap))
        if len(r.Shells) != 1:
            problems.append("shells=%d" % len(r.Shells))
        elif not r.Shells[0].isClosed():
            problems.append("open-shell")
        if not problems and ref_volume is not None:
            if abs(r.Volume - ref_volume) > RELTOL * abs(ref_volume):
                problems.append("volume %.4f != %.4f" % (r.Volume, ref_volume))
        ok = not problems
        detail = "; ".join(problems) if problems else "vol=%.4f" % r.Volume
    except Exception as e:
        ok = False
        detail = "EXCEPTION " + str(e).strip().splitlines()[-1]
    finally:
        if previous is not None:
            set_offset_fix_level(previous)
    report(name, ok, expect == "xfail", detail)


def pieces_case(name, shape, face_indices, value, solids, inter=False, join=0):
    """makeThickness(mode=Skin, join=Arc unless given) removing the 1-based faces in
    `face_indices`. `solids` lists the volume of each solid expected, in any
    order: one is a Solid, several a Compound of them. Each must be valid
    with one closed shell -- a void is a wrong answer here."""
    detail = ""
    try:
        before = signature(shape)
        r = shape.makeThickness([shape.Faces[i - 1] for i in face_indices], value, 1e-7,
                                inter, False, 0, join)
        problems = input_problems(shape, before)
        want = "Solid" if len(solids) == 1 else "Compound"
        if r.ShapeType != want:
            problems.append("type=%s" % r.ShapeType)
        if not r.isValid():
            problems.append("invalid")
        else:
            problems += loose_end(r, shape)
        if len(r.Solids) != len(solids):
            problems.append("solids=%d" % len(r.Solids))
        for s in r.Solids:
            if len(s.Shells) != 1 or not s.Shells[0].isClosed():
                problems.append("shells=%d" % len(s.Shells))
                break
        if not problems:
            got = sorted(s.Volume for s in r.Solids)
            for g, w in zip(got, sorted(solids)):
                if abs(g - w) > RELTOL * abs(w):
                    problems.append("volumes %s != %s" % (
                        ["%.4f" % v for v in got], ["%.4f" % v for v in sorted(solids)]))
                    break
        ok = not problems
        detail = "; ".join(problems) if problems else "vols=%s" % ", ".join(
            "%.4f" % s.Volume for s in r.Solids)
    except Exception as e:
        ok = False
        detail = "EXCEPTION " + str(e).strip().splitlines()[-1]
    report(name, ok, False, detail)


document_case("issue1_ellipse_thickness", "issue1_ellipse_thickness.FCStd",
              volumes={"Thickness": 3598.2930})
document_case("issue2_broken_loft", "issue2_broken_loft.FCStd",
              volumes={"AdditiveLoft": 6143.8106})
document_case("issue3_pad_thickness", "issue3_pad_thickness.FCStd",
              volumes={"Thickness": 1241.0718})
document_case("issue4_revolution_thickness", "issue4_revolution_thickness.FCStd",
              volumes={"Thickness": 431.4454})

# Plain cylinder: Face1 = lateral (seam), Face2 = bottom, Face3 = top.
# Removing the lateral face leaves the two caps, which share no edge: each is
# a thick solid of its own, a disc of radius 4 and the thickness, 16 pi.
cyl = Part.makeCylinder(4, 20)
pieces_case("cyl_side_out",       cyl, [1], +1.0, [16 * math.pi] * 2)
pieces_case("cyl_side_in",        cyl, [1], -1.0, [16 * math.pi] * 2)
pieces_case("cyl_side_in_inter",  cyl, [1], -1.0, [16 * math.pi] * 2, True)
thickness_case("cyl_bottom_out",  cyl, 2, +1.0, "pass", 637.5858)
thickness_case("cyl_bottom_in",   cyl, 2, -1.0, "pass", 468.0973)
thickness_case("cyl_top_out",     cyl, 3, +1.0, "pass", 637.5858)
thickness_case("cyl_top_in",      cyl, 3, -1.0, "pass", 468.0973)

# The faces that stay fall apart into pieces (README.md, "Pieces"). Each
# piece is a thick solid of its own; pieces that overlap are fused. Box Faces
# 1-4 are its sides, Face5 the bottom, Face6 the top.
box = Part.makeBox(10, 10, 20)
pieces_case("box_sides_out",      box, [1, 2, 3, 4], +1.0, [100.0, 100.0])
pieces_case("box_sides_in",       box, [1, 2, 3, 4], -1.0, [100.0, 100.0])
pieces_case("box_sides_in_inter", box, [1, 2, 3, 4], -1.0, [100.0, 100.0], True)
ring = Part.makeCylinder(5, 10).cut(Part.makeCylinder(2, 10))
pieces_case("ring_walls_in",      ring, [1, 4], -1.0, [21 * math.pi] * 2)
# Shorter than twice the thickness: inward, the two discs overlap, and their
# union is the whole cylinder.
pieces_case("short_cyl_side_in",  Part.makeCylinder(4, 1.5), [1], -1.0, [24 * math.pi])

# Only the bottom of a box shorter than twice the thickness stays: a plate of
# the thickness. The loop split each removed side at the bottom's offset and
# kept the piece nearer an end of the side's edge, the one beyond the offset
# here; the thick solid came out as the box with the plate's complement as a
# void, or, before the sealed cavity, with an empty shell (upstream is right).
pieces_case("short_box_bottom_in", Part.makeBox(10, 10, 1.5), [1, 2, 3, 4, 6], -1.0, [100.0])
pieces_case("short_box_bottom_in_inter", Part.makeBox(10, 10, 1.5), [1, 2, 3, 4, 6], -1.0,
            [100.0], True)
pieces_case("short_cyl_bottom_in", Part.makeCylinder(4, 1.5), [1, 2], -1.0, [16 * math.pi])

# The Intersection join with one face left (sec 12). The removed faces'
# enlarged faces were split, and binding the splits as offsets threw
# (BRepAlgo_Image::Bind); and the removed side's stretched seam was recorded
# once, so its loop built no band: the cap outward came out as the whole
# cylinder. Upstream answers these, the cap outward inside out.
pieces_case("cyl_cap_alone_join_out", cyl, [1, 3], +1.0, [16 * math.pi], False, 2)
pieces_case("cyl_cap_alone_join_in",  cyl, [1, 3], -1.0, [16 * math.pi], False, 2)
pieces_case("box_bottom_alone_join_in", Part.makeBox(10, 10, 6), [1, 2, 3, 4, 6], -1.0,
            [100.0], False, 2)
pieces_case("cyl_side_join_out",      cyl, [1], +1.0, [16 * math.pi] * 2, False, 2)
pieces_case("cyl_side_join_in_inter", cyl, [1], -1.0, [16 * math.pi] * 2, True, 2)

# A pocket's walls and floor are a piece of their own when the face round its
# rim is removed (sec 13). A piece is now an open shell, its faces and the
# removed faces beside it: the shape with the other pieces removed brought the
# rest of the removed faces back as a shell of their own (upstream too). And
# the top's loop closed its free rim, stretched, into a wire round the rest,
# so the piece between the hole's rim and the offset rim was never built.
# Each value is worked out by hand: box 10 x 10 x 5 with a blind hole of
# radius 2, 3 deep (Face3 the top, Face7 the hole's wall); outward, the outside
# with arcs (300 + 15 pi + 2 pi / 3) and the hole's pot (10 pi); inward, the
# pot sits on the floor's plate and they fuse.
blind = Part.makeBox(10, 10, 5).cut(Part.makeCylinder(2, 3, App.Vector(5, 5, 2)))
pieces_case("blind_top_out", blind, [3], +1.0,
            [300 + 15 * math.pi + 2 * math.pi / 3, 10 * math.pi])
pieces_case("blind_top_in", blind, [3], -1.0,
            [244 + 19 * math.pi + math.pi ** 2 / 2 * (2 + 4 / (3 * math.pi))])
pieces_case("blind_top_in_inter_join", blind, [3], -1.0, [244 + 24 * math.pi], True, 2)
pieces_case("blind_wall_out_join", blind, [7], +1.0, [508 - 4 * math.pi, 4 * math.pi], False, 2)
# The hole's wall and floor and the top beside them as an open shell, the top
# removed: its square rim is free. The fork gave the pot without its rim's
# ring outward (invalid, two shells) and the hole itself inward; upstream is
# right.
pot = Part.Shell([blind.Faces[i - 1] for i in (7, 8, 3)])
pieces_case("blind_pot_shell_out", pot, [3], +1.0, [10 * math.pi])
pieces_case("blind_pot_shell_in", pot, [3], -1.0,
            [19 * math.pi + math.pi ** 2 / 2 * (2 + 4 / (3 * math.pi))])
# Box 10 x 10 x 6 with a square pocket 5 x 5, 3 deep: inward the pocket's
# piece floats in the cavity, apart from the walls.
pocket = Part.makeBox(10, 10, 6).cut(Part.makeBox(5, 5, 3, App.Vector(2.5, 2.5, 3)))
pieces_case("pocket_top_in", pocket, [3], -1.0, [280, 85 + 8 * math.pi + 2 * math.pi / 3])
pieces_case("pocket_top_out_inter_join", pocket, [3], +1.0, [408, 57], True, 2)
# Round pocket in a cylinder 6 x 6, and a boss on one, the shoulder removed.
cylpocket_top = Part.makeCylinder(6, 6).cut(Part.makeCylinder(3, 3, App.Vector(0, 0, 3)))
pieces_case("cylpocket_top_out_join", cylpocket_top, [2], +1.0,
            [127 * math.pi, 19 * math.pi], False, 2)
cylboss = Part.makeCylinder(6, 4).fuse(Part.makeCylinder(3, 4, App.Vector(0, 0, 4)))
pieces_case("cylboss_shoulder_in", cylboss, [2], -1.0, [69 * math.pi, 24 * math.pi])

# Cylinder with a centered hole: Face1 = outer lateral, Face2 = bottom,
# Face3 = top, Face4 = hole lateral.
ann = Part.makeCylinder(5, 10).cut(Part.makeCylinder(2, 10))
thickness_case("hole_outer_out",  ann, 1, +1.0, "pass", 241.7451)
thickness_case("hole_outer_in",   ann, 1, -1.0, "pass", 257.6106)
thickness_case("hole_bottom_out", ann, 2, +1.0, "pass", 540.3400)
thickness_case("hole_bottom_in",  ann, 2, -1.0, "pass", 461.8141)
thickness_case("hole_top_out",    ann, 3, +1.0, "pass", 540.3400)
thickness_case("hole_top_in",     ann, 3, -1.0, "pass", 461.8141)
thickness_case("hole_inner_out",  ann, 4, +1.0, "pass", 531.0589)
thickness_case("hole_inner_in",   ann, 4, -1.0, "pass", 358.1416)

# Elliptic pad (a single closed ellipse edge, extruded): Face2 = bottom,
# Face3 = top. The offset of the ellipse is a closed B-spline that is not
# periodic, which the context extension used to stretch 100 lengths past its
# ends: the top came back unhollowed, the bottom as two shells. The volumes
# are Steiner's, sweep/hand.py (the volume integral read them 1.2 short until
# an offset surface's wall was integrated in pieces, 54de50c4c1).
ell = Part.Face(Part.Wire(Part.Ellipse(App.Vector(0, 0, 0), 10, 5).toShape())).extrude(
    App.Vector(0, 0, 8))
thickness_case("ellipse_bottom_out", ell, 2, +1.0, "pass", 609.8911)
thickness_case("ellipse_bottom_in",  ell, 2, -1.0, "pass", 474.1842)
thickness_case("ellipse_top_out",    ell, 3, +1.0, "pass", 609.8911)
thickness_case("ellipse_top_in",     ell, 3, -1.0, "pass", 474.1842)

# Cylinder with a blind pocket in its top: Face3 = bottom. The loop on the
# offset pocket wall lost the orientation of a circle and closed its seam
# wire with two circles running the same way.
cylpocket = Part.makeCylinder(6, 6).cut(Part.makeCylinder(3, 3, App.Vector(0, 0, 3)))
thickness_case("pocket_bottom_out", cylpocket, 3, +1.0, "pass", 433.9707)
thickness_case("pocket_bottom_in",  cylpocket, 3, -1.0, "pass", 346.7660)

# Box with a through hole: Face7 = the hole. The removed cylinder leaves a
# wall at each end, two seam wires on one face, where only one was allowed.
boxhole = Part.makeBox(10, 10, 5).cut(Part.makeCylinder(2, 5, App.Vector(5, 5, 0)))
thickness_case("boxhole_hole_out", boxhole, 7, +1.0, "pass", 457.5959)
thickness_case("boxhole_hole_in",  boxhole, 7, -1.0, "pass", 282.8673)


# Outward with the Arc join past a concave corner: the arc face along one
# edge is cut by the arc of the next, and the loop kept the corner piece
# beyond the cut as a face of its own -- the loop keeps every piece of an
# edge, and the arc's own end closed the corner. L-box Face4 and T Face1 are
# end faces of an arm; the pocketed box's Face7 is a wall of the pocket
# (no reference volume: upstream's result is invalid).
lbox = Part.makeBox(10, 10, 5).cut(Part.makeBox(5, 5, 5, App.Vector(5, 5, 0)))
thickness_case("lbox_arm_end_out", lbox, 4, +1.0, "pass", 388.5671)
tshape = Part.makeBox(12, 4, 4).fuse(Part.makeBox(4, 4, 10, App.Vector(4, 0, 0))).removeSplitter()
thickness_case("tshape_arm_end_out", tshape, 1, +1.0, "pass", 372.9204)
pocketbox = Part.makeBox(10, 10, 6).cut(Part.makeBox(6, 6, 3, App.Vector(2, 2, 3)))
thickness_case("pocketbox_wall_out", pocketbox, 7, +1.0, "pass", None)

# A concave removed face -- the T's bar top beside the post (Face2) --
# outward with the Arc join. The removed face's stretched edge ran on along
# the back of the T and one of its pieces lay on the tangent line of an arc
# face: the plane got the line twice. And a corner sphere, met before the arc
# face that renewed its edge, kept the old edge. Upstream fails this one too;
# the reference is the fork's own.
thickness_case("tshape_bar_top_out", tshape, 2, +1.0, "pass", 382.4425)

# The same face inward. The stretched edge of the removed face crossed the
# far end wall's inner edge above the bar's inner top, and that crossing
# counted as the end wall edge's own end: the corner above the bar's inner
# arc came out as a face of its own. The reference is worked out by hand:
# 288 less the cavity -- bar 40, post 24, under the removed top 8, and the
# corner outside the concave arc, 2 * (1 - pi/4).
thickness_case("tshape_bar_top_in", tshape, 2, -1.0, "pass", 215.5708)

# A box with a pocket, thickened inward with intersection on and the
# Intersection join, crashed: splitting the trimmed faces had no map from
# trimmed to infinite edges and dereferenced it. The result is still invalid
# (as upstream's is); the case is here to run to the end. Since sec 5
# a removed face at a concave edge is built as with intersection off, so
# this input no longer reaches the guarded code; it throws (its walls are
# twice the thickness, the offsets coincide).
def nocrash_case(name, shape, face_index, value, inter, join):
    """The call may fail, but must not take the process down (a crash ends
    the run: the missing summary line is the failure), and must leave its
    input as it was."""
    before = signature(shape)
    faces = [shape.Faces[face_index - 1]]
    try:
        r = shape.makeThickness(faces, value, 1e-7, inter, False, 0, join)
        detail = "valid=%s vol=%.4f" % (r.isValid(), r.Volume)
    except Exception as e:
        detail = "EXCEPTION " + type(e).__name__
    problems = input_problems(shape, before)
    report(name, not problems, False, "; ".join(problems) if problems else "no crash; " + detail)


# Intersection on, the Intersection join, a face of the L-box's top or the T's
# back removed. The section of the removed face with an offset face is
# trimmed to its outermost crossings, then trimmed again from the other face
# that shares it: the guard meant to trim it once, an indexed map's Add(),
# returns the key's index and is never 0. The second pass took the edge's
# own end for a crossing and cut the section short -- the rim face had an
# edge its wall did not (models/Thickness.md sec 4).
# Upstream's volumes.
thickness_case("lbox_top_inter_join_out", lbox, 3, +1.0, "pass", 339.0, True, 2)
thickness_case("lbox_top_inter_join_in",  lbox, 3, -1.0, "pass", 219.0, True, 2)
thickness_case("tshape_back_inter_join_out", tshape, 8, +1.0, "pass", 312.0, True, 2)
thickness_case("tshape_back_inter_join_in",  tshape, 8, -1.0, "pass", 192.0, True, 2)

# A cone with a through hole, its bottom removed, inward with intersection
# on. The cone's and the hole's offsets meet at z=6.485, below the top face's
# offset at z=7, which vanishes; each cut the other at z=7 too, and that
# circle, beyond the seam's span, came out as a face of its own with no area
# (models/Thickness.md sec 4). The reference is worked out by
# hand -- the cavity is the band between r=2.5 and the cone's offset up to
# where they meet -- and is upstream's.
conehole = Part.makeCone(6, 3, 8).cut(Part.makeCylinder(1.5, 8))
thickness_case("conehole_bottom_inter_in", conehole, 3, -1.0, "pass", 307.1946, True, 0)


def sealed_case(name, shape, face_index, value, skin_volume, void_volume, inter, join):
    """A thick solid whose cavity reaches no removed face: a valid solid of two
    closed shells, the skin the input with the removed face kept, and a void."""
    try:
        before = signature(shape)
        r = shape.makeThickness([shape.Faces[face_index - 1]], value, 1e-7, inter, False, 0, join)
        problems = input_problems(shape, before)
        if r.ShapeType != "Solid":
            problems.append("type=%s" % r.ShapeType)
        if not r.isValid():
            problems.append("invalid")
        else:
            problems += loose_end(r, shape)
        vols = sorted((abs(Part.Solid(sh).Volume) for sh in r.Shells), reverse=True)
        if len(r.Shells) != 2 or not all(sh.isClosed() for sh in r.Shells):
            problems.append("shells=%s" % ["%.4f" % v for v in vols])
        else:
            for got, want in zip(vols, (skin_volume, void_volume)):
                if abs(got - want) > RELTOL * want:
                    problems.append("shell %.4f != %.4f" % (got, want))
            want = skin_volume - void_volume
            if abs(r.Volume - want) > RELTOL * want:
                problems.append("volume %.4f != %.4f" % (r.Volume, want))
        detail = "; ".join(problems) if problems else "vol=%.4f" % r.Volume
        report(name, not problems, False, detail)
    except Exception as e:
        report(name, False, False, "EXCEPTION " + str(e).strip().splitlines()[-1])


# The same cone, its top removed, inward: the wall is 1.4 thick at the top,
# the cone's and the hole's inner offsets cross at z=6.485, and no cavity
# reaches the removed face. The material is every point within the thickness
# of a face that stays, so the cavity -- r > 2.5, inside the cone's offset,
# z > 1 -- is closed, and the top stays as skin over it (the user's choice,
# models/Thickness.md sec 10). The fork gave a "valid" 577.918
# with intersection off, a shell crossing itself, and invalid shapes with it
# on: the loop let the band above the crossing take the crossing circle from
# the cavity's band, and intersection off never meets the two offsets.
# Upstream's intersection mode gives this result; its default mode is invalid.
# Hand values: skin 471.2389, void 112.9243 (the band between r=2.5 and the
# cone's offset, z from 1 to 6.4853).
for inter in (False, True):
    for join in (0, 2):
        sealed_case("conehole_top_in_sealed_%s_j%d" % ("inter" if inter else "nointer", join),
                    conehole, 2, -1.0, 471.2389, 112.9243, inter, join)

# Its bottom removed with intersection off: the two offsets were never
# intersected and the cavity ran on to z=7, a sliver of it inside out --
# "valid", 0.761 too much (upstream: invalid). The walls beside the removed
# face are too thin for intersection off, which builds it with intersection
# on now (sec 10).
thickness_case("conehole_bottom_in", conehole, 3, -1.0, "pass", 307.1946, False, 0)
thickness_case("conehole_bottom_join_in", conehole, 3, -1.0, "pass", 307.1946, False, 2)

# The Intersection join, intersection off: the T's right bar top inward, and
# a box pocketed 5 x 5 with its pocket floor removed, came back as valid
# solids of negative volume -- inside out, the quilt's shells met in an order
# that flipped them (the T's left bar top, its mirror image, was right). The
# thick solid is now oriented by classification (FreeCAD
# models/Thickness.md sec 5). Worked out by hand: 288 - 72, and the
# box less its pocket grown by the floor's removal.
pocket5 = Part.makeBox(10, 10, 6).cut(Part.makeBox(5, 5, 3, App.Vector(2.5, 2.5, 3)))
thickness_case("tshape_bar_top_right_join_in", tshape, 7, -1.0, "pass", 216.0, False, 2)
thickness_case("pocket_floor_join_out", pocket5, 11, +1.0, "pass", 591.0, False, 2)
thickness_case("pocket_floor_join_in",  pocket5, 11, -1.0, "pass", 367.0, False, 2)

# The Intersection join, a blind hole's floor removed. The floor meets the
# hole's wall at a concave edge, and the section of the floor with the wall's
# offset was oriented as for a convex one: the band on the offset cylinder
# closed on two circles running the same way -- a face of negative area
# (models/Thickness.md sec 5). Worked out by hand: inward, 462.3
# less the box shrunk by 1 around the hole's offset; outward, the box grown by
# 1 less the hole's offset below its top, less the input.
blindhole = Part.makeBox(10, 10, 5).cut(Part.makeCylinder(2, 3, App.Vector(5, 5, 2)))
thickness_case("blindhole_floor_join_out", blindhole, 8, +1.0, "pass", 533.1327, False, 2)
thickness_case("blindhole_floor_join_in",  blindhole, 8, -1.0, "pass", 326.8496, False, 2)

# Intersection on and the Intersection join, a removed face meeting a
# neighbour at a concave edge -- the L-box's notch wall, the T's post wall, a
# pocket's wall. The splits of the offset faces did not cut the neighbour's
# section where the rim needs it; such a shape is now built as with
# intersection off (models/Thickness.md sec 5). The volumes are
# intersection-off's, which the sweep checked.
thickness_case("lbox_notch_wall_inter_join_out", lbox, 7, +1.0, "pass", 423.0, True, 2)
thickness_case("tshape_post_wall_inter_join_in", tshape, 3, -1.0, "pass", 212.0, True, 2)
thickness_case("pocket_wall_inter_join_in", pocket5, 7, -1.0, "pass", 395.0, True, 2)

# A box with its vertical edges filleted, an end or a side face removed,
# inward: the removed face is tangent to the fillets, whose offsets run
# parallel to it and never meet it; the rim had no edge but the removed
# face's own and the result came back unhollowed. A tube round the tangent
# edge closes the gap, as the Arc join closes a convex edge (FreeCAD
# models/Thickness.md sec 6). Worked out by hand: the input less the
# shrunk rounded box, less the channel to the opening minus two quarter
# discs of the thickness's radius.
filletbox = Part.makeBox(10, 8, 6)
filletbox = filletbox.makeFillet(2, [filletbox.Edges[i] for i in (0, 2, 4, 6)])
thickness_case("filletbox_end_in",  filletbox, 1, -1.0, "pass", 261.1150)
thickness_case("filletbox_side_in", filletbox, 6, -1.0, "pass", 253.1150)
# Outward: the tube turns into the removed face too (the fillet's own offset
# covers the other side), and where it meets the tube round the convex top
# or bottom edge, the corner is an eighth of a sphere. The side face used to
# come back valid at 354.3386: the fillet's offset stretched round the
# cylinder until it crossed the removed plane, a lip in the opening further
# than the thickness from every face kept. Worked out by hand (Steiner): the
# whole skin 422.72, less what lies in front of the removed face, plus the
# two tubes and four eighths of a sphere.
thickness_case("filletbox_end_out",  filletbox, 1, +1.0, "pass", 403.9604)
thickness_case("filletbox_side_out", filletbox, 6, +1.0, "pass", 388.8188)
# A fillet removed: the removed face is curved, tangent to the planes beside
# it, and the tubes and corners above are built on its cylinder. The loop on
# that periodic surface searched and kept a dozen wires, the fillet's own
# outline among them; its edges all lie within the fillet's quarter turn, so
# it now walks the angles as on a plane. Inward, the floor's and the
# ceiling's offsets cut the cylinder in a circle that crosses the walls'
# offsets before it reaches the tubes, and the piece of floor cut off there
# hangs on the shell; it is dropped (models/Thickness.md sec 8). Before: outward an exception, inward a valid 647.5624 -- more than
# the input. Worked out by hand: inward the input less the cavity (its
# section by Green's theorem), outward (Steiner) the whole skin less the
# fillet's slab and two quarter tori, plus two tubes and four sphere pieces.
thickness_case("filletbox_fillet_in",  filletbox, 3, -1.0, "pass", 267.0193)
thickness_case("filletbox_fillet_out", filletbox, 3, +1.0, "pass", 405.9034)
# The same faces with the Intersection join, which builds no tubes: the
# neighbour's offset ran round its cylinder to the removed face (a lip,
# 382.017 for the end face outward) or never met it (inward: the input came
# back unhollowed; a fillet face threw). The gap is closed by the tube's sharp
# counterpart: a strip of the neighbour's tangent plane a thickness into the
# removed face, offset with it, and a wall square to the removed face at the
# strip's far edge; cubes where the Arc join has sphere eighths (FreeCAD
# models/Thickness.md sec 9). Worked out by hand: the sharp-grown skin
# less the slab in front of the removed face, plus the squares; inward the
# channel narrowed by a square at each side; for a fillet the squares reach
# its cylinder (Green's theorem for the cavity's corner). At r=2 the wall of
# one tangent edge lies in the plane of the other side's offset; the r=2.5
# fillet has no such coincidence.
thickness_case("filletbox_end_join_in",    filletbox, 1, -1.0, "pass", 262.8319, False, 2)
thickness_case("filletbox_end_join_out",   filletbox, 1, +1.0, "pass", 422.7964, False, 2)
thickness_case("filletbox_side_join_in",   filletbox, 6, -1.0, "pass", 254.8319, False, 2)
thickness_case("filletbox_side_join_out",  filletbox, 6, +1.0, "pass", 406.7964, False, 2)
thickness_case("filletbox_fillet_join_in",  filletbox, 3, -1.0, "pass", 268.7129, False, 2)
thickness_case("filletbox_fillet_join_out", filletbox, 3, +1.0, "pass", 424.7690, False, 2)
# FreeCAD's PartDesign case 5829: a box filleted all round at 8 with a wedge
# on its back, the box's large face removed, 1 inward. The model is the fillet
# as the kernel made it while a corner's plate was held tangent whatever it
# missed (ChFi3d_Builder::SetPlateG0Fallback at infinity): its corner
# vertices carry tolerances up to 0.058, and the two walls either side of a
# fillet's end, not yet cut back, meet 0.38 from the vertex they share.
# BRepAlgo_Loop looked for that vertex where it stands, not where it sits on
# the edges, took the meeting for a crossing inside both and gave them a
# second vertex at the parameter of the first: the wall had no wire, and the
# offset came back with no face ("command not done"). The walls' new line
# keeps that meeting: it ends 0.378 from the vertex, at tolerance 0.397 (the
# input's own curves end on theirs; its looseness is between the walls and
# the vertex, which only the thickness turns into an edge's end).
case5829 = Part.Shape()
case5829.importBrep(os.path.join(MODELS, "case5829_fillet.brep"))
thickness_case("case5829_fillet_in", case5829, 8, -1.0, "pass", 19564.4844, loose_ok=0.4)

# occ-issues #613: a filleted part (FreeCAD's Fillet, stored in the issue's
# file), its top and bottom faces removed, 2 thick. Inward with the Arc join
# it ran for ever: a section edge stretched 100 times its length past its
# B-spline read the curve extrapolated, its pcurve 2e27 out of its face, and
# the offset surface's evaluation there could not move its point (fixed in
# Geom_OffsetSurfaceUtils and in the stretch, kept to the curves). Then a
# face's edge ranged 2e-5 past its curve lost its pcurve on a plane and the
# 2D intersection threw a null object (ExtentFace, kept to the curves too).
# Then the top's offset cone, its seam 2e-8 off where the circle the cap's
# plane cuts from it starts, gave no section at all (the pave filler found
# no vertex at the circle's bounds; PutClosingPaveOnCurve), and the cap was
# kept whole: refused as unhollowed. Made now: its faces on the input or 2
# inside it, but for one loose end (allowed below): the inner cone's seam
# ends where the offset cone and cylinder meet, z 7.9476 at 2, its vertex at
# z 8, the corner moved by the cylinder's normal only. Outward the top's
# offset cone again gave no section with the top's plane, now in
# ExtentFace: enlarged to a whole turn it started 2.1e-8 off the cone's
# seam, where the circle starts (BRepOffset_Tool::EnLargeFace), and the
# offset was left 0.05 above the plane; invalid. Made now, with the same
# loose end (README.md, #613, sec 41).
issue613 = Part.Shape()
issue613.importBrep(os.path.join(MODELS, "issue613_fillet.brep"))
# Up to the fork's offset fix level 3, that is: from level 4 the crease is
# cut, the two walls by each other, and the volumes are others (sec 74,
# below). These run at the suite's level, 3 at most.
_LEVEL3 = min(FIX_LEVEL, 3)
thickness_case("issue613_fillet_top_bottom_in", issue613, [7, 16], -2.0, "pass", 10194.8311,
               loose_ok=0.06, fix_level=_LEVEL3)
thickness_case("issue613_fillet_top_in", issue613, [7], -2.0, "pass", 12835.3408, loose_ok=0.06,
               fix_level=_LEVEL3)
thickness_case("issue613_fillet_top_bottom_in_half", issue613, [7, 16], -0.5, "pass", 2647.5510,
               loose_ok=0.015, fix_level=_LEVEL3)
thickness_case("issue613_fillet_top_bottom_out", issue613, [7, 16], +2.0, "pass", 11247.7097,
               loose_ok=0.06, fix_level=_LEVEL3)
thickness_case("issue613_fillet_top_out", issue613, [7], +2.0, "pass", 14889.3719, loose_ok=0.06,
               fix_level=_LEVEL3)
thickness_case("issue613_fillet_top_bottom_out_half", issue613, [7, 16], +0.5, "pass", 2713.3574,
               loose_ok=0.015, fix_level=_LEVEL3)
# The same part, one flat of its roof removed. Every edge of a flat is
# tangent to its neighbour -- the blend to the cone and the blend to the
# ridge -- so the rim is closed by tubes round the edges (README.md, sec 70).
# Face 15's blend to the cone is in two halves (faces 2 and 6): the two
# tubes round them end in the same quarter circle where the halves meet,
# and each had its own; the shell stayed open there and the thickness was
# refused, at any value, either way. Face 21 is its mirror image with the
# blend in one (face 12): made outward at 1, refused inward and at 0.5 --
# the section of its two tubes, on one of them, has a tangent at its very
# end that points 48 deg off the curve, and the loop took the edge for one
# leaving the other side of the tube's edge. The volumes of the two flats
# differ by what the two models of the blend do, 2e-6 of them.
for tag, face in (("split_blend", 15), ("whole_blend", 21)):
    for way, value, vols in (("out", 1.0, (6773.6378, 6773.6496)),
                             ("in", -1.0, (6096.2692, 6096.2767)),
                             ("out_half", 0.5, (3286.0136, 3286.0189)),
                             ("in_half", -0.5, (3116.4126, 3116.4171))):
        thickness_case("issue613_flat_%s_%s" % (tag, way), issue613, [face], value, "pass",
                       vols[0 if face == 15 else 1], loose_ok=0.03 * abs(value),
                       fix_level=_LEVEL3)
# The same part, a blend up to the ridge removed, 0.5 either way: faces 17
# and 20, mirror images, a quarter cylinder 1.81 wide (at 1 the rims from
# its two sides would overlap, and it is refused). Face 17 was made and
# face 20 refused: the offsets of the blend below and of a corner blend
# share an edge that the loop of one renews, its end vertex renewed, and
# the other, rebuilt before, kept as it was -- an edge each along one curve
# once the vertices were put back, and the shell open there. On face 17's
# side the faces come in the other order (README.md, sec 71).
for tag, face in (("right", 17), ("left", 20)):
    for way, value, vol in (("out_half", 0.5, 3629.8323), ("in_half", -0.5, 3453.5477)):
        thickness_case("issue613_ridge_blend_%s_%s" % (tag, way), issue613, [face], value, "pass",
                       vol, loose_ok=0.03 * abs(value), fix_level=_LEVEL3)
# The same part with the Intersection join, a flat or a blend removed: no
# answer, and none came -- an exception came out of the offset where a
# refusal is due, of a curve trimmed to no range, of a surface evaluated
# where it is not: a message that says nothing, and the offset's other way
# untried. Refused now (README.md, sec 73).
def own_refusal_case(name, shape, face_indices, value, inter=False, join=0, fix_level=None):
    """Refused by the offset itself (FreeCAD's CADKernelError, "Thickness
    failed"): not by an exception out of it, which FreeCAD hands on as it
    came (Part.OCCError, the kernel's class and function for a message). At
    the fork's offset fix level `fix_level` if given."""
    before = signature(shape)
    faces = [shape.Faces[i - 1] for i in face_indices]
    previous = None if fix_level is None else set_offset_fix_level(fix_level)
    try:
        r = shape.makeThickness(faces, value, 1e-7, inter, False, 0, join)
        report(name, False, False, "answered: %s valid=%s vol=%.4f" % (
            r.ShapeType, r.isValid(), r.Volume))
    except Part.OCCError as e:
        report(name, False, False,
               "an exception of the kernel's: %s" % " ".join(str(e).split())[:90])
    except App.Base.FreeCADError:
        problems = input_problems(shape, before)
        report(name, not problems, False, "; ".join(problems) if problems else "refused")
    finally:
        if previous is not None:
            set_offset_fix_level(previous)


for face, value in ((15, 1.0), (15, 0.5), (17, 1.0), (17, 0.5), (20, 1.0), (20, 0.5), (11, -1.0),
                    (14, -1.0)):
    own_refusal_case("issue613_inter_join_f%d_%s%g_refused" % (face, "out" if value > 0 else "in",
                                                             abs(value)),
                     issue613, [face], value, False, 2)


# Sec 74, the fork's offset fix level 4. The part's side is a cylinder up to
# z = 8 and a cone 1.5 deg off it above: a crease, and the analysis took the
# two for tangent (any two faces within 0.1 rad are, by its weak test). The
# offsets of tangent faces are joined as they are, along the offset of their
# edge, not cut by each other: 2 inward the two walls ran 0.052 past each
# other at the crease and outward they ended 0.052 apart, the edge between
# them loose enough to hold either, and the solid's volume, summed over its
# faces, counted that band of the wall twice or not at all -- 46 short of
# 10240, and 66 of 11313 outward. From level 4 the faces are tangent by that test while
# their offsets miss by no more than 0.001 (or the faces are within 0.001
# rad): the crease is cut, inward, or closed by a tube, outward.
# The volumes of the wall between z = 2 and z = 12, where the part is its
# side alone, are the hand values: the side's meridian is a line and a line.
def issue613_wall_by_hand(value, z0=2.0, z1=12.0, steps=40000):
    """The volume between the part's side and its offset by `value` between
    two heights, the offsets of the cylinder and the cone cut by each other
    (inward) or joined by the tube round the crease (outward)."""
    al, t = math.radians(1.5), abs(value)

    def cone(z):
        return 22.5 - (z - 8) * math.tan(al)

    def side(z):
        return 22.5 if z <= 8 else cone(z)

    def skin(z):
        if value > 0:
            if z <= 8:
                return 22.5 + t
            if z <= 8 + t * math.sin(al):
                return 22.5 + math.sqrt(t * t - (z - 8) ** 2)
            return cone(z) + t / math.cos(al)
        # the two offsets cross below the crease, at 8 - t tan(al / 2)
        return 22.5 - t if z <= 8 - t * math.tan(al / 2) else cone(z) - t / math.cos(al)

    h = (z1 - z0) / steps
    return sum(math.pi * abs(skin(z0 + (i + 0.5) * h) ** 2 - side(z0 + (i + 0.5) * h) ** 2)
               for i in range(steps)) * h


def issue613_wall_case(name, face_indices, value, fix_level, short=0.0, within=0.01):
    """The thickness of #613's part at the fork's offset fix level
    `fix_level`, cut between z = 2 and z = 12: the hand value less `short`,
    to `within`."""
    previous = set_offset_fix_level(fix_level)
    try:
        r = issue613.makeThickness([issue613.Faces[i - 1] for i in face_indices], value, 1e-7,
                                   False, False, 0, 0)
        got = r.common(Part.makeBox(100, 100, 10, App.Vector(-50, -50, 2))).Volume
        want = issue613_wall_by_hand(value) - short
        ok = r.isValid() and abs(got - want) < within
        detail = "wall %.4f, by hand %.4f%s" % (got, want + short,
                                                " less %.4f" % short if short else "")
    except Exception as e:
        ok = False
        detail = "EXCEPTION " + str(e).strip().splitlines()[-1]
    finally:
        set_offset_fix_level(previous)
    report(name, ok, False, detail)


for way, faces, value, vol, gap in (("top_bottom_in", [7, 16], -2.0, 10240.2303, 1e-3),
                                    ("top_in", [7], -2.0, 12880.7391, 1e-3),
                                    ("top_bottom_in_half", [7, 16], -0.5, 2660.6365, 1e-3),
                                    ("top_bottom_out", [7, 16], +2.0, 11312.6514, 2e-3),
                                    ("top_out", [7], +2.0, 14954.3397, 2e-3),
                                    ("top_bottom_out_half", [7, 16], +0.5, 2727.6577, 1e-3)):
    thickness_case("issue613_fillet_%s_level4" % way, issue613, faces, value, "pass", vol,
                   loose_ok=gap, fix_level=4, max_gap=gap)
for way, value in (("in", -2.0), ("out", +2.0), ("in_half", -0.5), ("out_half", +0.5)):
    issue613_wall_case("issue613_wall_by_hand_%s_level4" % way, [7, 16], value, 4)
# Below level 4 as before, short by the band: 46.10 inward, 65.84 outward
# (2/3 pi r^2 x 0.0524 is 46.09 at r = 20.5 and 65.82 at 24.5).
issue613_wall_case("issue613_wall_by_hand_in_level3", [7, 16], -2.0, 3, short=46.0976, within=0.05)
issue613_wall_case("issue613_wall_by_hand_out_level3", [7, 16], +2.0, 3, short=65.8383, within=0.05)
for tag, face in (("split_blend", 15), ("whole_blend", 21)):
    for way, value, vols in (("out", 1.0, (6803.5011, 6803.5087)),
                             ("in", -1.0, (6121.2553, 6121.2586)),
                             ("out_half", 0.5, (3300.3137, 3300.3169)),
                             ("in_half", -0.5, (3129.4968, 3129.4993))):
        thickness_case("issue613_flat_%s_%s_level4" % (tag, way), issue613, [face], value, "pass",
                       vols[0 if face == 15 else 1], loose_ok=0.03 * abs(value), fix_level=4)
        issue613_wall_case("issue613_flat_%s_wall_by_hand_%s_level4" % (tag, way), [face], value,
                           4)
for tag, face in (("right", 17), ("left", 20)):
    for way, value, vol in (("out_half", 0.5, 3644.1299), ("in_half", -0.5, 3466.6297)):
        thickness_case("issue613_ridge_blend_%s_%s_level4" % (tag, way), issue613, [face], value,
                       "pass", vol, loose_ok=0.03 * abs(value), fix_level=4)
# #662's part has the same crease, wider: a quarter of a cylinder of radius 20,
# 5 high, under a cone that comes in to 17 at z = 44 -- 4.4 deg -- and its
# thickness of 1.2 with the Intersection join, the two flat sides and the
# bottom removed, was 10 short of 1918.17 with an end 0.046 loose. Here that
# outer shape alone, whose thick solid has a value by hand whole: the side's
# wall as above, and the top's.
def issue662_quarter():
    v = App.Vector
    profile = Part.Face(Part.makePolygon([v(0, 0, 0), v(20, 0, 0), v(20, 0, 5), v(17, 0, 44),
                                          v(0, 0, 44), v(0, 0, 0)]))
    return profile.revolve(v(), v(0, 0, 1), 90)


def issue662_quarter_by_hand(value, join, steps=20000):
    """The thick solid of issue662_quarter(), its two flat sides and its
    bottom removed: a quarter turn of the area between the meridian and its
    offset by `value`, the offsets of the cylinder and the cone cut by each
    other or (outward, the Arc join, `join` 0) joined by a tube, and the
    same at the top's rim."""
    al, t = math.atan(3.0 / 39.0), abs(value)

    def cone(z):
        return 20.0 - (z - 5) * math.tan(al)

    def side(z):
        return 20.0 if z <= 5 else cone(z)

    def skin(z):
        if value < 0:
            return 20.0 - t if z <= 5 - t * math.tan(al / 2) else cone(z) - t / math.cos(al)
        if join:
            return 20.0 + t if z <= 5 + t * math.tan(al / 2) else cone(z) + t / math.cos(al)
        if z <= 5:
            return 20.0 + t
        if z <= 5 + t * math.sin(al):
            return 20.0 + math.sqrt(t * t - (z - 5) ** 2)
        if z <= 44 + t * math.sin(al):
            return cone(z) + t / math.cos(al)
        return 17.0 + math.sqrt(max(t * t - (z - 44) ** 2, 0.0))

    def integral(f, a, b):
        h = (b - a) / steps
        return sum(f(a + (i + 0.5) * h) for i in range(steps)) * h

    # piece by piece, so that no step straddles a corner of the meridian
    if value > 0:
        cuts = [0.0, 5.0, 5 + t * math.tan(al / 2), 5 + t * math.sin(al), 44.0,
                44 + t * math.sin(al), 44 + t]
        f = lambda z: skin(z) ** 2 - (side(z) ** 2 if z < 44 else 0.0)  # noqa: E731
    else:
        cuts = [0.0, 5 - t * math.tan(al / 2), 5.0, 44 - t, 44.0]
        f = lambda z: side(z) ** 2 - (skin(z) ** 2 if z < 44 - t else 0.0)  # noqa: E731
    return math.pi / 4 * sum(integral(f, a, b) for a, b in zip(cuts, cuts[1:]))


def issue662_quarter_case(name, value, join, fix_level, short=0.0):
    """At the fork's offset fix level `fix_level`: valid, the volume by hand
    less `short`, to 0.002, and with nothing short no end loose."""
    shape = issue662_quarter()
    faces = [f for f in shape.Faces
             if f.Surface.TypeId == "Part::GeomPlane" and f.BoundBox.ZMin < 43]
    previous = set_offset_fix_level(fix_level)
    try:
        r = shape.makeThickness(faces, value, 1e-7, False, False, 0, join)
        want = issue662_quarter_by_hand(value, join) - short
        problems = [] if r.isValid() else ["invalid"]
        if len(faces) != 3:
            problems.append("%d faces to remove" % len(faces))
        if abs(r.Volume - want) > 0.002:
            problems.append("volume %.4f != %.4f" % (r.Volume, want))
        if not short and widest(r) > 1e-6:
            problems.append("gap %.3g" % widest(r))
        detail = "; ".join(problems) if problems else "vol=%.4f, by hand %.4f%s" % (
            r.Volume, want + short, " less %.4f" % short if short else "")
        ok = not problems
    except Exception as e:
        ok = False
        detail = "EXCEPTION " + str(e).strip().splitlines()[-1]
    finally:
        set_offset_fix_level(previous)
    report(name, ok, False, detail)


for way, value in (("out", 1.2), ("in", -1.2)):
    for tag, join in (("arc", 0), ("join", 2)):
        issue662_quarter_case("issue662_quarter_%s_%s_level4" % (way, tag), value, join, 4)
# With the crease cut, a blend of the roof removed inward came back "done":
# of the offsets only the bottom's and the cylinder's, closed into a void by
# the cone's with no bounds but the crease, the removed blend back whole;
# invalid, 21192 for a wall of some 3400. Refused below level 4 (the same
# faces there weigh no less than the part), and refused at level 4: an
# invalid answer that opens through none of the removed faces is none.
# (Two of them, faces 11 and 14 at 0.5 inward with the Arc join, were cases
# here until they were made: sec 76.)
for face, value, join in ((5, -1.0, 2), (12, -0.5, 2)):
    own_refusal_case("issue613_blend_f%d_in%g_%s_refused_level4" % (
        face, abs(value), "join" if join else "arc"), issue613, [face], value, False, join,
        fix_level=4)
# Sec 75: the part's blends removed, each alone, the Arc join. They are
# B-splines that end where their faces do. The tube round a blend's end edge
# has its edge on the blend found point by point, by a circle round each
# point of the end edge, and at the two corners the circle passes 0.02 to
# 0.05 outside the long edge beside it, off the surface: no edge, no tube,
# refused. Found now on the surface carried on past its bounds. The volumes
# are other from level 4, the crease of sec 74 cut.
for face, value, vol3, vol4 in ((2, 0.5, 3614.0645, 3628.3739), (2, -0.5, 3453.1586, 3466.2519),
                                (6, 0.5, 3614.0643, 3628.3737), (6, -0.5, 3453.1586, 3466.2519),
                                (12, 0.5, 3581.5236, 3595.8266), (12, -0.5, 3429.3979, 3442.4798),
                                (4, 0.5, 3643.9898, 3658.2869), (4, -0.5, 3474.7121, 3487.7925),
                                (8, 0.5, 3643.9898, 3658.2869), (8, -0.5, 3474.7121, 3487.7925),
                                (11, 0.5, 3644.0083, 3658.3075), (14, 0.5, 3644.0083, 3658.3075),
                                (5, -0.5, 3474.3593, 3487.4382), (5, -1.0, 6774.2630, 6799.2378),
                                (9, -0.5, 3474.3596, 3487.4385), (9, -1.0, 6774.2630, 6799.2378),
                                (10, -0.5, 3474.3593, 3487.4382), (10, -1.0, 6774.2630, 6799.2378),
                                (13, -0.5, 3474.3596, 3487.4385), (13, -1.0, 6774.2630, 6799.2378),
                                # the corner blend next to the long one, at 1: its edge with the
                                # long blend is 0.9 deg off tangent, a tube in the last attempt
                                (8, 1.0, 7451.2253, 7481.0829), (8, -1.0, 6774.4527, 6799.4308),
                                # Sec 76: the other corner blends. The section of two tubes
                                # that start from one corner is put on the corner's vertex
                                # where it ends within a thousandth of the smaller tube's size
                                # of it; here it ends 0.0033 off, 0.0032 being that. From
                                # five thousandths in the last attempt.
                                (4, 1.0, 7451.2254, 7481.0830), (4, -1.0, 6774.4527, 6799.4308),
                                (11, -0.5, 3474.7235, 3487.8039), (14, -0.5, 3474.7235, 3487.8039),
                                (11, 1.0, 7451.2691, 7481.1316), (11, -1.0, 6774.4680, 6799.4462),
                                (14, 1.0, 7451.2691, 7481.1316), (14, -1.0, 6774.4680, 6799.4462)):
    tag = "issue613_blend_f%d_%s%g" % (face, "out" if value > 0 else "in", abs(value))
    thickness_case(tag, issue613, [face], value, "pass", vol3, loose_ok=0.03 * abs(value),
                   fix_level=_LEVEL3)
    thickness_case(tag + "_level4", issue613, [face], value, "pass", vol4, fix_level=4,
                   max_gap=5e-4)
# Sec 88: the long blends at 1. They are 3.21 wide at their ends and 1.75 in
# the middle, so that over the middle third the two rims overlap and the two
# long tubes pass through each other; nothing cut a tube by one that is not
# its neighbour, and the answer -- valid, through itself -- was not taken
# (sec 75). In the last attempt such tubes are cut by each other: the rims
# close over the middle of the blend and the solid opens at its two ends.
for face, value, vol3, vol4 in ((12, 1.0, 7369.4553, 7399.3349), (12, -1.0, 6747.1344, 6772.1238),
                                (2, 1.0, 7411.4308, 7441.3026), (2, -1.0, 6761.4043, 6786.3975),
                                (6, 1.0, 7411.4368, 7441.3063), (6, -1.0, 6761.3972, 6786.3943)):
    tag = "issue613_blend_f%d_%s%g" % (face, "out" if value > 0 else "in", abs(value))
    thickness_case(tag, issue613, [face], value, "pass", vol3, loose_ok=0.03 * abs(value),
                   fix_level=_LEVEL3)
    thickness_case(tag + "_level4", issue613, [face], value, "pass", vol4, fix_level=4,
                   max_gap=5e-4)
# The long blend in one face has the two tubes' section whole in its middle.
# What of each tube lies within the other is no face of the wall, and the
# removed face between the tubes' two edges on it is rim: with the pieces
# kept and no rim there the solid was valid, with a groove along the rim
# down to the section and the section on four faces (7398.6431 and
# 6769.6442 at level 4, short of the wall by the groove). Every edge on two
# faces.
def _two_faces_an_edge_case(name, shape, face, value, fix_level):
    previous = set_offset_fix_level(fix_level)
    try:
        r = shape.makeThickness([shape.Faces[face - 1]], value, 1e-7, False, False, 0, 0)
        uses = {}
        for f in r.Faces:
            for e in f.Edges:
                if not e.Degenerated and not e.isSeam(f):
                    uses[e.hashCode()] = uses.get(e.hashCode(), 0) + 1
        others = sorted(n for n in uses.values() if n != 2)
        report(name, r.isValid() and not others, False,
               "every edge on two faces" if not others else "edges on %s faces" % others)
    except Exception as e:
        report(name, False, False, "EXCEPTION " + str(e).strip().splitlines()[-1][:80])
    finally:
        set_offset_fix_level(previous)


for value in (1.0, -1.0):
    _two_faces_an_edge_case("issue613_blend_f12_%s1_two_faces_an_edge" % (
        "out" if value > 0 else "in"), issue613, 12, value, 4)
# The blends up to the ridge are 1.8 wide all along: at 1 the rims close over
# the whole of them, and with the tubes cut by each other the answer is the
# part hollow with no way in -- valid, sound, and not what was asked. Refused
# still.
for value in (1.0, -1.0):
    own_refusal_case("issue613_ridge_blend_f17_%s%g_sealed_refused" % (
        "out" if value > 0 else "in", abs(value)), issue613, [17], value, False, 0, fix_level=4)
# From level 5 it is the answer (sec 94): a valid solid of two closed shells
# apart, the part's skin whole and its offset, no edge on more than two
# faces -- a manifold, which the user's rule of 2026-11-19 keeps.


def _sealed_at_level5_case(name, shape, face, value, shell_volumes, volume=None):
    """`volume`: the solid's own, held to 0.005 -- the shells' volumes are held
    to RELTOL each, which lets a hollow 0.1 off in 11500 through."""
    previous = set_offset_fix_level(5)
    try:
        r = shape.makeThickness([shape.Faces[face - 1]], value, 1e-7, False, False, 0, 0)
        problems = [] if r.isValid() and r.ShapeType == "Solid" else ["invalid or no solid"]
        vols = sorted(abs(Part.Solid(sh).Volume) for sh in r.Shells)
        if len(vols) != 2 or not all(sh.isClosed() for sh in r.Shells):
            problems.append("shells=%s" % ["%.4f" % v for v in vols])
        else:
            for got, want in zip(vols, sorted(shell_volumes)):
                if abs(got - want) > RELTOL * want:
                    problems.append("shell %.4f != %.4f" % (got, want))
        if volume is not None and abs(r.Volume - volume) > 0.005:
            problems.append("vol %.4f != %.4f" % (r.Volume, volume))
        report(name, not problems, False,
               "; ".join(problems) if problems else "vol=%.4f, two shells" % r.Volume)
    except Exception as e:
        report(name, False, False, "EXCEPTION " + str(e).strip().splitlines()[-1][:80])
    finally:
        set_offset_fix_level(previous)


for _face in (17, 20):
    _sealed_at_level5_case("issue613_ridge_blend_f%d_out1_sealed" % _face, issue613, _face, 1.0,
                           (43667.1290, 51146.3764))
    _sealed_at_level5_case("issue613_ridge_blend_f%d_in1_sealed" % _face, issue613, _face, -1.0,
                           (43667.1290, 36887.2032))
# The cylinder under the cone removed: the bottom is left a piece of its own,
# a disc of the thickness, and the cone's edge with the cylinder, 1.5 deg off
# tangent, is closed by a tube in the last attempt -- the cone's offset
# carried on down never comes to the cylinder's surface. The same at every
# level: the crease is not between two faces that stay.
for value, upper in ((0.5, 2293.6306), (-0.5, 2197.8106), (1.0, 4736.4219), (-1.0, 4351.5662)):
    pieces_case("issue613_cylinder_%s%g" % ("out" if value > 0 else "in", abs(value)), issue613,
                [3], value, [upper, math.pi * 22.5 ** 2 * abs(value)])
# Sec 89: the same solids as B-splines (Shape.toNurbs). Refused, each of
# them, where the solid in analytic form is made: the thick solid is asked
# of the analytic twin after a refusal (BRepOffset_Tool::AnalyticTwin). The
# volumes are those of the analytic shapes.
sys.path.insert(0, os.path.join(HERE, "probe"))
import shapes as _probe1  # noqa: E402
import shapes3 as _probe3  # noqa: E402
for _mod, _name, _face, _value, _vol in (
        (_probe3, "chamfer_2x2", 1, 0.5, 992.6323), (_probe3, "chamfer_2x2", 1, -0.5, 918.0083),
        (_probe1, "stadium", 2, 0.5, 523.8603), (_probe1, "stadium", 2, -0.5, 464.2097),
        (_probe1, "stadium", 7, 0.5, 561.5438), (_probe1, "stadium", 7, -0.5, 495.9301),
        (_probe1, "box_all12", 6, 0.5, 1037.1089), (_probe1, "box_all12", 6, -0.5, 950.1744),
        (_probe1, "capsule", 2, 0.5, 250.1816), (_probe1, "capsule", 2, -0.5, 232.5614),
        # the slope of a wedge: a plane no test but its poles' took for one
        (_probe1, "wedge_fillet", 1, 0.5, 669.1214), (_probe1, "wedge_fillet", 1, 1.0, 1403.7863)):
    thickness_case("nurbs_%s_f%d_%s%g" % (_name, _face, "out" if _value > 0 else "in", abs(_value)),
                   _mod.SHAPES[_name]().toNurbs(), _face, _value, "pass", _vol)
# A twin's thick solid that opens nowhere is none: a shaft in two steps with
# a fillet between them, its end removed 1 inward, came back from its twin
# valid, sound and 4131.4075 for a skin of 1424.3925 -- the shaft with a
# dent. Refused, as it was before there was a twin.
import shapes2 as _probe2  # noqa: E402
own_refusal_case("nurbs_stepped_shaft_fillet_f1_in1_dent_refused",
                 _probe2.SHAPES["stepped_shaft_fillet"]().toNurbs(), [1], -1.0, False, 0)
# An edge on four faces: valid by BRepCheck and no solid, two sheets of the
# boundary touching along the edge. A cylinder with its top chamfered, the
# chamfer removed 1 inward (988.5545, the cavity closed and touching the
# skin along a circle), and the shaft above as modelled, its end removed 1
# inward (1424.3925). Refused from level 5.
own_refusal_case("cyl_chamfer_top_f2_in1_edge_on_four_faces_refused",
                 _probe1.SHAPES["cyl_chamfer_top"](), [2], -1.0, False, 0, fix_level=5)
own_refusal_case("stepped_shaft_fillet_f1_in1_edge_on_four_faces_refused",
                 _probe2.SHAPES["stepped_shaft_fillet"](), [1], -1.0, False, 0, fix_level=5)
# Sec 92: a face's offset on the wrong side of it. A revolved cup with a
# wall 1.955 thick, its bottom (face 1) or its floor (face 5) removed 1
# inward: the offsets of the wall's two sides pass each other and both are
# kept, a slit up the wall counted inside out -- valid, 2509.0262 and
# 2494.6529, 199 and 254 of some 2930 random points wrong. Refused from
# level 5; since sec 93 the bottom's is made, since sec 107 the floor's
# (both below).
# Sec 93: a vertex of the answer inside the wall of a face that stays, the
# two offsets crossing by a hair (0.95 inward: valid, 2389.7212 and
# 2381.7613, the wall 1.887 thick at its foot) -- and such an answer, or
# one of sec 92, made again with every pair of faces intersected: the
# bottom's is right (the wall solid, a pocket in the bottom), the floor's
# was refused until sec 107. Level 5.


# Sec 91: an edge off one of its pcurves by a hair more than its tolerance
# (1.4e-7 under 1.4e-7), which BRepCheck takes and BOP's check of a shape
# names (BOPAlgo_InvalidCurveOnSurface) -- 50 of 1658 results of the probe.
# From level 5 the edge has the tolerance it needs and the check is clean
# (Shape.check(True)).
def _bop_clean_case(name, shape, face, value, volume):
    previous = set_offset_fix_level(5)
    try:
        r = shape.makeThickness([shape.Faces[face - 1]], value, 1e-7, False, False, 0, 0)
        problems = [] if r.isValid() else ["invalid"]
        if abs(r.Volume - volume) > RELTOL * volume:
            problems.append("volume %.4f != %.4f" % (r.Volume, volume))
        try:
            r.check(True)
        except Exception as e:
            problems.append("; ".join(sorted(set(
                ln.strip() for ln in str(e).splitlines() if ln.startswith("Error in"))))[:80])
        report(name, not problems, False,
               "; ".join(problems) if problems else "vol=%.4f, BOP's check clean" % r.Volume)
    except Exception as e:
        report(name, False, False, "EXCEPTION " + str(e).strip().splitlines()[-1][:80])
    finally:
        set_offset_fix_level(previous)


for _mod, _name, _face, _value, _vol in (
        (_probe1, "box_all12", 2, 1.0, 2159.4971), (_probe1, "box_all12", 6, -0.5, 950.1744),
        (_probe1, "box_top1", 3, 0.5, 1091.8779), (_probe1, "stadium", 2, 1.0, 1118.2745),
        (_probe2, "enclosure", 3, 1.0, 4427.1741), (_probe1, "box_round", 9, -1.0, 1830.1308),
        # sec 93: the cup's bottom, made with every pair of faces intersected
        (_probe2, "revolve_cup", 1, -0.95, 2388.3108), (_probe2, "revolve_cup", 1, -1.0, 2433.3864),
        (_probe2, "revolve_cup", 1, -1.1, 2481.7323),
        # sec 107: the cup's floor. The two offsets of the wall pass each
        # other without meeting from the floor's plane up, and the rim on
        # that plane ends on the outer side's offset: the floor's plane is
        # cut by the offsets of faces that are no neighbours of it too, and
        # the section with the neighbour's offset, buried in the other
        # wall, left out. The volumes are those of the part less the cavity
        # made by booleans (probe/cup_exact.py), the same solids by 20000
        # random points; at 0.95 the wall keeps a void above the pocket.
        (_probe2, "revolve_cup", 5, -0.95, 2380.6611), (_probe2, "revolve_cup", 5, -1.0, 2423.2202),
        (_probe2, "revolve_cup", 5, -1.1, 2469.1555),
        # sec 108: the cup from 1.15 inward, the bottom or the floor: whole
        # but for a pocket, and heavier than half the thickness times its
        # area -- an answer of every pair of faces was held to that. The
        # volumes of probe/cup_exact.py and probe/cup_bottom_exact.py.
        (_probe2, "revolve_cup", 5, -1.2, 2513.7533), (_probe2, "revolve_cup", 5, -1.5, 2639.6807),
        (_probe2, "revolve_cup", 1, -1.2, 2527.0493), (_probe2, "revolve_cup", 1, -1.5, 2650.4626)):
    _bop_clean_case("%s_f%d_%s%g_bop_clean" % (_name, _face, "out" if _value > 0 else "in",
                                               abs(_value)),
                    _mod.SHAPES[_name](), _face, _value, _vol)
# Sec 95: the section of two tubes that touch at a vertex, where the walk
# of it ended a hair beside the vertex (7.2e-5) and the fitted curve came
# to the vertex with a hook, along the edge beside it: the edge off its
# pcurve by more than its tolerance, named by BOP's check; the same solid
# as B-splines refused, its twin's answer not sound. From level 5 the
# section is fitted to the walked points, ending on the vertex. And a shape
# with a location: the test of sec 92 moved a normal by the face's location
# twice, and the enclosure turned half round was refused.
_enclosure_turned = _probe2.SHAPES["enclosure"]()
_enclosure_turned.rotate(App.Vector(0, 0, 0), App.Vector(0, 1, 0), 180)
_enclosure_turned.translate(App.Vector(1.3, -2.7, 0.9))
_bop_clean_case("enclosure_turned_f11_out0.5_bop_clean", _enclosure_turned, 11, 0.5, 2121.4539)
_bop_clean_case("enclosure_f14_out1_bop_clean", _probe2.SHAPES["enclosure"](), 14, 1.0,
                4405.2895)
thickness_case("nurbs_enclosure_f11_out0.5", _probe2.SHAPES["enclosure"]().toNurbs(), 11, 0.5,
               "pass", 2121.4539, fix_level=5)
# Sec 96: the Intersection join refused where a tangent edge has no tube to
# lean on, though the Arc join would build none either: no edge between two
# kept faces convex outward or concave inward, and the kept face beside a
# tangent edge of the removed one never coming to it when carried on. From
# level 5 such a run is given the Arc join's answer. And a tube's fillet
# removed inward at 1, invalid with the Intersection join, is refused.
for _name, _shape, _face, _value, _volume in (
        ("box_all12", _probe1.SHAPES["box_all12"], 1, -0.5, 885.5000),
        ("box_all12", _probe1.SHAPES["box_all12"], 10, 0.5, 1037.1089),
        ("cyl_both", _probe1.SHAPES["cyl_both"], 4, -1.0, 862.7796),
        ("stadium", _probe1.SHAPES["stadium"], 8, -1.0, 804.8242),
        ("cone_fillet", _probe1.SHAPES["cone_fillet"], 4, -1.0, 764.8528),
        ("tube_fillet", _probe1.SHAPES["tube_fillet"], 4, -0.5, 707.2754),
        ("tube_fillet", _probe1.SHAPES["tube_fillet"], 3, -1.0, 1285.3284),
        ("enclosure", _probe2.SHAPES["enclosure"], 8, -0.5, 1596.9152)):
    thickness_case("%s_f%d_%s%g_join_as_arc" % (_name, _face, "out" if _value > 0 else "in",
                                                abs(_value)),
                   _shape(), _face, _value, "pass", _volume, join=2, fix_level=5)
# (tube_fillet f3 at 1 inward was refused until sec 106: the fillets' offsets
# are circles there.)

# Sec 98: a box with its bottom edges filleted and its top edges chamfered,
# a side or a chamfer removed inward. At a top corner of the removed face
# three faces that stay meet, and the offsets of two of them that share only
# that vertex must cut each other: the last attempt, every pair of faces
# intersected, did it for shapes of planes alone. From level 5 it is made for
# the Arc join on any shape of planes, cylinders, cones, spheres and tori.
for _face, _value, _volume in ((1, -0.5, 909.2060), (2, -1.0, 1699.6035), (3, -0.5, 952.3278)):
    thickness_case("filletbox_chamfertop_f%d_in%g" % (_face, abs(_value)),
                   _probe2.SHAPES["box_fillet_bottom_chamfer_top"](), _face, _value, "pass",
                   _volume, fix_level=5)
    own_refusal_case("filletbox_chamfertop_f%d_in%g_refused_level4" % (_face, abs(_value)),
                     _probe2.SHAPES["box_fillet_bottom_chamfer_top"](), [_face], _value, False, 0,
                     fix_level=4)

# Sec 99: a pocket's wall removed inward where it is tangent to a rounded
# corner of the pocket (or to the fillet of its floor) and meets the floor (or
# the next wall) in a concave edge. The tube round the tangent edge and the
# tube round the concave edge between the two faces that stay end at one
# vertex; the corner between them, a piece of sphere, was made outward only.
# From level 5 it is made inward too.
for _name, _shape, _face, _value, _volume in (
        ("pocket_round", _probe2.SHAPES["pocket_round"], 8, -0.5, 1983.5855),
        ("pocket_round", _probe2.SHAPES["pocket_round"], 7, -1.0, 3893.5055),
        ("pocket_fillet", _probe1.SHAPES["pocket_fillet"], 1, -1.0, 3015.8343)):
    thickness_case("%s_f%d_in%g_tube_corner" % (_name, _face, abs(_value)),
                   _shape(), _face, _value, "pass", _volume, fix_level=5)
    own_refusal_case("%s_f%d_in%g_tube_corner_refused_level4" % (_name, _face, abs(_value)),
                     _shape(), [_face], _value, False, 0, fix_level=4)

# Sec 100: a fillet removed that mitres with the fillets beside it (a box's
# or a hexagon's top fillet inward, a pocket's floor fillet outward), and a
# tube's flat end between two fillets outward. The tubes round the removed
# face's tangent edges leave the rim open or pass through each other, at
# every attempt. From level 5 the last attempt builds no tube: the offset of
# the face beside a tangent edge is carried on to the removed face's surface
# and the wall cut off flush there. The volumes are those of the part less
# the kept faces' offsets carried on, built with booleans.
for _name, _shape, _face, _value, _volume in (
        ("box_top4", _probe1.SHAPES["box_top4"], 3, -0.5, 990.3334),
        ("pocket_fillet", _probe1.SHAPES["pocket_fillet"], 3, 0.5, 1707.6374)):
    _tag = "%s_f%d_%s%g_flush_rim" % (_name, _face, "out" if _value > 0 else "in", abs(_value))
    thickness_case(_tag, _shape(), _face, _value, "pass", _volume, fix_level=5)
    own_refusal_case(_tag + "_refused_level4", _shape(), [_face], _value, False, 0, fix_level=4)
# The wall as thick as the offsets of the faces beside the fillet reach
# before they come to it: the part hollow with no way in, two closed shells
# (sec 97).
for _name, _shape, _face, _value, _volume in (
        ("box_top4", _probe1.SHAPES["box_top4"], 3, -1.0, 1898.7699),
        ("hex_top", _probe1.SHAPES["hex_top"], 3, -0.5, 445.8396)):
    _tag = "%s_f%d_in%g_flush_rim_sealed" % (_name, _face, abs(_value))
    _sealed_at_level5_case(_tag, _shape(), _face, _value,
                           (_shape().Volume, _shape().Volume - _volume))
    own_refusal_case(_tag + "_refused_level4", _shape(), [_face], _value, False, 0, fix_level=4)
# The tube's flat end, 2 wide, at 1: its two tubes just touch. Invalid below
# level 5. Level 5 answered without the tubes, 1499.2407 between 1701.6848 at
# 0.999999 and 1702.6550 at 1.0005; refused since sec 120 -- that attempt is
# not made where the tubes cover the removed face, and with the tubes there
# is no sound solid at 1 (sec 112).
own_refusal_case("tube_fillet_f4_out1_tubes_touch_refused", _probe1.SHAPES["tube_fillet"](), [4],
                 1.0, False, 0, 5)
# Just under it the two tubes are apart, by 0.0002 and by 0.00002, and each
# ends on the removed face: the answer with the tubes, as at every level
# before 5. Level 5 took two tubes within a thousandth of the thickness for
# touching, refused them and answered without tubes (1499.0837, 1499.2250);
# within ten times the tolerance now. 1701.4929 is on the line of 1699.7484
# at 0.999 and 1700.7175 at 0.9995.
# (The two rims on the removed face are that far apart: the check for loose
# ends allows it.)
for _value, _volume in ((0.9999, 1701.4929), (0.99999, 1701.6673)):
    thickness_case("tube_fillet_f4_out%s_tubes_apart" % repr(_value),
                   _probe1.SHAPES["tube_fillet"](), 4, _value, "pass", _volume,
                   loose_ok=2.5 * (1.0 - _value), fix_level=5)

# Sec 113: the box with its upright and its top edges rounded, a top fillet
# removed 17 x 0.05 outward -- 0.8500000000000001, the value the scan steps
# to, and not 0.85. The tube round the fillet's straight edge, a cylinder, and
# the one round its end, a B-spline surface, are tangent at the vertex they
# share; the walk of their section ended 9.5e-6 beside it and the curve
# fitted to it lay 5.7e-5 off the tubes there, across the cylinder's end: a
# wire through itself, the result invalid at every level. From fix level 5
# the walked line is fitted anew where one of the two tubes is a cylinder or
# a torus (it was: both).
for _face, _volume in ((15, 1825.6254), (18, 1805.6246)):
    thickness_case("box_round_f%d_out17x0.05_walked_section" % _face,
                   _probe1.SHAPES["box_round"](), _face, 17 * 0.05, "pass", _volume, fix_level=5)

# Sec 114: a box with its top's edges chamfered 1 down and 3 across, the top
# removed outward by more than 1.027: the spheres round the chamfers' lower
# corners rise above the top's plane and were not cut by it; invalid from
# 1.03 to 1.05 (21 x 0.05 is the scan's value). The volumes are those of the
# whole offset cut at the plane, less the part.
for _name, _value, _volume in (("1.03", 1.03, 1883.7287), ("1.04", 1.04, 1902.4221),
                               ("21x0.05", 21 * 0.05, 1921.1213)):
    thickness_case("chamfer_1x3_f8_out%s_sphere_past_the_cap" % _name,
                   _probe3.SHAPES["chamfer_1x3"](), 8, _value, "pass", _volume, fix_level=5)

# Sec 116: the same further out. From 1.054 the chamfers' offsets are wholly
# above the top's plane: the wall ends in the tubes round the chamfers' lower
# edges, cut by the plane, and the chamfers' offsets are gone. Refused before.
# The volumes are those of the whole offset cut at the plane, less the part.
for _name, _value, _volume in (("1.06", 1.06, 1939.8264), ("1.1", 1.1, 2014.7361),
                               ("1.4", 1.4, 2585.1720)):
    thickness_case("chamfer_1x3_f8_out%s_tubes_cut_by_the_cap" % _name,
                   _probe3.SHAPES["chamfer_1x3"](), 8, _value, "pass", _volume, fix_level=5)

# Sec 115: the stadium with its top edge filleted 1.5, a straight fillet
# removed inward by a little more than 1.148, where the tubes round its two
# long edges first cover the whole of it: the walls close over the fillet and
# the part is hollow with no way in. Refused from 1.148 to 1.155, where three
# scraps of the tube round the fillet's end stayed on the hollow's shell; made
# from 1.1555. The results agree with the distance to the faces that stay at
# 2600 random points each.
for _name, _face, _value, _volume in (("f3_in1.15", 3, -1.15, 1052.4618),
                                      ("f10_in23x0.05", 10, -23 * 0.05, 1052.4618),
                                      ("f3_in1.154", 3, -1.154, 1055.5149)):
    _stadium = _probe1.SHAPES["stadium"]()
    _sealed_at_level5_case("stadium_%s_walls_closed_over_the_fillet" % _name, _stadium, _face,
                           _value, (_stadium.Volume, _stadium.Volume - _volume))
# So is the box with all twelve edges filleted 1.5, a side removed 1.25
# inward (refused from 1.25 to 1.3 before), and the box with its four top
# edges filleted, a top fillet removed 1.5 inward: that one was made, with a
# scrap of a tube left in the hollow (2761.2478; a point 1.531 from the faces
# that stay read as wall).
for _name, _set, _shape, _face, _value, _volume in (
        ("box_all12_f10_in1.25", _probe1, "box_all12", 10, -1.25, 2220.0542),
        ("box_top1_f3_in1.5", _probe1, "box_top1", 3, -1.5, 2760.1575)):
    _solid = _set.SHAPES[_shape]()
    _sealed_at_level5_case("%s_walls_closed_no_scrap" % _name, _solid, _face, _value,
                           (_solid.Volume, _solid.Volume - _volume))

# Sec 117: the box with all twelve edges filleted 2, a corner removed 1.35.
# The tubes round the corner's three edges cover it whole, and the answer is
# the part hollow with no way in -- but the skin had a pit in the corner at
# four of the eight corners inward (0.1523 short of the part) and at seven
# outward (0.0153 over). The skin is the part's own shell now.
for _name, _face, _value, _volume in (("f10_in1.35", 10, -27 * 0.05, 2375.4048),
                                      ("f26_in1.35", 26, -27 * 0.05, 2375.4048),
                                      ("f6_out1.35", 6, 27 * 0.05, 3014.0137)):
    _solid = _probe1.SHAPES["box_all12"]()
    _sealed_at_level5_case("box_all12_%s_skin_is_the_part" % _name, _solid, _face, _value,
                           (_solid.Volume, _solid.Volume - _volume if _value < 0
                            else _solid.Volume + _volume))

# Sec 118: the same box, a corner removed, where the walls close over it: a
# skin and a hollow that share no edge. The quilt oriented each by the faces
# it met first, and the hollow faced in or out by their order -- a thickness
# 1e-9 away went the other way: the hollow counted as material, 9233.8 for
# 2375.4, invalid and refused. The largest shell is the outside now, the
# others turned the other way. Refused before; the volumes lie on the line of
# the values beside them.
for _name, _face, _value, _volume in (("f12_in1.35", 12, -27 * 0.05, 2375.4048),
                                      ("f10_out1.3", 10, 26 * 0.05, 2890.1453),
                                      ("f10_out1.4+1e-9", 10, 1.400000001, 3138.8433),
                                      ("f12_out1.4", 12, 28 * 0.05, 3138.8433),
                                      ("f10_out1.45", 10, 29 * 0.05, 3264.6377),
                                      ("f12_out1.45", 12, 29 * 0.05, 3264.6377)):
    _solid = _probe1.SHAPES["box_all12"]()
    _sealed_at_level5_case("box_all12_%s_hollow_faces_in" % _name, _solid, _face, _value,
                           (_solid.Volume, _solid.Volume - _volume if _value < 0
                            else _solid.Volume + _volume))

# Sec 119: the stadium of sec 85, a fillet of its top removed, where the
# walls close over it. Pieces of the removed fillet and scraps of the tubes
# hang on the hollow by edges of three faces, and unwinding them took the
# hollow along or left them on: refused. After such a refusal the hollow is
# taken out of the glued offset faces by itself -- the removed face's pieces
# dropped, every face with a free edge peeled off -- and the solid is the
# part's skin and that hollow. Refused before, but face 7 at +1.4; an end
# fillet (7, 9) has the volume of the other end, a side fillet (3, 10) that
# of the other side.
for _name, _face, _value, _volume in (("f7_out1.25", 7, 25 * 0.05, 1551.0504),
                                      ("f7_out1.4", 7, 28 * 0.05, 1769.9430),
                                      ("f7_in1.2", 7, -24 * 0.05, 1090.5130),
                                      ("f7_in1.35", 7, -27 * 0.05, 1199.4659),
                                      ("f9_out1.3", 9, 26 * 0.05, 1623.2871),
                                      ("f9_out1.45", 9, 29 * 0.05, 1844.3780),
                                      ("f9_in1.25", 9, -25 * 0.05, 1127.5126),
                                      ("f3_out1.2", 3, 24 * 0.05, 1474.3689),
                                      ("f3_out1.4", 3, 28 * 0.05, 1765.4923),
                                      ("f10_out1.5", 10, 30 * 0.05, 1915.4047),
                                      # where the tubes only just cover the fillet
                                      ("f9_in1.15", 9, -23 * 0.05, 1052.8101),
                                      ("f7_out1.15", 7, 23 * 0.05, 1408.7000),
                                      ("f3_out1.15", 3, 23 * 0.05, 1403.3185),
                                      ("f10_out1.15", 10, 23 * 0.05, 1403.3185)):
    _solid = _probe1.SHAPES["stadium"]()
    _sealed_at_level5_case("stadium_%s_hollow_alone" % _name, _solid, _face, _value,
                           (_solid.Volume, _solid.Volume - _volume if _value < 0
                            else _solid.Volume + _volume))

# Sec 120: a box with its uprights filleted 5 and its bottom edges 2, a bottom
# corner fillet removed inward where the walls close over it. The attempt
# without the tubes round the tangent edges (sec 100) answered at some
# corners and not at others, with a hollow short of the one the tubes bound:
# 6051.1771 at three corners for 6051.0797 at the fourth, 0.0975 counted as
# wall that is farther than the thickness from every face that stays. That
# attempt is not made where the tubes cover the removed face, or all but:
# the four corners agree, and just short of covered (1.52, 1.53) the two
# answers that were of that kind are refused.
for _face in (6, 9, 16, 17):
    _solid = _probe2.SHAPES["enclosure"]()
    _sealed_at_level5_case("enclosure_f%d_in1.6_hollow_of_the_tubes" % _face, _solid, _face, -1.6,
                           (_solid.Volume, _solid.Volume - 6051.0797), 6051.0797)
for _face, _value, _volume in ((9, -1.55, 5882.1734), (6, -1.7, 6385.0502)):
    _solid = _probe2.SHAPES["enclosure"]()
    _sealed_at_level5_case("enclosure_f%d_in%g_hollow_of_the_tubes" % (_face, abs(_value)), _solid,
                           _face, _value, (_solid.Volume, _solid.Volume - _volume), _volume)
for _face, _value in ((16, -1.52), (6, -1.53)):
    own_refusal_case("enclosure_f%d_in%g_not_without_tubes_refused" % (_face, abs(_value)),
                     _probe2.SHAPES["enclosure"](), [_face], _value, False, 0, 5)

# Sec 101: a plate with a slot, the rounded end of the slot removed. The end
# is half a cylinder, and the one that lies across the cylinder's seam runs
# from -pi/2 to pi/2 once the two halves the seam cut are one face again. The
# tubes round its two tangent edges have their edges on the removed face
# beyond its ends, and the pcurves of those, projected, came in the
# cylinder's own period from 0 on: the one beyond -pi/2 a period off. The
# rim's wires were taken wrong and the thickness refused, where the slot's
# other end, from pi/2 to 3pi/2, was made. From level 5 the pcurve is moved
# into the removed face's period. The volumes are the other end's.
for _value, _volume in ((0.5, 1228.5358), (-0.5, 1078.2841), (1.0, 2595.8041),
                        (-1.0, 1994.1625)):
    _tag = "plate_slot_seam_end_%s%g" % ("out" if _value > 0 else "in", abs(_value))
    thickness_case(_tag, _probe2.SHAPES["plate_slot"](), 10, _value, "pass", _volume, fix_level=5)
    thickness_case(_tag + "_other_end", _probe2.SHAPES["plate_slot"](), 9, _value, "pass", _volume)
    own_refusal_case(_tag + "_refused_level4", _probe2.SHAPES["plate_slot"](), [10], _value,
                     False, 0, fix_level=4)

# Sec 102: a fillet removed that mitres with the fillets beside it, where the
# next fillet's offset passes over the removed face (a box's or a hexagon's
# top fillet outward, a pocket's floor fillet inward). The mitre fades out at
# the vertex where both fillets run into the top: along the removed face's
# tangent edge the rim is the tube round it, along the mitre it is the next
# fillet's offset carried on to the removed face's surface, and the two only
# touched in a point -- refused. From level 5 two flat faces close the rim
# there: the tube's end, and the next fillet's wall cut in the plane through
# the removed face's tangent line. At the mitre's other end, where the two
# fillets are not square to each other (the hexagon), the corner sphere ends
# on the removed face's other tangent line and a flat face goes on from
# there. The volumes are those of the wall built with booleans
# (probe/mitre_exact.py), each the same solid as the kernel's.
for _name, _shape, _face, _value, _volume in (
        ("box_top4", _probe1.SHAPES["box_top4"], 3, 0.5, 1062.0422),
        ("box_top4", _probe1.SHAPES["box_top4"], 10, 1.0, 2230.9308),
        ("hex_top", _probe1.SHAPES["hex_top"], 3, 0.5, 499.2644),
        ("hex_top", _probe1.SHAPES["hex_top"], 3, 1.0, 1062.8165),
        ("pocket_fillet", _probe1.SHAPES["pocket_fillet"], 3, -0.5, 1572.9441),
        ("filletbox_chamfertop", _probe2.SHAPES["box_fillet_bottom_chamfer_top"], 8, 0.5,
         1015.2484)):
    _tag = "%s_f%d_%s%g_mitre_fade" % (_name, _face, "out" if _value > 0 else "in", abs(_value))
    thickness_case(_tag, _shape(), _face, _value, "pass", _volume, fix_level=5)
    own_refusal_case(_tag + "_refused_level4", _shape(), [_face], _value, False, 0, fix_level=4)

# Sec 103: the hexagon's top fillet removed inward at 0.8 and more, the
# sealed answer of sec 100. The next fillet's offset is a cylinder of radius
# 0.7 or less, and the removed fillet's surface cuts it in two pieces parted
# at the cylinder's seam. Of the two, the piece to rebuild the offset face's
# edge with was chosen by the distances between ends alone, and from 0.8 on
# that was the short piece on the far side of the seam, sharing nothing of
# the edge's span round the cylinder: a vertex of the edge had no parameter
# on it and the thickness was refused. From level 5 a piece that shares none
# of the edge's span round a periodic surface gives way to the one sharing
# most. The volumes are those of the part less the inset prism with its top
# edges filleted, built with booleans.
for _face, _value, _volume in ((3, -1.0, 833.3323), (12, -1.0, 833.3323),
                               (3, -1.25, 1004.9703)):
    _tag = "hex_top_f%d_in%g_seam_piece_sealed" % (_face, abs(_value))
    _hex = _probe1.SHAPES["hex_top"]()
    _sealed_at_level5_case(_tag, _hex, _face, _value, (_hex.Volume, _hex.Volume - _volume))
    own_refusal_case(_tag + "_refused_level4", _hex, [_face], _value, False, 0, fix_level=4)

# Sec 104: the tube's top fillet (radius 1, a quarter) removed outward at 0.8
# and more. The tubes round its two tangent edges are wider than the fillet
# is across and cut each other before they come to it: nothing of the rim
# ends on the removed face, the offset is one closed shell round the part,
# and the thick solid is the sealed one -- which was only put together
# inward (sec 94), so that outward the part's skin stayed open where the
# fillet was and the result was refused. From level 5 outward too. And the
# flat top between the fillets, 2 wide, removed outward past 1: the same
# answer, where sec 100's flush one came before (1577.9361 at 1.05). The
# volumes are those of the wall built with booleans, the same solids.
for _name, _face, _value, _volume in (("outer", 2, 0.8, 1316.3208), ("inner", 6, 0.8, 1331.6908),
                                      ("top", 4, 1.05, 1798.1287), ("top", 4, 1.5, 2691.2589)):
    _tube = _probe1.SHAPES["tube_fillet"]()
    _tag = "tube_fillet_%s_out%g_sealed" % (_name, _value)
    _sealed_at_level5_case(_tag, _tube, _face, _value, (_tube.Volume, _tube.Volume + _volume))
    own_refusal_case(_tag + "_refused_level4", _tube, [_face], _value, False, 0, fix_level=4)

# Sec 105: a face of the tube beside a fillet (radius 1) removed inward by
# more than the fillet's radius. The fillet's offset is turned inside out
# and not kept, and the tube round the removed face's tangent edge starts
# at that offset's edge. (1) The offset surface of a torus past the centre of
# its tube was evaluated at the wrong place -- Geom_OffsetSurface took the
# torus of the opposite minor radius with its X axis reversed for it, which
# gives the point of (u, v) mirrored and at v + pi -- so the tube was built
# from an edge 0.1 off and everything was refused. (2) With the top removed
# the two tubes pass through each other, and each has to be cut by the wall
# beyond its fillet too: no edge joins them. From level 5 the tube meets the
# offsets of the faces beyond a face with no offset, every band of a face
# cut by two closed edges is made, and the rim between two closed edges is a
# ring. The volumes are those of the part less the cavity revolved from its
# profile (probe/tube_exact.py), the same solids by random points.
def _offset_surface_past_centre():
    """The point of an offset surface is the basis surface's, moved along its normal."""
    bad = []
    for _name, _surface in (("cylinder", Part.Cylinder()), ("sphere", Part.Sphere()),
                            ("torus", Part.Toroid())):
        if _name == "torus":
            _surface.MajorRadius = 9
            _surface.MinorRadius = 1
        else:
            _surface.Radius = 1
        for _offset in (-0.5, -1.05):
            _off = Part.OffsetSurface(_surface, _offset)
            for _u, _v in ((0.3, 0.4), (1.2, 1.0)):
                _want = _surface.value(_u, _v) + _surface.normal(_u, _v) * _offset
                _gap = (_off.value(_u, _v) - _want).Length
                if _gap > 1e-9:
                    bad.append("%s %g (%g, %g): %.4f off" % (_name, _offset, _u, _v, _gap))
    report("offset_surface_past_centre", not bad, False,
           "; ".join(bad[:3]) if bad else "cylinder, sphere and torus, 0.5 and 1.05 inward of 1")


_offset_surface_past_centre()
for _name, _face, _value, _volume in (("outer_wall", 1, -1.05, 875.6851),
                                      ("outer_wall", 1, -1.5, 1215.2986),
                                      ("inner_wall", 5, -1.05, 1052.4201),
                                      ("inner_wall", 5, -1.5, 1408.7679)):
    _tube = _probe1.SHAPES["tube_fillet"]()
    _tag = "tube_fillet_%s_in%g_past_fillet" % (_name, abs(_value))
    thickness_case(_tag, _tube, _face, _value, "pass", _volume, fix_level=5)
    own_refusal_case(_tag + "_refused_level4", _tube, [_face], _value, False, 0, fix_level=4)
for _value, _volume in ((-1.05, 1426.0916), (-1.5, 1928.1325)):
    _tube = _probe1.SHAPES["tube_fillet"]()
    _tag = "tube_fillet_top_in%g_sealed" % abs(_value)
    _sealed_at_level5_case(_tag, _tube, 4, _value, (_tube.Volume, _tube.Volume - _volume))
    own_refusal_case(_tag + "_refused_level4", _tube, [4], _value, False, 0, fix_level=4)

# Sec 106: a fillet offset inward by exactly its radius. Its offset is no
# surface but a circle and it has no offset face; the faces either side of
# it meet on that circle, and each made the circle's edge for itself, the
# two never joined: every face of the tube with its top edges filleted at
# 1, removed 1 inward, was refused, and so the boss and the cone with
# fillets of 1.5 at 1.5. From fix level 5 the two share the edge made first
# (MakeOffsetFaces). The tube's volumes are those of the part less the
# cavity made by booleans (probe/tube_exact.py for the walls; the bottom and
# the fillets: the ring between radius 7 and 9 up to 11), the same solids
# by 20000 random points; the cone's and the boss' read right by 4000 points
# of the probe. A fillet removed, the cavity does not reach it: a void.
# The top is refused still, and rightly: the tubes round its two edges, 2
# apart, touch along a circle on the top itself.
for _name, _face, _volume in (("outer_wall", 1, 836.2104), ("inner_wall", 5, 1009.1555),
                              ("bottom", 3, 1285.3284)):
    _tube = _probe1.SHAPES["tube_fillet"]()
    _tag = "tube_fillet_%s_in1_at_fillet_radius" % _name
    thickness_case(_tag, _tube, _face, -1.0, "pass", _volume, fix_level=5)
    own_refusal_case(_tag + "_refused_level4", _tube, [_face], -1.0, False, 0, fix_level=4)
for _name, _face in (("outer_fillet", 2), ("inner_fillet", 6)):
    _tube = _probe1.SHAPES["tube_fillet"]()
    _tag = "tube_fillet_%s_in1_sealed" % _name
    _sealed_at_level5_case(_tag, _tube, _face, -1.0, (_tube.Volume, _tube.Volume - 1385.8594))
    own_refusal_case(_tag + "_refused_level4", _tube, [_face], -1.0, False, 0, fix_level=4)
own_refusal_case("tube_fillet_top_in1_rims_touch_refused", _probe1.SHAPES["tube_fillet"](), [4],
                 -1.0, False, 0, fix_level=5)
for _shape, _face, _volume in (("cone_fillet", 3, 826.8299), ("cone_fillet", 4, 1066.1623),
                               ("boss_fillet_both", 4, 3315.6521),
                               ("boss_fillet_both", 10, 2274.6817)):
    _part = _probe1.SHAPES[_shape]()
    _tag = "%s_f%d_in1.5_at_fillet_radius" % (_shape, _face)
    thickness_case(_tag, _part, _face, -1.5, "pass", _volume, fix_level=5)
    own_refusal_case(_tag + "_refused_level4", _part, [_face], -1.5, False, 0, fix_level=4)

# A flat side of a box with its uprights filleted, as B-splines, removed
# outward: invalid with the right volume, the side's edge with the top cut
# in three on the rim and whole on the top -- which is offset through a
# plane (IsPlanar) and has its rebuilt image under that.
_nurbs_filletbox = Part.makeBox(10, 8, 6)
_nurbs_filletbox = _nurbs_filletbox.makeFillet(
    1.5, [_nurbs_filletbox.Edges[i] for i in (0, 2, 4, 6)]).toNurbs()
thickness_case("nurbs_filletbox_side_out", _nurbs_filletbox, 1, 0.5, "pass", 182.3593)
thickness_case("nurbs_filletbox_top_out", _nurbs_filletbox, 6, 0.5, "pass", 175.5739)
filletbox25 = Part.makeBox(10, 8, 6)
filletbox25 = filletbox25.makeFillet(2.5, [filletbox25.Edges[i] for i in (0, 2, 4, 6)])
thickness_case("filletbox25_fillet_join_in",  filletbox25, 3, -1.0, "pass", 258.4221, False, 2)
thickness_case("filletbox25_fillet_join_out", filletbox25, 3, +1.0, "pass", 407.4611, False, 2)

nocrash_case("pocket_inter_join_no_crash",
             Part.makeBox(10, 10, 6).cut(Part.makeBox(6, 6, 3, App.Vector(2, 2, 3))),
             7, -1.0, True, 2)

# A face closed at a pole. A dome -- half a sphere, its flat face removed --
# leaves one spherical face, bounded by the seam, the pole's degenerated edge
# and the equator. The loop keeps degenerated edges out of its vertex map, so
# the seam wire (closed edge, seam, closed edge) found no closed edge at the
# pole and was never built: the offset sphere came back with the equator as
# its only wire, a face of no area, the result invalid (216.5455 outward and
# 231.5055 inward by 0.5; upstream is right). The band is now closed by the
# pole's edge. The rim is closed in the removed face's plane, so each volume
# is a difference of sphere caps, pi h^2 (3R - h) / 3; the cone's skin has
# the apex rounded by a ball of the thickness (models/Thickness.md, "Sec
# 16").
dome = Part.makeSphere(5, App.Vector(), App.Vector(0, 0, 1), 0, 90, 360)
thickness_case("dome_flat_out",       dome, 2, +0.5, "pass", 86.6556)
thickness_case("dome_flat_in",        dome, 2, -0.5, "pass", 70.9476)
thickness_case("dome_flat_join_out",  dome, 2, +0.5, "pass", 86.6556, False, 2)
thickness_case("dome_flat_inter_in",  dome, 2, -0.5, "pass", 70.9476, True)
thickness_case("bowl_flat_out",
               Part.makeSphere(5, App.Vector(), App.Vector(0, 0, 1), -90, 0, 360),
               2, +0.5, "pass", 86.6556)
thickness_case("cap_flat_in",
               Part.makeSphere(5, App.Vector(), App.Vector(0, 0, 1), 30, 90, 360),
               2, -0.5, "pass", 33.6412)
thickness_case("segment_flat_out",
               Part.makeSphere(5, App.Vector(), App.Vector(0, 0, 1), -90, 30, 360),
               2, +0.5, "pass", 127.8890)
thickness_case("cone_base_out", Part.makeCone(0, 4, 6), 2, +0.5, "pass", 52.4095)
thickness_case("cone_up_base_out", Part.makeCone(4, 0, 6), 2, +0.5, "pass", 52.4095)

# The cone with its apex, the other ways. The offset cone is trimmed again at
# its own apex, and the edge re-trimmed there kept an infinite range on its
# 3d line: inward with the Arc join an intersection on it got a parameter of
# 2e100 and threw; with the Intersection join, apex down, the face's bounds
# were infinite, the enlarged cone kept the wrong side of its apex, never met
# the base's plane, and the cone came back unhollowed, 100.5310 (upstream the
# same in all of them). Inward the skin is the cone less the same cone with
# its apex 0.5 / sin a higher: 38.8428; outward and sharp, 52.4563.
for name, cone in (("cone", Part.makeCone(0, 4, 6)), ("cone_up", Part.makeCone(4, 0, 6))):
    thickness_case(name + "_base_in",       cone, 2, -0.5, "pass", 38.8428)
    thickness_case(name + "_base_join_in",  cone, 2, -0.5, "pass", 38.8428, False, 2)
    thickness_case(name + "_base_join_out", cone, 2, +0.5, "pass", 52.4563, False, 2)

# Half a dome: a quarter ball, its sphere bounded by two meridians meeting at
# the pole, its flat side in two coplanar faces (Face3, Face4) and its bottom
# Face2. Bottom removed, outward: the pole is a vertex on a free border with a
# tube on each meridian, two images, and rebinding the first threw
# (BRepAlgo_Image::Bind). A side removed: the other side is its tangent
# neighbour, closed by a tube round the axis whose edge on the removed face
# crosses the face's own outline -- a crossing inside both edges, which got
# no vertex; the tube kept the edge whole where the rim took its pieces; and
# the pole's edge was dropped where the wire reached the pole on a vertex of
# its own. Inward, the offset sphere came with two more wires than it has.
# Hand values, models/Thickness.md "Sec 17".
halfdome = Part.makeSphere(5, App.Vector(), App.Vector(0, 0, 1), 0, 90, 180)
thickness_case("halfdome_bottom_out",      halfdome, 2, +0.5, "pass", 66.1779)
thickness_case("halfdome_bottom_in",       halfdome, 2, -0.5, "pass", 51.3127)
thickness_case("halfdome_bottom_join_in",  halfdome, 2, -0.5, "pass", 51.3127, False, 2)
thickness_case("halfdome_side_out",        halfdome, 3, +0.5, "pass", 79.7628)
thickness_case("halfdome_side_in",         halfdome, 3, -0.5, "pass", 58.8944)
thickness_case("halfdome_other_side_out",  halfdome, 4, +0.5, "pass", 79.7628)
# The mirror image inward: the removed side's meridian is stretched over the
# pole and down the far side, and the piece past the pole closed a wire round
# what the neighbour's offset cut away. Its area told nothing (its pcurve
# runs past the pole, out of the sphere's parameters): right for one side,
# kept for the other. A piece beyond a stretched edge's own ends is outside.
thickness_case("halfdome_other_side_in",   halfdome, 4, -0.5, "pass", 58.8944)
# A side inward with the Intersection join: the closing wall ends on the
# sphere at the pole, where its end edge -- a line -- has no pcurve to be
# called convex by, and the wall was never cut by the sphere; and of the two
# half circles the removed side's plane cuts the enlarged sphere in, the one
# beyond the pole was kept. As the Arc join's 58.8944, with the square column
# beside the axis, 0.9954, where that has the quarter tube, 0.7827: 59.1071.
thickness_case("halfdome_side_join_in",       halfdome, 3, -0.5, "pass", 59.1071, False, 2)
thickness_case("halfdome_other_side_join_in", halfdome, 4, -0.5, "pass", 59.1071, False, 2)
thickness_case("halfdome_side_inter_join_in", halfdome, 3, -0.5, "pass", 59.1071, True, 2)
# The Intersection join outward: the flat neighbours' offsets cut the offset
# sphere behind its pole, and the sphere face, grown past the meridians that
# bound it, has to run round the pole -- a whole turn of U with a seam, where
# U grows by a tenth of what is left of the turn. The face is put on the same
# sphere with its axis turned, where the region is a plain patch
# (BRepOffset_Tool::EnLargeFace). The sharp skin: the ball of 5.5 above the
# bottom's plane and beside the side's plane a thickness out, less the
# quarter ball, 67.0206; a side removed, the bottom's plane a thickness down
# and the neighbour's a thickness out as far as the wall, 81.7345.
thickness_case("halfdome_bottom_join_out",       halfdome, 2, +0.5, "pass", 67.0206, False, 2)
thickness_case("halfdome_bottom_inter_join_out", halfdome, 2, +0.5, "pass", 67.0206, True, 2)
thickness_case("halfdome_side_join_out",         halfdome, 3, +0.5, "pass", 81.7345, False, 2)
thickness_case("halfdome_other_side_join_out",   halfdome, 4, +0.5, "pass", 81.7345, False, 2)
# The face reaching both poles, a quarter turn of it: the same quarter ball
# lying on its side, each flat side one face.
lune = Part.makeSphere(5, App.Vector(), App.Vector(0, 0, 1), -90, 90, 90)
thickness_case("lune_side_join_out", lune, 2, +0.5, "pass", 67.0206, False, 2)
thickness_case("lune_side_join_in",  lune, 3, -0.5, "pass", 51.3127, False, 2)
# An eighth of a ball, and a third of a dome (its sides not coplanar).
eighth = Part.makeSphere(5, App.Vector(), App.Vector(0, 0, 1), 0, 90, 90)
thickness_case("eighth_ball_bottom_join_out", eighth, 2, +0.5, "pass", 46.7279, False, 2)
thickness_case("eighth_ball_side_join_out",   eighth, 3, +0.5, "pass", 46.7279, False, 2)
dome120 = Part.makeSphere(5, App.Vector(), App.Vector(0, 0, 1), 0, 90, 120)
thickness_case("dome120_bottom_join_out", dome120, 2, +0.5, "pass", 53.3701, False, 2)
thickness_case("dome120_side_join_out",   dome120, 3, +0.5, "pass", 57.4660, False, 2)
thickness_case("dome120_side_join_in",    dome120, 3, -0.5, "pass", 41.2951, False, 2)

# Sec 19. Three quarters of a dome: more than half a turn, and the edge
# at its axis concave. The bottom removed outward came back the input,
# 196.3495; a side removed was refused, or invalid with the Arc join inward
# (the wall runs on past the pole to the other side's offset). Sharp: the
# ball of 5.5 beside the kept planes a thickness out, less the dome; inward
# the dome less the ball of 4.5 a thickness in from the kept faces. At a
# thickness of 1 the side removed outward was a valid solid on the wrong
# side of the kept one, 89.196.
dome270 = Part.makeSphere(5, App.Vector(), App.Vector(0, 0, 1), 0, 90, 270)
thickness_case("dome270_bottom_join_out",       dome270, 2, +0.5, "pass", 87.3133, False, 2)
thickness_case("dome270_bottom_inter_join_out", dome270, 2, +0.5, "pass", 87.3133, True, 2)
thickness_case("dome270_side_join_out",         dome270, 3, +0.5, "pass", 113.7486, False, 2)
thickness_case("dome270_other_side_join_out",   dome270, 4, +0.5, "pass", 113.7486, False, 2)
thickness_case("dome270_side_join_in",          dome270, 3, -0.5, "pass", 83.7681, False, 2)
thickness_case("dome270_other_side_join_in",    dome270, 4, -0.5, "pass", 83.7681, False, 2)
thickness_case("dome270_side_in",               dome270, 3, -0.5, "pass", 83.7681)
thickness_case("dome270_other_side_in",         dome270, 4, -0.5, "pass", 83.7681)
thickness_case("dome270_side_join_out_thick",   dome270, 3, +1.0, "pass", 260.9367, False, 2)
# The Arc join: three tubes meet at the pole of an eighth of a ball or a
# third of a dome, the bottom removed outward, and the piece of sphere
# between them was never built; a third of a dome, a side removed inward,
# had the other side's offset extended into three quarters of a disc.
thickness_case("eighth_ball_bottom_out", eighth,  2, +0.5, "pass", 45.5612)
thickness_case("dome120_bottom_out",     dome120, 2, +0.5, "pass", 52.4334)
thickness_case("dome120_side_in",        dome120, 3, -0.5, "pass", 41.2951)
thickness_case("dome120_other_side_in",  dome120, 4, -0.5, "pass", 41.2951)
# The sphere itself removed: the wall lies on the ball of 5, between the
# outline and the kept planes' offsets, past the pole. Outward every shape
# was refused or threw; inward two threw with the Arc join.
thickness_case("eighth_ball_sphere_out",      eighth,   1, +0.5, "pass", 32.3576)
thickness_case("eighth_ball_sphere_join_out", eighth,   1, +0.5, "pass", 33.2167, False, 2)
thickness_case("eighth_ball_sphere_in",       eighth,   1, -0.5, "pass", 25.7418)
thickness_case("dome120_sphere_out",          dome120,  1, +0.5, "pass", 35.2709)
thickness_case("dome120_sphere_join_out",     dome120,  1, +0.5, "pass", 35.8993, False, 2)
thickness_case("halfdome_sphere_out",         halfdome, 1, +0.5, "pass", 41.0976)
thickness_case("halfdome_sphere_join_out",    halfdome, 1, +0.5, "pass", 41.6307, False, 2)
thickness_case("halfdome_sphere_in",          halfdome, 1, -0.5, "pass", 36.6474)
thickness_case("lune_sphere_out",             lune,     1, +0.5, "pass", 41.0976)
thickness_case("lune_sphere_join_out",        lune,     1, +0.5, "pass", 41.6307, False, 2)
thickness_case("lune_sphere_in",              lune,     1, -0.5, "pass", 36.6474)
thickness_case("dome270_sphere_out",          dome270,  1, +0.5, "pass", 49.5532)
thickness_case("dome270_sphere_join_out",     dome270,  1, +0.5, "pass", 50.0446, False, 2)
thickness_case("dome270_sphere_in",           dome270,  1, -0.5, "pass", 47.3132)
thickness_case("dome270_sphere_join_in",      dome270,  1, -0.5, "pass", 47.5529, False, 2)
thickness_case("dome270_sphere_out_thick",      dome270, 1, +1.0, "pass", 99.0413)
thickness_case("dome270_sphere_join_out_thick", dome270, 1, +1.0, "pass", 100.7985, False, 2)
# Half a ball cut through both its poles. Its sphere's outline is a whole
# great circle and no axis clears it; grown past that circle it holds its
# poles inside. It is cut in two first (MakeThickSolidOfSplit): along its
# equator where it stays, along a meridian where it is removed. 113.0909 and
# 89.0272 for a flat half removed with the Intersection join, the wall a
# thickness past the axis; 39.1390 for the sphere removed, a slab of the
# ball half a unit thick.
halfball = Part.makeSphere(5, App.Vector(), App.Vector(0, 0, 1), -90, 90, 180)
thickness_case("halfball_flat_join_out",   halfball, 2, +0.5, "pass", 113.0909, False, 2)
thickness_case("halfball_flat_join_in",    halfball, 2, -0.5, "pass", 89.0272, False, 2)
thickness_case("halfball_flat2_join_out",  halfball, 3, +0.5, "pass", 113.0909, False, 2)
thickness_case("halfball_flat2_join_in",   halfball, 3, -0.5, "pass", 89.0272, False, 2)
thickness_case("halfball_sphere_out",      halfball, 1, +0.5, "pass", 39.1390)
thickness_case("halfball_sphere_join_out", halfball, 1, +0.5, "pass", 39.1390, False, 2)
thickness_case("halfball_sphere_in",       halfball, 1, -0.5, "pass", 39.1390)
thickness_case("halfball_sphere_join_in",  halfball, 1, -0.5, "pass", 39.1390, False, 2)
thickness_case("halfball_flat_out",        halfball, 2, +0.5, "pass", 111.6001)
thickness_case("halfball_flat_in",         halfball, 2, -0.5, "pass", 88.5482)
# The same, placed.
thickness_case("placed_halfball_flat_join_out", placed(halfball), 2, +0.5, "pass", 113.0909, False, 2)
thickness_case("placed_halfball_sphere_out",    placed(halfball), 1, +0.5, "pass", 39.1390)

# Half a ball that comes with its sphere in two faces already -- a fuse not
# refined. In two lunes, both removed: the edge between them is stretched
# past the poles for the wall, where a twin's pcurve, interpolated between
# the edge's ends, was no curve (invalid), and inward the section of the two
# lunes' offsets has a block without an edge (a segmentation fault). In two
# domes, a flat half removed with the Intersection join: the equator between
# them is stretched most of a turn, far past what its pcurve on a turned
# sphere was prolonged to -- valid, 0.23 off under a tolerance to match, and
# 90.2265 for 89.0272.
luneball = Part.makeSphere(5, App.Vector(), App.Vector(0, 0, 1), -90, 90, 180).generalFuse(
    [Part.Arc(App.Vector(0, 0, -5), App.Vector(0, 5, 0), App.Vector(0, 0, 5)).toShape()])[0].Solids[0]
pieces_case("luneball_spheres_out",      luneball, [1, 2], +0.5, [39.1390])
pieces_case("luneball_spheres_join_out", luneball, [1, 2], +0.5, [39.1390], False, 2)
pieces_case("luneball_spheres_in",       luneball, [1, 2], -0.5, [39.1390])
pieces_case("luneball_spheres_join_in",  luneball, [1, 2], -0.5, [39.1390], False, 2)
eqball = Part.makeSphere(5, App.Vector(), App.Vector(0, 0, 1), -90, 90, 180).generalFuse(
    [Part.ArcOfCircle(Part.Circle(App.Vector(), App.Vector(0, 0, 1), 5), 0, math.pi).toShape()])[0].Solids[0]
thickness_case("eqball_flat_join_out", eqball, 3, +0.5, "pass", 113.0909, False, 2)
thickness_case("eqball_flat_join_in",  eqball, 3, -0.5, "pass", 89.0272, False, 2)
thickness_case("eqball_flat_out",      eqball, 3, +0.5, "pass", 111.6001)
thickness_case("eqball_flat_in",       eqball, 3, -0.5, "pass", 88.5482)

# A box fused of two and not refined: every face across the joint is in two
# coplanar pieces. One piece of the top removed: its neighbour is tangent to
# it, closed by a tube with the Arc join (417.3038 outward: the rounded skin
# 455.5869 less the slab, three quarter tubes and two ball eighths over the
# removed half, plus the tube and two eighths at the joint; 274.7124 inward:
# 480 - 192 - 6 (3 - pi / 4)).
splitbox = Part.makeBox(4, 8, 6).fuse(Part.makeBox(6, 8, 6, App.Vector(4, 0, 0)))
split_top = [i + 1 for i, f in enumerate(splitbox.Faces)
             if abs(f.BoundBox.ZMin - 6) < 1e-9 and f.BoundBox.XMax < 4.5][0]
thickness_case("splitbox_top_piece_out", splitbox, split_top, +1.0, "pass", 417.3038)
thickness_case("splitbox_top_piece_in",  splitbox, split_top, -1.0, "pass", 274.7124)
# The Intersection join closes the gap with a wall a thickness into the
# removed piece: the sharp skin, 480 either way, less the slab over the
# removed piece short of the wall, 4 x 10 x 1 (440), or less the cavity 192
# and the shaft up to the wall, 2 x 6 x 1 (276). Three faults, models/
# Thickness.md "Sec 18": the wall and the face at the joint's end were
# intersected twice (their section two edges, the wall never built); coplanar
# pieces meeting at a vertex were intersected with each other's neighbours
# (two edges on one line, no piece of a split face built -- an end face
# removed failed too, and upstream gives the box back); and the side beside
# the removed piece had no edge to the other piece of the top, between the
# wall and the joint.
thickness_case("splitbox_top_piece_join_out", splitbox, split_top, +1.0, "pass", 440.0, False, 2)
thickness_case("splitbox_top_piece_join_in",  splitbox, split_top, -1.0, "pass", 276.0, False, 2)
thickness_case("splitbox_top_piece_inter_join_out", splitbox, split_top, +1.0, "pass", 440.0, True, 2)
thickness_case("splitbox_top_piece_inter_join_in",  splitbox, split_top, -1.0, "pass", 276.0, True, 2)
# An end face: no removed face beside a coplanar one, the joint alone.
split_end = [i + 1 for i, f in enumerate(splitbox.Faces) if f.BoundBox.XMax < 1e-9][0]
thickness_case("splitbox_end_join_out", splitbox, split_end, +1.0, "pass", 400.0, False, 2)
thickness_case("splitbox_end_join_in",  splitbox, split_end, -1.0, "pass", 264.0, False, 2)
# A piece of a side, and the larger piece of the top: 480 - 4 x 8 x 1 and
# 480 - 192 - 2 x 4 x 1; 480 - 6 x 10 x 1 and 480 - 192 - 4 x 6 x 1.
split_side = [i + 1 for i, f in enumerate(splitbox.Faces)
              if f.BoundBox.YMax < 1e-9 and f.BoundBox.XMax < 4.5][0]
split_top_2 = [i + 1 for i, f in enumerate(splitbox.Faces)
               if abs(f.BoundBox.ZMin - 6) < 1e-9 and f.BoundBox.XMin > 3.5][0]
thickness_case("splitbox_side_piece_join_out", splitbox, split_side, +1.0, "pass", 448.0, False, 2)
thickness_case("splitbox_side_piece_join_in",  splitbox, split_side, -1.0, "pass", 280.0, False, 2)
thickness_case("splitbox_top_other_piece_join_out", splitbox, split_top_2, +1.0, "pass", 420.0, False, 2)
thickness_case("splitbox_top_other_piece_join_in",  splitbox, split_top_2, -1.0, "pass", 264.0, False, 2)
# The top alone in two pieces, the sides whole: the face at the joint's end
# is one face.
from BOPTools import SplitAPI
topsplit = SplitAPI.slice(Part.makeBox(10, 8, 6),
                          [Part.makeLine(App.Vector(4, 0, 6), App.Vector(4, 8, 6))],
                          "Split").Solids[0]
topsplit_top = [i + 1 for i, f in enumerate(topsplit.Faces)
                if abs(f.BoundBox.ZMin - 6) < 1e-9 and f.BoundBox.XMax < 4.5][0]
thickness_case("topsplit_top_piece_join_out", topsplit, topsplit_top, +1.0, "pass", 440.0, False, 2)
thickness_case("topsplit_top_piece_join_in",  topsplit, topsplit_top, -1.0, "pass", 276.0, False, 2)


# The kernel's refusal of a thickness: a Standard_Failure raised inside it
# (Part.OCCError), or the call's own word that it was not done -- FreeCAD
# raises that as Base.CADKernelError, with the reason, since 2026-10-29
# (FreeCAD 1bba59eb6e); a FreeCAD from before raised OCCError for both.
REFUSED = (Part.OCCError,)
if hasattr(App.Base, "CADKernelError"):
    REFUSED += (App.Base.CADKernelError,)


# Where the fork has no answer yet it must have none: the input back, "valid"
# and unhollowed, is the one result that is never right. MakeThickSolid
# refuses a result of the shape's own volume (inward) or of its volume with
# the removed faces whole again (outward).
def never_the_input_case(name, shape, face_index, value, inter=False, join=0):
    before = signature(shape)
    faces = [shape.Faces[face_index - 1]]
    try:
        r = shape.makeThickness(faces, value, 1e-7, inter, False, 0, join)
        back = r.isValid() and abs(r.Volume - shape.Volume) <= RELTOL * abs(shape.Volume)
        problems = input_problems(shape, before)
        if back:
            problems.append("the input back, vol=%.4f" % r.Volume)
        report(name, not problems, False, "; ".join(problems) if problems else "vol=%.4f" % r.Volume)
    except REFUSED:
        problems = input_problems(shape, before)
        report(name, not problems, False, "; ".join(problems) if problems else "refused")


never_the_input_case("splitbox_top_piece_join_in_not_the_box", splitbox, split_top, -1.0, False, 2)
never_the_input_case("halfdome_side_join_in_not_the_input", halfdome, 3, -0.5, False, 2)
never_the_input_case("halfdome_side_join_out_not_the_input", halfdome, 3, +0.5, False, 2)

# Every face removed: no face stays to be thickened, and the call is refused.
# A sphere with its one face removed came back as the sphere itself, "valid"
# and unhollowed; the torus was refused already (FreeCAD
# models/Thickness.md sec 15).
def refused_case(name, shape, face_indices, value, inter=False, join=0):
    before = signature(shape)
    # the faces looked up outside the try: a wrong index is the case's fault,
    # not a refusal; only the kernel's own refusal (REFUSED) counts
    faces = [shape.Faces[i - 1] for i in face_indices]
    try:
        r = shape.makeThickness(faces, value, 1e-7, inter, False, 0, join)
        report(name, False, False, "answered: %s valid=%s vol=%.4f" % (
            r.ShapeType, r.isValid(), r.Volume))
    except REFUSED:
        problems = input_problems(shape, before)
        report(name, not problems, False, "; ".join(problems) if problems else "refused")


for value, tag in ((+1.0, "out"), (-1.0, "in")):
    refused_case("sphere_face_refused_" + tag, Part.makeSphere(5), [1], value)
    refused_case("torus_face_refused_" + tag, Part.makeTorus(8, 2), [1], value)
refused_case("sphere_face_join_refused_in", Part.makeSphere(5), [1], -1.0, False, 2)
refused_case("box_all_faces_refused_in", Part.makeBox(10, 10, 6), [1, 2, 3, 4, 5, 6], -1.0)
refused_case("box_all_faces_inter_refused_out", Part.makeBox(10, 10, 6), [1, 2, 3, 4, 5, 6], +1.0,
             True)


# The input left as it was. A pad of a ring sector straddling angle 0, its
# outer arc's face and both caps removed: the loop on the removed cylinder
# found its test face invalid and ran ShapeFix on it, which shifted the pcurve
# of an edge the test face shares with the input by a period, on the
# cylinder's own surface -- the input came back inside out (FreeCAD's
# PartDesign Pad under a Thickness, issue3 above, with shape values not
# frozen; occ-issues local03, models/Thickness.md sec 14).
# Only the input and the result's validity are checked here.
def input_case(name, shape, face_indices, value, inter=False, join=0):
    try:
        before = signature(shape)
        r = shape.makeThickness([shape.Faces[i - 1] for i in face_indices], value, 1e-7,
                                inter, False, 0, join)
        problems = input_problems(shape, before)
        if not r.isValid():
            problems.append("result invalid")
        detail = "; ".join(problems) if problems else "input intact, result vol=%.4f" % r.Volume
        report(name, not problems, False, detail)
    except Exception as e:
        report(name, False, False, "EXCEPTION " + str(e).strip().splitlines()[-1])


def ring_sector(past):
    """A ring sector of radii 46.85 and 59.3 straddling angle 0, padded 27:
    its arcs' parameters run from past - a to past + a."""
    V = App.Vector
    outer = Part.ArcOfCircle(Part.Circle(V(0, 0, 0), V(0, 0, 1), 59.3), past - 0.29,
                             past + 0.29).toShape()
    inner = Part.ArcOfCircle(Part.Circle(V(0, 0, 0), V(0, 0, 1), 46.85), past - 0.23,
                             past + 0.23).toShape()
    sides = [Part.makeLine(inner.Vertexes[k].Point, outer.Vertexes[k].Point) for k in (0, 1)]
    wire = Part.Wire(Part.__sortEdges__([outer, sides[0], inner, sides[1]]))
    return Part.Face(wire).extrude(V(0, 0, 27))


# Face3 the outer arc's, Face5 and Face6 the caps.
input_case("sector_outer_arc_input", ring_sector(0.0), [3, 5, 6], 1.0)
input_case("sector_outer_arc_past_period_input", ring_sector(2 * math.pi), [3, 5, 6], 1.0)


# Determinism: thickness with intersection and the Arc join iterated its
# offsets in hash order (a shape's hash is its TShape's address), and the
# result depended on that order -- up to four different results in eight runs
# of one input. Each case must give one result over repeated runs on fresh
# shapes (models/Thickness.md sec 1).
def determinism_case(name, make, face_index, value, runs=8):
    outcomes = set()
    for _ in range(runs):
        shape = make()
        try:
            r = shape.makeThickness([shape.Faces[face_index - 1]], value, 1e-3,
                                    True, False, 0, 0)
            outcomes.add("valid=%s vol=%.4f" % (r.isValid(), r.Volume))
        except Exception as e:
            outcomes.add("EXCEPTION " + type(e).__name__)
    # one outcome, and a valid one: eight refusals alike are not the point
    ok = len(outcomes) == 1 and next(iter(outcomes)).startswith("valid=True")
    report(name, ok, False, "; ".join(sorted(outcomes)))


determinism_case("arc_inter_boss_same_every_run",
                 lambda: Part.makeCylinder(6, 4).fuse(
                     Part.makeCylinder(3, 4, App.Vector(0, 0, 4))), 3, +1.0)
determinism_case("arc_inter_lbox_same_every_run",
                 lambda: Part.makeBox(10, 10, 5).cut(
                     Part.makeBox(5, 5, 5, App.Vector(5, 5, 0))), 7, +1.0)
determinism_case("arc_inter_boxhole_same_every_run",
                 lambda: Part.makeBox(10, 10, 5).cut(
                     Part.makeCylinder(2, 3, App.Vector(5, 5, 2))), 2, +1.0)

# A shape that carries a location -- an object with a placement -- is the
# shape it is where it was made. Four faults, three of them upstream's, each
# met only under a location: a seam's second pcurve checked without the
# edge's location (BRepCheck_Edge::Tolerance), which gave a new seam edge and
# the input vertices on it a tolerance as large as the move -- the thickness
# after it on the same shape was a valid solid of 272.73 for 89.93; a pole
# not known for one where the surface is sampled (CheckInputData), every
# shape with a pole refused; the apex of an offset cone left where the cone
# was made (BRepOffset_Offset); the normal of a whole circle taken from its
# start, middle and end (CorrectConicalFaces), which is rounding, or nothing.
# And the turned sphere of sec 18 was not made for a face that is placed.
# A shape turned in space is the same shape too. The corner arc of a removed
# face tangent to its neighbour was taken from a section whose lines join
# where the intersection cares to cut them, and for a filleted box turned by
# 40 degrees its ends fell on two of them: no arc, no sphere at the corner,
# and a valid solid of 459.398 for 405.903.
def turned(shape):
    """The shape with its geometry turned and moved, no location on it."""
    moved = shape.copy()
    moved.transformShape(
        App.Placement(App.Vector(3, 4, 5), App.Rotation(App.Vector(1, 2, 3), 40)).Matrix, True)
    return moved


for _i in (3, 4, 8, 9):
    thickness_case("turned_filletbox_fillet%d_out" % _i, turned(filletbox), _i, +1.0, "pass", 405.9034)
thickness_case("turned_filletbox_fillet_in", turned(filletbox), 3, -1.0, "pass", 267.0193)
thickness_case("placed_filletbox_fillet_out", placed(filletbox), 4, +1.0, "pass", 405.9034)

# Known broken, each with the volume it should give (models/Thickness.md,
# sec 20, "Found beside these").
# - (answered) The half ball as a cut or a refine leaves it: one disc for its
#   flat. The disc removed with the Intersection join was refused (and
#   searched its loops without end until the search was given a number of
#   steps), the sphere removed was refused outward. The sphere is put on one
#   turned onto its middle: a dome with its rim in two arcs.
# - (answered) A ball wedge from pole to pole, its sphere removed outward:
#   three lunes on 270 and 240 degrees, refused, and 150 degrees with the
#   Arc join refused. Its thick solid is the inward one of the rest of the
#   ball. On 240 degrees inward with the Arc join 40.4447 is right: the
#   hand value of 39.9613 took the missing wedge for a quadrant.
# - (answered) The half ball cut the other way round: in two lunes with a
#   flat half removed, in two domes with both removed. Faces of one sphere
#   that have one thing done with them are joined first.
onedisc = Part.makeSphere(5, App.Vector(), App.Vector(0, 0, 1), -90, 90, 180).removeSplitter()
thickness_case("halfball1_disc_out",         onedisc, 2, +0.5, "pass", 86.6556)
thickness_case("halfball1_disc_in",          onedisc, 2, -0.5, "pass", 70.9476)
thickness_case("halfball1_sphere_join_in",   onedisc, 1, -0.5, "pass", 39.1390, False, 2)
thickness_case("halfball1_disc_join_out",    onedisc, 2, +0.5, "pass", 86.6556, False, 2)
thickness_case("halfball1_disc_join_in",     onedisc, 2, -0.5, "pass", 70.9476, False, 2)
thickness_case("halfball1_sphere_out",       onedisc, 1, +0.5, "pass", 39.1390)
thickness_case("halfball1_sphere_join_out",  onedisc, 1, +0.5, "pass", 39.1390, False, 2)
thickness_case("halfball1_sphere_in",        onedisc, 1, -0.5, "pass", 39.1390)
# The same from a cut, which hands over a compound of one solid; and under a
# location, and turned in space.
_cutball = Part.makeSphere(5).cut(Part.makeBox(20, 20, 20, App.Vector(-10, -20, -10)))
thickness_case("cutball_disc_join_out",      _cutball, 2, +0.5, "pass", 86.6556, False, 2)
thickness_case("cutball_disc_join_in",       _cutball, 2, -0.5, "pass", 70.9476, False, 2)
thickness_case("cutball_sphere_out",         _cutball, 1, +0.5, "pass", 39.1390)
thickness_case("cutball_sphere_join_out",    _cutball, 1, +0.5, "pass", 39.1390, False, 2)
thickness_case("cutball_sphere_join_in",     _cutball, 1, -0.5, "pass", 39.1390, False, 2)
thickness_case("placed_halfball1_disc_join_out",   placed(onedisc), 2, +0.5, "pass", 86.6556, False, 2)
thickness_case("placed_halfball1_sphere_join_out", placed(onedisc), 1, +0.5, "pass", 39.1390, False, 2)
thickness_case("turned_halfball1_disc_join_in",    turned(onedisc), 2, -0.5, "pass", 70.9476, False, 2)
thickness_case("turned_halfball1_sphere_out",      turned(onedisc), 1, +0.5, "pass", 39.1390)
ball270 = Part.makeSphere(5, App.Vector(), App.Vector(0, 0, 1), -90, 90, 270)
ball240 = Part.makeSphere(5, App.Vector(), App.Vector(0, 0, 1), -90, 90, 240)
ball150 = Part.makeSphere(5, App.Vector(), App.Vector(0, 0, 1), -90, 90, 150)
thickness_case("ball270_sphere_in",          ball270, 1, -0.5, "pass", 41.0978)
thickness_case("ball270_sphere_join_in",     ball270, 1, -0.5, "pass", 41.6307, False, 2)
thickness_case("ball270_sphere_out",         ball270, 1, +0.5, "pass", 36.6474)
thickness_case("ball270_sphere_join_out",    ball270, 1, +0.5, "pass", 36.6474, False, 2)
thickness_case("ball240_sphere_out",         ball240, 1, +0.5, "pass", 37.6996)
thickness_case("ball240_sphere_join_out",    ball240, 1, +0.5, "pass", 37.6996, False, 2)
thickness_case("ball240_sphere_in",          ball240, 1, -0.5, "pass", 40.4447)
thickness_case("ball240_sphere_join_in",     ball240, 1, -0.5, "pass", 40.5784, False, 2)
thickness_case("ball150_sphere_out",         ball150, 1, +0.5, "pass", 39.7919)
thickness_case("ball150_sphere_join_out",    ball150, 1, +0.5, "pass", 39.8071, False, 2)
thickness_case("placed_ball270_sphere_out",       placed(ball270), 1, +0.5, "pass", 36.6474)
thickness_case("turned_ball240_sphere_join_out",  turned(ball240), 1, +0.5, "pass", 37.6996, False, 2)
thickness_case("turned_ball150_sphere_out",       turned(ball150), 1, +0.5, "pass", 39.7919)
_meridian = Part.Arc(App.Vector(0, 0, -5), App.Vector(0, 5, 0), App.Vector(0, 0, 5)).toShape()
_equator = Part.ArcOfCircle(Part.Circle(App.Vector(), App.Vector(0, 0, 1), 5), 0, math.pi).toShape()
_halfball = Part.makeSphere(5, App.Vector(), App.Vector(0, 0, 1), -90, 90, 180)
_lunes = _halfball.generalFuse([_meridian])[0].Solids[0]
_domes = _halfball.generalFuse([_equator])[0].Solids[0]
thickness_case("luneball_flat_join_out",     _lunes, 3, +0.5, "pass", 113.0909, False, 2)
thickness_case("luneball_flat_join_in",      _lunes, 3, -0.5, "pass", 89.0272, False, 2)
thickness_case("eqball_spheres_join_in",     _domes, [1, 2], -0.5, "pass", 39.1390, False, 2)
thickness_case("eqball_spheres_out",         _domes, [1, 2], +0.5, "pass", 39.1390)
thickness_case("eqball_spheres_in",          _domes, [1, 2], -0.5, "pass", 39.1390)
thickness_case("eqball_spheres_join_out",    _domes, [1, 2], +0.5, "pass", 39.1390, False, 2)

# A dome whose rim is in two arcs: the seam's band was only built on a rim
# that is one closed edge, and the offset of the dome came out as a face of no
# area -- an invalid solid of 240.68 for 86.6556 where upstream is right. The
# face is walked in (u, v) with its seam instead. With the sphere removed the
# flat's two arcs were both replaced by the one half of the section circle;
# with the flat in two halves as well, the circle was cut by the line between
# them at the one point it starts on.
_dome_y = Part.makeSphere(5, App.Vector(), App.Vector(0, 1, 0), 0, 90, 360)
_rim = [e for e in _dome_y.Edges if not e.Degenerated and abs(e.Length - 10 * math.pi) < 1e-6][0]
_seam_end = _rim.Vertexes[0].Point
dome2 = _dome_y.generalFuse([Part.Vertex(_seam_end * -1)])[0].Solids[0]
dome2f = _dome_y.generalFuse([Part.makeLine(_seam_end, _seam_end * -1)])[0].Solids[0]
thickness_case("dome2_flat_out",          dome2, 2, +0.5, "pass", 86.6556)
thickness_case("dome2_flat_in",           dome2, 2, -0.5, "pass", 70.9476)
thickness_case("dome2_flat_join_out",     dome2, 2, +0.5, "pass", 86.6556, False, 2)
thickness_case("dome2_flat_join_in",      dome2, 2, -0.5, "pass", 70.9476, False, 2)
thickness_case("dome2_sphere_out",        dome2, 1, +0.5, "pass", 39.1390)
thickness_case("dome2_sphere_in",         dome2, 1, -0.5, "pass", 39.1390)
thickness_case("dome2_sphere_join_out",   dome2, 1, +0.5, "pass", 39.1390, False, 2)
thickness_case("dome2_sphere_join_in",    dome2, 1, -0.5, "pass", 39.1390, False, 2)
thickness_case("dome2f_sphere_out",       dome2f, 1, +0.5, "pass", 39.1390)
thickness_case("dome2f_sphere_in",        dome2f, 1, -0.5, "pass", 39.1390)
thickness_case("dome2f_sphere_join_out",  dome2f, 1, +0.5, "pass", 39.1390, False, 2)
thickness_case("dome2f_sphere_join_in",   dome2f, 1, -0.5, "pass", 39.1390, False, 2)
# One half of the flat removed: the half ball's flat half, its sphere the
# other way round. With the Intersection join the dome had to grow below its
# rim beside the wall closing the edge between the halves, and the wall came
# out outside its band -- refused. The dome is turned onto its rim's ends.
thickness_case("dome2f_flat_join_out",    dome2f, 2, +0.5, "pass", 113.0909, False, 2)
thickness_case("dome2f_flat_join_in",     dome2f, 2, -0.5, "pass", 89.0272, False, 2)
thickness_case("dome2f_flat2_join_out",   dome2f, 3, +0.5, "pass", 113.0909, False, 2)
thickness_case("dome2f_flat_out",         dome2f, 2, +0.5, "pass", 111.6001)
thickness_case("dome2f_flat_in",          dome2f, 2, -0.5, "pass", 88.5482)
thickness_case("placed_dome2f_flat_join_in",  placed(dome2f), 2, -0.5, "pass", 89.0272, False, 2)
thickness_case("turned_dome2f_flat_join_out", turned(dome2f), 2, +0.5, "pass", 113.0909, False, 2)

# A circle of section is a whole turn, closed on a vertex of its own that the
# intersection puts where it likes -- elsewhere once the shape is turned. Cut
# by the edges that cross it, the piece that vertex lies in was lost
# (TrimEdge, ExtentFace), and it was the piece needed as often as not: half
# of a sphere's cap, a face removed inward, gave a valid solid of 11.598 for
# 22.043 and of 8.126 for 19.232 turned, or was refused. And a cylinder cuts
# the sphere round its end in two circles as far from their edge as each
# other, of which the first found was taken: a dome on a cylinder, the
# cylinder removed, 151.12 for 100.73 turned.
halfcap = Part.makeSphere(5, App.Vector(), App.Vector(0, 0, 1), 30, 90, 180)
bullet = Part.makeCylinder(5, 4, App.Vector(0, 0, -4)).fuse(
    Part.makeSphere(5, App.Vector(), App.Vector(0, 0, 1), 0, 90, 360)).removeSplitter()
for _tag, _how in (("", lambda s: s), ("turned_", turned), ("placed_", placed)):
    thickness_case(_tag + "halfcap_sphere_in",          _how(halfcap), 1, -0.5, "pass", 19.2316)
    thickness_case(_tag + "halfcap_sphere_join_in",     _how(halfcap), 1, -0.5, "pass", 19.2316, False, 2)
    thickness_case(_tag + "halfcap_bottom_join_in",     _how(halfcap), 2, -0.5, "pass", 22.0431, False, 2)
    thickness_case(_tag + "halfcap_side_join_in",       _how(halfcap), 3, -0.5, "pass", 28.8642, False, 2)
    thickness_case(_tag + "halfcap_other_side_join_in", _how(halfcap), 4, -0.5, "pass", 28.8642, False, 2)
    pieces_case(_tag + "bullet_side_join_out", _how(bullet), [1], +0.5, [39.2699, 61.4616], False, 2)

placed_cyl = placed(Part.makeCylinder(4, 6))
pieces_case("placed_cyl_side_pieces_out", placed_cyl, [1], +0.5, [25.1327, 25.1327])
thickness_case("placed_cyl_top_in_after",   placed_cyl, 2, -0.5, "pass", 89.9281)
thickness_case("placed_cyl_top_out_after",  placed_cyl, 2, +0.5, "pass", 110.4400)
thickness_case("placed_dome_flat_out",      placed(Part.makeSphere(5, App.Vector(), App.Vector(0, 0, 1), 0, 90, 360)), 2, +0.5, "pass", 86.6556)
thickness_case("placed_dome_flat_in",       placed(Part.makeSphere(5, App.Vector(), App.Vector(0, 0, 1), 0, 90, 360)), 2, -0.5, "pass", 70.9476)
thickness_case("placed_cone_base_join_out", placed(Part.makeCone(0, 4, 6)), 2, +0.5, "pass", 52.4563, False, 2)
thickness_case("placed_cone_base_in",       placed(Part.makeCone(0, 4, 6)), 2, -0.5, "pass", 38.8428)
thickness_case("placed_coneup_base_out",    placed(Part.makeCone(4, 0, 6)), 2, +0.5, "pass", 52.4095)
thickness_case("placed_halfdome_bottom_join_out", placed(Part.makeSphere(5, App.Vector(), App.Vector(0, 0, 1), 0, 90, 180)), 2, +0.5, "pass", 67.0206, False, 2)
thickness_case("placed_halfdome_side_join_in", placed(Part.makeSphere(5, App.Vector(), App.Vector(0, 0, 1), 0, 90, 180)), 3, -0.5, "pass", 59.1071, False, 2)
thickness_case("placed_dome270_side_join_out", placed(Part.makeSphere(5, App.Vector(), App.Vector(0, 0, 1), 0, 90, 270)), 3, +0.5, "pass", 113.7486, False, 2)

# Sec 22. A vertex that only cuts an edge in two -- its two edges between
# the same two faces, nothing else meeting it -- must change nothing. The
# offsets of the pieces lie on one curve, each stretched over the others,
# and the loops closed wires of no area between them: a box with a vertex
# on an edge, a face beside it removed with the Arc join, refused or the box
# itself back, where upstream is right. 361 runs of 824 over twelve shapes
# were wrong. The solid is taken with the pieces joined.
def split_at(shape, edge_index):
    """the shape with a vertex at the middle of its 1-based edge `edge_index`"""
    e = shape.Edges[edge_index - 1]
    p = e.valueAt((e.FirstParameter + e.LastParameter) / 2)
    return shape.generalFuse([Part.Vertex(p)])[0].Solids[0]


def face_of(split, shape, face_index):
    """the 1-based index in `split` of the face `face_index` of `shape`"""
    f = shape.Faces[face_index - 1]
    return [i + 1 for i, g in enumerate(split.Faces)
            if abs(g.Area - f.Area) < 1e-6 and (g.CenterOfMass - f.CenterOfMass).Length < 1e-6][0]


def split_cases(tag, shape, edge_index, runs):
    """runs: (face index of `shape`, offset, join, volume of `shape` as made)"""
    s = split_at(shape, edge_index)
    for fi, off, join, vol in runs:
        thickness_case("%s_f%d_%s%s" % (tag, fi, "join_" if join else "", "out" if off > 0 else "in"),
                       s, face_of(s, shape, fi), off, "pass", vol, False, join)


_box = Part.makeBox(10, 8, 6)
split_cases("boxsplit_e1", _box, 1, [(1, +0.5, 0, 177.6136), (1, +0.5, 2, 181.5), (1, -0.5, 0, 147.5),
                                     (1, -0.5, 2, 147.5), (3, +0.5, 0, 170.8282), (3, -0.5, 2, 142.5)])
_cyl = Part.makeCylinder(4, 6)
split_cases("cylsplit_rim", _cyl, 1, [(2, +0.5, 0, 110.44), (2, -0.5, 0, 89.9281), (2, +0.5, 2, 111.9192)])
split_cases("cylsplit_seam", _cyl, 2, [(2, +0.5, 0, 110.44), (2, -0.5, 2, 89.9281)])
_cylseam = split_at(_cyl, 2)
pieces_case("cylsplit_seam_f1_out", _cylseam, [face_of(_cylseam, _cyl, 1)], +0.5, [25.1327, 25.1327])
_halfdome = Part.makeSphere(5, App.Vector(), App.Vector(0, 0, 1), 0, 90, 180)
split_cases("halfdomesplit_rim", _halfdome, 3, [(1, -0.5, 0, 36.6474), (2, +0.5, 2, 67.0206),
                                                (3, -0.5, 0, 58.8944)])
split_cases("conesplit_seam", Part.makeCone(0, 4, 6), 2, [(2, +0.5, 0, 52.4095), (2, -0.5, 2, 38.8428)])
_ball270v = Part.makeSphere(5, App.Vector(), App.Vector(0, 0, 1), -90, 90, 270).generalFuse(
    [Part.Vertex(App.Vector(5, 0, 0))])[0].Solids[0]
thickness_case("ball270split_sphere_out",      _ball270v, 1, +0.5, "pass", 36.6474)
thickness_case("ball270split_sphere_join_out", _ball270v, 1, +0.5, "pass", 36.6474, False, 2)
thickness_case("ball270split_sphere_in",       _ball270v, 1, -0.5, "pass", 41.0978)
thickness_case("ball270split_sphere_join_in",  _ball270v, 1, -0.5, "pass", 41.6307, False, 2)
thickness_case("placed_boxsplit_e1_f1_out", placed(split_at(_box, 1)), 1, +0.5, "pass", 177.6136)
thickness_case("turned_ball270split_sphere_join_in", turned(_ball270v), 1, -0.5, "pass", 41.6307, False, 2)

# A ball wedge made on an axis through the middle of its face: a ball on
# that axis, cut by the wedge that is missing. Its face has a seam and a pole
# inside, and its outline on the two meridians of the wedge's own axis: it
# is put on that axis, and the vertex where its seam ended joined away. It
# was wrong every way, inward with the Intersection join a valid solid of
# 264.29 for 41.6307.
def axis_wedge(ang, tilt=0.0):
    mid = math.radians(ang / 2.0)
    m = App.Vector(math.cos(mid), math.sin(mid), 0)
    ball = Part.makeSphere(5, App.Vector(), m)
    if tilt:
        ball.rotate(App.Vector(), m, tilt)
    gap = Part.makeCylinder(10, 20, App.Vector(0, 0, -10), App.Vector(0, 0, 1), 360 - ang)
    gap.rotate(App.Vector(), App.Vector(0, 0, 1), ang)
    return ball.cut(gap).Solids[0]


def sphere_index(shape):
    return [i + 1 for i, f in enumerate(shape.Faces) if f.Surface.__class__.__name__ == "Sphere"][0]


for _ang, _tilt, _runs in ((270, 0, [(+0.5, 0, 36.6474), (+0.5, 2, 36.6474), (-0.5, 0, 41.0978),
                                     (-0.5, 2, 41.6307)]),
                           (270, 30, [(-0.5, 2, 41.6307)]),
                           (240, 0, [(+0.5, 2, 37.6996), (-0.5, 0, 40.4447)]),
                           (150, 0, [(+0.5, 0, 39.7919), (-0.5, 2, 38.4709)])):
    _w = axis_wedge(_ang, _tilt)
    for _off, _join, _vol in _runs:
        thickness_case("axiswedge%d%s_sphere_%s%s" % (_ang, "_tilt" if _tilt else "", "join_" if _join else "",
                                                      "out" if _off > 0 else "in"),
                       _w, sphere_index(_w), _off, "pass", _vol, False, _join)

# Sec 23. The half ball with its sphere in two domes or two lunes, ONE of
# them removed: refused every way. The removed face lies on the kept face's
# own sphere, and the kept face's offset never meets it. With the
# Intersection join the kept face runs on round the sphere a thickness into
# the removed one, to a wall square to the sphere there -- a cone from its
# centre: 91.1786 outward, 74.1857 inward (sweep/onedome.py). The Arc join,
# a tube round the edge and outward a ball round each of its ends: 89.1638
# outward, 73.5777 inward (sec 25). The flat's offset is cut by the sphere
# beside the removed face and not beside the kept one, two circles about one
# centre t^2 / 2R apart; the step between them is an edge of the ball, and
# the sliver the exact answer has there (0.025 by 0.0006) is not built.
for _tag, _s in (("eqball", _domes), ("luneball", _lunes)):
    for _fi in (1, 2):
        thickness_case("%s_sphere%d_join_out" % (_tag, _fi), _s, _fi, +0.5, "pass", 91.1786, False, 2)
        thickness_case("%s_sphere%d_join_in" % (_tag, _fi), _s, _fi, -0.5, "pass", 74.1857, False, 2)
        thickness_case("%s_sphere%d_out" % (_tag, _fi), _s, _fi, +0.5, "pass", 89.1638)
        thickness_case("%s_sphere%d_in" % (_tag, _fi), _s, _fi, -0.5, "pass", 73.5777)
thickness_case("placed_eqball_sphere2_join_out",   placed(_domes), 2, +0.5, "pass", 91.1786, False, 2)
thickness_case("turned_eqball_sphere2_join_in",    turned(_domes), 2, -0.5, "pass", 74.1857, False, 2)
thickness_case("placed_luneball_sphere2_join_in",  placed(_lunes), 2, -0.5, "pass", 74.1857, False, 2)
thickness_case("turned_luneball_sphere2_join_out", turned(_lunes), 2, +0.5, "pass", 91.1786, False, 2)
thickness_case("placed_eqball_sphere2_out",   placed(_domes), 2, +0.5, "pass", 89.1638)
thickness_case("turned_eqball_sphere2_in",    turned(_domes), 2, -0.5, "pass", 73.5777)
thickness_case("placed_luneball_sphere2_in",  placed(_lunes), 2, -0.5, "pass", 73.5777)
thickness_case("turned_luneball_sphere2_out", turned(_lunes), 2, +0.5, "pass", 89.1638)

# Sec 24. A seam in two pieces, joined, came back on a curve of its own
# parameterised from 0 -- no primitive's seam -- and stretched below its
# start its crossings fell at negative parameters, where the loop's periodic
# wrap never looked (a stretched edge's curve is a trimmed circle, which says
# it is not periodic): the cap with its seam split, its sphere removed
# outward, an invalid 105.98 for 31.285; the dome on a cylinder with the
# cylinder's seam split, an invalid 808.26 for 152.629. And sec 23's crossing
# vertices on a sphere crossed edges stretched over a pole: three quarters of
# a dome with a vertex on an edge, a flat side removed, invalid.
_cap = Part.makeSphere(5, App.Vector(), App.Vector(0, 0, 1), 30, 90, 360)
split_cases("capsplit_seam", _cap, 2, [(1, +0.5, 0, 31.285), (1, -0.5, 0, 27.358),
                                       (1, +0.5, 2, 31.285), (1, -0.5, 2, 27.358)])
split_cases("bulletsplit_seam", bullet, 2, [(2, -0.5, 0, 113.1809), (2, -0.5, 2, 113.1809),
                                            (3, +0.5, 0, 152.629), (3, -0.5, 2, 130.6379)])
_bulletsplit = split_at(bullet, 2)
pieces_case("bulletsplit_seam_f1_out", _bulletsplit, [face_of(_bulletsplit, bullet, 1)], +0.5,
            [93.0859, 39.2699])
pieces_case("bulletsplit_seam_f1_in", _bulletsplit, [face_of(_bulletsplit, bullet, 1)], -0.5,
            [76.8543, 39.2699])
_dome270 = Part.makeSphere(5, App.Vector(), App.Vector(0, 0, 1), 0, 90, 270)
for _e in (4, 6, 7):
    split_cases("dome270split_e%d" % _e, _dome270, _e, [(3, +0.5, 0, 111.7391)])
_capsplit = split_at(_cap, 2)
thickness_case("placed_capsplit_seam_f1_out", placed(_capsplit), face_of(_capsplit, _cap, 1), +0.5,
               "pass", 31.285)

# Sec 26. The two the vertex survey of sec 24 left. Half a ball cut from a
# ball by a box keeps the ball's seam for half its rim, both pcurves still on
# it: with a vertex there the pieces were taken for a seam's, not joined, and
# the sphere not turned onto its middle -- refused four ways. And the half
# ball in two lunes, one removed with the Intersection join, was right or
# wrong by the order its faces came in: the flat's half beside the removed
# lune holds the arc that bounds the other half too, closed it with the line
# between them, and the shell had the other half's face twice -- an invalid
# 87.4583 for 91.1786 with both halves before the lune that stays, which is
# the order the solid has once a vertex on the meridian or the rim is joined
# away. An offset face does not reach across its tangent edge.
split_cases("cutballsplit_rim", _cutball, 3, [(1, +0.5, 0, 39.1390), (1, +0.5, 2, 39.1390),
                                              (2, +0.5, 2, 86.6556), (2, -0.5, 2, 70.9476)])
split_cases("luneballsplit_meridian", _lunes, 1, [(1, +0.5, 2, 91.1786), (1, -0.5, 2, 74.1857)])
split_cases("luneballsplit_rim", _lunes, 3, [(1, +0.5, 2, 91.1786)])


def reordered(shape, order):
    """the solid with its faces in another order (1-based indices of `shape`)"""
    return Part.Solid(Part.Shell([shape.Faces[i - 1] for i in order]))


_flatsfirst = reordered(_lunes, (3, 4, 1, 2))
for _fi in (1, 2):
    thickness_case("luneball_flatsfirst_sphere%d_join_out" % _fi, _flatsfirst, _fi + 2, +0.5,
                   "pass", 91.1786, False, 2)
    thickness_case("luneball_flatsfirst_sphere%d_join_in" % _fi, _flatsfirst, _fi + 2, -0.5,
                   "pass", 74.1857, False, 2)
thickness_case("turned_luneball_flatsfirst_sphere1_join_out", turned(_flatsfirst), 3, +0.5,
               "pass", 91.1786, False, 2)
_luneballsplit = split_at(_lunes, 1)
thickness_case("placed_luneballsplit_meridian_f1_join_in", placed(_luneballsplit),
               face_of(_luneballsplit, _lunes, 1), -0.5, "pass", 74.1857, False, 2)


# occ-issues #363 (README.md, #363): a cylinder with a groove across its
# bottom, a half cylinder of axis on the bottom's plane, 1 inward with the Arc
# join and no intersection. The side meets the bottom twice where its seam
# splits the bottom's arc, and each side of the groove at both ends: two faces
# sharing two edges apart, whose offsets were intersected once, for the first
# edge, and kept the piece of the section nearest it -- the side's offset had
# nothing to close it at the other end and was cut off at its top: invalid,
# the inside dropped. And a removed bottom's arcs of the side, each stretched
# round the whole circle on the side's offset: with both bottoms removed (the
# issue's Thickness001), or a bottom whose arc the seam splits, two circles
# lay on each other there, and the loops were made of the slivers between
# them -- refused or invalid. Arcs of one circle now share it.
def grooved_cylinder(groove_r, chamfer=False, seam_deg=0.0):
    """#363's shape: a cylinder r 25.807914 h 14 (a 1 chamfer on a 15 high one),
    less a cylinder of radius groove_r along y on its bottom's plane; the
    side's seam turned by seam_deg round z."""
    R = 25.807914
    cyl = Part.makeCylinder(R, 15.0 if chamfer else 14.0)
    if seam_deg:
        cyl.rotate(App.Vector(), App.Vector(0, 0, 1), seam_deg)
    if chamfer:
        cyl = cyl.makeChamfer(1.0, [e for e in cyl.Edges
                                    if e.Curve.TypeId == "Part::GeomCircle"
                                    and e.BoundBox.ZMin > 10])
    groove = Part.makeCylinder(groove_r, 120, App.Vector(0, -60, 0), App.Vector(0, 1, 0))
    return cyl.cut(groove)


def issue363_base():
    base = Part.Shape()
    base.importBrep(os.path.join(MODELS, "issue363_thickness001_base.brep"))
    return base


def planar_faces(shape):
    """1-based indices of the planar faces: (top, bottoms), the bottoms
    sorted by the number of their edges (the one the seam splits last)"""
    flat = [i + 1 for i, f in enumerate(shape.Faces) if f.Surface.TypeId == "Part::GeomPlane"]
    top = max(flat, key=lambda i: shape.Faces[i - 1].CenterOfMass.z)
    bottoms = sorted((i for i in flat if i != top), key=lambda i: len(shape.Faces[i - 1].Edges))
    return top, bottoms


_g5 = grooved_cylinder(5.0)
_g5_top, _g5_bottoms = planar_faces(_g5)
thickness_case("issue363_groove5_top_in", _g5, _g5_top, -1.0, "pass", 4340.4816)
thickness_case("issue363_groove5_top_in_inter", _g5, _g5_top, -1.0, "pass", 4340.4816, True)
thickness_case("issue363_groove5_bottom_in", _g5, _g5_bottoms[0], -1.0, "pass", 5600.5842)
thickness_case("issue363_groove5_seam_bottom_in", _g5, _g5_bottoms[1], -1.0, "pass", 5600.6746)
thickness_case("issue363_groove5_both_bottoms_in", _g5, _g5_bottoms, -1.0, "pass", 4927.3387)
_g10 = grooved_cylinder(10.062591)
thickness_case("issue363_groove10_top_in", _g10, planar_faces(_g10)[0], -1.0, "pass", 4344.8435)
thickness_case("issue363_groove10_both_bottoms_in", _g10, planar_faces(_g10)[1], -1.0, "pass",
               5403.7097)
thickness_case("issue363_groove10_both_bottoms_out", _g10, planar_faces(_g10)[1], +1.0, "pass",
               5749.5607)
_g10c = grooved_cylinder(10.062591, chamfer=True)
_g10c_top, _g10c_bottoms = planar_faces(_g10c)
thickness_case("issue363_groove10_chamfer_top_in", _g10c, _g10c_top, -1.0, "pass", 4576.7380)
thickness_case("issue363_groove10_chamfer_bottom_in", _g10c, _g10c_bottoms[0], -1.0, "pass",
               5933.2710)
# The grooves of two faces (two quarter cylinders, as FreeCAD's Groove makes
# them) with the Intersection join (sec 47): offset whole a null shape, a
# face removed refused, upstream too. Each quarter's loop with the side's
# offset is split where the quarters meet, the piece over the other quarter
# crossed by nothing; the quarter's own was cut by the bottoms once and not
# trimmed. The volumes by hand: the offset with the removed face left in
# place, against the input.
thickness_case("issue363_groove10_top_out_join", _g10, planar_faces(_g10)[0], +1.0, "pass",
               4854.5817, False, 2)
thickness_case("issue363_groove10_top_in_join", _g10, planar_faces(_g10)[0], -1.0, "pass",
               4344.8357, False, 2)
thickness_case("issue363_groove10_bottom_out_join", _g10, planar_faces(_g10)[1][0], +1.0, "pass",
               6459.0048, False, 2)
thickness_case("issue363_groove10_bottom_in_join", _g10, planar_faces(_g10)[1][0], -1.0, "pass",
               5840.9880, False, 2)
thickness_case("issue363_groove10_both_bottoms_out_join", _g10, planar_faces(_g10)[1], +1.0,
               "pass", 5805.6776, False, 2)
# Both bottoms removed (sec 49): each bottom's section with the side's
# offset is the circle split at the side's seam, the halves on one curve; the
# seam's vertex carried the first half's parameter, 2 pi, and the second half
# was trimmed the long way round over the first -- invalid at three offsets,
# refused inward. The hand volumes, as above.
thickness_case("issue363_groove10_both_bottoms_in_join", _g10, planar_faces(_g10)[1], -1.0,
               "pass", 5403.7018, False, 2)
thickness_case("issue363_groove10_both_bottoms_out_half_join", _g10, planar_faces(_g10)[1], +0.5,
               "pass", 2853.0372, False, 2)
thickness_case("issue363_groove10_both_bottoms_in_half_join", _g10, planar_faces(_g10)[1], -0.5,
               "pass", 2752.5724, False, 2)
thickness_case("issue363_groove5_both_bottoms_out_join", _g5, _g5_bottoms, +1.0, "pass",
               5245.5567, False, 2)
thickness_case("issue363_groove5_both_bottoms_in_join", _g5, _g5_bottoms, -1.0, "pass",
               4927.2864, False, 2)
thickness_case("issue363_groove5_both_bottoms_out_half_join", _g5, _g5_bottoms, +0.5, "pass",
               2583.1450, False, 2)
thickness_case("issue363_groove5_both_bottoms_in_half_join", _g5, _g5_bottoms, -0.5, "pass",
               2503.5899, False, 2)
thickness_case("issue363_groove5_top_out_join", _g5, _g5_top, +1.0, "pass", 4822.6883, False, 2)
thickness_case("issue363_groove5_top_in_join", _g5, _g5_top, -1.0, "pass", 4340.4396, False, 2)
thickness_case("issue363_groove10_chamfer_top_out_join", _g10c, _g10c_top, +1.0, "pass", 5071.2208,
               False, 2)
_g5s90 = grooved_cylinder(5.0, seam_deg=90.0)
_g5s90_top, _g5s90_bottoms = planar_faces(_g5s90)
thickness_case("issue363_groove5_seam90_top_in", _g5s90, _g5s90_top, -1.0, "pass", 4340.2907)
for _k, _b in enumerate(_g5s90_bottoms):
    thickness_case("issue363_groove5_seam90_bottom%d_in" % (_k + 1), _g5s90, _b, -1.0, "pass",
                   5600.3995)
thickness_case("issue363_groove5_seam90_both_bottoms_in", _g5s90, _g5s90_bottoms, -1.0, "pass",
               4927.0697)
# The groove a single face, its seam on its edge with the right bottom: the
# left bottom removed came out valid and wrong (2142.0698; Thickness001's own
# left bottom, -3798.5363, inside out), and before #363's fixes too. The
# side's offset kept a piece through its seam under the groove's offset and
# the other bottom's, and those two were dropped as hanging. Now the same
# solid as the groove of two faces gives (booleans: no difference either way).
_gs = Part.makeCylinder(25.807914, 14.0).cut(
    Part.makeCylinder(5.0, 120, App.Vector(0, -60, 0), App.Vector(0, 1, 0)).rotated(
        App.Vector(), App.Vector(0, 1, 0), 90))
_gs_left = min(planar_faces(_gs)[1], key=lambda i: _gs.Faces[i - 1].CenterOfMass.x)
thickness_case("issue363_groove5_groove_seam_left_bottom_in", _gs, _gs_left, -1.0, "pass",
               5600.5842)
thickness_case("issue363_thickness001_left_bottom_in", issue363_base(), 5, -1.0, "pass", 5933.2710)
# The issue's own: Thickness001's base (the Pad's side a left-handed cylinder).
issue363 = issue363_base()
thickness_case("issue363_thickness001_top_in", issue363, 6, -1.0, "pass", 4576.7701)
thickness_case("issue363_thickness001_in", issue363, [3, 5], -1.0, "pass", 5496.0504)
thickness_case("issue363_thickness001_out", issue363, [3, 5], +1.0, "pass", 5816.1031)
# Both bottoms removed with the Intersection join: each bottom's section with
# the side's offset was the whole circle, given whole to each, and the two lay
# on each other on the side's offset -- refused, upstream too (README.md,
# sec 42). Inward the Arc join's volumes, every edge between kept faces convex.
thickness_case("issue363_thickness001_in_join", issue363, [3, 5], -1.0, "pass", 5495.9827, False, 2)
thickness_case("issue363_thickness001_in_half_join", issue363, [3, 5], -0.5, "pass", 2792.2176, False,
               2)
thickness_case("issue363_thickness001_out_join", issue363, [3, 5], +1.0, "pass", 5843.3934, False, 2)
thickness_case("issue363_thickness001_out_half_join", issue363, [3, 5], +0.5, "pass", 2879.0411,
               False, 2)
# The Intersection join with no face removed, or one: a null shape or
# refused, upstream too, outward a few invalid (sec 46). The side's section
# with the groove, split at the groove's seam, was cut by the bottoms on
# neither piece, and the right bottom's section with the side, the whole
# circle, kept all of it. Outward the volumes by hand (the revolved profile's
# offset less the groove's), inward the Arc join's, every edge convex. The
# side or the chamfer removed leaves two parts apart, refused as before.
thickness_case("issue363_thickness001_bottom_out_join", issue363, 3, +1.0, "pass", 6496.7206,
               False, 2)
thickness_case("issue363_thickness001_bottom_in_join", issue363, 3, -1.0, "pass", 5933.2689,
               False, 2)
thickness_case("issue363_thickness001_groove_out_join", issue363, 4, +1.0, "pass", 5491.6348,
               False, 2)
thickness_case("issue363_thickness001_groove_in_join", issue363, 4, -1.0, "pass", 4891.6354,
               False, 2)
# The top removed at 1: the chamfer's piece from the side's offset up to the
# top's plane, 14.41 to 15, lies only in part on its offset, 14.71 to 15.71,
# and was dropped as off it (sec 46).
thickness_case("issue363_thickness001_top_out_join", issue363, 6, +1.0, "pass", 5071.2208,
               False, 2)
thickness_case("issue363_thickness001_top_out_half_join", issue363, 6, +0.5, "pass", 2471.8739,
               False, 2)
thickness_case("issue363_thickness001_top_in_join", issue363, 6, -1.0, "pass", 4576.7300,
               False, 2)
# The Intersection join on #363's cylinder with a square step cut off its
# side instead of the groove (x < -10.062591, z < 10.062591), 1 in or out: with
# any face removed it was refused or invalid, upstream too. The side meets the
# step's wall in two edges apart and their offsets were intersected once (as
# the Arc join did before #363's first fix); the side's section with the
# bottom, a whole circle, closed a piece of the side's offset and of the
# bottom's (or of a removed bottom's rim) under the step, off the face. The
# volumes are exact: the solid less its offset by 1 with sharp corners, open
# through the face removed.
_step = Part.makeCylinder(25.807914, 14.0).cut(
    Part.makeBox(60 - 10.062591, 120, 10.062591 + 1, App.Vector(-60, -60, -1)))
_step_flat = [i + 1 for i, f in enumerate(_step.Faces) if f.Surface.TypeId == "Part::GeomPlane"]
_step_z = {i: _step.Faces[i - 1].CenterOfMass.z for i in _step_flat}
_step_top = max(_step_flat, key=lambda i: _step_z[i])
_step_bottom = min(_step_flat, key=lambda i: _step_z[i])
_step_ceiling = [i for i in _step_flat if abs(_step.Faces[i - 1].BoundBox.ZLength) < 1e-6
                 and abs(_step_z[i] - 10.062591) < 1e-6][0]
_step_wall = [i for i in _step_flat if _step.Faces[i - 1].BoundBox.ZLength > 1][0]
thickness_case("step_top_in_join", _step, _step_top, -1.0, "pass", 4028.4994, False, 2)
thickness_case("step_wall_in_join", _step, _step_wall, -1.0, "pass", 5501.2992, False, 2)
thickness_case("step_ceiling_in_join", _step, _step_ceiling, -1.0, "pass", 5434.6552, False, 2)
thickness_case("step_bottom_in_join", _step, _step_bottom, -1.0, "pass", 4555.7822, False, 2)
thickness_case("step_top_out_join", _step, _step_top, +1.0, "pass", 4443.8934, False, 2)
thickness_case("step_wall_out_join", _step, _step_wall, +1.0, "pass", 6205.8133, False, 2)
thickness_case("step_ceiling_out_join", _step, _step_ceiling, +1.0, "pass", 6148.6061, False, 2)
thickness_case("step_bottom_out_join", _step, _step_bottom, +1.0, "pass", 4996.9311, False, 2)
# The same cylinder with a square slot across its end (|x| < 10.062591,
# z < 10.062591), the Intersection join (sec 46): offset whole a solid of
# two faces, the rest dropped; a face removed refused or invalid, upstream
# too. The bottoms' and the side's sections, as Thickness001's; the ceiling
# removed meets the side at both ends of the slot, its section with the
# side's offset the whole circle, and the arc across the left bottom made a
# face over it (inward valid and wrong, 9476.6104 at 1). The volumes by
# hand: the offset with the removed face left in place, less the input or
# taken from it. The side, refused here, is made in sec 54; the left wall
# removed inward, refused here, is made in sec 48.
_slot = Part.makeCylinder(25.807914, 14.0).cut(
    Part.makeBox(2 * 10.062591, 120, 10.062591 + 1, App.Vector(-10.062591, -60, -1)))
_slot_flat = [i + 1 for i, f in enumerate(_slot.Faces) if f.Surface.TypeId == "Part::GeomPlane"]
_slot_c = {i: _slot.Faces[i - 1].CenterOfMass for i in _slot_flat}
_slot_top = max(_slot_flat, key=lambda i: _slot_c[i].z)
_slot_ceiling = [i for i in _slot_flat if abs(_slot_c[i].z - 10.062591) < 1e-6
                 and _slot.Faces[i - 1].BoundBox.ZLength < 1e-6][0]
_slot_right_wall = [i for i in _slot_flat if _slot.Faces[i - 1].BoundBox.ZLength > 1
                    and _slot_c[i].x > 0][0]
_slot_right_bottom = [i for i in _slot_flat if abs(_slot_c[i].z) < 1e-6 and _slot_c[i].x > 0][0]
_slot_left_wall = [i for i in _slot_flat if _slot.Faces[i - 1].BoundBox.ZLength > 1
                   and _slot_c[i].x < 0][0]
thickness_case("slot_top_out_join", _slot, _slot_top, +1.0, "pass", 5164.2676, False, 2)
thickness_case("slot_top_in_join", _slot, _slot_top, -1.0, "pass", 4646.5050, False, 2)
thickness_case("slot_ceiling_out_join", _slot, _slot_ceiling, +1.0, "pass", 6469.0622, False, 2)
thickness_case("slot_ceiling_in_join", _slot, _slot_ceiling, -1.0, "pass", 5519.7372, False, 2)
thickness_case("slot_wall_out_join", _slot, _slot_right_wall, +1.0, "pass", 6918.0336, False, 2)
thickness_case("slot_wall_in_join", _slot, _slot_right_wall, -1.0, "pass", 6128.2407, False, 2)
thickness_case("slot_bottom_out_join", _slot, _slot_right_bottom, +1.0, "pass", 6769.6207, False,
               2)
thickness_case("slot_bottom_in_join", _slot, _slot_right_bottom, -1.0, "pass", 6143.3274, False,
               2)
# The left wall removed inward (sec 48): the side's offset comes in two
# pieces, the second holding the lip's edges, and only the first took the
# lip's cuts (MakeFaces) -- refused. The right wall's mirror, to the digit.
thickness_case("slot_left_wall_in_join", _slot, _slot_left_wall, -1.0, "pass", 6128.2407, False,
               2)
thickness_case("slot_left_wall_in_half_join", _slot, _slot_left_wall, -0.5, "pass", 3160.6653,
               False, 2)
# The side removed, the Intersection join (sec 54): refused, in and out, the
# step and the slot alike. The bottom's offset meets the side's cylinder in
# a whole circle, which both of the bottom's arcs (the side's seam splits
# them) were given as one compound: stored on the side, it was looked for on
# the side's enlarged copy, and the corner of the circle with the wall's
# section was not intersected. Outward the circle, starting at the seam, was
# then trimmed to the arc under the step, between the wall's two crossings,
# not the one round the other way. The volumes are exact and the solids too
# (nil boolean difference both ways): the profile's offset with sharp
# corners, extruded across, inside the side's cylinder, less the input or
# taken from it. Two solids each: the top's is apart from the rest.
_step_side = [i + 1 for i, f in enumerate(_step.Faces)
              if f.Surface.TypeId == "Part::GeomCylinder"][0]
_slot_side = [i + 1 for i, f in enumerate(_slot.Faces)
              if f.Surface.TypeId == "Part::GeomCylinder"][0]
# The top's plate is the disk under it, pi r^2 times the thickness.
for _tag, _shape, _side, _vols in (("step", _step, _step_side,
                                    (2566.3058, 1284.2815, 2574.8315, 1286.4121)),
                                   ("slot", _slot, _slot_side,
                                    (3057.2102, 1526.5977, 3040.1587, 1522.3365))):
    for _sfx, _o, _v in zip(("out", "out_half", "in", "in_half"), (1.0, 0.5, -1.0, -0.5), _vols):
        pieces_case("%s_side_%s_join" % (_tag, _sfx), _shape, [_side], _o,
                    [_v, 2092.4528 * abs(_o)], False, 2)

# #521: the issue's Connect -- a box 10 with a cylinder r 2 h 10 at its corner,
# fused and refined (models/issue521_connect.brep): faces 1 x = 10, 2 y = 10,
# 3 y = 0, 4 the cylinder, 5 x = 0, 6 the top, 7 the bottom. Its Thickness,
# -0.5, the Intersection join, intersection on, the top removed (Face6), was
# refused, and so was any face removed but the walls beside the cylinder; the
# wall x = 0 removed was valid and wrong (315.4663). The cylinder's offset,
# extended a tenth of the quarter it lacks, did not reach the walls' offsets.
# The wall y = 0 removed, at the end of the cylinder's seam, was invalid with
# either join: the cylinder is left-handed, its face reversed, and its edge
# there closed on it (two pcurves); rebuilt with that edge cut, it took the
# other pcurve and became the quarter inside the box.
def issue521_connect():
    shape = Part.Shape()
    shape.importBrep(os.path.join(MODELS, "issue521_connect.brep"))
    return shape


issue521 = issue521_connect()
thickness_case("issue521_connect_top_in_join", issue521, 6, -0.5, "pass", 262.7776, True, 2)
thickness_case("issue521_connect_bottom_in_join", issue521, 7, -0.5, "pass", 262.7776, True, 2)
thickness_case("issue521_connect_wall_x10_in_join", issue521, 1, -0.5, "pass", 266.0392, True, 2)
thickness_case("issue521_connect_wall_y10_in_join", issue521, 2, -0.5, "pass", 266.0392, True, 2)
thickness_case("issue521_connect_wall_x0_in_join", issue521, 5, -0.5, "pass", 270.4120, True, 2)
thickness_case("issue521_connect_wall_y0_in_join", issue521, 3, -0.5, "pass", 270.4120, True, 2)
thickness_case("issue521_connect_wall_y0_in", issue521, 3, -0.5, "pass", 269.8020)
# Sec 45: the cylinder removed (Face4), inward: invalid with the Arc join (990,
# the inner walls run on across the cylinder), refused with the Intersection
# join. The walls' offsets cross the three-quarter cylinder past its ends, by
# the angle whose sine is the thickness over its radius (14.5 degrees at
# 0.5), and the cylinder taken a tenth of the free quarter round (9) met them
# on the far side; the cylinder's edge at 2 pi, closed, cut into pieces that
# kept both pcurves and made its lips a periodic search (ten faces over each
# other); at 1 the lips span 330 degrees, past nine tenths of a turn; and with
# the Intersection join the inner top's section, past 2 pi, missed that edge
# read at 0. By hand: the box less the hollow 9 high over its inner square
# and the disc, 264.8641 at 0.5, 484.2380 at 1, either join.
thickness_case("issue521_connect_cylinder_in", issue521, 4, -0.5, "pass", 264.8641)
thickness_case("issue521_connect_cylinder_in_1", issue521, 4, -1.0, "pass", 484.2380)
thickness_case("issue521_connect_cylinder_in_join", issue521, 4, -0.5, "pass", 264.8641, True, 2)
thickness_case("issue521_connect_cylinder_in_1_join", issue521, 4, -1.0, "pass", 484.2380, True, 2)
# Outward (sec 50): the cylinder's edge at 2 pi, closed on it and the
# input's own, is used by it once, reaching the pcurve at 2 pi only; taken for
# a seam of the lips, they came out inside out (invalid, both joins). By hand:
# the box grown with sharp or rounded edges, with the disc left in place.
thickness_case("issue521_connect_cylinder_out", issue521, 4, +0.5, "pass", 310.0678)
thickness_case("issue521_connect_cylinder_out_1", issue521, 4, +1.0, "pass", 664.0403)
thickness_case("issue521_connect_cylinder_out_join", issue521, 4, +0.5, "pass", 315.9061, True, 2)
thickness_case("issue521_connect_cylinder_out_1_join", issue521, 4, +1.0, "pass", 688.9322, True, 2)


def grooved_box(groove_r):
    """#363's groove across the bottom of a box 2 R square and 14 high, R
    25.807914: the groove two quarter cylinders, the seam at its top."""
    R = 25.807914
    box = Part.makeBox(2 * R, 2 * R, 14.0, App.Vector(-R, -R, 0))
    groove = Part.makeCylinder(groove_r, 120, App.Vector(0, -60, 0), App.Vector(0, 1, 0))
    return box.cut(groove)


def groove_quarters(shape):
    """1-based indices of the groove's two quarter cylinders (their axis along
    y, not a grooved cylinder's side), x < 0 first"""
    cyl = [i + 1 for i, f in enumerate(shape.Faces) if f.Surface.TypeId == "Part::GeomCylinder"
           and abs(abs(f.Surface.Axis.y) - 1) < 1e-9]
    return sorted(cyl, key=lambda i: shape.Faces[i - 1].CenterOfMass.x)


# One quarter of the groove removed, outward (secs 50, 51): the kept
# quarter's offset goes on a thickness into the removed one, the tangent
# caps' strip, before its wall. The edge where the quarters meet is closed on
# the cylinder, each quarter reaching one of its pcurves; taken for a seam
# the right quarter came out invalid (sec 50). The left, its offset face
# reversed, was walked with the edge's other pcurve: the strip and the face
# beyond it came out one face, invalid (sec 51). By hand, the Intersection
# join: the offset with the removed quarter stepped at x = 0 (8159.5179 at 1,
# 3958.0416 at 0.5), plus the strip between the groove and the kept
# quarter's offset, the integral of sqrt(r^2 - x^2) - (r - t) over 0..t times
# the groove's length 2 R + 2 t (52.7265, 13.0450). The Arc join measured,
# the same on both sides.
_bg10 = grooved_box(10.062591)
_bg10_left, _bg10_right = groove_quarters(_bg10)
for _side, _f in (("left", _bg10_left), ("right", _bg10_right)):
    thickness_case("issue363_box_groove10_%s_out" % _side, _bg10, _f, +1.0, "pass", 8085.1319)
    thickness_case("issue363_box_groove10_%s_out_half" % _side, _bg10, _f, +0.5, "pass", 3940.0897)
    thickness_case("issue363_box_groove10_%s_out_join" % _side, _bg10, _f, +1.0, "pass", 8212.2444,
                   False, 2)
    thickness_case("issue363_box_groove10_%s_out_half_join" % _side, _bg10, _f, +0.5, "pass",
                   3971.0866, False, 2)
# The groove's quarter removed from the cylinder, the Intersection join (sec
# 52): refused both ways. The strip's ends meet the side, a cylinder: their
# lines have no pcurve on it and were given no type, and the strip was
# intersected with the side by neither; then, typed, the strip grown across
# the shape met the side's offset in one circle, all of it the one end's,
# the other end's none. By hand, as on the box: the offset with the removed
# quarter stepped at x = 0, plus outward the strip between the kept quarter's
# tangent plane at the apex, offset, and the removed quarter, x in 0..t,
# inside the side's offset, less inward the band between the removed quarter
# and that plane; with the chamfer's offset r + z <= R + 14 + o sqrt 2.
_g10_left, _g10_right = groove_quarters(_g10)
for _side, _f in (("left", _g10_left), ("right", _g10_right)):
    for _sfx, _o, _v in (("out", +1.0, 6335.8399), ("in", -1.0, 5589.2394),
                         ("out_half", +0.5, 3058.4144), ("in_half", -0.5, 2872.1103)):
        thickness_case("issue363_groove10_%s_%s_join" % (_side, _sfx), _g10, _f, _o, "pass", _v,
                       False, 2)
_g5_left = groove_quarters(_g5)[0]
thickness_case("issue363_groove5_left_out_join", _g5, _g5_left, +1.0, "pass", 6702.6587, False, 2)
thickness_case("issue363_groove5_left_in_join", _g5, _g5_left, -1.0, "pass", 5950.5199, False, 2)
_g10c_left = groove_quarters(_g10c)[0]
thickness_case("issue363_groove10_chamfer_left_out_join", _g10c, _g10c_left, +1.0, "pass",
               6373.5557, False, 2)
thickness_case("issue363_groove10_chamfer_left_in_join", _g10c, _g10c_left, -1.0, "pass",
               5681.5203, False, 2)
# The groove's quarter removed from the cylinder outward, the Arc join (sec
# 53): refused. The side's offset, rebuilt beside the removed quarter, and the
# tube round its edge with the kept quarter held that edge in two copies; and
# the tube round the crown has its edge on the removed quarter crossing the
# quarter's edge with the side 0.019 short of its end, where the cap's loop
# had no vertex. By booleans, in sec 6's design: the input offset by the ball,
# the kept faces' offsets stretched to the removed quarter's cylinder, less
# the input and the removed quarter's side of that cylinder, plus the tube
# round the crown and an eighth of a ball at each of its ends.
for _shape, _tag, _vols in ((_g10, "groove10", (6238.2052, 3034.5634)),
                            (_g5, "groove5", (6605.4533, 3216.9085)),
                            (_g10c, "groove10_chamfer", (6304.7451, 3067.6649))):
    for _side, _f in zip(("left", "right"), groove_quarters(_shape)):
        for _sfx, _o, _v in (("out", +1.0, _vols[0]), ("out_half", +0.5, _vols[1])):
            thickness_case("issue363_%s_%s_%s" % (_tag, _side, _sfx), _shape, _f, _o, "pass", _v)
# The grooved cylinders' side removed, the Intersection join (sec 55):
# refused. Each groove quarter's offset is the other's surface, and its
# section with the side, split where the quarters meet, runs on over the
# other's: never trimmed (sec 47's trim was for an edge between two kept
# faces), and ordering the empty set of it found on the side's copy threw.
# The volumes are exact and the solids too (nil boolean difference both
# ways): the profile's offset with sharp corners, widened past the side,
# extruded across, inside the side's cylinder; the top's (and chamfer's)
# likewise revolved. Two solids each: the top's is apart from the rest.
def side_face(shape):
    return [i + 1 for i, f in enumerate(shape.Faces) if f.Surface.TypeId == "Part::GeomCylinder"
            and abs(f.Surface.Radius - 25.807914) < 1e-6][0]


for _shape, _tag, _vols in (
        (_g10, "groove10", ((2674.0809, 2092.4528), (1330.3737, 1046.2264),
                            (2626.3101, 2092.4528), (1318.4968, 1046.2264))),
        (_g5, "groove5", ((2409.5300, 2092.4528), (1197.4376, 1046.2264),
                          (2363.0471, 2092.4528), (1186.0962, 1046.2264))),
        (_g10c, "groove10_chamfer", ((2674.0809, 2144.8725), (1330.3737, 1075.8071),
                                     (2626.3101, 2171.6161), (1318.4968, 1082.4930))),
        (issue363, "thickness001", ((2674.0809, 2144.8725), (1330.3738, 1075.8071),
                                    (2626.3101, 2171.6161), (1318.4968, 1082.4930)))):
    for _sfx, _o, _v in zip(("out", "out_half", "in", "in_half"), (1.0, 0.5, -1.0, -0.5), _vols):
        pieces_case("issue363_%s_side_%s_join" % (_tag, _sfx), _shape, [side_face(_shape)], _o,
                    list(_v), False, 2)
# The step with its ceiling removed, the Arc join: refused inward, inside out
# outward (-12745.7787). The ceiling's edge with the side, an arc of 137
# degrees, was stretched into a whole circle, which cut the side's offset
# all the way round; the ceiling's rim became a disc.
thickness_case("step_ceiling_in", _step, _step_ceiling, -1.0, "pass", 5434.6552)
thickness_case("step_ceiling_out", _step, _step_ceiling, +1.0, "pass", 6078.0044)


def offset_case(name, shape, value, expect, ref, join=0, inter=False, exact=True):
    """makeOffsetShape (Skin, join Arc unless given) of the whole shape.

    expect='pass':  a valid result whose area (a shell, a face) or volume
                    (a solid) is ref; with exact, the points inside each of
                    its faces at |value| from the input's faces, to 1e-4 --
                    the offset of the faces, of their edges and of their
                    vertices is at that distance, and nothing else is.
    expect='xfail': known broken (see README.md).
    """
    try:
        r = shape.makeOffsetShape(value, 1e-7, inter, False, 0, join)
        problems = []
        if not r.isValid():
            problems.append("invalid")
        else:
            got = r.Volume if r.Solids else r.Area
            if abs(got - ref) > RELTOL * abs(ref):
                problems.append("%s %.4f != %.4f" % ("volume" if r.Solids else "area", got, ref))
            if exact:
                faces = Part.Compound(shape.Faces)
                worst = 0.0
                for f in r.Faces:
                    u0, u1, v0, v1 = f.ParameterRange
                    for i in range(1, 6):
                        for j in range(1, 6):
                            p = f.valueAt(u0 + (u1 - u0) * i / 6.0, v0 + (v1 - v0) * j / 6.0)
                            if f.isInside(p, 1e-6, True):
                                d = faces.distToShape(Part.Vertex(p))[0]
                                worst = max(worst, abs(d - abs(value)))
                if worst > 1e-4:
                    problems.append("a point %.4g off the offset distance" % worst)
        ok = not problems
        detail = "; ".join(problems) if problems else "%s=%.4f" % (
            "vol" if r.Solids else "area", r.Volume if r.Solids else r.Area)
    except Exception as e:
        ok = False
        detail = "EXCEPTION " + str(e).strip().splitlines()[-1]
    report(name, ok, expect == "xfail", detail)


def issue346_profile(cx, solid=False):
    """#346's Revolve: a line from (37.71, 51.19) to (30, 42) and an arc
    centred (cx, -20.08) on to the axis, turned about y; the arc's centre off
    the axis makes its end a point: a dimple (cx > 0, the meridian reaching
    the axis going back down) or a peak (cx < 0). With solid, closed by the
    axis and a disc at the top."""
    cy = -20.083431642721106
    a = App.Vector(37.713451316238469, 51.192533317427738, 0)
    b = App.Vector(30, 42, 0)
    r = math.hypot(30 - cx, 42 - cy)
    t = App.Vector(0, cy + math.sqrt(r * r - cx * cx), 0)
    am = 0.5 * (math.atan2(42 - cy, 30 - cx) + math.atan2(t.y - cy, -cx))
    m = App.Vector(cx + r * math.cos(am), cy + r * math.sin(am), 0)
    edges = [Part.LineSegment(a, b).toShape(), Part.Arc(b, m, t).toShape()]
    if solid:
        c = App.Vector(0, a.y, 0)
        edges += [Part.LineSegment(t, c).toShape(), Part.LineSegment(c, a).toShape()]
        return Part.Face(Part.Wire(edges)).revolve(App.Vector(), App.Vector(0, 1, 0), 360)
    return Part.Wire(edges).revolve(App.Vector(), App.Vector(0, 1, 0), 360)


# #346: the issue's Revolve (a shell, its dome's top a dimple 0.9 degrees
# deep), offset by -2 with the Arc join: "Unknown OCC exception" -- a
# projection that found nothing. Inwards the offset's meridians fall short of
# the axis there, where at a peak they cross it; the gap was taken for a
# crossing and trimmed. It is left open now, for the sphere round the apex.
issue346 = Part.Shape()
issue346.importBrep(os.path.join(MODELS, "issue346_revolve.brep"))
offset_case("issue346_revolve_in", issue346, -2.0, "pass", 5966.6887)
offset_case("issue346_revolve_in_0.5", issue346, -0.5, "pass", 5626.8200)
offset_case("issue346_revolve_in_10", issue346, -10.0, "pass", 7949.8995)
offset_case("issue346_revolve_out", issue346, 2.0, "pass", 5002.0810, exact=False)
# The same apex crossed -- a peak inwards, or a dimple on a solid inwards
# (its outside the other way): the seam trimmed at the apex ran from -2e100
# to 2e100 on the face: invalid.
offset_case("issue346_peak_shell_in", issue346_profile(-1.05), -2.0, "pass", 5991.6768)
offset_case("issue346_dimple_solid_in", issue346_profile(1.05, True), -1.0, "pass", 14455.0033)
offset_case("issue346_peak_solid_in", issue346_profile(-1.05, True), -0.5, "pass", 18078.0821)
thickness_case("issue346_dimple_solid_thick", issue346_profile(1.05, True), 3, -1.0, "pass", 5287.5411)
thickness_case("issue346_peak_solid_thick", issue346_profile(-1.05, True), 3, -0.5, "pass", 2712.9873)
# Sec 43: with the Intersection join the dimple was refused inwards, and
# outwards the dome's offset ran on through the axis (area 6965.7364, valid
# and wrong). Its apex is left open for the sphere too now, as with the Arc
# join. Inwards the rim is a sharp corner, past |value| from the input.
offset_case("issue346_revolve_in_join", issue346, -2.0, "pass", 6053.7243, join=2, exact=False)
offset_case("issue346_revolve_in_0.5_join", issue346, -0.5, "pass", 5648.2105, join=2, exact=False)
offset_case("issue346_revolve_out_join", issue346, 2.0, "pass", 5002.0869, join=2, exact=False)
# Thickness001's base and the slotted cylinder offset whole with the
# Intersection join (sec 46, cases with their thicknesses above): outward the
# volumes by hand, the corners square, so the faces' points are not all at
# the offset distance from the input's.
offset_case("issue363_thickness001_offset_out_join", issue363, 1.0, "pass", 30406.3251, 2,
            exact=False)
offset_case("issue363_thickness001_offset_out_half_join", issue363, 0.5, "pass", 26730.8567, 2,
            exact=False)
offset_case("issue363_thickness001_offset_in_join", issue363, -1.0, "pass", 16885.7222, 2)
offset_case("issue363_thickness001_offset_in_half_join", issue363, -0.5, "pass", 19976.4777, 2)
offset_case("slot_offset_out_join", _slot, 1.0, "pass", 26534.8013, 2, exact=False)
offset_case("slot_offset_in_join", _slot, -1.0, "pass", 12532.8398, 2)
offset_case("issue363_groove10_offset_out_join", _g10, 1.0, "pass", 28356.1872, 2, exact=False)
offset_case("issue363_groove10_offset_in_join", _g10, -1.0, "pass", 14965.5810, 2)
offset_case("issue363_groove5_offset_out_join", _g5, 1.0, "pass", 34357.3848, 2, exact=False)
offset_case("issue363_groove5_offset_in_join", _g5, -1.0, "pass", 21003.0681, 2)
offset_case("issue363_groove10_chamfer_offset_out_join", _g10c, 1.0, "pass", 30406.3251, 2,
            exact=False)
# Thickened with the cone removed, the Intersection join: refused, or a throw.
thickness_case("issue346_revolve_thick_out_join", issue346, 1, 2.0, "pass", 6198.1628, False, 2)
thickness_case("issue346_revolve_thick_in_join", issue346, 1, -1.0, "pass", 2896.5118, False, 2)
# Sec 44: the same apex made otherwise than the issue's file, the Intersection
# join. The dome's offset is a B-spline closed in u and not periodic, and
# BRepAlgo_Loop walked its face by angle, a seam's two sides taken for one:
# invalid (the dimpled and peaked shells), or with nowhere to go. And at a
# peak the dome's offset is extended to the axis by an approximation that ran
# round a loop 1.3e-3 across there, taken for an open apex and closed by a
# sphere the dome's edge did not lie on (the dimpled solid outward, its top a
# peak of the solid; valid and 7.6 off before sec 43).
offset_case("issue346_dimple_shell_out_join", issue346_profile(1.05), 1.0, "pass", 5255.6140,
            join=2, exact=False)
offset_case("issue346_dimple_shell_in_join", issue346_profile(1.05), -1.0, "pass", 5782.0144,
            join=2, exact=False)
offset_case("issue346_peak_shell_out_join", issue346_profile(-1.05), 1.0, "pass", 5278.6022,
            join=2, exact=False)
offset_case("issue346_peak_shell_in_join", issue346_profile(-1.05), -1.0, "pass", 5810.5123,
            join=2, exact=False)
offset_case("issue346_dimple_solid_out_join", issue346_profile(1.05, True), 1.0, "pass",
            34447.9224, join=2, exact=False)
offset_case("issue346_dimple_solid_in_join", issue346_profile(1.05, True), -1.0, "pass",
            14455.0033, join=2, exact=False)
thickness_case("issue346_dimple_solid_thick_out_join", issue346_profile(1.05, True), 3, 1.0,
               "pass", 5749.7112, False, 2)
# Sec 56: thickened with the cone removed, the Arc join: refused, and the
# sphere's dome valid and wrong (14436.7916 at 1). The dome's rim, a whole
# circle, takes the section of its offset with the cone by orientation alone,
# and Inter3D gave it the wrong way round: the rim ran the same way as the
# apex's edge, the face was unorientable, and healed into one of tolerance
# 1.5e3. By booleans: the meridian and its mirror run on past the rim, the
# region toward the cone offset in 2D, the band revolved, inside the cone;
# inwards to the digit, outwards the fork's 2e-6 over it (the rim's corner on
# the cone 5e-4 off, both joins: the dome's offset stretched past its rim).
for _tag, _shape, _vols in (
        ("revolve", issue346, (3030.5493, 1498.3352, 2896.5118, 1464.8258)),
        ("peak_shell", issue346_profile(-1.05), (3056.3047, 1511.2079, 2922.2257, 1477.6882)),
        ("sphere_shell", issue346_profile(0.0), (3043.1491, 1504.6350, 2909.1096, 1471.1251)),
        ("steep_peak_shell", issue346_profile(-3.0), (3082.1592, 1524.1143, 2947.9117,
                                                      1490.5524))):
    for _sfx, _o, _v in zip(("out", "out_half", "in", "in_half"), (1.0, 0.5, -1.0, -0.5), _vols):
        thickness_case("issue346_%s_thick_%s" % (_tag, _sfx), _shape, 1, _o, "pass", _v)


def revolve_rim_corner_case(name, shape, value, join, fix_level, within):
    """The cone of #346's shell removed, `value` outward: the dome's offset
    meets the cone's surface on a circle, its corner in the meridian plane
    z = 0 where the offset meridian (the dome's arc, its radius grown by
    `value`) crosses the cone's line. Passes if a vertex of the result lies
    within `within` of that point, at the fork's offset fix level
    `fix_level`."""
    previous = set_offset_fix_level(fix_level)
    try:
        cone, dome = shape.Faces[0].Surface, shape.Faces[1]
        arc = [e.Curve for e in dome.Edges if not e.Degenerated and abs(e.Curve.Axis.z) > 0.9][0]
        cx, cy, r = arc.Center.x, arc.Center.y, arc.Radius + value
        k, y0 = math.tan(abs(cone.SemiAngle)), cone.Apex.y
        f = lambda y: ((y - y0) * k - cx) ** 2 + (y - cy) ** 2 - r * r
        lo, hi = 38.0, 46.0
        for _ in range(200):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if (f(lo) > 0) == (f(mid) > 0) else (lo, mid)
        corner = App.Vector((lo - y0) * k, lo, 0)
        res = shape.makeThickness([shape.Faces[0]], value, 1e-7, False, False, 0, join)
        d = min((v.Point - corner).Length for v in res.Vertexes)
        ok = res.isValid() and d <= within
        detail = "corner off %.2e" % d
    except Exception as e:
        ok = False
        detail = "EXCEPTION " + str(e).strip().splitlines()[-1]
    finally:
        set_offset_fix_level(previous)
    report(name, ok, False, detail)


# Sec 57: outwards the corner lay 5e-4 off along the cone, with both joins,
# under a vertex tolerance of 2e-7: the dome's offset stretched past its rim
# by GeomLib as a B-spline, its meridian off the circle. From the fork's
# offset fix level 2 a revolution whose meridian is a piece of a conic or a
# line is trimmed wider on that curve -- not past a circle's origin, where
# the revolution's copy of its meridian would take the range into the next
# period (the profiles built here start there, and stay as they were).
revolve_rim_corner_case("issue346_revolve_rim_corner_out_level2", issue346, 1.0, 0, 2, 1e-6)
revolve_rim_corner_case("issue346_revolve_rim_corner_out_join_level2", issue346, 1.0, 2, 2, 1e-6)
revolve_rim_corner_case("issue346_revolve_rim_corner_out_half_level2", issue346, 0.5, 0, 2, 1e-6)
revolve_rim_corner_case("issue346_revolve_rim_corner_out_level0", issue346, 1.0, 0, 0, 1e-3)
# Sec 58: the peaks inward with the Intersection join: refused, or valid
# and wrong (8525.0624 for 2947.9117). The dome's offset is cut where its
# meridian crosses the axis, short of its basis's apex, and was stretched
# past the apex: the meridian turned back up across the axis and the face
# was never trimmed. The Arc join's volumes, the boolean ones (sec 56).
for _tag, _shape, _vols in (("peak_shell", issue346_profile(-1.05), (2922.2257, 1477.6882)),
                            ("steep_peak_shell", issue346_profile(-3.0), (2947.9117, 1490.5524))):
    for _sfx, _o, _v in zip(("in_join", "in_half_join"), (-1.0, -0.5), _vols):
        thickness_case("issue346_%s_thick_%s" % (_tag, _sfx), _shape, 1, _o, "pass", _v, False, 2)


# Sec 59: #346's shell with its dome removed, inward: the cone's offset never
# met the dome and was dropped as hanging, the dome's own image all that was
# left, and the solid glued from it was the shell itself (invalid,
# -15929.7133). Outward it was refused. With the dome gone the cone's top
# edge is free and no removed face covers it -- a cup with its bottom
# removed, refused as ever: refused now inward too.
for _sfx, _o, _j in (("in", -1.0, 0), ("in_half", -0.5, 0), ("in_join", -1.0, 2),
                     ("in_half_join", -0.5, 2)):
    refused_case("issue346_dome_removed_%s_refused" % _sfx, issue346, [2], _o, False, _j)


def apex_case(name, shape, value, join, fix_level, ref, thick=True, sphere=False, crossings=None):
    """#346's shell, its cone removed (thick) or offset whole, `value`, at the
    fork's offset fix level `fix_level`: a valid result, its volume (area)
    `ref` to 2e-4, a sphere round the apex if `sphere`, none if not, and the
    axis reached by the dome (thick) and its offset, or by `crossings` faces:
    an offset taken past the axis and a sphere over its end reach it both."""
    previous = set_offset_fix_level(fix_level)
    try:
        if thick:
            r = shape.makeThickness([shape.Faces[0]], value, 1e-7, False, False, 0, join)
        else:
            r = shape.makeOffsetShape(value, 1e-7, False, False, 0, join)
        got = r.Volume if thick else r.Area
        spheres = len([f for f in r.Faces if f.Surface.TypeId == "Part::GeomSphere"])
        axis = Part.LineSegment(App.Vector(0, 30, 0), App.Vector(0, 60, 0)).toShape()
        hits = len([f for f in r.Faces if f.distToShape(axis)[0] < 1e-6])
        problems = []
        if not r.isValid():
            problems.append("invalid")
        if abs(got - ref) > 2e-4:
            problems.append("%s %.4f != %.4f" % ("volume" if thick else "area", got, ref))
        if bool(spheres) != sphere:
            problems.append("%d sphere(s)" % spheres)
        if hits != (crossings if crossings is not None else 2 if thick else 1):
            problems.append("%d faces on the axis" % hits)
        ok = not problems
        detail = "; ".join(problems) if problems else "%s=%.4f" % ("vol" if thick else "area", got)
    except Exception as e:
        ok = False
        detail = "EXCEPTION " + str(e).strip().splitlines()[-1]
    finally:
        set_offset_fix_level(previous)
    report(name, ok, False, detail)


# Sec 59: outward, a dimple's offset crosses the axis before its end -- with
# the Arc join it was cut 0.015 from the axis and closed by a sphere round the
# apex, its face crossing itself (BRepCheck passes it, BOP's argument check
# does not: a cut of the boolean reference from it gave 5519); the steeper
# dimple 3.9e-3 off. From fix level 3 the crossing is trimmed, with either
# join. The level's stretch of sec 57 reaches below a circle's origin too (the
# profiles built here start there: the rim's corner 6.6e-4 off before), and a
# peak's offset is carried to the axis on its own circle with the Intersection
# join (GeomLib's B-spline ended 9.1e-4 off, the thickness 0.042 over). Every
# value the boolean one (sec 56's for the thicknesses, sec 57's revolved
# section for the offsets), to the digit.
# At level 0 as before: the sphere, and the offset across the axis under it.
apex_case("issue346_revolve_apex_out_level0", issue346, 1.0, 0, 0, 3030.5581, sphere=True,
          crossings=3)
for _tag, _shape, _vals in (
        ("revolve", issue346, ((1.0, 0, 3030.5493), (1.0, 2, 3030.5493), (0.5, 0, 1498.3352))),
        ("steep_dimple_shell", issue346_profile(3.0),
         ((1.0, 0, 3008.6805), (1.0, 2, 3008.6805), (0.5, 0, 1487.3880), (0.5, 2, 1487.3880))),
        ("peak_shell", issue346_profile(-1.05), ((1.0, 2, 3056.3047), (0.5, 2, 1511.2079))),
        ("steep_peak_shell", issue346_profile(-3.0), ((1.0, 2, 3082.1592), (0.5, 2, 1524.1143)))):
    for _o, _j, _v in _vals:
        apex_case("issue346_%s_apex_thick_out%s%s_level3" % (
            _tag, "_half" if _o == 0.5 else "", "_join" if _j else ""), _shape, _o, _j, 3, _v)
apex_case("issue346_revolve_apex_out_level3", issue346, 1.0, 0, 3, 5255.6121, thick=False)
apex_case("issue346_steep_dimple_shell_apex_out_level3", issue346_profile(3.0), 1.0, 0, 3,
          5236.1734, thick=False)
apex_case("issue346_steep_dimple_shell_apex_in_join_level3", issue346_profile(3.0), -1.0, 2, 3,
          5758.1468, thick=False, sphere=True)
apex_case("issue346_peak_shell_apex_out_join_level3", issue346_profile(-1.05), 1.0, 2, 3,
          5278.6402, thick=False)
apex_case("issue346_steep_peak_shell_apex_out_join_level3", issue346_profile(-3.0), 1.0, 2, 3,
          5301.8746, thick=False)

# A box under a B-spline dome, the dome's four edges filleted (r 3), the
# bottom (face 4) removed, 2 inward: at each corner of the dome two fillets
# meet in a mitre and both meet the dome tangentially, and their offsets'
# section ended a hair outside one of them -- no edge, refused. The volume
# booleans give: the shape less the part above z = 0 of the offset of it
# carried down to z = -10 (../boolean/README.md, "A section's tangent end at a
# corner"). The section ends beside the corner, not at it: the offsets are
# tangent there and their section passes the corner 4 to 7e-4 to the side, the
# faces within 4e-7 of each other in between; its edge ends at the corner's
# vertex, its tolerance grown to cover it (allowed below).
_dome = Part.Shape()
_dome.importBrep(os.path.join(HERE, "..", "boolean", "models", "dome_fillet_r3.brep"))
thickness_case("dome_tangent_corner_in", _dome, 4, -2.0, "pass", 20254.4292, loose_ok=7e-4)
thickness_case("dome_tangent_corner_in_inter", _dome, 4, -2.0, "pass", 20254.4292, True,
               loose_ok=7e-4)
# The same outward: the mitre between two fillets is a crease, and its tube
# (the Arc join) closes to nothing at the dome's corner, where both fillets
# meet the dome tangentially. The fillets' offsets made a vertex each there,
# 1.8e-6 apart, so the tube's end was an edge of no length that nothing else
# shared -- refused. The volume booleans give: the part above z = 0 of the
# offset of the shape carried down to z = -10, less the shape.
thickness_case("dome_crease_fades_out", _dome, 4, 2.0, "pass", 22546.8191)
thickness_case("dome_crease_fades_out_inter", _dome, 4, 2.0, "pass", 22546.8191, True)
thickness_case("dome_crease_fades_out_1", _dome, 4, 1.0, "pass", 10990.0527)
thickness_case("dome_crease_fades_out_3", _dome, 4, 3.0, "pass", 34682.8715)
# Sec 30. The same inward with the Intersection join, which must come to the
# Arc join's solid: the edges between the walls and the fillets, B-splines,
# were given a range past the ends of their curves and came out under a
# tolerance of 1.87, and at each corner of the dome's top the end of one
# offset edge was stored on the next without a parameter on it -- refused.
# The volume booleans give as above (2 inward is dome_tangent_corner_in's).
thickness_case("dome_join_in", _dome, 4, -1.0, "pass", 10416.5477, False, 2)
thickness_case("dome_join_in_2", _dome, 4, -2.0, "pass", 20254.4292, False, 2)
# The same outward (Thickness.md sec 31): refused before. The references are the results;
# the Arc join's volume and the wedge each sharp edge gains, d^2 (tan(phi/2) - phi/2) along
# it, come to 11009.7686 and 22625.6761. Sec 31 made it from the fork's offset fix level 1
# only; what that moved in the cases made before lies within their tolerances, so it is
# made at every level (sec 32), level 0 -- a document saved before -- too.
# Sec 33: the edges between the walls and the fillets ended 0.0027 and 0.011 short of
# the corners, under tolerances that took the gap in; they reach them now. The volumes
# moved within those tolerances, from 11009.9518 and 22626.4034: the Arc join's solid
# plus the Intersection join's less it gives 11010.25 and 22628.7 for both (sec 33).
thickness_case("dome_join_out", _dome, 4, 1.0, "pass", 11010.6637, False, 2, max_gap=0.002)
thickness_case("dome_join_out_2", _dome, 4, 2.0, "pass", 22629.5034, False, 2, max_gap=0.002)
thickness_case("dome_join_out_level0", _dome, 4, 1.0, "pass", 11010.6637, False, 2, fix_level=0,
               max_gap=0.002)
# The dome itself removed, inward: it meets each fillet 2e-6 rad off tangent,
# and its edges are closed by tubes (the Arc join) -- never built, as the test
# was the angular precision, and the result came back unhollowed. Built, the
# tube's edge on the B-spline dome had no pcurve, stopped short of the dome's
# next edge at each corner, and the curve between two tubes ended a hair off
# the edges and the vertex it should end on (README.md). The volumes are the
# rule the tube follows, worked numerically to about 1e-5: the input less the
# points more than the thickness from every face kept. The mitre between the
# fillets' offsets ends up to 1e-3 off the vertex at the dome's corner, where
# the two all but touch, the vertex's tolerance grown to cover it (allowed
# below, as for the bottom removed).
# 0.5 inward the mitre ends 1.04e-3 off its vertex: the thinner, the closer to
# tangent the two offsets cross there (4.6e-4 at 2.5, 9.3e-4 at 1).
thickness_case("dome_cap_removed_in_0_5", _dome, 9, -0.5, "pass", 5536.4205, loose_ok=1.2e-3)
thickness_case("dome_cap_removed_in_1", _dome, 9, -1.0, "pass", 10903.5721, loose_ok=1e-3)
thickness_case("dome_cap_removed_in", _dome, 9, -2.0, "pass", 21141.2680, loose_ok=1e-3)
thickness_case("dome_cap_removed_in_2_5", _dome, 9, -2.5, "pass", 26016.1606, loose_ok=1e-3)
# Outward, two tubes touch at each corner of the dome, their section tangent at
# its end to the one's end and the other's edge on the dome: a corner sphere
# built there, a sliver of the section, its piece started on its own vertex,
# its end tangent past the edge, a vertex merged on some edges only (README.md).
# The same rule, the input grown; refused before.
thickness_case("dome_cap_removed_out_0_5", _dome, 9, 0.5, "pass", 5783.3829)
thickness_case("dome_cap_removed_out_1", _dome, 9, 1.0, "pass", 11891.1235)
thickness_case("dome_cap_removed_out_1_5", _dome, 9, 1.5, "pass", 18325.2355)
thickness_case("dome_cap_removed_out", _dome, 9, 2.0, "pass", 25087.2990)
thickness_case("dome_cap_removed_out_2_5", _dome, 9, 2.5, "pass", 32178.6711)
thickness_case("dome_cap_removed_out_3", _dome, 9, 3.0, "pass", 39601.1422)
thickness_case("dome_cap_removed_out_4", _dome, 9, 4.0, "pass", 55446.4475)
# The filleted dome, its dome removed, 3 and 4 inward (3 the fillets' radius):
# no answer yet. 3 came back done, invalid, the input's skin round two scraps of
# the offset, once a sliver of a section stopped throwing (README.md).
refused_case("dome_cap_removed_in_3_refused", _dome, [9], -3.0)
refused_case("dome_cap_removed_in_4_refused", _dome, [9], -4.0)


# Sec 28. A box with two adjacent top edges filleted, the bottom removed, the
# Intersection join: the fillets' offsets meet on an ellipse, and the filler
# cut that section at the ellipse's origin, where nothing else need be. At
# three corners of the four the origin is the point where the section crosses
# the line the fillet's offset shares with the wall's, and the piece beyond it
# was an edge of its own lying outside the faces: the fillet's face came back
# with a second wire walked out along it and back, and a face of no area on
# the other fillet -- invalid at the input's volume inward, refused outward.
# At the fourth the origin lies off the section. Worked out by hand: a box
# with two adjacent edges rounded at r is X*Y*Z less r^2*(1 - pi/4)*(X + Y),
# plus the overlap at the corner, the integral of (r - sqrt(r^2 - t^2))^2 for
# t from 0 to r; the skin is the outer such solid less the inner.
_mitrebox = Part.makeBox(10, 8, 6)


def _mitrebox_top(test):
    return [e for e in _mitrebox.Edges
            if abs(e.BoundBox.ZMin - 6) < 1e-9 and abs(e.BoundBox.ZMax - 6) < 1e-9
            and test(e.BoundBox)][0]


for _tag, _tests in (("x0y0", (lambda b: b.XMax < 1e-9, lambda b: b.YMax < 1e-9)),
                     ("x0y8", (lambda b: b.XMax < 1e-9, lambda b: b.YMin > 8 - 1e-9)),
                     ("x10y0", (lambda b: b.XMin > 10 - 1e-9, lambda b: b.YMax < 1e-9)),
                     ("x10y8", (lambda b: b.XMin > 10 - 1e-9, lambda b: b.YMin > 8 - 1e-9))):
    _s = _mitrebox.makeFillet(2, [_mitrebox_top(t) for t in _tests])
    _bottom = [i + 1 for i, f in enumerate(_s.Faces) if abs(f.BoundBox.ZMax) < 1e-9][0]
    thickness_case("mitrebox_%s_join_in" % _tag, _s, _bottom, -1.0, "pass", 228.2242, False, 2)
    thickness_case("mitrebox_%s_join_out" % _tag, _s, _bottom, +1.0, "pass", 334.7817, False, 2)

# Sec 29. The same box with all four top edges filleted: the top's offset,
# every edge of it tangent, met no section and was not extended, and kept the
# edges it was made with, while the fillets' faces were extended, cut and
# rebuilt with new ones along the same lines -- the shell had edges only one
# face held, and the thickness was refused both ways. Worked out by hand as
# sec 28's, the four sides rounded: X*Y*Z less r^2*(1 - pi/4)*(2X + 2Y), plus
# the overlap at each of the four corners.
_roundtop = _mitrebox.makeFillet(2, [e for e in _mitrebox.Edges
                                     if abs(e.BoundBox.ZMin - 6) < 1e-9
                                     and abs(e.BoundBox.ZMax - 6) < 1e-9])
_bottom = [i + 1 for i, f in enumerate(_roundtop.Faces) if abs(f.BoundBox.ZMax) < 1e-9][0]
thickness_case("roundtop_join_in", _roundtop, _bottom, -1.0, "pass", 217.7906, False, 2)
thickness_case("roundtop_join_out", _roundtop, _bottom, +1.0, "pass", 313.2065, False, 2)

# Sec 77. The same box with its top removed, the Arc join: outward it was an
# invalid solid at any thickness, of the right volume. The two fillets meet in
# a mitre, a sharp edge that fades out at the corner of the top, where both
# fillets' normals are the top's; the tube round it closes to a point there,
# between the ends of the two fillets' offset edges -- two vertices at one
# point. Its end was an edge of no length that was not flagged degenerated,
# the loops dropped it with the vertex they merged away, and the tube's wire
# stayed open at its pole (BRepCheck_UnorientableShape, four faces). Worked
# out by hand. The box with its top edges rounded is convex, so the solid
# grown by t is its volume plus A*t + M*t^2 + 4*pi/3*t^3 (Steiner), A its area
# and M the integral of its mean curvature: half the angle times the length
# along each sharp edge -- along a mitre the angle is acos(sin^2), taken
# numerically -- and the area over 2r on the fillets. Outward the skin is
# that, less the column of height t over the top, plus the lip the tubes
# leave round it: the points of the column within t of the top's outline,
# (a + b)*pi*t^2/2 - 8*t^3/3 on a top of a by b. Inward it is the box less
# the box shrunk by t (its fillets at r - t), less the same column, plus the
# same lip.
def _roundtop_solid(x, y, z, r):
    return (x * y * (z - r) + (x - 2 * r) * (y - 2 * r) * r
            + (x + y - 4 * r) * math.pi * r * r / 2 + 8 * r ** 3 / 3)


def _roundtop_lip(x, y, r, t):
    return (x + y - 4 * r) * math.pi * t * t / 2 - 8 * t ** 3 / 3


def _mitre_curvature():
    """The integral of acos(sin(p)^2) * sqrt(1 + sin(p)^2) for p from 0 to pi/2: the
    angle between two fillets' normals along their mitre, by its length at radius 1.
    Simpson's rule in q, p = pi/2 - q^2, where the angle goes as a square root."""
    def g(q):
        p = math.pi / 2 - q * q
        return math.acos(min(1.0, math.sin(p) ** 2)) * math.sqrt(1 + math.sin(p) ** 2) * 2 * q
    n = 20000
    b = math.sqrt(math.pi / 2)
    h = b / n
    return (g(0) + g(b) + sum(g(i * h) * (4 if i % 2 else 2) for i in range(1, n))) * h / 3


def _roundtop_top_out(x, y, z, r, t):
    fillets = math.pi * r * (x + y - 4 * r) + 8 * r * r
    area = x * y + 2 * (x + y) * (z - r) + (x - 2 * r) * (y - 2 * r) + fillets
    curvature = (math.pi / 4 * (2 * (x + y) + 4 * (z - r)) + fillets / (2 * r)
                 + 2 * r * _mitre_curvature())
    return (area * t + curvature * t * t + 4 * math.pi / 3 * t ** 3
            - (x - 2 * r) * (y - 2 * r) * t + _roundtop_lip(x, y, r, t))


def _roundtop_top_in(x, y, z, r, t):
    return (_roundtop_solid(x, y, z, r) - _roundtop_solid(x - 2 * t, y - 2 * t, z - 2 * t, r - t)
            - (x - 2 * r) * (y - 2 * r) * t + _roundtop_lip(x, y, r, t))


def _roundtop_cases():
    for tag, (x, y, z), values in (("", (10.0, 8.0, 6.0), (0.5, 1.0)),
                                   ("_20x30x10", (20.0, 30.0, 10.0), (1.0, 2.0))):
        box = Part.makeBox(x, y, z)
        shape = box.makeFillet(2, [e for e in box.Edges
                                   if abs(e.BoundBox.ZMin - z) < 1e-9
                                   and abs(e.BoundBox.ZMax - z) < 1e-9])
        top = [i + 1 for i, f in enumerate(shape.Faces) if abs(f.BoundBox.ZMin - z) < 1e-9][0]
        for t in values:
            thickness_case("roundtop%s_top_out%g" % (tag, t), shape, top, t, "pass",
                           _roundtop_top_out(x, y, z, 2.0, t))
            if t < 2.0:
                thickness_case("roundtop%s_top_in%g" % (tag, t), shape, top, -t, "pass",
                               _roundtop_top_in(x, y, z, 2.0, t))


_roundtop_cases()

# Sec 78. More of the plain shapes. The box of sec 77 with a side removed
# outward: the mitre's tube ends on the removed face, its pole's edge was in
# the wire the wrong way round, and the solid was invalid (two faces
# BRepCheck_UnorientableShape). Each read by 3000 random points, in the wall
# where outside the box and nearer than the thickness to a face that stays.
def _roundtop_side_cases():
    box = Part.makeBox(20.0, 30.0, 10.0)
    shape = box.makeFillet(2, [e for e in box.Edges
                               if abs(e.BoundBox.ZMin - 10) < 1e-9
                               and abs(e.BoundBox.ZMax - 10) < 1e-9])
    long_side = [i + 1 for i, f in enumerate(shape.Faces) if abs(f.BoundBox.XMax) < 1e-9][0]
    short_side = [i + 1 for i, f in enumerate(shape.Faces) if abs(f.BoundBox.YMax) < 1e-9][0]
    for tag, face, volumes in (("long", long_side, (979.4700, 2048.0806)),
                               ("short", short_side, (1019.4700, 2128.0806))):
        for t, volume in zip((0.5, 1.0), volumes):
            thickness_case("roundtop_20x30x10_%s_side_out%g" % (tag, t), shape, face, t, "pass",
                           volume)


_roundtop_side_cases()


# A tube, 10 and 6 in radius and 12 high, its two top edges filleted at 1.
# Three faults of it. (1) The inner fillet removed 1 inward with the
# Intersection join did not return: the fillet's offset by its own radius is
# a surface with no derivative across, and a loop of the intersection's
# (IntPatch_Intersection::CheckSingularPoints) stepped by nothing along a
# boundary of no length. Refused now. (2) The outer fillet removed the same
# way is refused -- and left the tube invalid, two of its closed edges put on
# vertices of the offset's, so that every thick solid made of the same shape
# after it was invalid: the bottom removed 0.5 outward, 701.8818, among them.
# (3) Either fillet removed 1 outward with the Arc join came back valid at
# 6476.7086 and 6489.9569, the tube being 2391.1690: the two tubes that close
# the fillet's edges pass through each other, the fillet 1.57 wide. Refused
# from the fork's offset fix level 5.
def _tube_fillet():
    tube = Part.makeCylinder(10, 12).cut(Part.makeCylinder(6, 12))
    shape = tube.makeFillet(1, [e for e in tube.Edges
                                if abs(e.BoundBox.ZMin - 12) < 1e-9
                                and abs(e.BoundBox.ZMax - 12) < 1e-9])
    fillets = [i + 1 for i, f in enumerate(shape.Faces)
               if type(f.Surface).__name__ == "Toroid"]
    outer = [i for i in fillets if shape.Faces[i - 1].BoundBox.XMax > 9.5][0]
    inner = [i for i in fillets if i != outer][0]
    bottom = [i + 1 for i, f in enumerate(shape.Faces) if abs(f.BoundBox.ZMax) < 1e-9][0]
    return shape, outer, inner, bottom


def tube_fillet_input_kept(name):
    """The outer fillet removed 1 inward with the Intersection join, then the bottom 0.5
    outward of the same shape object."""
    shape, outer, inner, bottom = _tube_fillet()
    before = signature(shape)
    vertices = len(shape.Vertexes)
    try:
        shape.makeThickness([shape.Faces[outer - 1]], -1.0, 1e-7, False, False, 0, 2)
        first = "made"
    except Exception:
        first = "refused"
    problems = input_problems(shape, before)
    if len(shape.Vertexes) != vertices:
        problems.append("the shape has %d vertices for %d" % (len(shape.Vertexes), vertices))
    try:
        r = shape.makeThickness([shape.Faces[bottom - 1]], 0.5, 1e-7, False, False, 0, 0)
        if not r.isValid():
            problems.append("the next thick solid of it is invalid")
        elif abs(r.Volume - 701.8818) > RELTOL * 701.8818:
            problems.append("the next thick solid of it is %.4f for 701.8818" % r.Volume)
    except Exception as e:
        problems.append("the next thick solid of it is refused")
    report(name, not problems, False,
           "; ".join(problems) if problems else "the fillet %s, the shape as it was, 701.8818 after" % first)


def _tube_fillet_cases():
    shape, outer, inner, bottom = _tube_fillet()
    # (Refused with the Intersection join until sec 115; from level 5 it is
    # the Arc join's sealed answer, 1385.8594.)
    own_refusal_case("tube_fillet_inner_in1_join_refused", shape, [inner], -1.0, False, 2,
                     fix_level=4)
    shape, outer, inner, bottom = _tube_fillet()
    previous = set_offset_fix_level(5)
    try:
        r = shape.makeThickness([shape.Faces[inner - 1]], -1.0, 1e-7, False, False, 0, 2)
        problems = [] if r.isValid() and len(r.Shells) == 2 else ["invalid or not two shells"]
        if abs(r.Volume - 1385.8594) > RELTOL * 1385.8594:
            problems.append("vol=%.4f" % r.Volume)
        report("tube_fillet_inner_in1_join_sealed_level5", not problems, False,
               "; ".join(problems) if problems else "vol=%.4f, two shells" % r.Volume)
    except Exception as e:
        report("tube_fillet_inner_in1_join_sealed_level5", False, False,
               "EXCEPTION " + str(e).strip().splitlines()[-1][:80])
    finally:
        set_offset_fix_level(previous)
    tube_fillet_input_kept("tube_fillet_outer_in1_join_input_kept")
    shape, outer, inner, bottom = _tube_fillet()
    # (Refused at level 5 until sec 104: the two tubes close over the fillet,
    # and the answer is the sealed one.)
    _sealed_at_level5_case("tube_fillet_outer_out1_sealed", shape, outer, 1.0,
                           (shape.Volume, shape.Volume + 1686.4931))
    _sealed_at_level5_case("tube_fillet_inner_out1_sealed", shape, inner, 1.0,
                           (shape.Volume, shape.Volume + 1702.6459))
    thickness_case("tube_fillet_outer_out0.5_level5", shape, outer, 0.5, "pass", 788.1723,
                   fix_level=5)
    thickness_case("tube_fillet_inner_out0.5_level5", shape, inner, 0.5, "pass", 801.1296,
                   fix_level=5)
    # The top between the two fillets is 2 wide: 1 outward its two tubes just
    # touch, and the solid was invalid at every level; refused at level 5
    # until sec 100, which makes it without the tubes.
    top = [i + 1 for i, f in enumerate(shape.Faces) if abs(f.BoundBox.ZMin - 12) < 1e-9][0]
    thickness_case("tube_fillet_top_out0.5_level5", shape, top, 0.5, "pass", 791.6257,
                   fix_level=5)


_tube_fillet_cases()

# Sec 79. A box with edges chamfered, a face removed inward, at a corner of
# which three faces that stay meet (a side of the box with its top edges
# chamfered: the next side and two chamfers). The offsets of two of the
# three share only that vertex and must cut each other, and the Arc join
# intersects the offsets of faces across an edge only: refused, 36 runs of
# the probe's two chamfered boxes; with the Intersection join ten of the
# box with every edge chamfered were invalid. A thick solid of a shape whose every
# face is a plane, refused or invalid, is made once more with every pair of
# faces intersected. Worked out by booleans: inward the skin of a convex
# polyhedron is the polyhedron less what is left of it with every plane
# that stays moved in by the thickness.
def _polyhedron_wall_in(shape, face_index, t):
    b = shape.BoundBox
    m = b.DiagonalLength
    rest = Part.makeBox(b.XLength + 2 * m, b.YLength + 2 * m, b.ZLength + 2 * m,
                        App.Vector(b.XMin - m, b.YMin - m, b.ZMin - m))
    for i, f in enumerate(shape.Faces):
        n = f.normalAt(0, 0)
        p = f.CenterOfMass - n * (0.0 if i + 1 == face_index else t)
        u = n.cross(App.Vector(1, 0, 0))
        if u.Length < 1e-6:
            u = n.cross(App.Vector(0, 1, 0))
        u.normalize()
        w = n.cross(u)
        corners = [p + u * (4 * m) + w * (4 * m), p - u * (4 * m) + w * (4 * m),
                   p - u * (4 * m) - w * (4 * m), p + u * (4 * m) - w * (4 * m)]
        half = Part.Face(Part.makePolygon(corners + [corners[0]])).extrude(n * (-8 * m))
        rest = rest.common(half)
    return shape.Volume - rest.Volume


# Sec 80. The same boxes outward with the Arc join. Two convex edges of the
# faces that stay end at each upper corner of a removed side -- the next
# side's edge with its chamfer, and the mitre of the two chamfers -- each
# rounded by a tube; the vertex has the two tubes' ends for images, and
# where a vertex was taken to have one, the second tube was never cut by the
# removed face: refused. Worked out by booleans: the box grown by the
# thickness (its faces pushed out, a cylinder round every edge, a ball at
# every vertex), cut off at the removed face's plane, less the box.
def _polyhedron_wall_out(shape, face_index, t):
    parts = [f.extrude(f.normalAt(0, 0) * t) for f in shape.Faces]
    for e in shape.Edges:
        a, b = e.Vertexes[0].Point, e.Vertexes[1].Point
        parts.append(Part.makeCylinder(t, (b - a).Length, a, b - a))
    parts += [Part.makeSphere(t, v.Point) for v in shape.Vertexes]
    grown = shape.fuse(parts)
    f = shape.Faces[face_index - 1]
    n = f.normalAt(0, 0)
    p = f.CenterOfMass
    m = shape.BoundBox.DiagonalLength
    u = n.cross(App.Vector(1, 0, 0))
    if u.Length < 1e-6:
        u = n.cross(App.Vector(0, 1, 0))
    u.normalize()
    w = n.cross(u)
    corners = [p + u * (4 * m) + w * (4 * m), p - u * (4 * m) + w * (4 * m),
               p - u * (4 * m) - w * (4 * m), p + u * (4 * m) - w * (4 * m)]
    half = Part.Face(Part.makePolygon(corners + [corners[0]])).extrude(n * (-8 * m))
    return grown.common(half).Volume - shape.Volume


def _chamfered_box_cases():
    box = Part.makeBox(20.0, 30.0, 10.0)
    top4 = box.makeChamfer(2, [e for e in box.Edges if abs(e.BoundBox.ZMin - 10) < 1e-9
                               and abs(e.BoundBox.ZMax - 10) < 1e-9])
    every = box.makeChamfer(2, box.Edges)

    def find(shape, test):
        return [i + 1 for i, f in enumerate(shape.Faces) if test(f.BoundBox, f)][0]

    faces = (("long_side", find(top4, lambda b, f: b.XMax < 1e-9)),
             ("short_side", find(top4, lambda b, f: b.YMax < 1e-9)),
             ("long_chamfer", find(top4, lambda b, f: abs(b.ZMin - 8) < 1e-9 and b.XMax < 2 + 1e-9
                                   and b.YLength > 20)),
             ("short_chamfer", find(top4, lambda b, f: abs(b.ZMin - 8) < 1e-9
                                    and b.YMax < 2 + 1e-9 and b.XLength > 15)))
    for tag, face in faces:
        for t in (0.5, 1.0):
            if "chamfer" in tag and t == 1.0:
                # the chamfer is 2.83 wide, and the rims of the top and of the side reach
                # 1.41 into it each: nothing opens
                own_refusal_case("chamferbox_top4_%s_in1_refused" % tag, top4, [face], -1.0)
                continue
            thickness_case("chamferbox_top4_%s_in%g" % (tag, t), top4, face, -t, "pass",
                           _polyhedron_wall_in(top4, face, t))
    for tag, face in faces:
        for t in (0.5, 1.0):
            thickness_case("chamferbox_top4_%s_out%g" % (tag, t), top4, face, t, "pass",
                           _polyhedron_wall_out(top4, face, t))
    bottom = find(every, lambda b, f: b.ZMax < 1e-9)
    for t in (0.5, 1.0):
        want = _polyhedron_wall_in(every, bottom, t)
        thickness_case("chamferbox_all_bottom_in%g" % t, every, bottom, -t, "pass", want)
        # invalid before, 718.2264 and 1382.5471
        thickness_case("chamferbox_all_bottom_join_in%g" % t, every, bottom, -t, "pass", want,
                       False, 2)
    # invalid before, 4730.3015
    side = find(every, lambda b, f: b.XMax < 1e-9)
    thickness_case("chamferbox_all_long_side_join_in0.5", every, side, -0.5, "pass",
                   _polyhedron_wall_in(every, side, 0.5), False, 2)
    # A corner's facet is covered whole by the rim of a skin of 0.5: nothing opens.
    # Refused below level 5.
    corner = find(every, lambda b, f: len(f.Edges) == 3)
    own_refusal_case("chamferbox_all_corner_in0.5_refused", every, [corner], -0.5, False, 0,
                     fix_level=4)
    # Sec 97. From level 5 the part hollow with no way in is the answer (the
    # user's rule of 2026-11-20: a sealed solid is accepted where it is a
    # valid manifold): two closed shells, the part's skin whole and the
    # faces that stay moved in, by the half spaces. So is a chamfer 2.83
    # wide at 1.1, the rims of its two neighbours 1.56 each; at 1 they touch
    # along a line, and that stays refused.
    chamfer = find(every, lambda b, f: len(f.Edges) == 4 and abs(f.normalAt(0, 0).z) < 1e-9
                   and abs(abs(f.normalAt(0, 0).x) - 0.5 ** 0.5) < 1e-9)
    for tag, face, t in (("corner_in0.5", corner, 0.5), ("corner_in1", corner, 1.0),
                         ("chamfer_in1.1", chamfer, 1.1)):
        _sealed_at_level5_case("chamferbox_all_%s_sealed" % tag, every, face, -t,
                               (every.Volume,
                                every.Volume - _polyhedron_wall_in(every, face, t)))
    own_refusal_case("chamferbox_all_chamfer_in1_refused", every, [chamfer], -1.0, False, 0,
                     fix_level=5)
    # Sec 81. Outward: the facet at a corner touches a removed side at one vertex, and
    # its offset passes through the side's plane beyond the side's own corner.
    for tag, face, values in (("long_side", side, (0.5, 1.0)), ("bottom", bottom, (0.5, 1.0)),
                              ("short_side", find(every, lambda b, f: b.YMax < 1e-9), (1.0,)),
                              ("chamfer", find(every, lambda b, f: len(f.Edges) == 4
                                               and b.XMax < 2 + 1e-9 and b.ZMax < 2 + 1e-9
                                               and b.XLength > 1 and b.ZLength > 1), (0.5,)),
                              ("corner", corner, (0.5,))):
        for t in values:
            thickness_case("chamferbox_all_%s_out%g" % (tag, t), every, face, t, "pass",
                           _polyhedron_wall_out(every, face, t))


_chamfered_box_cases()


# Sec 82. The Intersection join inward on a convex polyhedron is the Arc
# join's solid: no edge is rounded, no removed face is tangent to its
# neighbour. Chamfers of 1 by 3 on a box's top edges, a side removed, and a
# hexagon with its top edges chamfered, a side removed: invalid or refused
# with the Intersection join, right with the Arc join.
def _same_join_cases():
    box = Part.makeBox(30.0, 20.0, 10.0)
    uneven = box.makeChamfer(1, 3, [e for e in box.Edges if abs(e.BoundBox.ZMin - 10) < 1e-9
                                    and abs(e.BoundBox.ZMax - 10) < 1e-9])
    hexagon = Part.Face(Part.makePolygon(
        [App.Vector(10 * math.cos(math.radians(60 * i)), 10 * math.sin(math.radians(60 * i)), 0)
         for i in range(7)])).extrude(App.Vector(0, 0, 8))
    hexagon = hexagon.makeChamfer(1.5, [e for e in hexagon.Edges
                                        if abs(e.BoundBox.ZMin - 8) < 1e-9
                                        and abs(e.BoundBox.ZMax - 8) < 1e-9])
    for tag, shape, test in (
            ("chamfer1x3_end", uneven, lambda b, f: b.XMax < 1e-9),
            ("chamfer1x3_side", uneven, lambda b, f: b.YMax < 1e-9),
            ("hexchamfer_side", hexagon, lambda b, f: b.ZMax < 6.5 + 1e-9 and b.ZMin < 1e-9
             and b.ZLength > 1 and abs(f.normalAt(0, 0).y + 1) < 1e-6)):
        face = [i + 1 for i, f in enumerate(shape.Faces) if test(f.BoundBox, f)][0]
        for t in (0.5, 1.0):
            want = _polyhedron_wall_in(shape, face, t)
            thickness_case("%s_in%g" % (tag, t), shape, face, -t, "pass", want)
            thickness_case("%s_join_in%g" % (tag, t), shape, face, -t, "pass", want, False, 2)


_same_join_cases()


# Sec 83. A chamfer face removed outward, at thicknesses where two section
# ends on the removed face fall a hair apart: chamfers of 2 by 1 at 0.5
# (refused from 0.45 to 0.55, made at 0.4 and 0.6), chamfers of 1 by 3 at
# 0.05 (refused at 0.04 and 0.05). The neighbours that were made stay as
# they were.
def _chamfer_hair_cases():
    box = Part.makeBox(30.0, 20.0, 10.0)
    top = [e for e in box.Edges if abs(e.BoundBox.ZMin - 10) < 1e-9
           and abs(e.BoundBox.ZMax - 10) < 1e-9]
    for tag, shape, values in (("chamfer2x1", box.makeChamfer(2, 1, top), (0.4, 0.45, 0.5, 0.55)),
                               ("chamfer1x3", box.makeChamfer(1, 3, top), (0.04, 0.05, 0.06))):
        chamfers = [i + 1 for i, f in enumerate(shape.Faces)
                    if f.BoundBox.ZMax > 10 - 1e-9 and f.BoundBox.ZLength > 0.5]
        by_length = sorted(chamfers, key=lambda i: shape.Faces[i - 1].Area)
        for side, face in (("short", by_length[0]), ("long", by_length[-1])):
            for t in values:
                thickness_case("%s_%s_chamfer_out%g" % (tag, side, t), shape, face, t, "pass",
                               _polyhedron_wall_out(shape, face, t))


_chamfer_hair_cases()


# Sec 84. A box with a notch across a corner, an outer face removed outward:
# refused at 1.45 and 1.46, made at 1.44 and 1.47 -- a crossing at the end
# of an elliptical section came back a period off the section's range. The
# notch is cut by a prism extruded down from the top: with one extruded up
# from the notch's floor the same box was made at every thickness, the
# crossing falling the other side of the range's end.
def _notch_box_cases():
    box = Part.makeBox(30.0, 20.0, 10.0)
    notch = Part.Face(Part.makePolygon([App.Vector(0, 0, 10), App.Vector(6, 0, 10),
                                        App.Vector(0, 9, 10), App.Vector(0, 0, 10)]))
    shape = box.cut(notch.extrude(App.Vector(0, 0, -4)))

    def find(test):
        return [i + 1 for i, f in enumerate(shape.Faces) if test(f.normalAt(0, 0), f)][0]

    for tag, face in (("side", find(lambda n, f: n.y < -0.99)),
                      ("top", find(lambda n, f: n.z > 0.99 and f.Area > 500))):
        for t in (1.4, 1.45, 1.46):
            thickness_case("notchbox_%s_out%g" % (tag, t), shape, face, t, "pass",
                           _polyhedron_wall_out(shape, face, t))


_notch_box_cases()


# Sec 85. A stadium with its top edge filleted, an end fillet removed
# outward: refused at one thickness in three. At 0.45 the intersection of
# the two tubes that close the fillet's edges threw (an angle with a vector
# of no length); at 0.2, 0.6 and 0.9 their section came back approximated
# 3.46 long for 0.396 and 10.5 off the tubes. The two end fillets are mirror
# images and have one volume; the volumes are the kernel's own, read by
# random points (README sec 85).
def _stadium_cases():
    wire = Part.Wire([
        Part.makeLine(App.Vector(-10, -5, 0), App.Vector(10, -5, 0)),
        Part.ArcOfCircle(App.Vector(10, -5, 0), App.Vector(15, 0, 0),
                         App.Vector(10, 5, 0)).toShape(),
        Part.makeLine(App.Vector(10, 5, 0), App.Vector(-10, 5, 0)),
        Part.ArcOfCircle(App.Vector(-10, 5, 0), App.Vector(-15, 0, 0),
                         App.Vector(-10, -5, 0)).toShape()])
    solid = Part.Face(wire).extrude(App.Vector(0, 0, 8))
    shape = solid.makeFillet(1.5, [e for e in solid.Edges if abs(e.BoundBox.ZMin - 8) < 1e-9])
    ends = [i + 1 for i, f in enumerate(shape.Faces) if "Toroid" in str(f.Surface)]
    assert len(ends) == 2
    for t, volume in ((0.2, 215.5817), (0.45, 501.9640), (0.6, 683.0455), (0.9, 1066.6306)):
        for tag, face in zip(("left", "right"), ends):
            thickness_case("stadium_%s_end_fillet_out%g" % (tag, t), shape, face, t, "pass",
                           volume)


_stadium_cases()


# Sec 85 too. A box of 20 x 30 x 10 with all twelve edges filleted, 2: an
# edge's fillet or a corner's ball removed was refused at most thicknesses
# either way, for a section of two tubes gone astray. Every fillet along one
# axis has one volume, and every corner.
def _rounded_box_cases():
    box = Part.makeBox(20.0, 30.0, 10.0)
    shape = box.makeFillet(2, box.Edges)

    def along(axis):
        return [i + 1 for i, f in enumerate(shape.Faces)
                if "Cylinder" in str(f.Surface)
                and abs(abs(f.Surface.Axis.dot(axis)) - 1) < 1e-9]

    balls = [i + 1 for i, f in enumerate(shape.Faces) if "Sphere" in str(f.Surface)]
    assert len(balls) == 8
    for tag, faces, volumes in (
            ("x_fillet", along(App.Vector(1, 0, 0)),
             ((0.5, 1018.5897), (-0.5, 936.0100), (1.0, 2137.6125), (-1.0, 1803.9267))),
            ("y_fillet", along(App.Vector(0, 1, 0)),
             ((0.5, 1005.0539), (-0.5, 925.9839), (1.0, 2115.7278), (-1.0, 1794.3955))),
            ("corner", balls, ((0.5, 1037.1089), (-0.5, 950.1744)))):
        for which, face in (("first", faces[0]), ("last", faces[-1])):
            for t, volume in volumes:
                thickness_case("roundedbox_%s_%s_%s%g" % (which, tag, "out" if t > 0 else "in",
                                                          abs(t)),
                               shape, face, t, "pass", volume)


_rounded_box_cases()


# Sec 86. A thick solid made outward that has the inside of its own shape
# for material: valid, and no skin. The tube's rim fillets 1.5 outward came
# back at 7521.4676 and 7511.7005 where the whole tube is 2391.1690 -- past
# what level 5 refuses; the stadium's end fillet 1.15 outward at 5798.4033
# and its side fillet 1.4 outward at 6157.8056, the stadium being 2194.8516.
# Refused at every level -- the tube's up to level 4: from level 5 they have
# the sealed answer of sec 104.
def _holds_its_shape_cases():
    shape, outer, inner, bottom = _tube_fillet()
    for _level in (0, 4):
        own_refusal_case("tube_fillet_outer_out1.5_refused_level%d" % _level, shape, [outer], 1.5,
                         False, 0, _level)
        own_refusal_case("tube_fillet_inner_out1.5_refused_level%d" % _level, shape, [inner], 1.5,
                         False, 0, _level)
    _sealed_at_level5_case("tube_fillet_outer_out1.5_sealed", shape, outer, 1.5,
                           (shape.Volume, shape.Volume + 2663.1977))
    _sealed_at_level5_case("tube_fillet_inner_out1.5_sealed", shape, inner, 1.5,
                           (shape.Volume, shape.Volume + 2682.9667))
    wire = Part.Wire([
        Part.makeLine(App.Vector(-10, -5, 0), App.Vector(10, -5, 0)),
        Part.ArcOfCircle(App.Vector(10, -5, 0), App.Vector(15, 0, 0),
                         App.Vector(10, 5, 0)).toShape(),
        Part.makeLine(App.Vector(10, 5, 0), App.Vector(-10, 5, 0)),
        Part.ArcOfCircle(App.Vector(-10, 5, 0), App.Vector(-15, 0, 0),
                         App.Vector(-10, -5, 0)).toShape()])
    solid = Part.Face(wire).extrude(App.Vector(0, 0, 8))
    stadium = solid.makeFillet(1.5, [e for e in solid.Edges if abs(e.BoundBox.ZMin - 8) < 1e-9])
    end = [i + 1 for i, f in enumerate(stadium.Faces) if "Toroid" in str(f.Surface)][0]
    side = [i + 1 for i, f in enumerate(stadium.Faces)
            if "Cylinder" in str(f.Surface) and f.BoundBox.ZMin > 6][0]
    # Both up to level 4: from level 5 they have the answers of sec 119.
    own_refusal_case("stadium_end_fillet_out1.15_refused", stadium, [end], 1.15,
                     False, 0, min(FIX_LEVEL, 4))
    own_refusal_case("stadium_side_fillet_out1.4_refused", stadium, [side], 1.4,
                     False, 0, min(FIX_LEVEL, 4))


_holds_its_shape_cases()


# Sec 87. A box with its uprights filleted 4 and its top edge 2: the four
# corner blends are patches of tori, and the first starts on its torus'
# seam. Removed, it was invalid outward and refused inward, pieces of the
# closing tubes' sections lying a period off its outline; the other three
# were made, and have the volumes it has now.
def _rounded_uprights_cases():
    box = Part.makeBox(20.0, 30.0, 10.0)
    uprights = box.makeFillet(4, [e for e in box.Edges if e.BoundBox.ZLength > 9])
    shape = uprights.makeFillet(2, [e for e in uprights.Edges
                                    if abs(e.BoundBox.ZMin - 10) < 1e-9])
    corners = [i + 1 for i, f in enumerate(shape.Faces) if "Toroid" in str(f.Surface)]
    assert len(corners) == 4
    for which, face in (("first", corners[0]), ("last", corners[-1])):
        for t, volume in ((0.5, 1048.7017), (-0.5, 958.9712), (1.0, 2190.7156),
                          (-1.0, 1830.1308)):
            thickness_case("roundeduprights_%s_corner_%s%g" % (which, "out" if t > 0 else "in",
                                                                abs(t)),
                           shape, face, t, "pass", volume)


_rounded_uprights_cases()

# Sec 60. A plate with holes, its top removed inward by more than half the
# wall between two holes or between a hole and the outline: the offsets of the
# two walls pass each other, and between them lies a strip that is no pocket.
# The loops keep every piece of an edge and choose among the regions the
# pieces bound by what they share, which cannot tell that strip from a
# pocket: every such plate was refused or came out invalid -- #360's
# (models/issue360_plate.brep, the base of its Thickness: 10 thick, Face5 its
# top and Face4 its bottom, square holes 4.3 apart and 2.5 from the outline)
# after a search that ran out of memory before it was given a limit. A thick
# solid with no valid answer is made once more with the loops' wires taken by
# the way their edges run (BRepAlgo_LoopByOrientation), and that answer kept
# where it is valid and crosses itself nowhere. A plate is a prism: its skin
# is the plate less the top eroded by the thickness, as deep as the plate
# less the thickness -- 10 x 30 x 80 less the holes, less 6 times the eroded
# area, the erosion worked as a polygon's (to 1e-3 of each volume here).
def _holed_plate(holes, lx=80.0, ly=30.0, h=10.0):
    plate = Part.makeBox(lx, ly, h)
    for x0, y0, dx, dy in holes:
        plate = plate.cut(Part.makeBox(dx, dy, h + 2, App.Vector(x0, y0, -1)))
    plate = plate.removeSplitter()
    top = max((i + 1 for i, f in enumerate(plate.Faces)
               if abs(f.CenterOfMass.z - h) < 1e-9), key=lambda i: plate.Faces[i - 1].Area)
    return plate, top


for _tag, _holes, _ref in (
        # two holes 4.3 apart, and three
        ("row2", [(10, 8.8, 12.4, 12.4), (26.7, 8.8, 12.4, 12.4)], 15869.0119),
        ("row3", [(10, 8.8, 12.4, 12.4), (26.7, 8.8, 12.4, 12.4), (43.4, 8.8, 12.4, 12.4)],
         16365.0709),
        # 6 apart and 7.9, a hair under twice the thickness
        ("two6", [(10, 8.8, 12.4, 12.4), (28.4, 8.8, 12.4, 12.4)], 16057.5879),
        ("two7.9", [(10, 8.8, 12.4, 12.4), (30.3, 8.8, 12.4, 12.4)], 16241.9608),
        # 4.3 apart and not in line (upstream refuses this one)
        ("staggered", [(10, 6, 12.4, 12.4), (26.7, 10, 12.4, 12.4)], 15683.8564),
        # one hole 6 from the outline, and 3
        ("edge6", [(10, 6, 12.4, 12.4)], 15165.1911),
        ("edge3", [(10, 3, 12.4, 12.4)], 14802.1564)):
    _s, _top = _holed_plate(_holes)
    thickness_case("plate_%s_top_in4_inter" % _tag, _s, _top, -4.0, "pass", _ref, True)
_s, _top = _holed_plate([(10, 3, 12.4, 12.4)])
thickness_case("plate_edge3_top_in4", _s, _top, -4.0, "pass", 14802.1564)
# Sec 61. Four holes in a square, 4.3 apart one way and 7.6 the other: the
# walls between them pass each other both ways, and in the middle is left a
# pocket between four rounded corners, 0.69 in area (21014.47 by the erosion,
# and upstream's). The corners are cylinders, and are read by regions too.
_s, _top = _holed_plate([(10, 10, 12.4, 12.4), (26.7, 10, 12.4, 12.4),
                         (10, 30, 12.4, 12.4), (26.7, 30, 12.4, 12.4)], 60.0, 55.0)
thickness_case("plate_grid_top_in4_inter", _s, _top, -4.0, "pass", 21014.4693, True)
# Sec 62. Round holes: their walls are whole cylinders, seam and all, read
# by regions too -- across the seam a region runs on, and where the face
# lies along the seam it is parted there. Every volume is upstream's to the
# digit (and the erosion's to 1.2, its circles being polygons).
_s = Part.makeBox(80, 30, 10)
for _x in (16.2, 32.9):
    _s = _s.cut(Part.makeCylinder(6.2, 12, App.Vector(_x, 15, -1)))
_s = _s.removeSplitter()
_top = max((i + 1 for i, f in enumerate(_s.Faces) if abs(f.CenterOfMass.z - 10) < 1e-9),
           key=lambda i: _s.Faces[i - 1].Area)
thickness_case("plate_round2_top_in4_inter", _s, _top, -4.0, "pass", 15826.1480, True)


def _round_plate(holes, lx=80.0, ly=30.0, h=10.0, squares=()):
    plate = Part.makeBox(lx, ly, h)
    for x, y, r in holes:
        plate = plate.cut(Part.makeCylinder(r, h + 2, App.Vector(x, y, -1)))
    for x0, y0, d in squares:
        plate = plate.cut(Part.makeBox(d, d, h + 2, App.Vector(x0, y0, -1)))
    plate = plate.removeSplitter()
    top = max((i + 1 for i, f in enumerate(plate.Faces)
               if abs(f.CenterOfMass.z - h) < 1e-9), key=lambda i: plate.Faces[i - 1].Area)
    return plate, top


for _tag, _args, _value, _ref in (
        # three in a row, two not in line, two 7.9 apart
        ("round3", ([(16.2, 15, 6.2), (32.9, 15, 6.2), (49.6, 15, 6.2)],), -4.0, 16402.8165),
        ("round2stag", ([(16.2, 13, 6.2), (32.9, 17, 6.2)],), -4.0, 15765.0693),
        ("round2far", ([(16.2, 15, 6.2), (36.5, 15, 6.2)],), -4.0, 16002.1518),
        # four in a square, 4.3 and 7.6 apart
        ("round2x2", ([(16.2, 16.2, 6.2), (32.9, 16.2, 6.2), (16.2, 36.2, 6.2),
                       (32.9, 36.2, 6.2)], 60.0, 55.0), -4.0, 20983.4068),
        # a round hole beside a square one
        ("roundsq", ([(16.2, 15, 6.2)], 80.0, 30.0, 10.0, [(26.7, 8.8, 12.4)]), -4.0, 15885.6196),
        # one hole 6 from the outline; and 3, its wall's offset leaving the plate
        ("roundedge6", ([(16.2, 12.2, 6.2)],), -4.0, 15150.3404),
        ("roundedge3", ([(16.2, 9.2, 6.2)],), -4.0, 14876.6460),
        # thinner, and small holes
        ("round2", ([(16.2, 15, 6.2), (32.9, 15, 6.2)],), -2.5, 11071.8809),
        ("round2small", ([(16.2, 15, 2.0), (24.2, 15, 2.0)],), -3.0, 12359.0046)):
    _s, _top = _round_plate(*_args)
    thickness_case("plate_%s_top_in%g_inter" % (_tag, -_value), _s, _top, _value, "pass", _ref,
                   True)

issue360 = Part.Shape()
issue360.importBrep(os.path.join(MODELS, "issue360_plate.brep"))
# The document's Thickness: Face5, 4 inward, the Arc join, Intersection on.
# Four pockets in the corners, 544.26 in all and 6 deep; the same from below.
thickness_case("issue360_plate_top_in4_inter", issue360, 5, -4.0, "pass", 38747.1395, True)
thickness_case("issue360_plate_bottom_in4_inter", issue360, 4, -4.0, "pass", 38747.1395, True)
# 1 inward: one pocket round the whole plate, 1993.45 and 9 deep.
thickness_case("issue360_plate_top_in1_inter", issue360, 5, -1.0, "pass", 24071.6589, True)
# Sec 61. 2 inward, twelve pockets, and 3, four (33213.03 and 36527.29 by
# the erosion): the rim was read as the opening, a region sampled off a chord
# of the opening's rounded corner.
thickness_case("issue360_plate_top_in2_inter", issue360, 5, -2.0, "pass", 33213.1056, True)
thickness_case("issue360_plate_top_in3_inter", issue360, 5, -3.0, "pass", 36527.3399, True)
# 5 inward, half the plate (four pockets, 40288.27 by the erosion): refused.
# The arc a hole corner's offset leaves on the removed top was taken whole by
# the corner's own face and cut in two by the rim, where the stretched side of
# a hole crosses it; the arc's image held the arc and both pieces, the corner
# took all three, and its top edge hung free (BRepOffset_MakeLoops).
thickness_case("issue360_plate_top_in5_inter", issue360, 5, -5.0, "pass", 40288.2902, True)
# With the arc's image mended, #363's cylinder with a slot, the slot's ceiling
# removed outward with the Arc join -- refused till then, by that fault --
# came out of the first way a closed shell of one side's offsets and half the
# cylinder's, "valid", -819.3205 (-3193.7441 at 0.5). A thick solid of a
# volume below nothing is no answer (IsInsideOut), and the second way makes
# it: the skin less the opening by booleans is 6363.8420 and 3085.9608, the
# difference four corners of 0.3226 t^3 where the rim closes the opening.
thickness_case("slot_ceiling_out_arc", _slot, _slot_ceiling, +1.0, "pass", 6362.5515)
thickness_case("slot_ceiling_out_half_arc", _slot, _slot_ceiling, +0.5, "pass", 3085.7956)


# #363's Thickness002: the Cut's groove wall removed, outward. The wall is a
# half cylinder, and as FreeCAD makes the Cut again one of its straight edges
# lies on the cylinder's seam with both of a seam's pcurves (the file's own
# Cut has that edge with one). The rim round the wall needs the edge the
# other way round, which is its other pcurve, a period away from the rest of
# the rim: the ring was taken for a face running round the cylinder and
# dropped, the wall's surface stayed in the offset whole, and the solid was
# invalid (2098.8735 at 1; upstream throws with the Arc join and gives the
# input back with Intersection). The ring is cut in two along the seam's
# line (BRepAlgo_Loop, SplitRingAtOwnClosedEdge). The volumes are the
# stored Cut's, right before and after: one solid written two ways. By
# booleans -- the solid's offset, less the solid and the groove's column --
# 3677.8013 at 1 with the Arc join, wholly inside the result; the rest is
# two slivers along the rim, where the reference's pipes are approximated.
def issue363_cut(name):
    cut = Part.Shape()
    cut.importBrep(os.path.join(MODELS, "issue363_cut_%s.brep" % name))
    return cut


def groove_wall(shape):
    """1-based index of the groove's wall, the cylinder of radius 8"""
    return [i + 1 for i, f in enumerate(shape.Faces)
            if f.Surface.TypeId == "Part::GeomCylinder" and abs(f.Surface.Radius - 8.0) < 1e-6][0]


_cut_remade = issue363_cut("remade")
_cut_stored = issue363_cut("stored")
for _value, _arc, _inter in ((1.0, 3678.0197, 3704.4064), (0.5, 1783.0366, 1789.4711),
                             (2.0, 7821.7054, 7932.6620)):
    for _name, _cut in (("remade", _cut_remade), ("stored", _cut_stored)):
        thickness_case("issue363_cut_%s_wall_out%g" % (_name, _value), _cut, groove_wall(_cut),
                       _value, "pass", _arc)
        thickness_case("issue363_cut_%s_wall_out%g_join" % (_name, _value), _cut,
                       groove_wall(_cut), _value, "pass", _inter, False, 2)


# The same built: a cylinder cut by one half buried in its bottom, the tool
# turned about its axis so that its seam lies in the bottom's plane on one
# side of the groove (90), away from it (180) or on the other side (270).
# One solid, one thickness: at 90 and 270 it was invalid or refused.
def cylinder_grooved_by_turned_tool(angle):
    axis = App.Vector(0, 1, 0)
    tool = Part.makeCylinder(8.0, 60.0, App.Vector(0, -30, 0), axis)
    tool.rotate(App.Vector(0, 0, 0), axis, angle)
    return Part.makeCylinder(20.0, 15.0).cut(tool)


for _angle in (90, 180, 270):
    _turned = cylinder_grooved_by_turned_tool(_angle)
    thickness_case("groove_tool_turned%d_wall_out" % _angle, _turned, groove_wall(_turned), +1.0,
                   "pass", 3795.0668)
    thickness_case("groove_tool_turned%d_wall_out_join" % _angle, _turned, groove_wall(_turned),
                   +1.0, "pass", 3844.0843, False, 2)
    thickness_case("groove_tool_turned%d_wall_out_half" % _angle, _turned, groove_wall(_turned),
                   +0.5, "pass", 1840.6349)


# The second way keeps every piece of an edge, and an edge crossed by the
# offset of a wall that is itself thrown away stayed in the pieces the
# crossing cut it in: #360's plate came out with 642 edges and 496 vertices
# at 4 inward, 204 of the vertices between two pieces of one edge, where the
# first way (and upstream, and the issue's file) have 438 and 292 for the
# same faces and volume. A sketch of the file that held one of those edges,
# 17.5 long, found three. The pieces are joined once the solid is made
# (BRepOffset_MakeOffset::JoinEdgePieces).
def whole_edges_case(name, shape, face_index, value, edges, inter=False, join=0):
    """the thickness is a valid solid of `edges` edges, no vertex of it
    between just two edges"""
    detail = ""
    try:
        before = signature(shape)
        r = shape.makeThickness([shape.Faces[face_index - 1]], value, 1e-7, inter, False, 0, join)
        problems = input_problems(shape, before)
        if r.ShapeType != "Solid" or not r.isValid():
            problems.append("type=%s valid=%s" % (r.ShapeType, r.isValid()))
        between = sum(1 for v in r.Vertexes if len(r.ancestorsOfType(v, Part.Edge)) == 2)
        if len(r.Edges) != edges:
            problems.append("edges=%d (want %d)" % (len(r.Edges), edges))
        if between:
            problems.append("%d vertices between two edges" % between)
        ok = not problems
        detail = "edges=%d vertices=%d" % (len(r.Edges), len(r.Vertexes))
        if problems:
            detail += " " + "; ".join(problems)
    except Exception as e:
        ok = False
        detail = "raised: %s" % str(e).splitlines()[0][:150]
    report(name, ok, False, detail)


whole_edges_case("issue360_plate_top_in4_inter_edges", issue360, 5, -4.0, 438, True)
whole_edges_case("issue360_plate_top_in3_inter_edges", issue360, 5, -3.0, 438, True)
whole_edges_case("issue360_plate_top_in5_inter_edges", issue360, 5, -5.0, 438, True)
whole_edges_case("issue360_plate_top_in2_inter_edges", issue360, 5, -2.0, 606, True)



# The offset of #474's coil with its fillet by 0.2 is invalid, before and
# now; but one of its vertices was at x = -12.9985 in five runs of eight and
# at x = -13 in three, a ring of vertex replacements resolved in the order
# of addresses (README.md, sec 72). It is on the line now, every run. (On
# arm64 this offset is not made at all, "Null shape": nothing to look at,
# and the case passes saying so.)
def issue474_coil_offset_vertex():
    name = "issue474_coil_offset_vertex_same_every_run"
    shape = Part.read(os.path.join(HERE, "..", "draft", "sweep", "shapes", "issue474_Fillet.brep"))
    try:
        r = shape.makeOffsetShape(0.2, 1e-3)
    except Exception as e:
        report(name, True, False, "no offset made (%s): no vertex to look at"
               % str(e).splitlines()[0][:80])
        return
    try:
        at = App.Vector(-13.0, -0.2, 10.811873)
        near = [v.Point for v in r.Vertexes if v.Point.distanceToPoint(at) < 0.05]
        ok = len(near) == 1 and near[0].distanceToPoint(at) < 1e-5
        detail = "%d vertices near, %s" % (len(near), "; ".join(
            "x=%.4f %.2g off the line's end" % (q.x, q.distanceToPoint(at)) for q in near))
    except Exception as e:
        ok = False
        detail = "raised: %s" % str(e).splitlines()[0][:150]
    report(name, ok, False, detail)


issue474_coil_offset_vertex()


# Sec 121: #474's helix with its second fillet, its first face removed, a
# thick solid 0.004 of the shape's diagonal outward. A section edge came to
# BRepOffset_Tool::OrientSection with no curve on one of its two faces and
# was read there unlooked at: a segmentation fault, at every level, found by
# the determinism check (../determinism). Refused now.
def issue474_fillet002_section_without_pcurve():
    shape = Part.read(os.path.join(HERE, "..", "draft", "sweep", "shapes",
                                   "issue474_Fillet002.brep"))
    own_refusal_case("issue474_fillet002_f1_out_refused_not_a_crash", shape, [1],
                     shape.BoundBox.DiagonalLength * 0.004)


issue474_fillet002_section_without_pcurve()

# Sec 109: a shape frozen, as a FreeCAD document's value is (the TKBRep
# Immutable flag): every case of the suite runs so in the gate too
# (frozen_run.py). Three causes made a frozen shape refused where the same
# shape unfrozen was made, at fix level 5: the check of a frozen edge read
# its raw tolerance, not the 1e-7 BRep_Tool reports, and refused the
# tolerance it had been told (BRep_Builder, the sphere turned off its pole:
# the boxes with a corner ball); the merge of split faces wrote on the
# shape's edges (MakeThickSolidOfSplit: the lune ball's two spheres); the
# offset faces' 3d curves set the range of a pole's pcurves (BRepLib::
# BuildCurve3d: the lune ball's one sphere). Each now made, as unfrozen. The
# shapes are frozen where they are: a copy frozen hid all three.
previous = set_offset_fix_level(5)
try:
    pieces_case("frozen_luneball_spheres_out",
                frozen_in_place(_halfball.generalFuse([_meridian])[0].Solids[0]), [1, 2], +0.5,
                [39.1390])
finally:
    set_offset_fix_level(previous)
thickness_case("frozen_luneball_sphere1_out",
               frozen_in_place(_halfball.generalFuse([_meridian])[0].Solids[0]), 1, +0.5, "pass", 89.1638,
               fix_level=5)
thickness_case("frozen_box_all12_f6_in0.5", frozen_in_place(_probe1.SHAPES["box_all12"]()), 6, -0.5,
               "pass", 950.1744, fix_level=5)
# The hexagon with its top edges filleted 1.5, a side removed a hair less
# than the fillets' radius: six closed shells of no volume came beside the
# right one, two faces round one edge at each corner, where the fillets'
# offsets are tubes of that hair -- dropped from fix level 5 (MakeSolid), the
# shell alone left. The corner keeps an edge ending about 1.5 hairs from its
# vertex (0.0003 here, 0.00008 at 1.49995), under the vertex's tolerance.
thickness_case("hex_top_side_in1.4998_no_slivers", _probe1.SHAPES["hex_top"](), 1, -1.4998,
               "pass", 1119.8150, loose_ok=4e-4, fix_level=5)
# Sec 110: the shape given, unfrozen, is frozen while the thick solid is
# made at fix level 5, and thawed after. A failed attempt changed it: the
# hexagon's fillet removed 1.5 inward, refused, and a vertex of the hexagon
# moved 1.5 down with a tolerance of 1.5 (own_refusal_case checks the shape
# given after). Frozen, a vertex the loops widen is widened as a thawed copy
# put in its place (BRepOffset_MakeLoops): the cylinder with both ends
# chamfered 2, a chamfer removed 1.5 inward, was refused frozen and made
# unfrozen, 1602.8449, a sealed void beside the wall.
own_refusal_case("hex_top_fillet_in1.5_input_kept", _probe1.SHAPES["hex_top"](), [3], -1.5,
                 fix_level=5)
for _face in (2, 3):
    previous = set_offset_fix_level(5)
    try:
        _cc = frozen_in_place(_probe2.SHAPES["cyl_chamfer_both"]())
        _r = _cc.makeThickness([_cc.Faces[_face - 1]], -1.5, 1e-7, False, False, 0, 0)
        _ok = _r.isValid() and len(_r.Shells) == 2 and abs(_r.Volume - 1602.8449) < RELTOL * 1602.8449
        report("frozen_cyl_chamfer_both_f%d_in1.5" % _face, _ok, False,
               "vol=%.4f valid=%s shells=%d" % (_r.Volume, _r.isValid(), len(_r.Shells)))
    except Exception as e:
        report("frozen_cyl_chamfer_both_f%d_in1.5" % _face, False, False,
               "EXCEPTION " + str(e).strip().splitlines()[-1][:80])
    finally:
        set_offset_fix_level(previous)

# Sec 111: a hair over a fillet's radius. The tube with its top edges
# filleted 1, a face removed inward by 1.0001 to 1.001: the offset of the
# top cuts the offset of the inner wall less than 0.001 below where the
# fillet's offset ended it, the loops took the two vertices on the wall's
# seam for one (BRepAlgo_Loop's own 0.001), the wall was never cut and every
# attempt was refused. From fix level 5 an attempt with no answer is made
# again with the loops' distance at 100 x Precision::Confusion(). Each
# agrees with 1500 random points held to their distance from the faces kept;
# f1's volume is the input's less its cavity revolved (README sec 111). The
# outer fillet removed, the cavity is sealed, as at the radius itself.
for _face, _t, _vol in ((1, -1.0005, 836.6068), (3, -1.0005, 1285.9316), (1, -1.0001, 836.2896)):
    thickness_case("tube_fillet_f%d_in%s_hair_over_radius" % (_face, ("%g" % -_t)),
                   _probe1.SHAPES["tube_fillet"](), _face, _t, "pass", _vol, fix_level=5)
_tube = _probe1.SHAPES["tube_fillet"]()
_sealed_at_level5_case("tube_fillet_f2_in1.0005_hair_over_radius_sealed", _tube, 2, -1.0005,
                       (_tube.Volume, _tube.Volume - 1386.4625))
# The inner wall removed was refused still, to 0.0013 over the radius: the
# tube round the wall's edge, cut that hair from its end, lost the piece of
# its seam between the two (BRepAlgo_Loop::CutEdge drops a piece with its
# ends within 0.001 in (u, v); held to the loops' smaller distance now), and
# its end circle was left a wire of its own. 1009.5920 and 1010.2901 are the
# tube's less the cavity revolved, too.
for _t, _vol in ((-1.0005, 1009.5920), (-1.0013, 1010.2901)):
    thickness_case("tube_fillet_f5_in%g_hair_over_radius" % -_t, _probe1.SHAPES["tube_fillet"](), 5,
                   _t, "pass", _vol, fix_level=5)
_tube = _probe1.SHAPES["tube_fillet"]()
_sealed_at_level5_case("tube_fillet_f6_in1.0005_hair_over_radius_sealed", _tube, 6, -1.0005,
                       (_tube.Volume, _tube.Volume - 1386.4625))
# Within 1e-5 of the radius the two vertices are closer than that retry's
# distance: refused so, the attempt is made a third time with the loops'
# distance at Precision::Confusion(). The bottom and the fillets removed are
# made to 1e-6 over the radius (the walls removed are refused there still).
for _name, _t, _vol in (("1.00001", -1.00001, 1285.3405), ("1.000001", -1.000001, 1285.3296)):
    thickness_case("tube_fillet_f3_in%s_hair_over_radius" % _name, _probe1.SHAPES["tube_fillet"](), 3,
                   _t, "pass", _vol, fix_level=5)
_tube = _probe1.SHAPES["tube_fillet"]()
_sealed_at_level5_case("tube_fillet_f2_in1.00001_hair_over_radius_sealed", _tube, 2, -1.00001,
                       (_tube.Volume, _tube.Volume - 1385.8714))


# A normal at an apex (2026-12-30). A cone of radius 5 and height 10 with its
# side in two halves, one half removed: the removed half is tangent to the
# kept one along two lines that end at the apex, where the cone has no
# normal. BRepOffset_Analyse asked for it there with a call that throws
# (BOPTools_AlgoTools3D::GetNormalToFaceOnEdge), and skips the edge now. The
# thick solid is refused either way -- upstream 8.0.1 gives the cone itself
# back -- so these rows hold the refusal and do not tell the guard from the
# throw.
_half = Part.makeCone(5, 0, 10, App.Vector(), App.Vector(0, 0, 1), 180)
_other = _half.copy()
_other.rotate(App.Vector(), App.Vector(0, 0, 1), 180)
_cone_halves = _half.fuse(_other)
for _t in (-0.5, 0.5):
    own_refusal_case("cone_in_halves_half_side_%s%g_refused" % ("out" if _t > 0 else "in", abs(_t)),
                     _cone_halves, [1], _t)


# An offset never gives back a solid inside out (2026-12-30, README sec 123).
# A box of 10 shrunk by more than the 5 it has room for came back done, a
# closed shell facing inward that BRepCheck calls valid: -1.0 at 5.5, -8.0 at
# 6, -216.0 at 8. It is refused now. What has room is made as before, and so
# is what gives no volume to compare: the box open at one face (a shell), and
# the box given inside out -- which by -2 is the box grown by 2, still inside
# out. inside_out.cpp has the rows FreeCAD does not reach.
def offset_refused_case(name, shape, value, join=0, inter=False):
    """makeOffsetShape refused: by the kernel's own word, not by an answer."""
    try:
        r = shape.makeOffsetShape(value, 1e-7, inter, False, 0, join)
        report(
            name,
            False,
            False,
            "answered: %s valid=%s %s=%.4f"
            % (
                r.ShapeType,
                r.isValid(),
                "vol" if r.Solids else "area",
                r.Volume if r.Solids else r.Area,
            ),
        )
    except REFUSED:
        report(name, True, False, "refused")


_box10 = Part.makeBox(10, 10, 10)
for _t in (5.5, 6.0, 8.0):
    offset_refused_case("box10_offset_in%g_no_room_refused" % _t, _box10, -_t)
offset_refused_case("box10_offset_in6_no_room_inter_join_refused", _box10, -6.0, join=2)
offset_case("box10_offset_in4", _box10, -4.0, "pass", 8.0)
offset_case(
    "box10_open_shell_offset_in6", Part.makeShell(_box10.Faces[:5]), -6.0, "pass", 36.0, exact=False
)
_box10_turned = _box10.copy()
_box10_turned.reverse()
offset_case(
    "box10_given_inside_out_offset_in2", _box10_turned, -2.0, "pass", -2610.5014, exact=False
)


# A face that shrinks to a ridge and beyond (2026-12-30, README sec 124). A
# pyramid on a rectangle of 20 x 12, 12 high, and a block of 24 x 16, 20 high,
# its sides leaning 15 deg inward: shrunk, the pyramid's apex becomes a ridge
# at once, and the block's top one at 3.4641. Where the offsets of two faces
# have passed each other the loops kept the face that should be gone, turned
# over, and the solid came back inside out (-15.5378 for the pyramid by 1.5
# with every pair of faces intersected, -334.5680 for the block by 4); the
# offset is made once more with the loops' wires by orientation. The figures
# are the planes moved and cut again, worked without an offset
# (probe/shrunk.py); the shapes are brep-bench's (models/bench_LICENSE.md in
# the boolean suite).
def _polytope(faces):
    return Part.Solid(
        Part.Shell(
            [Part.Face(Part.makePolygon([App.Vector(*p) for p in f + f[:1]])) for f in faces]
        )
    )


_base = [(10, -6, 0), (10, 6, 0), (-10, 6, 0), (-10, -6, 0)]
_pyramid = _polytope([_base] + [[_base[i], _base[(i + 1) % 4], (0, 0, 12)] for i in range(4)])
_d = 20 * math.tan(math.radians(15))
_lo = [(12, -8, 0), (12, 8, 0), (-12, 8, 0), (-12, -8, 0)]
_hi = [
    (12 - _d, -(8 - _d), 20),
    (12 - _d, 8 - _d, 20),
    (-(12 - _d), 8 - _d, 20),
    (-(12 - _d), -(8 - _d), 20),
]
_block = _polytope(
    [_lo, _hi] + [[_lo[i], _lo[(i + 1) % 4], _hi[(i + 1) % 4], _hi[i]] for i in range(4)]
)
for _shape in (_pyramid, _block):
    if _shape.Volume < 0:
        _shape.reverse()
offset_case("pyramid20x12x12_offset_in1.5_all_pairs", _pyramid, -1.5, "pass", 245.7431, inter=True)
offset_case("pyramid20x12x12_offset_in0.5_inter_join", _pyramid, -0.5, "pass", 651.9496, join=2)
offset_case("pyramid20x12x12_offset_in3.2_inter_join", _pyramid, -3.2, "pass", 7.3324, join=2)
offset_case("tapered_block_offset_in4_all_pairs", _block, -4.0, "pass", 339.6538, inter=True)
offset_case("tapered_block_offset_in2_all_pairs", _block, -2.0, "pass", 1605.9968, inter=True)


# An answer that is done and is none (2026-12-30, README sec 125). The volume's
# sign finds a solid turned over only sometimes: one turned along one axis
# weighs above nothing or below it by how its faces are held. The same
# trapezoid prism, 5 deep, by 2.6 -- nothing is left -- came back -5.9411
# extruded from its outline (refused since sec 123) and +5.9411, valid, sewn
# from its faces; a box of 20 x 12 x 6 by 3.2 +30.4640, a cylinder 3 high by
# 1.6 7.2634. Two signs that cost nothing ask for the vertices' distances:
# two faces that have passed each other at an edge they share (the image lies
# on the other side of it), and a round face left standing where it has no
# room (a post of radius 1.5 on a block by 1.6: 709.8833, upstream too, where
# the block alone is 709.6320). And a solid in and none out: an open shell.
# Such an answer is not taken; it is made once more by orientation as in sec
# 124, and refused where that is none either.
def _one_solid(shape):
    shape = shape.removeSplitter()
    return shape.Solids[0] if len(shape.Solids) == 1 else shape


_trapezoid = [(0, 0), (24, 0), (16, 5), (8, 5)]
_trapezoid_extruded = Part.Face(
    Part.makePolygon([App.Vector(x, y, 0) for x, y in _trapezoid + _trapezoid[:1]])
).extrude(App.Vector(0, 0, 10))
_trapezoid_lo = [(x, y, 0) for x, y in _trapezoid]
_trapezoid_hi = [(x, y, 10) for x, y in _trapezoid]
_trapezoid_sewn = _polytope(
    [_trapezoid_lo, _trapezoid_hi]
    + [
        [_trapezoid_lo[i], _trapezoid_lo[(i + 1) % 4], _trapezoid_hi[(i + 1) % 4], _trapezoid_hi[i]]
        for i in range(4)
    ]
)
if _trapezoid_sewn.Volume < 0:
    _trapezoid_sewn.reverse()
_plinth = Part.makeBox(20, 12, 8)
_fin = _one_solid(_plinth.fuse(Part.makeBox(2, 12, 8, App.Vector(9, 0, 8))))
_post = _one_solid(_plinth.fuse(Part.makeCylinder(1.5, 8, App.Vector(10, 6, 8))))
_pocket = _one_solid(_plinth.cut(Part.makeBox(2, 6, 5, App.Vector(9, 3, 4))))
offset_refused_case(
    "trapezoid_prism_extruded_offset_in2.6_no_room_refused", _trapezoid_extruded, -2.6
)
offset_refused_case("trapezoid_prism_sewn_offset_in2.6_no_room_refused", _trapezoid_sewn, -2.6)
offset_refused_case("box20x12x6_offset_in3.2_no_room_refused", Part.makeBox(20, 12, 6), -3.2)
offset_refused_case(
    "box20x12x6_offset_in3.2_no_room_inter_join_refused", Part.makeBox(20, 12, 6), -3.2, join=2
)
offset_refused_case("cylinder_r5_h3_offset_in1.6_no_room_refused", Part.makeCylinder(5, 3), -1.6)
offset_refused_case("cone_r6_h10_offset_in4_no_room_refused", Part.makeCone(6, 0, 10), -4.0)
# The fin, 2 wide, has no room from 1 on: the block alone and the ridge the two
# rounds leave under it, 2 (t - (sqrt(t^2 - 1) + t^2 asin(1/t)) / 2) in section
# and 12 - 2 t long. It was 921.3893 and 634.8211, valid.
offset_case("block_fin2_offset_in1.2_all_pairs", _fin, -1.2, "pass", 949.2299, inter=True)
offset_case("block_fin2_offset_in1.6_all_pairs", _fin, -1.6, "pass", 711.5914, inter=True)
# Refused where a solid is right, and the loops owe it: the post gone and the
# block alone (709.6320); the pocket, 2 wide, closed and the block grown
# (3354.6240, which upstream makes; ours was 3348.8640, valid).
offset_refused_case("block_post_r1.5_offset_in1.6_inter_join_refused", _post, -1.6, join=2)
offset_refused_case("block_pocket2_offset_out1.2_inter_join_refused", _pocket, 1.2, join=2)


# A sheet offset by more than its bend's radius (2026-12-31, README sec 126).
# A cup, turned about z: a floor out to 4, a bend of radius 2, a wall of radius
# 6 up to 10. Offset 3 to the inside, with every pair of faces intersected, the
# bend turns inside out and is no part of the answer; the moved floor and the
# moved wall meet in the circle of radius 3 at z = 3 and end there: a disk and
# a cylinder, 160.2212. The kernel does not store the bend's moved face and
# yet gave the floor the moved edge it had shared with it, the circle of
# radius 4; the fork's loops made of the two circles the ring between them,
# 153.9380, valid, where the floor is the disk within the new one. The moved
# edges that lie beyond a new edge that closes a loop are taken from the face
# now. brep-bench's cups (thicken/cup-past-its-bend and the two beside it;
# models/bench_LICENSE.md in the boolean suite), which upstream 8.0.1 makes;
# bend_past_its_radius.cpp has them thickened, and the bowls.
def _cup(floor, bend, top):
    """The cup's sheet: the profile turned about z, its normals out of the bend."""
    h = bend * math.sqrt(0.5)
    profile = Part.Wire(
        [
            Part.makeLine(App.Vector(0, 0, 0), App.Vector(floor, 0, 0)),
            Part.Arc(
                App.Vector(floor, 0, 0),
                App.Vector(floor + h, 0, bend - h),
                App.Vector(floor + bend, 0, bend),
            ).toShape(),
            Part.makeLine(App.Vector(floor + bend, 0, bend), App.Vector(floor + bend, 0, top)),
        ]
    )
    return profile.revolve(App.Vector(0, 0, 0), App.Vector(0, 0, 1), 360)


for _name, _dims, _t in (
    ("cup_bend2", (4, 2, 10), 3.0),
    ("cup_bend2", (4, 2, 10), 2.5),
    ("narrow_cup_bend2", (3, 2, 10), 4.0),
    ("pan_bend1", (5, 1, 8), 3.0),
):
    _r = _dims[0] + _dims[1] - _t
    offset_case(
        "%s_offset_in%g_past_its_bend_all_pairs" % (_name, _t),
        _cup(*_dims),
        -_t,
        "pass",
        math.pi * _r * _r + 2 * math.pi * _r * (_dims[2] - _t),
        inter=True,
    )
# within the bend's radius the bend stays, as before
offset_case("cup_bend2_offset_in1_all_pairs", _cup(4, 2, 10), -1.0, "pass", 347.3545, inter=True)

# ---------------------------------------------------------------------------
# A piece that begins at its surface's first parameter (2026-12-31, README sec 127).
# A quarter, a half and three quarters of a torus of 20 and 5, offset 1 outward with every pair
# of faces intersected and the Intersection join: the tube out to 6, and at each end the slice the
# end plane moves by. By hand, the slices taken straight: 2 pi^2 20 6^2 a / 360 + 2 pi 6^2, which
# is 3779.25, 7332.31 and 10885.37; the slices follow the ring, and the kernel's figures are
# 3e-5 more. The fork gave "done" and no shape for the quarter and a scrap of 26.1286, not valid,
# for the other two (OCCT's tests offset shape_type_i C1). The pipe bent a quarter between two
# straight ends, pi 6^2 (62 + 10 pi), and the cylinder's quarter were right and are held.
def _pipe_bent_between_straights(straight, bend, r):
    s2 = math.sqrt(0.5)
    path = Part.Wire(
        [
            Part.makeLine(App.Vector(-straight, 0, 0), App.Vector(0, 0, 0)),
            Part.Arc(
                App.Vector(0, 0, 0),
                App.Vector(bend * s2, bend * (1 - s2), 0),
                App.Vector(bend, bend, 0),
            ).toShape(),
            Part.makeLine(App.Vector(bend, bend, 0), App.Vector(bend, bend + straight, 0)),
        ]
    )
    disk = Part.Face(
        Part.Wire(Part.makeCircle(r, App.Vector(-straight, 0, 0), App.Vector(1, 0, 0)))
    )
    return path.makePipe(disk)


def _cylinder_quarter_out(r, h, t):
    # the quarter disk out to r + t, and the two strips of width t between it and the moved sides
    R = r + t
    strip = 0.5 * t * math.sqrt(R * R - t * t) + 0.5 * R * R * math.asin(t / R)
    return (math.pi * R * R / 4 + 2 * strip + t * t) * (h + 2 * t)


_O = App.Vector(0, 0, 0)
_Z = App.Vector(0, 0, 1)
for _a, _v in ((90, 3779.3535), (180, 7332.4111), (270, 10885.4687)):
    offset_case(
        "torus20_5_turn%d_offset_out1_join" % _a,
        Part.makeTorus(20, 5, _O, _Z, 0, 360, _a),
        1.0,
        "pass",
        _v,
        2,
        True,
        False,
    )
offset_case(
    "pipe_bent_between_straights_offset_out1_join",
    _pipe_bent_between_straights(30, 20, 5),
    1.0,
    "pass",
    math.pi * 36 * (62 + 10 * math.pi),
    2,
    True,
    False,
)
offset_case(
    "cylinder_quarter_offset_out1_join",
    Part.makeCylinder(5, 10, _O, _Z, 90),
    1.0,
    "pass",
    _cylinder_quarter_out(5, 10, 1),
    2,
    True,
    False,
)


# ---------------------------------------------------------------------------
# A shape of planes alone, a face that stands off its own offset (2026-12-31, README sec 128).
# Prisms of OCCT's tests offset shape_type_i_c (I4, I5, V1, W5, O8), offset outward with every
# pair of faces intersected and the Intersection join, the values the tests' own: a dovetail
# notch whose mouth, 1 wide, closes at 0.6 a side; two steps; two notches that close at 1.5; a
# slanted step. The fork gave 213.6143 for the first and "done" with no shape for the others.
# (The faces moved each by its own value are in offsets_of_faces.cpp, the kernel's rows.)
def _prism_xz(xz, length):
    points = [App.Vector(xz[i], 0, xz[i + 1]) for i in range(0, len(xz), 2)]
    return Part.Face(Part.makePolygon(points + [points[0]])).extrude(App.Vector(0, length, 0))


_dovetail = [0, 0, 5, 0, 7, 3, 3, 3, 4, 1, 1, 1, 2, 3, -2, 3]
for _name, _xz, _len, _t, _v in (
    ("prism_dovetail_notch", _dovetail, 5, 0.6, 216.363),
    ("prism_dovetail_notch", _dovetail, 5, 1.2, 394.982),
    ("prism_two_steps", [4, 0, 10, 0, 10, 10, 8, 10, 8, 4, 6, 4, 6, 6, 4, 6], 5, 2.0, 1116.0),
    (
        "prism_two_notches",
        [0, 0, 11, 0, 11, 4, 10, 4, 10, 3, 9, 2, 8, 2, 7, 3, 7, 4, 4, 4, 4, 3, 3, 2, 2, 2, 1, 3]
        + [1, 4, 0, 4],
        5,
        1.5,
        784.0,
    ),
    ("prism_slanted_step", [0, 0, 10, 0, 10, 7, 6, 7, 6, 3, 5, 5, 0, 5], 10, 3.0, 3136.0),
):
    offset_case(
        "%s_offset_out%g_join" % (_name, _t), _prism_xz(_xz, _len), _t, "pass", _v, 2, True, False
    )

# ---------------------------------------------------------------------------
# A face of most of a turn, not taken round a whole turn (2026-12-31, README sec 129).
# Three quarters of a slice of a torus whose tube is as wide as its ring, 10 and 10, the slice
# from the equator up to 45 degrees: offset 1 outward, and a wall of 1 outward with its two end
# faces removed, every pair of faces intersected and the Intersection join. Both were refused;
# the values are upstream's and the tests' (OCCT's tests offset shape_type_i F9, faces_type_i K8).
_slice = Part.makeTorus(10, 10, _O, _Z, 0, 45, 270)
offset_case(
    "torus10_10_slice45_turn270_offset_out1_join", _slice, 1.0, "pass", 8951.52, 2, True, False
)
thickness_case(
    "torus10_10_slice45_turn270_ends_out1_join", _slice, [2, 3], 1.0, "pass", 993.896, True, 2
)

# Sec 132. Two blocks of section as near as each other, on a removed face,
# inward. The offset of a face beside a removed face cuts that face's surface
# twice, as far from their common edge on either side: a capsule's wall and
# the dome's sphere, in a circle in the dome and one as far below its edge; a
# box's wall and the cylinder of a round, in a line on the round and one
# inside the box. The first found was kept, or the one nearest the face that
# stays (sec 16's rule, right outward and left so): the capsule's wall with
# the Intersection join ended below the dome's edge, 276.4602 for 389.5575,
# valid. Inward the tie goes to the block on the removed face itself.
_capsule = Part.makeCylinder(5, 10).fuse(Part.makeSphere(5, App.Vector(0, 0, 10)))
_capsule_dome = [i + 1 for i, f in enumerate(_capsule.Faces) if "Sphere" in str(f.Surface)]
assert len(_capsule_dome) == 1


def _capsule_wall_in(w):
    # the cylinder's wall and the floor, the wall led on into the dome
    part = math.pi * 25 * 10 + 2 * math.pi * 125 / 3
    r = 5 - w
    top = math.sqrt(25 - r * r)  # where the inner cylinder leaves the ball, above its centre
    cap = math.pi * (2 * 125 / 3 - 25 * top + top ** 3 / 3)  # the ball above that height
    hollow = math.pi * r * r * (10 - w + top) + cap
    return part - hollow


for _t in (0.3, 1.0, 2.0):
    thickness_case("capsule_dome_join_in%g" % _t, _capsule, _capsule_dome, -_t, "pass",
                   _capsule_wall_in(_t), False, 2)


# Sec 133. The wall runs up to a curved opening. Since the tubes went on
# curved removed faces too (sec 60) the wall beside a removed round ended at
# the round's edge, rounded off inside the part: a cylinder 10 by 20, its rim
# rounded 2, the top and the round removed, wall 1 inward: 1370.9176 where
# the wall led on up to the round gives 1401.5211 -- which is what "open
# here" means, and what upstream makes. Inward, where the offsets of the
# faces beside the removed ones, led on, reach them at every tangent edge,
# no edge has a tube; where one does not (a wall thicker than 0.293 of a
# round between two walls at right angles: they meet each other first) all
# have theirs, as before. Outward the tubes stay.
def _box_round_wall_in(r, w, x=20.0, y=14.0, z=10.0, n=200000):
    # the walls of a box led on through a round on one upright edge
    part = (x * y - (1 - math.pi / 4) * r * r) * z
    cut = 0.0  # what the round takes from the inner rectangle's corner
    for i in range(n):
        u = w + (r - w) * (i + 0.5) / n
        cut += max(r - math.sqrt(r * r - (r - u) ** 2) - w, 0.0) * (r - w) / n
    return part - ((x - 2 * w) * (y - 2 * w) - cut) * (z - 2 * w)


def _gon_rounds_wall_in(count, circumradius, radii, w, z=10.0, n=200000):
    # the walls of a prism on a regular polygon led on through the rounds on
    # its upright edges, radii[i % len] on the i-th
    a = math.pi / count
    ap = circumradius * math.cos(a)
    part = count * ap * ap * math.tan(a)
    hollow = count * (ap - w) ** 2 * math.tan(a)
    for i in range(count):
        r = radii[i % len(radii)]
        part -= r * r * (math.tan(a) - a)
        d = (ap - r) / math.cos(a)
        tt = a - math.atan(d * math.sin(a) / ap)
        for k in range(n):
            t = -tt + 2 * tt * (k + 0.5) / n
            rp = (ap - w) / math.cos(a - abs(t))
            rc = d * math.cos(t) + math.sqrt(r * r - d * d * math.sin(t) ** 2)
            if rp > rc:
                hollow -= 0.5 * (rp * rp - rc * rc) * 2 * tt / n
    return part * z - hollow * (z - 2 * w)


def _gon_rounds(count, circumradius, radii):
    points = [App.Vector(circumradius * math.cos(2 * math.pi * i / count),
                         circumradius * math.sin(2 * math.pi * i / count), 0)
              for i in range(count)]
    shape = Part.Face(Part.makePolygon(points + points[:1])).extrude(App.Vector(0, 0, 10))
    for r in sorted(set(radii)):
        edges = []
        for e in shape.Edges:
            p, q = e.Vertexes[0].Point, e.Vertexes[-1].Point
            if len(e.Vertexes) == 2 and abs(p.x - q.x) < 1e-9 and abs(p.y - q.y) < 1e-9:
                at = [i for i in range(count)
                      if (points[i] - App.Vector(p.x, p.y, 0)).Length < 1e-6]
                if at and radii[at[0] % len(radii)] == r:
                    edges.append(e)
        shape = shape.makeFillet(r, edges)
    rounds = [i + 1 for i, f in enumerate(shape.Faces) if "Cylinder" in str(f.Surface)]
    assert len(rounds) == count
    return shape, rounds


def _led_on_cases():
    can = Part.makeCylinder(10, 20)
    rim = can.makeFillet(2, [e for e in can.Edges if abs(e.BoundBox.ZMin - 20) < 1e-9])
    opening = [i + 1 for i, f in enumerate(rim.Faces)
               if "Toroid" in str(f.Surface) or abs(f.BoundBox.ZMin - 20) < 1e-9]
    assert len(opening) == 2
    for t, volume in ((0.5, 720.7484), (1.0, 1401.5211), (1.5, 2033.0816)):
        thickness_case("rim_round2_in%g" % t, rim, opening, -t, "pass", volume)
    # outward the tubes, as before
    thickness_case("rim_round2_out1", rim, opening, 1.0, "pass", 1609.7958)
    for t in (0.3, 1.0, 2.0):
        thickness_case("capsule_dome_in%g" % t, _capsule, _capsule_dome, -t, "pass",
                       _capsule_wall_in(t))
    thickness_case("capsule_dome_out1", _capsule, _capsule_dome, 1.0, "pass", 478.6938)

    box = Part.makeBox(20.0, 14.0, 10.0)
    upright = [e for e in box.Edges if e.BoundBox.XMax < 1e-9 and e.BoundBox.YMax < 1e-9]
    assert len(upright) == 1
    for r in (5.0, 2.0):
        shape = box.makeFillet(r, upright)
        face = [i + 1 for i, f in enumerate(shape.Faces) if "Cylinder" in str(f.Surface)]
        assert len(face) == 1
        # reached while the wall is thinner than 0.293 of the radius; a thin
        # wall needs sec 132's tie too (532.3442 for 542.0983 at 0.5 before the two)
        for t in (0.2, 0.5, 1.0, 1.46) if r == 5.0 else (0.2, 0.5):
            thickness_case("box_round%g_in%g" % (r, t), shape, face, -t, "pass",
                           _box_round_wall_in(r, t))
        # from there on the two walls meet each other first: the tubes
        for t, volume in ((1.47, 1386.0602), (1.5, 1408.8163)) if r == 5.0 else ((1.0, 1057.5077),):
            thickness_case("box_round%g_in%g_tubes" % (r, t), shape, face, -t, "pass", volume)
        if r == 5.0:
            thickness_case("box_round5_out1", shape, face, 1.0, "pass", 1265.6279)
            for tag, how in (("turned_", turned), ("placed_", placed)):
                thickness_case(tag + "box_round5_in1", how(shape), face, -1.0, "pass",
                               _box_round_wall_in(5.0, 1.0))
                thickness_case(tag + "box_round5_in1.5_tubes", how(shape), face, -1.5, "pass",
                               1408.8163)

    # two rounds of 5 and two of 2 removed in one go: all reached at 0.5; at 1
    # those of 2 are not, and all four keep their tubes
    shape, rounds = _gon_rounds(4, 20.0, (5.0, 2.0))
    thickness_case("two_rounds5_two_rounds2_in0.5", shape, rounds, -0.5, "pass",
                   _gon_rounds_wall_in(4, 20.0, (5.0, 2.0), 0.5))
    thickness_case("two_rounds5_two_rounds2_in1_tubes", shape, rounds, -1.0, "pass", 2302.7169)
    # forty tangent edges
    shape, rounds = _gon_rounds(20, 60.0, (4.0,))
    thickness_case("gon20_rounds4_in0.03", shape, rounds, -0.03, "pass",
                   _gon_rounds_wall_in(20, 60.0, (4.0,), 0.03))
    thickness_case("gon20_rounds4_in0.5_tubes", shape, rounds, -0.5, "pass", 12768.4598)

    # a plane opening beside a round that stays keeps its tube: a half ball
    # on its flat, the rim rounded 1, the flat removed
    half = Part.makeSphere(5, App.Vector(), App.Vector(0, 0, 1), 0, 90, 360)
    half = half.makeFillet(1, [e for e in half.Edges
                               if e.Length > 1 and abs(e.BoundBox.ZMax) < 1e-9])
    flat = [i + 1 for i, f in enumerate(half.Faces) if "Plane" in str(f.Surface)]
    assert len(flat) == 1
    thickness_case("halfball_rim1_flat_in1", half, flat, -1.0, "pass", 137.6414)


_led_on_cases()


# A hollow round, at a boss's foot: a plate 30 x 30 x 5 with a boss of radius 6 and height 8 on
# it, the foot rounded 2, the boss's side removed. The round's offset, led on up over the edge,
# meets the side a wall and a half above it (1183.4885 at wall 0.5, 2272.0662 at wall 1,
# reckoned in the plane through the axis) -- but it cuts the side's cylinder as far below the
# edge too, inside its own wall, and that cut alone is found: the wall was cut off inside the
# boss, valid, 1146.2603 and 2163.2018. Where an offset led on is cut back along its own face
# the tubes stand, as before: 1172.0148 and 2245.1484. The same with the boss's top rounded 1.5
# as well, and, inside out, a round pocket of radius 6 in a plate 30 x 30 x 10: its floor
# rounded 2 (hollow, as the foot), its mouth rounded 2 (a round that bulges: its offset carried
# on never meets the side, and the tubes are the answer), or both.
def _pocket(floor, mouth):
    shape = Part.makeBox(30, 30, 10).cut(Part.makeCylinder(6, 6, App.Vector(15, 15, 4)))
    for z in ([4.0] if floor else []) + ([10.0] if mouth else []):
        shape = shape.makeFillet(2, [e for e in shape.Edges if "Circle" in str(e.Curve)
                                     and abs(e.BoundBox.ZMin - z) < 1e-9
                                     and abs(e.BoundBox.ZMax - z) < 1e-9])
    return shape


def _round_side(shape):
    side = [i + 1 for i, f in enumerate(shape.Faces) if "Cylinder" in str(f.Surface)]
    assert len(side) == 1
    return side


_cut_back = (("boss_foot_round2", _probe1.SHAPES["boss_fillet"]()),
             ("boss_foot_round2_top_round1.5", _probe1.SHAPES["boss_fillet_both"]()),
             ("pocket_floor_round2", _pocket(True, False)),
             ("pocket_mouth_round2", _pocket(False, True)),
             ("pocket_floor_round2_mouth_round2", _pocket(True, True)))
for (_name, _shape), _walls in zip(_cut_back, (
        ((0.5, [1115.4661, 56.5487]), (1.0, [2132.0511, 113.0973])),
        ((0.5, [1115.4661, 71.6815]), (1.0, [2132.0511, 142.3517])),
        ((0.5, [1374.4513, 93.1797]), (1.0, [2614.9027, 220.4582])),
        ((0.5, [1397.5337, 56.5487]), (1.0, [2662.4158, 113.0973])),
        ((0.5, [1397.5337, 93.1797]), (1.0, [2662.4158, 220.4582])))):
    for _t, _solids in _walls:
        pieces_case("%s_side_in%g_tubes" % (_name, _t), _shape, _round_side(_shape), -_t, _solids)

# Sec 134, the fork's offset fix level 5. The same cut back along the face that stays, with the
# Intersection join: there are no tubes to go back to, and the answer was valid and wrong -- the
# boss 1146.2603 and 2163.2018, the pocket with its floor rounded 1440.0571 and 2741.3175.
# Refused from level 5; upstream refuses the boss.
for _name, _shape in (_cut_back[0], _cut_back[2]):
    for _t in (0.5, 1.0):
        own_refusal_case("%s_side_join_in%g_refused" % (_name, _t), _shape, _round_side(_shape),
                         -_t, False, 2, 5)

# Sec 135, the fork's offset fix level 5: a wall as thick as a round. A box 20 x 14 x 10 with
# upright edges rounded 2, a face removed 2 inward: each round's offset is no surface but a line,
# its axis, and the walls either side of it meet there in a sharp edge. Sec 106 gave the two long
# edges of such a face one image where the face has no other edge but a seam (a torus between two
# faces); a round between two flats has an arc at either end as well, which shrinks to a point,
# and was passed over -- and where the removed face held such an arc, the round's offset face,
# which has no surface, was carried on to it: an exception of the kernel's (upstream's too, a
# crash in the bench's shell/round-shrunk-to-an-edge). Refused at every face, and made at 1.9 and
# at 2.1. The volumes are the part's less the sharp box the walls leave (top or bottom removed:
# 16 x 10 x 8; a side: 18 x 10 x 6 or 16 x 12 x 6), and, where the removed side runs smoothly
# into a round, plus a quarter tube of radius 2 along each such edge, 6 pi: the lips, as at any
# other wall. A round itself removed leaves the hollow closed, 16 x 10 x 6, as it is at 1.9.
# With the four bottom edges rounded as well the corners are balls; the hollow with the top
# removed is the same sharp box.
def _box_rounded2(uprights, bottom=False):
    box = Part.makeBox(20, 14, 10)
    up = [e for e in box.Edges if abs(e.BoundBox.XLength) < 1e-9 and abs(e.BoundBox.YLength) < 1e-9]
    low = [e for e in box.Edges if abs(e.BoundBox.ZMax) < 1e-9]
    return box.makeFillet(2, up[:uprights] + (low if bottom else []))


def _face_at(shape, x, y, z):
    found = [i + 1 for i, f in enumerate(shape.Faces)
             if f.CenterOfMass.distanceToPoint(App.Vector(x, y, z)) < 1.5]
    assert len(found) == 1, (x, y, z, found)
    return found[0]


def _off_the_axes(shape):
    """Turned by 17 degrees about z and by 31 about the diagonal of x and y, and moved: no
    face along an axis, no seam where a round begins."""
    moved = shape.copy()
    turn = App.Rotation(App.Vector(1, 1, 0), 31).multiply(App.Rotation(App.Vector(0, 0, 1), 17))
    moved.transformShape(App.Placement(App.Vector(3.3, -4.1, 5.7), turn).Matrix, True)
    return moved


_one, _four, _balls = _box_rounded2(1), _box_rounded2(4), _box_rounded2(4, True)
_pi = 3.141592653589793
for _tag, _shape, _at, _volume in (
        ("four_uprights_top", _four, (10, 7, 10), _four.Volume - 1280),
        ("four_uprights_bottom", _four, (10, 7, 0), _four.Volume - 1280),
        ("four_uprights_side_beside_two_rounds", _four, (0, 7, 5), _four.Volume - 1080 + 12 * _pi),
        ("four_uprights_long_side_beside_two_rounds", _four, (10, 0, 5),
         _four.Volume - 1152 + 12 * _pi),
        ("one_upright_top", _one, (10, 7, 10), _one.Volume - 1280),
        ("one_upright_bottom", _one, (10, 7, 0), _one.Volume - 1280),
        ("one_upright_side_beside_the_round", _one, (0, 8, 5), _one.Volume - 1080 + 6 * _pi),
        ("one_upright_side_away_from_it", _one, (10, 14, 5), _one.Volume - 1152),
        ("ball_corners_top", _balls, (10, 7, 10), _balls.Volume - 1280)):
    _name = "box_round2_%s_in2_wall_as_round" % _tag
    _face = _face_at(_shape, *_at)
    thickness_case(_name, _shape, _face, -2.0, "pass", _volume, fix_level=5)
    own_refusal_case(_name + "_refused_level4", _shape, [_face], -2.0, False, 0, fix_level=4)
    if _shape is _four:
        # turned and moved off the axes: the same solid
        thickness_case(_name + "_off_the_axes", _off_the_axes(_shape), _face, -2.0, "pass",
                       _volume, fix_level=5)
for _x, _y in ((1, 1), (1, 13), (19, 1), (19, 13)):
    _face = _face_at(_four, _x, _y, 5)
    _name = "box_round2_four_uprights_round_%d_%d_in2" % (_x, _y)
    _sealed_at_level5_case(_name + "_sealed", _four, _face, -2.0, (_four.Volume, 960.0),
                           _four.Volume - 960)
    _sealed_at_level5_case(_name + "_sealed_off_the_axes", _off_the_axes(_four), _face, -2.0,
                           (_four.Volume, 960.0), _four.Volume - 960)
    # The Intersection join keeps a face of no area for a vanished round, and what comes of it
    # differed from a corner to its mirror image (one of these four made, three refused, with
    # the rule taken there too). The rule is the Arc join's; these are refused, all four, as
    # they are at 1.9 and at 2.1.
    own_refusal_case(_name + "_join_refused", _four, [_face], -2.0, False, 2, 5)
# The Intersection join takes the Arc join's answer where the faces beside the removed one are
# planes (sec 97).
thickness_case("box_round2_four_uprights_top_join_in2_wall_as_round", _four,
               _face_at(_four, 10, 7, 10), -2.0, "pass", _four.Volume - 1280, False, 2,
               fix_level=5)
# Not made, and not to be made wrong: an L with its inner corner rounded 2, a wall beside the
# round removed 2 outward. The round's offset is a line here too, but the arcs at its ends are
# convex and get tubes outward -- tubes round an arc of their own radius, no surfaces either.
# Refused at every level, both joins (invalid, 2996.6462, with the rule taken here).
_ell = Part.Face(Part.makePolygon([App.Vector(*p) for p in (
    (0, 0, 0), (20, 0, 0), (20, 8, 0), (8, 8, 0), (8, 20, 0), (0, 20, 0), (0, 0, 0))])).extrude(
        App.Vector(0, 0, 10))
_ell = _ell.makeFillet(2, [e for e in _ell.Edges if abs(e.BoundBox.ZLength - 10) < 1e-9
                           and abs(e.BoundBox.XMin - 8) < 1e-9 and abs(e.BoundBox.YMin - 8) < 1e-9])
for _join in (0, 2):
    for _level in (0, 5):
        own_refusal_case("ell_inner_round2_wall_out2_%slevel%d_refused" % (
            "join_" if _join else "", _level), _ell, [_face_at(_ell, 15, 8, 5)], 2.0, False, _join,
                         _level)

# Sec 136, level 5: a wall as thick as a round that mitres with the next. The box 20 x 14 x 10
# with its four bottom edges rounded 2 and its uprights sharp: at a wall of 2 each round shrinks
# to a line, but its two long edges differ in length (the wall's runs on past the rounds at
# either end, the floor's ends at them) and get no one image as in sec 135. Every face of the
# answer was built and right, and the wall's offset and the floor's each kept their own edge
# along the line: an open shell, refused, where 1.9 and 2.1 are made. The two edges are sewn
# (BRepOffset_MakeOffset.cxx, sewAlongShrunkRounds). The volumes are the part's less the sharp
# box (the top removed: 16 x 10 x 8; a side: 18 x 10 x 6 or 16 x 12 x 6), plus, where the removed
# side runs smoothly into the round below it, a quarter tube of radius 2 along that edge (10 pi
# or 16 pi), as in sec 135.
_low = _box_rounded2(0, True)
for _tag, _at, _volume in (
        ("top", (10, 7, 10), _low.Volume - 1280),
        ("side_above_a_round", (0, 7, 6), _low.Volume - 1080 + 10 * _pi),
        ("long_side_above_a_round", (10, 0, 6), _low.Volume - 1152 + 16 * _pi)):
    _name = "box_low_round2_%s_in2_wall_as_round" % _tag
    _face = _face_at(_low, *_at)
    thickness_case(_name, _low, _face, -2.0, "pass", _volume, fix_level=5)
    own_refusal_case(_name + "_refused_level4", _low, [_face], -2.0, False, 0, fix_level=4)
    thickness_case(_name + "_off_the_axes", _off_the_axes(_low), _face, -2.0, "pass", _volume,
                   fix_level=5)
thickness_case("box_low_round2_top_join_in2_wall_as_round", _low, _face_at(_low, 10, 7, 10), -2.0,
               "pass", _low.Volume - 1280, False, 2, fix_level=5)
# Left refused: the bottom removed, where the opening's rim is the rounds themselves, and a
# round removed.
own_refusal_case("box_low_round2_bottom_in2_refused", _low, [_face_at(_low, 10, 7, 0)], -2.0,
                 False, 0, 5)
own_refusal_case("box_low_round2_round_in2_refused", _low, [_face_at(_low, 0.6, 7, 0.6)], -2.0,
                 False, 0, 5)
# The L of sec 135 has a round that shrinks to a line too, and is no such round: its long edges
# are alike, and the arcs at its ends get tubes. Every face of it, 2 outward, both joins: refused
# (sewn without asking, four of these came right and two invalid, 2996.6462).
for _join in (0, 2):
    for _face in range(1, len(_ell.Faces) + 1):
        own_refusal_case("ell_inner_round2_face%d_out2_%srefused" % (
            _face, "join_" if _join else ""), _ell, [_face], 2.0, False, _join, 5)


# The sewing takes the two edges on the line and nothing else: its tolerance is twice that of
# those edges and their vertices (5.6e-7 here). Two parts with an edge of 0.01 near a corner:
# one upright edge chamfered by 0.01 (the chamfer's offset is passed by the walls' and lies loose
# among the faces until the shells are chosen), and a step of 0.01 in one wall from the height
# 2.3 up (its inner edge gets a tube, which the hollow's wall runs into 0.2 under the step). The
# answer is the figure by hand to 1e-5, and the shortest edge of the part is in it.
def _small_edge_case(name, shape, volume):
    previous = set_offset_fix_level(5)
    try:
        before = signature(shape)
        short = min(e.Length for e in shape.Edges)
        r = shape.makeThickness([shape.Faces[_face_at(shape, 10, 7, 10) - 1]], -2.0, 1e-7, False,
                                False, 0, 0)
        problems = input_problems(shape, before)
        if not r.isValid() or r.ShapeType != "Solid" or len(r.Shells) != 1:
            problems.append("no valid solid of one shell")
        if abs(r.Volume - volume) > 1e-5:
            problems.append("volume %.6f != %.6f" % (r.Volume, volume))
        if abs(min(e.Length for e in r.Edges) - short) > 1e-9:
            problems.append("shortest edge %.6f, the part's %.6f" % (
                min(e.Length for e in r.Edges), short))
        report(name, not problems, False,
               "; ".join(problems) if problems else "vol=%.6f" % r.Volume)
    except Exception as e:
        report(name, False, False, "EXCEPTION " + str(e).strip().splitlines()[-1][:80])
    finally:
        set_offset_fix_level(previous)


_corner = Part.Face(Part.makePolygon([App.Vector(*p) for p in (
    (-1, -1, 0), (1.01, -1, 0), (-1, 1.01, 0), (-1, -1, 0))])).extrude(App.Vector(0, 0, 10))
_chamfered = _low.cut(_corner).removeSplitter()
_small_edge_case("box_low_round2_upright_chamfer0.01_top_in2", _chamfered,
                 _chamfered.Volume - 1280)
_stepped = _low.cut(Part.makeBox(0.01, 14, 7.7, App.Vector(0, 0, 2.3))).removeSplitter()
# under the step the wall's inner face is at x = 2, over it at x = 2.01, and between the two
# the tube of radius 2 about the step's inner edge (x = 0.01, z = 2.3), from 2.3 - h up
_h = (4 - 1.99 ** 2) ** 0.5
_blend = 0.01 * _h + (_h / 2) * (4 - _h * _h) ** 0.5 + 2 * math.asin(_h / 2) - 2 * _h
_small_edge_case("box_low_round2_wall_step0.01_top_in2", _stepped,
                 _stepped.Volume - (1280 - 10 * (0.01 * 7.7 + _blend)))


# An answer that still holds the offset of a face the offset consumes (level 5, 2027-01-02,
# README sec 137). Half the ball of 5 with its rim rounded 1, shrunk: up to 1 the round's offset
# is a round of 1 less, at 1 it is the circle the round turns about, and past 1 it is no part of
# any right answer -- the shrunk solid is the ball's cap and the flat, meeting in a sharp rim.
# The offset kept the round's face, turned inside out, and called the solid valid: 72.9770 for
# 73.0693 by 1.1, 0.8515 for 8.3776 by 2, 17.7706 for 0.3183 by 2.4. From level 5 such an answer
# is refused. Below it the answer stays what it was.
def _at_level(level, case, *args, **kwargs):
    """A case run at the fork's offset fix level `level`."""
    previous = set_offset_fix_level(level)
    try:
        case(*args, **kwargs)
    finally:
        set_offset_fix_level(previous)


def offset_own_refusal_case(name, shape, value, join=0):
    """makeOffsetShape refused by the offset itself (FreeCAD's CADKernelError, "not done"), not
    by an exception out of it, and the shape given left as it was."""
    before = signature(shape)
    try:
        r = shape.makeOffsetShape(value, 1e-7, False, False, 0, join)
        report(
            name,
            False,
            False,
            "answered: %s valid=%s vol=%.4f" % (r.ShapeType, r.isValid(), r.Volume),
        )
    except Part.OCCError as e:
        report(
            name, False, False, "an exception of the kernel's: %s" % " ".join(str(e).split())[:90]
        )
    except App.Base.FreeCADError:
        problems = input_problems(shape, before)
        report(name, not problems, False, "; ".join(problems) if problems else "refused")


_ball5_half = Part.makeSphere(5).common(Part.makeBox(20, 20, 10, App.Vector(-10, -10, 0)))
_ball5_round = _ball5_half.makeFillet(
    1,
    [
        _e
        for _e in _ball5_half.Edges
        if not _e.Degenerated
        and _e.Curve.TypeId == "Part::GeomCircle"
        and abs(_e.Curve.Radius - 5) < 1e-9
        and abs(_e.Curve.Center.z) < 1e-9
        and abs(abs(_e.Curve.Axis.z) - 1) < 1e-9
    ],
)
for _t in (1.1, 1.5, 2.0, 2.4):
    for _join, _word in ((0, ""), (2, "inter_join_")):
        _at_level(
            5,
            offset_own_refusal_case,
            "half_ball5_rim_round1_offset_in%g_%sround_consumed_refused" % (_t, _word),
            _ball5_round,
            -_t,
            join=_join,
        )
# (level 4: as it was, wrong and called valid)
_at_level(
    4,
    offset_case,
    "half_ball5_rim_round1_offset_in1.5_level4_as_it_was",
    _ball5_round,
    -1.5,
    "pass",
    33.2974,
    exact=False,
)
# Not consumed, and right at level 5 as before: the round shrunk to less than itself, and to
# the circle it turns about (the cap of the ball of 4 above z = 1, 27 pi).
_at_level(
    5, offset_case, "half_ball5_rim_round1_offset_in0.5", _ball5_round, -0.5, "pass", 156.8668
)
_at_level(
    5,
    offset_case,
    "half_ball5_rim_round1_offset_in1_round_to_a_circle",
    _ball5_round,
    -1.0,
    "pass",
    27 * math.pi,
)
# Open at its flat, a wall of 1: the cavity is that cap and, below it, the disc of sqrt(15)
# and 1 high less the quarter of the tube of 1 about the opening's rim.
_wall = _ball5_round.Volume - (
    27 * math.pi + 15 * math.pi - 2 * math.pi * (15**0.5 - 4 / (3 * math.pi)) * math.pi / 4
)
thickness_case(
    "half_ball5_rim_round1_flat_in1",
    _ball5_round,
    [_i + 1 for _i, _f in enumerate(_ball5_round.Faces) if _f.Surface.TypeId == "Part::GeomPlane"],
    -1.0,
    "pass",
    _wall,
    fix_level=5,
)
# A cone open at its base, its tip consumed and the rest right: as before.
thickness_case(
    "cone_r6_h8_base_in1_tip_consumed",
    Part.makeCone(6, 0, 8),
    [
        _i + 1
        for _i, _f in enumerate(Part.makeCone(6, 0, 8).Faces)
        if _f.Surface.TypeId == "Part::GeomPlane"
    ],
    -1.0,
    "pass",
    6965 * math.pi / 144,
    fix_level=5,
)
# And made where it was refused: a cylinder of 4 by 6 with its bottom rim rounded 1, open at its
# top, walls of 1.2 and of 2 with the Intersection join. That join's first answer held the
# round's offset (178.43 for 178.2761) and was called valid, so the Arc join's, which is right
# and is taken where the two joins cannot differ, was never asked, and a later test refused.
_cyl46 = Part.makeCylinder(4, 6)
_cyl46_round = _cyl46.makeFillet(
    1,
    [
        _e
        for _e in _cyl46.Edges
        if not _e.Degenerated
        and _e.Curve.TypeId == "Part::GeomCircle"
        and abs(_e.Curve.Center.z) < 1e-9
    ],
)
_top = [
    _i + 1
    for _i, _f in enumerate(_cyl46_round.Faces)
    if _f.Surface.TypeId == "Part::GeomPlane" and abs(_f.CenterOfMass.z - 6) < 1e-9
]
for _t in (1.2, 2.0):
    thickness_case(
        "cylinder_r4_h6_rim_round1_top_in%g_inter_join" % _t,
        _cyl46_round,
        _top,
        -_t,
        "pass",
        _cyl46_round.Volume - math.pi * (4 - _t) ** 2 * (6 - _t),
        join=2,
        fix_level=5,
    )

# Open, and not this fix's: a face consumed in part whose answer is wrong. A ring of 10 and 3
# grown by more than 7 closes its hole. The answer is one face and called valid, and short of
# the right one, the disc of 3 + d about (10, 0) right of the axis, turned about it: 20135.9669
# for 20136.0145 by 7.1, 23884.4427 for 23900.0064 by 8, 33359.2629 for 33618.9272 by 10, at
# every level; up to 7 it is right.
_at_level(
    5,
    offset_case,
    "ring_r10_r3_offset_out10_hole_closed",
    Part.makeTorus(10, 3),
    10.0,
    "xfail",
    33618.9272,
    exact=False,
)


counts = {}
for _, verdict, _ in results:
    counts[verdict] = counts.get(verdict, 0) + 1
emit("---")
emit("summary: " + "  ".join("%s=%d" % kv for kv in sorted(counts.items())))
failed = counts.get("FAIL", 0)
if counts.get("UNEXPECTED-PASS"):
    emit("NOTE: xfail case(s) now pass - promote them to 'pass' with their volume.")
sys.stdout.flush()
os._exit(1 if failed else 0)
