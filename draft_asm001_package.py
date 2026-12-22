#!/usr/bin/env python3
"""
Complete Multi-Sheet Manufacturing Drawing Package Generator for ASM-001 (Pillow Block Assembly).
Follows ASME Y14.5-2018 / ASME Y14.3 / NASA GSFC X-673-64-1F (Third-Angle Projection).
One separate sheet per custom-manufactured item (per Machine Drawing Ch. 20 & NASA Sec 1.2):
  Sheet 1 of 5: ASM-001      — Top-Level Assembly Drawing
  Sheet 2 of 5: 1001-PBH-01  — Detail Drawing: Base Housing (w/ Section A-A & Detail B 2:1)
  Sheet 3 of 5: 1001-PBH-02  — Detail Drawing: Bearing Cap (w/ Section A-A)
  Sheet 4 of 5: 1001-PBH-03  — Detail Drawing: Bronze Bushing (w/ Full Section A-A)
  Sheet 5 of 5: 1001-PBH-04  — Detail Drawing: Shaft Collar (w/ Full Section A-A)
Item 5 (NAS1352-08-24) is COTS bought-out hardware listed in the Assembly BOM.

Outputs: individual A3 SVG, 300 DPI PNG, layered DXF per sheet + combined multi-page PDF.
"""

import math
import os
import svgwrite
import cairosvg
import ezdxf
from PIL import Image

from OCP.STEPControl import STEPControl_Reader
from OCP.TopExp import TopExp_Explorer
from OCP.TopAbs import TopAbs_SOLID, TopAbs_EDGE
from OCP.TopoDS import TopoDS
from OCP.Bnd import Bnd_Box
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.GCPnts import GCPnts_QuasiUniformDeflection
from OCP.HLRBRep import HLRBRep_Algo, HLRBRep_HLRToShape
from OCP.HLRAlgo import HLRAlgo_Projector
from OCP.gp import gp_Ax2, gp_Pnt, gp_Dir, gp_Pln
from OCP.BRepAlgoAPI import BRepAlgoAPI_Section
from OCP.BRepLib import BRepLib
from OCP.GeomAbs import GeomAbs_Line


STEP_PATH = "/home/antigravity/auto_drafting/step/ASM-001_pillow_block.step"
OUT_DIR = "/home/antigravity/auto_drafting/drafts/ASM-001_package"

SHEET_W, SHEET_H = 420.0, 297.0
MARGIN = 10.0


def load_step(path):
    reader = STEPControl_Reader()
    status = reader.ReadFile(path)
    if str(status) != "IFSelect_ReturnStatus.IFSelect_RetDone":
        raise RuntimeError(f"Failed to read STEP: {path}")
    reader.TransferRoots()
    shape = reader.OneShape()
    solids = []
    exp = TopExp_Explorer(shape, TopAbs_SOLID)
    while exp.More():
        solids.append(TopoDS.Solid(exp.Current()))
        exp.Next()
    return shape, solids


def shape_bbox(shape):
    b = Bnd_Box()
    BRepBndLib.AddOptimal_s(shape, b)
    c0, c1 = b.CornerMin(), b.CornerMax()
    return c0.X(), c0.Y(), c0.Z(), c1.X(), c1.Y(), c1.Z()


def sample_edges_2d(compound, deflection=0.04):
    if compound.IsNull():
        return []
    polylines = []
    exp = TopExp_Explorer(compound, TopAbs_EDGE)
    while exp.More():
        edge = TopoDS.Edge(exp.Current())
        try:
            BRepLib.BuildCurve3d_s(edge)
            curve = BRepAdaptor_Curve(edge)
            if curve.GetType() == GeomAbs_Line:
                p0 = curve.Value(curve.FirstParameter())
                p1 = curve.Value(curve.LastParameter())
                if math.hypot(p1.X() - p0.X(), p1.Y() - p0.Y()) > 1e-3:
                    polylines.append([(p0.X(), p0.Y()), (p1.X(), p1.Y())])
            else:
                disc = GCPnts_QuasiUniformDeflection(curve, deflection)
                if disc.IsDone() and disc.NbPoints() >= 2:
                    polylines.append([(disc.Value(i).X(), disc.Value(i).Y()) for i in range(1, disc.NbPoints() + 1)])
        except Exception:
            pass
        exp.Next()
    return polylines


def dedup_polylines(polylines, prec=2):
    seen = set()
    out = []
    for pl in polylines:
        if len(pl) < 2:
            continue
        k1 = tuple((round(x, prec), round(y, prec)) for x, y in pl)
        k2 = tuple(reversed(k1))
        if k1 == k2 or k1 in seen or k2 in seen:
            continue
        if len(k1) == 2 and k1[0] == k1[1]:
            continue
        seen.add(k1)
        out.append(pl)
    return out


def hlr_project(shape, origin, view_dir, x_dir, include_hidden=True, deflection=0.04):
    ax2 = gp_Ax2(gp_Pnt(*origin), gp_Dir(*view_dir), gp_Dir(*x_dir))
    proj = HLRAlgo_Projector(ax2)
    hlr = HLRBRep_Algo()
    hlr.Add(shape)
    hlr.Projector(proj)
    hlr.Update()
    hlr.Hide()
    hts = HLRBRep_HLRToShape(hlr)
    vis, hid = [], []
    for comp in (hts.VCompound(), hts.OutLineVCompound(), hts.Rg1LineVCompound()):
        if not comp.IsNull():
            vis.extend(sample_edges_2d(comp, deflection=deflection))
    if include_hidden:
        for comp in (hts.HCompound(), hts.OutLineHCompound()):
            if not comp.IsNull():
                hid.extend(sample_edges_2d(comp, deflection=deflection))
    return dedup_polylines(vis), dedup_polylines(hid)


def section_polylines_x(solid, x_plane=0.0, deflection=0.04):
    """Intersect a 3D solid with plane X = x_plane; returns 2D (Y, Z) segments."""
    pln = gp_Pln(gp_Pnt(x_plane, 0.0, 0.0), gp_Dir(1.0, 0.0, 0.0))
    sec = BRepAlgoAPI_Section(solid, pln, False)
    sec.ComputePCurveOn1(True)
    sec.Approximation(True)
    sec.Build()
    if not sec.IsDone():
        return []
    segs = []
    exp = TopExp_Explorer(sec.Shape(), TopAbs_EDGE)
    while exp.More():
        edge = TopoDS.Edge(exp.Current())
        try:
            curve = BRepAdaptor_Curve(edge)
            if curve.GetType() == GeomAbs_Line:
                p0 = curve.Value(curve.FirstParameter())
                p1 = curve.Value(curve.LastParameter())
                segs.append([(p0.Y(), p0.Z()), (p1.Y(), p1.Z())])
            else:
                disc = GCPnts_QuasiUniformDeflection(curve, deflection)
                if disc.IsDone() and disc.NbPoints() >= 2:
                    segs.append([(disc.Value(i).Y(), disc.Value(i).Z()) for i in range(1, disc.NbPoints() + 1)])
        except Exception:
            pass
        exp.Next()
    return segs


def chain_segments_to_loops(segs, tol=0.25):
    remaining = [list(s) for s in segs if len(s) >= 2]
    loops = []
    while remaining:
        cur = remaining.pop(0)
        changed = True
        while changed:
            changed = False
            if len(cur) >= 3 and math.hypot(cur[0][0] - cur[-1][0], cur[0][1] - cur[-1][1]) < tol:
                break
            end = cur[-1]
            best_i, best_rev, best_d = None, False, tol
            for i, s in enumerate(remaining):
                d0 = math.hypot(s[0][0] - end[0], s[0][1] - end[1])
                d1 = math.hypot(s[-1][0] - end[0], s[-1][1] - end[1])
                if d0 < best_d:
                    best_d, best_i, best_rev = d0, i, False
                if d1 < best_d:
                    best_d, best_i, best_rev = d1, i, True
            if best_i is not None:
                s = remaining.pop(best_i)
                if best_rev:
                    s.reverse()
                cur.extend(s[1:])
                changed = True
        if len(cur) >= 3:
            loops.append(cur)
    return loops


def poly_bbox(polylines):
    xs = [x for pl in polylines for x, _ in pl]
    ys = [y for pl in polylines for _, y in pl]
    return min(xs), min(ys), max(xs), max(ys)


def clip_polylines_box(polylines, umin, umax, vmin, vmax):
    """Keep polyline segments intersecting a 2D window (for Detail Views)."""
    out = []
    for pl in polylines:
        for i in range(len(pl) - 1):
            x0, y0 = pl[i]
            x1, y1 = pl[i + 1]
            if (umin <= x0 <= umax and vmin <= y0 <= vmax) or (umin <= x1 <= umax and vmin <= y1 <= vmax):
                out.append([(x0, y0), (x1, y1)])
    return out


