// inside_out.cpp: an offset never gives back a solid inside out.
//
// A solid shrunk past what it has room for came back done, a closed shell facing inward that
// BRepCheck calls valid: a box of 10 offset by -6 was a "valid" solid of volume -8. The fork refuses
// such a result (README.md here, sec 123): where the result has a closed solid of negative volume --
// each solid of it by itself -- and the input is closed solids facing outward and nothing else.
// A shape with open parts, or one given inside out, comes out as it did.
//
// The rows here are the ones FreeCAD does not reach (the simple offset, compounds); the box by the
// join is in run_tests.py as well.
//
// Where the offset by the join came back so, it is made once more with the loops' wires taken by
// the way their edges run (sec 124): the pyramid's rows. That second attempt is a part of the same
// progress: a user's stop is heard in it, and an offset stopped has no result and says so.
//
// A solid turned over along one axis only weighs above nothing (sec 125): seen by the faces that
// have passed each other, and by the vertices then.
//
// Build against an OCCT install, and run:
//   c++ -std=c++17 -O1 -I<prefix>/include/opencascade inside_out.cpp -o inside_out -L<prefix>/lib \
//       -lTKernel -lTKMath -lTKBRep -lTKG3d -lTKGeomBase -lTKTopAlgo -lTKPrim -lTKOffset \
//       -Wl,-rpath,<prefix>/lib
//   ./inside_out      # a line per case, exits 1 on a failure
#include <BRepBuilderAPI_MakeFace.hxx>
#include <BRepBuilderAPI_MakePolygon.hxx>
#include <BRepBuilderAPI_MakeSolid.hxx>
#include <BRepBuilderAPI_Sewing.hxx>
#include <BRepGProp.hxx>
#include <BRepOffsetAPI_MakeOffsetShape.hxx>
#include <BRepOffset_MakeOffset.hxx>
#include <BRepPrimAPI_MakeBox.hxx>
#include <BRepPrimAPI_MakeCylinder.hxx>
#include <BRep_Builder.hxx>
#include <GProp_GProps.hxx>
#include <Message_ProgressIndicator.hxx>
#include <Standard_Failure.hxx>
#include <TopExp_Explorer.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Compound.hxx>
#include <TopoDS_Shell.hxx>
#include <TopoDS_Solid.hxx>

#include <cmath>
#include <cstdio>
#include <string>
#include <vector>

static int failures = 0;

static TopoDS_Shape compound(const std::vector<TopoDS_Shape>& theShapes)
{
  TopoDS_Compound aC;
  BRep_Builder    aB;
  aB.MakeCompound(aC);
  for (const TopoDS_Shape& aS : theShapes)
  {
    aB.Add(aC, aS);
  }
  return aC;
}

// The volumes of the result's solids, one after another; empty where there is no result.
static bool offset(const bool theIsSimple, const TopoDS_Shape& theS, const double theT,
                   std::vector<double>& theVolumes)
{
  theVolumes.clear();
  BRepOffsetAPI_MakeOffsetShape aMake;
  try
  {
    if (theIsSimple)
    {
      aMake.PerformBySimple(theS, theT);
    }
    else
    {
      aMake.PerformByJoin(theS, theT, 1.e-6);
    }
  }
  catch (Standard_Failure const&)
  {
    return false;
  }
  if (!aMake.IsDone())
  {
    return false;
  }
  for (TopExp_Explorer anExp(aMake.Shape(), TopAbs_SOLID); anExp.More(); anExp.Next())
  {
    GProp_GProps aG;
    BRepGProp::VolumeProperties(anExp.Current(), aG);
    theVolumes.push_back(aG.Mass());
  }
  return true;
}

// theWant empty: no result. Otherwise the result's solids have these volumes.
static void check(const char* theName, const bool theIsSimple, const TopoDS_Shape& theS,
                  const double theT, const std::vector<double>& theWant)
{
  std::vector<double> aGot;
  const bool          isDone = offset(theIsSimple, theS, theT, aGot);
  bool                isOk   = theWant.empty() ? !isDone : (isDone && aGot.size() == theWant.size());
  for (size_t i = 0; isOk && i < theWant.size(); ++i)
  {
    isOk = std::abs(aGot[i] - theWant[i]) <= 1.e-6 * std::abs(theWant[i]);
  }
  std::string aText = isDone ? "done" : "no result";
  for (const double aV : aGot)
  {
    char aBuf[40];
    std::snprintf(aBuf, sizeof(aBuf), " %.4f", aV);
    aText += aBuf;
  }
  std::printf("%-58s %s  %s\n", theName, isOk ? "PASS" : "FAIL", aText.c_str());
  if (!isOk)
  {
    ++failures;
  }
}

// A progress indicator that asks to stop once the progress is past a part of
// the whole.
class Stopper : public Message_ProgressIndicator
{
public:
  explicit Stopper(const double theAt)
      : myAt(theAt)
  {
  }

  bool UserBreak() override { return myIsStopped; }

  void Show(const Message_ProgressScope&, const bool) override
  {
    myIsStopped = myIsStopped || GetPosition() > myAt;
  }

private:
  double myAt;
  bool   myIsStopped = false;
};

