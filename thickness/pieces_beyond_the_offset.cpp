// The pieces of a moved face that lie beyond the line two offsets meet in (thickness/README.md,
// sec 131): a sheet bent by a round and moved toward the round's inside by more than its radius.
// The floor's offset and the wall's cross; the loops build each in two pieces, the right one and a
// strip beyond the other face's offset, and both were kept -- four faces in two shells, an area of
// 120 for 100, called valid. From fix level 5 a piece that hangs (has an edge no other piece runs
// along) and lies nearer to another moved face than that face is moved, is taken away.
//
// The rows, all by the kernel's own maker (BRepOffset_MakeOffset: Skin, every pair of faces
// intersected, the Arc join, no thickening), at fix level 5 unless the name says otherwise:
//   straight_bend2_in3          the sheet: floor, round of 2, wall, pushed 10; moved by 3
//   straight_bend2_in3_level4   the same at level 4: as before, 120 (no old document moves)
//   bend_and_wall_*             the floor run on to a second wall facing the first, the two walls'
//                               offsets 0.003 and 0.3 apart: each true piece hangs and is just
//                               over the offset value from the other wall, and stays
//   wall_and_finger_out2        a wall with a finger pointing at it: the wall's offset is cut in
//                               two pieces that are both right, and both stay
//   wall_finger_and_back_out2   the same sheet led on round to a second wall that stands behind
//                               one of the two pieces, 1.2 from it, with its BACK to it: a sheet
//                               is moved to one side only, the back takes no room, and the piece
//                               stays (asked on both sides it went, and the shell left was valid)
//   stair_of_10_in3             ten such bends in a row, every floor and riser in two pieces
//   dumbbell_skin_in1.5         a closed sheet with ends (the skin of a plate of two squares and a
//                               neck): its pieces beyond are closed in by others, none hangs, and
//                               the answer is the one of level 4 (a wrong one: OPEN)
//   straight_bend2_thick_in3    the sheet thickened: its end walls are built edge by edge and
//                               overlap, the answer was a shell that is not valid; with the strips
//                               gone it is refused (OPEN: the right solid is 381.4159, 387.6991)
//
// Build against an OCCT install, and run:
//   c++ -std=c++17 -O1 -I<prefix>/include/opencascade pieces_beyond_the_offset.cpp -o pieces \
//       -L<prefix>/lib -lTKernel -lTKMath -lTKBRep -lTKG2d -lTKG3d -lTKGeomBase -lTKTopAlgo \
//       -lTKPrim -lTKOffset -Wl,-rpath,<prefix>/lib -Wl,-rpath-link,<prefix>/lib
//   ./pieces     # a line per case, exits 1 on a failure
#include <BRepAdaptor_Surface.hxx>
#include <BRepBuilderAPI_MakeEdge.hxx>
#include <BRepBuilderAPI_MakeFace.hxx>
#include <BRepBuilderAPI_MakeWire.hxx>
#include <BRepCheck_Analyzer.hxx>
#include <BRepGProp.hxx>
#include <BRepOffset.hxx>
#include <BRepOffset_MakeOffset.hxx>
#include <BRepPrimAPI_MakePrism.hxx>
#include <GC_MakeArcOfCircle.hxx>
#include <GProp_GProps.hxx>
#include <Standard_Failure.hxx>
#include <TopExp_Explorer.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Shape.hxx>
#include <gp_Pln.hxx>
#include <gp_Pnt.hxx>
#include <gp_Vec.hxx>

#include <cmath>
#include <cstdio>
#include <string>
#include <vector>

static int failures = 0;

static gp_Pnt at(const double theX, const double theZ)
{
  return gp_Pnt(theX, 0., theZ);
}

// A profile in the xz plane: lines between the points, and where three points are given as an
// arc (start, a point on it, end), the arc.
struct Part
{
  bool   IsArc;
  double X1, Z1, XM, ZM, X2, Z2;
};

static Part line(const double theX1, const double theZ1, const double theX2, const double theZ2)
{
  return {false, theX1, theZ1, 0., 0., theX2, theZ2};
}

static Part arc(const double theX1,
                const double theZ1,
                const double theXM,
                const double theZM,
                const double theX2,
                const double theZ2)
{
  return {true, theX1, theZ1, theXM, theZM, theX2, theZ2};
}

