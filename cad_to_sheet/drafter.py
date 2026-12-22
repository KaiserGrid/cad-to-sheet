"""
Generic OpenCASCADE HLR + Section multi-sheet A3 drawing package generator.
Works for ANY AssemblyAnalysis produced by analyzer.py — zero part-specific hardcoding.
Outputs: per-sheet SVG, 300-DPI PNG, layered DXF (R2010), and combined multi-page PDF.
"""

import math
import os
from typing import Callable, Dict, List, Optional, Tuple

import cairosvg
import ezdxf
import svgwrite
from PIL import Image

from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.BRepAlgoAPI import BRepAlgoAPI_Section
from OCP.BRepLib import BRepLib
from OCP.GCPnts import GCPnts_QuasiUniformDeflection
from OCP.GeomAbs import GeomAbs_Line
from OCP.HLRAlgo import HLRAlgo_Projector
from OCP.HLRBRep import HLRBRep_Algo, HLRBRep_HLRToShape
from OCP.TopAbs import TopAbs_EDGE
from OCP.TopExp import TopExp_Explorer
from OCP.TopoDS import TopoDS
from OCP.gp import gp_Ax2, gp_Dir, gp_Pln, gp_Pnt

from .analyzer import AssemblyAnalysis, PartInfo

SHEET_W, SHEET_H = 420.0, 297.0
MARGIN = 10.0

HATCH_IDS = ["h_a1", "h_a2", "h_b1", "h_b2", "h_c1", "h_c2"]


def _sample_edges_2d(compound, deflection: float = 0.05) -> List[List[Tuple[float, float]]]:
    if compound.IsNull():
        return []
    out = []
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
                    out.append([(p0.X(), p0.Y()), (p1.X(), p1.Y())])
            else:
                disc = GCPnts_QuasiUniformDeflection(curve, deflection)
                if disc.IsDone() and disc.NbPoints() >= 2:
                    out.append([(disc.Value(i).X(), disc.Value(i).Y()) for i in range(1, disc.NbPoints() + 1)])
        except Exception:
            pass
        exp.Next()
    return out


def _dedup_polylines(polylines, prec: int = 2):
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


def hlr_project(shape, view_dir, x_dir, include_hidden: bool = True, deflection: float = 0.05):
    ax2 = gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(*view_dir), gp_Dir(*x_dir))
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
            vis.extend(_sample_edges_2d(comp, deflection=deflection))
    if include_hidden:
        for comp in (hts.HCompound(), hts.OutLineHCompound()):
            if not comp.IsNull():
                hid.extend(_sample_edges_2d(comp, deflection=deflection))
    return _dedup_polylines(vis), _dedup_polylines(hid), proj


def _section_loops(solid, plane_pt, plane_normal, u_axis, v_axis, deflection: float = 0.05):
    """Exact B-Rep plane intersection projected into 2D (u, v) loops for hatching."""
    pln = gp_Pln(gp_Pnt(*plane_pt), gp_Dir(*plane_normal))
    sec = BRepAlgoAPI_Section(solid, pln, False)
    sec.ComputePCurveOn1(True)
    sec.Approximation(True)
    sec.Build()
    if not sec.IsDone():
        return []

    def proj2d(p):
        vx, vy, vz = p.X() - plane_pt[0], p.Y() - plane_pt[1], p.Z() - plane_pt[2]
        return (vx * u_axis[0] + vy * u_axis[1] + vz * u_axis[2],
                vx * v_axis[0] + vy * v_axis[1] + vz * v_axis[2])

    segs = []
    exp = TopExp_Explorer(sec.Shape(), TopAbs_EDGE)
    while exp.More():
        edge = TopoDS.Edge(exp.Current())
        try:
            curve = BRepAdaptor_Curve(edge)
            if curve.GetType() == GeomAbs_Line:
                p0, p1 = curve.Value(curve.FirstParameter()), curve.Value(curve.LastParameter())
                segs.append([proj2d(p0), proj2d(p1)])
            else:
                disc = GCPnts_QuasiUniformDeflection(curve, deflection)
                if disc.IsDone() and disc.NbPoints() >= 2:
                    segs.append([proj2d(disc.Value(i)) for i in range(1, disc.NbPoints() + 1)])
        except Exception:
            pass
        exp.Next()

    # Chain unordered segments into closed polygon loops
    rem = [list(s) for s in segs if len(s) >= 2]
    loops = []
    tol = 0.35
    while rem:
        cur = rem.pop(0)
        changed = True
        while changed:
            changed = False
            if len(cur) >= 3 and math.hypot(cur[0][0] - cur[-1][0], cur[0][1] - cur[-1][1]) < tol:
                break
            end = cur[-1]
            bi, brev, bd = None, False, tol
            for i, s in enumerate(rem):
                d0 = math.hypot(s[0][0] - end[0], s[0][1] - end[1])
                d1 = math.hypot(s[-1][0] - end[0], s[-1][1] - end[1])
                if d0 < bd:
                    bd, bi, brev = d0, i, False
                if d1 < bd:
                    bd, bi, brev = d1, i, True
            if bi is not None:
                s = rem.pop(bi)
                if brev:
                    s.reverse()
                cur.extend(s[1:])
                changed = True
        if len(cur) >= 3:
            loops.append(cur)
    return loops


def _poly_bbox(polylines):
    xs = [x for pl in polylines for x, _ in pl]
    ys = [y for pl in polylines for _, y in pl]
    if not xs:
        return (-1.0, -1.0, 1.0, 1.0)
    return min(xs), min(ys), max(xs), max(ys)


def _fit_transform(bounds, box_cx: float, box_cy: float, box_w: float, box_h: float, scale: Optional[float] = None):
    x0, y0, x1, y1 = bounds
    w, h = max(x1 - x0, 1e-3), max(y1 - y0, 1e-3)
    s = scale if scale is not None else min(box_w / w, box_h / h)
    mx, my = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    return (lambda u, v: (box_cx + (u - mx) * s, box_cy - (v - my) * s)), s