class SheetBuilder:
    def __init__(self, basename, title_l1, title_l2, dwg_no, scale_str, sheet_str,
                 next_assy="—", qty_str="—", mat_str=None, tol_lines=None, rev_desc="INITIAL RELEASE"):
        self.svg_path = os.path.join(OUT_DIR, f"{basename}.svg")
        self.png_path = os.path.join(OUT_DIR, f"{basename}.png")
        self.dxf_path = os.path.join(OUT_DIR, f"{basename}.dxf")

        self.dwg = svgwrite.Drawing(
            self.svg_path,
            size=(f"{SHEET_W}mm", f"{SHEET_H}mm"),
            viewBox=f"0 0 {SHEET_W} {SHEET_H}",
            profile="full",
        )
        self.dwg.defs.add(self.dwg.style("""
            .lbl { font-family: 'DejaVu Sans', 'Liberation Sans', Arial, sans-serif; fill: #0f172a; }
            .mono { font-family: 'DejaVu Sans Mono', 'Liberation Mono', monospace; fill: #0f172a; }
            .dim-txt { font-family: 'DejaVu Sans', 'Liberation Sans', Arial, sans-serif; fill: #0f172a; font-size: 2.95px; font-weight: 500; }
            .note-txt { font-family: 'DejaVu Sans', 'Liberation Sans', Arial, sans-serif; fill: #1e293b; font-size: 2.05px; }
            .tbl-txt { font-family: 'DejaVu Sans', 'Liberation Sans', Arial, sans-serif; fill: #0f172a; font-size: 1.95px; }
            .tbl-hdr { font-family: 'DejaVu Sans', 'Liberation Sans', Arial, sans-serif; fill: #0f172a; font-size: 2.05px; font-weight: 700; }
            .view-ttl { font-family: 'DejaVu Sans', 'Liberation Sans', Arial, sans-serif; fill: #0f172a; font-size: 3.15px; font-weight: 700; letter-spacing: 0.2px; }
            .view-sub { font-family: 'DejaVu Sans', 'Liberation Sans', Arial, sans-serif; fill: #475569; font-size: 2.15px; font-weight: 600; }
        """))
        self.dwg.add(self.dwg.rect((0, 0), (SHEET_W, SHEET_H), fill="#ffffff"))

        self._add_hatch("h_alu1", 45, 2.2, "#1e293b", 0.24)
        self._add_hatch("h_alu2", -45, 2.2, "#1e293b", 0.24)
        self._add_hatch("h_bronze", 45, 1.15, "#0f172a", 0.24)
        self._add_hatch("h_steel", -45, 1.45, "#0f172a", 0.24)

        self.dxf = ezdxf.new("R2010")
        self.msp = self.dxf.modelspace()
        for lname, col, lw in [("VISIBLE", 7, 50), ("HIDDEN", 8, 25), ("CENTER", 1, 18), ("DIM", 4, 18)]:
            self.dxf.layers.add(lname, color=col, lineweight=lw)

        self.draw_border_and_zones()
        self.draw_revision_block(rev_desc)
        self.draw_title_block(title_l1, title_l2, dwg_no, scale_str, sheet_str, next_assy, qty_str, mat_str, tol_lines)

    def _add_hatch(self, pid, angle, spacing, color, sw):
        pat = self.dwg.pattern(id=pid, size=(spacing, spacing), patternUnits="userSpaceOnUse",
                               patternTransform=f"rotate({angle})")
        pat.add(self.dwg.line((0, 0), (0, spacing), stroke=color, stroke_width=sw))
        self.dwg.defs.add(pat)

    def _dxf_line(self, x1, y1, x2, y2, layer="VISIBLE"):
        self.msp.add_line((x1, SHEET_H - y1), (x2, SHEET_H - y2), dxfattribs={"layer": layer})

    def draw_border_and_zones(self):
        self.dwg.add(self.dwg.rect((0.2, 0.2), (SHEET_W - 0.4, SHEET_H - 0.4),
                                   fill="none", stroke="#cbd5e1", stroke_width=0.25))
        fx, fy = MARGIN, MARGIN
        fw, fh = SHEET_W - 2 * MARGIN, SHEET_H - 2 * MARGIN
        self.dwg.add(self.dwg.rect((fx, fy), (fw, fh), fill="none", stroke="#0f172a", stroke_width=0.70))
        zx, zy = MARGIN - 4.8, MARGIN - 4.8
        zw, zh = SHEET_W - 2 * zx, SHEET_H - 2 * zy
        self.dwg.add(self.dwg.rect((zx, zy), (zw, zh), fill="none", stroke="#0f172a", stroke_width=0.28))

        ncols, nrows = 8, 6
        cw, rh = fw / ncols, fh / nrows
        for i in range(ncols):
            num = str(ncols - i)
            cx = fx + (i + 0.5) * cw
            for ty in (fy - 1.5, fy + fh + 3.6):
                self.dwg.add(self.dwg.text(num, insert=(cx, ty), text_anchor="middle",
                                           class_="lbl", font_size="2.55px", font_weight="600"))
            if i > 0:
                tx = fx + i * cw
                self.dwg.add(self.dwg.line((tx, zy), (tx, fy), stroke="#0f172a", stroke_width=0.25))
                self.dwg.add(self.dwg.line((tx, fy + fh), (tx, zy + zh), stroke="#0f172a", stroke_width=0.25))
        for i, let in enumerate(["F", "E", "D", "C", "B", "A"]):
            cy = fy + (i + 0.5) * rh + 0.9
            for tx in (fx - 2.4, fx + fw + 2.4):
                self.dwg.add(self.dwg.text(let, insert=(tx, cy), text_anchor="middle",
                                           class_="lbl", font_size="2.55px", font_weight="600"))
            if i > 0:
                ty = fy + i * rh
                self.dwg.add(self.dwg.line((zx, ty), (fx, ty), stroke="#0f172a", stroke_width=0.25))
                self.dwg.add(self.dwg.line((fx + fw, ty), (zx + zw, ty), stroke="#0f172a", stroke_width=0.25))
        mx, my = SHEET_W / 2, SHEET_H / 2
        for x1, y1, x2, y2 in [
            (mx, zy - 1.5, mx, fy + 3.0), (mx, fy + fh - 3.0, mx, zy + zh + 1.5),
            (zx - 1.5, my, fx + 3.0, my), (fx + fw - 3.0, my, zx + zw + 1.5, my),
        ]:
            self.dwg.add(self.dwg.line((x1, y1), (x2, y2), stroke="#0f172a", stroke_width=0.5))

    def draw_revision_block(self, rev_desc):
        rw = 112.0
        rx, ry = SHEET_W - MARGIN - rw, MARGIN
        rh_hdr, rh_row = 5.0, 5.5
        cols = [("ZONE", 12), ("REV", 10), ("DESCRIPTION", 52), ("DATE", 20), ("APPROVED", 18)]
        self.dwg.add(self.dwg.rect((rx, ry), (rw, rh_hdr + rh_row), fill="#ffffff", stroke="#0f172a", stroke_width=0.5))
        self.dwg.add(self.dwg.rect((rx, ry), (rw, rh_hdr), fill="#f1f5f9", stroke="#0f172a", stroke_width=0.35))
        cx = rx
        for title, w in cols:
            self.dwg.add(self.dwg.text(title, insert=(cx + w / 2, ry + 3.4), text_anchor="middle",
                                       class_="tbl-hdr", font_size="1.95px"))
            cx += w
            if cx < rx + rw - 0.1:
                self.dwg.add(self.dwg.line((cx, ry), (cx, ry + rh_hdr + rh_row), stroke="#0f172a", stroke_width=0.25))
        cx = rx
        for (_, w), val in zip(cols, ["—", "A", rev_desc, "2026-12-22", "ENG"]):
            self.dwg.add(self.dwg.text(val, insert=(cx + w / 2, ry + rh_hdr + 3.7), text_anchor="middle",
                                       class_="tbl-txt", font_size="1.85px"))
            cx += w

    def draw_title_block(self, title_l1, title_l2, dwg_no, scale_str, sheet_str,
                         next_assy, qty_str, mat_str, tol_lines):
        tb_w, tb_h = 158.0, 50.0
        tx, ty = SHEET_W - MARGIN - tb_w, SHEET_H - MARGIN - tb_h
        self.dwg.add(self.dwg.rect((tx, ty), (tb_w, tb_h), fill="#ffffff", stroke="#0f172a", stroke_width=0.65))
        mid_x = tx + 56.0
        self.dwg.add(self.dwg.line((mid_x, ty), (mid_x, ty + tb_h), stroke="#0f172a", stroke_width=0.45))

        # Left column: Tolerances + Third-Angle Projection
        self.dwg.add(self.dwg.line((tx, ty + 31.0), (mid_x, ty + 31.0), stroke="#0f172a", stroke_width=0.35))
        if tol_lines is None:
            tol_lines = [
                ("UNLESS OTHERWISE SPECIFIED:", True, 1.9),
                ("DIMENSIONS IN MILLIMETERS (mm)", False, 1.8),
                ("TOLERANCES:  X     ±0.50", False, 1.9),
                ("             X.X   ±0.20", False, 1.9),
                ("             X.XX  ±0.10", False, 1.9),
                ("ANGLES:      ±0.5°", False, 1.9),
                ("FINISH: Ra 3.2 µm MAX", False, 1.85),
                ("BREAK SHARP EDGES 0.3 MAX", False, 1.8),
            ]
        ly = ty + 4.1
        for txt, bold, fs in tol_lines:
            self.dwg.add(self.dwg.text(txt, insert=(tx + 2.4, ly), class_="mono",
                                       font_size=f"{fs}px", font_weight="700" if bold else "400"))
            ly += 3.35

        self.dwg.add(self.dwg.text("THIRD ANGLE PROJECTION", insert=(tx + 28.0, ty + 34.6),
                                   text_anchor="middle", class_="lbl", font_size="1.95px", font_weight="700"))
        self.dwg.add(self.dwg.text("ASME Y14.5-2018 / Y14.3", insert=(tx + 28.0, ty + 47.7),
                                   text_anchor="middle", class_="lbl", font_size="1.7px", fill="#475569"))
        sy = ty + 40.7
        cx1, cx2, ccx = tx + 13.0, tx + 23.0, tx + 34.5
        self.dwg.add(self.dwg.polygon([(cx1, sy - 2.3), (cx2, sy - 4.2), (cx2, sy + 4.2), (cx1, sy + 2.3)],
                                      fill="none", stroke="#0f172a", stroke_width=0.38))
        self.dwg.add(self.dwg.circle((ccx, sy), r=4.2, fill="none", stroke="#0f172a", stroke_width=0.38))
        self.dwg.add(self.dwg.circle((ccx, sy), r=2.3, fill="none", stroke="#0f172a", stroke_width=0.38))
        for lx1, ly1, lx2, ly2 in [(tx + 10, sy, tx + 25.5, sy), (ccx - 6, sy, ccx + 6, sy), (ccx, sy - 5.5, ccx, sy + 5.5)]:
            self.dwg.add(self.dwg.line((lx1, ly1), (lx2, ly2), stroke="#0f172a", stroke_width=0.18,
                                       stroke_dasharray="4,1.1,0.8,1.1"))

        # Right column
        self.dwg.add(self.dwg.line((mid_x, ty + 11.0), (tx + tb_w, ty + 11.0), stroke="#0f172a", stroke_width=0.35))
        if mat_str:
            self.dwg.add(self.dwg.text(f"MATERIAL: {mat_str}", insert=(mid_x + 2.2, ty + 4.5),
                                       class_="lbl", font_size="2.0px", font_weight="700"))
            self.dwg.add(self.dwg.text(f"NEXT ASSY: {next_assy}   |   QTY REQD PER ASSY: {qty_str}",
                                       insert=(mid_x + 2.2, ty + 8.6), class_="lbl", font_size="1.9px", fill="#334155"))
        else:
            self.dwg.add(self.dwg.text("AEROSPACE PRECISION ASSEMBLIES — AS9100 REV D PACKAGE",
                                       insert=(mid_x + 51.0, ty + 4.6), text_anchor="middle",
                                       class_="lbl", font_size="2.0px", font_weight="700", fill="#334155"))
            self.dwg.add(self.dwg.text("AUTO-DRAFTED FROM ISO-10303-21 STEP B-REP  |  Rokala/as9100d-asme-y145-vlm-dataset",
                                       insert=(mid_x + 51.0, ty + 8.6), text_anchor="middle",
                                       class_="lbl", font_size="1.7px", fill="#64748b"))

        self.dwg.add(self.dwg.line((mid_x, ty + 27.5), (tx + tb_w, ty + 27.5), stroke="#0f172a", stroke_width=0.35))
        self.dwg.add(self.dwg.text("TITLE", insert=(mid_x + 2.0, ty + 14.0), class_="lbl", font_size="1.6px", fill="#64748b"))
        self.dwg.add(self.dwg.text(title_l1, insert=(mid_x + 51.0, ty + 19.6),
                                   text_anchor="middle", class_="lbl", font_size="3.9px", font_weight="700"))
        self.dwg.add(self.dwg.text(title_l2, insert=(mid_x + 51.0, ty + 24.7),
                                   text_anchor="middle", class_="lbl", font_size="3.1px", font_weight="700"))

        self.dwg.add(self.dwg.line((mid_x, ty + 39.0), (tx + tb_w, ty + 39.0), stroke="#0f172a", stroke_width=0.35))
        c1, c2 = mid_x + 17.0, mid_x + 84.0
        self.dwg.add(self.dwg.line((c1, ty + 27.5), (c1, ty + 39.0), stroke="#0f172a", stroke_width=0.35))
        self.dwg.add(self.dwg.line((c2, ty + 27.5), (c2, ty + 39.0), stroke="#0f172a", stroke_width=0.35))
        for lbl, val, lx, vx, fs in [
            ("SIZE", "A3", mid_x + 2.0, mid_x + 8.5, 3.6),
            ("DRAWING / PART NO.", dwg_no, c1 + 2.0, (c1 + c2) / 2, 3.8),
            ("REV", "A", c2 + 2.0, c2 + 9.0, 3.6),
        ]:
            self.dwg.add(self.dwg.text(lbl, insert=(lx, ty + 30.5), class_="lbl", font_size="1.55px", fill="#64748b"))
            self.dwg.add(self.dwg.text(val, insert=(vx, ty + 36.2), text_anchor="middle",
                                       class_="lbl", font_size=f"{fs}px", font_weight="700"))

        d1, d2, d3 = mid_x + 24.0, mid_x + 48.0, mid_x + 76.0
        for dx in (d1, d2, d3):
            self.dwg.add(self.dwg.line((dx, ty + 39.0), (dx, ty + tb_h), stroke="#0f172a", stroke_width=0.35))
        for lbl, val, lx, vx in [
            ("SCALE", scale_str, mid_x + 2.0, mid_x + 12.0),
            ("UNITS", "MM", d1 + 2.0, d1 + 12.0),
            ("DATE", "2026-12-22", d2 + 2.0, d2 + 14.0),
            ("SHEET", sheet_str, d3 + 2.0, d3 + 13.0),
        ]:
            self.dwg.add(self.dwg.text(lbl, insert=(lx, ty + 41.9), class_="lbl", font_size="1.55px", fill="#64748b"))
            self.dwg.add(self.dwg.text(val, insert=(vx, ty + 47.4), text_anchor="middle",
                                       class_="lbl", font_size="2.55px", font_weight="700"))

    def draw_notes(self, notes, header="NOTES (UNLESS OTHERWISE SPECIFIED):", x=None, y=None):
        nx = MARGIN + 5.0 if x is None else x
        ny = MARGIN + 7.5 if y is None else y
        self.dwg.add(self.dwg.text(header, insert=(nx, ny), class_="tbl-hdr", font_size="2.35px"))
        cy = ny + 4.1
        for line in notes:
            self.dwg.add(self.dwg.text(line, insert=(nx, cy), class_="note-txt"))
            cy += 3.25

    def draw_bom(self, rows, top_y_offset=50.0):
        bw = 158.0
        bx = SHEET_W - MARGIN - bw
        cols = [("ITEM", 10), ("PART NUMBER", 31), ("DESCRIPTION", 38), ("QTY", 9), ("MATERIAL / SPEC (REF)", 70)]
        row_h, hdr_h = 4.9, 5.4
        total_h = hdr_h + len(rows) * row_h
        by = SHEET_H - MARGIN - top_y_offset - total_h
        self.dwg.add(self.dwg.rect((bx, by), (bw, total_h), fill="#ffffff", stroke="#0f172a", stroke_width=0.55))
        self.dwg.add(self.dwg.rect((bx, by), (bw, hdr_h), fill="#f1f5f9", stroke="#0f172a", stroke_width=0.35))
        cx = bx
        for title, w in cols:
            self.dwg.add(self.dwg.text(title, insert=(cx + w / 2, by + 3.6), text_anchor="middle",
                                       class_="tbl-hdr", font_size="1.95px"))
            cx += w
            if cx < bx + bw - 0.1:
                self.dwg.add(self.dwg.line((cx, by), (cx, by + total_h), stroke="#0f172a", stroke_width=0.25))
        for idx, rdata in enumerate(rows):
            ry = by + hdr_h + idx * row_h
            self.dwg.add(self.dwg.line((bx, ry), (bx + bw, ry), stroke="#0f172a", stroke_width=0.22))
            cx = bx
            for (title, w), val in zip(cols, rdata):
                anchor = "middle" if title in ("ITEM", "QTY") else "start"
                tx = cx + w / 2 if anchor == "middle" else cx + 1.8
                self.dwg.add(self.dwg.text(val, insert=(tx, ry + 3.35), text_anchor=anchor,
                                           class_="tbl-txt", font_size="1.85px"))
                cx += w
        self.dwg.add(self.dwg.text("PARTS LIST (BILL OF MATERIALS) — DETAILS ON SHEETS 2–5",
                                   insert=(bx + 1.5, by - 1.5), class_="tbl-hdr", font_size="2.1px"))

    def draw_polylines(self, polylines, tx_fn, stroke="#0f172a", stroke_width=0.45,
                       dasharray=None, layer="VISIBLE", opacity=1.0):
        grp = self.dwg.g(fill="none", stroke=stroke, stroke_width=stroke_width,
                         stroke_linecap="round", stroke_linejoin="round", opacity=opacity)
        if dasharray:
            grp.attribs["stroke-dasharray"] = dasharray
        for pl in polylines:
            pts = [tx_fn(x, y) for x, y in pl]
            if len(pts) == 2:
                grp.add(self.dwg.line(pts[0], pts[1]))
                self._dxf_line(pts[0][0], pts[0][1], pts[1][0], pts[1][1], layer=layer)
            elif len(pts) > 2:
                grp.add(self.dwg.polyline(pts))
                for i in range(len(pts) - 1):
                    self._dxf_line(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1], layer=layer)
        self.dwg.add(grp)

    def centerline(self, x1, y1, x2, y2):
        self.dwg.add(self.dwg.line((x1, y1), (x2, y2), stroke="#dc2626", stroke_width=0.17,
                                   stroke_dasharray="5.5,1.4,1.1,1.4"))
        self._dxf_line(x1, y1, x2, y2, layer="CENTER")

    def arrow(self, x, y, dx, dy, size=2.2, color="#0f172a"):
        L = math.hypot(dx, dy) or 1.0
        ux, uy = dx / L, dy / L
        px, py = -uy, ux
        hw = size * 0.24
        self.dwg.add(self.dwg.polygon([
            (x, y),
            (x - ux * size + px * hw, y - uy * size + py * hw),
            (x - ux * size - px * hw, y - uy * size - py * hw),
        ], fill=color, stroke="none"))

    def cutting_plane_v(self, x, y_top, y_bot, label="A", arrow_dir=-1):
        """Vertical cutting plane line with thick ends and directional arrows."""
        self.dwg.add(self.dwg.line((x, y_top), (x, y_bot), stroke="#0f172a", stroke_width=0.25,
                                   stroke_dasharray="6.5,1.4,1.4,1.4,1.4,1.4"))
        self.dwg.add(self.dwg.line((x, y_top), (x, y_top + 4.5), stroke="#0f172a", stroke_width=0.72))
        self.dwg.add(self.dwg.line((x, y_bot), (x, y_bot - 4.5), stroke="#0f172a", stroke_width=0.72))
        for cy in (y_top + 0.4, y_bot - 0.4):
            self.dwg.add(self.dwg.line((x, cy), (x + arrow_dir * 7.0, cy), stroke="#0f172a", stroke_width=0.30))
            self.arrow(x + arrow_dir * 7.6, cy, arrow_dir, 0, size=2.5)
            self.dwg.add(self.dwg.text(label, insert=(x + arrow_dir * 10.6, cy + 1.15),
                                       text_anchor="middle", class_="view-ttl", font_size="3.2px"))

    def dim_h(self, x1, x2, yf1, yf2, y_dim, text, gap=1.2, ext_over=1.5, ext_text_side="right"):
        if x1 > x2:
            x1, x2, yf1, yf2 = x2, x1, yf2, yf1
        for x, yf in ((x1, yf1), (x2, yf2)):
            sgn = -1.0 if y_dim < yf else 1.0
            self.dwg.add(self.dwg.line((x, yf + sgn * gap), (x, y_dim + sgn * ext_over),
                                       stroke="#1e293b", stroke_width=0.19))
        span = abs(x2 - x1)
        tw = max(len(text) * 1.85 + 2.0, 5.5)
        mx = (x1 + x2) / 2.0
        if span > tw + 5.5:
            self.dwg.add(self.dwg.line((x1, y_dim), (mx - tw / 2, y_dim), stroke="#1e293b", stroke_width=0.19))
            self.dwg.add(self.dwg.line((mx + tw / 2, y_dim), (x2, y_dim), stroke="#1e293b", stroke_width=0.19))
            self.arrow(x1, y_dim, -1, 0, 2.1, "#1e293b")
            self.arrow(x2, y_dim, 1, 0, 2.1, "#1e293b")
            self.dwg.add(self.dwg.text(text, insert=(mx, y_dim + 1.0), text_anchor="middle", class_="dim-txt"))
        else:
            self.dwg.add(self.dwg.line((x1 - 4.8, y_dim), (x2 + 4.8, y_dim), stroke="#1e293b", stroke_width=0.19))
            self.arrow(x1, y_dim, 1, 0, 2.1, "#1e293b")
            self.arrow(x2, y_dim, -1, 0, 2.1, "#1e293b")
            if ext_text_side == "right":
                self.dwg.add(self.dwg.text(text, insert=(x2 + 5.8, y_dim + 1.0), text_anchor="start", class_="dim-txt"))
            else:
                self.dwg.add(self.dwg.text(text, insert=(x1 - 5.8, y_dim + 1.0), text_anchor="end", class_="dim-txt"))

    def dim_v(self, y1, y2, xf1, xf2, x_dim, text, gap=1.2, ext_over=1.5, ext_text_side="right"):
        if y1 > y2:
            y1, y2, xf1, xf2 = y2, y1, xf2, xf1
        for y, xf in ((y1, xf1), (y2, xf2)):
            sgn = -1.0 if x_dim < xf else 1.0
            self.dwg.add(self.dwg.line((xf + sgn * gap, y), (x_dim + sgn * ext_over, y),
                                       stroke="#1e293b", stroke_width=0.19))
        my = (y1 + y2) / 2.0
        span = abs(y2 - y1)
        if span > 10.5:
            self.dwg.add(self.dwg.line((x_dim, y1), (x_dim, my - 2.6), stroke="#1e293b", stroke_width=0.19))
            self.dwg.add(self.dwg.line((x_dim, my + 2.6), (x_dim, y2), stroke="#1e293b", stroke_width=0.19))
            self.arrow(x_dim, y1, 0, -1, 2.1, "#1e293b")
            self.arrow(x_dim, y2, 0, 1, 2.1, "#1e293b")
            self.dwg.add(self.dwg.text(text, insert=(x_dim, my + 1.0), text_anchor="middle", class_="dim-txt"))
        else:
            self.dwg.add(self.dwg.line((x_dim, y1 - 4.5), (x_dim, y2 + 4.5), stroke="#1e293b", stroke_width=0.19))
            self.arrow(x_dim, y1, 0, 1, 2.1, "#1e293b")
            self.arrow(x_dim, y2, 0, -1, 2.1, "#1e293b")
            if ext_text_side == "right":
                self.dwg.add(self.dwg.text(text, insert=(x_dim + 1.8, my + 1.0), text_anchor="start", class_="dim-txt"))
            else:
                self.dwg.add(self.dwg.text(text, insert=(x_dim - 1.8, my + 1.0), text_anchor="end", class_="dim-txt"))

    def leader(self, px, py, ex, ey, lines, align="start", dot=False):
        self.dwg.add(self.dwg.line((px, py), (ex, ey), stroke="#1e293b", stroke_width=0.19))
        tail = 4.0 if align == "start" else -4.0
        self.dwg.add(self.dwg.line((ex, ey), (ex + tail, ey), stroke="#1e293b", stroke_width=0.19))
        if dot:
            self.dwg.add(self.dwg.circle((px, py), r=0.52, fill="#1e293b", stroke="none"))
        else:
            self.arrow(px, py, px - ex, py - ey, 2.1, "#1e293b")
        tx = ex + (tail + 1.0 if align == "start" else tail - 1.0)
        y = ey + 0.85
        for line in lines:
            self.dwg.add(self.dwg.text(line, insert=(tx, y), text_anchor=align, class_="dim-txt", font_size="2.4px"))
            y += 2.95

    def datum(self, x, y, letter, side="bottom"):
        box = 4.6
        if side == "bottom":
            self.dwg.add(self.dwg.polygon([(x - 1.6, y), (x + 1.6, y), (x, y + 2.3)], fill="#0f172a"))
            self.dwg.add(self.dwg.line((x, y + 2.3), (x, y + 5.0), stroke="#0f172a", stroke_width=0.26))
            self.dwg.add(self.dwg.rect((x - box / 2, y + 5.0), (box, box), fill="#ffffff", stroke="#0f172a", stroke_width=0.32))
            self.dwg.add(self.dwg.text(letter, insert=(x, y + 8.3), text_anchor="middle",
                                       class_="lbl", font_size="2.65px", font_weight="700"))
        elif side == "top":
            self.dwg.add(self.dwg.polygon([(x - 1.6, y), (x + 1.6, y), (x, y - 2.3)], fill="#0f172a"))
            self.dwg.add(self.dwg.line((x, y - 2.3), (x, y - 5.0), stroke="#0f172a", stroke_width=0.26))
            self.dwg.add(self.dwg.rect((x - box / 2, y - 5.0 - box), (box, box), fill="#ffffff", stroke="#0f172a", stroke_width=0.32))
            self.dwg.add(self.dwg.text(letter, insert=(x, y - 6.3), text_anchor="middle",
                                       class_="lbl", font_size="2.65px", font_weight="700"))
        elif side == "left":
            self.dwg.add(self.dwg.polygon([(x, y - 1.6), (x, y + 1.6), (x - 2.3, y)], fill="#0f172a"))
            self.dwg.add(self.dwg.line((x - 2.3, y), (x - 5.0, y), stroke="#0f172a", stroke_width=0.26))
            self.dwg.add(self.dwg.rect((x - 5.0 - box, y - box / 2), (box, box), fill="#ffffff", stroke="#0f172a", stroke_width=0.32))
            self.dwg.add(self.dwg.text(letter, insert=(x - 5.0 - box / 2, y + 0.95), text_anchor="middle",
                                       class_="lbl", font_size="2.65px", font_weight="700"))
        elif side == "right":
            self.dwg.add(self.dwg.polygon([(x, y - 1.6), (x, y + 1.6), (x + 2.3, y)], fill="#0f172a"))
            self.dwg.add(self.dwg.line((x + 2.3, y), (x + 5.0, y), stroke="#0f172a", stroke_width=0.26))
            self.dwg.add(self.dwg.rect((x + 5.0, y - box / 2), (box, box), fill="#ffffff", stroke="#0f172a", stroke_width=0.32))
            self.dwg.add(self.dwg.text(letter, insert=(x + 5.0 + box / 2, y + 0.95), text_anchor="middle",
                                       class_="lbl", font_size="2.65px", font_weight="700"))

    def gdt(self, x, y, cells):
        """cells = [(text, width, sym)] where sym in {None, 'pos','flat','perp','par','cyl','conc','circ'}."""
        h = 5.0
        cx = x
        for text, w, sym in cells:
            self.dwg.add(self.dwg.rect((cx, y), (w, h), fill="#ffffff", stroke="#0f172a", stroke_width=0.28))
            scx, scy = cx + w / 2, y + h / 2
            if sym == "pos":
                self.dwg.add(self.dwg.circle((scx, scy), r=1.45, fill="none", stroke="#0f172a", stroke_width=0.23))
                self.dwg.add(self.dwg.line((scx - 1.95, scy), (scx + 1.95, scy), stroke="#0f172a", stroke_width=0.20))
                self.dwg.add(self.dwg.line((scx, scy - 1.95), (scx, scy + 1.95), stroke="#0f172a", stroke_width=0.20))
            elif sym == "flat":
                self.dwg.add(self.dwg.polygon([(scx - 1.8, scy + 1.0), (scx + 0.9, scy + 1.0),
                                               (scx + 1.8, scy - 1.0), (scx - 0.9, scy - 1.0)],
                                              fill="none", stroke="#0f172a", stroke_width=0.23))
            elif sym == "perp":
                self.dwg.add(self.dwg.line((scx - 1.6, scy + 1.3), (scx + 1.6, scy + 1.3), stroke="#0f172a", stroke_width=0.24))
                self.dwg.add(self.dwg.line((scx, scy + 1.3), (scx, scy - 1.4), stroke="#0f172a", stroke_width=0.24))
            elif sym == "par":
                self.dwg.add(self.dwg.line((scx - 1.3, scy + 1.3), (scx + 0.1, scy - 1.3), stroke="#0f172a", stroke_width=0.24))
                self.dwg.add(self.dwg.line((scx - 0.1, scy + 1.3), (scx + 1.3, scy - 1.3), stroke="#0f172a", stroke_width=0.24))
            elif sym == "cyl":
                self.dwg.add(self.dwg.circle((scx, scy), r=1.15, fill="none", stroke="#0f172a", stroke_width=0.22))
                self.dwg.add(self.dwg.line((scx - 1.9, scy + 1.4), (scx - 0.2, scy - 1.4), stroke="#0f172a", stroke_width=0.22))
                self.dwg.add(self.dwg.line((scx + 0.2, scy + 1.4), (scx + 1.9, scy - 1.4), stroke="#0f172a", stroke_width=0.22))
            elif sym == "conc":
                self.dwg.add(self.dwg.circle((scx, scy), r=1.5, fill="none", stroke="#0f172a", stroke_width=0.22))
                self.dwg.add(self.dwg.circle((scx, scy), r=0.8, fill="none", stroke="#0f172a", stroke_width=0.22))
            else:
                self.dwg.add(self.dwg.text(text, insert=(scx, y + 3.4), text_anchor="middle",
                                           class_="lbl", font_size="2.25px", font_weight="600"))
            cx += w
        return cx

    def surf_finish(self, x, y, ra="1.6"):
        p0, p1, p2 = (x, y), (x - 1.3, y - 2.3), (x + 2.6, y - 4.5)
        self.dwg.add(self.dwg.polyline([p1, p0, p2], fill="none", stroke="#0f172a", stroke_width=0.23))
        self.dwg.add(self.dwg.line(p1, (x + 1.3, y - 2.3), stroke="#0f172a", stroke_width=0.23))
        self.dwg.add(self.dwg.text(ra, insert=(x - 0.1, y - 2.9), text_anchor="middle",
                                   class_="lbl", font_size="1.8px", font_weight="600"))

    def balloon(self, px, py, bx, by, num):
        self.dwg.add(self.dwg.line((px, py), (bx, by), stroke="#0369a1", stroke_width=0.22))
        self.dwg.add(self.dwg.circle((px, py), r=0.55, fill="#0369a1", stroke="none"))
        self.dwg.add(self.dwg.circle((bx, by), r=3.0, fill="#ffffff", stroke="#0369a1", stroke_width=0.34))
        self.dwg.add(self.dwg.text(str(num), insert=(bx, by + 1.0), text_anchor="middle",
                                   class_="lbl", font_size="2.45px", font_weight="700", fill="#0369a1"))

    def view_label(self, cx, y, title, sub=None):
        self.dwg.add(self.dwg.text(title, insert=(cx, y), text_anchor="middle", class_="view-ttl"))
        if sub:
            self.dwg.add(self.dwg.text(sub, insert=(cx, y + 3.0), text_anchor="middle", class_="view-sub"))

    def save(self):
        self.dwg.save()
        self.dxf.saveas(self.dxf_path)
        cairosvg.svg2png(url=self.svg_path, write_to=self.png_path, output_width=3508, output_height=2480)
        return self.png_path