static TopoDS_Shape pushed(const std::vector<Part>& theParts, const double theWide = 10.)
{
  BRepBuilderAPI_MakeWire aW;
  for (const Part& aP : theParts)
  {
    if (aP.IsArc)
    {
      aW.Add(BRepBuilderAPI_MakeEdge(
               GC_MakeArcOfCircle(at(aP.X1, aP.Z1), at(aP.XM, aP.ZM), at(aP.X2, aP.Z2)).Value())
               .Edge());
    }
    else
    {
      aW.Add(BRepBuilderAPI_MakeEdge(at(aP.X1, aP.Z1), at(aP.X2, aP.Z2)).Edge());
    }
  }
  return BRepPrimAPI_MakePrism(aW.Wire(), gp_Vec(0., theWide, 0.)).Shape();
}

static const double S2 = std::sqrt(0.5);

// the floor z = 0 from theStart to 4, a round of 2 about (4, 2), the wall x = 6 up to z = 10;
// with theHasWall a second wall up from the floor's start
static TopoDS_Shape bend(const double theStart = 0., const bool theHasWall = false)
{
  std::vector<Part> aParts;
  if (theHasWall)
  {
    aParts.push_back(line(theStart, 10., theStart, 0.));
  }
  aParts.push_back(line(theStart, 0., 4., 0.));
  aParts.push_back(arc(4., 0., 4. + 2. * S2, 2. - 2. * S2, 6., 2.));
  aParts.push_back(line(6., 2., 6., 10.));
  return pushed(aParts);
}

// a wall x = 0 up to z = 20, a roof to x = 8, and a finger from there back to x = 3 between
// z = 12 and z = 8
static TopoDS_Shape wallAndFinger()
{
  return pushed({line(0., 0., 0., 20.),
                 line(0., 20., 8., 20.),
                 line(8., 20., 8., 12.),
                 line(8., 12., 3., 12.),
                 line(3., 12., 3., 8.),
                 line(3., 8., 8., 8.)});
}

// the wall and the finger, led on from the finger's end down to z = -5, back to x = 3.2 and up to
// z = 6.5: a second wall, moved away from the first
static TopoDS_Shape wallFingerAndBack()
{
  return pushed({line(0., 0., 0., 20.),
                 line(0., 20., 8., 20.),
                 line(8., 20., 8., 12.),
                 line(8., 12., 3., 12.),
                 line(3., 12., 3., 8.),
                 line(3., 8., 8., 8.),
                 line(8., 8., 8., -5.),
                 line(8., -5., 3.2, -5.),
                 line(3.2, -5., 3.2, 6.5)});
}

// theNb steps, each a floor of 8, a round of 2, a riser of 8, a round of 2 the other way; and a
// last floor
static TopoDS_Shape stair(const int theNb)
{
  std::vector<Part> aParts;
  double            aX = 0., aZ = 0.;
  for (int i = 0; i < theNb; ++i)
  {
    aParts.push_back(line(aX, aZ, aX + 8., aZ));
    aX += 8.;
    aParts.push_back(arc(aX, aZ, aX + 2. * S2, aZ + 2. - 2. * S2, aX + 2., aZ + 2.));
    aX += 2.;
    aZ += 2.;
    aParts.push_back(line(aX, aZ, aX, aZ + 8.));
    aZ += 8.;
    aParts.push_back(arc(aX, aZ, aX + 2. - 2. * S2, aZ + 2. * S2, aX + 2., aZ + 2.));
    aX += 2.;
    aZ += 2.;
  }
  aParts.push_back(line(aX, aZ, aX + 8., aZ));
  return pushed(aParts);
}

