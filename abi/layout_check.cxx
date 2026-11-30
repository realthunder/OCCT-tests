// SPDX-License-Identifier: LGPL-2.1-only WITH OCCT-exception-1.0
//
// Built against the FORK's headers: fails to compile if any class in
// layout_members.inc is not upstream's size, or any upstream member is not at
// upstream's offset -- what a binary built against upstream OCCT relies on when it
// loads the fork (the user's rule for the fork: ABI compatible with upstream).
// The expected numbers are upstream's, from layout_probe.cxx, one header per
// platform ABI. Compile only: cl /c, or c++ -fsyntax-only (README-msvc.md).
// Every member reached, the private ones too: this file is a test, never a
// part of a library. Everything the headers include is included first, so the
// define meets OCCT's own declarations only.
#include <cstddef>
#include <cstdio>
#include <string>
#include <vector>
#include <map>
#include <memory>
#include <mutex>
#include <atomic>
// Used by headers below that do not include it themselves (TopoDSToStep_WireframeBuilder)
#include <StepData_Factors.hxx>
#define private public
#define protected public
#include <XCAFDimTolObjects_DatumObject.hxx>
#include <XCAFDimTolObjects_DimensionObject.hxx>
#include <XCAFDimTolObjects_GeomToleranceObject.hxx>
#include <TopoDSToStep_WireframeBuilder.hxx>
#include <STEPCAFControl_Writer.hxx>
#include <STEPCAFControl_Reader.hxx>
#include <STEPControl_ActorRead.hxx>
#include <BRep_CurveRepresentation.hxx>
#include <BRep_GCurve.hxx>
#include <BRep_Curve3D.hxx>
#include <BRep_CurveOnSurface.hxx>
#include <BRep_CurveOnClosedSurface.hxx>
#include <BRep_CurveOn2Surfaces.hxx>
#include <BRep_Polygon3D.hxx>
#include <BRep_PolygonOnSurface.hxx>
#include <BRep_PolygonOnClosedSurface.hxx>
#include <BRep_PolygonOnTriangulation.hxx>
#include <BRep_PolygonOnClosedTriangulation.hxx>
#include <BRep_TEdge.hxx>
#undef private
#undef protected

#if defined(_MSC_VER) && defined(_M_X64)
  #include "layout_expected_msvc_x64.h"
#elif defined(__APPLE__) && defined(__aarch64__)
  #include "layout_expected_macos_arm64.h"
#elif defined(__linux__) && defined(__x86_64__)
  #include "layout_expected_linux_x86_64.h"
#else
  #error "no expected layout for this platform: run layout_probe.cxx against upstream OCCT"
#endif

#define ABI_CLASS_BEGIN(C)                                                                         \
  static_assert(sizeof(C) == ABI_SIZEOF_##C, #C ": not upstream's size");
#define ABI_MEMBER(C, M)                                                                           \
  static_assert(offsetof(C, M) == ABI_OFFSET_##C##_##M, #C "::" #M ": not at upstream's offset");
#define ABI_CLASS_END(C)
#include "layout_members.inc"
