// bend_past_its_radius.cpp: a sheet thickened by more than its bend's radius.
//
// A cup is a floor, a bend and a wall, turned about an axis. Thickened to the inside by more than
// the bend's radius the bend turns inside out and is no part of the answer: the moved floor and
// the moved wall meet in a circle instead, and each ends there. The kernel does not store the
// bend's moved face, and yet it gave the floor and the wall the moved edges they had shared with
// it; the floor then had two circles, its own of the bend's side and the new one within it, and
// the fork's loops made of them the ring between the two where the floor is the disk within the
// new circle: a shell that does not close (README.md here, sec 126). Upstream 8.0.1 makes the
// three cups, by the order its loops happen to come in; the two bowls it does not make either.
//
// The rows: the three cups of brep-bench (models/bench_LICENSE.md in the boolean suite); a bowl
// whose wall is an arc turned about the axis, so that the moved wall is no cylinder and the new
// edge no circle of its surface; the same bowl sewn of three faces made on their surfaces, its
// rim then in two halves and its wall a torus whose seam along the profile lies in the piece of
// the moved wall that is cut away. The values of the cups are brep-bench's, in closed form; the
// bowl's are of its section, a polygon of 20000 sides an arc, turned about the axis (Pappus).
//
// A cup whose outline is a rounded slot: the floor a plane, the bend two quarter cylinders along
// the sides and two halves of a quarter torus round the ends, the wall one face on the surface one
// closed BSpline makes pushed up. The moved floor and the moved wall then meet in one closed edge
// that is no circle, a slot whose ends have a radius of 0.2, the wall's 2.3 less the 2.1 it is
// moved by; the floor's moved edges are two lines and two arcs 1.1 beyond it, the wall's the
// pieces of its lower edge. The outline run either way; and thickened to the outside, where no
// face turns inside out. Upstream 8.0.1 gives no solid to the inside, and one of 757.4836 or
// 758.6981 to the outside, by the way the outline runs, where 747.5411 is due.
//
// The last row is OPEN: the same profile pushed straight, where the moved floor and wall meet in
// a line and the loops are of several edges each. The fork and upstream both give a shell that is
// not valid there. The row says so, and fails the day the answer is right, to be turned then.
//
// Build against an OCCT install, and run:
//   c++ -std=c++17 -O1 -I<prefix>/include/opencascade bend_past_its_radius.cpp -o bend \
//       -L<prefix>/lib -lTKernel -lTKMath -lTKBRep -lTKG2d -lTKG3d -lTKGeomBase -lTKTopAlgo \
//       -lTKPrim -lTKOffset -Wl,-rpath,<prefix>/lib -Wl,-rpath-link,<prefix>/lib
//   ./bend      # a line per case, exits 1 on a failure
#include <BRepBuilderAPI_MakeEdge.hxx>
#include <BRepBuilderAPI_MakeFace.hxx>
#include <BRepBuilderAPI_MakeWire.hxx>
#include <BRepBuilderAPI_Sewing.hxx>
#include <BRepCheck_Analyzer.hxx>
#include <BRepGProp.hxx>
#include <BRepOffset_MakeOffset.hxx>
#include <BRepPrimAPI_MakePrism.hxx>
#include <BRepPrimAPI_MakeRevol.hxx>
#include <GC_MakeArcOfCircle.hxx>
#include <GC_MakeSegment.hxx>
#include <GeomConvert.hxx>
#include <GeomConvert_CompCurveToBSplineCurve.hxx>
#include <Geom_BSplineCurve.hxx>
#include <Geom_BoundedCurve.hxx>
#include <GProp_GProps.hxx>
#include <Geom_Circle.hxx>
#include <Geom_TrimmedCurve.hxx>
#include <Standard_Failure.hxx>
#include <TopExp_Explorer.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Edge.hxx>
#include <TopoDS_Face.hxx>
#include <TopoDS_Wire.hxx>
#include <gp.hxx>
#include <gp_Ax2.hxx>
#include <gp_Ax3.hxx>
#include <gp_Circ.hxx>
#include <gp_Cylinder.hxx>
#include <gp_Pln.hxx>
#include <gp_Torus.hxx>

#include <cmath>
#include <cstdio>
#include <string>

static int failures = 0;

static const double PI = 3.14159265358979323846;

static double radians(const double theDegrees)
{
  return theDegrees * PI / 180.;
}

// A point of the profile's half-plane: the distance from the axis, and the height.
static gp_Pnt at(const double theRho, const double theZ)
{
  return gp_Pnt(theRho, 0., theZ);
}

