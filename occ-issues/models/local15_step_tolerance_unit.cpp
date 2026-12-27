// local15: STEPCAFControl_Writer writes the geometric tolerances of a document
// without a dimension in metres: 0.1 mm is 100 mm in the file. See ../README.md.
//
// Builds its own documents, a box each with GD&T on its faces, and writes AP242:
//   flatness   a flatness 0.1 alone
//   system     a perpendicularity 0.1 to datum A, its zone projected by 7
//   target     a flatness 0.1 and a circular datum target of 5
//   angle      a flatness 0.1, a length 20 +-0.05 and an angle 90 +-1
//   second     two parts, a flatness 0.1 on the second only
//   inch       a flatness 0.1 alone, the file in inches
//   dimension  a flatness 0.1 and a length 20 +-0.05: right before, and its file must
//              not change but for the time in its header
// and judges each file by its text: every length measured is in the unit of the
// file's shapes, and the values due are there.
//
// Build (Linux or macOS, OCCT install prefix O):
//   g++ -std=c++17 -w -I$O/include/opencascade local15_step_tolerance_unit.cpp \
//     -L$O/lib -Wl,--enable-new-dtags,-rpath,$O/lib -lTKDESTEP -lTKXCAF -lTKLCAF -lTKCAF \
//     -lTKCDF -lTKXSBase -lTKShHealing -lTKPrim -lTKTopAlgo -lTKBRep -lTKGeomAlgo \
//     -lTKGeomBase -lTKG3d -lTKG2d -lTKMath -lTKernel -o local15_step_tolerance_unit
// Run: ./local15_step_tolerance_unit <directory for the files> [case]
//   (exit 0 when none is wrong; without a case all are run)
#include <BRepPrimAPI_MakeBox.hxx>
#include <DESTEP_Parameters.hxx>
#include <IFSelect_ReturnStatus.hxx>
#include <NCollection_IndexedMap.hxx>
#include <NCollection_Sequence.hxx>
#include <STEPCAFControl_Writer.hxx>
#include <TCollection_HAsciiString.hxx>
#include <TDF_Label.hxx>
#include <TDocStd_Document.hxx>
#include <TopExp.hxx>
#include <TopTools_ShapeMapHasher.hxx>
#include <UnitsMethods_LengthUnit.hxx>
#include <XCAFDimTolObjects_DatumObject.hxx>
#include <XCAFDimTolObjects_DimensionObject.hxx>
#include <XCAFDimTolObjects_GeomToleranceObject.hxx>
#include <XCAFDoc_Datum.hxx>
#include <XCAFDoc_DimTolTool.hxx>
#include <XCAFDoc_Dimension.hxx>
#include <XCAFDoc_DocumentTool.hxx>
#include <XCAFDoc_GeomTolerance.hxx>
#include <XCAFDoc_ShapeTool.hxx>
#include <gp_Ax2.hxx>

#include <algorithm>
#include <cstdio>
#include <fstream>
#include <map>
#include <regex>
#include <sstream>
#include <string>
#include <vector>

typedef NCollection_Sequence<TDF_Label> Labels;

struct Part
{
    Handle(TDocStd_Document) doc;
    TDF_Label label;
    TopoDS_Shape box;

    Handle(XCAFDoc_DimTolTool) gdt() const
    {
        return XCAFDoc_DocumentTool::DimTolTool(doc->Main());
    }

    // Its faces: 1 and 2 across the length (x), 3 and 4 across y, 5 and 6 across z
    Labels face(int i) const
    {
        NCollection_IndexedMap<TopoDS_Shape, TopTools_ShapeMapHasher> faces;
        TopExp::MapShapes(box, TopAbs_FACE, faces);
        Labels res;
        res.Append(XCAFDoc_DocumentTool::ShapeTool(doc->Main())->AddSubShape(label, faces(i)));
        return res;
    }
};

static Part addBox(const Handle(TDocStd_Document)& doc)
{
    Part part;
    part.doc = doc;
    part.box = BRepPrimAPI_MakeBox(20., 30., 40.).Shape();
    part.label = XCAFDoc_DocumentTool::ShapeTool(doc->Main())->AddShape(part.box, false);
    return part;
}

