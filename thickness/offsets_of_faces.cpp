// offsets_of_faces.cpp: a solid of planes alone, its faces moved each by its own value.
//
// The kernel has a way of its own for a shape of planes alone with the Intersection join
// (BuildSplitsOfExtendedFaces): each face's plane is cut by its neighbours' and the pieces that
// belong to the answer are chosen. A face may then stand off the place its own offset had
// altogether, and rightly: beside a notch that closes, or where a neighbour is moved further than
// it. The fork had laid a rule of the other way over these pieces too -- a piece must lie on its
// face's own offset -- and dropped them: the L below, the wall of its notch moved 5 and the rest
// 1, came out 343 for 441, and others "done" with no shape (README.md here, sec 128; the last
// two rows are sec 130's).
//
// The rows are cases of OCCT's own tests (tests/offset/shape_type_i_c V4, P3, XT2 and
// shape_type_i_c_multi A3), which need no data file, made by the kernel's calls as DRAW makes
// them; the values are the tests' own, each the volume of a few boxes.
//
// The last two are the L's with the edge along the prism at the profile's first point rounded by
// 0.5, far from the notch. The shape is then not planes alone and goes the other way, which does
// not make it: upstream 8.0.1 ends "done" with no shape, the fork says "not done". The rows ask
// for the right volume -- the plain one less what the round of radius 0.5 + 1 takes off the
// corner, (1 - pi / 4) * 1.5^2 over the prism's length + 2 -- or "not done", so that they stay
// right on the day the shape is made, and fail on a wrong volume or on "done" with no shape.
//
// The top_in_nine rows are a box 10 x 10 x 5 whose top is nine faces in one plane (cut at 4 and
// at 6 both ways), the shape of shape_type_i_c_multi B4 made without its data file: eight of the
// nine moved out by 1 and the middle one told to stay, or moved by another value. Each face's
// pieces lie in the plane of its own offset and nowhere else: with the fork's rule gone and one
// more left on (BRepOffset_Inter3d::ConnexIntByInt, a face on the plane of a face its neighbour
// is cut by already takes that edge -- for the loops, as the rule was) the middle moved with its
// neighbours, 600 for 596 and valid. Each volume is the box and the faces' areas by their values.
//
// The u_split rows are the shape of shape_type_i_c_multi B9 made without its data file: a U
// (10 x 10 outside, its wall 1 thick, 10 high) whose eight side faces are each in four bands,
// split at 2, 4 and 7 on the faces across x and at 2, 4 and 6 on the faces across y. A third rule
// of the loops stood in its way (the same ConnexIntByInt: a face that only carries on, in its own
// plane, a face the other meets along an edge is not intersected again): with the second rule
// gone and this one left, the band of six faces moved by 3 and by 2 was not made.
//
// Build against an OCCT install, and run:
//   c++ -std=c++17 -O1 -I<prefix>/include/opencascade offsets_of_faces.cpp -o offsets \
//       -L<prefix>/lib -lTKernel -lTKMath -lTKBRep -lTKG2d -lTKG3d -lTKGeomBase -lTKTopAlgo \
//       -lTKPrim -lTKOffset -lTKFillet -lTKBO -Wl,-rpath,<prefix>/lib -Wl,-rpath-link,<prefix>/lib
//   ./offsets   # a line per case, exits 1 on a failure
#include <BRepBuilderAPI_MakeFace.hxx>
#include <BRepBuilderAPI_MakePolygon.hxx>
#include <BRepBuilderAPI_MakeSolid.hxx>
#include <BRepBuilderAPI_Sewing.hxx>
#include <BRepCheck_Analyzer.hxx>
#include <BRepFilletAPI_MakeFillet.hxx>
#include <BRepGProp.hxx>
#include <BRepOffset_MakeOffset.hxx>
#include <BRepPrimAPI_MakePrism.hxx>
#include <BRep_Tool.hxx>
#include <GProp_GProps.hxx>
#include <Standard_Failure.hxx>
#include <TopExp.hxx>
#include <TopExp_Explorer.hxx>
#include <NCollection_IndexedMap.hxx>
#include <TopTools_ShapeMapHasher.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Edge.hxx>
#include <TopoDS_Face.hxx>
#include <TopoDS_Vertex.hxx>

