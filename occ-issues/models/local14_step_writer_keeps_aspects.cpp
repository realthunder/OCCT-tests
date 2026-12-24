// local14: STEPCAFControl_Writer keeps shape aspects it wrote for one document
// and uses them for the next. See ../README.md. It keeps them by the entries of
// the shapes' labels, and two documents have the same entries: GD&T of the
// second came out on the part of the first.
//
// Builds its own documents: a box with a diameter on two faces grouped by one
// composite shape aspect, a datum on a third face and a flatness on that
// datum's feature itself (XCAFDoc_DimTolTool::SetAspectStructure, as
// STEPCAFControl_Reader sets it). Writes AP242:
//   two      two documents, one writer, a Transfer() each
//   point    one document, its dimension with a connection point
//   once     two documents, their parts given to ONE Transfer(): not fixed, only
//            the GD&T of one document is written; it does not count for the exit
// and reads the files back: each part has one dimension and one tolerance.
//
// Build (Linux or macOS, OCCT install prefix O):
//   g++ -std=c++17 -w -I$O/include/opencascade local14_step_writer_keeps_aspects.cpp \
//     -L$O/lib -Wl,--enable-new-dtags,-rpath,$O/lib -lTKDESTEP -lTKXCAF -lTKLCAF -lTKCAF \
//     -lTKCDF -lTKXSBase -lTKShHealing -lTKPrim -lTKTopAlgo -lTKBRep -lTKGeomAlgo \
//     -lTKGeomBase -lTKG3d -lTKG2d -lTKMath -lTKernel -o local14_step_writer_keeps_aspects
// Run: ./local14_step_writer_keeps_aspects <directory for the files> [case]
//   (exit 0 when none is wrong; without a case all are run)
#include <BRepPrimAPI_MakeBox.hxx>
#include <DESTEP_Parameters.hxx>
#include <IFSelect_ReturnStatus.hxx>
#include <NCollection_IndexedMap.hxx>
#include <NCollection_Sequence.hxx>
#include <STEPCAFControl_Reader.hxx>
#include <STEPCAFControl_Writer.hxx>
#include <TCollection_AsciiString.hxx>
#include <TCollection_HAsciiString.hxx>
#include <TDF_Label.hxx>
#include <TDF_Tool.hxx>
#include <TDocStd_Document.hxx>
#include <TopExp.hxx>
#include <TopTools_ShapeMapHasher.hxx>
#include <XCAFDimTolObjects_DatumObject.hxx>
#include <XCAFDimTolObjects_DimensionObject.hxx>
#include <XCAFDimTolObjects_GeomToleranceObject.hxx>
#include <XCAFDoc_Datum.hxx>
#include <XCAFDoc_DimTolTool.hxx>
#include <XCAFDoc_Dimension.hxx>
#include <XCAFDoc_DocumentTool.hxx>
#include <XCAFDoc_GeomTolerance.hxx>
#include <XCAFDoc_ShapeTool.hxx>
#include <gp_Pnt.hxx>

#include <cstdio>
#include <string>

typedef NCollection_Sequence<TDF_Label> Labels;

// The GD&T of the part `part`, whose shape is `box`
static void annotate(const Handle(TDocStd_Document)& doc, const TDF_Label& part,
                     const TopoDS_Shape& box, double size, bool pointOnDatum)
{
    Handle(XCAFDoc_ShapeTool) shapes = XCAFDoc_DocumentTool::ShapeTool(doc->Main());
    Handle(XCAFDoc_DimTolTool) gdt = XCAFDoc_DocumentTool::DimTolTool(doc->Main());
    NCollection_IndexedMap<TopoDS_Shape, TopTools_ShapeMapHasher> faces;
    TopExp::MapShapes(box, TopAbs_FACE, faces);
    TDF_Label face[3];
    TCollection_AsciiString entry[3];
    for (int i = 0; i < 3; ++i) {
        face[i] = shapes->AddSubShape(part, faces(i + 1));
        TDF_Tool::Entry(face[i], entry[i]);
    }
    Labels pair, third, none;
    pair.Append(face[0]);
    pair.Append(face[1]);
    third.Append(face[2]);
    const TCollection_AsciiString feature = TCollection_AsciiString("@8D{|}(") + entry[2] + ")";

    Handle(XCAFDoc_Dimension) dimension;
    const TDF_Label dimL = gdt->AddDimension();
    gdt->SetDimension(pointOnDatum ? third : pair, none, dimL);
    dimL.FindAttribute(XCAFDoc_Dimension::GetID(), dimension);
    Handle(XCAFDimTolObjects_DimensionObject) dim = new XCAFDimTolObjects_DimensionObject();
    dim->SetType(XCAFDimTolObjects_DimensionType_Size_Diameter);
    dim->SetValue(size);
    if (pointOnDatum) {
        dim->SetPoint(gp_Pnt(1., 2., 3.));
    }
    dimension->SetObject(dim);
    XCAFDoc_DimTolTool::SetAspectStructure(
        dimL, false,
        pointOnDatum ? feature
                     : TCollection_AsciiString("@7C{|}(") + entry[0] + "," + entry[1] + ")");

    Handle(XCAFDoc_Datum) datum;
    const TDF_Label datumL = gdt->AddDatum();
    gdt->SetDatum(third, datumL);
    datumL.FindAttribute(XCAFDoc_Datum::GetID(), datum);
    Handle(XCAFDimTolObjects_DatumObject) dat = new XCAFDimTolObjects_DatumObject();
    dat->SetName(new TCollection_HAsciiString("A"));
    datum->SetObject(dat);
    XCAFDoc_DimTolTool::SetAspectStructure(datumL, false, feature);

    Handle(XCAFDoc_GeomTolerance) tolerance;
    const TDF_Label tolL = gdt->AddGeomTolerance();
    gdt->SetGeomTolerance(third, tolL);
    tolL.FindAttribute(XCAFDoc_GeomTolerance::GetID(), tolerance);
    Handle(XCAFDimTolObjects_GeomToleranceObject) tol = new XCAFDimTolObjects_GeomToleranceObject();
    tol->SetType(XCAFDimTolObjects_GeomToleranceType_Flatness);
    tol->SetValue(0.1);
    tolerance->SetObject(tol);
    XCAFDoc_DimTolTool::SetAspectStructure(tolL, false, feature);
}

