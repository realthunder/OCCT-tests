// local13: a STEP file with a dimension it gives no value for, read and
// written again, is refused. See ../README.md. The reader keeps such a
// dimension without its type; the writer took one without a type for a
// location and made up a value of 0 for it: DIMENSIONAL_LOCATION('',$,#a,$)
// for a size ("Null Reference", IFSelect_RetError, the whole file refused),
// and quietly a nameless location of 0 mm for a location.
//
// The file beside this one has a distance of 20 on two faces, and on the
// same faces a diameter and a distance without a value. Reads the file
// given, writes it as AP242, reads that, and lists the dimensions of both
// ("-": no type and no value).
//
// Build (Linux or macOS, OCCT install prefix O):
//   g++ -std=c++17 -w -I$O/include/opencascade local13_step_valueless_dimension.cpp \
//     -L$O/lib -Wl,--enable-new-dtags,-rpath,$O/lib -lTKDESTEP -lTKXCAF -lTKLCAF -lTKCAF \
//     -lTKCDF -lTKXSBase -lTKShHealing -lTKPrim -lTKTopAlgo -lTKBRep -lTKGeomAlgo \
//     -lTKGeomBase -lTKG3d -lTKG2d -lTKMath -lTKernel -o local13_step_valueless_dimension
// Run: ./local13_step_valueless_dimension local13_step_valueless_dimension.step out.step
//   (exit 0 when the file is written and has the dimensions with a value, and
//   no other). NIST's CTC-01 (nist_ctc_01_asme1_ap242-e1.stp, in ThunderealCAD's
//   src/Mod/PMI/PMITests/data) has four without: 18 read, 14 written.
#include <DESTEP_Parameters.hxx>
#include <IFSelect_ReturnStatus.hxx>
#include <Interface_Check.hxx>
#include <Interface_CheckIterator.hxx>
#include <NCollection_Sequence.hxx>
#include <STEPCAFControl_Reader.hxx>
#include <STEPCAFControl_Writer.hxx>
#include <TDF_Label.hxx>
#include <TDocStd_Document.hxx>
#include <Transfer_FinderProcess.hxx>
#include <XCAFDimTolObjects_DimensionObject.hxx>
#include <XCAFDoc_DimTolTool.hxx>
#include <XCAFDoc_Dimension.hxx>
#include <XCAFDoc_DocumentTool.hxx>
#include <XSControl_TransferWriter.hxx>
#include <XSControl_WorkSession.hxx>

#include <algorithm>
#include <cstdio>
#include <string>
#include <vector>

static bool dimensions(const char* path, Handle(TDocStd_Document)& doc, std::vector<std::string>& found)
{
    doc = new TDocStd_Document("BinXCAF");
    STEPCAFControl_Reader reader;
    reader.SetGDTMode(true);
    if (reader.ReadFile(path) != IFSelect_RetDone || !reader.Transfer(doc)) {
        return false;
    }
    NCollection_Sequence<TDF_Label> labels;
    XCAFDoc_DocumentTool::DimTolTool(doc->Main())->GetDimensionLabels(labels);
    for (int i = 1; i <= labels.Length(); ++i) {
        Handle(XCAFDoc_Dimension) attribute;
        if (!labels(i).FindAttribute(XCAFDoc_Dimension::GetID(), attribute)) {
            continue;
        }
        const Handle(XCAFDimTolObjects_DimensionObject) object = attribute->GetObject();
        const bool nothing = object->GetType() == XCAFDimTolObjects_DimensionType_Location_None
            && object->GetValues().IsNull();
        char line[80];
        std::snprintf(line, sizeof line, "type %d, %.6f", int(object->GetType()), object->GetValue());
        found.push_back(nothing ? "-" : line);
    }
    std::sort(found.begin(), found.end());
    return true;
}

int main(int argc, char** argv)
{
    const char* in = argc > 1 ? argv[1] : "local13_step_valueless_dimension.step";
    const char* out = argc > 2 ? argv[2] : "local13_out.step";
    Handle(TDocStd_Document) doc, again;
    std::vector<std::string> before, after;
    if (!dimensions(in, doc, before)) {
        std::printf("%s: not read\n", in);
        return 2;
    }
    DESTEP_Parameters parameters;
    parameters.WriteSchema = DESTEP_Parameters::WriteMode_StepSchema_AP242DIS;
    STEPCAFControl_Writer writer;
    writer.SetDimTolMode(true);
    const bool transferred = writer.Transfer(doc, parameters, STEPControl_AsIs);
    Interface_CheckIterator checks =
        writer.ChangeWriter().WS()->TransferWriter()->FinderProcess()->CheckList(false);
    for (checks.Start(); checks.More(); checks.Next()) {
        for (int i = 1; i <= checks.Value()->NbWarnings(); ++i) {
            std::printf("warning: %s\n", checks.Value()->CWarning(i));
        }
    }
    const IFSelect_ReturnStatus written = writer.Write(out);
    dimensions(out, again, after);
    for (const std::string& line : before) {
        std::printf("read      %s\n", line.c_str());
    }
    for (const std::string& line : after) {
        std::printf("read back %s\n", line.c_str());
    }
    before.erase(std::remove(before.begin(), before.end(), "-"), before.end());
    const bool ok = transferred && written == IFSelect_RetDone && before == after;
    std::printf("write %s, %d dimensions due, %d there: %s\n",
                written == IFSelect_RetDone ? "done" : "REFUSED",
                int(before.size()),
                int(after.size()),
                ok ? "ok" : "WRONG");
    return ok ? 0 : 1;
}
