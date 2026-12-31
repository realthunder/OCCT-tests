// up_to_face.cpp: "just the feature" (BRepFeat mode 2) up to a face of the base itself.
//
// FreeCAD's pad and pocket ask BRepFeat_MakePrism for the tool alone, from the profile up to a
// face, and do the fuse or cut themselves. Upstream 8.0.1 in that mode chooses among the parts
// of the tool outside the base, which was made for the feature fused: a pocket has no such part
// and comes back with no solid, a pad across a rib comes back in two. The fork (#953, #985)
// handed the tool back whole at once -- right where the until face is none of the base's own,
// the tool being cut at it before; at a face of the base itself nothing had been cut, and the
// tool came back as long as the whole base and more (40000.0001 for 4000). Now a face of the
// base bounds the tool as any other face does (README.md here).
//
// Each row: done, one valid solid of the volume given, and the face made from the profile's
// first edge is among the answer's faces. The volumes are boxes; the revolution is a ring's
// part between two planes; the drafted prisms are a frustum of a square, with the corners
// rounded where the draft opens (BRepFeat_MakeDPrism joins by arcs).
//
// Build against an OCCT install, and run:
//   c++ -std=c++17 -O1 -I<prefix>/include/opencascade up_to_face.cpp -o up_to_face \
//       -L<prefix>/lib -lTKernel -lTKMath -lTKBRep -lTKG2d -lTKG3d -lTKGeomBase -lTKTopAlgo \
//       -lTKPrim -lTKBO -lTKFeat -Wl,-rpath,<prefix>/lib -Wl,-rpath-link,<prefix>/lib
//   ./up_to_face   # a line per case, exits 1 on a failure
#include <BRepAdaptor_Surface.hxx>
#include <BRepAlgoAPI_Cut.hxx>
#include <BRepAlgoAPI_Fuse.hxx>
#include <BRepBuilderAPI_Copy.hxx>
#include <BRepBuilderAPI_MakeFace.hxx>
#include <BRepBuilderAPI_MakePolygon.hxx>
#include <BRepCheck_Analyzer.hxx>
#include <BRepFeat_MakeDPrism.hxx>
#include <BRepFeat_MakePrism.hxx>
#include <BRepFeat_MakeRevol.hxx>
#include <BRepGProp.hxx>
#include <BRepPrimAPI_MakeBox.hxx>
#include <GProp_GProps.hxx>
#include <Standard_Failure.hxx>
#include <TopExp_Explorer.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Face.hxx>
#include <gp_Ax1.hxx>
#include <gp_Pln.hxx>

#include <cmath>
#include <cstdio>
#include <vector>

static int theFailures = 0;

static TopoDS_Shape box(const gp_Pnt& theMin, const gp_Pnt& theMax)
{
  return BRepPrimAPI_MakeBox(theMin, theMax).Shape();
}

static TopoDS_Shape cut(const TopoDS_Shape& theA, const TopoDS_Shape& theB)
{
  return BRepAlgoAPI_Cut(theA, theB).Shape();
}

static TopoDS_Shape fuse(const TopoDS_Shape& theA, const TopoDS_Shape& theB)
{
  return BRepAlgoAPI_Fuse(theA, theB).Shape();
}

// The plane face of the shape whose normal runs along the axis (0, 1, 2) and whose centre has
// the value given there.
static TopoDS_Face planeFace(const TopoDS_Shape& theShape, const int theAxis, const double theValue)
{
  for (TopExp_Explorer anExp(theShape, TopAbs_FACE); anExp.More(); anExp.Next())
  {
    const TopoDS_Face&  aFace = TopoDS::Face(anExp.Current());
    BRepAdaptor_Surface aSurface(aFace);
    if (aSurface.GetType() != GeomAbs_Plane)
    {
      continue;
    }
    GProp_GProps aProps;
    BRepGProp::SurfaceProperties(aFace, aProps);
    const gp_Pnt aCentre = aProps.CentreOfMass();
    const gp_Dir aNormal = aSurface.Plane().Axis().Direction();
    if (std::abs(aNormal.Coord(theAxis + 1)) > 0.99
        && std::abs(aCentre.Coord(theAxis + 1) - theValue) < 1e-6)
    {
      return aFace;
    }
  }
  std::printf("FAIL  no face at %g\n", theValue);
  ++theFailures;
  return TopoDS_Face();
}