#include <cmath>
#include <cstdio>
#include <map>
#include <vector>

static int theFailures = 0;

// The prism along y, of the given length, of the polygon of the points (x, z) given.
static TopoDS_Shape prism(const std::vector<double>& theXZ, const double theLength)
{
  BRepBuilderAPI_MakePolygon aPolygon;
  for (size_t i = 0; i + 1 < theXZ.size(); i += 2)
  {
    aPolygon.Add(gp_Pnt(theXZ[i], 0., theXZ[i + 1]));
  }
  aPolygon.Close();
  return BRepPrimAPI_MakePrism(BRepBuilderAPI_MakeFace(aPolygon.Wire(), true).Face(),
                               gp_Vec(0., theLength, 0.))
    .Shape();
}

// The faces in the order DRAW's "explode s f" names them.
static std::vector<TopoDS_Face> facesOf(const TopoDS_Shape& theShape)
{
  NCollection_IndexedMap<TopoDS_Shape, TopTools_ShapeMapHasher> aMap;
  TopExp::MapShapes(theShape, TopAbs_FACE, aMap);
  std::vector<TopoDS_Face> aFaces;
  for (int i = 1; i <= aMap.Extent(); ++i)
  {
    aFaces.push_back(TopoDS::Face(aMap(i)));
  }
  return aFaces;
}

// The face of the points given, each (x, y, z).
static TopoDS_Face faceOf(const std::vector<double>& theXYZ)
{
  BRepBuilderAPI_MakePolygon aPolygon;
  for (size_t i = 0; i + 2 < theXYZ.size(); i += 3)
  {
    aPolygon.Add(gp_Pnt(theXYZ[i], theXYZ[i + 1], theXYZ[i + 2]));
  }
  aPolygon.Close();
  return BRepBuilderAPI_MakeFace(aPolygon.Wire(), true).Face();
}

// A box 10 x 10 x 5 whose top is nine faces in one plane, cut at 4 and at 6 both ways.
// theTops: the nine as they are in the solid, row by row from (0, 0); the middle is the fifth.
static TopoDS_Shape topInNine(std::vector<TopoDS_Face>& theTops)
{
  const double          aCuts[4] = {0., 4., 6., 10.};
  BRepBuilderAPI_Sewing aSewing(1e-6);
  aSewing.Add(faceOf({0, 0, 0, 0, 10, 0, 10, 10, 0, 10, 0, 0}));
  aSewing.Add(faceOf({0, 0, 0, 10, 0, 0, 10, 0, 5, 6, 0, 5, 4, 0, 5, 0, 0, 5}));
  aSewing.Add(faceOf({10, 0, 0, 10, 10, 0, 10, 10, 5, 10, 6, 5, 10, 4, 5, 10, 0, 5}));
  aSewing.Add(faceOf({10, 10, 0, 0, 10, 0, 0, 10, 5, 4, 10, 5, 6, 10, 5, 10, 10, 5}));
  aSewing.Add(faceOf({0, 10, 0, 0, 0, 0, 0, 0, 5, 0, 4, 5, 0, 6, 5, 0, 10, 5}));
  for (int j = 0; j < 3; ++j)
  {
    for (int i = 0; i < 3; ++i)
    {
      aSewing.Add(faceOf({aCuts[i],
                          aCuts[j],
                          5.,
                          aCuts[i + 1],
                          aCuts[j],
                          5.,
                          aCuts[i + 1],
                          aCuts[j + 1],
                          5.,
                          aCuts[i],
                          aCuts[j + 1],
                          5.}));
    }
  }
  aSewing.Perform();
  TopExp_Explorer aShell(aSewing.SewedShape(), TopAbs_SHELL);
  TopoDS_Shape    aSolid = BRepBuilderAPI_MakeSolid(TopoDS::Shell(aShell.Current())).Solid();
  GProp_GProps    aProps;
  BRepGProp::VolumeProperties(aSolid, aProps);
  if (aProps.Mass() < 0.)
  {
    aSolid.Reverse();
  }
  theTops.assign(9, TopoDS_Face());
  for (const TopoDS_Face& aFace : facesOf(aSolid))
  {
    GProp_GProps aSurface;
    BRepGProp::SurfaceProperties(aFace, aSurface);
    const gp_Pnt aCentre = aSurface.CentreOfMass();
    if (std::abs(aCentre.Z() - 5.) < 1e-9)
    {
      const int i        = aCentre.X() < 4. ? 0 : aCentre.X() < 6. ? 1 : 2;
      const int j        = aCentre.Y() < 4. ? 0 : aCentre.Y() < 6. ? 1 : 2;
      theTops[i + 3 * j] = aFace;
    }
  }
  return aSolid;
}

