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
// Build against an OCCT install, and run:
//   c++ -std=c++17 -O1 -I<prefix>/include/opencascade inside_out.cpp -o inside_out -L<prefix>/lib \
//       -lTKernel -lTKMath -lTKBRep -lTKG3d -lTKGeomBase -lTKTopAlgo -lTKPrim -lTKOffset \
//       -Wl,-rpath,<prefix>/lib
//   ./inside_out      # a line per case, exits 1 on a failure
#include <BRepGProp.hxx>
#include <BRepOffsetAPI_MakeOffsetShape.hxx>
#include <BRepPrimAPI_MakeBox.hxx>
#include <BRep_Builder.hxx>
#include <GProp_GProps.hxx>
#include <Standard_Failure.hxx>
#include <TopExp_Explorer.hxx>
#include <TopoDS_Compound.hxx>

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

  std::printf("---\nsummary: %s\n", failures ? "FAIL" : "PASS");
  return failures ? 1 : 0;
}
