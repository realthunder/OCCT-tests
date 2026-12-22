// local11: STEPCAFControl_Writer writes every angular dimension's
// angle_selection as .EQUAL. See ../README.md. Both of its angular branches
// (ANGULAR_LOCATION and ANGULAR_SIZE) ask HasQualifier(), the maximum /
// minimum / average of a dimension's value, where they mean
// HasAngularQualifier(), the small / large / equal of an angle: with no
// maximum or minimum set, the angular qualifier is never looked at.
//
// For each of the two dimension types, a wedge whose two faces meet at 60
// deg, with an angular dimension of each qualifier (none, small, large,
// equal) and a tolerance of 0.5, written as AP242 and read back. Prints what was
// set, the enumeration in the file, what the reader gives, and the value.
// The last case of each type sets a maximum too, which hid the defect.
//
// Build (Linux, OCCT install prefix O):
//   g++ -std=c++17 -w -I$O/include/opencascade local11_step_angular_qualifier.cpp \
//     -L$O/lib -Wl,--enable-new-dtags,-rpath,$O/lib -lTKDESTEP -lTKXCAF -lTKLCAF -lTKCAF \
//     -lTKCDF -lTKXSBase -lTKShHealing -lTKPrim -lTKTopAlgo -lTKBRep -lTKGeomAlgo \
//     -lTKGeomBase -lTKG3d -lTKG2d -lTKMath -lTKernel -o local11_step_angular_qualifier
// Run: ./local11_step_angular_qualifier <dir>   (exit 0 when every case passes)
//   before the fix: small and large come back equal, 4 of 10 wrong.
#include <BRepBuilderAPI_MakeFace.hxx>
#include <BRepBuilderAPI_MakePolygon.hxx>
#include <BRepPrimAPI_MakePrism.hxx>
#include <DESTEP_Parameters.hxx>
#include <IFSelect_ReturnStatus.hxx>
#include <NCollection_Sequence.hxx>
#include <STEPCAFControl_Reader.hxx>
#include <STEPCAFControl_Writer.hxx>
#include <TDF_Label.hxx>
#include <TDocStd_Document.hxx>
#include <TopExp.hxx>
#include <TopTools_IndexedMapOfShape.hxx>
#include <TopoDS_Shape.hxx>
#include <XCAFApp_Application.hxx>
#include <XCAFDimTolObjects_DimensionObject.hxx>
#include <XCAFDoc_DimTolTool.hxx>
#include <XCAFDoc_Dimension.hxx>
#include <XCAFDoc_DocumentTool.hxx>
#include <XCAFDoc_ShapeTool.hxx>
#include <gp_Pnt.hxx>
#include <gp_Vec.hxx>

#include <cmath>
#include <cstdio>
#include <fstream>
#include <sstream>
#include <string>

struct Case
{
    XCAFDimTolObjects_AngularQualifier qualifier;
    const char* name;      // of the qualifier
    const char* inFile;    // the angle_selection due
    XCAFDimTolObjects_AngularQualifier back;
    bool maximum;
};

static const char* nameOf(XCAFDimTolObjects_AngularQualifier q)
{
    switch (q) {
        case XCAFDimTolObjects_AngularQualifier_Small:
            return "small";
        case XCAFDimTolObjects_AngularQualifier_Large:
            return "large";
        case XCAFDimTolObjects_AngularQualifier_Equal:
            return "equal";
        default:
            return "none";
    }
}

static Handle(TDocStd_Document) newDocument()
{
    Handle(TDocStd_Document) doc;
    XCAFApp_Application::GetApplication()->NewDocument("MDTV-XCAF", doc);
    return doc;
}

// The angle_selection of the file's one angular dimension, dots and all
static std::string selectionInFile(const std::string& path, const std::string& entity)
{
    std::ifstream in(path);
    std::stringstream all;
    all << in.rdbuf();
    std::string text = all.str();
    size_t at = text.find("=" + entity + "(");
    if (at == std::string::npos) {
        at = text.find("= " + entity + "(");
    }
    if (at == std::string::npos) {
        return "no " + entity;
    }
    std::string record = text.substr(at, text.find(';', at) - at);
    for (const char* word : {".SMALL.", ".LARGE.", ".EQUAL."}) {
        if (record.find(word) != std::string::npos) {
            return word;
        }
    }
    return "none";
}