// The face of the solid whose centre is the point given.
static TopoDS_Face faceAt(const TopoDS_Shape& theShape, const gp_Pnt& theCentre)
{
  for (const TopoDS_Face& aFace : facesOf(theShape))
  {
    GProp_GProps aSurface;
    BRepGProp::SurfaceProperties(aFace, aSurface);
    if (aSurface.CentreOfMass().Distance(theCentre) < 1e-6)
    {
      return aFace;
    }
  }
  std::printf("FAIL  no face at (%g, %g, %g)\n", theCentre.X(), theCentre.Y(), theCentre.Z());
  ++theFailures;
  return TopoDS_Face();
}

// A U standing 10 high: 10 x 10 outside, open towards +y, its wall 1 thick. Each of its eight
// side faces is in four bands: split at 2, 4 and 7 where it lies across x, with a vertex at 6
// on its upright edges, and at 2, 4 and 6 where it lies across y, with a vertex at 7.
static TopoDS_Shape uSplit()
{
  const double aU[8][2] = {{0, 0}, {10, 0}, {10, 10}, {9, 10}, {9, 1}, {1, 1}, {1, 10}, {0, 10}};
  BRepBuilderAPI_Sewing aSewing(1e-6);
  std::vector<double>   aBottom, aTop;
  for (int i = 0; i < 8; ++i)
  {
    aBottom.insert(aBottom.end(), {aU[7 - i][0], aU[7 - i][1], 0.});
    aTop.insert(aTop.end(), {aU[i][0], aU[i][1], 10.});
  }
  aSewing.Add(faceOf(aBottom));
  aSewing.Add(faceOf(aTop));
  for (int i = 0; i < 8; ++i)
  {
    const double* aP       = aU[i];
    const double* aQ       = aU[(i + 1) % 8];
    const bool    isAcross = aP[0] == aQ[0]; // the side lies across x
    const double  aCuts[5] = {0., 2., 4., isAcross ? 7. : 6., 10.};
    const double  aMid     = isAcross ? 6. : 7.;
    for (int k = 0; k < 4; ++k)
    {
      const double        aZ1 = aCuts[k], aZ2 = aCuts[k + 1];
      std::vector<double> aBand{aP[0], aP[1], aZ1, aQ[0], aQ[1], aZ1};
      if (aZ1 < aMid && aMid < aZ2)
      {
        aBand.insert(aBand.end(), {aQ[0], aQ[1], aMid});
      }
      aBand.insert(aBand.end(), {aQ[0], aQ[1], aZ2, aP[0], aP[1], aZ2});
      if (aZ1 < aMid && aMid < aZ2)
      {
        aBand.insert(aBand.end(), {aP[0], aP[1], aMid});
      }
      aSewing.Add(faceOf(aBand));
    }
  }
  aSewing.Perform();
  TopExp_Explorer aShell(aSewing.SewedShape(), TopAbs_SHELL);
  TopoDS_Shape    aSolid = BRepBuilderAPI_MakeSolid(TopoDS::Shell(aShell.Current())).Solid();
  GProp_GProps    aProps;
  BRepGProp::VolumeProperties(aSolid, aProps);
  if (aProps.Mass() < 0.)
  {
    aSolid.Reverse();
  }
  return aSolid;
}