static TDF_Label tolerance(const Part& part, int face, XCAFDimTolObjects_GeomToleranceType type)
{
    Handle(XCAFDoc_GeomTolerance) attribute;
    const TDF_Label l = part.gdt()->AddGeomTolerance();
    part.gdt()->SetGeomTolerance(part.face(face), l);
    l.FindAttribute(XCAFDoc_GeomTolerance::GetID(), attribute);
    Handle(XCAFDimTolObjects_GeomToleranceObject) obj = new XCAFDimTolObjects_GeomToleranceObject();
    obj->SetType(type);
    obj->SetValue(0.1);
    attribute->SetObject(obj);
    return l;
}

static void dimension(const Part& part, int first, int second,
                      XCAFDimTolObjects_DimensionType type, double value, double deviation)
{
    Handle(XCAFDoc_Dimension) attribute;
    const TDF_Label l = part.gdt()->AddDimension();
    part.gdt()->SetDimension(part.face(first), part.face(second), l);
    l.FindAttribute(XCAFDoc_Dimension::GetID(), attribute);
    Handle(XCAFDimTolObjects_DimensionObject) obj = new XCAFDimTolObjects_DimensionObject();
    obj->SetType(type);
    obj->SetValue(value);
    obj->SetLowerTolValue(deviation); // below the value, as it is kept
    obj->SetUpperTolValue(deviation);
    attribute->SetObject(obj);
}

static TDF_Label datum(const Part& part, int face, const Handle(XCAFDimTolObjects_DatumObject)& obj)
{
    Handle(XCAFDoc_Datum) attribute;
    const TDF_Label l = part.gdt()->AddDatum();
    part.gdt()->SetDatum(part.face(face), l);
    l.FindAttribute(XCAFDoc_Datum::GetID(), attribute);
    obj->SetName(new TCollection_HAsciiString("A"));
    attribute->SetObject(obj);
    return l;
}

// Every length measured in the file, "value unit": what is measured, not the
// uncertainty nor what a unit is made of
static std::vector<std::string> lengths(const std::string& path)
{
    std::stringstream read;
    read << std::ifstream(path).rdbuf();
    std::string text = std::regex_replace(read.str(), std::regex("\\s+"), "");
    std::map<std::string, std::string> entities;
    const std::regex record("#(\\d+)=([^;]*);");
    for (std::sregex_iterator it(text.begin(), text.end(), record), end; it != end; ++it) {
        entities[(*it)[1]] = (*it)[2];
    }
    std::map<std::string, bool> ofUnit;
    for (auto& e : entities) {
        std::smatch m;
        if (std::regex_search(e.second, m, std::regex("CONVERSION_BASED_UNIT\\('[^']*',#(\\d+)\\)"))) {
            ofUnit[m[1]] = true;
        }
    }
    std::vector<std::string> res;
    const std::regex measure("LENGTH_MEASURE\\(([-+0-9.E]+)\\),#(\\d+)");
    for (auto& e : entities) {
        std::smatch m;
        if (ofUnit.count(e.first) || e.second.find("UNCERTAINTY") == 0
            || !std::regex_search(e.second, m, measure)) {
            continue;
        }
        const std::string& unit = entities[m[2]];
        const char* name = unit.find("'INCH'") != std::string::npos            ? "inch"
            : unit.find("SI_UNIT(.MILLI.,.METRE.)") != std::string::npos ? "mm"
            : unit.find("SI_UNIT($,.METRE.)") != std::string::npos       ? "m"
                                                                         : "?";
        char buffer[64];
        std::snprintf(buffer, sizeof(buffer), "%.6g %s", std::stod(m[1]), name);
        res.push_back(buffer);
    }
    return res;
}

