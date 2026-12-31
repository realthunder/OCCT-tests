// A ball and a ring through IGES: faces which are the whole of their surface.
// See ../README.md, "A ball through IGES".
//
// A whole ball has one face, and its outline is the seam, up and down again:
// it bounds nothing. IGES has a form for a face which is all of its surface (a
// trimmed surface, type 144, with N1 = 0); a face written with the seam for its
// outline came back empty, called valid, without an error.
//
// Each solid is written and read back, as trimmed surfaces (the writer's
// default) and as a solid of IGES 5.3 (write.iges.brep.mode 1), each with the
// curves on the surface and without ("3D", write.surfacecurve.mode 0, as
// FreeCAD writes), and compared:
// the area, the number of faces, and the volume from the faces as they are
// turned (IGES by trimmed surfaces has no solid, so the faces are summed; a
// face turned inside out would show), each to 1e-6 (1e-5 for splines), and
// BRepCheck.
//
// Build (OCCT install prefix O):
//   c++ -std=c++17 -w -I$O/include/opencascade iges_whole_faces.cpp -L$O/lib \
//     -Wl,-rpath,$O/lib -Wl,-rpath-link,$O/lib -lTKDEIGES -lTKXSBase -lTKBool -lTKBO -lTKPrim \
//     -lTKShHealing -lTKTopAlgo -lTKBRep -lTKGeomBase -lTKG3d -lTKG2d -lTKMath -lTKernel \
//     -o iges_whole_faces
// Run: ./iges_whole_faces [folder to keep the files in]   (exit 0 when every case passes)
#include <BRepAlgoAPI_Cut.hxx>
#include <BRepBuilderAPI_MakeEdge.hxx>
#include <BRepBuilderAPI_MakeFace.hxx>
#include <BRepBuilderAPI_MakeVertex.hxx>
#include <BRepBuilderAPI_MakeWire.hxx>
#include <BRepBuilderAPI_NurbsConvert.hxx>
#include <BRepBuilderAPI_Transform.hxx>
#include <BRepCheck_Analyzer.hxx>
#include <BRepGProp.hxx>
#include <BRepPrimAPI_MakeBox.hxx>
#include <BRepPrimAPI_MakeCone.hxx>
#include <BRepPrimAPI_MakeCylinder.hxx>
#include <BRepPrimAPI_MakeRevol.hxx>
#include <BRepPrimAPI_MakeSphere.hxx>
#include <BRepPrimAPI_MakeTorus.hxx>
#include <BRep_Builder.hxx>
#include <GC_MakeArcOfCircle.hxx>
#include <GProp_GProps.hxx>
#include <Geom_TrimmedCurve.hxx>
#include <IGESControl_Controller.hxx>
#include <IGESControl_Reader.hxx>
#include <IGESControl_Writer.hxx>
#include <Interface_Static.hxx>
#include <TopExp_Explorer.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Compound.hxx>
#include <TopoDS_Edge.hxx>
#include <TopoDS_Shape.hxx>
#include <TopoDS_Vertex.hxx>
#include <TopoDS_Wire.hxx>
#include <gp_Ax1.hxx>
#include <gp_Ax2.hxx>
#include <gp_Pln.hxx>
#include <gp_Trsf.hxx>

#include <cmath>
#include <cstdio>
#include <fstream>
#include <string>