// The edge along the prism through (theX, theZ) rounded; theFaces follow.
static TopoDS_Shape rounded(const TopoDS_Shape&       theShape,
                            const double              theX,
                            const double              theZ,
                            const double              theRadius,
                            std::vector<TopoDS_Face>& theFaces)
{
  BRepFilletAPI_MakeFillet                                      aFillet(theShape);
  NCollection_IndexedMap<TopoDS_Shape, TopTools_ShapeMapHasher> anEdges;
  TopExp::MapShapes(theShape, TopAbs_EDGE, anEdges);
  for (int i = 1; i <= anEdges.Extent(); ++i)
  {
    const TopoDS_Edge& anEdge = TopoDS::Edge(anEdges(i));
    const gp_Pnt       aP1    = BRep_Tool::Pnt(TopExp::FirstVertex(anEdge));
    const gp_Pnt       aP2    = BRep_Tool::Pnt(TopExp::LastVertex(anEdge));
    if (std::abs(aP1.X() - theX) < 1e-9 && std::abs(aP1.Z() - theZ) < 1e-9
        && std::abs(aP2.X() - theX) < 1e-9 && std::abs(aP2.Z() - theZ) < 1e-9
        && std::abs(aP1.Y() - aP2.Y()) > 1e-9)
    {
      aFillet.Add(theRadius, anEdge);
    }
  }
  aFillet.Build();
  for (TopoDS_Face& aFace : theFaces)
  {
    const NCollection_List<TopoDS_Shape>& aModified = aFillet.Modified(aFace);
    if (!aModified.IsEmpty())
    {
      aFace = TopoDS::Face(aModified.First());
    }
  }
  return aFillet.Shape();
}

// The offset as DRAW's offsetparameter 1e-7 c i [r], offsetload, offsetonface, offsetperform make
// it. theIsNotDoneRight: "not done" is an answer the row takes.
static void check(const char*                     theName,
                  const TopoDS_Shape&             theShape,
                  const std::vector<TopoDS_Face>& theFaces,
                  const double                    theOffset,
                  const std::map<int, double>&    theOwn,
                  const double                    theVolume,
                  const bool                      theIsNoInnerEdges = false,
                  const bool                      theIsNotDoneRight = false)
{
  BRepOffset_MakeOffset aMaker;
  aMaker.Initialize(theShape,
                    theOffset,
                    1e-7,
                    BRepOffset_Skin,
                    true,
                    false,
                    GeomAbs_Intersection,
                    false,
                    theIsNoInnerEdges);
  for (const auto& anOwn : theOwn)
  {
    aMaker.SetOffsetOnFace(theFaces[anOwn.first - 1], anOwn.second);
  }
  try
  {
    aMaker.MakeOffsetShape();
  }
  catch (const Standard_Failure& aFailure)
  {
    std::printf("FAIL  %s: %s\n", theName, aFailure.what());
    ++theFailures;
    return;
  }
  if (!aMaker.IsDone())
  {
    std::printf("%s  %s: not done\n", theIsNotDoneRight ? "PASS" : "FAIL", theName);
    theFailures += theIsNotDoneRight ? 0 : 1;
    return;
  }
  if (aMaker.Shape().IsNull())
  {
    std::printf("FAIL  %s: done, and no shape\n", theName);
    ++theFailures;
    return;
  }
  GProp_GProps aProps;
  BRepGProp::VolumeProperties(aMaker.Shape(), aProps);
  const bool isValid   = BRepCheck_Analyzer(aMaker.Shape()).IsValid();
  int        aNbSolids = 0;
  for (TopExp_Explorer anExp(aMaker.Shape(), TopAbs_SOLID); anExp.More(); anExp.Next())
  {
    ++aNbSolids;
  }
  const bool isRight =
    isValid && aNbSolids == 1 && std::abs(aProps.Mass() - theVolume) <= 1e-4 * theVolume;
  std::printf("%s  %s: volume %.4f, wants %.4f%s%s\n",
              isRight ? "PASS" : "FAIL",
              theName,
              aProps.Mass(),
              theVolume,
              isValid ? "" : ", invalid",
              aNbSolids == 1 ? "" : ", not one solid");
  theFailures += isRight ? 0 : 1;
}

