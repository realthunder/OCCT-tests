// optimal_box_surface: the optimal bounding box of a spline surface holds the
// surface. See ../README.md, "The optimal box of a surface is not short".
//
// BndLib_AddSurface::AddOptimal samples the surface on a grid and at the
// midpoints between, and then searches for the true extreme around the grid
// points whose value is within the largest midpoint deflection of the extreme
// by samples. "Within" was "less than": where the extreme by samples is a
// midpoint between two grid points of equal value, those are exactly the
// deflection away, none qualified, and nothing was searched on that side. A
// ball r 5 stretched (1, 2, 3) along the axes, 10 x 20 x 30, got x from
// -4.956576. The official 8.0.1 does the same.
//
// Runs (a box is short when a point of the surface lies outside it by more
// than a millionth of the surface's size; the points are 300 x 300 samples, so
// "short" is certain and "not short" is to the samples):
//   the stretched ball, its face through BRepBndLib::AddOptimal, exact;
//   2000 spline surfaces: ball, ring, cylinder, cone, each stretched along
//     the axes and stretched turned (200 each), 400 free surfaces through
//     random points;
//   200 Bezier surfaces, symmetric domes of 3 x 3 to 5 x 5 poles;
//   200 offset surfaces of balls stretched along the axes (the general
//     routine, GeomBndLib_OtherSurface);
//   200 arches, a part of an ellipse symmetric about its top, extruded (a
//     routine of its own, by the curve's box).
// The kernel before: the ball short by 0.043424; 78 of the 2000 short, all of
// them balls along the axes; 28 of the 200 domes short; the offsets and the
// arches not short (the general routine has the same comparison, and no case
// of it short is known).
//
// Build (OCCT install prefix O):
//   c++ -std=c++17 -w -I$O/include/opencascade optimal_box_surface.cpp -L$O/lib \
//     -Wl,-rpath,$O/lib -lTKPrim -lTKTopAlgo -lTKBRep -lTKGeomAlgo -lTKGeomBase \
//     -lTKG3d -lTKG2d -lTKMath -lTKernel -o optimal_box_surface
// Run: ./optimal_box_surface   (exit 0 when every run passes)
#include <BRepBndLib.hxx>
#include <BRepBuilderAPI_GTransform.hxx>
#include <BRepPrimAPI_MakeCone.hxx>
#include <BRepPrimAPI_MakeCylinder.hxx>
#include <BRepPrimAPI_MakeSphere.hxx>
#include <BRepPrimAPI_MakeTorus.hxx>
#include <BRepTools.hxx>
#include <BRep_Tool.hxx>
#include <BndLib_AddSurface.hxx>
#include <Bnd_Box.hxx>
#include <GeomAPI_PointsToBSplineSurface.hxx>
#include <GeomAdaptor_Surface.hxx>
#include <Geom_BSplineSurface.hxx>
#include <Geom_BezierSurface.hxx>
#include <Geom_Ellipse.hxx>
#include <Geom_OffsetSurface.hxx>
#include <Geom_SurfaceOfLinearExtrusion.hxx>
#include <Geom_TrimmedCurve.hxx>
#include <NCollection_Array2.hxx>
#include <TopExp_Explorer.hxx>
#include <TopoDS.hxx>
#include <gp_GTrsf.hxx>
#include <gp_Quaternion.hxx>

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <map>
#include <random>
#include <string>
#include <vector>

struct Case
{
  occ::handle<Geom_Surface> mySurf;
  double                    myU1, myU2, myV1, myV2;
  std::string               myKind;
};

static int failed = 0;

// how far the surface reaches outside its optimal box, as a part of its size
static double shortBy(const Case& theCase)
{
  const int M = 300;
  double    lo[3] = {1e300, 1e300, 1e300}, hi[3] = {-1e300, -1e300, -1e300};
  for (int i = 0; i <= M; ++i)
  {
    for (int j = 0; j <= M; ++j)
    {
      const gp_Pnt p = theCase.mySurf->Value(theCase.myU1 + (theCase.myU2 - theCase.myU1) * i / M,
                                             theCase.myV1 + (theCase.myV2 - theCase.myV1) * j / M);
      for (int k = 0; k < 3; ++k)
      {
        lo[k] = std::min(lo[k], p.Coord(k + 1));
        hi[k] = std::max(hi[k], p.Coord(k + 1));
      }
    }
  }
  Bnd_Box             b;
  GeomAdaptor_Surface a(theCase.mySurf);
  BndLib_AddSurface::AddOptimal(a, theCase.myU1, theCase.myU2, theCase.myV1, theCase.myV2, 0., b);
  b.SetGap(0.);
  double bl[3], bh[3];
  b.Get(bl[0], bl[1], bl[2], bh[0], bh[1], bh[2]);
  double s = 0., size = 0.;
  for (int k = 0; k < 3; ++k)
  {
    size = std::max(size, hi[k] - lo[k]);
    s    = std::max(s, std::max(bl[k] - lo[k], hi[k] - bh[k]));
  }
  return s / size;
}

