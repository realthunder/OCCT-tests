// What the faces and edges of a part become where a round shrinks to a line and mitres with the
// rounds beside it (thickness/README.md, sec 136). A box 20 x 14 x 10 with its four bottom edges
// rounded 2 and its uprights sharp, the top removed, a wall inward, the Arc join, fix level 5.
// At a wall of 2 the rounds shrink to the four bottom edges of the hollow; the kernel sews the
// offsets of the flats along them (BRepOffset_MakeOffset, sewAlongShrunkRounds), and a program
// that finds faces and edges again by Generated() and Modified() must still be led to them.
//
// The rows, by the kernel's own maker (BRepOffset_MakeOffset):
//   names_wall_2_made        the answer is there, 1464.6962
//   names_wall_2_flats       each of the five flats that stay generates one face of the answer
//   names_wall_2_rounds      each round generates no face, and the faces that the two flats
//                            beside it generate share one edge, the hollow's bottom edge below
//                            the round (16 or 10 long, at z = 2): the edge is found by its two
//                            faces, as at 2.1. (A tangent edge generates nothing at any wall:
//                            at 1.9 the round generates a face, and the two flats' faces share
//                            no edge.)
//   names_wall_2_removed     the removed face is modified into one face, the rim
//   names_wall_1.9, _2.1     what the same questions give either side, printed, and asked only
//                            that each flat generates one face
//
// Build against an OCCT install, and run:
//   c++ -std=c++17 -O1 -I<prefix>/include/opencascade names_at_a_shrunk_round.cpp -o names \
//       -L<prefix>/lib -lTKernel -lTKMath -lTKBRep -lTKG2d -lTKG3d -lTKGeomBase -lTKTopAlgo \
//       -lTKPrim -lTKBO -lTKShHealing -lTKFillet -lTKOffset -Wl,-rpath,<prefix>/lib \
//       -Wl,-rpath-link,<prefix>/lib
//   ./names     # a line per row, exits 1 on a failure
#include <BRepAdaptor_Curve.hxx>
#include <BRepAdaptor_Surface.hxx>
#include <BRepFilletAPI_MakeFillet.hxx>
#include <BRepGProp.hxx>
#include <BRepOffset.hxx>
#include <BRepOffset_MakeOffset.hxx>
#include <BRepPrimAPI_MakeBox.hxx>
#include <BRep_Tool.hxx>
#include <GProp_GProps.hxx>
#include <NCollection_IndexedDataMap.hxx>
#include <NCollection_IndexedMap.hxx>
#include <NCollection_List.hxx>
#include <TopExp.hxx>
#include <TopExp_Explorer.hxx>
#include <TopTools_ShapeMapHasher.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Edge.hxx>
#include <TopoDS_Face.hxx>

#include <cmath>
#include <cstdio>