static TopoDS_Edge line(const gp_Pnt& theFrom, const gp_Pnt& theTo)
{
  return BRepBuilderAPI_MakeEdge(theFrom, theTo).Edge();
}

// The quarter circle of a bend about (theRho, theZ) from under its centre out and up.
static TopoDS_Edge quarter(const double theRho, const double theZ, const double theRadius)
{
  const double aHalf = theRadius * std::sqrt(0.5);
  return BRepBuilderAPI_MakeEdge(GC_MakeArcOfCircle(at(theRho, theZ - theRadius),
                                                    at(theRho + aHalf, theZ - aHalf),
                                                    at(theRho + theRadius, theZ))
                                   .Value())
    .Edge();
}

// The arc of the circle about (theRho, theZ) from theStart to theEnd, the circle's first axis
// along +rho: its parameter is the angle from +rho toward +z.
static TopoDS_Edge arc(const double theRho,
                       const double theZ,
                       const double theRadius,
                       const double theStart,
                       const double theEnd)
{
  const gp_Ax2 anAxes(at(theRho, theZ), gp_Dir(0., -1., 0.), gp_Dir(1., 0., 0.));
  return BRepBuilderAPI_MakeEdge(
           new Geom_TrimmedCurve(new Geom_Circle(anAxes, theRadius), theStart, theEnd))
    .Edge();
}

static TopoDS_Wire wire(const TopoDS_Edge& theE1,
                        const TopoDS_Edge& theE2,
                        const TopoDS_Edge& theE3)
{
  BRepBuilderAPI_MakeWire aMake;
  aMake.Add(theE1);
  aMake.Add(theE2);
  aMake.Add(theE3);
  return aMake.Wire();
}

// A cup: a floor out to theFloor, a bend of theBend, a wall up to theTop.
static TopoDS_Wire cupProfile(const double theFloor, const double theBend, const double theTop)
{
  return wire(line(at(0., 0.), at(theFloor, 0.)),
              quarter(theFloor, theBend, theBend),
              line(at(theFloor + theBend, theBend), at(theFloor + theBend, theTop)));
}

static TopoDS_Shape turned(const TopoDS_Wire& theProfile)
{
  return BRepPrimAPI_MakeRevol(theProfile, gp::OZ()).Shape();
}

// The bowl: a floor out to 4; a bend of radius 2 about (4, 2) from 270 to 350 degrees; a wall,
// the arc of radius 5 from 350 to 60 degrees about the point that makes it tangent to the bend.
static const double BOWL_START = radians(-10.);
static const double BOWL_END   = radians(60.);
static const double BOWL_WALL  = 5.;

static void bowlWallCentre(double& theRho, double& theZ)
{
  theRho = 4. + 2. * std::cos(BOWL_START) - BOWL_WALL * std::cos(BOWL_START);
  theZ   = 2. + 2. * std::sin(BOWL_START) - BOWL_WALL * std::sin(BOWL_START);
}

static TopoDS_Shape bowlTurned()
{
  double aRho, aZ;
  bowlWallCentre(aRho, aZ);
  return turned(wire(line(at(0., 0.), at(4., 0.)),
                     arc(4., 2., 2., radians(270.), 2. * PI + BOWL_START),
                     arc(aRho, aZ, BOWL_WALL, BOWL_START, BOWL_END)));
}

// The same bowl of three faces made on their surfaces by their parameters, and sewn: the wall a
// torus face from BOWL_START to BOWL_END, its seam along the profile at 0.
static TopoDS_Shape bowlSewn()
{
  double aRho, aZ;
  bowlWallCentre(aRho, aZ);
  const gp_Dir      anUp(0., 0., 1.), aDown(0., 0., -1.);
  const TopoDS_Edge aRim = BRepBuilderAPI_MakeEdge(gp_Circ(gp_Ax2(gp::Origin(), aDown), 4.)).Edge();
  const TopoDS_Face aFloor = BRepBuilderAPI_MakeFace(gp_Pln(gp_Ax3(gp::Origin(), aDown)),
                                                     BRepBuilderAPI_MakeWire(aRim).Wire())
                               .Face();
  const TopoDS_Face aBend =
    BRepBuilderAPI_MakeFace(gp_Torus(gp_Ax3(gp_Pnt(0., 0., 2.), anUp), 4., 2.),
                            0.,
                            2. * PI,
                            radians(270.),
                            2. * PI + BOWL_START)
      .Face();
  const TopoDS_Face aWall =
    BRepBuilderAPI_MakeFace(gp_Torus(gp_Ax3(gp_Pnt(0., 0., aZ), anUp), aRho, BOWL_WALL),
                            0.,
                            2. * PI,
                            BOWL_START,
                            BOWL_END)
      .Face();
  BRepBuilderAPI_Sewing aSew(1.e-6);
  aSew.Add(aFloor);
  aSew.Add(aBend);
  aSew.Add(aWall);
  aSew.Perform();
  TopExp_Explorer anExp(aSew.SewedShape(), TopAbs_SHELL);
  return anExp.More() ? anExp.Current() : TopoDS_Shape();
}

