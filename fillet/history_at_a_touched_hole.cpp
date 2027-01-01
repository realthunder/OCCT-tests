// What the maker tells of a chamfer that just touches the rim of a hole (fillet/README.md, "A
// chamfer that touches a hole"). A block 40 x 30 x 20, holes of radius 4 that stand 9 behind its
// top front edge, the edge chamfered by 5: the chamfer's line on the face touches the rim in one
// point. From fillet fix level 4 the kernel cuts the line and the rim there and gives them one
// vertex (ChFi3d_Builder::Compute), and a program that finds faces and edges again by Generated()
// and Modified() must be led to the pieces.
//
// The rows, by the kernel's own maker (BRepFilletAPI_MakeChamfer), for the hole on the top face
// (top), on the front face (front), two holes on the top face (two) and one on each (both), each
// as it stands and turned off the axes:
//   touch_<case>_made      done, valid, the volume by hand, the whole-shape check silent
//   touch_<case>_history   every shape Generated() of the edge and Modified() of the face beside
//                          it name is in the result; every edge of the part that is no longer in
//                          the result has pieces by Modified(), all in the result (the rim: two)
//   touch_<case>_vertex    where the result has its edges and two more for each touch: a vertex of
//                          four edges for each, no looser than the loosest of its edges (or
//                          Precision::Confusion()), and no vertex of the part looser than it was
//                          before. Where the touch is a rounding
//                          off and BRepCheck finds nothing, the result stays as official OCCT
//                          makes it, with no such vertex: said, and no failure
//
// Build against an OCCT install, and run:
//   c++ -std=c++17 -O1 -I<prefix>/include/opencascade history_at_a_touched_hole.cpp -o touched \
//       -L<prefix>/lib -lTKernel -lTKMath -lTKBRep -lTKG2d -lTKG3d -lTKGeomBase -lTKTopAlgo \
//       -lTKPrim -lTKBO -lTKShHealing -lTKFillet -lTKOffset -Wl,-rpath,<prefix>/lib \
//       -Wl,--enable-new-dtags
//   ./touched [level]     (the fillet fix level, 4 if none is given); exit 1 on a failure
#include <BOPAlgo_ArgumentAnalyzer.hxx>
#include <BRepAlgoAPI_Cut.hxx>
#include <BRepBuilderAPI_Transform.hxx>
#include <BRepCheck_Analyzer.hxx>
#include <BRepFilletAPI_MakeChamfer.hxx>
#include <BRepGProp.hxx>
#include <BRepPrimAPI_MakeBox.hxx>
#include <BRepPrimAPI_MakeCylinder.hxx>
#include <BRep_Tool.hxx>
#include <ChFi3d_Builder.hxx>
#include <GProp_GProps.hxx>
#include <Precision.hxx>
#include <Standard_Failure.hxx>
#include <TopExp.hxx>
#include <TopTools_IndexedDataMapOfShapeListOfShape.hxx>
#include <TopTools_IndexedMapOfShape.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Edge.hxx>
#include <TopoDS_Face.hxx>
#include <TopoDS_Vertex.hxx>
#include <gp_Ax1.hxx>
#include <gp_Ax2.hxx>
#include <gp_Trsf.hxx>

#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <vector>

static int theFailed = 0;

static void row(const char* theCase, const char* theWhat, const bool theOk, const char* theDetail)
{
  std::printf("%s touch_%s_%s: %s\n", theOk ? "PASS" : "FAIL", theCase, theWhat, theDetail);
  if (!theOk)
  {
    ++theFailed;
  }
}

static double volume(const TopoDS_Shape& theS)
{
  GProp_GProps aG;
  BRepGProp::VolumeProperties(theS, aG);
  return aG.Mass();
}

static int count(const TopoDS_Shape& theS, const TopAbs_ShapeEnum theT)
{
  TopTools_IndexedMapOfShape aM;
  TopExp::MapShapes(theS, theT, aM);
  return aM.Extent();
}

//! The edge of theS from theA to theB, either way.
static TopoDS_Edge edgeBetween(const TopoDS_Shape& theS, const gp_Pnt& theA, const gp_Pnt& theB)
{
  TopTools_IndexedMapOfShape anE;
  TopExp::MapShapes(theS, TopAbs_EDGE, anE);
  for (int i = 1; i <= anE.Extent(); ++i)
  {
    TopoDS_Vertex aV1, aV2;
    TopExp::Vertices(TopoDS::Edge(anE(i)), aV1, aV2);
    if (aV1.IsNull() || aV2.IsNull())
    {
      continue;
    }
    const gp_Pnt aP1 = BRep_Tool::Pnt(aV1), aP2 = BRep_Tool::Pnt(aV2);
    if (std::min(aP1.Distance(theA) + aP2.Distance(theB), aP1.Distance(theB) + aP2.Distance(theA))
        < 1.e-6)
    {
      return TopoDS::Edge(anE(i));
    }
  }
  return TopoDS_Edge();
}

