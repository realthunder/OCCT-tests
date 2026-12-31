// LocOpe_BuildShape on many faces that share their edges (README.md).
//
//   build_shape                                        the rows: PASS or FAIL each, and the count
//   build_shape <sheet|ball|nested|mixed> <size> <out>  one case, its answer written as a BRep
//
// The kinds: "sheet", size x size squares in a plane, every third given turned over; "ball", a
// ball in triangles, size rings and twice as many round, every fifth turned over; "nested", a
// box in a box and one apart; "mixed", the same three boxes' faces given by turns, every second
// turned over, and two loose faces joined at an edge.
//
// Build against an installed kernel:
//
//   g++ -std=c++17 -O1 -I<prefix>/include/opencascade build_shape.cpp -o build_shape \
//       -L<prefix>/lib -lTKernel -lTKMath -lTKBRep -lTKG2d -lTKG3d -lTKGeomBase -lTKTopAlgo \
//       -lTKPrim -lTKBO -lTKFeat -Wl,-rpath,<prefix>/lib -Wl,-rpath-link,<prefix>/lib
#include <BRepBuilderAPI_MakeEdge.hxx>
#include <BRepBuilderAPI_MakeFace.hxx>
#include <BRepBuilderAPI_MakeVertex.hxx>
#include <BRepBuilderAPI_MakeWire.hxx>
#include <BRepPrimAPI_MakeBox.hxx>
#include <BRepTools.hxx>
#include <LocOpe_BuildShape.hxx>
#include <NCollection_List.hxx>
#include <TopExp_Explorer.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Edge.hxx>
#include <TopoDS_Face.hxx>
#include <TopoDS_Vertex.hxx>
#include <gp_Pnt.hxx>

#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <map>
#include <string>
#include <utility>
#include <vector>

namespace
{
struct Mesh
{
  std::vector<TopoDS_Vertex>                 Vertices;
  std::map<std::pair<int, int>, TopoDS_Edge> Edges;

  int vertex(const gp_Pnt& theP)
  {
    Vertices.push_back(BRepBuilderAPI_MakeVertex(theP).Vertex());
    return int(Vertices.size()) - 1;
  }

  // the one edge between two vertices, turned from the first to the second
  TopoDS_Edge edge(const int theA, const int theB)
  {
    const std::pair<int, int> aKey(std::min(theA, theB), std::max(theA, theB));
    auto                      anIt = Edges.find(aKey);
    if (anIt == Edges.end())
    {
      anIt = Edges
               .emplace(aKey,
                        BRepBuilderAPI_MakeEdge(Vertices[aKey.first], Vertices[aKey.second]).Edge())
               .first;
    }
    TopoDS_Edge anEdge = anIt->second;
    if (theA > theB)
    {
      anEdge.Reverse();
    }
    return anEdge;
  }

  TopoDS_Face face(const std::vector<int>& theLoop)
  {
    BRepBuilderAPI_MakeWire aWire;
    for (size_t i = 0; i < theLoop.size(); ++i)
    {
      aWire.Add(edge(theLoop[i], theLoop[(i + 1) % theLoop.size()]));
    }
    return BRepBuilderAPI_MakeFace(aWire.Wire(), true).Face();
  }
};
} // namespace

