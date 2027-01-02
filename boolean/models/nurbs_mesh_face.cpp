// nurbs_mesh_face: a shape of splines that carries a mesh, converted to
// splines again (BRepBuilderAPI_NurbsConvert) or stretched again by a general
// transformation (BRepBuilderAPI_GTransform, which converts first). See
// ../README.md, "A face that only gets a new mesh".
//
// BRepTools_Modifier::Rebuild makes a new face for a new triangulation "with
// bare triangulation": meant for a face that has a mesh and nothing else. The
// conversion gives no new surface for a face that is a spline already, but
// answered that it has a new triangulation, the copy of its mesh, so such a
// face lost its surface: a box came back with six faces that have none,
// which nothing after the conversion is prepared for; a cylinder, a ball and
// a ring did not get through the conversion, which asks the seam's face for
// its surface. Now the conversion gives no new mesh to a face that keeps its
// surface.
//
// Runs: box, cylinder, ball, ring, each stretched (1, 2, 3) and meshed at
// 0.05, then (a) converted again and (b) stretched back: every face has a
// surface, the result is valid, and its volume, area and greatest edge
// tolerance are those of the same run without the mesh; and the meshed shape
// itself is afterwards what it was, mesh and all. The box alone, first and
// after them (inputsPCurves): the pcurves of the converted shape's own edges
// are afterwards the curves they were. And a face that is a
// triangulation and nothing else, converted and stretched: it stays without
// a surface and keeps its triangulation, as before.
//
// WARNING: on a kernel before the fix the first run that fails is the last
// line printed (the box is told by its faces and ends the run; the runs
// after it are not for that kernel).
//
// Build (OCCT install prefix O):
//   c++ -std=c++17 -w -I$O/include/opencascade nurbs_mesh_face.cpp -L$O/lib \
//     -Wl,-rpath,$O/lib -lTKMesh -lTKPrim -lTKTopAlgo -lTKBRep -lTKGeomAlgo \
//     -lTKGeomBase -lTKG3d -lTKG2d -lTKMath -lTKernel -o nurbs_mesh_face
// Run: ./nurbs_mesh_face   (exit 0 when every run passes)
//      ./nurbs_mesh_face bare   only the face that is a mesh and nothing else
#include <BRepBuilderAPI_GTransform.hxx>
#include <BRepBuilderAPI_NurbsConvert.hxx>
#include <BRepCheck_Analyzer.hxx>
#include <BRepGProp.hxx>
#include <BRepMesh_IncrementalMesh.hxx>
#include <BRepPrimAPI_MakeBox.hxx>
#include <BRepPrimAPI_MakeCylinder.hxx>
#include <BRepPrimAPI_MakeSphere.hxx>
#include <BRepPrimAPI_MakeTorus.hxx>
#include <BRep_Builder.hxx>
#include <BRep_CurveRepresentation.hxx>
#include <BRep_TEdge.hxx>
#include <BRep_Tool.hxx>
#include <Geom2d_Curve.hxx>
#include <GProp_GProps.hxx>
#include <Poly_Triangulation.hxx>
#include <TopExp_Explorer.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Face.hxx>
#include <gp_GTrsf.hxx>

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <vector>

struct Measure
{
  int    myFaces = 0, myBare = 0, myMeshed = 0;
  bool   myValid = false;
  double myVolume = 0., myArea = 0., myTol = 0.;
};

static Measure measure(const TopoDS_Shape& theShape)
{
  Measure m;
  for (TopExp_Explorer e(theShape, TopAbs_FACE); e.More(); e.Next(), ++m.myFaces)
  {
    TopLoc_Location    l;
    const TopoDS_Face& f = TopoDS::Face(e.Current());
    if (BRep_Tool::Surface(f).IsNull())
      ++m.myBare;
    if (!BRep_Tool::Triangulation(f, l).IsNull())
      ++m.myMeshed;
  }
  if (m.myBare)
    return m; // nothing else may be asked of such a shape
  for (TopExp_Explorer e(theShape, TopAbs_EDGE); e.More(); e.Next())
    m.myTol = std::max(m.myTol, BRep_Tool::Tolerance(TopoDS::Edge(e.Current())));
  GProp_GProps v, a;
  BRepGProp::VolumeProperties(theShape, v);
  BRepGProp::SurfaceProperties(theShape, a);
  m.myVolume = v.Mass();
  m.myArea   = a.Mass();
  m.myValid  = BRepCheck_Analyzer(theShape).IsValid();
  return m;
}

// The pcurves of a shape's edges: for every edge on every face the curve
// itself, its range and its two ends; and for every edge how many curves on
// a surface it holds.
struct PCurves
{
  std::vector<const Geom2d_Curve*> myCurves;
  std::vector<double>              myNumbers;
  std::vector<int>                 myCounts;
};

