// Domes, lemons and apples through STEP: conics turned about an axis they meet.
// See ../README.md, "A turned conic that meets its axis".
//
// STEP gives a turned surface by its whole meridian: a dome whose profile is a
// quarter of an ellipse has the whole ellipse in its file. Turned about its
// short axis the ellipse meets the axis inside its range, and a reader has to
// find the pole there. An arc turned about its chord (a lemon, an apple) gives
// a face with no outline but its seam and its poles, which stands in the file
// for the whole of its surface; and an offset of a turned whole ellipse covers
// itself twice.
//
// Each solid is written, read back and compared: the volume and the area to
// 1e-6 of themselves, valid by BRepCheck, and the largest tolerance not grown
// past 2e-5 of the size -- a solid may come back valid with a seam as thick as
// itself.
//
// Build (OCCT install prefix O):
//   c++ -std=c++17 -w -I$O/include/opencascade step_turned_conics.cpp -L$O/lib \
//     -Wl,-rpath,$O/lib -Wl,-rpath-link,$O/lib -lTKDESTEP -lTKXSBase -lTKOffset -lTKBool \
//     -lTKBO -lTKPrim -lTKShHealing -lTKTopAlgo -lTKBRep -lTKGeomBase -lTKG3d -lTKG2d \
//     -lTKMath -lTKernel -o step_turned_conics
// Run: ./step_turned_conics [folder to keep the files in]   (exit 0 when every case passes)
#include <BRepAlgoAPI_Cut.hxx>
#include <BRepBndLib.hxx>
#include <BRepBuilderAPI_MakeEdge.hxx>
#include <BRepBuilderAPI_MakeFace.hxx>
#include <BRepBuilderAPI_MakeSolid.hxx>
#include <BRepBuilderAPI_MakeWire.hxx>
#include <BRepCheck_Analyzer.hxx>
#include <BRepGProp.hxx>
#include <BRepOffsetAPI_MakeThickSolid.hxx>
#include <BRepOffset_MakeOffset.hxx>
#include <BRepPrimAPI_MakeBox.hxx>
#include <BRepPrimAPI_MakeCylinder.hxx>
#include <BRepPrimAPI_MakeRevol.hxx>
#include <BRepPrimAPI_MakeSphere.hxx>
#include <BRepPrimAPI_MakeTorus.hxx>
#include <BRep_Tool.hxx>
#include <Bnd_Box.hxx>
#include <GC_MakeArcOfCircle.hxx>
#include <GProp_GProps.hxx>
#include <Geom_Hyperbola.hxx>
#include <Geom_Parabola.hxx>
#include <Geom_Plane.hxx>
#include <Geom_TrimmedCurve.hxx>
#include <NCollection_List.hxx>
#include <Interface_Static.hxx>
#include <STEPControl_Controller.hxx>
#include <STEPControl_Reader.hxx>
#include <STEPControl_Writer.hxx>
#include <ShapeAnalysis_ShapeTolerance.hxx>
#include <TopExp_Explorer.hxx>
#include <TopLoc_Location.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Shape.hxx>
#include <TopoDS_Shell.hxx>
#include <gp_Ax2.hxx>
#include <gp_Elips.hxx>
#include <gp_Trsf.hxx>

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <sstream>
#include <string>
#include <vector>

namespace
{
int         failures = 0;
std::string folder;

TopoDS_Edge line(const gp_Pnt& theP, const gp_Pnt& theQ)
{
  return BRepBuilderAPI_MakeEdge(theP, theQ);
}

//! A quarter of the ellipse about the origin with half axes theA along X and
//! theC along Z, above or below. The ellipse runs from the rim up to the pole
//! above, or the other way round: the same solid, another range of the meridian.
TopoDS_Edge quarter(double theA, double theC, bool isBelow = false, bool isDown = false)
{
  const gp_Dir   aX = theA >= theC ? gp_Dir(1, 0, 0) : gp_Dir(0, 0, 1);
  const gp_Ax2   anAxes(gp_Pnt(0, 0, 0), gp_Dir(0, isDown ? 1 : -1, 0), aX);
  const gp_Elips anEllipse(anAxes, std::max(theA, theC), std::min(theA, theC));
  const double   aSpan = M_PI / 2;
  for (int i = 0; i < 4; ++i)
  {
    const TopoDS_Edge anEdge = BRepBuilderAPI_MakeEdge(anEllipse, i * aSpan, (i + 1) * aSpan);
    GProp_GProps      aProps;
    BRepGProp::LinearProperties(anEdge, aProps);
    const gp_Pnt aC = aProps.CentreOfMass();
    if (aC.X() > 0 && (aC.Z() > 0) != isBelow)
    {
      return anEdge;
    }
  }
  return TopoDS_Edge();
}

//! The face within the edges, turned about Z.
TopoDS_Shape turned(const std::vector<TopoDS_Edge>& theEdges, double theAngle = 2 * M_PI)
{
  BRepBuilderAPI_MakeWire aWire;
  for (const TopoDS_Edge& anEdge : theEdges)
  {
    aWire.Add(anEdge);
  }
  return BRepPrimAPI_MakeRevol(BRepBuilderAPI_MakeFace(aWire.Wire(), true).Face(),
                               gp_Ax1(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)),
                               theAngle);
}

