// periodic_time.cpp: the time of the cached evaluator and of the span finder of a BSpline curve,
// periodic and not, within its knots and outside them. Not a test: it prints nanoseconds a point,
// the least of five passes over four million points a row, and is run on a quiet computer, pinned
// to one core, with the libraries to compare in turn (README.md here, "The price").
//
// Build as periodic_ends.cpp beside it, with TKernel TKMath TKG3d TKGeomBase.
#include <BSplCLib.hxx>
#include <GeomAdaptor_Curve.hxx>
#include <Geom_BSplineCurve.hxx>
#include <NCollection_Array1.hxx>
#include <gp_Pnt.hxx>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <vector>

static occ::handle<Geom_BSplineCurve> make(const bool thePeriodic)
{
  const int                  aDeg = 3, aNbK = thePeriodic ? 41 : 38;
  NCollection_Array1<double> aK(1, aNbK);
  NCollection_Array1<int>    aM(1, aNbK);
  for (int i = 1; i <= aNbK; ++i)
  {
    aK(i) = 0.731 * i - 3.3;
    aM(i) = 1;
  }
  int aNbP = 0;
  if (thePeriodic)
    aNbP = aNbK - 1;
  else
  {
    aM(1) = aM(aNbK) = aDeg + 1;
    aNbP             = aNbK + aDeg - 1;
  }
  NCollection_Array1<gp_Pnt> aP(1, aNbP);
  for (int i = 1; i <= aNbP; ++i)
  {
    const double a = 6.283185307179586 * (i - 1) / aNbP;
    aP(i) = gp_Pnt((5. + 0.3 * sin(7 * a)) * cos(a), (5. + 0.3 * cos(5 * a)) * sin(a), sin(3 * a));
  }
  return new Geom_BSplineCurve(aP, aK, aM, aDeg, thePeriodic);
}

template <typename F>
static double timed(F theF)
{
  double aBest = 1e9;
  for (int r = 0; r < 5; ++r)
  {
    auto t0 = std::chrono::steady_clock::now();
    theF();
    aBest =
      std::min(aBest, std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count());
  }
  return aBest;
}

int main()
{
  const int aNb  = 4000000;
  double    aSum = 0.;
  for (int aPer = 0; aPer < 2; ++aPer)
  {
    occ::handle<Geom_BSplineCurve> aC = make(aPer != 0);
    const double                   aF = aC->FirstParameter(), aL = aC->LastParameter();
    std::vector<double>            aWalk(aNb), aJump(aNb), anOut(aNb);
    unsigned long long             x = 88172645463325252ULL;
    for (int i = 0; i < aNb; ++i)
    {
      aWalk[i] = aF + (aL - aF) * (i + 0.5) / aNb;
      x ^= x << 13;
      x ^= x >> 7;
      x ^= x << 17;
      const double r = (x >> 11) * (1.0 / 9007199254740992.0);
      aJump[i]       = aF + (aL - aF) * r;
      anOut[i]       = aF - (aL - aF) + 3. * (aL - aF) * r;
    }
    GeomAdaptor_Curve anAd(aC);
    gp_Pnt            aP;
    const char*       aName = aPer ? "periodic" : "not periodic";
    printf("%-13s adaptor, parameters going up       %7.2f ns a point\n",
           aName,
           1e9 / aNb * timed([&] {
             for (int i = 0; i < aNb; ++i)
             {
               anAd.D0(aWalk[i], aP);
               aSum += aP.X();
             }
           }));
    printf("%-13s adaptor, parameters at random       %7.2f ns a point\n",
           aName,
           1e9 / aNb * timed([&] {
             for (int i = 0; i < aNb; ++i)
             {
               anAd.D0(aJump[i], aP);
               aSum += aP.X();
             }
           }));
    const NCollection_Array1<double>& aFlat = aC->KnotSequence();
    printf("%-13s span finder, parameters at random   %7.2f ns a call\n",
           aName,
           1e9 / aNb * timed([&] {
             for (int i = 0; i < aNb; ++i)
             {
               int    k = 0;
               double u = 0.;
               BSplCLib::LocateParameter(3, aFlat, BSplCLib::NoMults(), aJump[i], aPer != 0, k, u);
               aSum += u;
             }
           }));
    if (aPer)
    {
      GeomAdaptor_Curve aWide(aC, aF - (aL - aF), aL + 2. * (aL - aF));
      printf("%-13s adaptor, at random outside the knots %7.2f ns a point\n",
             aName,
             1e9 / aNb * timed([&] {
               for (int i = 0; i < aNb; ++i)
               {
                 aWide.D0(anOut[i], aP);
                 aSum += aP.X();
               }
             }));
      printf("%-13s span finder, outside the knots       %7.2f ns a call\n",
             aName,
             1e9 / aNb * timed([&] {
               for (int i = 0; i < aNb; ++i)
               {
                 int    k = 0;
                 double u = 0.;
                 BSplCLib::LocateParameter(3, aFlat, BSplCLib::NoMults(), anOut[i], true, k, u);
                 aSum += u;
               }
             }));
    }
  }
  printf("(sum %.6f)\n", aSum);
}
