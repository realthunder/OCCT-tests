// read_without_memory: a shape whose curve does not fit in the memory there
// is, read from a BREP file, text and binary. See ../README.md.
//
// Standard::AllocateOptimal() throws Standard_OutOfMemory where there is no
// memory, as Allocate() does. The shape readers caught it with every other
// Standard_Failure: the text reader gave a null curve and read on, the
// binary one threw a plain Standard_Failure in its place, and the caller
// could not tell a file it cannot read from a machine that is full. They let
// it through now.
//
// An edge on a B-spline of two million poles is written both ways with all
// the memory there is, then read in a child process whose address space is
// bound to what it has at that moment and a little more -- far less than the
// poles take. Wanted: Standard_OutOfMemory out of BRepTools::Read and out of
// BinTools::Read, and the whole file read where nothing is bound. The text is
// also read from a stream of the caller's whose locale writes a comma for the
// decimal point: the reader puts the classic locale on it, and after the
// throw the stream must have the caller's again.
//
// Linux only: the bound is RLIMIT_AS, which macOS does not keep, and the
// child is a fork.
//
// Build (OCCT install prefix O):
//   c++ -std=c++17 -w -I$O/include/opencascade read_without_memory.cpp \
//     -L$O/lib -Wl,-rpath,$O/lib -lTKTopAlgo -lTKBRep -lTKGeomBase -lTKG3d -lTKG2d \
//     -lTKMath -lTKernel -o read_without_memory
// Run: ./read_without_memory <dir>   (exit 0 when every case passes)
//   <dir> gets the two files, about 60 and 50 MB; they are removed again.
#include <BRepBuilderAPI_MakeEdge.hxx>
#include <BRepTools.hxx>
#include <BRep_Builder.hxx>
#include <BRep_Tool.hxx>
#include <BinTools.hxx>
#include <Geom_BSplineCurve.hxx>
#include <NCollection_Array1.hxx>
#include <Standard_Failure.hxx>
#include <Standard_OutOfMemory.hxx>
#include <TopExp_Explorer.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Edge.hxx>
#include <TopoDS_Shape.hxx>
#include <gp_Pnt.hxx>

#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <locale>
#include <new>
#include <string>

#include <sys/resource.h>
#include <sys/wait.h>
#include <unistd.h>

static const int THE_NB_POLES = 2000000;

// What reading ended in, as the child's exit status.
enum Outcome
{
  Outcome_Read     = 0, // the edge and its curve, every pole
  Outcome_NoMemory = 3, // Standard_OutOfMemory
  Outcome_Failure  = 4, // another Standard_Failure
  Outcome_BadAlloc = 5, // std::bad_alloc
  Outcome_Short    = 6, // "read", and the curve is not there or not whole
  Outcome_Other    = 7,
  Outcome_Locale   = 8 // Standard_OutOfMemory, and the stream left with the reader's locale
};

// How the file is read.
enum Way
{
  Way_Text,   // BRepTools::Read() of a file
  Way_Binary, // BinTools::Read() of a file
  Way_Stream  // BRepTools::Read() of a stream whose locale has a comma
};

// A locale that is not the classic one, whatever the machine has installed.
struct CommaPoint : std::numpunct<char>
{
  char do_decimal_point() const override { return ','; }
};

static bool hasComma(const std::istream& theStream)
{
  return std::use_facet<std::numpunct<char>>(theStream.getloc()).decimal_point() == ',';
}

static const char* nameOf(const int theOutcome)
{
  switch (theOutcome)
  {
    case Outcome_Read:
      return "read whole";
    case Outcome_NoMemory:
      return "Standard_OutOfMemory";
    case Outcome_Failure:
      return "another Standard_Failure";
    case Outcome_BadAlloc:
      return "std::bad_alloc";
    case Outcome_Short:
      return "said read, the curve not there";
    case Outcome_Locale:
      return "Standard_OutOfMemory, the stream's locale not given back";
    default:
      return "something else";
  }
}

// The address space this process has now, in bytes (Linux: /proc/self/statm).
static long addressSpace()
{
  long  aPages = 0;
  FILE* aFile  = std::fopen("/proc/self/statm", "r");
  if (aFile != nullptr)
  {
    if (std::fscanf(aFile, "%ld", &aPages) != 1)
    {
      aPages = 0;
    }
    std::fclose(aFile);
  }
  return aPages * sysconf(_SC_PAGESIZE);
}

