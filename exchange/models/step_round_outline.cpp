// The outline of a round written to STEP: which way it runs about its face.
// See ../README.md, "The outline of a round on a left-handed torus".
//
// ISO 10303-42 has the bound of a face run anticlockwise about the face's
// normal: the face lies to the left of every edge of its outline. A cylinder
// with its lower edge rounded was written with the round's outline the other
// way round, and by the standard the face was the rest of its torus; the
// kernel's own reader mends that as it reads, so the file came back right
// here and wrong in a program that goes by the standard.
//
// The cases: a cylinder of radius 6 and height 10 with its lower edge, its
// upper edge, and both rounded by 2, each as it is made and mirrored; a
// sector of a torus, and mirrored. Of the rounds' tori and the sector's, half
// are left-handed (as the fillet makes them, or by the mirror), and those were
// the ones written wrong.
//
// Each solid is written into a STEP model (no file), and the model's entities
// are judged here, not by the kernel's reader: for every face on a cylinder or
// a torus whose outline has two circles and a seam, each circle is taken the
// way the outline runs it (the edge's sense in the loop, the edge's on its
// curve, the bound's), and the face must lie to its left about the face's
// normal (the surface's, turned where the face says so). The side the face is
// on is known by its other circle. A case passes with no circle the wrong way
// round, and with the solid read back from the model's file at its volume.
//
// Build (OCCT install prefix O):
//   c++ -std=c++17 -w -I$O/include/opencascade step_round_outline.cpp -L$O/lib \
//     -Wl,-rpath,$O/lib -Wl,-rpath-link,$O/lib -lTKDESTEP -lTKXSBase -lTKFillet -lTKBool \
//     -lTKPrim -lTKTopAlgo -lTKBRep -lTKGeomBase -lTKG3d -lTKG2d -lTKMath -lTKernel \
//     -o step_round_outline
// Run: ./step_round_outline   (exit 0 when every case passes)
#include <BRepBuilderAPI_Transform.hxx>
#include <BRepFilletAPI_MakeFillet.hxx>
#include <BRepGProp.hxx>
#include <BRepPrimAPI_MakeCylinder.hxx>
#include <BRepPrimAPI_MakeTorus.hxx>
#include <BRep_Tool.hxx>
#include <GProp_GProps.hxx>
#include <STEPControl_Reader.hxx>
#include <STEPControl_Writer.hxx>
#include <StepData_StepModel.hxx>
#include <StepGeom_Axis2Placement3d.hxx>
#include <StepGeom_CartesianPoint.hxx>
#include <StepGeom_Circle.hxx>
#include <StepGeom_CylindricalSurface.hxx>
#include <StepGeom_Direction.hxx>
#include <StepGeom_SurfaceCurve.hxx>
#include <StepGeom_ToroidalSurface.hxx>
#include <StepShape_AdvancedFace.hxx>
#include <StepShape_EdgeCurve.hxx>
#include <StepShape_EdgeLoop.hxx>
#include <StepShape_FaceBound.hxx>
#include <StepShape_OrientedEdge.hxx>
#include <TopExp.hxx>
#include <TopExp_Explorer.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Edge.hxx>
#include <TopoDS_Vertex.hxx>
#include <gp_Ax2.hxx>
#include <gp_Trsf.hxx>

#include <cmath>
#include <cstdio>
#include <string>
#include <vector>