static bool run(const std::string& dir, XCAFDimTolObjects_DimensionType type, const Case& c)
{
    const bool isSize = type == XCAFDimTolObjects_DimensionType_Size_Angular;
    const double angle = 60.0;

    // A triangular prism, 60 deg at the origin; faces 1 and 3 are its sides there
    const double h = 10.0 * std::sqrt(3.0);
    TopoDS_Shape shape =
        BRepPrimAPI_MakePrism(
            BRepBuilderAPI_MakeFace(
                BRepBuilderAPI_MakePolygon(gp_Pnt(0, 0, 0), gp_Pnt(20, 0, 0), gp_Pnt(10, h, 0), true)
                    .Wire())
                .Face(),
            gp_Vec(0, 0, 5))
            .Shape();
    TopTools_IndexedMapOfShape faces;
    TopExp::MapShapes(shape, TopAbs_FACE, faces);

    Handle(TDocStd_Document) doc = newDocument();
    Handle(XCAFDoc_ShapeTool) shapes = XCAFDoc_DocumentTool::ShapeTool(doc->Main());
    Handle(XCAFDoc_DimTolTool) dims = XCAFDoc_DocumentTool::DimTolTool(doc->Main());
    TDF_Label part = shapes->AddShape(shape, false);
    NCollection_Sequence<TDF_Label> first, second;
    first.Append(shapes->AddSubShape(part, faces(1)));
    if (!isSize) {
        second.Append(shapes->AddSubShape(part, faces(3)));
    }
    TDF_Label label = dims->AddDimension();
    dims->SetDimension(first, second, label);
    Handle(XCAFDimTolObjects_DimensionObject) object = new XCAFDimTolObjects_DimensionObject();
    object->SetType(type);
    object->SetValue(angle);
    // With a tolerance: an angle without one was not written whole (local10)
    object->SetUpperTolValue(0.5);
    object->SetLowerTolValue(0.5);
    object->SetAngularQualifier(c.qualifier);
    if (c.maximum) {
        object->SetQualifier(XCAFDimTolObjects_DimensionQualifier_Max);
    }
    Handle(XCAFDoc_Dimension) attribute;
    label.FindAttribute(XCAFDoc_Dimension::GetID(), attribute);
    attribute->SetObject(object);

    const std::string path = dir + "/local11_" + (isSize ? "size_" : "location_") + c.name
        + (c.maximum ? "_max" : "") + ".step";
    // Dimensions are written as such in AP242 only
    DESTEP_Parameters parameters;
    parameters.WriteSchema = DESTEP_Parameters::WriteMode_StepSchema_AP242DIS;
    STEPCAFControl_Writer writer;
    writer.SetDimTolMode(true);
    const bool transferred = writer.Transfer(doc, parameters, STEPControl_AsIs);
    const IFSelect_ReturnStatus written = writer.Write(path.c_str());
    if (!transferred || written != IFSelect_RetDone) {
        std::printf("%s: NOT WRITTEN, transfer %d, write %d\n", path.c_str(), transferred, written);
        return false;
    }
    const std::string selection =
        selectionInFile(path, isSize ? "ANGULAR_SIZE" : "ANGULAR_LOCATION");

    STEPCAFControl_Reader reader;
    reader.SetGDTMode(true);
    Handle(TDocStd_Document) again = newDocument();
    if (reader.ReadFile(path.c_str()) != IFSelect_RetDone || !reader.Transfer(again)) {
        std::printf("%s: NOT READ\n", path.c_str());
        return false;
    }
    NCollection_Sequence<TDF_Label> labels;
    XCAFDoc_DocumentTool::DimTolTool(again->Main())->GetDimensionLabels(labels);
    Handle(XCAFDoc_Dimension) read;
    if (labels.Length() != 1 || !labels(1).FindAttribute(XCAFDoc_Dimension::GetID(), read)) {
        std::printf("%s: %d dimensions read\n", path.c_str(), labels.Length());
        return false;
    }
    Handle(XCAFDimTolObjects_DimensionObject) got = read->GetObject();
    const bool ok = selection == c.inFile && got->GetAngularQualifier() == c.back
        && got->GetType() == type && std::abs(got->GetValue() - angle) < 1e-9;
    std::printf("%-8s set %-5s%-4s in the file %-8s read %-5s value %.6f  %s\n",
                isSize ? "size" : "location",
                c.name,
                c.maximum ? "+max" : "",
                selection.c_str(),
                nameOf(got->GetAngularQualifier()),
                got->GetValue(),
                ok ? "ok" : "WRONG");
    return ok;
}

int main(int argc, char** argv)
{
    const std::string dir = argc > 1 ? argv[1] : ".";
    // STEP has no "none": angle_selection is not optional, and equal is what
    // the writer has always put for it
    const Case cases[] = {
        {XCAFDimTolObjects_AngularQualifier_None, "none", ".EQUAL.",
         XCAFDimTolObjects_AngularQualifier_Equal, false},
        {XCAFDimTolObjects_AngularQualifier_Small, "small", ".SMALL.",
         XCAFDimTolObjects_AngularQualifier_Small, false},
        {XCAFDimTolObjects_AngularQualifier_Large, "large", ".LARGE.",
         XCAFDimTolObjects_AngularQualifier_Large, false},
        {XCAFDimTolObjects_AngularQualifier_Equal, "equal", ".EQUAL.",
         XCAFDimTolObjects_AngularQualifier_Equal, false},
        {XCAFDimTolObjects_AngularQualifier_Small, "small", ".SMALL.",
         XCAFDimTolObjects_AngularQualifier_Small, true},
    };
    int wrong = 0;
    for (XCAFDimTolObjects_DimensionType type : {XCAFDimTolObjects_DimensionType_Location_Angular,
                                                 XCAFDimTolObjects_DimensionType_Size_Angular}) {
        for (const Case& c : cases) {
            wrong += run(dir, type, c) ? 0 : 1;
        }
    }
    std::printf("%d wrong\n", wrong);
    return wrong ? 1 : 0;
}