def fit_iso(iso_vis, box_cx, box_cy, box_w, box_h):
    ix0, iy0, ix1, iy1 = poly_bbox(iso_vis)
    s = min(box_w / max(ix1 - ix0, 1e-3), box_h / max(iy1 - iy0, 1e-3))
    mx, my = (ix0 + ix1) / 2.0, (iy0 + iy1) / 2.0
    return lambda u, v: (box_cx + (u - mx) * s, box_cy - (v - my) * s), s


# ==============================================================================
# SHEET 1 OF 5 — TOP-LEVEL ASSEMBLY DRAWING (ASM-001)
# ==============================================================================
def build_sheet1_assembly(shape, solids):
    sb = SheetBuilder(
        "Sheet1_ASM-001_Assembly",
        "PILLOW BLOCK BEARING", "HOUSING ASSEMBLY",
        "ASM-001", "0.85:1", "1 OF 5",
        rev_desc="INITIAL RELEASE — FULL 5-SHEET MFG PACKAGE",
    )
    sb.draw_notes([
        "1. INTERPRET DRAWING PER ASME Y14.5-2018 & ASME Y14.3.",
        "2. ALL DIMENSIONS IN MILLIMETERS (mm) AT 20°C.",
        "3. COMPLETE DETAIL DRAWINGS FOR CUSTOM PARTS ARE ON:",
        "   SH 2: 1001-PBH-01  |  SH 3: 1001-PBH-02",
        "   SH 4: 1001-PBH-03  |  SH 5: 1001-PBH-04",
        "4. ITEM 5 (NAS1352-08-24) IS COTS PURCHASED HARDWARE.",
        "5. TORQUE ITEM 5 (M8 SHCS) TO 24 ± 2 N·m (DRY FILM LUBE).",
        "6. MATING BORE: Ø32.00 H7 (SH 2/3) × Ø31.90 g6 (SH 4).",
        "7. MATERIAL SPECS ARE PROPOSED NOMINAL AEROSPACE GRADES.",
    ])
    sb.draw_bom([
        ("1", "1001-PBH-01", "BASE HOUSING (SH 2)", "1", "6061-T6 ALUM / AMS-QQ-A-250/11"),
        ("2", "1001-PBH-02", "BEARING CAP (SH 3)", "1", "6061-T6 ALUM / AMS-QQ-A-250/11"),
        ("3", "1001-PBH-03", "BRONZE BUSHING (SH 4)", "1", "C93200 BEARING BRONZE"),
        ("4", "1001-PBH-04", "SHAFT COLLAR (SH 5)", "1", "4140 ALLOY STEEL / AMS 6382"),
        ("5", "NAS1352-08-24", "M8 × 24 SHCS (COTS)", "2", "A286 CRES / PASSIVATED"),
    ], top_y_offset=50.0)

    f_vis, f_hid = hlr_project(shape, (0, -200, 0), (0, -1, 0), (1, 0, 0), True)
    t_vis, t_hid = hlr_project(shape, (0, 0, 200), (0, 0, 1), (1, 0, 0), True)
    r_vis, _ = hlr_project(shape, (200, 0, 0), (1, 0, 0), (0, 1, 0), False)
    iso_vis, _ = hlr_project(shape, (0, 0, 0), (1.0, -1.0, 0.82), (1.0, 1.0, 0.0), False, 0.08)

    SC = 0.85
    fcx, fbot = 96.0, 236.0
    tcx, tcy = 96.0, 102.0
    scx, sbot = 204.0, 236.0
    tf = lambda u, v: (fcx + u * SC, fbot - v * SC)
    tt = lambda u, v: (tcx + u * SC, tcy - v * SC)
    ts = lambda u, v: (scx + u * SC, sbot - v * SC)

    # Front
    sb.draw_polylines(f_hid, tf, "#64748b", 0.22, "2.2,1.1", "HIDDEN")
    sb.draw_polylines(f_vis, tf, "#0f172a", 0.46)
    sb.centerline(*tf(0, -6), *tf(0, 80))
    sb.centerline(*tf(-72, 38), *tf(72, 38))
    for bx in (-25, 25):
        sb.centerline(*tf(bx, 15), *tf(bx, 74))
    sb.cutting_plane_v(tf(0, 0)[0], tf(0, 94)[1], tf(0, -10)[1], "A", -1)
    sb.view_label(fcx, fbot + 26.5, "FRONT VIEW", "SCALE 0.85:1")

    # Top
    sb.draw_polylines(t_hid, tt, "#64748b", 0.20, "2.2,1.1", "HIDDEN")
    sb.draw_polylines(t_vis, tt, "#0f172a", 0.44)
    sb.centerline(*tt(-72, 0), *tt(72, 0))
    sb.centerline(*tt(0, -34), *tt(0, 42))
    for mx in (-49, 49):
        sb.centerline(*tt(mx, -14), *tt(mx, 14))
    sb.view_label(tcx, tcy + 44.0, "TOP VIEW", "SCALE 0.85:1")

    # Section A-A
    sb.draw_polylines(r_vis, ts, "#334155", 0.26, layer="VISIBLE", opacity=0.55)
    hmap = {0: "url(#h_alu1)", 1: "url(#h_alu2)", 2: "url(#h_bronze)", 3: "url(#h_steel)"}
    for idx in (0, 1, 2, 3):
        for loop in chain_segments_to_loops(section_polylines_x(solids[idx], 0.0)):
            sb.dwg.add(sb.dwg.polygon([ts(y, z) for y, z in loop], fill=hmap[idx], stroke="#0f172a", stroke_width=0.42))
    sb.centerline(*ts(0, -6), *ts(0, 80))
    sb.centerline(*ts(-34, 38), *ts(42, 38))
    sb.view_label(scx + 3.0, sbot + 26.5, "SECTION A-A", "SCALE 0.85:1  (AT X = 0)")

    # Iso
    iso_cx, iso_cy = 340.0, 96.0
    ti, _ = fit_iso(iso_vis, iso_cx, iso_cy, 104.0, 102.0)
    sb.draw_polylines(iso_vis, ti, "#0f172a", 0.34)
    sb.view_label(iso_cx, 155.0, "ISOMETRIC VIEW", "NOT TO SCALE (REF ONLY)")

    # Key envelope/interface dims
    sb.dim_h(tf(-65, 0)[0], tf(65, 0)[0], tf(-65, 0)[1], tf(65, 0)[1], tf(0, 0)[1] + 16.5, "130.0 REF")
    sb.dim_h(tf(-25, 68)[0], tf(25, 68)[0], tf(-25, 68)[1], tf(25, 68)[1], tf(0, 74)[1] - 7.5, "50.0")
    sb.dim_v(tf(-65, 38)[1], tf(-65, 0)[1], tf(-65, 38)[0], tf(-65, 0)[0], tf(-65, 0)[0] - 11.5, "38.0")
    sb.dim_v(tf(-34, 74)[1], tf(-65, 0)[1], tf(-34, 74)[0], tf(-65, 0)[0], tf(-65, 0)[0] - 22.0, "74.0 REF")
    sb.datum(fcx - 34.0, fbot, "A", "bottom")
    sb.gdt(fcx - 28.5, fbot + 6.5, [("", 6.5, "flat"), ("0.05", 11.5, None)])
    sb.datum(tf(-65, 38)[0], tf(-65, 38)[1], "B", "left")

    bore_pt = tf(14 * math.cos(math.radians(38)), 38 + 14 * math.sin(math.radians(38)))
    sb.leader(bore_pt[0], bore_pt[1], fcx + 34.0, tf(0, 68)[1], ["Ø28.00 H7 THRU", "ASSY BORE (REF)"])
    sb.surf_finish(fcx + 69.0, tf(0, 68)[1] + 1.0, "0.8")
    sb.gdt(fcx + 38.5, tf(0, 68)[1] + 6.5, [("", 6.5, "pos"), ("Ø0.05", 12.0, None), ("A", 5.5, None), ("B", 5.5, None), ("C", 5.5, None)])

    sb.dim_h(tt(-49, -10)[0], tt(49, -10)[0], tt(-65, -26)[1], tt(65, -26)[1], tt(0, -26)[1] + 9.0, "98.0")
    sb.dim_v(tt(21, 36)[1], tt(21, -28)[1], tt(21, 36)[0], tt(65, -26)[0], tt(65, 0)[0] + 13.5, "64.0 REF")
    sb.dim_v(tt(-65, 26)[1], tt(-65, -26)[1], tt(-65, 26)[0], tt(-65, -26)[0], tt(-65, 0)[0] - 12.5, "52.0")
    sb.leader(*tt(-49, 4), tcx - 48.0, tt(0, 42)[1], ["2× Ø10.5 SLOTS", "FOR M10 MOUNTING"], align="end")
    sb.leader(*tt(25, 4), tcx + 42.0, tt(0, 42)[1], ["2× M8 × 24 SHCS", "TORQUE 24 N·m"])

    sb.dim_h(ts(-28, 38)[0], ts(36, 38)[0], ts(-28, 57)[1], ts(36, 59)[1], ts(0, 74)[1] - 8.5, "64.0 REF")
    sb.dim_v(ts(-28, 57)[1], ts(-28, 19)[1], ts(-28, 57)[0], ts(-28, 19)[0], ts(-28, 38)[0] - 10.5, "Ø38.0")
    sb.dim_v(ts(36, 59)[1], ts(36, 17)[1], ts(36, 59)[0], ts(36, 17)[0], ts(36, 38)[0] + 9.5, "Ø42.0", ext_text_side="right")
    sb.datum(ts(36, 17)[0], ts(36, 17)[1], "C", "bottom")

    sb.balloon(iso_cx - 34, iso_cy + 14, iso_cx - 52, iso_cy + 26, 1)
    sb.balloon(iso_cx - 18, iso_cy - 20, iso_cx - 36, iso_cy - 42, 2)
    sb.balloon(iso_cx - 14, iso_cy + 6, iso_cx - 14, iso_cy + 46, 3)
    sb.balloon(iso_cx + 29, iso_cy - 16, iso_cx + 54, iso_cy + 4, 4)
    sb.balloon(iso_cx + 9, iso_cy - 20, iso_cx + 38, iso_cy - 40, 5)
    return sb.save()