static PCurves pcurves(const TopoDS_Shape& theShape)
{
  PCurves r;
  for (TopExp_Explorer f(theShape, TopAbs_FACE); f.More(); f.Next())
  {
    for (TopExp_Explorer e(f.Current(), TopAbs_EDGE); e.More(); e.Next())
    {
      double                          a = 0., b = 0.;
      const occ::handle<Geom2d_Curve> c =
        BRep_Tool::CurveOnSurface(TopoDS::Edge(e.Current()), TopoDS::Face(f.Current()), a, b);
      r.myCurves.push_back(c.get());
      r.myNumbers.push_back(a);
      r.myNumbers.push_back(b);
      if (!c.IsNull())
      {
        const gp_Pnt2d p = c->Value(a), q = c->Value(b);
        r.myNumbers.insert(r.myNumbers.end(), {p.X(), p.Y(), q.X(), q.Y()});
      }
    }
  }
  for (TopExp_Explorer e(theShape, TopAbs_EDGE); e.More(); e.Next())
  {
    int                                                               n = 0;
    const occ::handle<BRep_TEdge>                                     t = occ::down_cast<BRep_TEdge>(e.Current().TShape());
    NCollection_List<occ::handle<BRep_CurveRepresentation>>::Iterator it(t->Curves());
    for (; it.More(); it.Next())
    {
      if (it.Value()->IsCurveOnSurface())
        ++n;
    }
    r.myCounts.push_back(n);
  }
  return r;
}

static int failed = 0;

static void row(const char* theKind, const char* theWhat, const Measure& theGot, const Measure& theWant)
{
  if (theGot.myBare)
  {
    printf("nurbs mesh %-9s %-22s FAIL  %d of %d faces without a surface\n", theKind, theWhat, theGot.myBare, theGot.myFaces);
    fflush(stdout);
    exit(1);
  }
  const bool ok = theGot.myValid && theGot.myFaces == theWant.myFaces
                  && std::abs(theGot.myVolume - theWant.myVolume) <= 1e-9 * theWant.myVolume
                  && std::abs(theGot.myArea - theWant.myArea) <= 1e-9 * theWant.myArea
                  && std::abs(theGot.myTol - theWant.myTol) <= 1e-12;
  if (!ok)
    ++failed;
  printf("nurbs mesh %-9s %-22s %s  volume %.6f (%.6f) area %.6f (%.6f) tolerance %.3g (%.3g) valid %d, %d faces, %d with a mesh\n",
         theKind, theWhat, ok ? "PASS" : "FAIL", theGot.myVolume, theWant.myVolume, theGot.myArea, theWant.myArea,
         theGot.myTol, theWant.myTol, (int)theGot.myValid, theGot.myFaces, theGot.myMeshed);
  fflush(stdout);
}

// In plain terms: converting a shape changes nothing of the shape that is
// converted. A box of splines with a mesh: the pcurves of its edges are
// afterwards the curves they were, as many, with the same ranges and ends.
// <thePlain>: the box converted to splines as it is, else stretched (1, 2, 3).
// (A kernel that made the new faces with the old surfaces computed the
// pcurves again and wrote them to the plain box's edges; on the kernel before
// the plain box does not get through the conversion, the stretched one holds.)
static void inputsPCurves(const bool thePlain, const gp_GTrsf& theStretch)
{
  const TopoDS_Shape aBox = thePlain ? BRepBuilderAPI_NurbsConvert(BRepPrimAPI_MakeBox(4., 5., 6.).Shape(), true).Shape()
                                     : BRepBuilderAPI_GTransform(BRepPrimAPI_MakeBox(4., 5., 6.).Shape(), theStretch, true).Shape();
  BRepMesh_IncrementalMesh    aMesh(aBox, 0.05);
  const PCurves               aWas = pcurves(aBox);
  BRepBuilderAPI_NurbsConvert aConv(aBox, true);
  const PCurves               aIs      = pcurves(aBox);
  int                         aCounted = 0;
  for (int n : aWas.myCounts)
    aCounted += n;
  const bool ok = aWas.myCurves == aIs.myCurves && aWas.myNumbers == aIs.myNumbers && aWas.myCounts == aIs.myCounts;
  if (!ok)
    ++failed;
  printf("nurbs mesh %-9s %-22s %s  %zu pcurves on %zu edges, %d held: the same curves %d, ranges and ends %d, as many %d\n",
         thePlain ? "plain box" : "box", "the input's pcurves", ok ? "PASS" : "FAIL", aWas.myCurves.size(), aWas.myCounts.size(),
         aCounted, (int)(aWas.myCurves == aIs.myCurves), (int)(aWas.myNumbers == aIs.myNumbers), (int)(aWas.myCounts == aIs.myCounts));
  fflush(stdout);
}