static void run(const char* theKind, const bool theTurn)
{
  const double aPi    = std::acos(-1.);
  TopoDS_Shape aSolid = BRepPrimAPI_MakeBox(40., 30., 20.).Shape();
  const auto   aBore  = [&aSolid](const gp_Ax2& theAx) {
    aSolid = BRepAlgoAPI_Cut(aSolid, BRepPrimAPI_MakeCylinder(theAx, 4., 32.).Shape()).Shape();
  };
  int aTouches = 1;
  if (!std::strcmp(theKind, "top"))
  {
    aBore(gp_Ax2(gp_Pnt(20, 9, -1), gp::DZ()));
  }
  else if (!std::strcmp(theKind, "front"))
  {
    aBore(gp_Ax2(gp_Pnt(20, -1, 11), gp::DY(), gp::DX()));
  }
  else if (!std::strcmp(theKind, "two"))
  {
    aBore(gp_Ax2(gp_Pnt(10, 9, -1), gp::DZ()));
    aBore(gp_Ax2(gp_Pnt(30, 9, -1), gp::DZ()));
    aTouches = 2;
  }
  else
  {
    aBore(gp_Ax2(gp_Pnt(12, 9, -1), gp::DZ()));
    aBore(gp_Ax2(gp_Pnt(28, -1, 11), gp::DY(), gp::DX()));
    aTouches = 2;
  }
  const double aRight = volume(aSolid) - 5. * 5. / 2. * 40.;
  gp_Trsf      aTurned;
  if (theTurn)
  {
    gp_Trsf aT, aM;
    aT.SetRotation(gp_Ax1(gp_Pnt(3, -2, 5), gp_Dir(1, 2, 3)), 17. * aPi / 180.);
    aM.SetTranslation(gp_Vec(13.1, -7.3, 2.9));
    aTurned = aM * aT;
    aSolid  = BRepBuilderAPI_Transform(aSolid, aTurned, true).Shape();
  }
  char aCase[64];
  std::snprintf(aCase, sizeof(aCase), "%s%s", theKind, theTurn ? "_turned" : "");
  const TopoDS_Edge                         aFront = edgeBetween(aSolid,
                                         gp_Pnt(0, 0, 20).Transformed(aTurned),
                                         gp_Pnt(40, 0, 20).Transformed(aTurned));
  TopTools_IndexedDataMapOfShapeListOfShape anEF;
  TopExp::MapShapesAndAncestors(aSolid, TopAbs_EDGE, TopAbs_FACE, anEF);
  if (aFront.IsNull())
  {
    row(aCase, "made", false, "the front edge was not found");
    return;
  }
  const TopoDS_Face aFace = TopoDS::Face(anEF.FindFromKey(aFront).First());
  char              aText[512];
  // the part's vertices as they are before: the maker must leave them so
  TopTools_IndexedMapOfShape aPartV;
  TopExp::MapShapes(aSolid, TopAbs_VERTEX, aPartV);
  std::vector<double> aTolBefore;
  for (int k = 1; k <= aPartV.Extent(); ++k)
  {
    aTolBefore.push_back(BRep_Tool::Tolerance(TopoDS::Vertex(aPartV(k))));
  }
  try
  {
    // a hair under the hole, for the count of edges without a touch
    BRepFilletAPI_MakeChamfer anUnder(aSolid);
    anUnder.Add(4.999, 4.999, aFront, aFace);
    anUnder.Build();
    BRepFilletAPI_MakeChamfer aMk(aSolid);
    aMk.Add(5., 5., aFront, aFace);
    aMk.Build();
    if (!aMk.IsDone() || !anUnder.IsDone())
    {
      row(aCase, "made", false, "not done");
      return;
    }
    const TopoDS_Shape       aR = aMk.Shape();
    BOPAlgo_ArgumentAnalyzer aDeep;
    aDeep.SetShape1(aR);
    aDeep.ArgumentTypeMode() = false;
    aDeep.SelfInterMode()    = true;
    aDeep.Perform();
    const bool isValid  = BRepCheck_Analyzer(aR).IsValid();
    const int  aMore    = count(aR, TopAbs_EDGE) - count(anUnder.Shape(), TopAbs_EDGE);
    const bool isJoined = aMore == 2 * aTouches;
    std::snprintf(
      aText,
      sizeof(aText),
      "%s, volume %.6f for %.6f, the whole-shape check %s, %d edges more than a hair under",
      isValid ? "valid" : "INVALID",
      volume(aR),
      aRight,
      aDeep.HasFaulty() ? "complains" : "silent",
      aMore);
    row(aCase,
        "made",
        isValid && std::abs(volume(aR) - aRight) < 1.e-6
          && (isJoined ? !aDeep.HasFaulty() : aMore == 0),
        aText);

    TopTools_IndexedMapOfShape anInResult, aPartEdges;
    TopExp::MapShapes(aR, anInResult);
    TopExp::MapShapes(aSolid, TopAbs_EDGE, aPartEdges);
    int aKept = 0, aCut = 0, aPieces = 0, aLost = 0, aSilent = 0;
    for (int k = 1; k <= aPartEdges.Extent(); ++k)
    {
      const TopoDS_Shape& anE = aPartEdges(k);
      if (anInResult.Contains(anE))
      {
        ++aKept;
        continue;
      }
      const TopTools_ListOfShape& aM = aMk.Modified(anE);
      if (aM.IsEmpty())
      {
        // the chamfered edge itself is gone, and generates
        if (!anE.IsSame(aFront))
        {
          ++aSilent;
        }
        continue;
      }
      ++aCut;
      for (TopTools_ListIteratorOfListOfShape it(aM); it.More(); it.Next())
      {
        anInResult.Contains(it.Value()) ? ++aPieces : ++aLost;
      }
    }
    int aGen = 0, aMod = 0;
    for (TopTools_ListIteratorOfListOfShape it(aMk.Generated(aFront)); it.More(); it.Next())
    {
      anInResult.Contains(it.Value()) ? ++aGen : ++aLost;
    }
    for (TopTools_ListIteratorOfListOfShape it(aMk.Modified(aFace)); it.More(); it.Next())
    {
      anInResult.Contains(it.Value()) ? ++aMod : ++aLost;
    }
    std::snprintf(
      aText,
      sizeof(aText),
      "the edge generates %d, the face beside it is modified into %d; of the part's "
      "edges %d are kept, %d changed into %d, %d gone without a word; %d shapes told of "
      "are not in the result",
      aGen,
      aMod,
      aKept,
      aCut,
      aPieces,
      aSilent,
      aLost);
    row(aCase, "history", aGen == 1 && aMod == 1 && aSilent == 0 && aLost == 0, aText);

    if (!isJoined)
    {
      row(aCase,
          "vertex",
          aMore == 0,
          "no touch BRepCheck finds: the result as official OCCT makes it");
      return;
    }
    TopTools_IndexedDataMapOfShapeListOfShape aVE;
    TopExp::MapShapesAndAncestors(aR, TopAbs_VERTEX, TopAbs_EDGE, aVE);
    int    aFour   = 0;
    double aWidest = 0., anOver = 0., aRaised = 0.;
    for (int k = 1; k <= aPartV.Extent(); ++k)
    {
      aRaised =
        std::max(aRaised, BRep_Tool::Tolerance(TopoDS::Vertex(aPartV(k))) - aTolBefore[k - 1]);
    }
    for (int k = 1; k <= aVE.Extent(); ++k)
    {
      TopTools_IndexedMapOfShape aDistinct;
      for (TopTools_ListIteratorOfListOfShape it(aVE(k)); it.More(); it.Next())
      {
        aDistinct.Add(it.Value());
      }
      const TopoDS_Vertex& aV = TopoDS::Vertex(aVE.FindKey(k));
      if (aDistinct.Extent() == 4 && !aPartV.Contains(aV))
      {
        ++aFour;
        // over the loosest of its edges (and Precision::Confusion())
        double anEdges = Precision::Confusion();
        for (int i = 1; i <= aDistinct.Extent(); ++i)
        {
          anEdges = std::max(anEdges, BRep_Tool::Tolerance(TopoDS::Edge(aDistinct(i))));
        }
        aWidest = std::max(aWidest, BRep_Tool::Tolerance(aV));
        anOver  = std::max(anOver, BRep_Tool::Tolerance(aV) - anEdges);
      }
    }
    std::snprintf(
      aText,
      sizeof(aText),
      "%d new vertices of four edges, the loosest %.3g, over the loosest of its edges by "
      "%.3g; the part's vertices are looser than before by %.3g at most",
      aFour,
      aWidest,
      anOver,
      aRaised);
    // (a rounding over is none: 2.6e-23 measured)
    row(aCase, "vertex", aFour == aTouches && anOver <= 1.e-12 * aWidest && aRaised <= 0., aText);
  }
  catch (const Standard_Failure& theF)
  {
    row(aCase, "made", false, theF.GetMessageString());
  }
}

int main(int argc, char** argv)
{
  ChFi3d_SetFixLevel(argc > 1 ? std::atoi(argv[1]) : 4);
  for (const char* aKind : {"top", "front", "two", "both"})
  {
    run(aKind, false);
    run(aKind, true);
  }
  std::printf("history_at_a_touched_hole: %s\n", theFailed == 0 ? "OK" : "FAILED");
  return theFailed == 0 ? 0 : 1;
}
