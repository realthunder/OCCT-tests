// The frame of a surface of revolution (GeomAdaptor_SurfaceOfRevolution::Axis), for curves whole
// and cut, about axes through them, beside them and across. One line for each on the output, with
// every bit of the numbers; the counts on the error output.
//
// See ../README.md, "A parabola turned about its own axis".
//
// For comparing two kernels: a change to the search for the X direction must leave the lines of
// the frames which are sound as they are.
//
//   c++ -std=c++17 -w -I$O/include/opencascade revolution_frames.cpp -L$O/lib \
//       -lTKG3d -lTKG2d -lTKMath -lTKernel -o revolution_frames
//   ./revolution_frames > before; LD_PRELOAD=<the other libTKG3d> ./revolution_frames > after
//   diff before after
//
// Exit status: 1 where a frame is not a number, or where it throws for a curve other than a
// straight line (which may lie on the axis).

#include <GeomAdaptor_Curve.hxx>
#include <GeomAdaptor_SurfaceOfRevolution.hxx>
#include <Geom_BezierCurve.hxx>
#include <Geom_Ellipse.hxx>
#include <Geom_Hyperbola.hxx>
#include <Geom_Line.hxx>
#include <Geom_OffsetCurve.hxx>
#include <Geom_Parabola.hxx>
#include <NCollection_Array1.hxx>
#include <Standard_Failure.hxx>
#include <gp.hxx>
#include <gp_Ax2.hxx>
#include <gp_Ax3.hxx>

#include <cmath>
#include <cstdio>
#include <vector>

namespace
{
struct Meridian
{
  const char*             Name;
  occ::handle<Geom_Curve> Curve;
};

void print(const gp_XYZ& theXYZ, const char* theEnd)
{
  std::printf("%a %a %a%s", theXYZ.X(), theXYZ.Y(), theXYZ.Z(), theEnd);
}
} // namespace

int main()
{
  const gp_Pnt               aStart(1, 2, 3);
  const gp_Ax2               aPos(aStart, gp_Dir(0, -1, 0), gp_Dir(0, 0, 1));
  NCollection_Array1<gp_Pnt> aPoles(1, 4);
  aPoles(1) = aStart;
  aPoles(2) = gp_Pnt(3, 2, 3);
  aPoles(3) = gp_Pnt(5, 2, 6);
  aPoles(4) = gp_Pnt(2, 2, 9);
  const occ::handle<Geom_Curve> aParabola = new Geom_Parabola(aPos, 2);
  const std::vector<Meridian>   aMeridians = {
    {"parabola", aParabola},
    {"small parabola", new Geom_Parabola(aPos, 1e-3)},
    {"hyperbola", new Geom_Hyperbola(aPos, 3, 4)},
    {"ellipse", new Geom_Ellipse(aPos, 6, 3)},
    {"line x", new Geom_Line(aStart, gp_Dir(1, 0, 0))},
    {"line z", new Geom_Line(aStart, gp_Dir(0, 0, 1))},
    {"line slanted", new Geom_Line(aStart, gp_Dir(1, 0, 1))},
    {"line askew", new Geom_Line(aStart, gp_Dir(1, 1, 1))},
    {"bezier", new Geom_BezierCurve(aPoles)},
    {"offset parabola", new Geom_OffsetCurve(aParabola, -1, gp_Dir(0, 1, 0))}};
  // the first: the curve as it is, not cut
  const double aRanges[][2] = {{1, -1}, {0, 6}, {-6, 0}, {-6, 6}, {1, 3}, {0, 2e100}, {-2e100, 0}, {2, 2e100}, {-2e100, -1}};
  const gp_Dir aDirs[]      = {gp_Dir(0, 0, 1), gp_Dir(0, 0, -1), gp_Dir(1, 0, 0), gp_Dir(-1, 0, 0), gp_Dir(0, 1, 0),
                               gp_Dir(1, 0, 1), gp_Dir(1, 0, -1), gp_Dir(1, 2, 3), gp_Dir(1e-9, 0, 1)};

  int aNbSound = 0, aNbThrown = 0, aNbNoNumber = 0, aNbWrong = 0;
  for (const Meridian& aMeridian : aMeridians)
  {
    const bool isLine = aMeridian.Curve->IsKind(STANDARD_TYPE(Geom_Line));
    for (const double(&aRange)[2] : aRanges)
    {
      GeomAdaptor_Curve aCurve;
      try
      {
        if (aRange[0] > aRange[1])
          aCurve.Load(aMeridian.Curve);
        else
          aCurve.Load(aMeridian.Curve, aRange[0], aRange[1]);
      }
      catch (Standard_Failure const&)
      {
        continue;
      }
      std::vector<gp_Pnt> aPoints;
      for (const double aParam : {0., 1., 2., -1., -6., 6.})
        aPoints.push_back(aMeridian.Curve->Value(aParam));
      aPoints.push_back(aStart.Translated(gp_Vec(0, 0, 3)));
      aPoints.push_back(gp_Pnt(0, 0, 0));
      aPoints.push_back(aStart.Translated(gp_Vec(0, 0, -3)));
      for (size_t i = 0; i < aPoints.size(); ++i)
      {
        for (size_t j = 0; j < sizeof(aDirs) / sizeof(aDirs[0]); ++j)
        {
          std::printf("%s, %g to %g, axis %d.%d: ", aMeridian.Name, aCurve.FirstParameter(),
                      aCurve.LastParameter(), int(i) + 1, int(j) + 1);
          try
          {
            const GeomAdaptor_SurfaceOfRevolution aSurf(new GeomAdaptor_Curve(aCurve),
                                                        gp_Ax1(aPoints[i], aDirs[j]));
            const gp_Ax3 aFrame = aSurf.Axis();
            const gp_XYZ aX     = aFrame.XDirection().XYZ();
            if (std::isnan(aX.X()) || std::isnan(aX.Y()) || std::isnan(aX.Z()))
            {
              std::puts("not a number");
              ++aNbNoNumber;
              ++aNbWrong;
              continue;
            }
            print(aFrame.Location().XYZ(), "  ");
            print(aX, "  ");
            print(aFrame.YDirection().XYZ(), "  ");
            print(aFrame.Direction().XYZ(), "\n");
            ++aNbSound;
          }
          catch (Standard_Failure const&)
          {
            std::puts("throws");
            ++aNbThrown;
            aNbWrong += !isLine;
          }
        }
      }
    }
  }
  std::fprintf(stderr, "%d sound, %d throw, %d not a number; %d of the latter two not a line's\n",
               aNbSound, aNbThrown, aNbNoNumber, aNbWrong);
  return aNbWrong != 0;
}