static Handle(TDocStd_Document) boxDocument(double size, bool pointOnDatum = false)
{
    Handle(TDocStd_Document) doc = new TDocStd_Document("BinXCAF");
    const TopoDS_Shape box = BRepPrimAPI_MakeBox(size, 20., 30.).Shape();
    const TDF_Label part = XCAFDoc_DocumentTool::ShapeTool(doc->Main())->AddShape(box, false);
    annotate(doc, part, box, size, pointOnDatum);
    return doc;
}

static int onPart(const Labels& gdts, const TDF_Label& part)
{
    int n = 0;
    for (int i = 1; i <= gdts.Length(); ++i) {
        Labels first, second;
        XCAFDoc_DimTolTool::GetRefShapeLabel(gdts(i), first, second);
        n += !first.IsEmpty() && first.First().Father() == part;
    }
    return n;
}

// Whether the file has `due` parts, one dimension and one tolerance on each
static bool judge(const char* what, const std::string& path, int due)
{
    Handle(TDocStd_Document) doc = new TDocStd_Document("BinXCAF");
    STEPCAFControl_Reader reader;
    reader.SetGDTMode(true);
    if (reader.ReadFile(path.c_str()) != IFSelect_RetDone || !reader.Transfer(doc)) {
        std::printf("%-6s %s: not read: WRONG\n", what, path.c_str());
        return false;
    }
    Labels parts, dims, tols;
    XCAFDoc_DocumentTool::ShapeTool(doc->Main())->GetFreeShapes(parts);
    XCAFDoc_DocumentTool::DimTolTool(doc->Main())->GetDimensionLabels(dims);
    XCAFDoc_DocumentTool::DimTolTool(doc->Main())->GetGeomToleranceLabels(tols);
    bool ok = parts.Length() == due && dims.Length() == due && tols.Length() == due;
    std::printf("%-6s %d parts of %d", what, parts.Length(), due);
    for (int i = 1; i <= parts.Length(); ++i) {
        const int d = onPart(dims, parts(i)), t = onPart(tols, parts(i));
        ok = ok && d == 1 && t == 1;
        std::printf("; part %d: %d dimensions, %d tolerances", i, d, t);
    }
    std::printf(": %s\n", ok ? "ok" : "WRONG");
    return ok;
}

int main(int argc, char** argv)
{
    std::setvbuf(stdout, nullptr, _IOLBF, 0);
    const std::string dir = std::string(argc > 1 ? argv[1] : ".") + "/";
    const std::string only = argc > 2 ? argv[2] : "";
    DESTEP_Parameters parameters;
    parameters.WriteSchema = DESTEP_Parameters::WriteMode_StepSchema_AP242DIS;
    int wrong = 0;
    if (only.empty() || only == "two") {
        const Handle(TDocStd_Document) a = boxDocument(10.), b = boxDocument(50.);
        STEPCAFControl_Writer writer;
        writer.SetDimTolMode(true);
        writer.Transfer(a, parameters, STEPControl_AsIs);
        writer.Transfer(b, parameters, STEPControl_AsIs);
        const bool written = writer.Write((dir + "local14_two.step").c_str()) == IFSelect_RetDone;
        wrong += !judge("two", dir + "local14_two.step", 2) || !written;
    }
    if (only.empty() || only == "once") {
        const Handle(TDocStd_Document) a = boxDocument(10.), b = boxDocument(50.);
        Labels all, some;
        for (const Handle(TDocStd_Document)& doc : {a, b}) {
            XCAFDoc_DocumentTool::ShapeTool(doc->Main())->GetFreeShapes(some);
            all.Append(some);
        }
        STEPCAFControl_Writer writer;
        writer.SetDimTolMode(true);
        writer.Transfer(all, parameters, STEPControl_AsIs);
        writer.Write((dir + "local14_once.step").c_str());
        judge("once", dir + "local14_once.step", 2);
    }
    if (only.empty() || only == "point") {
        const Handle(TDocStd_Document) doc = boxDocument(10., true);
        STEPCAFControl_Writer writer;
        writer.SetDimTolMode(true);
        writer.Transfer(doc, parameters, STEPControl_AsIs);
        const bool written = writer.Write((dir + "local14_point.step").c_str()) == IFSelect_RetDone;
        wrong += !judge("point", dir + "local14_point.step", 1) || !written;
    }
    std::printf("%d wrong\n", wrong);
    return wrong ? 1 : 0;
}