int main(int argc, char** argv)
{
    std::setvbuf(stdout, nullptr, _IOLBF, 0);
    const std::string dir = std::string(argc > 1 ? argv[1] : ".") + "/";
    const std::string only = argc > 2 ? argv[2] : "";
    const std::map<std::string, std::vector<std::string>> due = {
        {"flatness", {"0.1 mm"}},
        {"system", {"0.1 mm", "7 mm"}},
        {"target", {"0.1 mm", "5 mm"}},
        {"angle", {"0.1 mm", "20 mm", "-0.05 mm", "0.05 mm"}},
        {"second", {"0.1 mm"}},
        {"inch", {"0.00393701 inch"}},
        {"dimension", {"0.1 mm", "20 mm", "-0.05 mm", "0.05 mm"}},
    };
    int wrong = 0;
    for (auto& one : due) {
        const std::string& name = one.first;
        if (!only.empty() && only != name) {
            continue;
        }
        Handle(TDocStd_Document) doc = new TDocStd_Document("BinXCAF");
        Part part = addBox(doc);
        if (name == "second") {
            part = addBox(doc);
        }
        const TDF_Label tol = tolerance(part, 6,
                                        name == "system"
                                            ? XCAFDimTolObjects_GeomToleranceType_Perpendicularity
                                            : XCAFDimTolObjects_GeomToleranceType_Flatness);
        if (name == "system") {
            Handle(XCAFDimTolObjects_DatumObject) obj = new XCAFDimTolObjects_DatumObject();
            obj->SetPosition(1);
            part.gdt()->SetDatumToGeomTol(datum(part, 1, obj), tol);
            Handle(XCAFDoc_GeomTolerance) attribute;
            tol.FindAttribute(XCAFDoc_GeomTolerance::GetID(), attribute);
            Handle(XCAFDimTolObjects_GeomToleranceObject) zone = attribute->GetObject();
            zone->SetZoneModifier(XCAFDimTolObjects_GeomToleranceZoneModif_Projected);
            zone->SetValueOfZoneModifier(7.);
            attribute->SetObject(zone);
        }
        if (name == "target") {
            Handle(XCAFDimTolObjects_DatumObject) obj = new XCAFDimTolObjects_DatumObject();
            obj->IsDatumTarget(true);
            obj->SetDatumTargetNumber(1);
            obj->SetDatumTargetType(XCAFDimTolObjects_DatumTargetType_Circle);
            obj->SetDatumTargetAxis(gp_Ax2(gp_Pnt(0., 15., 20.), gp_Dir(-1., 0., 0.)));
            obj->SetDatumTargetLength(5.);
            datum(part, 1, obj);
        }
        if (name == "angle" || name == "dimension") {
            dimension(part, 1, 2, XCAFDimTolObjects_DimensionType_Location_LinearDistance, 20., 0.05);
        }
        if (name == "angle") {
            dimension(part, 1, 3, XCAFDimTolObjects_DimensionType_Location_Angular, 90., 1.);
        }
        DESTEP_Parameters parameters;
        parameters.WriteSchema = DESTEP_Parameters::WriteMode_StepSchema_AP242DIS;
        if (name == "inch") {
            parameters.WriteUnit = UnitsMethods_LengthUnit_Inch;
        }
        const std::string path = dir + "local15_" + name + ".step";
        STEPCAFControl_Writer writer;
        writer.SetDimTolMode(true);
        writer.Transfer(doc, parameters, STEPControl_AsIs);
        bool ok = writer.Write(path.c_str()) == IFSelect_RetDone;
        const std::vector<std::string> got = lengths(path);
        const std::string unit = name == "inch" ? " inch" : " mm";
        std::string said;
        for (auto& l : got) {
            said += (said.empty() ? "" : ", ") + l;
            ok = ok && l.size() > unit.size()
                && l.compare(l.size() - unit.size(), unit.size(), unit) == 0;
        }
        for (auto& l : one.second) {
            ok = ok && std::find(got.begin(), got.end(), l) != got.end();
        }
        std::printf("%-10s %s: %s\n", name.c_str(), said.empty() ? "no length" : said.c_str(),
                    ok ? "ok" : "WRONG");
        wrong += !ok;
    }
    std::printf("%d wrong\n", wrong);
    return wrong ? 1 : 0;
}