namespace
{
int         failures = 0;
std::string folder   = ".";
bool        isKept   = false;

double volume(const TopoDS_Shape& theShape)
{
  double aSum = 0;
  for (TopExp_Explorer anExp(theShape, TopAbs_FACE); anExp.More(); anExp.Next())
  {
    GProp_GProps aProps;
    BRepGProp::VolumeProperties(anExp.Current(), aProps, 1e-9);
    aSum += aProps.Mass();
  }
  return aSum;
}

double area(const TopoDS_Shape& theShape)
{
  GProp_GProps aProps;
  BRepGProp::SurfaceProperties(theShape, aProps, 1e-9);
  return aProps.Mass();
}

int faces(const TopoDS_Shape& theShape)
{
  int aNb = 0;
  for (TopExp_Explorer anExp(theShape, TopAbs_FACE); anExp.More(); anExp.Next())
  {
    ++aNb;
  }
  return aNb;
}

void check(const char* theName, const TopoDS_Shape& theShape, double theTol = 1e-6)
{
  static const char* const THE_MODES[4] = {"trimmed", "trimmed, 3D", "solid", "solid, 3D"};
  for (int aCase = 0; aCase < 4; ++aCase)
  {
    const int aMode = aCase / 2;
    Interface_Static::SetIVal("write.surfacecurve.mode", aCase % 2 == 0);
    std::string aName = folder + "/" + theName + "-" + char('0' + aCase) + ".igs";
    for (char& aChar : aName)
    {
      aChar = aChar == ' ' ? '_' : aChar;
    }
    IGESControl_Writer aWriter("MM", aMode);
    aWriter.AddShape(theShape);
    aWriter.ComputeModel();
    aWriter.Write(aName.c_str());
    IGESControl_Reader aReader;
    aReader.ReadFile(aName.c_str());
    aReader.TransferRoots();
    const TopoDS_Shape aBack = aReader.OneShape();
    if (!isKept)
    {
      std::remove(aName.c_str());
    }
    const double aV = volume(theShape), anA = area(theShape);
    const double aV1     = aBack.IsNull() ? 0 : volume(aBack);
    const double anA1    = aBack.IsNull() ? 0 : area(aBack);
    const int    aNb     = aBack.IsNull() ? 0 : faces(aBack);
    const bool   isValid = !aBack.IsNull() && BRepCheck_Analyzer(aBack).IsValid();
    const bool   isRight = isValid && aNb == faces(theShape) && std::abs(aV1 - aV) <= theTol * std::abs(aV)
                         && std::abs(anA1 - anA) <= theTol * anA;
    failures += !isRight;
    std::printf("%s  %-28s %-11s V %.5f read %.5f, A %.5f read %.5f, faces %d read %d, %s\n",
                isRight ? "ok  " : "FAIL",
                theName,
                THE_MODES[aCase],
                aV,
                aV1,
                anA,
                anA1,
                faces(theShape),
                aNb,
                isValid ? "valid" : "not valid");
  }
}

//! The arc from (0, 0, 4) by (theR, 0, 0) to (0, 0, -4), turned about its chord.
TopoDS_Shape arcAboutChord(double theR)
{
  const gp_Pnt            aTop(0, 0, 4), aBottom(0, 0, -4);
  BRepBuilderAPI_MakeWire aWire(
    BRepBuilderAPI_MakeEdge(GC_MakeArcOfCircle(aTop, gp_Pnt(theR, 0, 0), aBottom).Value()),
    BRepBuilderAPI_MakeEdge(aBottom, aTop));
  return BRepPrimAPI_MakeRevol(BRepBuilderAPI_MakeFace(aWire.Wire(), true).Face(),
                               gp_Ax1(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)));
}
//! The first face of a solid, by itself.
TopoDS_Shape skin(const TopoDS_Shape& theSolid)
{
  return TopExp_Explorer(theSolid, TopAbs_FACE).Current();
}

//! A square of 10 with a slit of 4 from the middle of a side: the outline runs in along it and
//! back out.
TopoDS_Shape slit()
{
  const gp_Pnt aP[6] = {gp_Pnt(0, 0, 0), gp_Pnt(5, 0, 0), gp_Pnt(10, 0, 0), gp_Pnt(10, 10, 0),
                                   gp_Pnt(0, 10, 0), gp_Pnt(5, 4, 0)};
  TopoDS_Vertex aV[6];
  for (int i = 0; i < 6; ++i)
  {
    aV[i] = BRepBuilderAPI_MakeVertex(aP[i]);
  }
  const TopoDS_Edge aSlit = BRepBuilderAPI_MakeEdge(aV[1], aV[5]);
  TopoDS_Wire       aWire;
  BRep_Builder      aBuilder;
  aBuilder.MakeWire(aWire);
  aBuilder.Add(aWire, BRepBuilderAPI_MakeEdge(aV[0], aV[1]).Edge());
  aBuilder.Add(aWire, aSlit);
  aBuilder.Add(aWire, aSlit.Reversed());
  aBuilder.Add(aWire, BRepBuilderAPI_MakeEdge(aV[1], aV[2]).Edge());
  aBuilder.Add(aWire, BRepBuilderAPI_MakeEdge(aV[2], aV[3]).Edge());
  aBuilder.Add(aWire, BRepBuilderAPI_MakeEdge(aV[3], aV[4]).Edge());
  aBuilder.Add(aWire, BRepBuilderAPI_MakeEdge(aV[4], aV[0]).Edge());
  aWire.Closed(true);
  return BRepBuilderAPI_MakeFace(gp_Pln(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)), aWire).Face();
}
} // namespace

