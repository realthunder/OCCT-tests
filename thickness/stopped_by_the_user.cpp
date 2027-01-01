// A thick solid stopped by the user is not begun again (thickness/README.md, sec 133). Where the
// wall led on to a curved opening gives no sound answer, the kernel makes the thick solid once
// more with the tubes -- a second pass that has no progress range and that no one can stop. A
// boss on a plate (30 x 30 x 5, the boss of radius 6 and height 8, its foot rounded 2), the
// boss's side removed, a wall of 0.5 inward, the Arc join: the wall led on is cut back along the
// round, and the answer is the second pass's, 1172.0148. Stopped in the first pass, the maker
// went on to the second and answered all the same.
//
// The rows, by the kernel's own maker (BRepOffset_MakeOffset):
//   boss_side_in0.5               never stopped: 1172.0148
//   boss_side_in0.5_stopped_at_N  the indicator says stop from the N-th time it is asked (0, 1, 5,
//                                 25, 1000): where the maker was told so, no answer and the error
//                                 BRepOffset_UserBreak; where it was through with the first pass
//                                 before it asked so often, the answer above
//
// This asks only that the second pass is not begun. The maker's older attempts go on after a
// stop, as they did: a capsule's dome removed is answered, stopped or not.
//
// Build against an OCCT install, and run:
//   c++ -std=c++17 -O1 -I<prefix>/include/opencascade stopped_by_the_user.cpp -o stopped \
//       -L<prefix>/lib -lTKernel -lTKMath -lTKBRep -lTKG2d -lTKG3d -lTKGeomBase -lTKTopAlgo \
//       -lTKPrim -lTKBO -lTKShHealing -lTKFillet -lTKOffset -Wl,-rpath,<prefix>/lib \
//       -Wl,-rpath-link,<prefix>/lib
//   ./stopped     # a line per case, exits 1 on a failure
#include <BRepAdaptor_Curve.hxx>
#include <BRepAdaptor_Surface.hxx>
#include <BRepAlgoAPI_Fuse.hxx>
#include <BRepFilletAPI_MakeFillet.hxx>
#include <BRepGProp.hxx>
#include <BRepOffset_MakeOffset.hxx>
#include <BRepPrimAPI_MakeBox.hxx>
#include <BRepPrimAPI_MakeCylinder.hxx>
#include <GProp_GProps.hxx>
#include <Message_ProgressIndicator.hxx>
#include <ShapeUpgrade_UnifySameDomain.hxx>
#include <TopExp_Explorer.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Edge.hxx>
#include <TopoDS_Face.hxx>

#include <cmath>
#include <cstdio>

namespace
{
//! Says stop from the myAt-th time it is asked; never where myAt is negative.
class Stopper : public Message_ProgressIndicator
{
public:
  explicit Stopper(const int theAt)
      : myAt(theAt)
  {
  }

  bool UserBreak() override
  {
    if (myAt >= 0 && myNbAsked++ >= myAt)
    {
      myHasStopped = true;
    }
    return myHasStopped;
  }

  void Show(const Message_ProgressScope&, const bool) override {}

  //! Whether the maker was told to stop.
  bool HasStopped() const { return myHasStopped; }

  int NbAsked() const { return myNbAsked; }

private:
  int  myAt;
  int  myNbAsked    = 0;
  bool myHasStopped = false;
};

TopoDS_Shape Boss()
{
  const TopoDS_Shape aFused =
    BRepAlgoAPI_Fuse(
      BRepPrimAPI_MakeBox(30., 30., 5.).Shape(),
      BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(15., 15., 5.), gp_Dir(0., 0., 1.)), 6., 8.).Shape())
      .Shape();
  ShapeUpgrade_UnifySameDomain aUnify(aFused, true, true, false);
  aUnify.Build();
  BRepFilletAPI_MakeFillet aFillet(aUnify.Shape());
  for (TopExp_Explorer anExp(aUnify.Shape(), TopAbs_EDGE); anExp.More(); anExp.Next())
  {
    const BRepAdaptor_Curve aCurve(TopoDS::Edge(anExp.Current()));
    if (aCurve.GetType() == GeomAbs_Circle
        && std::abs(aCurve.Value(aCurve.FirstParameter()).Z() - 5.) < 1.e-9)
    {
      aFillet.Add(2., TopoDS::Edge(anExp.Current()));
    }
  }
  aFillet.Build();
  return aFillet.Shape();
}
} // namespace

int main()
{
  const TopoDS_Shape aBoss = Boss();
  TopoDS_Face        aSide;
  for (TopExp_Explorer anExp(aBoss, TopAbs_FACE); anExp.More(); anExp.Next())
  {
    if (BRepAdaptor_Surface(TopoDS::Face(anExp.Current())).GetType() == GeomAbs_Cylinder)
    {
      aSide = TopoDS::Face(anExp.Current());
    }
  }
  if (aSide.IsNull())
  {
    std::printf("FAIL the boss has no side\n");
    return 1;
  }
  const double aTubes    = 1172.0148;
  int          aNbFailed = 0;
  for (const int anAt : {-1, 0, 1, 5, 25, 1000})
  {
    BRepOffset_MakeOffset aMaker;
    aMaker.Initialize(aBoss, -0.5, 1.e-7, BRepOffset_Skin, false, false, GeomAbs_Arc, false, false);
    aMaker.AddFace(aSide);
    const occ::handle<Stopper> aStopper = new Stopper(anAt);
    aMaker.MakeThickSolid(aStopper->Start());
    double aVolume = 0.;
    if (aMaker.IsDone())
    {
      GProp_GProps aProps;
      BRepGProp::VolumeProperties(aMaker.Shape(), aProps);
      aVolume = aProps.Mass();
    }
    char aName[64];
    if (anAt < 0)
    {
      std::snprintf(aName, sizeof(aName), "boss_side_in0.5");
    }
    else
    {
      std::snprintf(aName, sizeof(aName), "boss_side_in0.5_stopped_at_%d", anAt);
    }
    const bool isStopped = aStopper->HasStopped();
    const bool isRight   = isStopped ? !aMaker.IsDone() && aMaker.Error() == BRepOffset_UserBreak
                                     : aMaker.IsDone() && std::abs(aVolume - aTubes) < 1.e-3;
    if (!isRight)
    {
      ++aNbFailed;
    }
    std::printf("%s %s: %s, done %d, error %d, volume %.4f, asked %d times\n",
                isRight ? "PASS" : "FAIL",
                aName,
                isStopped ? "stopped" : "not stopped",
                aMaker.IsDone() ? 1 : 0,
                static_cast<int>(aMaker.Error()),
                aVolume,
                aStopper->NbAsked());
  }
  return aNbFailed == 0 ? 0 : 1;
}