static TopoDS_Face square(const gp_Pnt& theP1,
                          const gp_Pnt& theP2,
                          const gp_Pnt& theP3,
                          const gp_Pnt& theP4)
{
  BRepBuilderAPI_MakePolygon aPolygon(theP1, theP2, theP3, theP4, true);
  return BRepBuilderAPI_MakeFace(aPolygon.Wire()).Face();
}

// What a feature answered: theVolume < 0 asks for "not done".
template <class Maker>
static void judge(const char*         theName,
                  Maker&              theMaker,
                  const TopoDS_Shape& theProfile,
                  const double        theVolume)
{
  if (!theMaker.IsDone())
  {
    std::printf("%s  %s: not done\n", theVolume < 0. ? "PASS" : "FAIL", theName);
    theFailures += theVolume < 0. ? 0 : 1;
    return;
  }
  const TopoDS_Shape aResult = theMaker.Shape();
  if (aResult.IsNull())
  {
    std::printf("FAIL  %s: done, and no shape\n", theName);
    ++theFailures;
    return;
  }
  int aNbSolids = 0;
  for (TopExp_Explorer anExp(aResult, TopAbs_SOLID); anExp.More(); anExp.Next())
  {
    ++aNbSolids;
  }
  GProp_GProps aProps;
  BRepGProp::VolumeProperties(aResult, aProps);
  const bool isValid = BRepCheck_Analyzer(aResult).IsValid();
  // the face made from the profile's first edge, among the answer's
  bool            hasImage = false;
  TopExp_Explorer anEdge(theProfile, TopAbs_EDGE);
  for (const TopoDS_Shape& aMade : theMaker.Generated(anEdge.Current()))
  {
    for (TopExp_Explorer anExp(aResult, TopAbs_FACE); anExp.More() && !hasImage; anExp.Next())
    {
      hasImage = anExp.Current().IsSame(aMade);
    }
  }
  const bool isRight = theVolume >= 0. && isValid && aNbSolids == 1 && hasImage
                       && std::abs(aProps.Mass() - theVolume) <= 1e-5 * theVolume;
  std::printf("%s  %s: volume %.4f, wants %.4f%s%s%s\n",
              isRight ? "PASS" : "FAIL",
              theName,
              aProps.Mass(),
              theVolume,
              isValid ? "" : ", invalid",
              aNbSolids == 1 ? "" : ", not one solid",
              hasImage ? "" : ", the profile edge's face is not in the answer");
  theFailures += isRight ? 0 : 1;
}

// A prism of the profile, the tool alone, up to theUntil (from theFrom where one is given).
static void prism(const char*         theName,
                  const TopoDS_Shape& theBase,
                  const TopoDS_Face&  theProfile,
                  const TopoDS_Face&  theSketchFace,
                  const gp_Dir&       theDir,
                  const TopoDS_Shape& theUntil,
                  const double        theVolume,
                  const TopoDS_Shape& theFrom = TopoDS_Shape())
{
  try
  {
    BRepFeat_MakePrism aMaker;
    aMaker.Init(theBase, theProfile, theSketchFace, theDir, 2, false);
    if (theFrom.IsNull())
    {
      aMaker.Perform(theUntil);
    }
    else
    {
      aMaker.Perform(theFrom, theUntil);
    }
    judge(theName, aMaker, theProfile, theVolume);
  }
  catch (const Standard_Failure& aFailure)
  {
    std::printf("FAIL  %s: %s\n", theName, aFailure.what());
    ++theFailures;
  }
}