int main(int argc, char**)
{
  const bool onlyBare = argc > 1;
  gp_GTrsf aStretch, aBack;
  aStretch.SetValue(2, 2, 2.);
  aStretch.SetValue(3, 3, 3.);
  aBack.SetValue(2, 2, 0.5);
  aBack.SetValue(3, 3, 1. / 3.);

  if (!onlyBare)
  {
    inputsPCurves(false, aStretch);
  }

  const char* aKinds[4] = {"box", "cylinder", "ball", "ring"};
  for (int k = 0; k < 4 && !onlyBare; ++k)
  {
    const TopoDS_Shape aPrim = k == 0   ? BRepPrimAPI_MakeBox(4., 5., 6.).Shape()
                               : k == 1 ? BRepPrimAPI_MakeCylinder(3., 8.).Shape()
                               : k == 2 ? BRepPrimAPI_MakeSphere(5.).Shape()
                                        : BRepPrimAPI_MakeTorus(8., 2.).Shape();
    // without a mesh
    const TopoDS_Shape aPlain = BRepBuilderAPI_GTransform(aPrim, aStretch, true).Shape();
    const Measure      aWantConverted = measure(BRepBuilderAPI_NurbsConvert(aPlain, true).Shape());
    const Measure      aWantBack      = measure(BRepBuilderAPI_GTransform(aPlain, aBack, true).Shape());
    // with one
    const TopoDS_Shape       aMeshed = BRepBuilderAPI_GTransform(aPrim, aStretch, true).Shape();
    BRepMesh_IncrementalMesh aMesh(aMeshed, 0.05);
    row(aKinds[k], "converted again", measure(BRepBuilderAPI_NurbsConvert(aMeshed, true).Shape()), aWantConverted);
    row(aKinds[k], "stretched back", measure(BRepBuilderAPI_GTransform(aMeshed, aBack, true).Shape()), aWantBack);
    // the shape that was converted is what it was
    const Measure aWantInput = measure(aPlain);
    const Measure aInput     = measure(aMeshed);
    row(aKinds[k], "the shape itself", aInput, aWantInput);
    if (aInput.myMeshed != aInput.myFaces)
    {
      ++failed;
      printf("nurbs mesh %-9s %-22s FAIL  %d of %d faces still have their mesh\n", aKinds[k], "the shape itself", aInput.myMeshed, aInput.myFaces);
    }
  }

  if (!onlyBare)
  {
    inputsPCurves(true, aStretch);
  }

  // a face that is a triangulation and nothing else: two triangles
  occ::handle<Poly_Triangulation> aTri = new Poly_Triangulation(4, 2, false);
  aTri->SetNode(1, gp_Pnt(0, 0, 0));
  aTri->SetNode(2, gp_Pnt(4, 0, 0));
  aTri->SetNode(3, gp_Pnt(4, 3, 0));
  aTri->SetNode(4, gp_Pnt(0, 3, 1));
  aTri->SetTriangle(1, Poly_Triangle(1, 2, 3));
  aTri->SetTriangle(2, Poly_Triangle(1, 3, 4));
  TopoDS_Face  aBareFace;
  BRep_Builder aBuilder;
  aBuilder.MakeFace(aBareFace, aTri);
  for (int i = 0; i < 2; ++i)
  {
    const TopoDS_Shape r = i == 0 ? BRepBuilderAPI_NurbsConvert(aBareFace, true).Shape()
                                  : BRepBuilderAPI_GTransform(aBareFace, aStretch, true).Shape();
    int  aFaces = 0, aBare = 0, aNodes = 0;
    for (TopExp_Explorer e(r, TopAbs_FACE); e.More(); e.Next(), ++aFaces)
    {
      TopLoc_Location    l;
      const TopoDS_Face& f = TopoDS::Face(e.Current());
      if (BRep_Tool::Surface(f).IsNull())
        ++aBare;
      if (!BRep_Tool::Triangulation(f, l).IsNull())
        aNodes = BRep_Tool::Triangulation(f, l)->NbNodes();
    }
    const bool ok = aFaces == 1 && aBare == 1 && aNodes == 4;
    if (!ok)
      ++failed;
    printf("nurbs mesh %-9s %-22s %s  %d face, %d without a surface, %d nodes (1, 1, 4)\n", "mesh only",
           i == 0 ? "converted" : "stretched", ok ? "PASS" : "FAIL", aFaces, aBare, aNodes);
  }
  printf("---\nsummary: %s\n", failed ? "FAIL" : "PASS");
  return failed ? 1 : 0;
}