TopoDS_Shape dome(double theA, double theC, double theAngle = 2 * M_PI, bool isDown = false)
{
  return turned({quarter(theA, theC, false, isDown),
                 line(gp_Pnt(0, 0, theC), gp_Pnt(0, 0, 0)),
                 line(gp_Pnt(0, 0, 0), gp_Pnt(theA, 0, 0))},
                theAngle);
}

TopoDS_Shape spheroid(double theA, double theC)
{
  return turned({quarter(theA, theC),
                 quarter(theA, theC, true),
                 line(gp_Pnt(0, 0, theC), gp_Pnt(0, 0, -theC))});
}

//! The arc from (0, 0, 4) by (theR, 0, 0) to (0, 0, -4), turned about its chord.
TopoDS_Shape arcAboutChord(double theR)
{
  const gp_Pnt aTop(0, 0, 4), aBottom(0, 0, -4);
  return turned({BRepBuilderAPI_MakeEdge(GC_MakeArcOfCircle(aTop, gp_Pnt(theR, 0, 0), aBottom).Value()),
                 line(aTop, aBottom)});
}

//! A dish: a parabola or a hyperbola from its vertex to the parameter theLast, turned about its
//! own axis, and closed with a flat.
TopoDS_Shape dish(const occ::handle<Geom_Curve>& theConic, double theLast)
{
  const gp_Pnt aVertex = theConic->Value(0), aRim = theConic->Value(theLast), aMid(0, 0, aRim.Z());
  return turned({BRepBuilderAPI_MakeEdge(theConic, std::min(0., theLast), std::max(0., theLast)),
                 line(aVertex, aMid),
                 line(aMid, aRim)});
}

TopoDS_Shape moved(const TopoDS_Shape& theShape, double theOffset)
{
  BRepOffset_MakeOffset anOffset(theShape, theOffset, 1e-6);
  if (!anOffset.IsDone())
  {
    return TopoDS_Shape();
  }
  const TopoDS_Shape& aShape = anOffset.Shape();
  if (aShape.ShapeType() == TopAbs_SHELL)
  {
    return BRepBuilderAPI_MakeSolid(TopoDS::Shell(aShape)).Solid();
  }
  return aShape;
}

//! The dome, its flat taken away, with a wall inward.
TopoDS_Shape bowl(const TopoDS_Shape& theDome, double theWall)
{
  NCollection_List<TopoDS_Shape> aFlat;
  for (TopExp_Explorer anExp(theDome, TopAbs_FACE); anExp.More(); anExp.Next())
  {
    if (BRep_Tool::Surface(TopoDS::Face(anExp.Current()))->IsKind(STANDARD_TYPE(Geom_Plane)))
    {
      aFlat.Append(anExp.Current());
    }
  }
  BRepOffsetAPI_MakeThickSolid aMaker;
  aMaker.MakeThickSolidByJoin(theDome, aFlat, -theWall, 1e-6);
  return aMaker.IsDone() ? aMaker.Shape() : TopoDS_Shape();
}

double volume(const TopoDS_Shape& theShape)
{
  GProp_GProps aProps;
  BRepGProp::VolumeProperties(theShape, aProps, 1e-9);
  return std::abs(aProps.Mass());
}

double area(const TopoDS_Shape& theShape)
{
  GProp_GProps aProps;
  BRepGProp::SurfaceProperties(theShape, aProps, 1e-9);
  return aProps.Mass();
}