# ==============================================================================
# SHEET 2 OF 5 — BASE HOUSING (1001-PBH-01)
# ==============================================================================
def build_sheet2_base_housing(solid):
    sb = SheetBuilder(
        "Sheet2_1001-PBH-01_Base_Housing",
        "BASE HOUSING", "DETAIL PART — PILLOW BLOCK",
        "1001-PBH-01", "0.85:1", "2 OF 5",
        next_assy="ASM-001", qty_str="1",
        mat_str="6061-T6 ALUM / AMS-QQ-A-250/11",
        rev_desc="INITIAL RELEASE — BASE HOUSING DETAIL",
    )
    sb.draw_notes([
        "1. INTERPRET DRAWING PER ASME Y14.5-2018 & ASME Y14.3.",
        "2. ALL DIMENSIONS IN MILLIMETERS (mm) AT 20°C.",
        "3. FINISH: ANODIZE TYPE II, CLEAR (MIL-A-8625), MASK BORE.",
        "4. REMOVE ALL BURRS & BREAK SHARP EDGES 0.3 × 45° MAX.",
        "5. SURFACE TEXTURE: Ra 3.2 µm UOS; SADDLE BORE Ra 1.6 µm.",
        "6. MATCH-LINE BORE Ø32.00 H7 WITH CAP 1001-PBH-02 AT ASSY.",
        "7. TAPPED HOLES: M8 × 1.25 - 6H, MIN FULL THD 14.0 DEEP.",
    ])

    f_vis, f_hid = hlr_project(solid, (0, -200, 0), (0, -1, 0), (1, 0, 0), True)
    t_vis, t_hid = hlr_project(solid, (0, 0, 200), (0, 0, 1), (1, 0, 0), True)
    r_vis, _ = hlr_project(solid, (200, 0, 0), (1, 0, 0), (0, 1, 0), False)
    iso_vis, _ = hlr_project(solid, (0, 0, 0), (1.0, -1.0, 0.8), (1.0, 1.0, 0.0), False, 0.08)

    SC = 0.85
    fcx, fbot = 100.0, 232.0
    tcx, tcy = 100.0, 110.0
    scx, sbot = 212.0, 232.0
    tf = lambda u, v: (fcx + u * SC, fbot - v * SC)
    tt = lambda u, v: (tcx + u * SC, tcy - v * SC)
    ts = lambda u, v: (scx + u * SC, sbot - v * SC)

    # Front View
    sb.draw_polylines(f_hid, tf, "#64748b", 0.22, "2.2,1.1", "HIDDEN")
    sb.draw_polylines(f_vis, tf, "#0f172a", 0.48)
    sb.centerline(*tf(0, -6), *tf(0, 46))
    sb.centerline(*tf(-72, 38), *tf(72, 38))
    for bx in (-25, 25):
        sb.centerline(*tf(bx, 16), *tf(bx, 43))
    sb.cutting_plane_v(tf(0, 0)[0], tf(0, 62)[1], tf(0, -8)[1], "A", -1)
    sb.view_label(fcx, fbot + 26.5, "FRONT VIEW", "SCALE 0.85:1")

    # Top View
    sb.draw_polylines(t_hid, tt, "#64748b", 0.20, "2.2,1.1", "HIDDEN")
    sb.draw_polylines(t_vis, tt, "#0f172a", 0.46)
    sb.centerline(*tt(-72, 0), *tt(72, 0))
    sb.centerline(*tt(0, -32), *tt(0, 32))
    for mx in (-49, 49):
        sb.centerline(*tt(mx, -14), *tt(mx, 14))
    sb.dwg.add(sb.dwg.circle(tt(49, 0), r=11.0, fill="none", stroke="#0369a1", stroke_width=0.30, stroke_dasharray="3.5,1.5"))
    sb.dwg.add(sb.dwg.text("B", insert=(tt(49, 0)[0] + 9.5, tt(49, 0)[1] - 9.5),
                           class_="view-ttl", font_size="3.1px", fill="#0369a1"))
    sb.view_label(tcx, tcy + 39.5, "TOP VIEW", "SCALE 0.85:1")

    # Section A-A (X=0) — completely clear of Title Block left edge (X=252)!
    sb.draw_polylines(r_vis, ts, "#334155", 0.26, opacity=0.55)
    for loop in chain_segments_to_loops(section_polylines_x(solid, 0.0)):
        sb.dwg.add(sb.dwg.polygon([ts(y, z) for y, z in loop], fill="url(#h_alu1)", stroke="#0f172a", stroke_width=0.45))
    sb.centerline(*ts(-32, 38), *ts(32, 38))
    sb.centerline(*ts(0, -5), *ts(0, 44))
    sb.view_label(scx, sbot + 26.5, "SECTION A-A", "SCALE 0.85:1  (AT X = 0)")

    # Detail B: 2:1 Mounting Slot
    dcx, dcy, dsc = 326.0, 190.0, 2.0
    slot_edges = clip_polylines_box(t_vis, 38.0, 60.0, -14.0, 14.0)
    td = lambda u, v: (dcx + (u - 49.0) * dsc, dcy - v * dsc)
    sb.draw_polylines(slot_edges, td, "#0f172a", 0.48)
    sb.centerline(*td(49, -12), *td(49, 12))
    sb.centerline(*td(40, -3.75), *td(58, -3.75))
    sb.centerline(*td(40, 3.75), *td(58, 3.75))
    sb.dim_h(td(43.75, 0)[0], td(54.25, 0)[0], td(43.75, -3.75)[1], td(54.25, -3.75)[1], td(49, -11.5)[1], "10.50 +0.20/-0.00")
    sb.dim_v(td(54.25, 9.0)[1], td(54.25, -9.0)[1], td(49, 9.0)[0], td(49, -9.0)[0], td(59.5, 0)[0], "18.00")
    sb.dim_v(td(43.75, 3.75)[1], td(43.75, -3.75)[1], td(43.75, 3.75)[0], td(43.75, -3.75)[0], td(39.0, 0)[0], "7.50")
    sb.leader(*td(49 + 5.25 * 0.7, 3.75 + 5.25 * 0.7), dcx + 18.0, dcy - 20.0, ["2× R5.25 TYP", "THRU 14.00 FLANGE"])
    sb.view_label(dcx, dcy + 31.0, "DETAIL B — MOUNTING SLOT", "SCALE 2:1  (2 PLACES)")

    # Isometric Reference
    ti, _ = fit_iso(iso_vis, 344.0, 88.0, 98.0, 74.0)
    sb.draw_polylines(iso_vis, ti, "#0f172a", 0.34)
    sb.view_label(344.0, 132.0, "ISOMETRIC VIEW", "NOT TO SCALE (REF)")

    # Front View dims
    sb.dim_h(tf(-65, 0)[0], tf(65, 0)[0], tf(-65, 0)[1], tf(65, 0)[1], tf(0, 0)[1] + 15.5, "130.00")
    sb.dim_h(tf(-34, 38)[0], tf(34, 38)[0], tf(-34, 38)[1], tf(34, 38)[1], tf(0, 38)[1] - 9.0, "68.00")
    sb.dim_h(tf(-25, 38)[0], tf(25, 38)[0], tf(-25, 38)[1], tf(25, 38)[1], tf(0, 38)[1] - 17.5, "50.00")
    sb.dim_v(tf(-65, 14)[1], tf(-65, 0)[1], tf(-65, 14)[0], tf(-65, 0)[0], tf(-65, 0)[0] - 10.5, "14.00")
    sb.dim_v(tf(-34, 38)[1], tf(-65, 0)[1], tf(-34, 38)[0], tf(-65, 0)[0], tf(-65, 0)[0] - 22.5, "38.00 ±0.05")
    sb.dim_v(tf(29, 38)[1], tf(29, 20)[1], tf(29, 38)[0], tf(29, 20)[0], tf(34, 29)[0] + 10.0, "18.0")
    sb.datum(fcx - 32.0, fbot, "A", "bottom")
    sb.gdt(fcx - 26.0, fbot + 6.0, [("", 6.0, "flat"), ("0.03", 11.0, None)])
    sb.datum(tf(-65, 22)[0], tf(-65, 22)[1], "B", "left")
    sad_pt = tf(16 * math.cos(math.radians(-50)), 38 + 16 * math.sin(math.radians(-50)))
    sb.leader(sad_pt[0], sad_pt[1], fcx + 36.0, tf(0, 50)[1], ["R16.00 (Ø32.00 H7)", "MATCH-BORE W/ CAP"])
    sb.surf_finish(fcx + 76.0, tf(0, 50)[1] + 1.0, "1.6")
    sb.gdt(fcx + 40.5, tf(0, 50)[1] + 6.5, [("", 6.0, "cyl"), ("0.02", 11.0, None)])

    # Top View dims
    sb.dim_h(tt(-49, 0)[0], tt(49, 0)[0], tt(-49, -26)[1], tt(49, -26)[1], tt(0, -26)[1] + 8.5, "98.00 ±0.10")
    sb.dim_v(tt(-65, 26)[1], tt(-65, -26)[1], tt(-65, 26)[0], tt(-65, -26)[0], tt(-65, 0)[0] - 11.5, "52.00")
    sb.dim_v(tt(34, 24)[1], tt(34, -24)[1], tt(34, 24)[0], tt(34, -24)[0], tt(65, 0)[0] + 11.5, "48.00")
    sb.leader(*tt(-25, 4), tcx - 28.0, tt(0, 38)[1], ["2× M8 × 1.25 - 6H", "DEPTH 18.0 (14.0 THD)"], align="end")
    sb.gdt(tcx - 70.0, tt(0, 38)[1] + 6.0, [("", 6.0, "pos"), ("Ø0.15", 11.5, None), ("A", 5.0, None), ("B", 5.0, None), ("C", 5.0, None)])

    # Section A-A dims
    sb.dim_h(ts(-24, 38)[0], ts(24, 38)[0], ts(-24, 38)[1], ts(24, 38)[1], ts(0, 38)[1] - 8.5, "48.00")
    sb.dim_h(ts(-26, 0)[0], ts(26, 0)[0], ts(-26, 0)[1], ts(26, 0)[1], ts(0, 0)[1] + 10.5, "52.00")
    sb.datum(ts(26, 7)[0], ts(26, 7)[1], "C", "right")
    sb.dim_v(ts(24, 38)[1], ts(24, 22)[1], ts(24, 38)[0], ts(24, 22)[0], ts(26, 30)[0] + 9.0, "16.00")
    return sb.save()