namespace
{
int failures = 0;

//! The frame of a STEP placement: its origin, its axis, and its first
//! direction made square to the axis.
gp_Ax2 frame(const occ::handle<StepGeom_Axis2Placement3d>& thePlacement)
{
  const occ::handle<StepGeom_CartesianPoint> aP = thePlacement->Location();
  gp_Dir                                     aZ(0., 0., 1.), aX(1., 0., 0.);
  if (thePlacement->HasAxis())
  {
    const occ::handle<StepGeom_Direction> aD = thePlacement->Axis();
    aZ =
      gp_Dir(aD->DirectionRatiosValue(1), aD->DirectionRatiosValue(2), aD->DirectionRatiosValue(3));
  }
  if (thePlacement->HasRefDirection())
  {
    const occ::handle<StepGeom_Direction> aD = thePlacement->RefDirection();
    aX =
      gp_Dir(aD->DirectionRatiosValue(1), aD->DirectionRatiosValue(2), aD->DirectionRatiosValue(3));
  }
  return gp_Ax2(gp_Pnt(aP->CoordinatesValue(1), aP->CoordinatesValue(2), aP->CoordinatesValue(3)),
                aZ,
                aX);
}

//! A circle of an outline, as the outline runs it.
struct Turn
{
  gp_Pnt myPoint;     //!< the circle's point at its parameter 0
  gp_Vec myDirection; //!< the way the outline passes it
};

//! The circles of the model's outlines that run the wrong way round, of the
//! faces on a cylinder or a torus whose outline has two circles and a seam;
//! theNbJudged counts the outlines judged.
int wrongCircles(const occ::handle<StepData_StepModel>& theModel, int& theNbJudged)
{
  int aNbWrong = 0;
  theNbJudged  = 0;
  for (int i = 1; i <= theModel->NbEntities(); ++i)
  {
    const occ::handle<StepShape_AdvancedFace> aFace =
      occ::down_cast<StepShape_AdvancedFace>(theModel->Value(i));
    if (aFace.IsNull())
    {
      continue;
    }
    const occ::handle<StepGeom_CylindricalSurface> aCylinder =
      occ::down_cast<StepGeom_CylindricalSurface>(aFace->FaceGeometry());
    const occ::handle<StepGeom_ToroidalSurface> aTorus =
      occ::down_cast<StepGeom_ToroidalSurface>(aFace->FaceGeometry());
    if (aCylinder.IsNull() && aTorus.IsNull())
    {
      continue;
    }
    const gp_Ax2 aSurface = frame(aCylinder.IsNull() ? aTorus->Position() : aCylinder->Position());
    for (int j = 1; j <= aFace->NbBounds(); ++j)
    {
      const occ::handle<StepShape_FaceBound> aBound = aFace->BoundsValue(j);
      const occ::handle<StepShape_EdgeLoop>  aLoop =
        occ::down_cast<StepShape_EdgeLoop>(aBound->Bound());
      if (aLoop.IsNull())
      {
        continue;
      }
      std::vector<Turn> aTurns;
      bool              hasSeam = false;
      for (int k = 1; k <= aLoop->NbEdgeList(); ++k)
      {
        const occ::handle<StepShape_OrientedEdge> anOriented = aLoop->EdgeListValue(k);
        const occ::handle<StepShape_EdgeCurve>    anEdge =
          occ::down_cast<StepShape_EdgeCurve>(anOriented->EdgeElement());
        if (anEdge.IsNull())
        {
          continue;
        }
        for (int m = k + 1; m <= aLoop->NbEdgeList(); ++m)
        {
          hasSeam = hasSeam || aLoop->EdgeListValue(m)->EdgeElement() == anOriented->EdgeElement();
        }
        occ::handle<StepGeom_Curve>              aCurve = anEdge->EdgeGeometry();
        const occ::handle<StepGeom_SurfaceCurve> anOnSurface =
          occ::down_cast<StepGeom_SurfaceCurve>(aCurve);
        if (!anOnSurface.IsNull())
        {
          aCurve = anOnSurface->Curve3d();
        }
        const occ::handle<StepGeom_Circle> aCircle = occ::down_cast<StepGeom_Circle>(aCurve);
        if (aCircle.IsNull() || anEdge->EdgeStart() != anEdge->EdgeEnd())
        {
          continue;
        }
        const gp_Ax2 aC =
          frame(occ::down_cast<StepGeom_Axis2Placement3d>(aCircle->Position().Value()));
        const bool isAlong =
          (anOriented->Orientation() == anEdge->SameSense()) == aBound->Orientation();
        Turn aTurn;
        aTurn.myPoint     = aC.Location().Translated(gp_Vec(aC.XDirection()) * aCircle->Radius());
        aTurn.myDirection = gp_Vec(aC.YDirection()) * (isAlong ? 1. : -1.);
        aTurns.push_back(aTurn);
      }
      if (aTurns.size() != 2 || !hasSeam)
      {
        continue;
      }
      ++theNbJudged;
      for (int k = 0; k < 2; ++k)
      {
        // the surface's normal at the circle's point
        const gp_Pnt& aP = aTurns[k].myPoint;
        const gp_Vec  aFromAxis(aSurface.Location(), aP);
        gp_Vec        aRadial =
          aFromAxis - gp_Vec(aSurface.Direction()) * aFromAxis.Dot(gp_Vec(aSurface.Direction()));
        aRadial.Normalize();
        gp_Vec aNormal = aRadial;
        if (!aTorus.IsNull())
        {
          const gp_Pnt aTube = aSurface.Location().Translated(aRadial * aTorus->MajorRadius());
          aNormal            = gp_Vec(aTube, aP);
          aNormal.Normalize();
        }
        if (!aFace->SameSense())
        {
          aNormal.Reverse();
        }
        const gp_Vec aLeft = aNormal.Crossed(aTurns[k].myDirection);
        if (aLeft.Dot(gp_Vec(aP, aTurns[1 - k].myPoint)) <= 0.)
        {
          ++aNbWrong;
        }
      }
    }
  }
  return aNbWrong;
}

double volume(const TopoDS_Shape& theShape)
{
  GProp_GProps aProps;
  BRepGProp::VolumeProperties(theShape, aProps);
  return aProps.Mass();
}

TopoDS_Shape mirrored(const TopoDS_Shape& theShape)
{
  gp_Trsf aMirror;
  aMirror.SetMirror(gp_Ax2(gp::Origin(), gp::DZ()));
  return BRepBuilderAPI_Transform(theShape, aMirror, true).Shape();
}

//! The cylinder of radius 6 and height 10, its circles at the bottom and at
//! the top rounded by 2 as asked.
TopoDS_Shape rounded(const bool theIsBottom, const bool theIsTop)
{
  const TopoDS_Shape       aCylinder = BRepPrimAPI_MakeCylinder(6., 10.).Shape();
  BRepFilletAPI_MakeFillet aFillet(aCylinder);
  NCollection_IndexedMap<TopoDS_Shape, TopTools_ShapeMapHasher> anEdges;
  TopExp::MapShapes(aCylinder, TopAbs_EDGE, anEdges);
  for (int i = 1; i <= anEdges.Extent(); ++i)
  {
    const TopoDS_Edge& anEdge = TopoDS::Edge(anEdges(i));
    TopoDS_Vertex      aV1, aV2;
    TopExp::Vertices(anEdge, aV1, aV2);
    if (BRep_Tool::Degenerated(anEdge) || !aV1.IsSame(aV2))
    {
      continue; // the seam
    }
    const bool isTop = BRep_Tool::Pnt(aV1).Z() > 5.;
    if (isTop ? theIsTop : theIsBottom)
    {
      aFillet.Add(2., anEdge);
    }
  }
  return aFillet.Shape();
}

//! Writes the solid into a STEP model: no circle of its outlines may run the
//! wrong way round, at least theNbOutlines of them judged; and the model's
//! file read back gives the solid's volume.
void check(const char* theName, const TopoDS_Shape& theSolid, const int theNbOutlines)
{
  std::string aText;
  bool        isRight = false;
  try
  {
    STEPControl_Writer aWriter;
    if (aWriter.Transfer(theSolid, STEPControl_AsIs) != IFSelect_RetDone)
    {
      aText = "not transferred";
    }
    else
    {
      int               aNbJudged = 0;
      const int         aNbWrong  = wrongCircles(aWriter.Model(), aNbJudged);
      const std::string aFile     = std::string("step_round_outline_") + theName + ".step";
      aWriter.Write(aFile.c_str());
      STEPControl_Reader aReader;
      double             aBack = 0.;
      if (aReader.ReadFile(aFile.c_str()) == IFSelect_RetDone && aReader.TransferRoots() > 0)
      {
        aBack = volume(aReader.OneShape());
      }
      std::remove(aFile.c_str());
      const double aVolume = volume(theSolid);
      isRight =
        aNbWrong == 0 && aNbJudged >= theNbOutlines && std::abs(aBack - aVolume) <= 1.e-6 * aVolume;
      char aBuf[200];
      std::snprintf(
        aBuf,
        sizeof(aBuf),
        "outlines judged %d, circles the wrong way round %d, volume %.4f, read back %.4f",
        aNbJudged,
        aNbWrong,
        aVolume,
        aBack);
      aText = aBuf;
    }
  }
  catch (Standard_Failure const& theFailure)
  {
    aText = std::string("exception ") + theFailure.what();
  }
  std::printf("%-40s %s  %s\n", theName, isRight ? "PASS" : "FAIL", aText.c_str());
  if (!isRight)
  {
    ++failures;
  }
}
} // namespace

int main()
{
  // the outlines judged: the cylinder's and one of each round
  check("cylinder_rounded_bottom", rounded(true, false), 2);
  check("cylinder_rounded_top", rounded(false, true), 2);
  check("cylinder_rounded_both", rounded(true, true), 3);
  check("cylinder_rounded_bottom_mirrored", mirrored(rounded(true, false)), 2);
  check("cylinder_rounded_top_mirrored", mirrored(rounded(false, true)), 2);
  check("cylinder_rounded_both_mirrored", mirrored(rounded(true, true)), 3);
  // a sector of a torus: the tube's seam, and the two circles of the tube
  const TopoDS_Shape aSector =
    BRepPrimAPI_MakeTorus(gp_Ax2(gp_Pnt(10., 10., 5.), gp::DZ()), 5., 2., 1.9).Shape();
  check("torus_sector", aSector, 1);
  check("torus_sector_mirrored", mirrored(aSector), 1);
  return failures == 0 ? 0 : 1;
}