double tolerance(const TopoDS_Shape& theShape)
{
  return ShapeAnalysis_ShapeTolerance().Tolerance(theShape, 1);
}

//! theVolume: what the solid holds by its formula, 0 where none is given.
//! isOpen: known to fail, told and not counted.
//! theWithCurves: the curves on the surfaces are written too.
void checkOne(const char*         theName,
              const TopoDS_Shape& theShape,
              double              theVolume,
              bool                isOpen,
              bool                theWithCurves)
{
  if (theShape.IsNull() || !BRepCheck_Analyzer(theShape).IsValid())
  {
    ++failures;
    std::printf("FAIL  %-34s not made\n", theName);
    return;
  }
  const double aV = volume(theShape), anA = area(theShape);
  if (theVolume != 0 && std::abs(aV - theVolume) > 1e-6 * theVolume)
  {
    ++failures;
    std::printf("FAIL  %-34s made with %.5f for %.5f\n", theName, aV, theVolume);
    return;
  }
  Bnd_Box aBox;
  BRepBndLib::Add(theShape, aBox);
  Interface_Static::SetIVal("write.surfacecurve.mode", theWithCurves);
  std::stringstream  aFile;
  STEPControl_Writer aWriter;
  aWriter.Transfer(theShape, STEPControl_AsIs);
  aWriter.WriteStream(aFile);
  if (!folder.empty())
  {
    std::string aName = folder + "/" + theName + (theWithCurves ? "-c" : "") + ".step";
    std::replace(aName.begin(), aName.end(), ' ', '_');
    aWriter.Write(aName.c_str());
  }
  STEPControl_Reader aReader;
  aReader.ReadStream("case.step", aFile);
  aReader.TransferRoots();
  const TopoDS_Shape aBack = aReader.OneShape();
  if (aBack.IsNull())
  {
    ++failures;
    std::printf("FAIL  %-34s nothing read back\n", theName);
    return;
  }
  const double aV1 = volume(aBack), anA1 = area(aBack), aT = tolerance(aBack);
  const bool   isValid = BRepCheck_Analyzer(aBack).IsValid();
  const bool   isRight = isValid && std::abs(aV1 - aV) <= 1e-6 * aV
                       && std::abs(anA1 - anA) <= 1e-6 * anA
                       && aT <= std::max(5 * tolerance(theShape), 2e-5 * std::sqrt(aBox.SquareExtent()));
  failures += !isRight && !isOpen;
  std::printf("%s  %-34s %s V %.5f read %.5f, A %.5f read %.5f, tolerance %.1e, %s\n",
              isRight ? "ok  " : (isOpen ? "open" : "FAIL"),
              theName,
              theWithCurves ? "3D+2D" : "3D   ",
              aV,
              aV1,
              anA,
              anA1,
              aT,
              isValid ? "valid" : "not valid");
}
void check(const char* theName, const TopoDS_Shape& theShape, double theVolume, bool isOpen = false)
{
  checkOne(theName, theShape, theVolume, isOpen, false);
  checkOne(theName, theShape, theVolume, isOpen, true);
}
} // namespace