# ==============================================================================
# SHEET 3 OF 5 — BEARING CAP (1001-PBH-02)
# ==============================================================================
def build_sheet3_bearing_cap(solid):
    sb = SheetBuilder(
        "Sheet3_1001-PBH-02_Bearing_Cap",
        "BEARING CAP", "DETAIL PART — PILLOW BLOCK",
        "1001-PBH-02", "1.1:1", "3 OF 5",
        next_assy="ASM-001", qty_str="1",
        mat_str="6061-T6 ALUM / AMS-QQ-A-250/11",
        rev_desc="INITIAL RELEASE — BEARING CAP DETAIL",
    )
    sb.draw_notes([
        "1. INTERPRET DRAWING PER ASME Y14.5-2018 & ASME Y14.3.",
        "2. ALL DIMENSIONS IN MILLIMETERS (mm) AT 20°C.",
        "3. FINISH: ANODIZE TYPE II, CLEAR (MIL-A-8625), MASK BORE.",
        "4. REMOVE ALL BURRS & BREAK SHARP EDGES 0.3 × 45° MAX.",
        "5. SURFACE TEXTURE: Ra 3.2 µm UOS; SADDLE BORE Ra 1.6 µm.",
        "6. MATCH-LINE BORE Ø32.00 H7 WITH BASE 1001-PBH-01 AT ASSY.",
        "7. DATUM A IS SPLIT MATING FACE (Z = 38.0 IN ASSEMBLY).",
    ])

    f_vis, f_hid = hlr_project(solid, (0, -200, 0), (0, -1, 0), (1, 0, 0), True)
    t_vis, t_hid = hlr_project(solid, (0, 0, 200), (0, 0, 1), (1, 0, 0), True)
    r_vis, _ = hlr_project(solid, (200, 0, 0), (1, 0, 0), (0, 1, 0), False)
    iso_vis, _ = hlr_project(solid, (0, 0, 0), (1.0, -1.0, 0.8), (1.0, 1.0, 0.0), False, 0.08)

    SC = 1.1
    fcx, fbot = 100.0, 232.0
    tcx, tcy = 100.0, 108.0
    scx, sbot = 216.0, 232.0
    tf = lambda u, v: (fcx + u * SC, fbot - (v - 38.0) * SC)
    tt = lambda u, v: (tcx + u * SC, tcy - v * SC)
    ts = lambda u, v: (scx + u * SC, sbot - (v - 38.0) * SC)

    # Front View
    sb.draw_polylines(f_hid, tf, "#64748b", 0.22, "2.2,1.1", "HIDDEN")
    sb.draw_polylines(f_vis, tf, "#0f172a", 0.48)
    sb.centerline(*tf(0, 32), *tf(0, 79))
    sb.centerline(*tf(-40, 38), *tf(40, 38))
    for bx in (-25, 25):
        sb.centerline(*tf(bx, 33), *tf(bx, 66))
    sb.cutting_plane_v(tf(0, 38)[0], tf(0, 92)[1], tf(0, 28)[1], "A", -1)
    sb.view_label(fcx, fbot + 26.5, "FRONT VIEW", "SCALE 1.1:1")

    # Top View
    sb.draw_polylines(t_hid, tt, "#64748b", 0.20, "2.2,1.1", "HIDDEN")
    sb.draw_polylines(t_vis, tt, "#0f172a", 0.46)
    sb.centerline(*tt(-42, 0), *tt(42, 0))
    sb.centerline(*tt(0, -30), *tt(0, 30))
    for bx in (-25, 25):
        sb.centerline(*tt(bx, -10), *tt(bx, 10))
    sb.view_label(tcx, tcy + 38.5, "TOP VIEW", "SCALE 1.1:1")

    # Section A-A
    sb.draw_polylines(r_vis, ts, "#334155", 0.26, opacity=0.55)
    for loop in chain_segments_to_loops(section_polylines_x(solid, 0.0)):
        sb.dwg.add(sb.dwg.polygon([ts(y, z) for y, z in loop], fill="url(#h_alu2)", stroke="#0f172a", stroke_width=0.45))
    sb.centerline(*ts(0, 32), *ts(0, 79))
    sb.centerline(*ts(-30, 38), *ts(30, 38))
    sb.view_label(scx, sbot + 26.5, "SECTION A-A", "SCALE 1.1:1  (AT X = 0)")

    # Iso
    ti, _ = fit_iso(iso_vis, 342.0, 106.0, 102.0, 96.0)
    sb.draw_polylines(iso_vis, ti, "#0f172a", 0.34)
    sb.view_label(342.0, 162.0, "ISOMETRIC VIEW", "NOT TO SCALE (REF)")

    # Front dims
    sb.dim_h(tf(-34, 38)[0], tf(34, 38)[0], tf(-34, 38)[1], tf(34, 38)[1], fbot + 13.0, "68.00")
    sb.dim_h(tf(-25, 60)[0], tf(25, 60)[0], tf(-25, 60)[1], tf(25, 60)[1], tf(0, 74)[1] - 5.5, "50.00 ±0.10")
    sb.dim_h(tf(-17, 74)[0], tf(17, 74)[0], tf(-17, 74)[1], tf(17, 74)[1], tf(0, 74)[1] - 13.0, "34.00")
    sb.dim_v(tf(-34, 60)[1], tf(-34, 38)[1], tf(-34, 60)[0], tf(-34, 38)[0], tf(-34, 38)[0] - 11.5, "22.00")
    sb.dim_v(tf(-17, 74)[1], tf(-34, 38)[1], tf(-17, 74)[0], tf(-34, 38)[0], tf(-34, 38)[0] - 24.0, "36.00")
    sb.dim_v(tf(17, 74)[1], tf(34, 60)[1], tf(17, 74)[0], tf(34, 60)[0], tf(34, 60)[0] + 10.5, "14.00")
    sb.datum(fcx - 22.0, fbot, "A", "bottom")
    sb.gdt(fcx - 16.0, fbot + 5.8, [("", 6.0, "flat"), ("0.03", 11.0, None)])
    sb.datum(tf(-34, 49)[0], tf(-34, 49)[1], "B", "left")

    sad_pt = tf(16 * math.cos(math.radians(48)), 38 + 16 * math.sin(math.radians(48)))
    sb.leader(sad_pt[0], sad_pt[1], fcx + 35.0, tf(0, 56)[1], ["R16.00 (Ø32.00 H7)", "SADDLE BORE"])
    sb.surf_finish(fcx + 74.5, tf(0, 56)[1] + 1.0, "1.6")

    # Top dims
    sb.dim_v(tt(-34, 24)[1], tt(-34, -24)[1], tt(-34, 24)[0], tt(-34, -24)[0], tt(-34, 0)[0] - 11.5, "48.00")
    sb.dim_v(tt(17, 22)[1], tt(17, -22)[1], tt(34, 22)[0], tt(34, -22)[0], tt(34, 0)[0] + 11.5, "44.00")
    sb.leader(*tt(-25, 4.3), tcx - 32.0, tt(0, 34)[1], ["2× Ø8.60 +0.20/-0.00", "THRU (FOR M8 SHCS)"], align="end")
    sb.gdt(tcx - 72.0, tt(0, 34)[1] + 6.0, [("", 6.0, "pos"), ("Ø0.15", 11.5, None), ("A", 5.0, None), ("B", 5.0, None), ("C", 5.0, None)])

    # Section A-A dims
    sb.dim_h(ts(-24, 38)[0], ts(24, 38)[0], ts(-24, 38)[1], ts(24, 38)[1], sbot + 13.0, "48.00")
    sb.dim_h(ts(-22, 74)[0], ts(22, 74)[0], ts(-22, 74)[1], ts(22, 74)[1], ts(0, 74)[1] - 7.5, "44.00")
    sb.datum(ts(24, 57)[0], ts(24, 57)[1], "C", "right")
    sb.dim_v(ts(24, 54)[1], ts(24, 38)[1], ts(24, 54)[0], ts(24, 38)[0], ts(24, 46)[0] + 11.5, "16.00")
    return sb.save()