// One case: the numbers of solids, shells and faces of the answer, which is written to theOut
// where one is given.
static bool run(const std::string& aKind, const int aSize, const char* theOut, int aNb[3])
{
  NCollection_List<TopoDS_Shape> aFaces;
  Mesh                           aMesh;
  if (aKind == "sheet")
  {
    // aSize x aSize squares in a plane; every second one given turned over
    std::vector<int> aGrid;
    for (int j = 0; j <= aSize; ++j)
      for (int i = 0; i <= aSize; ++i)
        aGrid.push_back(aMesh.vertex(gp_Pnt(i, j, 0)));
    const int aRow = aSize + 1;
    for (int j = 0; j < aSize; ++j)
      for (int i = 0; i < aSize; ++i)
      {
        TopoDS_Face aFace = aMesh.face({aGrid[j * aRow + i],
                                        aGrid[j * aRow + i + 1],
                                        aGrid[(j + 1) * aRow + i + 1],
                                        aGrid[(j + 1) * aRow + i]});
        if ((i + 2 * j) % 3 == 0)
          aFace.Reverse();
        aFaces.Append(aFace);
      }
  }
  else if (aKind == "ball")
  {
    // a ball in triangles: aSize rings, 2 aSize round; every fifth given turned over
    const int aRound = 2 * aSize;
    const int aNorth = aMesh.vertex(gp_Pnt(0, 0, 10)), aSouth = aMesh.vertex(gp_Pnt(0, 0, -10));
    std::vector<int> aGrid;
    for (int j = 1; j < aSize; ++j)
      for (int i = 0; i < aRound; ++i)
      {
        const double aLat = M_PI * j / aSize, aLon = 2. * M_PI * i / aRound;
        aGrid.push_back(aMesh.vertex(
          gp_Pnt(10 * sin(aLat) * cos(aLon), 10 * sin(aLat) * sin(aLon), 10 * cos(aLat))));
      }
    const auto at     = [&](int j, int i) { return aGrid[(j - 1) * aRound + i % aRound]; };
    int        aCount = 0;
    const auto add    = [&](const std::vector<int>& theLoop) {
      TopoDS_Face aFace = aMesh.face(theLoop);
      if (++aCount % 5 == 0)
        aFace.Reverse();
      aFaces.Append(aFace);
    };
    for (int i = 0; i < aRound; ++i)
    {
      add({aNorth, at(1, i), at(1, i + 1)});
      add({aSouth, at(aSize - 1, i + 1), at(aSize - 1, i)});
    }
    for (int j = 1; j < aSize - 1; ++j)
      for (int i = 0; i < aRound; ++i)
      {
        add({at(j, i), at(j + 1, i), at(j + 1, i + 1)});
        add({at(j, i), at(j + 1, i + 1), at(j, i + 1)});
      }
  }
  else
  {
    // boxes: one in another, one apart; "mixed" gives their faces by turns and adds a loose sheet
    std::vector<TopoDS_Shape> aBoxes{
      BRepPrimAPI_MakeBox(gp_Pnt(0, 0, 0), 10. * aSize, 10., 10.).Shape(),
      BRepPrimAPI_MakeBox(gp_Pnt(2, 2, 2), 3., 3., 3.).Shape(),
      BRepPrimAPI_MakeBox(gp_Pnt(0, 30, 0), 5., 5., 5.).Shape()};
    std::vector<std::vector<TopoDS_Shape>> aLists;
    for (const TopoDS_Shape& aBox : aBoxes)
    {
      aLists.emplace_back();
      for (TopExp_Explorer anExp(aBox, TopAbs_FACE); anExp.More(); anExp.Next())
        aLists.back().push_back(anExp.Current());
    }
    if (aKind == "mixed")
    {
      for (int k = 0; k < 6; ++k)
        for (auto& aList : aLists)
          aFaces.Append(k % 2 == 0 ? aList[k] : aList[k].Reversed());
      const int a1 = aMesh.vertex(gp_Pnt(50, 0, 0)), a2 = aMesh.vertex(gp_Pnt(60, 0, 0)),
                a3 = aMesh.vertex(gp_Pnt(60, 10, 0)), a4 = aMesh.vertex(gp_Pnt(50, 10, 0)),
                a5 = aMesh.vertex(gp_Pnt(70, 0, 5)), a6 = aMesh.vertex(gp_Pnt(70, 10, 5));
      aFaces.Append(aMesh.face({a1, a2, a3, a4}));
      aFaces.Append(aMesh.face({a2, a5, a6, a3}));
    }
    else
    {
      for (auto& aList : aLists)
        for (const TopoDS_Shape& aFace : aList)
          aFaces.Append(aFace);
    }
  }
  LocOpe_BuildShape      aBuilder(aFaces);
  const TopoDS_Shape     aResult   = aBuilder.Shape();
  const TopAbs_ShapeEnum aTypes[3] = {TopAbs_SOLID, TopAbs_SHELL, TopAbs_FACE};
  for (int k = 0; k < 3; ++k)
  {
    aNb[k] = 0;
    for (TopExp_Explorer anExp(aResult, aTypes[k]); anExp.More(); anExp.Next())
      ++aNb[k];
  }
  return theOut == nullptr || BRepTools::Write(aResult, theOut);
}

int main(int theArgc, char** theArgv)
{
  int aNb[3];
  if (theArgc >= 4)
  {
    const bool isWritten = run(theArgv[1], std::atoi(theArgv[2]), theArgv[3], aNb);
    std::printf("%s %s: solids %d shells %d faces %d\n",
                theArgv[1],
                theArgv[2],
                aNb[0],
                aNb[1],
                aNb[2]);
    return isWritten ? 0 : 1;
  }

  // kind, size, and the solids, shells and faces wanted
  const struct
  {
    const char* Kind;
    int         Size;
    int         Wants[3];
  } aRows[] = {{"sheet", 20, {0, 1, 400}},
               {"sheet", 60, {0, 1, 3600}},
               {"ball", 8, {1, 1, 224}},
               {"ball", 30, {1, 1, 3480}},
               {"ball", 40, {1, 1, 6240}},
               {"nested", 1, {2, 3, 18}},
               {"mixed", 1, {2, 4, 20}}};

  int aFailures = 0;
  for (const auto& aRow : aRows)
  {
    // the line is begun before the case: a broken stack ends the program in it
    std::printf("%s_%d: ", aRow.Kind, aRow.Size);
    std::fflush(stdout);
    run(aRow.Kind, aRow.Size, nullptr, aNb);
    const bool isRight =
      aNb[0] == aRow.Wants[0] && aNb[1] == aRow.Wants[1] && aNb[2] == aRow.Wants[2];
    std::printf("%s  solids %d shells %d faces %d\n",
                isRight ? "PASS" : "FAIL",
                aNb[0],
                aNb[1],
                aNb[2]);
    aFailures += isRight ? 0 : 1;
  }
  std::printf("---\n%d failed\n", aFailures);
  return aFailures == 0 ? 0 : 1;
}
