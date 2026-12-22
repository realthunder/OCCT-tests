// local12: a STEP file with a parameter missing in a dimension's records
// takes the program down. See ../README.md. The file beside this one, an
// angle of 120 deg with its number of decimals (local10 writes it), is read
// as it is and with one parameter blanked ("$") at a time:
//   the value's list of qualifiers (StepShape_QualifiedRepresentationItem::
//     NbQualifiers() took the length of a null list),
//   the value's name (STEPCAFControl_Reader searched it for "upper"),
//   the unit's conversion factor (STEPConstruct_UnitContext::ComputeFactors),
//   the dimension's name (STEPCAFControl_GDTProperty::GetDimType).
// Each read runs in a process of its own, so that a crash is one line here.
//
// Build (Linux or macOS, OCCT install prefix O):
//   g++ -std=c++17 -w -I$O/include/opencascade local12_step_damaged_dimension.cpp \
//     -L$O/lib -Wl,--enable-new-dtags,-rpath,$O/lib -lTKDESTEP -lTKXCAF -lTKLCAF -lTKCAF \
//     -lTKCDF -lTKXSBase -lTKShHealing -lTKPrim -lTKTopAlgo -lTKBRep -lTKGeomAlgo \
//     -lTKGeomBase -lTKG3d -lTKG2d -lTKMath -lTKernel -o local12_step_damaged_dimension
// Run: ./local12_step_damaged_dimension local12_step_damaged_dimension.step
//   (exit 0 when every case passes; before the fix: 4 of 5 crash)
#include <IFSelect_ReturnStatus.hxx>
#include <NCollection_Sequence.hxx>
#include <STEPCAFControl_Reader.hxx>
#include <TDF_Label.hxx>
#include <TDocStd_Document.hxx>
#include <XCAFDoc_DimTolTool.hxx>
#include <XCAFDoc_DocumentTool.hxx>

#include <sys/wait.h>
#include <unistd.h>

#include <algorithm>
#include <cstdio>
#include <fstream>
#include <regex>
#include <sstream>
#include <string>

// 0 when the file is read and its one dimension is there
static int readOne(const std::string& text)
{
    STEPCAFControl_Reader reader;
    reader.SetGDTMode(true);
    std::istringstream in(text);
    Handle(TDocStd_Document) doc = new TDocStd_Document("BinXCAF");
    if (reader.ReadStream("local12", in) != IFSelect_RetDone || !reader.Transfer(doc)) {
        return 1;
    }
    NCollection_Sequence<TDF_Label> labels;
    XCAFDoc_DocumentTool::DimTolTool(doc->Main())->GetDimensionLabels(labels);
    return labels.Length() == 1 ? 0 : 2;
}

int main(int argc, char** argv)
{
    std::ifstream in(argc > 1 ? argv[1] : "local12_step_damaged_dimension.step");
    std::stringstream all;
    all << in.rdbuf();
    std::string text = all.str();
    text.erase(std::remove(text.begin(), text.end(), '\n'), text.end());

    const char* cases[][2] = {
        {"as it is", ""},
        {"no list of qualifiers", "(QUALIFIED_REPRESENTATION_ITEM\\s*\\()\\s*\\([^)]*\\)"},
        {"no name of the value", "([^_]REPRESENTATION_ITEM\\s*\\()\\s*'nominal value'"},
        {"no conversion factor", "(CONVERSION_BASED_UNIT\\s*\\(\\s*'DEGREE'\\s*,)\\s*#\\d+"},
        {"no name of the dimension", "(ANGULAR_LOCATION\\s*\\()\\s*'angle'"},
    };
    int wrong = 0;
    for (const auto& c : cases) {
        const std::string damaged =
            *c[1] ? std::regex_replace(text, std::regex(c[1]), "$1$$") : text;
        std::string result = "nothing to blank";
        if (!*c[1] || damaged != text) {
            std::fflush(stdout);
            const pid_t child = fork();
            if (child == 0) {
                std::freopen("/dev/null", "w", stdout);
                _exit(readOne(damaged));
            }
            int status = 0;
            waitpid(child, &status, 0);
            result = WIFSIGNALED(status) ? "CRASH, signal " + std::to_string(WTERMSIG(status))
                : WEXITSTATUS(status) == 0 ? "ok"
                                           : "not read";
        }
        wrong += result == "ok" ? 0 : 1;
        std::printf("%-26s %s\n", c[0], result.c_str());
    }
    std::printf("%d wrong\n", wrong);
    return wrong ? 1 : 0;
}