int main(int theArgc, char** theArgv)
{
  STEPControl_Controller::Init();
  if (theArgc > 1)
  {
    folder = theArgv[1];
  }
  const TopoDS_Shape aDome = dome(6, 3);
  // the pole is inside the ellipse's range
  check("flat dome", aDome, 2. / 3 * M_PI * 36 * 3);
  check("flat dome, the ellipse run down",
        dome(6, 3, 2 * M_PI, true),
        2. / 3 * M_PI * 36 * 3);
  check("hemispheroid", dome(10, 5), 2. / 3 * M_PI * 100 * 5);
  check("large flat dome", dome(2000, 1000), 2. / 3 * M_PI * 4e6 * 1000);
  check("quarter of a flat dome", dome(6, 3, M_PI / 2), 2. / 3 * M_PI * 36 * 3 / 4);
  check("hollow flat dome", BRepAlgoAPI_Cut(aDome, dome(5.5, 2.5)).Shape(), 2. / 3 * M_PI * (108 - 75.625));
  check("flat dome, a hole beside the pole",
        BRepAlgoAPI_Cut(aDome, BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(3, 0, -1), gp_Dir(0, 0, 1)), 1, 9).Shape()).Shape(),
        0);
  check("flat dome, cut through the pole",
        BRepAlgoAPI_Cut(aDome, BRepPrimAPI_MakeBox(gp_Pnt(0, -10, -1), 20, 20, 20).Shape()).Shape(),
        2. / 3 * M_PI * 108 / 2);
  // both poles
  check("flat spheroid", spheroid(6, 3), 4. / 3 * M_PI * 108);
  // a face with no outline but its seam and its poles
  check("lemon", arcAboutChord(2), 0);
  check("apple", arcAboutChord(8), 0);
  check("half a lemon",
        BRepAlgoAPI_Cut(arcAboutChord(2), BRepPrimAPI_MakeBox(gp_Pnt(-10, -10, 0), 20, 20, 20).Shape()).Shape(),
        0);
  // an offset of the turned whole ellipse
  check("flat spheroid moved out by 1", moved(spheroid(6, 3), 1), 0);
  check("flat spheroid moved in by 1", moved(spheroid(6, 3), -1), 0);
  check("slender spheroid moved out by 1", moved(spheroid(3, 6), 1), 0);
  check("slender spheroid moved in by 0.9", moved(spheroid(3, 6), -0.9), 0);
  check("flat dome moved out by 1", moved(aDome, 1), 0);
  check("flat dome moved in by 0.5", moved(aDome, -0.5), 0);
  // placed, as a part of an assembly is: the solid's faces keep their surfaces
  gp_Trsf aPlace, aMirror;
  aPlace.SetRotation(gp_Ax1(gp_Pnt(1, 2, 3), gp_Dir(1, 1, 0.3)), 0.7);
  aPlace.SetTranslationPart(gp_Vec(100, -50, 20));
  aMirror.SetMirror(gp_Ax2(gp_Pnt(20, 0, 0), gp_Dir(1, 0.2, 0)));
  const TopLoc_Location aLoc(aPlace), aMirrorLoc(aMirror);
  check("flat dome placed", aDome.Moved(aLoc), 2. / 3 * M_PI * 108);
  check("flat dome mirrored by its place", aDome.Moved(aMirrorLoc, false), 2. / 3 * M_PI * 108);
  check("lemon placed", arcAboutChord(2).Moved(aLoc), 0);
  check("lemon mirrored by its place", arcAboutChord(2).Moved(aMirrorLoc, false), 0);
  check("moved flat dome placed", moved(aDome, 1).Moved(aLoc), 0);
  check("moved flat dome mirrored by place", moved(aDome, 1).Moved(aMirrorLoc, false), 0);
  // endless meridians which meet the axis
  const gp_Ax2 aUp(gp_Pnt(0, 0, 0), gp_Dir(0, -1, 0), gp_Dir(0, 0, 1));
  const occ::handle<Geom_Curve> aParabola = new Geom_Parabola(aUp, 2);
  check("parabolic dish", dish(aParabola, 6), 81 * M_PI);
  check("parabolic dish, run up to the vertex", dish(aParabola, -6), 81 * M_PI);
  check("parabolic dish placed", dish(aParabola, 6).Moved(aLoc), 81 * M_PI);
  check("parabolic dish moved out by 0.5", moved(dish(aParabola, 6), 0.5), 0);
  check("hyperbolic dish", dish(new Geom_Hyperbola(aUp, 3, 4), 1), 0);
  // a surface closed to 1.5e-11, its largest gap at the pole
  check("bowl from a slender dome", bowl(dome(3, 6, 2 * M_PI, true), 0.5), 0);
  // right before too
  check("slender dome, the ellipse run down",
        dome(3, 6, 2 * M_PI, true),
        2. / 3 * M_PI * 9 * 6);
  check("ball", BRepPrimAPI_MakeSphere(5).Shape(), 4. / 3 * M_PI * 125);
  check("ring", BRepPrimAPI_MakeTorus(8, 3).Shape(), 2 * M_PI * M_PI * 8 * 9);
  // the rim is laid on the ellipse's other half, see the README
  check("slender dome", dome(3, 6), 2. / 3 * M_PI * 9 * 6, true);
  check("slender spheroid", spheroid(3, 6), 4. / 3 * M_PI * 54, true);
  std::printf("%d failed\n", failures);
  return failures != 0;
}