namespace
{
typedef NCollection_IndexedMap<TopoDS_Shape, TopTools_ShapeMapHasher> ShapeMap;
typedef NCollection_IndexedDataMap<TopoDS_Shape,
                                   NCollection_List<TopoDS_Shape>,
                                   TopTools_ShapeMapHasher>
  Ancestors;

gp_Pnt Middle(const TopoDS_Edge& theE)
{
  const BRepAdaptor_Curve aC(theE);
  return aC.Value(0.5 * (aC.FirstParameter() + aC.LastParameter()));
}

//! The box with its four bottom edges rounded 2.
TopoDS_Shape Part()
{
  const TopoDS_Shape       aBox = BRepPrimAPI_MakeBox(20., 14., 10.).Shape();
  BRepFilletAPI_MakeFillet aFillet(aBox);
  ShapeMap                 anEdges;
  TopExp::MapShapes(aBox, TopAbs_EDGE, anEdges);
  for (int i = 1; i <= anEdges.Extent(); ++i)
  {
    const BRepAdaptor_Curve aC(TopoDS::Edge(anEdges(i)));
    if (std::abs(aC.Value(aC.FirstParameter()).Z()) < 1.e-9
        && std::abs(aC.Value(aC.LastParameter()).Z()) < 1.e-9)
    {
      aFillet.Add(2., TopoDS::Edge(anEdges(i)));
    }
  }
  aFillet.Build();
  return aFillet.Shape();
}

int theNbFailed = 0;

void Row(const char* theName, const bool theIsRight, const char* theWhat)
{
  std::printf("%s %s: %s\n", theIsRight ? "PASS" : "FAIL", theName, theWhat);
  if (!theIsRight)
  {
    ++theNbFailed;
  }
}

//! How many shapes of theList are in theResult.
int NbIn(const NCollection_List<TopoDS_Shape>& theList, const ShapeMap& theResult)
{
  int aNb = 0;
  for (NCollection_List<TopoDS_Shape>::Iterator anIt(theList); anIt.More(); anIt.Next())
  {
    aNb += theResult.Contains(anIt.Value()) ? 1 : 0;
  }
  return aNb;
}

void Ask(const TopoDS_Shape& thePart, const double theWall, const bool theIsTheCase)
{
  TopoDS_Face aTop;
  for (TopExp_Explorer anExp(thePart, TopAbs_FACE); anExp.More(); anExp.Next())
  {
    const BRepAdaptor_Surface aS(TopoDS::Face(anExp.Current()));
    if (aS.GetType() == GeomAbs_Plane && std::abs(aS.Plane().Location().Z() - 10.) < 1.e-9
        && std::abs(std::abs(aS.Plane().Axis().Direction().Z()) - 1.) < 1.e-9)
    {
      aTop = TopoDS::Face(anExp.Current());
    }
  }
  char                  aName[64], aWhat[256];
  BRepOffset_MakeOffset aMaker;
  aMaker
    .Initialize(thePart, -theWall, 1.e-7, BRepOffset_Skin, false, false, GeomAbs_Arc, false, false);
  aMaker.AddFace(aTop);
  aMaker.MakeThickSolid();
  if (!aMaker.IsDone() || aMaker.Shape().IsNull())
  {
    std::snprintf(aName, sizeof(aName), "names_wall_%g_made", theWall);
    Row(aName, false, "no answer");
    return;
  }
  const TopoDS_Shape aResult = aMaker.Shape();
  GProp_GProps       aProps;
  BRepGProp::VolumeProperties(aResult, aProps);
  ShapeMap aInResult;
  TopExp::MapShapes(aResult, aInResult);
  Ancestors anEF;
  TopExp::MapShapesAndAncestors(aResult, TopAbs_EDGE, TopAbs_FACE, anEF);
  if (theIsTheCase)
  {
    std::snprintf(aWhat, sizeof(aWhat), "volume %.4f", aProps.Mass());
    Row("names_wall_2_made", std::abs(aProps.Mass() - 1464.6962) < 2.e-3, aWhat);
  }

  // the flats that stay
  int aNbFlats = 0, aNbFlatsRight = 0;
  for (TopExp_Explorer anExp(thePart, TopAbs_FACE); anExp.More(); anExp.Next())
  {
    const TopoDS_Face& aF = TopoDS::Face(anExp.Current());
    if (aF.IsSame(aTop) || BRepAdaptor_Surface(aF).GetType() != GeomAbs_Plane)
    {
      continue;
    }
    ++aNbFlats;
    const NCollection_List<TopoDS_Shape>& aGen = aMaker.Generated(aF);
    aNbFlatsRight += aGen.Extent() == 1 && aGen.First().ShapeType() == TopAbs_FACE
                         && aInResult.Contains(aGen.First())
                       ? 1
                       : 0;
  }
  std::snprintf(aName, sizeof(aName), "names_wall_%g_flats", theWall);
  std::snprintf(aWhat,
                sizeof(aWhat),
                "%d of %d flats generate one face of the answer",
                aNbFlatsRight,
                aNbFlats);
  Row(aName, aNbFlats == 5 && aNbFlatsRight == 5, aWhat);

  // the rounds: what each generates, and the edges that the faces generated by the two flats
  // beside it have in common
  Ancestors aPartEF;
  TopExp::MapShapesAndAncestors(thePart, TopAbs_EDGE, TopAbs_FACE, aPartEF);
  int aNbRounds = 0, aNbRoundsRight = 0;
  for (TopExp_Explorer anExp(thePart, TopAbs_FACE); anExp.More(); anExp.Next())
  {
    const TopoDS_Face& aF = TopoDS::Face(anExp.Current());
    if (BRepAdaptor_Surface(aF).GetType() != GeomAbs_Cylinder)
    {
      continue;
    }
    ++aNbRounds;
    const int    aNbGenF = NbIn(aMaker.Generated(aF), aInResult);
    TopoDS_Shape aFlatImage[2];
    int          aNbLong = 0, aNbGenE = 0;
    ShapeMap     aSeen;
    for (TopExp_Explorer anEExp(aF, TopAbs_EDGE); anEExp.More(); anEExp.Next())
    {
      const TopoDS_Edge& anE = TopoDS::Edge(anEExp.Current());
      if (aSeen.Contains(anE) || BRepAdaptor_Curve(anE).GetType() != GeomAbs_Line || aNbLong == 2)
      {
        continue;
      }
      aSeen.Add(anE);
      aNbGenE += NbIn(aMaker.Generated(anE), aInResult);
      for (NCollection_List<TopoDS_Shape>::Iterator anIt(aPartEF.FindFromKey(anE)); anIt.More();
           anIt.Next())
      {
        if (!anIt.Value().IsSame(aF))
        {
          const NCollection_List<TopoDS_Shape>& aGen = aMaker.Generated(anIt.Value());
          if (aGen.Extent() == 1)
          {
            aFlatImage[aNbLong] = aGen.First();
          }
        }
      }
      ++aNbLong;
    }
    int    aNbCommon = 0;
    gp_Pnt aMid;
    double aLength = 0.;
    for (int i = 1; i <= anEF.Extent() && !aFlatImage[0].IsNull() && !aFlatImage[1].IsNull(); ++i)
    {
      bool hasFirst = false, hasSecond = false;
      for (NCollection_List<TopoDS_Shape>::Iterator anIt(anEF(i)); anIt.More(); anIt.Next())
      {
        hasFirst  = hasFirst || anIt.Value().IsSame(aFlatImage[0]);
        hasSecond = hasSecond || anIt.Value().IsSame(aFlatImage[1]);
      }
      if (hasFirst && hasSecond)
      {
        ++aNbCommon;
        const BRepAdaptor_Curve aC(TopoDS::Edge(anEF.FindKey(i)));
        aMid    = Middle(TopoDS::Edge(anEF.FindKey(i)));
        aLength = aC.LastParameter() - aC.FirstParameter();
      }
    }
    std::printf(
      "     wall %g, a round: generates %d faces, called deleted: %s; its two long edges generate "
      "%d edges; the faces of the two flats beside it share %d edges",
      theWall,
      aNbGenF,
      aMaker.IsDeleted(aF) ? "yes" : "no",
      aNbGenE,
      aNbCommon);
    if (aNbCommon == 1)
    {
      std::printf(", %.4f long, its middle at (%.4f %.4f %.4f)",
                  aLength,
                  aMid.X(),
                  aMid.Y(),
                  aMid.Z());
    }
    std::printf("\n");
    aNbRoundsRight += aNbGenF == 0 && aNbCommon == 1 && std::abs(aMid.Z() - theWall) < 1.e-6
                          && (std::abs(aLength - (20. - 2. * theWall)) < 1.e-6
                              || std::abs(aLength - (14. - 2. * theWall)) < 1.e-6)
                        ? 1
                        : 0;
  }
  if (theIsTheCase)
  {
    std::snprintf(
      aWhat,
      sizeof(aWhat),
      "%d of %d rounds generate no face, and the faces of the two flats beside each share "
      "one edge, the hollow's bottom edge",
      aNbRoundsRight,
      aNbRounds);
    Row("names_wall_2_rounds", aNbRounds == 4 && aNbRoundsRight == 4, aWhat);
    const NCollection_List<TopoDS_Shape>& aMod = aMaker.Modified(aTop);
    std::snprintf(aWhat,
                  sizeof(aWhat),
                  "the removed face is modified into %d shapes, %d of them in the answer",
                  aMod.Extent(),
                  NbIn(aMod, aInResult));
    Row("names_wall_2_removed", aMod.Extent() == 1 && NbIn(aMod, aInResult) == 1, aWhat);
  }
}
} // namespace

int main()
{
  BRepOffset_SetFixLevel(5);
  const TopoDS_Shape aPart = Part();
  Ask(aPart, 1.9, false);
  Ask(aPart, 2., true);
  Ask(aPart, 2.1, false);
  return theNbFailed == 0 ? 0 : 1;
}