int main()
{
  const gp_Dir aX(1., 0., 0.), aDown(0., 0., -1.);
  // a block with a channel; a square on one wall, across the channel up to the other wall
  const TopoDS_Shape aChannel =
    cut(box(gp_Pnt(0, 0, 0), gp_Pnt(100, 100, 100)), box(gp_Pnt(30, 0, 30), gp_Pnt(70, 100, 100)));
  const TopoDS_Face aSquare =
    square(gp_Pnt(30, 45, 50), gp_Pnt(30, 55, 50), gp_Pnt(30, 55, 60), gp_Pnt(30, 45, 60));
  prism("pad_across_a_channel_up_to_the_far_wall",
        aChannel,
        aSquare,
        planeFace(aChannel, 0, 30),
        aX,
        planeFace(aChannel, 0, 70),
        4000.);
  prism("pad_across_a_channel_up_to_a_copy_of_the_far_wall",
        aChannel,
        aSquare,
        planeFace(aChannel, 0, 30),
        aX,
        BRepBuilderAPI_Copy(planeFace(aChannel, 0, 70)).Shape(),
        4000.);
  // the until face the face the profile lies on: nothing of the tool is left
  prism("pad_up_to_the_face_its_profile_lies_on_is_not_done",
        aChannel,
        aSquare,
        planeFace(aChannel, 0, 30),
        aX,
        planeFace(aChannel, 0, 30),
        -1.);
  // a block; a square on its top, down to its bottom face
  const TopoDS_Shape aBlock = box(gp_Pnt(0, 0, 0), gp_Pnt(100, 100, 100));
  const TopoDS_Face  aTop =
    square(gp_Pnt(45, 45, 100), gp_Pnt(55, 45, 100), gp_Pnt(55, 55, 100), gp_Pnt(45, 55, 100));
  prism("pocket_from_the_top_up_to_the_bottom_face",
        aBlock,
        aTop,
        planeFace(aBlock, 2, 100),
        aDown,
        planeFace(aBlock, 2, 0),
        10000.);
  // a block with a step; a square low on its side, through to the far side
  const TopoDS_Shape aStep =
    cut(box(gp_Pnt(0, 0, 0), gp_Pnt(100, 100, 100)), box(gp_Pnt(0, 0, 50), gp_Pnt(70, 100, 100)));
  prism("profile_on_a_side_up_to_the_far_side",
        aStep,
        square(gp_Pnt(0, 45, 20), gp_Pnt(0, 55, 20), gp_Pnt(0, 55, 30), gp_Pnt(0, 45, 30)),
        planeFace(aStep, 0, 0),
        aX,
        planeFace(aStep, 0, 100),
        10000.);
  // the channel with a rib across the way: one solid through the rib
  const TopoDS_Shape aRib = fuse(aChannel, box(gp_Pnt(45, 0, 30), gp_Pnt(55, 100, 100)));
  prism("pad_across_a_channel_through_a_rib",
        aRib,
        aSquare,
        planeFace(aRib, 0, 30),
        aX,
        planeFace(aRib, 0, 70),
        4000.);
  // the block with a hollow in it: one solid through the hollow
  const TopoDS_Shape aHollow = cut(aBlock, box(gp_Pnt(20, 20, 40), gp_Pnt(80, 80, 60)));
  prism("pocket_top_to_bottom_across_a_hollow",
        aHollow,
        aTop,
        planeFace(aHollow, 2, 100),
        aDown,
        planeFace(aHollow, 2, 0),
        10000.);
  // three walls on a plate, from a face of one up to a face of another
  TopoDS_Shape aWalls = box(gp_Pnt(0, 0, 0), gp_Pnt(100, 100, 10));
  for (const double aAt : {0., 40., 90.})
  {
    aWalls = fuse(aWalls, box(gp_Pnt(aAt, 0, 10), gp_Pnt(aAt + 10., 100, 50)));
  }
  const TopoDS_Face aWallSquare =
    square(gp_Pnt(0, 45, 25), gp_Pnt(0, 55, 25), gp_Pnt(0, 55, 35), gp_Pnt(0, 45, 35));
  prism("from_the_second_wall_up_to_the_third",
        aWalls,
        aWallSquare,
        planeFace(aWalls, 0, 0),
        aX,
        planeFace(aWalls, 0, 90),
        4000.,
        planeFace(aWalls, 0, 50));
  prism("from_the_first_wall_up_to_the_second",
        aWalls,
        aWallSquare,
        planeFace(aWalls, 0, 0),
        aX,
        planeFace(aWalls, 0, 40),
        3000.,
        planeFace(aWalls, 0, 10));
  prism("from_the_first_wall_through_the_second_up_to_the_third",
        aWalls,
        aWallSquare,
        planeFace(aWalls, 0, 0),
        aX,
        planeFace(aWalls, 0, 90),
        8000.,
        planeFace(aWalls, 0, 10));
  // a revolution about z: a wall along x and a wall along y on a plate; a square on the first
  // wall's side y = 5, x from 45 to 55, turned up to the second wall's side x = 5. Its edges
  // stand 5 off the axis' plane, so the ring has the radii sqrt(45^2 + 5^2) and
  // sqrt(55^2 + 5^2); the answer is the part of it with x >= 5 and y >= 5, 10 high.
  {
    TopoDS_Shape aBase = box(gp_Pnt(-100, -100, 0), gp_Pnt(100, 100, 10));
    aBase              = fuse(aBase, box(gp_Pnt(20, -5, 10), gp_Pnt(80, 5, 50)));
    aBase              = fuse(aBase, box(gp_Pnt(-5, 20, 10), gp_Pnt(5, 80, 50)));
    const TopoDS_Face aProfile =
      square(gp_Pnt(45, 5, 25), gp_Pnt(55, 5, 25), gp_Pnt(55, 5, 35), gp_Pnt(45, 5, 35));
    const auto aCorner = [](const double theR) {
      return theR * theR * (M_PI / 4. - std::asin(5. / theR)) - 5. * std::sqrt(theR * theR - 25.)
             + 25.;
    };
    try
    {
      BRepFeat_MakeRevol aMaker;
      aMaker.Init(aBase,
                  aProfile,
                  planeFace(aBase, 1, 5),
                  gp_Ax1(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)),
                  2,
                  false);
      aMaker.Perform(planeFace(aBase, 0, 5));
      judge("revolution_from_a_wall_up_to_another_wall",
            aMaker,
            aProfile,
            10. * (aCorner(std::sqrt(3050.)) - aCorner(std::sqrt(2050.))));
    }
    catch (const Standard_Failure& aFailure)
    {
      std::printf("FAIL  revolution_from_a_wall_up_to_another_wall: %s\n", aFailure.what());
      ++theFailures;
    }
  }
  // a drafted prism across the channel, 5 degrees: closing, a frustum of the square; opening,
  // the same with its four corners rounded, each a quarter of a cone
  for (const int aSign : {1, -1})
  {
    const double aTan     = std::tan(5. * M_PI / 180.);
    const double aSquare2 = 4000. - aSign * 32000. * aTan + 4. * aTan * aTan * 64000. / 3.;
    const double aVolume =
      aSign > 0 ? aSquare2 : aSquare2 - (4. - M_PI) * aTan * aTan * 64000. / 3.;
    const char* aName = aSign > 0 ? "drafted_prism_closing_up_to_the_far_wall"
                                  : "drafted_prism_opening_up_to_the_far_wall";
    try
    {
      BRepFeat_MakeDPrism aMaker;
      aMaker
        .Init(aChannel, aSquare, planeFace(aChannel, 0, 30), aSign * 5. * M_PI / 180., 2, false);
      aMaker.Perform(planeFace(aChannel, 0, 70));
      judge(aName, aMaker, aSquare, aVolume);
    }
    catch (const Standard_Failure& aFailure)
    {
      std::printf("FAIL  %s: %s\n", aName, aFailure.what());
      ++theFailures;
    }
  }
  std::printf("---\n%d failed\n", theFailures);
  return theFailures == 0 ? 0 : 1;
}