# ==============================================================================
# SHEET 4 OF 5 — BRONZE BUSHING (1001-PBH-03)
# ==============================================================================
def build_sheet4_bronze_bushing(solid):
    sb = SheetBuilder(
        "Sheet4_1001-PBH-03_Bronze_Bushing",
        "BRONZE BUSHING", "FLANGED SLEEVE — DETAIL PART",
        "1001-PBH-03", "1.65:1", "4 OF 5",
        next_assy="ASM-001", qty_str="1",
        mat_str="C93200 BEARING BRONZE (SAE 660)",
        rev_desc="INITIAL RELEASE — BRONZE BUSHING DETAIL",
    )
    sb.draw_notes([
        "1. INTERPRET DRAWING PER ASME Y14.5-2018 & ASME Y14.3.",
        "2. ALL DIMENSIONS IN MILLIMETERS (mm) AT 20°C.",
        "3. MATERIAL: C93200 CONTINUOUS-CAST BEARING BRONZE.",
        "4. BORE ID Ø28.00 H7 (+0.021/-0.000), Ra 0.8 µm FINISH.",
        "5. BARREL OD Ø31.90 g6 (-0.009/-0.025), SLIP FIT IN Ø32 H7.",
        "6. CHAMFER ALL EXTERNAL/INTERNAL EDGES 0.5 × 45° MAX.",
        "7. REMOVE ALL BURRS; NO NICKS OR TOOL MARKS ON BORE.",
    ])

    f_vis, f_hid = hlr_project(solid, (0, -150, 0), (0, -1, 0), (1, 0, 0), True)
    iso_vis, _ = hlr_project(solid, (0, 0, 0), (1.0, -1.0, 0.72), (1.0, 1.0, 0.0), False, 0.06)

    SC = 1.65
    fcx, fcy = 96.0, 168.0
    scx, scy = 222.0, 168.0
    tf = lambda u, v: (fcx + u * SC, fcy - (v - 38.0) * SC)
    ts = lambda u, v: (scx + u * SC, scy - (v - 38.0) * SC)

    # Front End View
    sb.draw_polylines(f_hid, tf, "#64748b", 0.22, "2.2,1.1", "HIDDEN")
    sb.draw_polylines(f_vis, tf, "#0f172a", 0.50)
    sb.centerline(*tf(-26, 38), *tf(26, 38))
    sb.centerline(*tf(0, 12), *tf(0, 64))
    sb.cutting_plane_v(fcx, tf(0, 68)[1], tf(0, 8)[1], "A", -1)
    sb.view_label(fcx, fcy + 58.0, "END VIEW", "SCALE 1.65:1")

    # Full Section A-A
    for loop in chain_segments_to_loops(section_polylines_x(solid, 0.0)):
        sb.dwg.add(sb.dwg.polygon([ts(y, z) for y, z in loop], fill="url(#h_bronze)", stroke="#0f172a", stroke_width=0.46))
    for z_val in (24.0, 52.0):
        sb.dwg.add(sb.dwg.line(ts(-28, z_val), ts(24, z_val), stroke="#0f172a", stroke_width=0.44))
    sb.dwg.add(sb.dwg.line(ts(-28, 19), ts(-28, 57), stroke="#0f172a", stroke_width=0.44))
    sb.dwg.add(sb.dwg.line(ts(-24, 19), ts(-24, 57), stroke="#0f172a", stroke_width=0.40))
    sb.dwg.add(sb.dwg.line(ts(24, 22.05), ts(24, 53.95), stroke="#0f172a", stroke_width=0.44))
    sb.centerline(*ts(-38, 38), *ts(34, 38))
    sb.view_label(scx - 4.0, scy + 62.0, "SECTION A-A", "SCALE 1.65:1  (FULL AXIAL SECTION)")

    # Iso
    ti, _ = fit_iso(iso_vis, 344.0, 102.0, 86.0, 86.0)
    sb.draw_polylines(iso_vis, ti, "#0f172a", 0.36)
    sb.view_label(344.0, 152.0, "ISOMETRIC VIEW", "NOT TO SCALE (REF)")

    # End View dims
    bore_pt = tf(14 * math.cos(math.radians(40)), 38 + 14 * math.sin(math.radians(40)))
    sb.leader(bore_pt[0], bore_pt[1], fcx + 26.0, tf(0, 62)[1], ["Ø28.00 H7 THRU", "+0.021 / -0.000"])
    sb.surf_finish(fcx + 62.0, tf(0, 62)[1] + 1.0, "0.8")
    od_pt = tf(-19 * math.cos(math.radians(40)), 38 + 19 * math.sin(math.radians(40)))
    sb.leader(od_pt[0], od_pt[1], fcx - 32.0, tf(0, 60)[1], ["Ø38.00 ±0.10", "FLANGE OD"], align="end")

    # Section A-A dims (generous separation between Ø31.90 g6 & Ø28.00 H7!)
    sb.dim_h(ts(-28, 57)[0], ts(24, 57)[0], ts(-28, 57)[1], ts(24, 54)[1], ts(0, 57)[1] - 18.0, "52.00 ±0.10")
    sb.dim_h(ts(-28, 57)[0], ts(-24, 57)[0], ts(-28, 57)[1], ts(-24, 57)[1], ts(0, 57)[1] - 8.5, "4.00", ext_text_side="left")
    sb.dim_h(ts(-24, 19)[0], ts(24, 22)[0], ts(-24, 19)[1], ts(24, 22)[1], ts(0, 19)[1] + 11.0, "48.00 ±0.10")
    sb.dim_v(ts(24, 53.95)[1], ts(24, 22.05)[1], ts(24, 53.95)[0], ts(24, 22.05)[0], ts(24, 38)[0] + 16.0, "Ø31.90 g6")
    sb.dim_v(ts(24, 52)[1], ts(24, 24)[1], ts(24, 52)[0], ts(24, 24)[0], ts(24, 38)[0] + 38.0, "Ø28.00 H7")
    sb.surf_finish(ts(0, 52)[0], ts(0, 52)[1] + 0.0, "0.8")
    # Datums & GD&T cleanly spaced
    sb.datum(ts(-24, 24)[0], ts(-24, 19)[1], "A", "bottom")
    sb.datum(ts(-28, 38)[0], ts(-28, 38)[1], "B", "left")
    sb.gdt(scx - 42.0, scy + 46.5, [("", 6.0, "conc"), ("Ø0.02", 11.5, None), ("B", 5.0, None)])
    sb.gdt(scx - 12.0, scy + 46.5, [("", 6.0, "perp"), ("0.02", 11.5, None), ("B", 5.0, None)])
    sb.gdt(scx + 18.0, scy + 46.5, [("", 6.0, "cyl"), ("0.01", 11.5, None)])
    return sb.save()


