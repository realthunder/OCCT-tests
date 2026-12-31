// periodic_ends.cpp: the cached evaluators asked at the ends of a periodic BSpline.
//
// A periodic BSpline may be asked anywhere, and a parameter outside its knots is brought back by
// whole periods. Brought back by adding a period, a parameter one step of rounding below the first
// knot can come out one step ABOVE the last. The cache of BSplCLib and BSplSLib then took the
// first span (the span finder wraps such a parameter round) and asked that span's polynomial with
// the parameter above the last, a whole period outside its piece: a point 4.4355 off on the
// outline of a slot whose sides are 10 long, off by anything on a random curve. Every adaptor
// evaluates through that cache. The grid evaluators went wrong the other way round: the span
// finder gave them the last span and that parameter above the last, they built their cache with
// the parameter, the cache took the first span, and they asked it with the last span's local
// parameter (README.md here).
//
// The cases: curves made at random with a fixed seed -- degree 1 to 6, 3 to 8 knots, each knot's
// multiplicity from 1 to the degree, half of them rational -- in space and in the plane, and
// surfaces periodic along u, along v and along both; the slot's own outline with its knots scaled
// and shifted; the surfaces a periodic curve makes pushed along a line and turned about an axis.
// Each is asked at its first and its last parameter and whole periods away, 0 to 6 steps of
// rounding to either side: by an adaptor that is new, one asked in the middle before, one asked
// just inside either end before, and one over a range wider than the period; by the cache itself,
// which must also own the span it was built for, the last span at the last parameter and a step
// below the first, the first span a step above the last; and by the grid evaluators. All of these
// parameters are the curve's start but for a few steps of rounding, so the point must be the
// start's; the derivatives must be those just inside the start or just inside the end (the two
// differ where the curve is not smooth across its closing knot).
//
// Build against an OCCT install, and run:
//   c++ -std=c++17 -O1 -I<prefix>/include/opencascade periodic_ends.cpp -o periodic_ends \
//       -L<prefix>/lib -lTKernel -lTKMath -lTKG2d -lTKG3d -lTKGeomBase \
//       -Wl,-rpath,<prefix>/lib -Wl,-rpath-link,<prefix>/lib
//   ./periodic_ends [curves [surfaces]]   # a line per kind and a summary; exits 1 on a failure
#include <BSplCLib_Cache.hxx>
#include <Geom2dAdaptor_Curve.hxx>
#include <Geom2dGridEval_BSplineCurve.hxx>
#include <Geom2d_BSplineCurve.hxx>
#include <GeomAdaptor_Curve.hxx>
#include <GeomAdaptor_Surface.hxx>
#include <GeomConvert.hxx>
#include <GeomConvert_CompCurveToBSplineCurve.hxx>
#include <GeomGridEval_BSplineCurve.hxx>
#include <GeomGridEval_BSplineSurface.hxx>
#include <Geom_BSplineCurve.hxx>
#include <Geom_BSplineSurface.hxx>
#include <Geom_Circle.hxx>
#include <Geom_Line.hxx>
#include <Geom_SurfaceOfLinearExtrusion.hxx>
#include <Geom_SurfaceOfRevolution.hxx>
#include <Geom_TrimmedCurve.hxx>
#include <NCollection_Array1.hxx>
#include <NCollection_Array2.hxx>
#include <Standard_Failure.hxx>
#include <gp_Ax1.hxx>
#include <gp_Ax2.hxx>
#include <gp_Pnt.hxx>
#include <gp_Pnt2d.hxx>
#include <gp_Vec.hxx>
#include <gp_Vec2d.hxx>

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <random>
#include <string>
#include <vector>