// The cup of a floor out to 4, a bend of 2 and a wall up to 10, of three faces made on their
// surfaces and sewn, each surface turned about the axis by its own angle: the seams of the bend and
// of the wall, a cylinder, lie theBendTurn and theWallTurn degrees from where the floor's rim
// begins, and the moved edges and the new one cross them away from their ends.
static TopoDS_Shape cupSewn(const double theBendTurn, const double theWallTurn)
{
  const gp_Dir      anUp(0., 0., 1.), aDown(0., 0., -1.);
  const gp_Dir      aBendX(std::cos(radians(theBendTurn)), std::sin(radians(theBendTurn)), 0.);
  const gp_Dir      aWallX(std::cos(radians(theWallTurn)), std::sin(radians(theWallTurn)), 0.);
  const TopoDS_Edge aRim = BRepBuilderAPI_MakeEdge(gp_Circ(gp_Ax2(gp::Origin(), aDown), 4.)).Edge();
  const TopoDS_Face aFloor = BRepBuilderAPI_MakeFace(gp_Pln(gp_Ax3(gp::Origin(), aDown)),
                                                     BRepBuilderAPI_MakeWire(aRim).Wire())
                               .Face();
  const TopoDS_Face aBend =
    BRepBuilderAPI_MakeFace(gp_Torus(gp_Ax3(gp_Pnt(0., 0., 2.), anUp, aBendX), 4., 2.),
                            0.,
                            2. * PI,
                            radians(270.),
                            2. * PI)
      .Face();
  const TopoDS_Face aWall =
    BRepBuilderAPI_MakeFace(gp_Cylinder(gp_Ax3(gp_Pnt(0., 0., 2.), anUp, aWallX), 6.),
                            0.,
                            2. * PI,
                            0.,
                            8.)
      .Face();
  BRepBuilderAPI_Sewing aSew(1.e-6);
  aSew.Add(aFloor);
  aSew.Add(aBend);
  aSew.Add(aWall);
  aSew.Perform();
  TopExp_Explorer anExp(aSew.SewedShape(), TopAbs_SHELL);
  return anExp.More() ? anExp.Current() : TopoDS_Shape();
}

// The outline of a rounded slot at theZ: two sides 2 * theHalf long and theRadius from the middle
// line, and two half circles; begun at the near end of the side at -y, and run from there toward +x
// or, theIsBack, toward -x.
static void slot(const double            theHalf,
                 const double            theRadius,
                 const double            theZ,
                 const bool              theIsBack,
                 occ::handle<Geom_Curve> theParts[4])
{
  const double aWay = theIsBack ? -1. : 1.;
  const gp_Pnt aP1(-aWay * theHalf, -theRadius, theZ), aP2(aWay * theHalf, -theRadius, theZ);
  const gp_Pnt aP3(aWay * theHalf, theRadius, theZ), aP4(-aWay * theHalf, theRadius, theZ);
  theParts[0] = GC_MakeSegment(aP1, aP2).Value();
  theParts[1] =
    GC_MakeArcOfCircle(aP2, gp_Pnt(aWay * (theHalf + theRadius), 0., theZ), aP3).Value();
  theParts[2] = GC_MakeSegment(aP3, aP4).Value();
  theParts[3] =
    GC_MakeArcOfCircle(aP4, gp_Pnt(-aWay * (theHalf + theRadius), 0., theZ), aP1).Value();
}

