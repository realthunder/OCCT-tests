// local10: several closed outlines offset at once (BRepOffsetAPI_MakeOffset,
// one AddWire each), all counterclockwise, one plane. See ../README.md.
//
// Build (macOS or Linux, OCCT install prefix P):
//   c++ -std=c++17 -IP/include/opencascade local10_joint_offset_2d.cpp -LP/lib
//      -lTKOffset -lTKBool -lTKTopAlgo -lTKGeomAlgo -lTKBRep -lTKGeomBase
//      -lTKG3d -lTKG2d -lTKMath -lTKernel -Wl,-rpath,P/lib
// Run: local10_joint_offset_2d KINDS OFFSET GAP TURN, one case a process, for
// some end it. KINDS: c circle R 10, e ellipse 12 x 6 turned by TURN radians,
// r rectangle 20 x 12; two to a row, GAP apart.
//   while open (OCCT fork e225486a16, macOS arm64):
//   eee 2 60 0    SIGSEGV      (right: 3 wires)
//   ere 2 40 0    SIGSEGV      (right: 3 wires)
//   ce 2 50 0.5   not done     (right: 2 wires)
//   cc 3 24 0     1 wire, 30.9 (right: 1 wire, 1048.4: two discs R 13 joined)
//   cc 3 60 0, ee 2 60 0, rrr 2 30 0 and each kind alone are right.
#include <BRepBuilderAPI_MakeEdge.hxx>
#include <BRepBuilderAPI_MakeFace.hxx>
#include <BRepBuilderAPI_MakeWire.hxx>
#include <BRepBuilderAPI_MakePolygon.hxx>
#include <BRepGProp.hxx>
#include <BRepOffsetAPI_MakeOffset.hxx>
#include <GProp_GProps.hxx>
#include <Geom_Circle.hxx>
#include <Geom_Ellipse.hxx>
#include <TopExp_Explorer.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Wire.hxx>
#include <gp_Ax2.hxx>
#include <gp_Pln.hxx>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>

static TopoDS_Wire one(const Handle(Geom_Curve)& c)
{
    return BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(c).Edge()).Wire();
}

static gp_Ax2 at(double x, double y, double turn = 0)
{
    return gp_Ax2(gp_Pnt(x, y, 0), gp::DZ(), gp_Dir(std::cos(turn), std::sin(turn), 0));
}

int main(int argc, char** argv)
{
    if (argc < 5) {
        std::fprintf(stderr, "usage: local10_joint_offset_2d KINDS OFFSET GAP TURN\n");
        return 2;
    }
    const char* k = argv[1];
    const double by = std::atof(argv[2]);
    const double gap = std::atof(argv[3]);
    const double turn = std::atof(argv[4]);
    BRepOffsetAPI_MakeOffset mk;
    mk.Init(GeomAbs_Arc, false);
    for (size_t i = 0; i < std::strlen(k); ++i) {
        const double x = (i % 2) * gap;
        const double y = (i / 2) * gap;
        if (k[i] == 'c') {
            mk.AddWire(one(new Geom_Circle(at(x, y), 10)));
        }
        else if (k[i] == 'e') {
            mk.AddWire(one(new Geom_Ellipse(at(x, y, turn), 12, 6)));
        }
        else {
            mk.AddWire(BRepBuilderAPI_MakePolygon(gp_Pnt(x - 10, y - 6, 0),
                                                  gp_Pnt(x + 10, y - 6, 0),
                                                  gp_Pnt(x + 10, y + 6, 0),
                                                  gp_Pnt(x - 10, y + 6, 0),
                                                  true)
                           .Wire());
        }
    }
    mk.Perform(by);
    if (!mk.IsDone()) {
        std::printf("not done\n");
        return 1;
    }
    int n = 0;
    double area = 0;
    for (TopExp_Explorer x(mk.Shape(), TopAbs_WIRE); x.More(); x.Next()) {
        GProp_GProps g;
        BRepGProp::SurfaceProperties(
            BRepBuilderAPI_MakeFace(gp_Pln(), TopoDS::Wire(x.Current())).Face(), g);
        ++n;
        area += std::fabs(g.Mass());
    }
    std::printf("%d wires, area %.1f\n", n, area);
    return 0;
}