namespace
{
const double PI = 3.14159265358979323846;

std::mt19937_64                        theGen(20261231);
std::uniform_real_distribution<double> theUni(0., 1.);

double rnd(const double theLow, const double theHigh)
{
  return theLow + (theHigh - theLow) * theUni(theGen);
}

int rndInt(const int theLow, const int theHigh)
{
  return theLow + (int)(theUni(theGen) * (theHigh - theLow + 1)) % (theHigh - theLow + 1);
}

//! theU moved by theSteps steps of rounding
double stepped(double theU, const int theSteps)
{
  for (int i = 0; i < std::abs(theSteps); ++i)
  {
    theU = std::nextafter(theU, theSteps < 0 ? -1.e300 : 1.e300);
  }
  return theU;
}

//! the parameters a periodic thing is asked at: its two ends and whole periods away, each 0 to 6
//! steps of rounding to either side
std::vector<double> questions(const double theFirst, const double theLast)
{
  const double        aPeriod = theLast - theFirst;
  std::vector<double> aList;
  for (const double aBase :
       {theFirst, theLast, theFirst - 2. * aPeriod, theFirst + 3. * aPeriod, theLast + aPeriod})
  {
    for (int k = -6; k <= 6; ++k)
    {
      aList.push_back(stepped(aBase, k));
    }
  }
  return aList;
}

//! knots and multiplicities of a periodic BSpline made at random, and the number of its poles
void randomKnots(const int                   theDegree,
                 NCollection_Array1<double>& theKnots,
                 NCollection_Array1<int>&    theMults,
                 int&                        theNbPoles)
{
  const int    aNb    = theKnots.Length();
  const double aScale = rnd(0.1, 10.);
  double       aKnot  = rnd(-20., 20.);
  for (int i = 1; i <= aNb; ++i)
  {
    theKnots(i) = aKnot;
    aKnot += aScale * rnd(0.5, 2.);
  }
  // with no more poles than its degree a periodic BSpline does not close: its two ends are two
  // points, in Geom_BSplineCurve itself. Such are not asked.
  do
  {
    theNbPoles = 0;
    for (int i = 1; i <= aNb; ++i)
    {
      theMults(i) = rndInt(1, theDegree);
    }
    theMults(aNb) = theMults(1);
    for (int i = 1; i < aNb; ++i)
    {
      theNbPoles += theMults(i);
    }
  } while (theNbPoles <= theDegree);
}

struct Tally
{
  std::string myName;
  int         myNbThings = 0, myNbThingsWrong = 0, myNbAsked = 0, myNbWrong = 0, myNbShown = 0;
  double      myWorst = 0.;