// The cup with a rounded slot for its outline: sides 10 long, a floor out to 1.3 from the middle
// line, a bend of 1, a wall 2.3 from the middle line and up to 6. Six faces made on their
// surfaces and sewn; the wall one face, its outline one closed BSpline.
static TopoDS_Shape slotCup(const bool theIsBack)
{
  const double            aHalf = 5., aBend = 1., aWall = 2.3, aTop = 6., aFloor = aWall - aBend;
  const gp_Dir            anUp(0., 0., 1.), aDown(0., 0., -1.), anAlong(1., 0., 0.);
  occ::handle<Geom_Curve> aParts[4];
  slot(aHalf, aFloor, 0., false, aParts);
  BRepBuilderAPI_MakeWire aRim;
  for (int i = 0; i < 4; ++i)
  {
    aRim.Add(BRepBuilderAPI_MakeEdge(aParts[i]).Edge());
  }
  BRepBuilderAPI_Sewing aSew(1.e-6);
  aSew.Add(BRepBuilderAPI_MakeFace(gp_Pln(gp_Ax3(gp::Origin(), aDown)), aRim.Wire()).Face());
  // the bend along the two sides, and round the two ends
  aSew.Add(BRepBuilderAPI_MakeFace(
             gp_Cylinder(gp_Ax3(gp_Pnt(-aHalf, -aFloor, aBend), anAlong, aDown), aBend),
             1.5 * PI,
             2. * PI,
             0.,
             2. * aHalf)
             .Face());
  aSew.Add(BRepBuilderAPI_MakeFace(
             gp_Cylinder(gp_Ax3(gp_Pnt(-aHalf, aFloor, aBend), anAlong, aDown), aBend),
             0.,
             0.5 * PI,
             0.,
             2. * aHalf)
             .Face());
  aSew.Add(BRepBuilderAPI_MakeFace(
             gp_Torus(gp_Ax3(gp_Pnt(aHalf, 0., aBend), anUp, anAlong), aFloor, aBend),
             -0.5 * PI,
             0.5 * PI,
             1.5 * PI,
             2. * PI)
             .Face());
  aSew.Add(BRepBuilderAPI_MakeFace(
             gp_Torus(gp_Ax3(gp_Pnt(-aHalf, 0., aBend), anUp, anAlong), aFloor, aBend),
             0.5 * PI,
             1.5 * PI,
             1.5 * PI,
             2. * PI)
             .Face());
  // the wall: the outline in one BSpline, its joints made smooth in its parameter too
  slot(aHalf, aWall, aBend, theIsBack, aParts);
  GeomConvert_CompCurveToBSplineCurve aJoin;
  for (int i = 0; i < 4; ++i)
  {
    if (!aJoin.Add(occ::down_cast<Geom_BoundedCurve>(aParts[i]), 1.e-7, true))
    {
      return TopoDS_Shape();
    }
  }
  occ::handle<Geom_BSplineCurve> anOutline = aJoin.BSplineCurve();
  GeomConvert::C0BSplineToC1BSplineCurve(anOutline, 1.e-7, 1.e-7);
  aSew.Add(
    BRepPrimAPI_MakePrism(BRepBuilderAPI_MakeEdge(anOutline).Edge(), gp_Vec(0., 0., aTop - aBend))
      .Shape());
  aSew.Perform();
  TopExp_Explorer anExp(aSew.SewedShape(), TopAbs_SHELL);
  return anExp.More() ? anExp.Current() : TopoDS_Shape();
}

static int count(const TopoDS_Shape& theS, const TopAbs_ShapeEnum theType)
{
  int aNb = 0;
  for (TopExp_Explorer anExp(theS, theType); anExp.More(); anExp.Next())
  {
    ++aNb;
  }
  return aNb;
}