# ==============================================================================
# SHEET 5 OF 5 — SHAFT COLLAR (1001-PBH-04)
# ==============================================================================
def build_sheet5_shaft_collar(solid):
    sb = SheetBuilder(
        "Sheet5_1001-PBH-04_Shaft_Collar",
        "SHAFT COLLAR", "RETAINING COLLAR — DETAIL PART",
        "1001-PBH-04", "1.8:1", "5 OF 5",
        next_assy="ASM-001", qty_str="1",
        mat_str="4140 ALLOY STEEL / AMS 6382",
        rev_desc="INITIAL RELEASE — SHAFT COLLAR DETAIL",
    )
    sb.draw_notes([
        "1. INTERPRET DRAWING PER ASME Y14.5-2018 & ASME Y14.3.",
        "2. ALL DIMENSIONS IN MILLIMETERS (mm) AT 20°C.",
        "3. MATERIAL: 4140 ALLOY STEEL, 28–32 HRC.",
        "4. FINISH: BLACK OXIDE COATING PER MIL-DTL-13924.",
        "5. BORE ID Ø28.00 H7 (+0.021/-0.000), Ra 1.6 µm FINISH.",
        "6. BREAK ALL SHARP EDGES 0.5 × 45° MAX CHAMFER.",
        "7. REMOVE ALL BURRS PRIOR TO SURFACE TREATMENT.",
    ])

    f_vis, f_hid = hlr_project(solid, (0, -150, 0), (0, -1, 0), (1, 0, 0), True)
    iso_vis, _ = hlr_project(solid, (0, 0, 0), (1.0, -1.0, 0.72), (1.0, 1.0, 0.0), False, 0.06)

    SC = 1.8
    fcx, fcy = 104.0, 168.0
    scx, scy = 228.0, 168.0
    tf = lambda u, v: (fcx + u * SC, fcy - (v - 38.0) * SC)
    ts = lambda u, v: (scx + (u - 31.0) * SC, scy - (v - 38.0) * SC)

    # Front End View
    sb.draw_polylines(f_hid, tf, "#64748b", 0.22, "2.2,1.1", "HIDDEN")
    sb.draw_polylines(f_vis, tf, "#0f172a", 0.50)
    sb.centerline(*tf(-28, 38), *tf(28, 38))
    sb.centerline(*tf(0, 10), *tf(0, 66))
    sb.cutting_plane_v(fcx, tf(0, 69)[1], tf(0, 9)[1], "A", -1)
    sb.view_label(fcx, fcy + 64.0, "END VIEW", "SCALE 1.8:1")

    # Full Section A-A
    for loop in chain_segments_to_loops(section_polylines_x(solid, 0.0)):
        sb.dwg.add(sb.dwg.polygon([ts(y, z) for y, z in loop], fill="url(#h_steel)", stroke="#0f172a", stroke_width=0.46))
    for z_val in (24.0, 52.0):
        sb.dwg.add(sb.dwg.line(ts(26, z_val), ts(36, z_val), stroke="#0f172a", stroke_width=0.44))
    sb.dwg.add(sb.dwg.line(ts(26, 17), ts(26, 59), stroke="#0f172a", stroke_width=0.44))
    sb.dwg.add(sb.dwg.line(ts(36, 17), ts(36, 59), stroke="#0f172a", stroke_width=0.44))
    sb.centerline(*ts(18, 38), *ts(44, 38))
    sb.view_label(scx, scy + 64.0, "SECTION A-A", "SCALE 1.8:1  (FULL AXIAL SECTION)")

    # Iso
    ti, _ = fit_iso(iso_vis, 344.0, 106.0, 86.0, 86.0)
    sb.draw_polylines(iso_vis, ti, "#0f172a", 0.36)
    sb.view_label(344.0, 156.0, "ISOMETRIC VIEW", "NOT TO SCALE (REF)")

    # End View dims
    bore_pt = tf(14 * math.cos(math.radians(40)), 38 + 14 * math.sin(math.radians(40)))
    sb.leader(bore_pt[0], bore_pt[1], fcx + 30.0, tf(0, 62)[1], ["Ø28.00 H7 THRU", "+0.021 / -0.000"])
    sb.surf_finish(fcx + 65.0, tf(0, 62)[1] + 1.0, "1.6")
    od_pt = tf(-21 * math.cos(math.radians(40)), 38 + 21 * math.sin(math.radians(40)))
    sb.leader(od_pt[0], od_pt[1], fcx - 32.0, tf(0, 60)[1], ["Ø42.00 ±0.10", "COLLAR OD"], align="end")

    # Section A-A dims (zero collisions with Datum B!)
    sb.dim_h(ts(26, 59)[0], ts(36, 59)[0], ts(26, 59)[1], ts(36, 59)[1], ts(31, 59)[1] - 11.0, "10.00 ±0.05")
    sb.dim_v(ts(36, 59)[1], ts(36, 17)[1], ts(36, 59)[0], ts(36, 17)[0], ts(36, 38)[0] + 16.0, "Ø42.00")
    sb.dim_v(ts(26, 52)[1], ts(26, 24)[1], ts(26, 52)[0], ts(26, 24)[0], ts(26, 38)[0] - 15.0, "Ø28.00 H7")
    sb.surf_finish(ts(31, 52)[0], ts(31, 52)[1], "1.6")
    sb.datum(ts(26, 17)[0], ts(26, 17)[1], "A", "bottom")
    sb.datum(ts(36, 48)[0], ts(36, 48)[1], "B", "right")
    sb.gdt(scx - 36.0, scy + 49.0, [("", 6.0, "par"), ("0.02", 11.5, None), ("A", 5.0, None)])
    sb.gdt(scx - 8.0, scy + 49.0, [("", 6.0, "perp"), ("0.02", 11.5, None), ("A", 5.0, None)])
    sb.gdt(scx + 20.0, scy + 49.0, [("", 6.0, "cyl"), ("0.01", 11.5, None)])
    return sb.save()


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    print("Loading STEP:", STEP_PATH)
    shape, solids = load_step(STEP_PATH)
    print(f"Loaded {len(solids)} solids.")

    png_paths = []
    for name, fn in [
        ("Sheet 1/5 (Assembly ASM-001)", lambda: build_sheet1_assembly(shape, solids)),
        ("Sheet 2/5 (1001-PBH-01 Base Housing)", lambda: build_sheet2_base_housing(solids[0])),
        ("Sheet 3/5 (1001-PBH-02 Bearing Cap)", lambda: build_sheet3_bearing_cap(solids[1])),
        ("Sheet 4/5 (1001-PBH-03 Bronze Bushing)", lambda: build_sheet4_bronze_bushing(solids[2])),
        ("Sheet 5/5 (1001-PBH-04 Shaft Collar)", lambda: build_sheet5_shaft_collar(solids[3])),
    ]:
        print("Generating", name, "...")
        png_paths.append(fn())

    # Combine all 5 PNGs into a single crisp multi-page A3 PDF package
    pdf_path = os.path.join(OUT_DIR, "ASM-001_COMPLETE_DRAWING_PACKAGE.pdf")
    imgs = [Image.open(p).convert("RGB") for p in png_paths]
    imgs[0].save(pdf_path, save_all=True, append_images=imgs[1:], resolution=212.0)
    print(f"\nCOMPLETE 5-SHEET PACKAGE GENERATED:\n  PDF: {pdf_path}")
    for p in png_paths:
        print(f"  PNG: {p}")


if __name__ == "__main__":
    main()