static int readIt(const std::string& thePath, const Way theWay)
{
  std::ifstream aStream;
  if (theWay == Way_Stream)
  {
    aStream.open(thePath.c_str());
    aStream.imbue(std::locale(std::locale::classic(), new CommaPoint));
  }
  try
  {
    TopoDS_Shape aShape;
    bool         isRead = false;
    if (theWay == Way_Binary)
    {
      isRead = BinTools::Read(aShape, thePath.c_str());
    }
    else if (theWay == Way_Stream)
    {
      BRep_Builder aBuilder;
      BRepTools::Read(aShape, aStream, aBuilder);
      isRead = hasComma(aStream);
    }
    else
    {
      BRep_Builder aBuilder;
      isRead = BRepTools::Read(aShape, thePath.c_str(), aBuilder);
    }
    TopExp_Explorer anExp(aShape, TopAbs_EDGE);
    if (!isRead || !anExp.More())
    {
      return Outcome_Short;
    }
    double                          aFirst = 0., aLast = 0.;
    const Handle(Geom_BSplineCurve) aCurve = Handle(Geom_BSplineCurve)::DownCast(
      BRep_Tool::Curve(TopoDS::Edge(anExp.Current()), aFirst, aLast));
    return !aCurve.IsNull() && aCurve->NbPoles() == THE_NB_POLES ? Outcome_Read : Outcome_Short;
  }
  catch (Standard_OutOfMemory const&)
  {
    return theWay == Way_Stream && !hasComma(aStream) ? Outcome_Locale : Outcome_NoMemory;
  }
  catch (Standard_Failure const&)
  {
    return Outcome_Failure;
  }
  catch (std::bad_alloc const&)
  {
    return Outcome_BadAlloc;
  }
  catch (...)
  {
    return Outcome_Other;
  }
}

// Reads in a child; theExtraMB < 0: no bound.
static int readInChild(const std::string& thePath, const Way theWay, const int theExtraMB)
{
  std::fflush(stdout);
  const pid_t aChild = fork();
  if (aChild == 0)
  {
    if (theExtraMB >= 0)
    {
      rlimit aLimit;
      aLimit.rlim_cur = aLimit.rlim_max = addressSpace() + long(theExtraMB) * 1024 * 1024;
      setrlimit(RLIMIT_AS, &aLimit);
    }
    _exit(readIt(thePath, theWay));
  }
  int aStatus = 0;
  waitpid(aChild, &aStatus, 0);
  return WIFEXITED(aStatus) ? WEXITSTATUS(aStatus) : Outcome_Other;
}

int main(int argc, char** argv)
{
  if (argc < 2)
  {
    std::printf("usage: %s <dir>\n", argv[0]);
    return 2;
  }
  const std::string aText   = std::string(argv[1]) + "/two_million_poles.brep";
  const std::string aBinary = std::string(argv[1]) + "/two_million_poles.bin";
  {
    NCollection_Array1<gp_Pnt> aPoles(1, THE_NB_POLES);
    NCollection_Array1<double> aKnots(1, THE_NB_POLES);
    NCollection_Array1<int>    aMults(1, THE_NB_POLES);
    for (int i = 1; i <= THE_NB_POLES; ++i)
    {
      aPoles(i) = gp_Pnt(i * 0.001, (i % 2) * 0.001, 0.);
      aKnots(i) = i - 1.;
      aMults(i) = i == 1 || i == THE_NB_POLES ? 2 : 1;
    }
    const Handle(Geom_BSplineCurve) aCurve = new Geom_BSplineCurve(aPoles, aKnots, aMults, 1);
    const TopoDS_Edge               anEdge = BRepBuilderAPI_MakeEdge(aCurve).Edge();
    if (!BRepTools::Write(anEdge, aText.c_str()) || !BinTools::Write(anEdge, aBinary.c_str()))
    {
      std::printf("could not write into %s\n", argv[1]);
      return 2;
    }
  }
  int  aNbFailed = 0;
  auto check     = [&](const char*        theName,
                   const std::string& thePath,
                   const Way          theWay,
                   const int          theExtraMB,
                   const int          theWant) {
    const int  aGot = readInChild(thePath, theWay, theExtraMB);
    const bool isOk = aGot == theWant;
    std::printf("%-44s %s  %s\n", theName, isOk ? "PASS" : "FAIL", nameOf(aGot));
    aNbFailed += isOk ? 0 : 1;
  };
  check("text, no bound", aText, Way_Text, -1, Outcome_Read);
  check("binary, no bound", aBinary, Way_Binary, -1, Outcome_Read);
  check("text from a stream, no bound", aText, Way_Stream, -1, Outcome_Read);
  check("text, 24 MB more than it has", aText, Way_Text, 24, Outcome_NoMemory);
  check("binary, 24 MB more than it has", aBinary, Way_Binary, 24, Outcome_NoMemory);
  check("text from a stream, 24 MB more than it has", aText, Way_Stream, 24, Outcome_NoMemory);
  std::remove(aText.c_str());
  std::remove(aBinary.c_str());
  std::printf("---\nsummary: %s\n", aNbFailed == 0 ? "PASS" : "FAIL");
  return aNbFailed == 0 ? 0 : 1;
}