// The sheet thickened by theT (BRepOffset_MakeOffset: Skin, every pair of faces intersected, the
// Arc join, thickening): one valid solid of theVolume and theArea. With theIsOpen the row is known
// to be wrong, and fails when it is right.
static void check(const char*         theName,
                  const TopoDS_Shape& theSheet,
                  const double        theT,
                  const double        theVolume,
                  const double        theArea,
                  const bool          theIsOpen = false)
{
  std::string aText;
  bool        isRight = false, isSheetValid = true;
  try
  {
    // a sheet the check calls not valid before anything is done to it (the slot's cup with its
    // outline run forward is one on Windows, README.md here, sec 126) makes every answer not valid:
    // that is said of the row and not counted against the offset, the rest of the answer still is
    isSheetValid = BRepCheck_Analyzer(theSheet).IsValid();
    BRepOffset_MakeOffset aMake;
    aMake.Initialize(theSheet, theT, 1.e-7, BRepOffset_Skin, true, false, GeomAbs_Arc, true);
    aMake.MakeOffsetShape();
    if (!aMake.IsDone())
    {
      aText = "no result";
    }
    else
    {
      const TopoDS_Shape& aR    = aMake.Shape();
      const int           aNbSo = count(aR, TopAbs_SOLID), aNbSh = count(aR, TopAbs_SHELL);
      const bool          isValid = BRepCheck_Analyzer(aR).IsValid();
      GProp_GProps        aV, anA;
      BRepGProp::VolumeProperties(aR, aV);
      BRepGProp::SurfaceProperties(aR, anA);
      isRight = aNbSo == 1 && aNbSh == 1 && (isValid || !isSheetValid)
                && std::abs(aV.Mass() - theVolume) <= 1.e-6 * theVolume
                && std::abs(anA.Mass() - theArea) <= 1.e-6 * theArea;
      char aBuf[160];
      std::snprintf(aBuf,
                    sizeof(aBuf),
                    "solids %d shells %d faces %d %s volume %.4f area %.4f",
                    aNbSo,
                    aNbSh,
                    count(aR, TopAbs_FACE),
                    isValid ? "valid" : "NOT valid",
                    aV.Mass(),
                    anA.Mass());
      aText = aBuf;
    }
  }
  catch (Standard_Failure const& theFailure)
  {
    aText = std::string("exception ") + theFailure.what();
  }
  const bool  isOk = theIsOpen ? !isRight : isRight;
  const char* aWord =
    theIsOpen ? (isRight ? "NOW RIGHT, turn the row" : "OPEN") : (isRight ? "PASS" : "FAIL");
  if (!isSheetValid)
  {
    aText = "THE SHEET IS NOT VALID; " + aText;
  }
  std::printf("%-44s %s  %s (wanted %.4f %.4f)\n",
              theName,
              aWord,
              aText.c_str(),
              theVolume,
              theArea);
  if (!isOk)
  {
    ++failures;
  }
}

int main()
{
  // brep-bench's cups: thicken/cup-past-its-bend, narrow-cup-thickened-twice-its-bend,
  // pan-thickened-three-times-its-bend
  check("cup_bend2_in3",
        turned(cupProfile(4., 2., 10.)),
        -3.,
        903.1013080004373,
        700.99218061949393);
  check("narrow_cup_bend2_in4",
        turned(cupProfile(3., 2., 10.)),
        -4.,
        741.99042978671788,
        480.19104198756845);
  check("pan_bend1_in3",
        turned(cupProfile(5., 1., 8.)),
        -3.,
        755.61790173794862,
        605.4099216908402);
  // the first cup sewn, the seams of its bend and of its wall turned away from the rim's ends
  check("cup_bend2_in3_sewn_seams_turned_70_200",
        cupSewn(70., 200.),
        -3.,
        903.1013080004373,
        700.99218061949393);
  check("cup_bend2_in3_sewn_seams_turned_180_90",
        cupSewn(180., 90.),
        -3.,
        903.1013080004373,
        700.99218061949393);
  // the bowl, its wall an arc: turned whole, and sewn with the wall's seam in the piece cut away
  check("bowl_bend2_in3_turned", bowlTurned(), -3., 554.1948239136236, 451.71912061793057);
  check("bowl_bend2_in3_sewn_seam_in_the_cut",
        bowlSewn(),
        -3.,
        554.1948239136236,
        451.71912061793057);
  // the cup with a rounded slot for its outline, the new edge no circle and its ends sharp: the
  // outline run either way; to the outside nothing turns inside out
  check("slot_cup_bend1_in2.1", slotCup(false), -2.1, 352.53193004910696, 399.6154298587157);
  check("slot_cup_bend1_in2.1_outline_run_back",
        slotCup(true),
        -2.1,
        352.53193004910696,
        399.6154298587157);
  check("slot_cup_bend1_out2.1", slotCup(false), 2.1, 747.541089668372, 807.3823859598211);
  check("slot_cup_bend1_out2.1_outline_run_back",
        slotCup(true),
        2.1,
        747.541089668372,
        807.3823859598211);
  // within the bend's radius nothing turns inside out, as before: the floor's slab, the bend's
  // quarter ring turned about the axis, the wall's tube
  check("cup_bend2_in1",
        turned(cupProfile(4., 2., 10.)),
        -1.,
        400.60402809662696,
        837.8599704851349);
  // OPEN: the cup's profile pushed straight, 10 long
  check("straight_bend2_in3",
        BRepPrimAPI_MakePrism(cupProfile(4., 2., 10.), gp_Vec(0., 10., 0.)).Shape(),
        -3.,
        381.41592650359996,
        387.69911183661793,
        true);
  return failures == 0 ? 0 : 1;
}