  void ask(const bool theIsRight, const double theOff, const char* theWhat, const double theU)
  {
    ++myNbAsked;
    if (theIsRight)
    {
      return;
    }
    ++myNbWrong;
    myWorst = std::max(myWorst, theOff);
    if (myNbShown++ < 3)
    {
      std::printf("  %s, thing %d: %s at %.17g off by %.6g\n",
                  myName.c_str(),
                  myNbThings,
                  theWhat,
                  theU,
                  theOff);
    }
  }
};

std::vector<Tally> theTallies;
int                theNbSkipped = 0;

//! one of two vectors within the allowance of the answer
template <typename VecT>
bool isEither(const VecT& theAnswer, const VecT& theOne, const VecT& theOther, double& theOff)
{
  const double aSize = 1. + std::max(theOne.Magnitude(), theOther.Magnitude());
  theOff = std::min((theAnswer - theOne).Magnitude(), (theAnswer - theOther).Magnitude()) / aSize;
  return theOff <= 1.e-2;
}

//! a curve in space or in the plane asked at its ends through its adaptor
template <typename CurveT, typename AdaptorT, typename PntT, typename VecT>
void askCurve(Tally& theTally, const occ::handle<CurveT>& theCurve)
{
  const double aFirst = theCurve->FirstParameter(), aLast = theCurve->LastParameter();
  const double aPeriod = aLast - aFirst, aNear = 1.e-7 * aPeriod;
  PntT         aStart, aP;
  VecT         aD1[2], aD2[2];
  theCurve->D0(aFirst, aStart);
  theCurve->D2(aFirst + aNear, aP, aD1[0], aD2[0]);
  theCurve->D2(aLast - aNear, aP, aD1[1], aD2[1]);
  double aSize = 1.;
  for (int i = 1; i <= theCurve->NbPoles(); ++i)
  {
    aSize = std::max(aSize, theCurve->Pole(i).Distance(aStart));
  }
  ++theTally.myNbThings;
  const int aWrongBefore = theTally.myNbWrong;
  for (const double aU : questions(aFirst, aLast))
  {
    for (int aWarm = 0; aWarm < 5; ++aWarm)
    {
      // the last one over a range wider than the period: an adaptor answers its own two ends
      // without its cache, and so the curve's ends are no ends of this one
      AdaptorT anAdaptor(theCurve,
                         aWarm == 4 ? aFirst - 0.5 * aPeriod : aFirst,
                         aWarm == 4 ? aLast + 0.5 * aPeriod : aLast);
      PntT     aQ;
      VecT     aV1, aV2;
      if (aWarm == 1)
      {
        anAdaptor.D0(aFirst + 0.37 * aPeriod, aQ);
      }
      else if (aWarm == 2)
      {
        anAdaptor.D0(aFirst + aNear, aQ);
      }
      else if (aWarm == 3)
      {
        anAdaptor.D0(aLast - aNear, aQ);
      }
      double anOff = 0.;
      aQ           = anAdaptor.Value(aU);
      theTally.ask(aQ.Distance(aStart) <= 1.e-9 * aSize, aQ.Distance(aStart), "the point", aU);
      anAdaptor.D1(aU, aQ, aV1);
      const bool isD1 = isEither(aV1, aD1[0], aD1[1], anOff);
      theTally.ask(aQ.Distance(aStart) <= 1.e-9 * aSize && isD1,
                   std::max(anOff, aQ.Distance(aStart)),
                   "the first derivative",
                   aU);
      anAdaptor.D2(aU, aQ, aV1, aV2);
      const bool isD2 = isEither(aV2, aD2[0], aD2[1], anOff);
      theTally.ask(aQ.Distance(aStart) <= 1.e-9 * aSize && isD2,
                   std::max(anOff, aQ.Distance(aStart)),
                   "the second derivative",
                   aU);
    }
  }
  theTally.myNbThingsWrong += theTally.myNbWrong > aWrongBefore;
}

//! the cache of a curve in space asked by itself, as an adaptor asks it: is the span still
//! mine, if not build, then the point. Built for a parameter the cache must own it.
void askCache(Tally& theTally, const occ::handle<Geom_BSplineCurve>& theCurve)
{
  const double aFirst = theCurve->FirstParameter(), aLast = theCurve->LastParameter();
  const double aPeriod = aLast - aFirst, aNear = 1.e-7 * aPeriod;
  gp_Pnt       aStart, aP;
  gp_Vec       aD1[2], aD2[2];
  theCurve->D0(aFirst, aStart);
  theCurve->D2(aFirst + aNear, aP, aD1[0], aD2[0]);
  theCurve->D2(aLast - aNear, aP, aD1[1], aD2[1]);
  double aSize = 1.;
  for (int i = 1; i <= theCurve->NbPoles(); ++i)
  {
    aSize = std::max(aSize, theCurve->Pole(i).Distance(aStart));
  }
  ++theTally.myNbThings;
  const int aWrongBefore = theTally.myNbWrong;
  // which span is taken: at the last parameter and a step below the first the last span, its
  // end; a step above the last the first span, its start. A cache built there owns the
  // parameters just inside that end and not those just inside the other.
  for (int aCase = 0; aCase < 3; ++aCase)
  {
    const double aU    = aCase == 0 ? aLast : aCase == 1 ? stepped(aFirst, -1) : stepped(aLast, 1);
    const double anIn  = aCase == 2 ? aFirst + aNear : aLast - aNear;
    const double anOut = aCase == 2 ? aLast - aNear : aFirst + aNear;
    occ::handle<BSplCLib_Cache> aCache = new BSplCLib_Cache(theCurve->Degree(),
                                                            true,
                                                            theCurve->KnotSequence(),
                                                            theCurve->Poles(),
                                                            theCurve->Weights());
    aCache->BuildCache(aU, theCurve->KnotSequence(), theCurve->Poles(), theCurve->Weights());
    theTally.ask(aCache->IsCacheValid(aU) && aCache->IsCacheValid(anIn)
                   && !aCache->IsCacheValid(anOut),
                 1.,
                 aCase == 2 ? "the first span not taken a step above the last"
                            : "the last span not taken at the last or a step below the first",
                 aU);
  }
  for (const double aU : questions(aFirst, aLast))
  {
    for (int aWarm = 0; aWarm < 4; ++aWarm)
    {
      occ::handle<BSplCLib_Cache> aCache = new BSplCLib_Cache(theCurve->Degree(),
                                                              true,
                                                              theCurve->KnotSequence(),
                                                              theCurve->Poles(),
                                                              theCurve->Weights());
      const double                aWarmU = aWarm == 1   ? aFirst + 0.37 * aPeriod
                                           : aWarm == 2 ? aFirst + aNear
                                                        : aLast - aNear;
      if (aWarm != 0)
      {
        aCache->BuildCache(aWarmU,
                           theCurve->KnotSequence(),
                           theCurve->Poles(),
                           theCurve->Weights());
      }
      if (aWarm == 0 || !aCache->IsCacheValid(aU))
      {
        aCache->BuildCache(aU, theCurve->KnotSequence(), theCurve->Poles(), theCurve->Weights());
        theTally.ask(aCache->IsCacheValid(aU), 1., "the cache disowning the span built for", aU);
      }
      gp_Pnt aQ;
      gp_Vec aV1, aV2;
      double anOff = 0.;
      aCache->D2(aU, aQ, aV1, aV2);
      const bool isD1   = isEither(aV1, aD1[0], aD1[1], anOff);
      double     anOff2 = 0.;
      const bool isD2   = isEither(aV2, aD2[0], aD2[1], anOff2);
      theTally.ask(aQ.Distance(aStart) <= 1.e-9 * aSize && isD1 && isD2,
                   std::max(std::max(anOff, anOff2), aQ.Distance(aStart)),
                   "the cache's point and derivatives",
                   aU);
    }
  }
  theTally.myNbThingsWrong += theTally.myNbWrong > aWrongBefore;
}

//! a curve in space asked through the grid evaluator
template <typename CurveT, typename GridT, typename PntT>
void askGrid(Tally& theTally, const occ::handle<CurveT>& theCurve)
{
  const double aFirst = theCurve->FirstParameter(), aLast = theCurve->LastParameter();
  PntT         aStart;
  theCurve->D0(aFirst, aStart);
  double aSize = 1.;
  for (int i = 1; i <= theCurve->NbPoles(); ++i)
  {
    aSize = std::max(aSize, theCurve->Pole(i).Distance(aStart));
  }
  ++theTally.myNbThings;
  const int aWrongBefore = theTally.myNbWrong;
  // a grid's parameters go up; as they are, and each eight times over, so that the grid takes
  // its cache
  std::vector<double> aList = questions(aFirst, aLast);
  std::sort(aList.begin(), aList.end());
  for (const int aTimes : {1, 8})
  {
    NCollection_Array1<double> aParams(1, (int)aList.size() * aTimes);
    for (int i = 0; i < (int)aList.size() * aTimes; ++i)
    {
      aParams(i + 1) = aList[i / aTimes];
    }
    GridT                          aGrid(theCurve);
    const NCollection_Array1<PntT> aPnts = aGrid.EvaluateGrid(aParams);
    for (int i = aPnts.Lower(); i <= aPnts.Upper(); ++i)
    {
      const double anOff = aPnts(i).Distance(aStart);
      theTally.ask(anOff <= 1.e-9 * aSize, anOff, "the grid's point", aParams(i));
    }
  }
  theTally.myNbThingsWrong += theTally.myNbWrong > aWrongBefore;
}

//! a surface periodic along u (or along v) asked at that direction's ends, the other parameter
//! in the middle of its range or, where that direction is periodic too, at its end as well
void askSurface(Tally&                           theTally,
                const occ::handle<Geom_Surface>& theSurface,
                const bool                       theIsAlongU,
                const double                     theSize,
                const bool                       theIsGrid = false)
{
  double aU1, aU2, aV1, aV2;
  theSurface->Bounds(aU1, aU2, aV1, aV2);
  const double aFirst = theIsAlongU ? aU1 : aV1, aLast = theIsAlongU ? aU2 : aV2;
  const double aPeriod = aLast - aFirst, aNear = 1.e-7 * aPeriod;
  const double anOtherFirst = theIsAlongU ? aV1 : aU1, anOtherLast = theIsAlongU ? aV2 : aU2;
  const bool isOtherPeriodic = theIsAlongU ? theSurface->IsVPeriodic() : theSurface->IsUPeriodic();
  std::vector<double> anOthers = {anOtherFirst + 0.37 * (anOtherLast - anOtherFirst)};
  if (isOtherPeriodic)
  {
    anOthers.push_back(stepped(anOtherFirst, -1));
    anOthers.push_back(stepped(anOtherLast, 1));
  }
  ++theTally.myNbThings;
  const int aWrongBefore = theTally.myNbWrong;
  auto      at = [&](const double theT, const double theOther, gp_Pnt& theP, gp_Vec& theD) {
    gp_Vec aDU, aDV;
    theSurface->D1(theIsAlongU ? theT : theOther, theIsAlongU ? theOther : theT, theP, aDU, aDV);
    theD = theIsAlongU ? aDU : aDV;
  };
  for (const double anOther : anOthers)
  {
    // where the other direction is asked at its end too, the point is that of its start
    const double aRefOther = anOther == anOthers[0] ? anOther : anOtherFirst;
    gp_Pnt       aStart, aP;
    gp_Vec       aD[2], aDummy;
    at(aFirst, aRefOther, aStart, aDummy);
    at(aFirst + aNear, aRefOther, aP, aD[0]);
    at(aLast - aNear, aRefOther, aP, aD[1]);
    std::vector<double> aList = questions(aFirst, aLast);
    if (theIsGrid)
    {
      std::sort(aList.begin(), aList.end());
      const occ::handle<Geom_BSplineSurface> aSpline =
        occ::down_cast<Geom_BSplineSurface>(theSurface);
      NCollection_Array1<double> aParams(1, (int)aList.size()), aSingle(1, 1);
      for (int i = 0; i < (int)aList.size(); ++i)
      {
        aParams(i + 1) = aList[i];
      }
      aSingle(1) = anOther;
      GeomGridEval_BSplineSurface      aGrid(aSpline);
      const NCollection_Array2<gp_Pnt> aPnts =
        theIsAlongU ? aGrid.EvaluateGrid(aParams, aSingle) : aGrid.EvaluateGrid(aSingle, aParams);
      int k = 1;
      for (int i = aPnts.LowerRow(); i <= aPnts.UpperRow(); ++i)
      {
        for (int j = aPnts.LowerCol(); j <= aPnts.UpperCol(); ++j, ++k)
        {
          const double anOff = aPnts(i, j).Distance(aStart);
          theTally.ask(anOff <= 1.e-9 * theSize, anOff, "the grid's point", aParams(k));
        }
      }
      continue;
    }
    for (const double aT : aList)
    {
      for (int aWarm = 0; aWarm < 5; ++aWarm)
      {
        // the last one over a range wider than the period, as for the curves
        const double        aWide = aWarm == 4 ? 0.5 * aPeriod : 0.;
        GeomAdaptor_Surface anAdaptor(theSurface,
                                      theIsAlongU ? aU1 - aWide : aU1,
                                      theIsAlongU ? aU2 + aWide : aU2,
                                      theIsAlongU ? aV1 : aV1 - aWide,
                                      theIsAlongU ? aV2 : aV2 + aWide);
        const double        aWarmT = aWarm == 1   ? aFirst + 0.37 * aPeriod
                                     : aWarm == 2 ? aFirst + aNear
                                                  : aLast - aNear;
        if (aWarm != 0 && aWarm != 4)
        {
          anAdaptor.Value(theIsAlongU ? aWarmT : aRefOther, theIsAlongU ? aRefOther : aWarmT);
        }
        const double aU = theIsAlongU ? aT : anOther, aV = theIsAlongU ? anOther : aT;
        gp_Pnt       aQ = anAdaptor.Value(aU, aV);
        theTally.ask(aQ.Distance(aStart) <= 1.e-9 * theSize, aQ.Distance(aStart), "the point", aT);
        gp_Vec aDU, aDV;
        anAdaptor.D1(aU, aV, aQ, aDU, aDV);
        double     anOff = 0.;
        const bool isD1  = isEither(theIsAlongU ? aDU : aDV, aD[0], aD[1], anOff);
        theTally.ask(aQ.Distance(aStart) <= 1.e-9 * theSize && isD1,
                     std::max(anOff, aQ.Distance(aStart)),
                     "the derivative along",
                     aT);
      }
    }
  }
  theTally.myNbThingsWrong += theTally.myNbWrong > aWrongBefore;
}

occ::handle<Geom_BSplineCurve> randomCurve()
{
  const int                  aDegree = rndInt(1, 6), aNbKnots = rndInt(3, 8);
  NCollection_Array1<double> aKnots(1, aNbKnots);
  NCollection_Array1<int>    aMults(1, aNbKnots);
  int                        aNbPoles = 0;
  randomKnots(aDegree, aKnots, aMults, aNbPoles);
  NCollection_Array1<gp_Pnt> aPoles(1, aNbPoles);
  NCollection_Array1<double> aWeights(1, aNbPoles);
  const bool                 isRational = theUni(theGen) < 0.5;
  for (int i = 1; i <= aNbPoles; ++i)
  {
    const double anAngle = 2. * PI * (i - 1) / aNbPoles, aRadius = rnd(4., 6.);
    aPoles(i)   = gp_Pnt(aRadius * std::cos(anAngle), aRadius * std::sin(anAngle), rnd(-1., 1.));
    aWeights(i) = isRational ? rnd(0.5, 2.) : 1.;
  }
  return new Geom_BSplineCurve(aPoles, aWeights, aKnots, aMults, aDegree, true);
}

occ::handle<Geom2d_BSplineCurve> randomCurve2d()
{
  const int                  aDegree = rndInt(1, 6), aNbKnots = rndInt(3, 8);
  NCollection_Array1<double> aKnots(1, aNbKnots);
  NCollection_Array1<int>    aMults(1, aNbKnots);
  int                        aNbPoles = 0;
  randomKnots(aDegree, aKnots, aMults, aNbPoles);
  NCollection_Array1<gp_Pnt2d> aPoles(1, aNbPoles);
  NCollection_Array1<double>   aWeights(1, aNbPoles);
  const bool                   isRational = theUni(theGen) < 0.5;
  for (int i = 1; i <= aNbPoles; ++i)
  {
    const double anAngle = 2. * PI * (i - 1) / aNbPoles, aRadius = rnd(4., 6.);
    aPoles(i)   = gp_Pnt2d(aRadius * std::cos(anAngle), aRadius * std::sin(anAngle));
    aWeights(i) = isRational ? rnd(0.5, 2.) : 1.;
  }
  return new Geom2d_BSplineCurve(aPoles, aWeights, aKnots, aMults, aDegree, true);
}

//! a surface periodic along u, along v or along both
occ::handle<Geom_BSplineSurface> randomSurface(const bool theIsUPeriodic, const bool theIsVPeriodic)
{
  int                                     aDegree[2], aNbPoles[2];
  std::vector<NCollection_Array1<double>> aKnots;
  std::vector<NCollection_Array1<int>>    aMults;
  for (int d = 0; d < 2; ++d)
  {
    const bool isPeriodic = d == 0 ? theIsUPeriodic : theIsVPeriodic;
    aDegree[d]            = rndInt(1, 5);
    if (isPeriodic)
    {
      const int aNbKnots = rndInt(3, 6);
      aKnots.emplace_back(1, aNbKnots);
      aMults.emplace_back(1, aNbKnots);
      randomKnots(aDegree[d], aKnots[d], aMults[d], aNbPoles[d]);
    }
    else
    {
      // one piece, a Bezier's knots
      aKnots.emplace_back(1, 2);
      aMults.emplace_back(1, 2);
      aKnots[d](1) = rnd(-5., 5.);
      aKnots[d](2) = aKnots[d](1) + rnd(0.5, 5.);
      aMults[d](1) = aMults[d](2) = aDegree[d] + 1;
      aNbPoles[d]                 = aDegree[d] + 1;
    }
  }
  NCollection_Array2<gp_Pnt> aPoles(1, aNbPoles[0], 1, aNbPoles[1]);
  NCollection_Array2<double> aWeights(1, aNbPoles[0], 1, aNbPoles[1]);
  const bool                 isRational = theUni(theGen) < 0.5;
  for (int i = 1; i <= aNbPoles[0]; ++i)
  {
    for (int j = 1; j <= aNbPoles[1]; ++j)
    {
      // a torus roughly, so that the poles go round along a periodic direction
      const double aU = 2. * PI * (i - 1) / aNbPoles[0], aV = 2. * PI * (j - 1) / aNbPoles[1];
      const double aBig = rnd(9., 11.), aSmall = rnd(2., 3.);
      aPoles(i, j)   = gp_Pnt((aBig + aSmall * std::cos(aV)) * std::cos(aU),
                            (aBig + aSmall * std::cos(aV)) * std::sin(aU),
                            aSmall * std::sin(aV));
      aWeights(i, j) = isRational ? rnd(0.5, 2.) : 1.;
    }
  }
  return new Geom_BSplineSurface(aPoles,
                                 aWeights,
                                 aKnots[0],
                                 aKnots[1],
                                 aMults[0],
                                 aMults[1],
                                 aDegree[0],
                                 aDegree[1],
                                 theIsUPeriodic,
                                 theIsVPeriodic);
}

//! the outline of a slot, two sides 10 long and two half circles of radius 2.3, as one BSpline
//! made smooth in its parameter: degree 5, 24 poles, 7 knots of multiplicity 4, periodic
occ::handle<Geom_BSplineCurve> slotOutline()
{
  const double            aHalf = 5., aRadius = 2.3;
  const gp_Dir            anUp(0., 0., 1.);
  occ::handle<Geom_Curve> aParts[4];
  aParts[0] = new Geom_TrimmedCurve(new Geom_Line(gp_Pnt(-aHalf, -aRadius, 1.), gp_Dir(1., 0., 0.)),
                                    0.,
                                    2. * aHalf);
  aParts[1] = new Geom_TrimmedCurve(
    new Geom_Circle(gp_Ax2(gp_Pnt(aHalf, 0., 1.), anUp, gp_Dir(1., 0., 0.)), aRadius),
    -0.5 * PI,
    0.5 * PI);
  aParts[2] = new Geom_TrimmedCurve(new Geom_Line(gp_Pnt(aHalf, aRadius, 1.), gp_Dir(-1., 0., 0.)),
                                    0.,
                                    2. * aHalf);
  aParts[3] = new Geom_TrimmedCurve(
    new Geom_Circle(gp_Ax2(gp_Pnt(-aHalf, 0., 1.), anUp, gp_Dir(1., 0., 0.)), aRadius),
    0.5 * PI,
    1.5 * PI);
  GeomConvert_CompCurveToBSplineCurve aJoin;
  for (int i = 0; i < 4; ++i)
  {
    if (!aJoin.Add(occ::down_cast<Geom_BoundedCurve>(aParts[i]), 1.e-7, true))
    {
      return occ::handle<Geom_BSplineCurve>();
    }
  }
  occ::handle<Geom_BSplineCurve> anOutline = aJoin.BSplineCurve();
  GeomConvert::C0BSplineToC1BSplineCurve(anOutline, 1.e-7, 1.e-7);
  return anOutline;
}

double sizeOf(const occ::handle<Geom_BSplineSurface>& theSurface)
{
  double aSize = 1.;
  for (int i = 1; i <= theSurface->NbUPoles(); ++i)
  {
    for (int j = 1; j <= theSurface->NbVPoles(); ++j)
    {
      aSize = std::max(aSize, theSurface->Pole(i, j).Distance(gp::Origin()));
    }
  }
  return aSize;
}
} // namespace

