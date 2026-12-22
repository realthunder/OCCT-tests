// local10: a STEP file with an angular dimension that has no tolerance is
// written with "$ /* UNKNOWN REF */" for the angle's unit, and the writer
// returns IFSelect_RetError ("UnknownReference"): FreeCAD refuses the whole
// export. See ../README.md. STEPCAFControl_Writer makes a DEGREE of its own
// for the angle's value (the shape's context is in radians) and counts on the
// value to bring it into the model: AddWithRefs adds what an entity shares.
// The value, a complex entity (StepRepr_ReprItemAndPlaneAngleMeasureWithUnit,
// case 691 of RWStepAP214_GeneralModule::FillSharedCase, and 693 with
// qualifiers), had no case there and shared nothing. An angle with a
// tolerance passes, its limits being plain measures that do share the unit;
// a length passes, its unit being the context's, there already.
//
// One dimension on a triangular prism whose sides meet at 120 deg, written
// and read back: an angular location and an angular size, plain, with a
// tolerance, and with a number of decimals (the qualified value); a linear
// distance and a diameter likewise; and the plain angle as AP203 and AP214,
// where the writer writes no dimension at all.
//
// Build (Linux, OCCT install prefix O):
//   g++ -std=c++17 -w -I$O/include/opencascade local10_step_angle_no_tolerance.cpp \
//     -L$O/lib -Wl,--enable-new-dtags,-rpath,$O/lib -lTKDESTEP -lTKXCAF -lTKLCAF -lTKCAF \
//     -lTKCDF -lTKXSBase -lTKShHealing -lTKPrim -lTKTopAlgo -lTKBRep -lTKGeomAlgo \
//     -lTKGeomBase -lTKG3d -lTKG2d -lTKMath -lTKernel -o local10_step_angle_no_tolerance
// Run: ./local10_step_angle_no_tolerance <dir>   (exit 0 when every case passes)
//   before the fix: 4 of 14 wrong, the angles plain and with decimals.
//   The files of the linear cases are to stay as they are, byte for byte but
//   for the date in FILE_NAME.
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

enum Kind
{
    Plain,
    Tolerance,
    Decimals
};

struct Case
{
    const char* name;
    XCAFDimTolObjects_DimensionType type;
    double value;
    Kind kind;
    DESTEP_Parameters::WriteMode_StepSchema schema;
};

static Handle(TDocStd_Document) newDocument()
{
    Handle(TDocStd_Document) doc;
    XCAFApp_Application::GetApplication()->NewDocument("MDTV-XCAF", doc);
    return doc;
}