// The pyramid of 20 x 12, 12 high, sewn from its five faces.
static TopoDS_Shape pyramid()
{
  const gp_Pnt               aBase[4] = {gp_Pnt(10., -6., 0.),
                                         gp_Pnt(10., 6., 0.),
                                         gp_Pnt(-10., 6., 0.),
                                         gp_Pnt(-10., -6., 0.)};
  const gp_Pnt               aTop(0., 0., 12.);
  BRepBuilderAPI_Sewing      aSew(1.e-6);
  BRepBuilderAPI_MakePolygon aFloor(aBase[0], aBase[1], aBase[2], aBase[3], true);
  aSew.Add(BRepBuilderAPI_MakeFace(aFloor.Wire(), true).Face());
  for (int i = 0; i < 4; ++i)
  {
    BRepBuilderAPI_MakePolygon aSide(aBase[i], aBase[(i + 1) % 4], aTop, true);
    aSew.Add(BRepBuilderAPI_MakeFace(aSide.Wire(), true).Face());
  }
  aSew.Perform();
  TopoDS_Solid aSolid = BRepBuilderAPI_MakeSolid(TopoDS::Shell(aSew.SewedShape())).Solid();
  GProp_GProps aG;
  BRepGProp::VolumeProperties(aSolid, aG);
  return aG.Mass() < 0. ? aSolid.Reversed() : TopoDS_Shape(aSolid);
}

// The pyramid by -1.5 with every pair of faces intersected, stopped once the
// progress is past theStopAt (2: never). theWant < 0: no result and the error
// of a user's break.
static void checkStopped(const char* theName, const double theStopAt, const double theWant)
{
  Handle(Stopper)       aStopper = new Stopper(theStopAt);
  BRepOffset_MakeOffset aMake;
  bool                  isOk = false;
  std::string           aText;
  try
  {
    aMake.Initialize(pyramid(), -1.5, 1.e-7, BRepOffset_Skin, true, false, GeomAbs_Arc);
    aMake.MakeOffsetShape(aStopper->Start());
    char aBuf[60];
    if (aMake.IsDone() && !aMake.Shape().IsNull())
    {
      GProp_GProps aG;
      BRepGProp::VolumeProperties(aMake.Shape(), aG);
      std::snprintf(aBuf, sizeof(aBuf), "done %.4f", aG.Mass());
      isOk = theWant > 0. && std::abs(aG.Mass() - theWant) <= 1.e-6 * theWant;
    }
    else
    {
      const bool isBreak = aMake.Error() == BRepOffset_UserBreak;
      std::snprintf(aBuf, sizeof(aBuf), "no result, %s", isBreak ? "stopped" : "refused");
      isOk = theWant < 0. && isBreak;
    }
    aText = aBuf;
  }
  catch (Standard_Failure const&)
  {
    aText = "threw";
  }
  std::printf("%-58s %s  %s\n", theName, isOk ? "PASS" : "FAIL", aText.c_str());
  if (!isOk)
  {
    ++failures;
  }
}

int main()
{
  const TopoDS_Shape aBox = BRepPrimAPI_MakeBox(10., 10., 10.).Shape();
  const TopoDS_Shape aBig = BRepPrimAPI_MakeBox(gp_Pnt(50., 0., 0.), 30., 30., 30.).Shape();
  const TopoDS_Shape aFace =
    TopExp_Explorer(BRepPrimAPI_MakeBox(gp_Pnt(0., 0., 40.), 10., 10., 10.).Shape(), TopAbs_FACE)
      .Current();
  const TopoDS_Shape aTurned = aBox.Reversed();

  // by the join: what has room is made, what has none is no result (it was -8, "valid")
  check("join: box of 10 by -4", false, aBox, -4., {8.});
  check("join: box of 10 by -6, no room", false, aBox, -6., {});
  // a box given inside out stays what it was: grown by 6, inside out
  check("join: box given inside out by -6", false, aTurned, -6., {-8897.6988});

  // the simple offset moves the faces and trims nothing; its volumes are what it gives
  check("simple: box of 10 by -4", true, aBox, -4., {200.});
  check("simple: box of 10 by -6, inside out", true, aBox, -6., {});
  // each solid by itself: the small box inside out is not made good by the big one beside it
  check("simple: boxes of 10 and 30 by -4", true, compound({aBox, aBig}), -4., {200., 19800.});
  check("simple: boxes of 10 and 30 by -6, one inside out", true, compound({aBox, aBig}), -6., {});
  // nothing to compare: a face beside the solid, a solid given inside out -- as it was
  check("simple: box and a free face by -6, as it was", true, compound({aBox, aFace}), -6., {-200.});
  check("simple: box given inside out by -6, as it was", true, aTurned, -6., {-2200.});
  check("simple: big box and a box given inside out by -6, as it was",
        true,
        compound({aBig, aTurned}),
        -6.,
        {16200., -2200.});

  // turned over along one axis only, the volume above nothing (sec 125): they were +30.4640 and
  // +7.2634, "valid"; with room left the box is made as before
  check("join: box of 20 x 12 x 6 by -3.2, no room",
        false,
        BRepPrimAPI_MakeBox(20., 12., 6.).Shape(),
        -3.2,
        {});
  check("join: cylinder of 5, 3 high, by -1.6, no room",
        false,
        BRepPrimAPI_MakeCylinder(5., 3.).Shape(),
        -1.6,
        {});
  check("join: box of 20 x 12 x 6 by -2.9",
        false,
        BRepPrimAPI_MakeBox(20., 12., 6.).Shape(),
        -2.9,
        {14.2 * 6.2 * 0.2});

  // made once more by orientation (it was -245.4560, "valid"; refused by the net alone)
  checkStopped("join: pyramid by -1.5, every pair intersected", 2., 245.7431);
  // stopped in the first attempt, between the two, and in the second
  checkStopped("join: the pyramid, stopped at a half", 0.5, -1.);
  checkStopped("join: the pyramid, stopped as the first attempt ends", 0.88, -1.);
  checkStopped("join: the pyramid, stopped in the second attempt", 0.96, -1.);

  std::printf("---\nsummary: %s\n", failures ? "FAIL" : "PASS");
  return failures ? 1 : 0;
}