int main(int theArgc, char** theArgv)
{
  const int aNbCurves   = theArgc > 1 ? std::atoi(theArgv[1]) : 5000;
  const int aNbSurfaces = theArgc > 2 ? std::atoi(theArgv[2]) : 600;

  enum
  {
    Curve,
    Curve2d,
    CurveCache,
    CurveGrid,
    Curve2dGrid,
    Slot,
    Extrusion,
    Revolution,
    SurfaceU,
    SurfaceV,
    SurfaceBoth,
    SurfaceGrid,
    NbKinds
  };

  const char* aNames[NbKinds] = {"curves in space, the adaptor",
                                 "curves in the plane, the adaptor",
                                 "curves in space, the cache by itself",
                                 "curves in space, the grid",
                                 "curves in the plane, the grid",
                                 "the slot's outline, its knots scaled and shifted",
                                 "a periodic curve pushed along a line",
                                 "a periodic curve turned about an axis",
                                 "surfaces periodic along u",
                                 "surfaces periodic along v",
                                 "surfaces periodic along both",
                                 "surfaces periodic along both, the grid"};
  theTallies.resize(NbKinds);
  for (int i = 0; i < NbKinds; ++i)
  {
    theTallies[i].myName = aNames[i];
  }
  for (int i = 0; i < aNbCurves; ++i)
  {
    try
    {
      const occ::handle<Geom_BSplineCurve> aCurve = randomCurve();
      askCurve<Geom_BSplineCurve, GeomAdaptor_Curve, gp_Pnt, gp_Vec>(theTallies[Curve], aCurve);
      askCache(theTallies[CurveCache], aCurve);
      askGrid<Geom_BSplineCurve, GeomGridEval_BSplineCurve, gp_Pnt>(theTallies[CurveGrid], aCurve);
      if (i % 10 == 0)
      {
        const double aSize = 20.;
        askSurface(theTallies[Extrusion],
                   new Geom_SurfaceOfLinearExtrusion(aCurve, gp_Dir(0., 0., 1.)),
                   true,
                   aSize);
        askSurface(
          theTallies[Revolution],
          new Geom_SurfaceOfRevolution(aCurve, gp_Ax1(gp_Pnt(30., 0., 0.), gp_Dir(0., 1., 0.))),
          false,
          50.);
      }
      const occ::handle<Geom2d_BSplineCurve> aCurve2d = randomCurve2d();
      askCurve<Geom2d_BSplineCurve, Geom2dAdaptor_Curve, gp_Pnt2d, gp_Vec2d>(theTallies[Curve2d],
                                                                             aCurve2d);
      askGrid<Geom2d_BSplineCurve, Geom2dGridEval_BSplineCurve, gp_Pnt2d>(theTallies[Curve2dGrid],
                                                                          aCurve2d);
    }
    catch (Standard_Failure const&)
    {
      ++theNbSkipped;
    }
  }
  const occ::handle<Geom_BSplineCurve> anOutline = slotOutline();
  for (int i = 0; i < aNbCurves && !anOutline.IsNull(); ++i)
  {
    occ::handle<Geom_BSplineCurve> aCurve = occ::down_cast<Geom_BSplineCurve>(anOutline->Copy());
    const double aScale = i == 0 ? 1. : rnd(0.1, 10.), aShift = i == 0 ? 0. : rnd(-20., 20.);
    NCollection_Array1<double> aKnots(1, aCurve->NbKnots());
    for (int k = 1; k <= aCurve->NbKnots(); ++k)
    {
      aKnots(k) = aCurve->Knot(k) * aScale + aShift;
    }
    aCurve->SetKnots(aKnots);
    askCurve<Geom_BSplineCurve, GeomAdaptor_Curve, gp_Pnt, gp_Vec>(theTallies[Slot], aCurve);
  }
  for (int i = 0; i < aNbSurfaces; ++i)
  {
    try
    {
      occ::handle<Geom_BSplineSurface> aSurface = randomSurface(true, false);
      askSurface(theTallies[SurfaceU], aSurface, true, sizeOf(aSurface));
      aSurface = randomSurface(false, true);
      askSurface(theTallies[SurfaceV], aSurface, false, sizeOf(aSurface));
      aSurface = randomSurface(true, true);
      askSurface(theTallies[SurfaceBoth], aSurface, true, sizeOf(aSurface));
      askSurface(theTallies[SurfaceBoth], aSurface, false, sizeOf(aSurface));
      askSurface(theTallies[SurfaceGrid], aSurface, true, sizeOf(aSurface), true);
      askSurface(theTallies[SurfaceGrid], aSurface, false, sizeOf(aSurface), true);
    }
    catch (Standard_Failure const&)
    {
      ++theNbSkipped;
    }
  }
  int aNbWrong = 0;
  for (const Tally& aTally : theTallies)
  {
    std::printf("%-50s %s  %d made, %d with a wrong answer; %d questions, %d wrong",
                aTally.myName.c_str(),
                aTally.myNbWrong == 0 ? "PASS" : "FAIL",
                aTally.myNbThings,
                aTally.myNbThingsWrong,
                aTally.myNbAsked,
                aTally.myNbWrong);
    if (aTally.myNbWrong != 0)
    {
      std::printf(", the worst off by %.6g", aTally.myWorst);
    }
    std::printf("\n");
    aNbWrong += aTally.myNbWrong;
  }
  std::printf("not made, the constructor refusing: %d\n", theNbSkipped);
  if (anOutline.IsNull() || theNbSkipped * 4 > aNbCurves + aNbSurfaces)
  {
    std::printf("FAIL  too few of the cases were made\n");
    return 1;
  }
  return aNbWrong == 0 ? 0 : 1;
}