int main(int theArgc, char** theArgv)
{
  IGESControl_Controller::Init();
  if (theArgc > 1)
  {
    folder = theArgv[1];
    isKept = true;
  }
  const TopoDS_Shape aBall = BRepPrimAPI_MakeSphere(5).Shape();
  const TopoDS_Shape aRing = BRepPrimAPI_MakeTorus(8, 3).Shape();
  const TopoDS_Shape aBox  = BRepPrimAPI_MakeBox(gp_Pnt(-10, -10, -10), 20, 20, 20).Shape();
  check("ball", aBall);
  check("ring", aRing);
  check("lemon", arcAboutChord(2));
  check("apple", arcAboutChord(8));
  gp_Trsf aTurn, aMove, aMirror;
  aTurn.SetRotation(gp_Ax1(gp_Pnt(1, 2, 3), gp_Dir(1, 1, 0.3)), 0.7);
  aMove.SetTranslation(gp_Vec(30, 0, 0));
  aMirror.SetMirror(gp_Ax2(gp_Pnt(20, 0, 0), gp_Dir(1, 0, 0)));
  check("ball turned", BRepBuilderAPI_Transform(aBall, aTurn).Shape());
  check("ring mirrored", BRepBuilderAPI_Transform(aRing, aMirror, true).Shape());
  TopoDS_Compound aPair;
  BRep_Builder().MakeCompound(aPair);
  BRep_Builder().Add(aPair, aBall);
  BRep_Builder().Add(aPair, aBall.Moved(TopLoc_Location(aMove)));
  check("two balls", aPair);
  check("block with a ball hollow", BRepAlgoAPI_Cut(aBox, aBall).Shape());
  check("ball with a ball hollow", BRepAlgoAPI_Cut(aBall, BRepPrimAPI_MakeSphere(3).Shape()).Shape());
  check("block with a ring hollow",
        BRepAlgoAPI_Cut(aBox, BRepPrimAPI_MakeTorus(6, 2).Shape()).Shape());
  check("ball as splines", BRepBuilderAPI_NurbsConvert(aBall).Shape(), 1e-5);
  check("ring as splines", BRepBuilderAPI_NurbsConvert(aRing).Shape(), 1e-5);
  // a face with an outline of its own beside the seam
  check("ball with a hole",
        BRepAlgoAPI_Cut(aBall,
                        BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(1, 0, -10), gp_Dir(0, 0, 1)), 1, 20).Shape())
          .Shape());
  check("ring with a hole",
        BRepAlgoAPI_Cut(aRing,
                        BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(-8, 0, 0), gp_Dir(0, 0, 1)), 1, 20).Shape())
          .Shape());
  check("ball with a pit off its seam",
        BRepAlgoAPI_Cut(aBall, BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(-3, 0, 0), gp_Dir(-1, 0, 0)), 1, 9).Shape())
          .Shape());
  // faces which are not the whole of their surface, and must not become it
  check("cylinder, the skin alone", skin(BRepPrimAPI_MakeCylinder(5, 10).Shape()));
  check("cone, the skin alone", skin(BRepPrimAPI_MakeCone(5, 2, 8).Shape()));
  check("cone to its tip, the skin alone", skin(BRepPrimAPI_MakeCone(5, 0, 8).Shape()));
  check("half a ball, the skin alone", skin(BRepPrimAPI_MakeSphere(gp_Pnt(0, 0, 0), 5, 0, M_PI / 2).Shape()));
  check("a zone of a ball, the skin alone", skin(BRepPrimAPI_MakeSphere(gp_Pnt(0, 0, 0), 5, -0.5, 0.7).Shape()));
  check("a quarter of a ring's tube", skin(BRepPrimAPI_MakeTorus(8, 3, 0, M_PI / 2).Shape()));
  check("plane with a slit", slit());
  check("half a ball",
        BRepAlgoAPI_Cut(aBall, BRepPrimAPI_MakeBox(gp_Pnt(-10, -10, 0), 20, 20, 20).Shape()).Shape());
  check("cylinder", BRepPrimAPI_MakeCylinder(5, 10).Shape());
  check("cone", BRepPrimAPI_MakeCone(5, 0, 8).Shape());
  std::printf("%d failed\n", failures);
  return failures != 0;
}