class SheetCanvas:
    def __init__(self, out_dir: str, basename: str, title_l1: str, title_l2: str,
                 dwg_no: str, scale_str: str, sheet_str: str, standard: str = "ASME",
                 next_assy: str = "—", qty_str: str = "—", mat_str: Optional[str] = None,
                 rev_desc: str = "INITIAL RELEASE (AUTO-DRAFT)"):
        self.svg_path = os.path.join(out_dir, f"{basename}.svg")
        self.png_path = os.path.join(out_dir, f"{basename}.png")
        self.dxf_path = os.path.join(out_dir, f"{basename}.dxf")
        self.standard = standard

        self.dwg = svgwrite.Drawing(
            self.svg_path, size=(f"{SHEET_W}mm", f"{SHEET_H}mm"),
            viewBox=f"0 0 {SHEET_W} {SHEET_H}", profile="full",
        )
        self.dwg.defs.add(self.dwg.style("""
            .lbl { font-family: 'DejaVu Sans', 'Liberation Sans', Arial, sans-serif; fill: #0f172a; }
            .mono { font-family: 'DejaVu Sans Mono', 'Liberation Mono', monospace; fill: #0f172a; }
            .dim-txt { font-family: 'DejaVu Sans', 'Liberation Sans', Arial, sans-serif; fill: #0f172a; font-size: 2.75px; font-weight: 500; }
            .note-txt { font-family: 'DejaVu Sans', 'Liberation Sans', Arial, sans-serif; fill: #1e293b; font-size: 1.95px; }
            .tbl-txt { font-family: 'DejaVu Sans', 'Liberation Sans', Arial, sans-serif; fill: #0f172a; font-size: 1.80px; }
            .tbl-hdr { font-family: 'DejaVu Sans', 'Liberation Sans', Arial, sans-serif; fill: #0f172a; font-size: 1.90px; font-weight: 700; }
            .view-ttl { font-family: 'DejaVu Sans', 'Liberation Sans', Arial, sans-serif; fill: #0f172a; font-size: 2.95px; font-weight: 700; letter-spacing: 0.2px; }
            .view-sub { font-family: 'DejaVu Sans', 'Liberation Sans', Arial, sans-serif; fill: #475569; font-size: 2.0px; font-weight: 600; }
        """))
        self.dwg.add(self.dwg.rect((0, 0), (SHEET_W, SHEET_H), fill="#ffffff"))

        for hid, ang, sp in [
            ("h_a1", 45, 2.2), ("h_a2", -45, 2.2),
            ("h_b1", 45, 1.2), ("h_b2", -45, 1.45),
            ("h_c1", 30, 1.8), ("h_c2", -60, 1.8),
        ]:
            pat = self.dwg.pattern(id=hid, size=(sp, sp), patternUnits="userSpaceOnUse",
                                   patternTransform=f"rotate({ang})")
            pat.add(self.dwg.line((0, 0), (0, sp), stroke="#1e293b", stroke_width=0.22))
            self.dwg.defs.add(pat)

        self.dxf = ezdxf.new("R2010")
        self.msp = self.dxf.modelspace()
        for lname, col, lw in [("VISIBLE", 7, 50), ("HIDDEN", 8, 25), ("CENTER", 1, 18), ("DIM", 4, 18)]:
            self.dxf.layers.add(lname, color=col, lineweight=lw)

        self._draw_border_and_zones()
        self._draw_revision_block(rev_desc)
        self._draw_title_block(title_l1, title_l2, dwg_no, scale_str, sheet_str, next_assy, qty_str, mat_str)

    def _dxf_line(self, x1, y1, x2, y2, layer="VISIBLE"):
        self.msp.add_line((x1, SHEET_H - y1), (x2, SHEET_H - y2), dxfattribs={"layer": layer})

    def _draw_border_and_zones(self):
        self.dwg.add(self.dwg.rect((0.2, 0.2), (SHEET_W - 0.4, SHEET_H - 0.4),
                                   fill="none", stroke="#cbd5e1", stroke_width=0.25))
        fx, fy, fw, fh = MARGIN, MARGIN, SHEET_W - 2 * MARGIN, SHEET_H - 2 * MARGIN
        self.dwg.add(self.dwg.rect((fx, fy), (fw, fh), fill="none", stroke="#0f172a", stroke_width=0.70))
        zx, zy = MARGIN - 4.8, MARGIN - 4.8
        zw, zh = SHEET_W - 2 * zx, SHEET_H - 2 * zy
        self.dwg.add(self.dwg.rect((zx, zy), (zw, zh), fill="none", stroke="#0f172a", stroke_width=0.28))
        ncols, nrows = 8, 6
        cw, rh = fw / ncols, fh / nrows
        for i in range(ncols):
            num = str(ncols - i) if self.standard == "ASME" else str(i + 1)
            cx = fx + (i + 0.5) * cw
            for ty in (fy - 1.5, fy + fh + 3.6):
                self.dwg.add(self.dwg.text(num, insert=(cx, ty), text_anchor="middle",
                                           class_="lbl", font_size="2.5px", font_weight="600"))
            if i > 0:
                tx = fx + i * cw
                self.dwg.add(self.dwg.line((tx, zy), (tx, fy), stroke="#0f172a", stroke_width=0.25))
                self.dwg.add(self.dwg.line((tx, fy + fh), (tx, zy + zh), stroke="#0f172a", stroke_width=0.25))
        letters = ["F", "E", "D", "C", "B", "A"] if self.standard == "ASME" else ["A", "B", "C", "D", "E", "F"]
        for i, let in enumerate(letters):
            cy = fy + (i + 0.5) * rh + 0.9
            for tx in (fx - 2.4, fx + fw + 2.4):
                self.dwg.add(self.dwg.text(let, insert=(tx, cy), text_anchor="middle",
                                           class_="lbl", font_size="2.5px", font_weight="600"))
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

    def _draw_revision_block(self, rev_desc: str):
        rw = 112.0
        rx, ry = SHEET_W - MARGIN - rw, MARGIN
        rh_hdr, rh_row = 5.0, 5.5
        cols = [("ZONE", 12), ("REV", 10), ("DESCRIPTION", 52), ("DATE", 20), ("APPROVED", 18)]
        self.dwg.add(self.dwg.rect((rx, ry), (rw, rh_hdr + rh_row), fill="#ffffff", stroke="#0f172a", stroke_width=0.5))
        self.dwg.add(self.dwg.rect((rx, ry), (rw, rh_hdr), fill="#f1f5f9", stroke="#0f172a", stroke_width=0.35))
        cx = rx
        for title, w in cols:
            self.dwg.add(self.dwg.text(title, insert=(cx + w / 2, ry + 3.4), text_anchor="middle",
                                       class_="tbl-hdr", font_size="1.9px"))
            cx += w
            if cx < rx + rw - 0.1:
                self.dwg.add(self.dwg.line((cx, ry), (cx, ry + rh_hdr + rh_row), stroke="#0f172a", stroke_width=0.25))
        cx = rx
        for (_, w), val in zip(cols, ["—", "A", rev_desc[:40], "2026-12-22", "AUTO"]):
            self.dwg.add(self.dwg.text(val, insert=(cx + w / 2, ry + rh_hdr + 3.7), text_anchor="middle",
                                       class_="tbl-txt", font_size="1.75px"))
            cx += w

    def _draw_title_block(self, title_l1, title_l2, dwg_no, scale_str, sheet_str, next_assy, qty_str, mat_str):
        tb_w, tb_h = 158.0, 50.0
        tx, ty = SHEET_W - MARGIN - tb_w, SHEET_H - MARGIN - tb_h
        self.dwg.add(self.dwg.rect((tx, ty), (tb_w, tb_h), fill="#ffffff", stroke="#0f172a", stroke_width=0.65))
        mid_x = tx + 56.0
        self.dwg.add(self.dwg.line((mid_x, ty), (mid_x, ty + tb_h), stroke="#0f172a", stroke_width=0.45))

        self.dwg.add(self.dwg.line((tx, ty + 31.0), (mid_x, ty + 31.0), stroke="#0f172a", stroke_width=0.35))
        tol_lines = [
            ("UNLESS OTHERWISE SPECIFIED:", True, 1.85),
            ("DIMENSIONS IN MILLIMETERS (mm)", False, 1.78),
            ("TOLERANCES:  X     ±0.50", False, 1.85),
            ("             X.X   ±0.20", False, 1.85),
            ("             X.XX  ±0.10", False, 1.85),
            ("ANGLES:      ±0.5°", False, 1.85),
            ("FINISH: Ra 3.2 µm MAX", False, 1.80),
            ("BREAK SHARP EDGES 0.3 MAX", False, 1.75),
        ]
        ly = ty + 4.1
        for txt, bold, fs in tol_lines:
            self.dwg.add(self.dwg.text(txt, insert=(tx + 2.4, ly), class_="mono",
                                       font_size=f"{fs}px", font_weight="700" if bold else "400"))
            ly += 3.35

        proj_lbl = "THIRD ANGLE PROJECTION" if self.standard == "ASME" else "FIRST ANGLE PROJECTION"
        std_lbl = "ASME Y14.5-2018 / Y14.3" if self.standard == "ASME" else "ISO 128 / BIS SP-46"
        self.dwg.add(self.dwg.text(proj_lbl, insert=(tx + 28.0, ty + 34.6),
                                   text_anchor="middle", class_="lbl", font_size="1.9px", font_weight="700"))
        self.dwg.add(self.dwg.text(std_lbl, insert=(tx + 28.0, ty + 47.7),
                                   text_anchor="middle", class_="lbl", font_size="1.7px", fill="#475569"))
        sy = ty + 40.7
        if self.standard == "ASME":
            cx1, cx2, ccx = tx + 13.0, tx + 23.0, tx + 34.5
            self.dwg.add(self.dwg.polygon([(cx1, sy - 2.3), (cx2, sy - 4.2), (cx2, sy + 4.2), (cx1, sy + 2.3)],
                                          fill="none", stroke="#0f172a", stroke_width=0.38))
            self.dwg.add(self.dwg.circle((ccx, sy), r=4.2, fill="none", stroke="#0f172a", stroke_width=0.38))
            self.dwg.add(self.dwg.circle((ccx, sy), r=2.3, fill="none", stroke="#0f172a", stroke_width=0.38))
        else:
            cx1, cx2, ccx = tx + 13.0, tx + 23.0, tx + 34.5
            self.dwg.add(self.dwg.polygon([(cx1, sy - 4.2), (cx2, sy - 2.3), (cx2, sy + 2.3), (cx1, sy + 4.2)],
                                          fill="none", stroke="#0f172a", stroke_width=0.38))
            self.dwg.add(self.dwg.circle((ccx, sy), r=4.2, fill="none", stroke="#0f172a", stroke_width=0.38))
            self.dwg.add(self.dwg.circle((ccx, sy), r=2.3, fill="none", stroke="#0f172a", stroke_width=0.38))
        for lx1, ly1, lx2, ly2 in [(tx + 10, sy, tx + 25.5, sy), (ccx - 6, sy, ccx + 6, sy), (ccx, sy - 5.5, ccx, sy + 5.5)]:
            self.dwg.add(self.dwg.line((lx1, ly1), (lx2, ly2), stroke="#0f172a", stroke_width=0.18,
                                       stroke_dasharray="4,1.1,0.8,1.1"))

        self.dwg.add(self.dwg.line((mid_x, ty + 11.0), (tx + tb_w, ty + 11.0), stroke="#0f172a", stroke_width=0.35))
        if mat_str:
            self.dwg.add(self.dwg.text(f"MATERIAL: {mat_str[:46]}", insert=(mid_x + 2.2, ty + 4.5),
                                       class_="lbl", font_size="1.9px", font_weight="700"))
            self.dwg.add(self.dwg.text(f"NEXT ASSY: {next_assy}   |   QTY REQD PER ASSY: {qty_str}",
                                       insert=(mid_x + 2.2, ty + 8.6), class_="lbl", font_size="1.85px", fill="#334155"))
        else:
            self.dwg.add(self.dwg.text("CAD-TO-SHEET AUTOMATED MANUFACTURING PACKAGE",
                                       insert=(mid_x + 51.0, ty + 4.6), text_anchor="middle",
                                       class_="lbl", font_size="2.0px", font_weight="700", fill="#334155"))
            self.dwg.add(self.dwg.text("GENERATED FROM ISO-10303-21 STEP B-REP  |  OPENCASCADE HLR",
                                       insert=(mid_x + 51.0, ty + 8.6), text_anchor="middle",
                                       class_="lbl", font_size="1.7px", fill="#64748b"))

        self.dwg.add(self.dwg.line((mid_x, ty + 27.5), (tx + tb_w, ty + 27.5), stroke="#0f172a", stroke_width=0.35))
        self.dwg.add(self.dwg.text("TITLE", insert=(mid_x + 2.0, ty + 14.0), class_="lbl", font_size="1.6px", fill="#64748b"))
        self.dwg.add(self.dwg.text(title_l1[:30], insert=(mid_x + 51.0, ty + 19.6),
                                   text_anchor="middle", class_="lbl", font_size="3.6px", font_weight="700"))
        self.dwg.add(self.dwg.text(title_l2[:36], insert=(mid_x + 51.0, ty + 24.7),
                                   text_anchor="middle", class_="lbl", font_size="2.8px", font_weight="700"))

        self.dwg.add(self.dwg.line((mid_x, ty + 39.0), (tx + tb_w, ty + 39.0), stroke="#0f172a", stroke_width=0.35))
        c1, c2 = mid_x + 17.0, mid_x + 84.0
        self.dwg.add(self.dwg.line((c1, ty + 27.5), (c1, ty + 39.0), stroke="#0f172a", stroke_width=0.35))
        self.dwg.add(self.dwg.line((c2, ty + 27.5), (c2, ty + 39.0), stroke="#0f172a", stroke_width=0.35))
        for lbl, val, lx, vx, fs in [
            ("SIZE", "A3", mid_x + 2.0, mid_x + 8.5, 3.6),
            ("DRAWING / PART NO.", dwg_no[:18], c1 + 2.0, (c1 + c2) / 2, 3.5),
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
                                       class_="lbl", font_size="2.5px", font_weight="700"))

    def draw_notes(self, notes: List[str]):
        nx, ny = MARGIN + 5.0, MARGIN + 7.2
        self.dwg.add(self.dwg.text("NOTES (UNLESS OTHERWISE SPECIFIED):", insert=(nx, ny),
                                   class_="tbl-hdr", font_size="2.25px"))
        cy = ny + 3.9
        for line in notes:
            self.dwg.add(self.dwg.text(line, insert=(nx, cy), class_="note-txt"))
            cy += 3.1

    def draw_bom(self, rows: List[Tuple[str, str, str, str, str]]):
        bw = 158.0
        bx = SHEET_W - MARGIN - bw
        cols = [("ITEM", 9), ("PART NUMBER", 30), ("DESCRIPTION", 40), ("QTY", 8), ("MATERIAL / SPEC (REF)", 71)]
        row_h = 4.6 if len(rows) <= 8 else 3.8
        hdr_h = 5.0
        total_h = hdr_h + len(rows) * row_h
        by = SHEET_H - MARGIN - 50.0 - total_h
        self.dwg.add(self.dwg.rect((bx, by), (bw, total_h), fill="#ffffff", stroke="#0f172a", stroke_width=0.55))
        self.dwg.add(self.dwg.rect((bx, by), (bw, hdr_h), fill="#f1f5f9", stroke="#0f172a", stroke_width=0.35))
        cx = bx
        for title, w in cols:
            self.dwg.add(self.dwg.text(title, insert=(cx + w / 2, by + 3.4), text_anchor="middle",
                                       class_="tbl-hdr", font_size="1.85px"))
            cx += w
            if cx < bx + bw - 0.1:
                self.dwg.add(self.dwg.line((cx, by), (cx, by + total_h), stroke="#0f172a", stroke_width=0.25))
        for idx, rdata in enumerate(rows):
            ry = by + hdr_h + idx * row_h
            self.dwg.add(self.dwg.line((bx, ry), (bx + bw, ry), stroke="#0f172a", stroke_width=0.22))
            cx = bx
            for (title, w), val in zip(cols, rdata):
                anchor = "middle" if title in ("ITEM", "QTY") else "start"
                tx = cx + w / 2 if anchor == "middle" else cx + 1.6
                max_ch = int(w / 1.15)
                self.dwg.add(self.dwg.text(val[:max_ch], insert=(tx, ry + row_h * 0.68), text_anchor=anchor,
                                           class_="tbl-txt", font_size="1.75px"))
                cx += w
        self.dwg.add(self.dwg.text("PARTS LIST (BILL OF MATERIALS) — DETAIL SHEETS CROSS-REFERENCED",
                                   insert=(bx + 1.5, by - 1.5), class_="tbl-hdr", font_size="2.0px"))

    def draw_polylines(self, polylines, tx_fn, stroke="#0f172a", stroke_width=0.44,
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

    def arrow(self, x, y, dx, dy, size=2.1, color="#1e293b"):
        L = math.hypot(dx, dy) or 1.0
        ux, uy = dx / L, dy / L
        px, py = -uy, ux
        hw = size * 0.24
        self.dwg.add(self.dwg.polygon([
            (x, y),
            (x - ux * size + px * hw, y - uy * size + py * hw),
            (x - ux * size - px * hw, y - uy * size - py * hw),
        ], fill=color, stroke="none"))

    def dim_h(self, x1, x2, yf1, yf2, y_dim, text, gap=1.2, ext_over=1.5):
        if x1 > x2:
            x1, x2, yf1, yf2 = x2, x1, yf2, yf1
        for x, yf in ((x1, yf1), (x2, yf2)):
            sgn = -1.0 if y_dim < yf else 1.0
            self.dwg.add(self.dwg.line((x, yf + sgn * gap), (x, y_dim + sgn * ext_over),
                                       stroke="#1e293b", stroke_width=0.18))
        span = abs(x2 - x1)
        tw = max(len(text) * 1.75 + 2.0, 5.5)
        mx = (x1 + x2) / 2.0
        if span > tw + 5.0:
            self.dwg.add(self.dwg.line((x1, y_dim), (mx - tw / 2, y_dim), stroke="#1e293b", stroke_width=0.18))
            self.dwg.add(self.dwg.line((mx + tw / 2, y_dim), (x2, y_dim), stroke="#1e293b", stroke_width=0.18))
            self.arrow(x1, y_dim, -1, 0, 2.0)
            self.arrow(x2, y_dim, 1, 0, 2.0)
            self.dwg.add(self.dwg.text(text, insert=(mx, y_dim + 0.95), text_anchor="middle", class_="dim-txt"))
        else:
            self.dwg.add(self.dwg.line((x1 - 4.5, y_dim), (x2 + 4.5, y_dim), stroke="#1e293b", stroke_width=0.18))
            self.arrow(x1, y_dim, 1, 0, 2.0)
            self.arrow(x2, y_dim, -1, 0, 2.0)
            self.dwg.add(self.dwg.text(text, insert=(x2 + 5.5, y_dim + 0.95), text_anchor="start", class_="dim-txt"))

    def dim_v(self, y1, y2, xf1, xf2, x_dim, text, gap=1.2, ext_over=1.5, ext_side="right"):
        if y1 > y2:
            y1, y2, xf1, xf2 = y2, y1, xf2, xf1
        for y, xf in ((y1, xf1), (y2, xf2)):
            sgn = -1.0 if x_dim < xf else 1.0
            self.dwg.add(self.dwg.line((xf + sgn * gap, y), (x_dim + sgn * ext_over, y),
                                       stroke="#1e293b", stroke_width=0.18))
        my = (y1 + y2) / 2.0
        span = abs(y2 - y1)
        if span > 10.5:
            self.dwg.add(self.dwg.line((x_dim, y1), (x_dim, my - 2.4), stroke="#1e293b", stroke_width=0.18))
            self.dwg.add(self.dwg.line((x_dim, my + 2.4), (x_dim, y2), stroke="#1e293b", stroke_width=0.18))
            self.arrow(x_dim, y1, 0, -1, 2.0)
            self.arrow(x_dim, y2, 0, 1, 2.0)
            self.dwg.add(self.dwg.text(text, insert=(x_dim, my + 0.95), text_anchor="middle", class_="dim-txt"))
        else:
            self.dwg.add(self.dwg.line((x_dim, y1 - 4.0), (x_dim, y2 + 4.0), stroke="#1e293b", stroke_width=0.18))
            self.arrow(x_dim, y1, 0, 1, 2.0)
            self.arrow(x_dim, y2, 0, -1, 2.0)
            if ext_side == "right":
                self.dwg.add(self.dwg.text(text, insert=(x_dim + 1.8, my + 0.95), text_anchor="start", class_="dim-txt"))
            else:
                self.dwg.add(self.dwg.text(text, insert=(x_dim - 1.8, my + 0.95), text_anchor="end", class_="dim-txt"))

    def datum(self, x, y, letter, side="bottom"):
        box = 4.5
        if side == "bottom":
            self.dwg.add(self.dwg.polygon([(x - 1.5, y), (x + 1.5, y), (x, y + 2.2)], fill="#0f172a"))
            self.dwg.add(self.dwg.line((x, y + 2.2), (x, y + 4.8), stroke="#0f172a", stroke_width=0.25))
            self.dwg.add(self.dwg.rect((x - box / 2, y + 4.8), (box, box), fill="#ffffff", stroke="#0f172a", stroke_width=0.30))
            self.dwg.add(self.dwg.text(letter, insert=(x, y + 8.0), text_anchor="middle",
                                       class_="lbl", font_size="2.55px", font_weight="700"))
        elif side == "left":
            self.dwg.add(self.dwg.polygon([(x, y - 1.5), (x, y + 1.5), (x - 2.2, y)], fill="#0f172a"))
            self.dwg.add(self.dwg.line((x - 2.2, y), (x - 4.8, y), stroke="#0f172a", stroke_width=0.25))
            self.dwg.add(self.dwg.rect((x - 4.8 - box, y - box / 2), (box, box), fill="#ffffff", stroke="#0f172a", stroke_width=0.30))
            self.dwg.add(self.dwg.text(letter, insert=(x - 4.8 - box / 2, y + 0.9), text_anchor="middle",
                                       class_="lbl", font_size="2.55px", font_weight="700"))
        elif side == "right":
            self.dwg.add(self.dwg.polygon([(x, y - 1.5), (x, y + 1.5), (x + 2.2, y)], fill="#0f172a"))
            self.dwg.add(self.dwg.line((x + 2.2, y), (x + 4.8, y), stroke="#0f172a", stroke_width=0.25))
            self.dwg.add(self.dwg.rect((x + 4.8, y - box / 2), (box, box), fill="#ffffff", stroke="#0f172a", stroke_width=0.30))
            self.dwg.add(self.dwg.text(letter, insert=(x + 4.8 + box / 2, y + 0.9), text_anchor="middle",
                                       class_="lbl", font_size="2.55px", font_weight="700"))

    def gdt_strip(self, x, y, controls: List[Dict]):
        """Draw a clean horizontal strip of GD&T Feature Control Frames."""
        h = 4.8
        cx = x
        for c in controls:
            sym = c["sym"]
            tol = c["tol"]
            drf = c["drf"]
            parts = [("", 5.8, sym), (tol, 11.2, None)]
            if drf and drf != "—":
                for d in drf.split("|"):
                    parts.append((d.strip(), 5.0, None))
            for txt, w, s in parts:
                self.dwg.add(self.dwg.rect((cx, y), (w, h), fill="#ffffff", stroke="#0f172a", stroke_width=0.26))
                scx, scy = cx + w / 2, y + h / 2
                if s == "pos":
                    self.dwg.add(self.dwg.circle((scx, scy), r=1.4, fill="none", stroke="#0f172a", stroke_width=0.22))
                    self.dwg.add(self.dwg.line((scx - 1.9, scy), (scx + 1.9, scy), stroke="#0f172a", stroke_width=0.19))
                    self.dwg.add(self.dwg.line((scx, scy - 1.9), (scx, scy + 1.9), stroke="#0f172a", stroke_width=0.19))
                elif s == "flat":
                    self.dwg.add(self.dwg.polygon([(scx - 1.7, scy + 0.95), (scx + 0.85, scy + 0.95),
                                                   (scx + 1.7, scy - 0.95), (scx - 0.85, scy - 0.95)],
                                                  fill="none", stroke="#0f172a", stroke_width=0.22))
                elif s == "perp":
                    self.dwg.add(self.dwg.line((scx - 1.5, scy + 1.25), (scx + 1.5, scy + 1.25), stroke="#0f172a", stroke_width=0.22))
                    self.dwg.add(self.dwg.line((scx, scy + 1.25), (scx, scy - 1.35), stroke="#0f172a", stroke_width=0.22))
                elif s == "cyl":
                    self.dwg.add(self.dwg.circle((scx, scy), r=1.1, fill="none", stroke="#0f172a", stroke_width=0.20))
                    self.dwg.add(self.dwg.line((scx - 1.8, scy + 1.3), (scx - 0.2, scy - 1.3), stroke="#0f172a", stroke_width=0.20))
                    self.dwg.add(self.dwg.line((scx + 0.2, scy + 1.3), (scx + 1.8, scy - 1.3), stroke="#0f172a", stroke_width=0.20))
                elif s == "conc":
                    self.dwg.add(self.dwg.circle((scx, scy), r=1.45, fill="none", stroke="#0f172a", stroke_width=0.20))
                    self.dwg.add(self.dwg.circle((scx, scy), r=0.75, fill="none", stroke="#0f172a", stroke_width=0.20))
                else:
                    self.dwg.add(self.dwg.text(txt, insert=(scx, y + 3.25), text_anchor="middle",
                                               class_="lbl", font_size="2.15px", font_weight="600"))
                cx += w
            cx += 3.0  # gap between FCFs

    def cutting_plane_v(self, x, y_top, y_bot, label="A", arrow_dir=-1):
        self.dwg.add(self.dwg.line((x, y_top), (x, y_bot), stroke="#0f172a", stroke_width=0.24,
                                   stroke_dasharray="6.0,1.4,1.3,1.4,1.3,1.4"))
        self.dwg.add(self.dwg.line((x, y_top), (x, y_top + 4.2), stroke="#0f172a", stroke_width=0.68))
        self.dwg.add(self.dwg.line((x, y_bot), (x, y_bot - 4.2), stroke="#0f172a", stroke_width=0.68))
        for cy in (y_top + 0.4, y_bot - 0.4):
            self.dwg.add(self.dwg.line((x, cy), (x + arrow_dir * 6.5, cy), stroke="#0f172a", stroke_width=0.28))
            self.arrow(x + arrow_dir * 7.1, cy, arrow_dir, 0, 2.3)
            self.dwg.add(self.dwg.text(label, insert=(x + arrow_dir * 9.8, cy + 1.1),
                                       text_anchor="middle", class_="view-ttl", font_size="3.0px"))

    def surf_finish(self, x, y, ra="3.2"):
        p0, p1, p2 = (x, y), (x - 1.25, y - 2.2), (x + 2.5, y - 4.3)
        self.dwg.add(self.dwg.polyline([p1, p0, p2], fill="none", stroke="#0f172a", stroke_width=0.22))
        self.dwg.add(self.dwg.line(p1, (x + 1.25, y - 2.2), stroke="#0f172a", stroke_width=0.22))
        self.dwg.add(self.dwg.text(ra, insert=(x - 0.05, y - 2.8), text_anchor="middle",
                                   class_="lbl", font_size="1.75px", font_weight="600"))

    def balloon(self, px, py, bx, by, num):
        self.dwg.add(self.dwg.line((px, py), (bx, by), stroke="#0369a1", stroke_width=0.20))
        self.dwg.add(self.dwg.circle((px, py), r=0.55, fill="#0369a1", stroke="none"))
        self.dwg.add(self.dwg.circle((bx, by), r=2.85, fill="#ffffff", stroke="#0369a1", stroke_width=0.32))
        self.dwg.add(self.dwg.text(str(num), insert=(bx, by + 0.95), text_anchor="middle",
                                   class_="lbl", font_size="2.3px", font_weight="700", fill="#0369a1"))

    def view_label(self, cx, y, title, sub=None):
        self.dwg.add(self.dwg.text(title, insert=(cx, y), text_anchor="middle", class_="view-ttl"))
        if sub:
            self.dwg.add(self.dwg.text(sub, insert=(cx, y + 2.9), text_anchor="middle", class_="view-sub"))

    def feature_table(self, x, y, part: PartInfo):
        """Compact micro-feature callout table on each detail sheet listing extracted cylinders."""
        if not part.cylinders:
            return
        rows = part.cylinders[:7]
        cols = [("FEAT", 14), ("TYPE", 22), ("Ø (mm)", 15), ("LEN", 13), ("AXIS", 9), ("CALLOUT / FIT", 41)]
        tw = sum(w for _, w in cols)
        hdr_h, row_h = 4.6, 4.1
        th = hdr_h + len(rows) * row_h
        self.dwg.add(self.dwg.text("EXTRACTED CYLINDRICAL FEATURES (B-REP)", insert=(x, y - 1.5),
                                   class_="tbl-hdr", font_size="1.95px"))
        self.dwg.add(self.dwg.rect((x, y), (tw, th), fill="#ffffff", stroke="#0f172a", stroke_width=0.42))
        self.dwg.add(self.dwg.rect((x, y), (tw, hdr_h), fill="#f1f5f9", stroke="#0f172a", stroke_width=0.30))
        cx = x
        for title, w in cols:
            self.dwg.add(self.dwg.text(title, insert=(cx + w / 2, y + 3.1), text_anchor="middle",
                                       class_="tbl-hdr", font_size="1.68px"))
            cx += w
            if cx < x + tw - 0.1:
                self.dwg.add(self.dwg.line((cx, y), (cx, y + th), stroke="#0f172a", stroke_width=0.20))
        for i, cf in enumerate(rows):
            ry = y + hdr_h + i * row_h
            self.dwg.add(self.dwg.line((x, ry), (x + tw, ry), stroke="#0f172a", stroke_width=0.18))
            vals = [cf.feature_id.split("-")[-1], cf.feature_class, f"{cf.diameter:.2f}",
                    f"{cf.axial_length:.1f}", cf.axis_label, cf.suggested_callout]
            cx = x
            for (title, w), val in zip(cols, vals):
                anchor = "start" if title == "CALLOUT / FIT" else "middle"
                tx = cx + 1.4 if anchor == "start" else cx + w / 2
                self.dwg.add(self.dwg.text(val[:22], insert=(tx, ry + 2.8), text_anchor=anchor,
                                           class_="tbl-txt", font_size="1.65px"))
                cx += w

    def save(self):
        self.dwg.save()
        self.dxf.saveas(self.dxf_path)
        cairosvg.svg2png(url=self.svg_path, write_to=self.png_path, output_width=3508, output_height=2480)
        return self.png_path


def _safe_proj(proj, p3):
    res = proj.Project(gp_Pnt(*p3))
    if hasattr(res, "X"):
        return res.X(), res.Y()
    return res[0], res[1]


def generate_drawing_package(analysis: AssemblyAnalysis, out_dir: str) -> Dict:
    """Generate complete multi-sheet SVG/PNG/DXF + combined PDF package."""
    os.makedirs(out_dir, exist_ok=True)
    png_paths: List[str] = []
    sheet_manifest: List[Dict] = []

    # ------------------------------------------------------------------
    # SHEET 1: TOP-LEVEL ASSEMBLY DRAWING
    # ------------------------------------------------------------------
    asm_base = f"Sheet01_{analysis.assembly_id}_Assembly"
    f_vis, f_hid, _ = hlr_project(analysis.compound_shape, (0, -1, 0), (1, 0, 0), True)
    t_vis, t_hid, _ = hlr_project(analysis.compound_shape, (0, 0, 1), (1, 0, 0), True)
    r_vis, _, _ = hlr_project(analysis.compound_shape, (1, 0, 0), (0, 1, 0), False)
    iso_vis, _, iso_proj = hlr_project(analysis.compound_shape, (1.0, -1.0, 0.8), (1.0, 1.0, 0.0), False, 0.08)

    fb, tb, rb, ib = _poly_bbox(f_vis), _poly_bbox(t_vis), _poly_bbox(r_vis), _poly_bbox(iso_vis)
    # Shared scale across Front, Top, Section so all orthographic views match!
    fw, fh = max(fb[2] - fb[0], 1e-3), max(fb[3] - fb[1], 1e-3)
    tw, th = max(tb[2] - tb[0], 1e-3), max(tb[3] - tb[1], 1e-3)
    rw, rh = max(rb[2] - rb[0], 1e-3), max(rb[3] - rb[1], 1e-3)
    sc_asm = min(104.0 / max(fw, tw), 68.0 / fh, 62.0 / th, 74.0 / rw)
    scale_label = f"{sc_asm:.2f}:1"

    sb = SheetCanvas(
        out_dir, asm_base, analysis.assembly_title, "TOP-LEVEL ASSEMBLY",
        analysis.assembly_id, scale_label, f"1 OF {analysis.total_sheets}",
        standard=analysis.standard,
        rev_desc=f"AUTO-DRAFT {analysis.total_sheets}-SHEET MFG PACKAGE",
    )
    notes = [
        f"1. INTERPRET PER {'ASME Y14.5-2018 & ASME Y14.3' if analysis.standard == 'ASME' else 'ISO 128 / ISO 1101 / BIS SP-46'}.",
        "2. ALL DIMENSIONS IN MILLIMETERS (mm) AT 20°C.",
        f"3. CUSTOM PART DETAILS ON SHEETS 2–{analysis.total_sheets} ({analysis.custom_parts_count} PARTS).",
        f"4. COTS/HARDWARE ITEMS IN BOM ONLY ({analysis.cots_parts_count} LINE ITEMS).",
        "5. BREAK ALL SHARP EDGES 0.3 MAX & REMOVE ALL BURRS.",
        "6. MATERIALS/FINISHES/FITS ARE PROPOSED NOMINAL SPECS",
        "   (SEE EXCEL ENGINEERING REPORT FOR FULL DECISION LOG).",
    ]
    if analysis.mating_fits:
        mf0 = analysis.mating_fits[0]
        notes.append(f"7. KEY FIT: {mf0.part_a} Ø{mf0.dia_a:.2f} × {mf0.part_b} Ø{mf0.dia_b:.2f} → {mf0.recommended_iso_fit}.")
    sb.draw_notes(notes)

    bom_rows = []
    for p in analysis.parts:
        sh_tag = f" (SH {p.sheet_number})" if p.sheet_number else " (COTS)"
        bom_rows.append((str(p.item_no), p.part_number, p.description + sh_tag, str(p.qty), p.material_spec))
    sb.draw_bom(bom_rows)

    fcx, fcy = 90.0, 214.0
    tcx, tcy = 90.0, 106.0
    scx, scy = 200.0, 214.0
    tf, _ = _fit_transform(fb, fcx, fcy, 104.0, 68.0, sc_asm)
    tt, _ = _fit_transform(tb, tcx, tcy, 104.0, 62.0, sc_asm)
    ts, _ = _fit_transform(rb, scx, scy, 74.0, 68.0, sc_asm)

    # Front
    sb.draw_polylines(f_hid, tf, "#64748b", 0.20, "2.2,1.1", "HIDDEN")
    sb.draw_polylines(f_vis, tf, "#0f172a", 0.45)
    f_l, f_t = tf(fb[0], fb[3])
    f_r, f_b = tf(fb[2], fb[1])
    x_mid = (analysis.overall_bbox[0] + analysis.overall_bbox[3]) * 0.5
    sb.centerline((f_l + f_r) / 2, f_t - 4, (f_l + f_r) / 2, f_b + 4)
    sb.centerline(f_l - 4, (f_t + f_b) / 2, f_r + 4, (f_t + f_b) / 2)
    sb.cutting_plane_v((f_l + f_r) / 2, f_t - 12, f_b + 6, "A", -1)
    sb.dim_h(f_l, f_r, f_b, f_b, f_b + 12.5, f"{analysis.overall_dims[0]:.1f} REF")
    sb.dim_v(f_t, f_b, f_l, f_l, f_l - 11.5, f"{analysis.overall_dims[2]:.1f} REF")
    sb.view_label(fcx, f_b + 23.0, "FRONT VIEW", f"SCALE {scale_label}")

    # Top (Third-Angle above Front; First-Angle kept consistent with label)
    sb.draw_polylines(t_hid, tt, "#64748b", 0.19, "2.2,1.1", "HIDDEN")
    sb.draw_polylines(t_vis, tt, "#0f172a", 0.44)
    t_l, t_t = tt(tb[0], tb[3])
    t_r, t_b = tt(tb[2], tb[1])
    sb.centerline((t_l + t_r) / 2, t_t - 4, (t_l + t_r) / 2, t_b + 4)
    sb.centerline(t_l - 4, (t_t + t_b) / 2, t_r + 4, (t_t + t_b) / 2)
    sb.dim_v(t_t, t_b, t_r, t_r, t_r + 11.5, f"{analysis.overall_dims[1]:.1f} REF")
    sb.view_label(tcx, t_b + 9.0, "TOP VIEW", f"SCALE {scale_label}")

    # Section A-A at mid X plane
    sb.draw_polylines(r_vis, ts, "#334155", 0.24, opacity=0.55)
    for p in analysis.parts:
        if p.is_cots:
            continue
        hid = HATCH_IDS[(p.item_no - 1) % len(HATCH_IDS)]
        for s_idx in p.solid_indices:
            loops = _section_loops(analysis.solids[s_idx], (x_mid, 0.0, 0.0), (1, 0, 0), (0, 1, 0), (0, 0, 1))
            for loop in loops:
                sb.dwg.add(sb.dwg.polygon([ts(u, v) for u, v in loop], fill=f"url(#{hid})",
                                          stroke="#0f172a", stroke_width=0.40))
    s_l, s_t = ts(rb[0], rb[3])
    s_r, s_b = ts(rb[2], rb[1])
    sb.centerline((s_l + s_r) / 2, s_t - 4, (s_l + s_r) / 2, s_b + 4)
    sb.dim_h(s_l, s_r, s_t, s_t, s_t - 8.5, f"{analysis.overall_dims[1]:.1f} REF")
    sb.view_label(scx, f_b + 23.0, "SECTION A-A", f"SCALE {scale_label}  (AT X = {x_mid:.1f})")

    # Isometric + auto-placed item balloons
    iso_cx, iso_cy = 342.0, 96.0
    ti, _ = _fit_transform(ib, iso_cx, iso_cy, 96.0, 86.0)
    sb.draw_polylines(iso_vis, ti, "#0f172a", 0.32)
    sb.view_label(iso_cx, 152.0, "ISOMETRIC VIEW", "NOT TO SCALE (REF)")
    n_items = len(analysis.parts)
    for idx, p in enumerate(analysis.parts):
        ang = math.radians(150.0 - idx * (300.0 / max(n_items, 1)))
        bx = iso_cx + 52.0 * math.cos(ang)
        by = iso_cy - 44.0 * math.sin(ang)
        # Anchor dot inside view projected from part COM
        px, py = ti(*_safe_proj(iso_proj, p.com))
        px = max(iso_cx - 42, min(iso_cx + 42, px))
        py = max(iso_cy - 36, min(iso_cy + 36, py))
        sb.balloon(px, py, bx, by, p.item_no)

    png_paths.append(sb.save())
    sheet_manifest.append({"sheet": 1, "dwg_no": analysis.assembly_id, "title": analysis.assembly_title,
                           "type": "ASSEMBLY", "scale": scale_label, "png": png_paths[-1], "dxf": sb.dxf_path})

    # ------------------------------------------------------------------
    # SHEETS 2..N: SEPARATE DETAIL DRAWING PER CUSTOM PART
    # ------------------------------------------------------------------
    for p in analysis.parts:
        if p.is_cots or p.sheet_number is None:
            continue
        solid = analysis.solids[p.solid_indices[0]]
        safe_pn = p.part_number.replace("/", "-").replace(" ", "_")
        base = f"Sheet{p.sheet_number:02d}_{safe_pn}"
        cx_mid = (p.bbox[0] + p.bbox[3]) * 0.5
        cy_mid = (p.bbox[1] + p.bbox[4]) * 0.5
        cz_mid = (p.bbox[2] + p.bbox[5]) * 0.5

        f_vis, f_hid, _ = hlr_project(solid, (0, -1, 0), (1, 0, 0), True)
        t_vis, t_hid, _ = hlr_project(solid, (0, 0, 1), (1, 0, 0), True)
        r_vis, _, _ = hlr_project(solid, (1, 0, 0), (0, 1, 0), False)
        iso_vis, _, _ = hlr_project(solid, (1.0, -1.0, 0.78), (1.0, 1.0, 0.0), False, 0.07)

        fb, tb, rb, ib = _poly_bbox(f_vis), _poly_bbox(t_vis), _poly_bbox(r_vis), _poly_bbox(iso_vis)
        fw, fh = max(fb[2] - fb[0], 1e-3), max(fb[3] - fb[1], 1e-3)
        tw, th = max(tb[2] - tb[0], 1e-3), max(tb[3] - tb[1], 1e-3)
        rw, rh = max(rb[2] - rb[0], 1e-3), max(rb[3] - rb[1], 1e-3)

        if p.part_class == "AXISYMMETRIC":
            sc_p = min(78.0 / fw, 78.0 / fh, 84.0 / rw, 84.0 / rh)
        else:
            sc_p = min(102.0 / max(fw, tw), 68.0 / fh, 60.0 / th, 74.0 / rw)
        sc_lbl = f"{sc_p:.2f}:1"
        p.sheet_scale = sc_lbl

        ps = SheetCanvas(
            out_dir, base, p.description, f"DETAIL PART — {analysis.assembly_id}",
            p.part_number, sc_lbl, f"{p.sheet_number} OF {analysis.total_sheets}",
            standard=analysis.standard, next_assy=analysis.assembly_id,
            qty_str=str(p.qty), mat_str=p.material_spec,
            rev_desc=f"AUTO-DRAFT {p.part_number} DETAIL",
        )
        pnotes = [
            f"1. INTERPRET PER {'ASME Y14.5-2018 & ASME Y14.3' if analysis.standard == 'ASME' else 'ISO 128 / ISO 1101 / BIS SP-46'}.",
            "2. ALL DIMENSIONS IN MILLIMETERS (mm) AT 20°C.",
            f"3. MATERIAL: {p.material_spec} (NOMINAL/PROPOSED).",
            f"4. FINISH: {p.finish_spec}.",
            f"5. SURFACE TEXTURE: Ra {p.default_ra:.1f} µm MAX UOS.",
            "6. REMOVE ALL BURRS & BREAK SHARP EDGES 0.3 × 45° MAX.",
            f"7. EST. MASS: {p.est_mass_kg*1000:.1f} g  |  VOL: {p.volume_mm3:,.0f} mm³.",
        ]
        ps.draw_notes(pnotes)

        if p.part_class == "AXISYMMETRIC":
            # End View + Full Axial Section A-A
            fcx, fcy = 90.0, 168.0
            scx, scy = 202.0, 168.0
            tf, _ = _fit_transform(fb, fcx, fcy, 78.0, 78.0, sc_p)
            ts, _ = _fit_transform(rb, scx, scy, 84.0, 84.0, sc_p)
            ps.draw_polylines(f_hid, tf, "#64748b", 0.20, "2.2,1.1", "HIDDEN")
            ps.draw_polylines(f_vis, tf, "#0f172a", 0.48)
            f_l, f_t = tf(fb[0], fb[3])
            f_r, f_b = tf(fb[2], fb[1])
            ps.centerline((f_l + f_r) / 2, f_t - 5, (f_l + f_r) / 2, f_b + 5)
            ps.centerline(f_l - 5, (f_t + f_b) / 2, f_r + 5, (f_t + f_b) / 2)
            ps.cutting_plane_v((f_l + f_r) / 2, f_t - 10, f_b + 8, "A", -1)
            dim_prefix = "Ø" if p.primary_axis != "X" else ""
            ps.dim_h(f_l, f_r, f_b, f_b, f_b + 13.0, f"{dim_prefix}{p.dims[0]:.2f}")
            ps.view_label(fcx, f_b + 24.0, "END VIEW", f"SCALE {sc_lbl}")

            ps.draw_polylines(r_vis, ts, "#0f172a", 0.40)
            hid = HATCH_IDS[(p.item_no - 1) % len(HATCH_IDS)]
            for loop in _section_loops(solid, (cx_mid, 0.0, 0.0), (1, 0, 0), (0, 1, 0), (0, 0, 1)):
                ps.dwg.add(ps.dwg.polygon([ts(u, v) for u, v in loop], fill=f"url(#{hid})",
                                          stroke="#0f172a", stroke_width=0.45))
            s_l, s_t = ts(rb[0], rb[3])
            s_r, s_b = ts(rb[2], rb[1])
            ps.centerline(s_l - 6, (s_t + s_b) / 2, s_r + 6, (s_t + s_b) / 2)
            ps.dim_h(s_l, s_r, s_t, s_t, s_t - 10.0, f"{p.dims[1]:.2f} ±0.10")
            ps.dim_v(s_t, s_b, s_r, s_r, s_r + 13.0, f"Ø{p.dims[2]:.2f}")
            ps.datum(s_l, (s_t + s_b) / 2, "A", "left")
            ps.datum((s_l + s_r) / 2, s_b, "B", "bottom")
            ps.surf_finish((s_l + s_r) / 2, s_t, f"{p.default_ra:.1f}")
            ps.gdt_strip(scx - 42.0, s_b + 13.0, p.gdt_controls)
            ps.view_label(scx, s_b + 26.0, "SECTION A-A", f"SCALE {sc_lbl}  (FULL AXIAL)")
        else:
            # Prismatic: Front + Top + Section A-A
            fcx, fcy = 90.0, 214.0
            tcx, tcy = 90.0, 108.0
            scx, scy = 202.0, 214.0
            tf, _ = _fit_transform(fb, fcx, fcy, 102.0, 68.0, sc_p)
            tt, _ = _fit_transform(tb, tcx, tcy, 102.0, 60.0, sc_p)
            ts, _ = _fit_transform(rb, scx, scy, 74.0, 68.0, sc_p)

            ps.draw_polylines(f_hid, tf, "#64748b", 0.20, "2.2,1.1", "HIDDEN")
            ps.draw_polylines(f_vis, tf, "#0f172a", 0.46)
            f_l, f_t = tf(fb[0], fb[3])
            f_r, f_b = tf(fb[2], fb[1])
            ps.centerline((f_l + f_r) / 2, f_t - 4, (f_l + f_r) / 2, f_b + 4)
            ps.centerline(f_l - 4, (f_t + f_b) / 2, f_r + 4, (f_t + f_b) / 2)
            ps.cutting_plane_v((f_l + f_r) / 2, f_t - 11, f_b + 5, "A", -1)
            ps.dim_h(f_l, f_r, f_b, f_b, f_b + 11.5, f"{p.dims[0]:.2f}")
            ps.dim_v(f_t, f_b, f_l, f_l, f_l - 11.5, f"{p.dims[2]:.2f}")
            ps.datum(f_l + 14.0, f_b, "A", "bottom")
            ps.datum(f_l, (f_t + f_b) / 2, "B", "left")
            ps.gdt_strip(f_l + 20.0, f_b + 16.0, p.gdt_controls[:2])
            ps.view_label(fcx, f_b + 26.5, "FRONT VIEW", f"SCALE {sc_lbl}")

            ps.draw_polylines(t_hid, tt, "#64748b", 0.19, "2.2,1.1", "HIDDEN")
            ps.draw_polylines(t_vis, tt, "#0f172a", 0.44)
            t_l, t_t = tt(tb[0], tb[3])
            t_r, t_b = tt(tb[2], tb[1])
            ps.centerline((t_l + t_r) / 2, t_t - 4, (t_l + t_r) / 2, t_b + 4)
            ps.centerline(t_l - 4, (t_t + t_b) / 2, t_r + 4, (t_t + t_b) / 2)
            ps.dim_v(t_t, t_b, t_r, t_r, t_r + 11.5, f"{p.dims[1]:.2f}")
            ps.view_label(tcx, t_b + 8.5, "TOP VIEW", f"SCALE {sc_lbl}")

            ps.draw_polylines(r_vis, ts, "#334155", 0.25, opacity=0.55)
            hid = HATCH_IDS[(p.item_no - 1) % len(HATCH_IDS)]
            for loop in _section_loops(solid, (cx_mid, 0.0, 0.0), (1, 0, 0), (0, 1, 0), (0, 0, 1)):
                ps.dwg.add(ps.dwg.polygon([ts(u, v) for u, v in loop], fill=f"url(#{hid})",
                                          stroke="#0f172a", stroke_width=0.44))
            s_l, s_t = ts(rb[0], rb[3])
            s_r, s_b = ts(rb[2], rb[1])
            ps.centerline((s_l + s_r) / 2, s_t - 4, (s_l + s_r) / 2, s_b + 4)
            ps.dim_h(s_l, s_r, s_t, s_t, s_t - 8.5, f"{p.dims[1]:.2f}")
            ps.datum(s_r, (s_t + s_b) / 2, "C", "right")
            ps.surf_finish((s_l + s_r) / 2, s_t, f"{p.default_ra:.1f}")
            ps.view_label(scx, f_b + 26.5, "SECTION A-A", f"SCALE {sc_lbl}  (AT X = {cx_mid:.1f})")

        # Isometric reference (upper-right)
        ti, _ = _fit_transform(ib, 344.0, 90.0, 92.0, 74.0)
        ps.draw_polylines(iso_vis, ti, "#0f172a", 0.34)
        ps.view_label(344.0, 134.0, "ISOMETRIC VIEW", "NOT TO SCALE (REF)")

        # Compact B-Rep Cylindrical Feature Table below Isometric (above Title Block)
        ps.feature_table(292.0, 162.0, p)

        png_paths.append(ps.save())
        sheet_manifest.append({"sheet": p.sheet_number, "dwg_no": p.part_number, "title": p.description,
                               "type": p.part_class, "scale": sc_lbl, "png": png_paths[-1], "dxf": ps.dxf_path})

    # Combine all PNGs into one multi-page A3 PDF package
    pdf_path = os.path.join(out_dir, f"{analysis.assembly_id}_COMPLETE_DRAWING_PACKAGE.pdf")
    imgs = [Image.open(p).convert("RGB") for p in png_paths]
    imgs[0].save(pdf_path, save_all=True, append_images=imgs[1:], resolution=212.0)

    return {
        "pdf_path": pdf_path,
        "png_paths": png_paths,
        "sheets": sheet_manifest,
    }