// the skin of the plate of two squares of 10 joined by a neck 4 long and 2 wide, 6 high: a
// closed shell, no solid
static TopoDS_Shape dumbbellSkin()
{
  const double            aPts[12][2] = {{0, 0},
                                         {10, 0},
                                         {10, 4},
                                         {14, 4},
                                         {14, 0},
                                         {24, 0},
                                         {24, 10},
                                         {14, 10},
                                         {14, 6},
                                         {10, 6},
                                         {10, 10},
                                         {0, 10}};
  BRepBuilderAPI_MakeWire aW;
  for (int i = 0; i < 12; ++i)
  {
    const int j = (i + 1) % 12;
    aW.Add(BRepBuilderAPI_MakeEdge(gp_Pnt(aPts[i][0], aPts[i][1], 0.),
                                   gp_Pnt(aPts[j][0], aPts[j][1], 0.))
             .Edge());
  }
  const TopoDS_Shape aSolid =
    BRepPrimAPI_MakePrism(BRepBuilderAPI_MakeFace(aW.Wire()).Face(), gp_Vec(0., 0., 6.)).Shape();
  return TopExp_Explorer(aSolid, TopAbs_SHELL).Current();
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

// what an offset gave
struct Answer
{
  bool   IsDone   = false;
  bool   IsValid  = false;
  int    NbShells = 0, NbFaces = 0;
  double Area = 0.;
  // the faces on the plane x = PlaneX, when asked
  int         NbOnPlane   = 0;
  double      AreaOnPlane = 0.;
  std::string Text;
};

static Answer offset(const TopoDS_Shape& theSheet,
                     const double        theT,
                     const int           theLevel,
                     const bool          theIsThick = false,
                     const double*       thePlaneX  = nullptr)
{
  Answer    anA;
  const int aPrevious = BRepOffset_SetFixLevel(theLevel);
  try
  {
    BRepOffset_MakeOffset aMake;
    aMake.Initialize(theSheet, theT, 1.e-7, BRepOffset_Skin, true, false, GeomAbs_Arc, theIsThick);
    aMake.MakeOffsetShape();
    if (!aMake.IsDone() || aMake.Shape().IsNull())
    {
      anA.Text = "no result";
    }
    else
    {
      const TopoDS_Shape& aR = aMake.Shape();
      anA.IsDone             = true;
      anA.IsValid            = BRepCheck_Analyzer(aR).IsValid();
      anA.NbShells           = count(aR, TopAbs_SHELL);
      anA.NbFaces            = count(aR, TopAbs_FACE);
      GProp_GProps aG;
      BRepGProp::SurfaceProperties(aR, aG);
      anA.Area = aG.Mass();
      char aBuf[200];
      std::snprintf(aBuf,
                    sizeof(aBuf),
                    "shells %d faces %d %s area %.4f",
                    anA.NbShells,
                    anA.NbFaces,
                    anA.IsValid ? "valid" : "NOT valid",
                    anA.Area);
      anA.Text = aBuf;
      if (thePlaneX)
      {
        for (TopExp_Explorer anExp(aR, TopAbs_FACE); anExp.More(); anExp.Next())
        {
          const TopoDS_Face&  aF = TopoDS::Face(anExp.Current());
          BRepAdaptor_Surface aS(aF);
          GProp_GProps        aGF;
          BRepGProp::SurfaceProperties(aF, aGF);
          if (aS.GetType() == GeomAbs_Plane
              && std::abs(std::abs(aS.Plane().Axis().Direction().X()) - 1.) < 1.e-9
              && std::abs(aGF.CentreOfMass().X() - *thePlaneX) < 1.e-6)
          {
            ++anA.NbOnPlane;
            anA.AreaOnPlane += aGF.Mass();
          }
        }
        std::snprintf(aBuf,
                      sizeof(aBuf),
                      "; on x = %g: %d faces of %.4f",
                      *thePlaneX,
                      anA.NbOnPlane,
                      anA.AreaOnPlane);
        anA.Text += aBuf;
      }
    }
  }
  catch (Standard_Failure const& theFailure)
  {
    anA.Text = std::string("exception ") + theFailure.what();
  }
  BRepOffset_SetFixLevel(aPrevious);
  return anA;
}

static void say(const char*   theName,
                const bool    theIsRight,
                const Answer& theA,
                const char*   theWanted)
{
  std::printf("%-30s %s  %s (wanted %s)\n",
              theName,
              theIsRight ? "PASS" : "FAIL",
              theA.Text.c_str(),
              theWanted);
  if (!theIsRight)
  {
    ++failures;
  }
}

// an OPEN row: known to be wrong, said so, and failing the day it is right
static void sayOpen(const char*   theName,
                    const bool    theIsAsKnown,
                    const Answer& theA,
                    const char*   theKnown)
{
  std::printf("%-30s %s  %s (%s)\n",
              theName,
              theIsAsKnown ? "OPEN" : "CHANGED, look at the row",
              theA.Text.c_str(),
              theKnown);
  if (!theIsAsKnown)
  {
    ++failures;
  }
}

static bool isOneShell(const Answer& theA, const int theNbFaces, const double theArea)
{
  return theA.IsDone && theA.IsValid && theA.NbShells == 1 && theA.NbFaces == theNbFaces
         && std::abs(theA.Area - theArea) <= 1.e-6 * theArea;
}

int main()
{
  // the floor's offset z = 3 from x = 0 to 3, the wall's x = 3 from z = 3 to 10: 30 + 70
  Answer anA = offset(bend(), -3., 5);
  say("straight_bend2_in3", isOneShell(anA, 2, 100.), anA, "1 shell, 2 faces, 100.0000");
  // level 4: as it was, each with the strip beyond the other
  anA = offset(bend(), -3., 4);
  say("straight_bend2_in3_level4",
      anA.IsDone && anA.NbShells == 2 && anA.NbFaces == 4 && std::abs(anA.Area - 120.) < 1.e-4,
      anA,
      "as before: 2 shells, 4 faces, 120.0000");
  // a second wall at x = -gap: its offset x = 3 - gap, the first wall's x = 3, the floor's between
  // them; each wall's true piece 3 + gap from the other wall
  for (const double aGap : {0.003, 0.3})
  {
    anA = offset(bend(-aGap, true), -3., 5);
    char aName[64], aWanted[64];
    std::snprintf(aName, sizeof(aName), "bend_and_wall_gap%g_in3", aGap);
    std::snprintf(aWanted, sizeof(aWanted), "1 shell, 3 faces, %.4f", 140. + 10. * aGap);
    say(aName, isOneShell(anA, 3, 140. + 10. * aGap), anA, aWanted);
  }
  // the wall's offset x = 2 is cut by the rounds about the finger's two corners, at
  // z = 8 - sqrt(3) and z = 12 + sqrt(3); below the first and above the second, up to the roof's
  // offset z = 18, it is the offset: 10 (14 - 2 sqrt(3))
  {
    const double aPlaneX = 2., aTwo = 10. * (14. - 2. * std::sqrt(3.));
    anA = offset(wallAndFinger(), 2., 5, false, &aPlaneX);
    say("wall_and_finger_out2",
        anA.IsDone && anA.NbOnPlane == 2 && std::abs(anA.AreaOnPlane - aTwo) <= 1.e-6 * aTwo,
        anA,
        "on x = 2: 2 faces of 105.3590");
    // the second wall x = 3.2 from z = -5 to 6.5 behind the lower piece, moved to x = 5.2
    anA = offset(wallFingerAndBack(), 2., 5, false, &aPlaneX);
    say("wall_finger_and_back_out2",
        anA.IsDone && anA.NbOnPlane == 2 && std::abs(anA.AreaOnPlane - aTwo) <= 1.e-6 * aTwo,
        anA,
        "on x = 2: 2 faces of 105.3590");
  }
  // every floor 7 and every riser 7 long, the rounds the other way grown to 5: 10 (140 + 25 pi),
  // and the last floor 80
  {
    const double aWanted = 10. * (140. + 25. * M_PI) + 80.;
    anA                  = offset(stair(10), -3., 5);
    say("stair_of_10_in3", isOneShell(anA, 31, aWanted), anA, "1 shell, 31 faces, 2265.3982");
  }
  // OPEN: the closed skin; the answer of level 5 is the one of level 4
  {
    const Answer a4 = offset(dumbbellSkin(), -1.5, 4);
    anA             = offset(dumbbellSkin(), -1.5, 5);
    sayOpen("dumbbell_skin_in1.5",
            anA.IsDone == a4.IsDone && anA.NbFaces == a4.NbFaces
              && std::abs(anA.Area - a4.Area) < 1.e-6 && std::abs(anA.Area - 416.3321) < 1.e-3,
            anA,
            "as at level 4, 416.3321; two bodies of 366.0954 together are due");
  }
  // OPEN: thickened, the end walls overlap; refused at level 5
  anA = offset(bend(), -3., 5, true);
  sayOpen("straight_bend2_thick_in3",
          !anA.IsDone,
          anA,
          "refused; one solid of 381.4159, area 387.6991, is due");
  return failures == 0 ? 0 : 1;
}