int main()
{
  // shape_type_i_c V4: an L, the wall of its notch moved 5, beyond the end of the arm beside it
  const std::vector<double> anL{0, 0, 5, 0, 5, 3, 3, 3, 3, 5, 0, 5};
  {
    const TopoDS_Shape aShape = prism(anL, 5.);
    check("l_notch_wall_5_rest_1", aShape, facesOf(aShape), 1., {{4, 5.}}, 441.);
  }
  // shape_type_i_c P3: a thin L, the wall of its notch moved 3
  const std::vector<double> aThinL{0, 0, 2, 0, 2, 1, 1, 1, 1, 2, 0, 2};
  {
    const TopoDS_Shape aShape = prism(aThinL, 1.);
    check("thin_l_notch_wall_3_rest_1", aShape, facesOf(aShape), 1., {{4, 3.}}, 60.);
  }
  // shape_type_i_c XT2: a wall with a slanted step, the step's face moved 4.5, inner edges removed
  {
    const TopoDS_Shape aShape = prism({0, 0, 0, 10, 2, 10, 2, 2, 3, 6, 5, 6, 5, 0}, 5.);
    check("slanted_step_face_4.5_rest_1", aShape, facesOf(aShape), 1., {{4, 4.5}}, 504., true);
  }
  // shape_type_i_c_multi A3: a T on a plate, four faces moved and the rest left
  {
    const TopoDS_Shape aShape =
      prism({0, 0, 10, 0, 10, 2, 8, 2, 6, 2, 6, 5, 6, 8, 4, 8, 4, 5, 4, 2, 2, 2, 0, 2}, 10.);
    const std::vector<TopoDS_Face> aFaces = facesOf(aShape);
    check("t_on_plate_four_faces_4_3_3_4",
          aShape,
          aFaces,
          0.,
          {{3, 4.}, {6, 3.}, {8, 3.}, {11, 4.}},
          640.,
          true);
    check("t_on_plate_four_faces_10_5_6_8",
          aShape,
          aFaces,
          0.,
          {{3, 10.}, {6, 5.}, {8, 6.}, {11, 8.}},
          890.,
          true);
    check("t_on_plate_1_four_faces_4_5_5_4",
          aShape,
          aFaces,
          1.,
          {{3, 4.}, {6, 5.}, {8, 5.}, {11, 4.}},
          1392.,
          true);
  }
  // the two L's with a far edge rounded: right, or not done
  const double aCorner = (1. - M_PI / 4.) * 1.5 * 1.5;
  {
    TopoDS_Shape             aShape = prism(anL, 5.);
    std::vector<TopoDS_Face> aFaces = facesOf(aShape);
    aShape                          = rounded(aShape, 0., 0., 0.5, aFaces);
    check("l_notch_wall_5_rest_1_far_edge_rounded_or_not_done",
          aShape,
          aFaces,
          1.,
          {{4, 5.}},
          441. - aCorner * 7.,
          false,
          true);
  }
  {
    TopoDS_Shape             aShape = prism(aThinL, 1.);
    std::vector<TopoDS_Face> aFaces = facesOf(aShape);
    aShape                          = rounded(aShape, 0., 0., 0.5, aFaces);
    check("thin_l_notch_wall_3_rest_1_far_edge_rounded_or_not_done",
          aShape,
          aFaces,
          1.,
          {{4, 3.}},
          60. - aCorner * 3.,
          false,
          true);
  }
  // shape_type_i_c_multi B4 and its kind: the top in nine faces in one plane
  {
    std::vector<TopoDS_Face> aTops;
    const TopoDS_Shape       aShape = topInNine(aTops);
    check("top_in_nine_eight_by_1_middle_stays",
          aShape,
          aTops,
          0.,
          {{1, 1.}, {2, 1.}, {3, 1.}, {4, 1.}, {6, 1.}, {7, 1.}, {8, 1.}, {9, 1.}},
          596.,
          true);
    check("top_in_nine_seven_by_1_middle_and_a_corner_stay",
          aShape,
          aTops,
          0.,
          {{2, 1.}, {3, 1.}, {4, 1.}, {6, 1.}, {7, 1.}, {8, 1.}, {9, 1.}},
          580.,
          true);
    check("top_in_nine_eight_by_1_middle_by_2",
          aShape,
          aTops,
          0.,
          {{1, 1.}, {2, 1.}, {3, 1.}, {4, 1.}, {5, 2.}, {6, 1.}, {7, 1.}, {8, 1.}, {9, 1.}},
          604.,
          true);
    check("top_in_nine_eight_by_1_middle_by_0.5",
          aShape,
          aTops,
          0.,
          {{1, 1.}, {2, 1.}, {3, 1.}, {4, 1.}, {5, .5}, {6, 1.}, {7, 1.}, {8, 1.}, {9, 1.}},
          598.,
          true);
  }
  // shape_type_i_c_multi B9: the U in bands. The volumes are the tests' own, and by hand:
  // 280 and the slabs the moved faces add.
  {
    const TopoDS_Shape aShape = uSplit();
    // the band from 2 to 4: outside left, front, right by 3; inside right, back, left by 2
    const std::vector<TopoDS_Face> aBand{faceAt(aShape, gp_Pnt(0, 5, 3)),
                                         faceAt(aShape, gp_Pnt(5, 0, 3)),
                                         faceAt(aShape, gp_Pnt(10, 5, 3)),
                                         faceAt(aShape, gp_Pnt(9, 5.5, 3)),
                                         faceAt(aShape, gp_Pnt(5, 1, 3)),
                                         faceAt(aShape, gp_Pnt(1, 5.5, 3)),
                                         faceAt(aShape, gp_Pnt(9.5, 10, 3)),
                                         faceAt(aShape, gp_Pnt(0.5, 10, 3))};
    check("u_split_band_outside_3_inside_2",
          aShape,
          aBand,
          0.,
          {{1, 3.}, {2, 3.}, {3, 3.}, {4, 2.}, {5, 2.}, {6, 2.}},
          584.,
          true);
    check("u_split_band_all_eight_by_2",
          aShape,
          aBand,
          0.,
          {{1, 2.}, {2, 2.}, {3, 2.}, {4, 2.}, {5, 2.}, {6, 2.}, {7, 2.}, {8, 2.}},
          544.,
          true);
    // the front's highest band and the right's third, which meet over a height of 1
    const std::vector<TopoDS_Face> aTwo{faceAt(aShape, gp_Pnt(5, 0, 8)),
                                        faceAt(aShape, gp_Pnt(10, 5, 5.5))};
    check("u_split_two_bands_that_overlap_by_3", aShape, aTwo, 0., {{1, 3.}, {2, 3.}}, 499., true);
  }
  std::printf("---\n%d failed\n", theFailures);
  return theFailures == 0 ? 0 : 1;
}