static void count(const char* theName, const std::vector<Case>& theCases)
{
  int                        aShort = 0;
  double                     aWorst = 0.;
  std::map<std::string, int> aKinds;
  for (const Case& c : theCases)
  {
    const double s = shortBy(c);
    if (s > 1e-6)
    {
      ++aShort;
      ++aKinds[c.myKind];
    }
    aWorst = std::max(aWorst, s);
  }
  if (aShort)
    ++failed;
  printf("optimal box %-28s %s  %zu surfaces, %d short", theName, aShort ? "FAIL" : "PASS", theCases.size(), aShort);
  if (aShort)
  {
    printf(", the worst by %.5f of its size:", aWorst);
    for (const auto& kv : aKinds)
      printf(" %s %d", kv.first.c_str(), kv.second);
  }
  printf("\n");
  fflush(stdout);
}

int main()
{
  // the stretched ball
  {
    gp_GTrsf g;
    g.SetValue(2, 2, 2.);
    g.SetValue(3, 3, 3.);
    const TopoDS_Shape s = BRepBuilderAPI_GTransform(BRepPrimAPI_MakeSphere(5.).Shape(), g, true).Shape();
    Bnd_Box            b;
    BRepBndLib::AddOptimal(s, b, false, false);
    b.SetGap(0.);
    double x1, y1, z1, x2, y2, z2;
    b.Get(x1, y1, z1, x2, y2, z2);
    const double aWant[6] = {-5., -10., -15., 5., 10., 15.}, aGot[6] = {x1, y1, z1, x2, y2, z2};
    double       aShort = 0., aWide = 0.;
    for (int k = 0; k < 6; ++k)
    {
      const double d = (k < 3 ? aGot[k] - aWant[k] : aWant[k] - aGot[k]);
      aShort         = std::max(aShort, d);
      aWide          = std::max(aWide, -d);
    }
    const bool ok = aShort < 1e-6 && aWide < 1e-5;
    if (!ok)
      ++failed;
    printf("optimal box %-28s %s  x %.6f..%.6f y %.6f..%.6f z %.6f..%.6f (10 x 20 x 30 about the origin), short by %.6f\n",
           "ball stretched (1, 2, 3)", ok ? "PASS" : "FAIL", x1, x2, y1, y2, z1, z2, std::max(aShort, 0.));
    fflush(stdout);
  }

  std::mt19937                           rnd(1709);
  std::uniform_real_distribution<double> U(0., 1.);

  // 2000 spline surfaces
  std::vector<Case> aSplines, anOffsets;
  for (int k = 0; k < 2000; ++k)
  {
    const int  kk    = k % 10;
    const bool along = kk < 4;
    const int  kind  = kk < 4 ? kk : kk < 8 ? kk - 4 : 4; // ball, ring, cylinder, cone, free
    if (kind < 4)
    {
      const TopoDS_Shape p = kind == 0   ? BRepPrimAPI_MakeSphere(2. + 6. * U(rnd)).Shape()
                             : kind == 1 ? BRepPrimAPI_MakeTorus(6. + 6. * U(rnd), 1. + 3. * U(rnd)).Shape()
                             : kind == 2 ? BRepPrimAPI_MakeCylinder(2. + 5. * U(rnd), 3. + 10. * U(rnd)).Shape()
                                         : BRepPrimAPI_MakeCone(2. + 5. * U(rnd), 0.5 + U(rnd), 3. + 10. * U(rnd)).Shape();
      gp_GTrsf     g;
      const double sx = 0.5 + 2.5 * U(rnd), sy = 0.5 + 2.5 * U(rnd), sz = 0.5 + 2.5 * U(rnd);
      if (along)
      {
        g.SetValue(1, 1, sx);
        g.SetValue(2, 2, sy);
        g.SetValue(3, 3, sz);
      }
      else
      {
        gp_Quaternion q;
        q.SetEulerAngles(gp_Extrinsic_XYZ, 6.28 * U(rnd), 6.28 * U(rnd), 6.28 * U(rnd));
        const gp_Mat m = q.GetMatrix();
        for (int i = 1; i <= 3; ++i)
          for (int j = 1; j <= 3; ++j)
            g.SetValue(i, j, m.Value(i, j) * (j == 1 ? sx : j == 2 ? sy : sz));
      }
      const TopoDS_Shape s = BRepBuilderAPI_GTransform(p, g, true).Shape();
      for (TopExp_Explorer e(s, TopAbs_FACE); e.More(); e.Next())
      {
        const TopoDS_Face&               f  = TopoDS::Face(e.Current());
        occ::handle<Geom_BSplineSurface> bs = occ::down_cast<Geom_BSplineSurface>(BRep_Tool::Surface(f));
        if (bs.IsNull())
          continue;
        Case c;
        c.mySurf = bs;
        BRepTools::UVBounds(f, c.myU1, c.myU2, c.myV1, c.myV2);
        if (c.myU2 - c.myU1 < 1e-9 || c.myV2 - c.myV1 < 1e-9)
          continue;
        const char* aNames[4] = {"ball", "ring", "cylinder", "cone"};
        c.myKind              = std::string(aNames[kind]) + (along ? " along the axes" : " turned");
        aSplines.push_back(c);
        // the general routine: an offset surface of a ball along the axes
        if (kind == 0 && along)
        {
          Case o   = c;
          o.mySurf = new Geom_OffsetSurface(bs, 0.2 + U(rnd));
          o.myKind = "offset of a ball along the axes";
          anOffsets.push_back(o);
        }
        break; // the first (round) face
      }
    }
    else
    {
      const int                  nu = 4 + (int)(5 * U(rnd)), nv = 4 + (int)(5 * U(rnd));
      NCollection_Array2<gp_Pnt> pts(1, nu, 1, nv);
      for (int i = 1; i <= nu; ++i)
        for (int j = 1; j <= nv; ++j)
          pts(i, j) = gp_Pnt(10. * i + 4. * U(rnd), 10. * j + 4. * U(rnd), 20. * U(rnd));
      GeomAPI_PointsToBSplineSurface fit(pts, 3, 3, GeomAbs_C2, 1e-6);
      if (!fit.IsDone())
        continue;
      Case c;
      c.mySurf = fit.Surface();
      c.mySurf->Bounds(c.myU1, c.myU2, c.myV1, c.myV2);
      c.myKind = "free";
      aSplines.push_back(c);
    }
  }
  count("spline surfaces", aSplines);

  // 200 Bezier domes, symmetric in both directions, so that the top is at
  // the middle of the range
  std::vector<Case> aBeziers;
  for (int k = 0; k < 200; ++k)
  {
    const int                  n = 3 + k % 3, m = 3 + (k / 3) % 3;
    const double               sx = 2. + 8. * U(rnd), sy = 2. + 8. * U(rnd), h = 1. + 9. * U(rnd);
    NCollection_Array2<gp_Pnt> poles(1, n, 1, m);
    for (int i = 1; i <= n; ++i)
      for (int j = 1; j <= m; ++j)
      {
        const double a = 2. * (i - 1) / (n - 1) - 1., b = 2. * (j - 1) / (m - 1) - 1.;
        poles(i, j)    = gp_Pnt(sx * a, sy * b, h * (1. - a * a) * (1. - b * b));
      }
    Case c;
    c.mySurf = new Geom_BezierSurface(poles);
    c.myU1 = c.myV1 = 0.;
    c.myU2 = c.myV2 = 1.;
    c.myKind        = "dome";
    aBeziers.push_back(c);
  }
  count("Bezier domes", aBeziers);
  count("offset surfaces", anOffsets);

  // arches, a part of an ellipse symmetric about its top, extruded; the top
  // is at the middle of the range
  std::vector<Case> anArches;
  for (int k = 0; k < 200; ++k)
  {
    const double a = 2. + 8. * U(rnd), b = 2. + 8. * U(rnd), h = 0.3 + 1.2 * U(rnd), len = 5. + 20. * U(rnd);
    // in the XZ plane, the top (parameter pi/2 from +X towards +Z) at the middle
    occ::handle<Geom_Ellipse> el =
      a >= b ? new Geom_Ellipse(gp_Ax2(gp::Origin(), gp_Dir(0., -1., 0.), gp::DX()), a, b)
             : new Geom_Ellipse(gp_Ax2(gp::Origin(), gp_Dir(0., 1., 0.), gp::DZ()), b, a);
    const double mid = a >= b ? M_PI / 2. : 0.;
    Case         c;
    c.mySurf = new Geom_SurfaceOfLinearExtrusion(new Geom_TrimmedCurve(el, mid - h, mid + h), gp::DY());
    c.myU1   = mid - h;
    c.myU2   = mid + h;
    c.myV1   = 0.;
    c.myV2   = len;
    c.myKind = "arch";
    anArches.push_back(c);
  }
  count("extruded arches", anArches);

  printf("---\nsummary: %s\n", failed ? "FAIL" : "PASS");
  return failed ? 1 : 0;
}