static bool run(const std::string& dir, const Case& c)
{
    const bool isLocation = c.type == XCAFDimTolObjects_DimensionType_Location_Angular
        || c.type == XCAFDimTolObjects_DimensionType_Location_LinearDistance;

    // Faces 1 and 3 of the prism meet at 120 deg at the origin
    const TopoDS_Shape shape =
        BRepPrimAPI_MakePrism(BRepBuilderAPI_MakeFace(
                                  BRepBuilderAPI_MakePolygon(gp_Pnt(0, 0, 0),
                                                             gp_Pnt(20, 0, 0),
                                                             gp_Pnt(-10, 10 * std::sqrt(3.0), 0),
                                                             true)
                                      .Wire())
                                  .Face(),
                              gp_Vec(0, 0, 5))
            .Shape();
    TopTools_IndexedMapOfShape faces;
    TopExp::MapShapes(shape, TopAbs_FACE, faces);

    Handle(TDocStd_Document) doc = newDocument();
    Handle(XCAFDoc_ShapeTool) shapes = XCAFDoc_DocumentTool::ShapeTool(doc->Main());
    Handle(XCAFDoc_DimTolTool) dims = XCAFDoc_DocumentTool::DimTolTool(doc->Main());
    const TDF_Label part = shapes->AddShape(shape, false);
    NCollection_Sequence<TDF_Label> first, second;
    first.Append(shapes->AddSubShape(part, faces(1)));
    if (isLocation) {
        second.Append(shapes->AddSubShape(part, faces(3)));
    }
    const TDF_Label label = dims->AddDimension();
    dims->SetDimension(first, second, label);
    Handle(XCAFDimTolObjects_DimensionObject) object = new XCAFDimTolObjects_DimensionObject();
    object->SetType(c.type);
    object->SetValue(c.value);
    if (c.kind == Tolerance) {
        object->SetUpperTolValue(0.5);
        object->SetLowerTolValue(0.5);
    }
    else if (c.kind == Decimals) {
        object->SetNbOfDecimalPlaces(3, 2);
    }
    Handle(XCAFDoc_Dimension) attribute;
    label.FindAttribute(XCAFDoc_Dimension::GetID(), attribute);
    attribute->SetObject(object);

    const std::string path = dir + "/local10_" + c.name + ".step";
    DESTEP_Parameters parameters;
    parameters.WriteSchema = c.schema;
    STEPCAFControl_Writer writer;
    writer.SetDimTolMode(true);
    const bool transferred = writer.Transfer(doc, parameters, STEPControl_AsIs);
    const IFSelect_ReturnStatus written = writer.Write(path.c_str());

    std::ifstream in(path);
    std::stringstream all;
    all << in.rdbuf();
    const std::string text = all.str();
    int unknown = 0;
    for (size_t at = 0; (at = text.find("UNKNOWN REF", at)) != std::string::npos; ++at) {
        ++unknown;
    }

    STEPCAFControl_Reader reader;
    reader.SetGDTMode(true);
    Handle(TDocStd_Document) again = newDocument();
    const bool read =
        reader.ReadFile(path.c_str()) == IFSelect_RetDone && reader.Transfer(again);
    NCollection_Sequence<TDF_Label> labels;
    XCAFDoc_DocumentTool::DimTolTool(again->Main())->GetDimensionLabels(labels);
    Handle(XCAFDoc_Dimension) got;
    double value = 0.0;
    bool sameType = false;
    if (labels.Length() == 1 && labels(1).FindAttribute(XCAFDoc_Dimension::GetID(), got)) {
        value = got->GetObject()->GetValue();
        sameType = got->GetObject()->GetType() == c.type;
    }
    // Dimensions are written as such in AP242 only
    const bool due = c.schema == DESTEP_Parameters::WriteMode_StepSchema_AP242DIS;
    const bool ok = transferred && written == IFSelect_RetDone && unknown == 0 && read
        && (due ? labels.Length() == 1 && sameType && std::abs(value - c.value) < 1e-9
                : labels.Length() == 0);
    std::printf("%-26s write %s, %d unknown, %d read back, value %.6f  %s\n",
                c.name,
                written == IFSelect_RetDone ? "done " : "ERROR",
                unknown,
                labels.Length(),
                value,
                ok ? "ok" : "WRONG");
    return ok;
}

int main(int argc, char** argv)
{
    const std::string dir = argc > 1 ? argv[1] : ".";
    const auto ap242 = DESTEP_Parameters::WriteMode_StepSchema_AP242DIS;
    const auto ap214 = DESTEP_Parameters::WriteMode_StepSchema_AP214IS;
    const auto ap203 = DESTEP_Parameters::WriteMode_StepSchema_AP203;
    const auto angle = XCAFDimTolObjects_DimensionType_Location_Angular;
    const auto angleSize = XCAFDimTolObjects_DimensionType_Size_Angular;
    const auto length = XCAFDimTolObjects_DimensionType_Location_LinearDistance;
    const auto lengthSize = XCAFDimTolObjects_DimensionType_Size_Diameter;
    const Case cases[] = {
        {"angle_plain", angle, 120.0, Plain, ap242},
        {"angle_tolerance", angle, 120.0, Tolerance, ap242},
        {"angle_decimals", angle, 120.0, Decimals, ap242},
        {"angle_size_plain", angleSize, 120.0, Plain, ap242},
        {"angle_size_tolerance", angleSize, 120.0, Tolerance, ap242},
        {"angle_size_decimals", angleSize, 120.0, Decimals, ap242},
        {"length_plain", length, 20.0, Plain, ap242},
        {"length_tolerance", length, 20.0, Tolerance, ap242},
        {"length_decimals", length, 20.0, Decimals, ap242},
        {"length_size_plain", lengthSize, 20.0, Plain, ap242},
        {"length_size_tolerance", lengthSize, 20.0, Tolerance, ap242},
        {"length_size_decimals", lengthSize, 20.0, Decimals, ap242},
        {"angle_plain_ap214", angle, 120.0, Plain, ap214},
        {"angle_plain_ap203", angle, 120.0, Plain, ap203},
    };
    int wrong = 0;
    for (const Case& c : cases) {
        wrong += run(dir, c) ? 0 : 1;
    }
    std::printf("%d wrong\n", wrong);
    return wrong ? 1 : 0;
}
