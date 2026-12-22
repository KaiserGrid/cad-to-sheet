#!/usr/bin/env python3
"""
Auto-Drafting Sample Generator for ASM-001 (Pillow Block Bearing Housing Assembly)
Follows ASME Y14.5-2018 / NASA GSFC X-673-64-1F (Third-Angle Projection) & ISO/BIS clarity rules.
Uses exact OpenCASCADE (OCP) HLRBRep_Algo + BRepAlgoAPI_Section on ISO-10303-21 STEP geometry.
Outputs: A3 SVG, high-res PNG, and DXF.
"""

import math
import os
import svgwrite
import cairosvg
import ezdxf

from OCP.STEPControl import STEPControl_Reader
from OCP.TopExp import TopExp_Explorer
from OCP.TopAbs import TopAbs_SOLID, TopAbs_EDGE, TopAbs_FACE
from OCP.TopoDS import TopoDS
from OCP.Bnd import Bnd_Box
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
from OCP.GCPnts import GCPnts_QuasiUniformDeflection
from OCP.HLRBRep import HLRBRep_Algo, HLRBRep_HLRToShape
from OCP.HLRAlgo import HLRAlgo_Projector
from OCP.gp import gp_Ax2, gp_Pnt, gp_Dir, gp_Pln
from OCP.BRepAlgoAPI import BRepAlgoAPI_Section
from OCP.BRepLib import BRepLib
from OCP.BRep import BRep_Tool
from OCP.GeomAbs import GeomAbs_Line, GeomAbs_Circle


STEP_PATH = "/home/antigravity/auto_drafting/step/ASM-001_pillow_block.step"
OUT_DIR = "/home/antigravity/auto_drafting/drafts"
SVG_PATH = os.path.join(OUT_DIR, "ASM-001_pillow_block_A3.svg")
PNG_PATH = os.path.join(OUT_DIR, "ASM-001_pillow_block_A3.png")
DXF_PATH = os.path.join(OUT_DIR, "ASM-001_pillow_block_A3.dxf")

# A3 Landscape in mm
SHEET_W, SHEET_H = 420.0, 297.0
MARGIN = 10.0  # ISO A3 border (10mm)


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


def sample_edges_2d(compound, deflection=0.05):
    """Extract 2D polylines [(x,y), ...] from an HLR projected compound shape."""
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
                pts = [(p0.X(), p0.Y()), (p1.X(), p1.Y())]
                if math.hypot(pts[1][0] - pts[0][0], pts[1][1] - pts[0][1]) > 1e-3:
                    polylines.append(pts)
            else:
                disc = GCPnts_QuasiUniformDeflection(curve, deflection)
                if disc.IsDone() and disc.NbPoints() >= 2:
                    pts = []
                    for i in range(1, disc.NbPoints() + 1):
                        p = disc.Value(i)
                        pts.append((p.X(), p.Y()))
                    polylines.append(pts)
        except Exception:
            pass
        exp.Next()
    return polylines


def hlr_project(shape, origin, view_dir, x_dir, include_hidden=True, deflection=0.04):
    """
    Exact OpenCASCADE HLR projection.
    Returns (visible_polylines, hidden_polylines) in the projector's 2D (u, v) frame (mm).
    """
    ax2 = gp_Ax2(gp_Pnt(*origin), gp_Dir(*view_dir), gp_Dir(*x_dir))
    proj = HLRAlgo_Projector(ax2)
    hlr = HLRBRep_Algo()
    hlr.Add(shape)
    hlr.Projector(proj)
    hlr.Update()
    hlr.Hide()

    hts = HLRBRep_HLRToShape(hlr)
    vis = []
    hid = []

    for comp in (hts.VCompound(), hts.OutLineVCompound(), hts.Rg1LineVCompound()):
        if not comp.IsNull():
            vis.extend(sample_edges_2d(comp, deflection=deflection))

    if include_hidden:
        for comp in (hts.HCompound(), hts.OutLineHCompound()):
            if not comp.IsNull():
                hid.extend(sample_edges_2d(comp, deflection=deflection))

    return vis, hid


def section_polylines_x0(solid, deflection=0.05):
    """Intersect a 3D solid with plane X=0 and return 2D (Y, Z) segments."""
    pln = gp_Pln(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(1.0, 0.0, 0.0))
    sec = BRepAlgoAPI_Section(solid, pln, False)
    sec.ComputePCurveOn1(True)
    sec.Approximation(True)
    sec.Build()
    if not sec.IsDone():
        return []
    res = sec.Shape()
    segs = []
    exp = TopExp_Explorer(res, TopAbs_EDGE)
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
                    pts = [(disc.Value(i).Y(), disc.Value(i).Z()) for i in range(1, disc.NbPoints() + 1)]
                    segs.append(pts)
        except Exception:
            pass
        exp.Next()
    return segs


def chain_segments_to_loops(segs, tol=0.15):
    """Chain unordered 2D polylines into closed polygon loops for clean section hatching."""
    remaining = [list(s) for s in segs if len(s) >= 2]
    loops = []
    while remaining:
        cur = remaining.pop(0)
        changed = True
        while changed:
            changed = False
            # check if closed
            if len(cur) >= 3 and math.hypot(cur[0][0] - cur[-1][0], cur[0][1] - cur[-1][1]) < tol:
                break
            end = cur[-1]
            best_i = None
            best_rev = False
            best_d = tol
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
    xs, ys = [], []
    for pl in polylines:
        for x, y in pl:
            xs.append(x)
            ys.append(y)
    return min(xs), min(ys), max(xs), max(ys)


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


class DrawingBuilder:
    def __init__(self, svg_path, dxf_path):
        self.dwg = svgwrite.Drawing(
            svg_path,
            size=(f"{SHEET_W}mm", f"{SHEET_H}mm"),
            viewBox=f"0 0 {SHEET_W} {SHEET_H}",
            profile="full",
        )
        self.dwg.defs.add(self.dwg.style("""
            .lbl { font-family: 'DejaVu Sans', 'Liberation Sans', Arial, sans-serif; fill: #0f172a; }
            .mono { font-family: 'DejaVu Sans Mono', 'Liberation Mono', monospace; fill: #0f172a; }
            .dim-txt { font-family: 'DejaVu Sans', 'Liberation Sans', Arial, sans-serif; fill: #1e293b; font-size: 3.1px; font-weight: 500; }
            .note-txt { font-family: 'DejaVu Sans', 'Liberation Sans', Arial, sans-serif; fill: #1e293b; font-size: 2.35px; }
            .tbl-txt { font-family: 'DejaVu Sans', 'Liberation Sans', Arial, sans-serif; fill: #0f172a; font-size: 2.25px; }
            .tbl-hdr { font-family: 'DejaVu Sans', 'Liberation Sans', Arial, sans-serif; fill: #0f172a; font-size: 2.3px; font-weight: 700; }
            .view-ttl { font-family: 'DejaVu Sans', 'Liberation Sans', Arial, sans-serif; fill: #0f172a; font-size: 3.3px; font-weight: 700; letter-spacing: 0.25px; }
            .view-sub { font-family: 'DejaVu Sans', 'Liberation Sans', Arial, sans-serif; fill: #475569; font-size: 2.3px; font-weight: 600; }
        """))
        # Background crisp white
        self.dwg.add(self.dwg.rect((0, 0), (SHEET_W, SHEET_H), fill="#ffffff"))

        # Hatch patterns (45° and -45°, different spacings for adjacent parts!)
        self._add_hatch_pattern("hatch_base", 45, 2.2, "#1e293b")
        self._add_hatch_pattern("hatch_cap", -45, 2.2, "#1e293b")
        self._add_hatch_pattern("hatch_bush", 45, 1.15, "#0f172a")
        self._add_hatch_pattern("hatch_collar", -45, 1.45, "#0f172a")

        # DXF setup
        self.dxf = ezdxf.new("R2010")
        self.msp = self.dxf.modelspace()
        self.dxf.layers.add("BORDER", color=7, lineweight=50)
        self.dxf.layers.add("VISIBLE", color=7, lineweight=50)
        self.dxf.layers.add("HIDDEN", color=8, linetype="DASHED", lineweight=25)
        self.dxf.layers.add("CENTER", color=1, linetype="CENTER", lineweight=18)
        self.dxf.layers.add("DIM", color=4, lineweight=18)
        self.dxf.layers.add("SECTION", color=3, lineweight=60)
        self.dxf.layers.add("TEXT", color=7, lineweight=18)
        self.dxf_path = dxf_path
        self.svg_path = svg_path

    def _add_hatch_pattern(self, pid, angle, spacing, color):
        pat = self.dwg.pattern(
            id=pid,
            size=(spacing, spacing),
            patternUnits="userSpaceOnUse",
            patternTransform=f"rotate({angle})",
        )
        pat.add(self.dwg.line((0, 0), (0, spacing), stroke=color, stroke_width=0.25))
        self.dwg.defs.add(pat)

    def _dxf_line(self, x1, y1, x2, y2, layer="VISIBLE"):
        # DXF Y-up relative to sheet bottom
        self.msp.add_line((x1, SHEET_H - y1), (x2, SHEET_H - y2), dxfattribs={"layer": layer})

    def draw_border_and_zones(self):
        # Outer trim edge
        self.dwg.add(self.dwg.rect((0.2, 0.2), (SHEET_W - 0.4, SHEET_H - 0.4),
                                   fill="none", stroke="#cbd5e1", stroke_width=0.25))
        # Inner drawing frame (10mm margin per ISO A3 / ANSI style)
        fx, fy = MARGIN, MARGIN
        fw, fh = SHEET_W - 2 * MARGIN, SHEET_H - 2 * MARGIN
        self.dwg.add(self.dwg.rect((fx, fy), (fw, fh), fill="none", stroke="#0f172a", stroke_width=0.70))
        # Outer zone border line (4mm outside frame)
        zx, zy = MARGIN - 4.8, MARGIN - 4.8
        zw, zh = SHEET_W - 2 * zx, SHEET_H - 2 * zy
        self.dwg.add(self.dwg.rect((zx, zy), (zw, zh), fill="none", stroke="#0f172a", stroke_width=0.28))

        # Horizontal zones: 8 columns numbered 8..1 left to right (NASA/ANSI right-to-left numbering!)
        ncols = 8
        cw = fw / ncols
        for i in range(ncols):
            num = str(ncols - i)
            cx = fx + (i + 0.5) * cw
            # top & bottom labels
            for ty in (fy - 1.5, fy + fh + 3.6):
                self.dwg.add(self.dwg.text(num, insert=(cx, ty), text_anchor="middle",
                                           class_="lbl", font_size="2.6px", font_weight="600"))
            if i > 0:
                tx = fx + i * cw
                self.dwg.add(self.dwg.line((tx, zy), (tx, fy), stroke="#0f172a", stroke_width=0.25))
                self.dwg.add(self.dwg.line((tx, fy + fh), (tx, zy + zh), stroke="#0f172a", stroke_width=0.25))

        # Vertical zones: 6 rows lettered A..F bottom to top (NASA/ANSI!)
        nrows = 6
        rh = fh / nrows
        letters = ["F", "E", "D", "C", "B", "A"]
        for i, let in enumerate(letters):
            cy = fy + (i + 0.5) * rh + 0.9
            for tx in (fx - 2.4, fx + fw + 2.4):
                self.dwg.add(self.dwg.text(let, insert=(tx, cy), text_anchor="middle",
                                           class_="lbl", font_size="2.6px", font_weight="600"))
            if i > 0:
                ty = fy + i * rh
                self.dwg.add(self.dwg.line((zx, ty), (fx, ty), stroke="#0f172a", stroke_width=0.25))
                self.dwg.add(self.dwg.line((fx + fw, ty), (zx + zw, ty), stroke="#0f172a", stroke_width=0.25))

        # Centring marks on 4 sides
        mx, my = SHEET_W / 2, SHEET_H / 2
        for x1, y1, x2, y2 in [
            (mx, zy - 1.5, mx, fy + 3.0),
            (mx, fy + fh - 3.0, mx, zy + zh + 1.5),
            (zx - 1.5, my, fx + 3.0, my),
            (fx + fw - 3.0, my, zx + zw + 1.5, my),
        ]:
            self.dwg.add(self.dwg.line((x1, y1), (x2, y2), stroke="#0f172a", stroke_width=0.5))

    def draw_title_block(self):
        # Bottom-right title block: 158mm wide x 48mm tall
        tb_w, tb_h = 158.0, 48.0
        tx = SHEET_W - MARGIN - tb_w
        ty = SHEET_H - MARGIN - tb_h

        self.dwg.add(self.dwg.rect((tx, ty), (tb_w, tb_h), fill="#ffffff", stroke="#0f172a", stroke_width=0.65))

        # Vertical divider: left 56mm = General Tolerances & Projection, right 102mm = Title/Meta
        mid_x = tx + 56.0
        self.dwg.add(self.dwg.line((mid_x, ty), (mid_x, ty + tb_h), stroke="#0f172a", stroke_width=0.45))

        # --- LEFT COLUMN: General Tolerances + Third-Angle Symbol ---
        self.dwg.add(self.dwg.line((tx, ty + 29.0), (mid_x, ty + 29.0), stroke="#0f172a", stroke_width=0.35))
        tol_lines = [
            ("UNLESS OTHERWISE SPECIFIED:", True, 1.95),
            ("DIMENSIONS ARE IN MILLIMETERS (mm)", False, 1.85),
            ("TOLERANCES:  X      ±0.50", False, 1.95),
            ("             X.X    ±0.20", False, 1.95),
            ("             X.XX   ±0.10", False, 1.95),
            ("ANGLES:      ±0.5°", False, 1.95),
            ("SURFACE FINISH: Ra 3.2 µm MAX", False, 1.85),
            ("BREAK ALL SHARP EDGES 0.3 MAX", False, 1.80),
        ]
        ly = ty + 4.0
        for txt, bold, fs in tol_lines:
            self.dwg.add(self.dwg.text(txt, insert=(tx + 2.5, ly), class_="mono",
                                       font_size=f"{fs}px", font_weight="700" if bold else "400"))
            ly += 3.25

        # Third-angle projection label & symbol
        self.dwg.add(self.dwg.text("THIRD ANGLE PROJECTION", insert=(tx + 28.0, ty + 32.8),
                                   text_anchor="middle", class_="lbl", font_size="2.0px", font_weight="700"))
        self.dwg.add(self.dwg.text("ASME Y14.5-2018 / Y14.3", insert=(tx + 28.0, ty + 45.8),
                                   text_anchor="middle", class_="lbl", font_size="1.75px", fill="#475569"))

        # Symbol geometry (centered at x = tx+28, y = ty+38.8)
        sy = ty + 38.8
        # Truncated cone (side view) on LEFT in Third-Angle
        cx1, cx2 = tx + 13.0, tx + 23.0
        self.dwg.add(self.dwg.polygon([(cx1, sy - 2.3), (cx2, sy - 4.2), (cx2, sy + 4.2), (cx1, sy + 2.3)],
                                      fill="none", stroke="#0f172a", stroke_width=0.38))
        # Concentric circles on RIGHT in Third-Angle
        ccx = tx + 34.5
        self.dwg.add(self.dwg.circle((ccx, sy), r=4.2, fill="none", stroke="#0f172a", stroke_width=0.38))
        self.dwg.add(self.dwg.circle((ccx, sy), r=2.3, fill="none", stroke="#0f172a", stroke_width=0.38))
        # Centerlines through symbol
        self.dwg.add(self.dwg.line((tx + 10.0, sy), (tx + 25.5, sy),
                                   stroke="#0f172a", stroke_width=0.18, stroke_dasharray="4,1.1,0.8,1.1"))
        self.dwg.add(self.dwg.line((ccx - 6.0, sy), (ccx + 6.0, sy),
                                   stroke="#0f172a", stroke_width=0.18, stroke_dasharray="4,1.1,0.8,1.1"))
        self.dwg.add(self.dwg.line((ccx, sy - 5.6), (ccx, sy + 5.6),
                                   stroke="#0f172a", stroke_width=0.18, stroke_dasharray="4,1.1,0.8,1.1"))

        # --- RIGHT COLUMN: Title, Drawing No., Metadata ---
        # Row 1: Organization / Standard banner (0..10)
        self.dwg.add(self.dwg.line((mid_x, ty + 10.0), (tx + tb_w, ty + 10.0), stroke="#0f172a", stroke_width=0.35))
        self.dwg.add(self.dwg.text("AEROSPACE PRECISION ASSEMBLIES — AUTO-DRAFTED FROM STEP B-REP",
                                   insert=(mid_x + 51.0, ty + 4.3), text_anchor="middle",
                                   class_="lbl", font_size="2.0px", font_weight="700", fill="#334155"))
        self.dwg.add(self.dwg.text("SOURCE: Rokala/as9100d-asme-y145-vlm-dataset  |  AS9100 REV D COMPLIANT LAYOUT",
                                   insert=(mid_x + 51.0, ty + 7.9), text_anchor="middle",
                                   class_="lbl", font_size="1.75px", fill="#64748b"))

        # Row 2: Title (10..26)
        self.dwg.add(self.dwg.line((mid_x, ty + 26.0), (tx + tb_w, ty + 26.0), stroke="#0f172a", stroke_width=0.35))
        self.dwg.add(self.dwg.text("TITLE", insert=(mid_x + 2.0, ty + 13.0), class_="lbl", font_size="1.65px", fill="#64748b"))
        self.dwg.add(self.dwg.text("PILLOW BLOCK BEARING", insert=(mid_x + 51.0, ty + 18.2),
                                   text_anchor="middle", class_="lbl", font_size="4.0px", font_weight="700"))
        self.dwg.add(self.dwg.text("HOUSING ASSEMBLY", insert=(mid_x + 51.0, ty + 23.2),
                                   text_anchor="middle", class_="lbl", font_size="3.4px", font_weight="700"))

        # Row 3: SIZE | DWG NO. | REV (26..37)
        self.dwg.add(self.dwg.line((mid_x, ty + 37.0), (tx + tb_w, ty + 37.0), stroke="#0f172a", stroke_width=0.35))
        c1, c2 = mid_x + 18.0, mid_x + 84.0
        self.dwg.add(self.dwg.line((c1, ty + 26.0), (c1, ty + 37.0), stroke="#0f172a", stroke_width=0.35))
        self.dwg.add(self.dwg.line((c2, ty + 26.0), (c2, ty + 37.0), stroke="#0f172a", stroke_width=0.35))
        for lbl, val, lx, vx, fs in [
            ("SIZE", "A3", mid_x + 2.0, mid_x + 9.0, 3.6),
            ("DRAWING NO.", "ASM-001", c1 + 2.0, (c1 + c2) / 2, 4.0),
            ("REV", "A", c2 + 2.0, c2 + 9.0, 3.6),
        ]:
            self.dwg.add(self.dwg.text(lbl, insert=(lx, ty + 28.8), class_="lbl", font_size="1.6px", fill="#64748b"))
            self.dwg.add(self.dwg.text(val, insert=(vx, ty + 34.4), text_anchor="middle",
                                       class_="lbl", font_size=f"{fs}px", font_weight="700"))

        # Row 4: SCALE | WEIGHT | DATE | SHEET (37..48)
        d1, d2, d3 = mid_x + 24.0, mid_x + 50.0, mid_x + 76.0
        for dx in (d1, d2, d3):
            self.dwg.add(self.dwg.line((dx, ty + 37.0), (dx, ty + tb_h), stroke="#0f172a", stroke_width=0.35))
        for lbl, val, lx, vx in [
            ("SCALE", "0.85:1", mid_x + 2.0, mid_x + 12.0),
            ("UNITS", "MM", d1 + 2.0, d1 + 13.0),
            ("DATE", "2026-12-22", d2 + 2.0, d2 + 13.0),
            ("SHEET", "1 OF 1", d3 + 2.0, d3 + 13.0),
        ]:
            self.dwg.add(self.dwg.text(lbl, insert=(lx, ty + 39.8), class_="lbl", font_size="1.6px", fill="#64748b"))
            self.dwg.add(self.dwg.text(val, insert=(vx, ty + 45.2), text_anchor="middle",
                                       class_="lbl", font_size="2.6px", font_weight="700"))

    def draw_revision_block(self):
        # Top-right revision block: 112mm wide
        rw = 112.0
        rx = SHEET_W - MARGIN - rw
        ry = MARGIN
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

        vals = ["—", "A", "INITIAL RELEASE (AUTO-DRAFT FROM B-REP)", "2026-12-22", "ENG"]
        cx = rx
        for (title, w), val in zip(cols, vals):
            self.dwg.add(self.dwg.text(val, insert=(cx + w / 2, ry + rh_hdr + 3.7), text_anchor="middle",
                                       class_="tbl-txt", font_size="1.85px"))
            cx += w

    def draw_bom_table(self):
        # Directly above title block on the right (bottom-up per ASME Y14.34 / ANSI!)
        bw = 158.0
        bx = SHEET_W - MARGIN - bw
        rows = [
            ("1", "1001-PBH-01", "BASE HOUSING", "1", "6061-T6 ALUM / AMS-QQ-A-250/11"),
            ("2", "1001-PBH-02", "BEARING CAP", "1", "6061-T6 ALUM / AMS-QQ-A-250/11"),
            ("3", "1001-PBH-03", "BRONZE BUSHING", "1", "C93200 BEARING BRONZE"),
            ("4", "1001-PBH-04", "SHAFT COLLAR", "1", "4140 ALLOY STEEL / AMS 6382"),
            ("5", "NAS1352-08-24", "M8 × 24 SHCS", "2", "A286 CRES / PASSIVATED"),
        ]
        cols = [("ITEM", 10), ("PART NUMBER", 31), ("DESCRIPTION", 38), ("QTY", 10), ("MATERIAL / SPEC (REF)", 69)]
        row_h = 4.9
        hdr_h = 5.4
        total_h = hdr_h + len(rows) * row_h
        by = SHEET_H - MARGIN - 48.0 - total_h  # sits flush on top of title block

        self.dwg.add(self.dwg.rect((bx, by), (bw, total_h), fill="#ffffff", stroke="#0f172a", stroke_width=0.55))
        # Header
        self.dwg.add(self.dwg.rect((bx, by), (bw, hdr_h), fill="#f1f5f9", stroke="#0f172a", stroke_width=0.35))
        cx = bx
        for title, w in cols:
            self.dwg.add(self.dwg.text(title, insert=(cx + w / 2, by + 3.6), text_anchor="middle",
                                       class_="tbl-hdr", font_size="2.0px"))
            cx += w
            if cx < bx + bw - 0.1:
                self.dwg.add(self.dwg.line((cx, by), (cx, by + total_h), stroke="#0f172a", stroke_width=0.25))

        for idx, rdata in enumerate(rows):
            ry = by + hdr_h + idx * row_h
            self.dwg.add(self.dwg.line((bx, ry), (bx + bw, ry), stroke="#0f172a", stroke_width=0.22))
            cx = bx
            for (title, w), val in zip(cols, rdata):
                anchor = "middle" if title in ("ITEM", "QTY") else "start"
                tx = cx + w / 2 if anchor == "middle" else cx + 2.0
                self.dwg.add(self.dwg.text(val, insert=(tx, ry + 3.35), text_anchor=anchor,
                                           class_="tbl-txt", font_size="1.95px"))
                cx += w

        # Small caption above BOM
        self.dwg.add(self.dwg.text("PARTS LIST (BILL OF MATERIALS)", insert=(bx + 1.5, by - 1.5),
                                   class_="tbl-hdr", font_size="2.2px"))

    def draw_general_notes(self):
        # Upper-left corner per NASA GSFC Sec 2.4.2 preferred location!
        nx, ny = MARGIN + 5.0, MARGIN + 7.5
        self.dwg.add(self.dwg.text("NOTES (UNLESS OTHERWISE SPECIFIED):", insert=(nx, ny),
                                   class_="tbl-hdr", font_size="2.4px"))
        notes = [
            "1. INTERPRET DRAWING PER ASME Y14.5-2018 & ASME Y14.3.",
            "2. ALL DIMENSIONS ARE IN MILLIMETERS (mm) AT 20°C.",
            "3. DATUMS A, B, C SHALL BE ESTABLISHED ON MATING SURFACES.",
            "4. REMOVE ALL BURRS AND BREAK SHARP EDGES 0.3 MAX.",
            "5. SURFACE TEXTURE: Ra 3.2 µm MAX; BORE ID Ra 1.6 µm.",
            "6. TORQUE ITEM 5 (M8 SHCS) TO 24 ± 2 N·m WITH DRY FILM LUBE.",
            "7. FASTENERS & BUSHING SHALL NOT BE CROSS-HATCHED IN SECTION",
            "   (FASTENERS ONLY; BUSHING CUT PER ASSEMBLY SECTION A-A).",
            "8. MATERIAL CALLOUTS ARE PROPOSED NOMINAL AEROSPACE SPECS",
            "   (STEP B-REP PROVIDES GEOMETRY & PART NAMES ONLY).",
        ]
        y = ny + 4.3
        for line in notes:
            self.dwg.add(self.dwg.text(line, insert=(nx, y), class_="note-txt", font_size="2.05px"))
            y += 3.35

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

    def draw_centerline(self, x1, y1, x2, y2):
        self.dwg.add(self.dwg.line((x1, y1), (x2, y2), stroke="#dc2626", stroke_width=0.18,
                                   stroke_dasharray="6,1.5,1.2,1.5"))
        self._dxf_line(x1, y1, x2, y2, layer="CENTER")

    def draw_arrow(self, x, y, dx, dy, size=2.3, color="#1e293b"):
        # Filled 15° sharp engineering arrowhead pointing toward (x, y) along (dx, dy)
        L = math.hypot(dx, dy) or 1.0
        ux, uy = dx / L, dy / L
        px, py = -uy, ux
        hw = size * 0.24
        p1 = (x, y)
        p2 = (x - ux * size + px * hw, y - uy * size + py * hw)
        p3 = (x - ux * size - px * hw, y - uy * size - py * hw)
        self.dwg.add(self.dwg.polygon([p1, p2, p3], fill=color, stroke="none"))

    def dim_h(self, x1, x2, y_feat1, y_feat2, y_dim, text, gap=1.2, ext_over=1.6):
        """Horizontal linear dimension (ASME Y14.5: gap on extension lines, broken dim line, horizontal text)."""
        if x1 > x2:
            x1, x2, y_feat1, y_feat2 = x2, x1, y_feat2, y_feat1
        for x, yf in ((x1, y_feat1), (x2, y_feat2)):
            sgn = -1.0 if y_dim < yf else 1.0
            self.dwg.add(self.dwg.line((x, yf + sgn * gap), (x, y_dim + sgn * ext_over),
                                       stroke="#1e293b", stroke_width=0.20))
        span = abs(x2 - x1)
        tw = max(len(text) * 1.95 + 2.0, 6.0)
        mx = (x1 + x2) / 2.0
        if span > tw + 6.0:
            self.dwg.add(self.dwg.line((x1, y_dim), (mx - tw / 2, y_dim), stroke="#1e293b", stroke_width=0.20))
            self.dwg.add(self.dwg.line((mx + tw / 2, y_dim), (x2, y_dim), stroke="#1e293b", stroke_width=0.20))
            self.draw_arrow(x1, y_dim, -1, 0)
            self.draw_arrow(x2, y_dim, 1, 0)
            self.dwg.add(self.dwg.text(text, insert=(mx, y_dim + 1.05), text_anchor="middle", class_="dim-txt"))
        else:
            self.dwg.add(self.dwg.line((x1 - 5.5, y_dim), (x2 + 5.5, y_dim), stroke="#1e293b", stroke_width=0.20))
            self.draw_arrow(x1, y_dim, 1, 0)
            self.draw_arrow(x2, y_dim, -1, 0)
            self.dwg.add(self.dwg.text(text, insert=(x2 + 6.5, y_dim + 1.05), text_anchor="start", class_="dim-txt"))

    def dim_v(self, y1, y2, x_feat1, x_feat2, x_dim, text, gap=1.2, ext_over=1.6):
        """Vertical linear dimension (unidirectional horizontal text per ASME Y14.5)."""
        if y1 > y2:
            y1, y2, x_feat1, x_feat2 = y2, y1, x_feat2, x_feat1
        for y, xf in ((y1, x_feat1), (y2, x_feat2)):
            sgn = -1.0 if x_dim < xf else 1.0
            self.dwg.add(self.dwg.line((xf + sgn * gap, y), (x_dim + sgn * ext_over, y),
                                       stroke="#1e293b", stroke_width=0.20))
        my = (y1 + y2) / 2.0
        span = abs(y2 - y1)
        if span > 10.0:
            self.dwg.add(self.dwg.line((x_dim, y1), (x_dim, my - 2.6), stroke="#1e293b", stroke_width=0.20))
            self.dwg.add(self.dwg.line((x_dim, my + 2.6), (x_dim, y2), stroke="#1e293b", stroke_width=0.20))
            self.draw_arrow(x_dim, y1, 0, -1)
            self.draw_arrow(x_dim, y2, 0, 1)
            self.dwg.add(self.dwg.text(text, insert=(x_dim, my + 1.05), text_anchor="middle", class_="dim-txt"))
        else:
            self.dwg.add(self.dwg.line((x_dim, y1 - 5.0), (x_dim, y2 + 5.0), stroke="#1e293b", stroke_width=0.20))
            self.draw_arrow(x_dim, y1, 0, 1)
            self.draw_arrow(x_dim, y2, 0, -1)
            self.dwg.add(self.dwg.text(text, insert=(x_dim + 1.8, my + 1.05), text_anchor="start", class_="dim-txt"))

    def leader_note(self, px, py, elbow_x, elbow_y, text_lines, align="start", dot=False):
        """Standard leader line ending in arrowhead (edge) or dot (interior surface)."""
        self.dwg.add(self.dwg.line((px, py), (elbow_x, elbow_y), stroke="#1e293b", stroke_width=0.20))
        tail = 4.5 if align == "start" else -4.5
        self.dwg.add(self.dwg.line((elbow_x, elbow_y), (elbow_x + tail, elbow_y), stroke="#1e293b", stroke_width=0.20))
        if dot:
            self.dwg.add(self.dwg.circle((px, py), r=0.55, fill="#1e293b", stroke="none"))
        else:
            self.draw_arrow(px, py, px - elbow_x, py - elbow_y, size=2.2)
        tx = elbow_x + (tail + 1.0 if align == "start" else tail - 1.0)
        y = elbow_y + 0.9
        for line in text_lines:
            self.dwg.add(self.dwg.text(line, insert=(tx, y), text_anchor=align, class_="dim-txt", font_size="2.6px"))
            y += 3.1

    def datum_symbol(self, x, y, letter, side="bottom"):
        """ASME Y14.5 datum feature symbol: filled triangle on surface/extension + square box."""
        box = 4.8
        if side == "bottom":
            self.dwg.add(self.dwg.polygon([(x - 1.7, y), (x + 1.7, y), (x, y + 2.4)], fill="#0f172a"))
            self.dwg.add(self.dwg.line((x, y + 2.4), (x, y + 5.2), stroke="#0f172a", stroke_width=0.28))
            self.dwg.add(self.dwg.rect((x - box / 2, y + 5.2), (box, box), fill="#ffffff", stroke="#0f172a", stroke_width=0.35))
            self.dwg.add(self.dwg.text(letter, insert=(x, y + 5.2 + 3.4), text_anchor="middle",
                                       class_="lbl", font_size="2.8px", font_weight="700"))
        elif side == "left":
            self.dwg.add(self.dwg.polygon([(x, y - 1.7), (x, y + 1.7), (x - 2.4, y)], fill="#0f172a"))
            self.dwg.add(self.dwg.line((x - 2.4, y), (x - 5.2, y), stroke="#0f172a", stroke_width=0.28))
            self.dwg.add(self.dwg.rect((x - 5.2 - box, y - box / 2), (box, box), fill="#ffffff", stroke="#0f172a", stroke_width=0.35))
            self.dwg.add(self.dwg.text(letter, insert=(x - 5.2 - box / 2, y + 1.0), text_anchor="middle",
                                       class_="lbl", font_size="2.8px", font_weight="700"))

    def gdt_fcf(self, x, y, cells):
        """Draw ASME Y14.5 Feature Control Frame starting at (x, y) top-left."""
        h = 5.4
        cx = x
        for text, w, is_sym in cells:
            self.dwg.add(self.dwg.rect((cx, y), (w, h), fill="#ffffff", stroke="#0f172a", stroke_width=0.30))
            if is_sym == "pos":
                # True position crosshair circle
                scx, scy = cx + w / 2, y + h / 2
                self.dwg.add(self.dwg.circle((scx, scy), r=1.55, fill="none", stroke="#0f172a", stroke_width=0.25))
                self.dwg.add(self.dwg.line((scx - 2.1, scy), (scx + 2.1, scy), stroke="#0f172a", stroke_width=0.22))
                self.dwg.add(self.dwg.line((scx, scy - 2.1), (scx, scy + 2.1), stroke="#0f172a", stroke_width=0.22))
            elif is_sym == "flat":
                scx, scy = cx + w / 2, y + h / 2
                self.dwg.add(self.dwg.polygon([(scx - 1.9, scy + 1.1), (scx + 1.0, scy + 1.1),
                                               (scx + 1.9, scy - 1.1), (scx - 1.0, scy - 1.1)],
                                              fill="none", stroke="#0f172a", stroke_width=0.25))
            else:
                self.dwg.add(self.dwg.text(text, insert=(cx + w / 2, y + 3.7), text_anchor="middle",
                                           class_="lbl", font_size="2.45px", font_weight="600"))
            cx += w
        return cx

    def item_balloon(self, px, py, bx, by, num, dot=True):
        self.dwg.add(self.dwg.line((px, py), (bx, by), stroke="#0369a1", stroke_width=0.22))
        if dot:
            self.dwg.add(self.dwg.circle((px, py), r=0.55, fill="#0369a1", stroke="none"))
        else:
            self.draw_arrow(px, py, px - bx, py - by, size=2.1, color="#0369a1")
        self.dwg.add(self.dwg.circle((bx, by), r=3.1, fill="#ffffff", stroke="#0369a1", stroke_width=0.35))
        self.dwg.add(self.dwg.text(str(num), insert=(bx, by + 1.0), text_anchor="middle",
                                   class_="lbl", font_size="2.55px", font_weight="700", fill="#0369a1"))

    def surface_finish(self, x, y, ra_val="1.6"):
        """Basic ISO/ASME machining-required surface texture symbol resting at (x, y)."""
        p0 = (x, y)
        p1 = (x - 1.4, y - 2.4)
        p2 = (x + 2.8, y - 4.8)
        self.dwg.add(self.dwg.polyline([p1, p0, p2], fill="none", stroke="#0f172a", stroke_width=0.24))
        self.dwg.add(self.dwg.line(p1, (x + 1.4, y - 2.4), stroke="#0f172a", stroke_width=0.24))
        self.dwg.add(self.dwg.text(ra_val, insert=(x - 0.1, y - 3.0), text_anchor="middle",
                                   class_="lbl", font_size="1.9px", font_weight="600"))

    def view_label(self, cx, y, title, sub=None):
        self.dwg.add(self.dwg.text(title, insert=(cx, y), text_anchor="middle", class_="view-ttl"))
        if sub:
            self.dwg.add(self.dwg.text(sub, insert=(cx, y + 3.2), text_anchor="middle", class_="view-sub"))

    def save(self):
        self.dwg.save()
        self.dxf.saveas(self.dxf_path)
        # Render crisp 300 DPI PNG
        cairosvg.svg2png(url=self.svg_path, write_to=PNG_PATH, output_width=3508, output_height=2480)


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    print("Loading STEP:", STEP_PATH)
    shape, solids = load_step(STEP_PATH)
    xmin, ymin, zmin, xmax, ymax, zmax = shape_bbox(shape)
    print(f"Assembly BBox: X[{xmin:.2f},{xmax:.2f}] Y[{ymin:.2f},{ymax:.2f}] Z[{zmin:.2f},{zmax:.2f}]")
    print(f"Solids count: {len(solids)}")

    # Compute exact HLR projections (Third-Angle Projection, scale 1:1!)
    print("Running OpenCASCADE HLR: Front view (-Y look)...")
    # Front view: looking along +Y (from front -Y side toward +Y), so u = X, v = Z
    front_vis, front_hid = hlr_project(shape, (0, -200, 0), (0, -1, 0), (1, 0, 0), include_hidden=True)
    front_vis, front_hid = dedup_polylines(front_vis), dedup_polylines(front_hid)

    print("Running OpenCASCADE HLR: Top view (+Z look)...")
    # Top view: looking down from +Z toward -Z, so u = X, v = Y
    top_vis, top_hid = hlr_project(shape, (0, 0, 200), (0, 0, 1), (1, 0, 0), include_hidden=True)
    top_vis, top_hid = dedup_polylines(top_vis), dedup_polylines(top_hid)

    print("Running OpenCASCADE HLR: Right side view (+X look, background for Section A-A)...")
    # Right view: looking from +X toward -X, so u = Y, v = Z
    right_vis, right_hid = hlr_project(shape, (200, 0, 0), (1, 0, 0), (0, 1, 0), include_hidden=False)
    right_vis = dedup_polylines(right_vis)

    print("Computing exact B-Rep Section A-A at X=0...")
    # Solids 0=Base, 1=Cap, 2=Bushing, 3=Collar (Solids 4,5 are M8 bolts at X=+-25, not on X=0)
    sec_loops = {}
    for idx in (0, 1, 2, 3):
        segs = section_polylines_x0(solids[idx])
        sec_loops[idx] = chain_segments_to_loops(segs, tol=0.25)
        print(f"  Solid {idx+1} section loops: {len(sec_loops[idx])}")

    print("Running OpenCASCADE HLR: Isometric view...")
    iso_dir = (1.0, -1.0, 0.82)
    iso_x = (1.0, 1.0, 0.0)
    iso_vis, _ = hlr_project(shape, (0, 0, 0), iso_dir, iso_x, include_hidden=False, deflection=0.08)
    iso_vis = dedup_polylines(iso_vis)

    # Check bounds of each view to place cleanly on A3 (420 x 297 mm) at exact 1:1 scale!
    print("Front HLR bounds:", [round(v, 1) for v in poly_bbox(front_vis)])
    print("Top HLR bounds:  ", [round(v, 1) for v in poly_bbox(top_vis)])
    print("Right HLR bounds:", [round(v, 1) for v in poly_bbox(right_vis)])
    ix0, iy0, ix1, iy1 = poly_bbox(iso_vis)
    print(f"Iso HLR bounds:  {[round(v,1) for v in (ix0,iy0,ix1,iy1)]}")

    db = DrawingBuilder(SVG_PATH, DXF_PATH)
    db.draw_border_and_zones()
    db.draw_revision_block()
    db.draw_title_block()
    db.draw_bom_table()
    db.draw_general_notes()

    # ============================================================
    # VIEW PLACEMENT (exact 1:1 scale for Ortho + Section!)
    # ============================================================
    # Generous spacing so Section A-A clears the BOM table (left edge at X=252) cleanly!
    SCALE = 0.85
    front_cx, front_bot = 98.0, 236.0
    top_cx, top_cy = 98.0, 102.0
    sec_cx, sec_bot = 212.0, 236.0

    # HLR transforms: note SVG Y is DOWN, model Z / Y is UP
    def tf_front(u, v):
        return (front_cx + u * SCALE, front_bot - v * SCALE)

    def tf_top(u, v):
        return (top_cx + u * SCALE, top_cy - v * SCALE)

    def tf_sec(u, v):
        return (sec_cx + u * SCALE, sec_bot - v * SCALE)

    # --- 1. FRONT VIEW ---
    db.draw_polylines(front_hid, tf_front, stroke="#64748b", stroke_width=0.22, dasharray="2.2,1.1", layer="HIDDEN")
    db.draw_polylines(front_vis, tf_front, stroke="#0f172a", stroke_width=0.46, layer="VISIBLE")
    # Centerlines on Front View
    fx0, fz0 = tf_front(0, -6)
    fx1, fz1 = tf_front(0, 80)
    db.draw_centerline(fx0, fz0, fx1, fz1)
    bx0, bz0 = tf_front(-72, 38)
    bx1, bz1 = tf_front(72, 38)
    db.draw_centerline(bx0, bz0, bx1, bz1)
    for bx in (-25, 25):
        p1, p2 = tf_front(bx, 15), tf_front(bx, 74)
        db.draw_centerline(p1[0], p1[1], p2[0], p2[1])
    db.view_label(front_cx, front_bot + 26.5, "FRONT VIEW", "SCALE 0.85:1")

    # Cutting Plane A-A on Front View (vertical line at X=0; arrows well above 50.0 dim!)
    cp_top = tf_front(0, 94)
    cp_bot = tf_front(0, -10)
    db.dwg.add(db.dwg.line(cp_top, cp_bot, stroke="#0f172a", stroke_width=0.26, stroke_dasharray="7,1.5,1.5,1.5,1.5,1.5"))
    db.dwg.add(db.dwg.line((cp_top[0], cp_top[1]), (cp_top[0], cp_top[1] + 5.0), stroke="#0f172a", stroke_width=0.75))
    db.dwg.add(db.dwg.line((cp_bot[0], cp_bot[1]), (cp_bot[0], cp_bot[1] - 5.0), stroke="#0f172a", stroke_width=0.75))
    for cy_end in (cp_top[1] + 0.5, cp_bot[1] - 0.5):
        db.dwg.add(db.dwg.line((cp_top[0], cy_end), (cp_top[0] - 7.5, cy_end), stroke="#0f172a", stroke_width=0.32))
        db.draw_arrow(cp_top[0] - 8.0, cy_end, -1, 0, size=2.6, color="#0f172a")
    db.dwg.add(db.dwg.text("A", insert=(cp_top[0] - 11.0, cp_top[1] + 1.4), text_anchor="middle",
                           class_="view-ttl", font_size="3.4px"))
    db.dwg.add(db.dwg.text("A", insert=(cp_bot[0] - 11.0, cp_bot[1] + 0.5), text_anchor="middle",
                           class_="view-ttl", font_size="3.4px"))

    # --- 2. TOP VIEW (directly above Front View — Third-Angle!) ---
    db.draw_polylines(top_hid, tf_top, stroke="#64748b", stroke_width=0.20, dasharray="2.2,1.1", layer="HIDDEN")
    db.draw_polylines(top_vis, tf_top, stroke="#0f172a", stroke_width=0.44, layer="VISIBLE")
    p1, p2 = tf_top(-72, 0), tf_top(72, 0)
    db.draw_centerline(p1[0], p1[1], p2[0], p2[1])
    p1, p2 = tf_top(0, -34), tf_top(0, 42)
    db.draw_centerline(p1[0], p1[1], p2[0], p2[1])
    for mx in (-49, 49):
        p1, p2 = tf_top(mx, -14), tf_top(mx, 14)
        db.draw_centerline(p1[0], p1[1], p2[0], p2[1])
    db.view_label(top_cx, top_cy + 44.0, "TOP VIEW", "SCALE 0.85:1")

    # --- 3. SECTION A-A (Right side full section at X=0) ---
    db.draw_polylines(right_vis, tf_sec, stroke="#334155", stroke_width=0.28, layer="VISIBLE", opacity=0.55)
    hatch_map = {
        0: "url(#hatch_base)",
        1: "url(#hatch_cap)",
        2: "url(#hatch_bush)",
        3: "url(#hatch_collar)",
    }
    for idx in (0, 1, 2, 3):
        for loop in sec_loops[idx]:
            pts = [tf_sec(y, z) for y, z in loop]
            db.dwg.add(db.dwg.polygon(pts, fill=hatch_map[idx], stroke="#0f172a", stroke_width=0.44,
                                      stroke_linejoin="round"))
    p1, p2 = tf_sec(0, -6), tf_sec(0, 80)
    db.draw_centerline(p1[0], p1[1], p2[0], p2[1])
    p1, p2 = tf_sec(-34, 38), tf_sec(42, 38)
    db.draw_centerline(p1[0], p1[1], p2[0], p2[1])
    db.view_label(sec_cx + 3.0, sec_bot + 26.5, "SECTION A-A", "SCALE 0.85:1  (AT X = 0)")

    # --- 4. ISOMETRIC VIEW (upper-right auxiliary pictorial!) ---
    box_w, box_h = 104.0, 102.0
    iso_scale = min(box_w / (ix1 - ix0), box_h / (iy1 - iy0))
    iso_cx_m = (ix0 + ix1) / 2.0
    iso_cy_m = (iy0 + iy1) / 2.0
    iso_cx_s, iso_cy_s = 340.0, 96.0

    iso_ax2 = gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(*iso_dir), gp_Dir(*iso_x))
    iso_proj = HLRAlgo_Projector(iso_ax2)

    def tf_iso(u, v):
        return (iso_cx_s + (u - iso_cx_m) * iso_scale, iso_cy_s - (v - iso_cy_m) * iso_scale)

    def tf_iso_3d(x, y, z):
        p2 = iso_proj.Project(gp_Pnt(x, y, z))
        if hasattr(p2, "X"):
            return tf_iso(p2.X(), p2.Y())
        return tf_iso(p2[0], p2[1])

    db.draw_polylines(iso_vis, tf_iso, stroke="#0f172a", stroke_width=0.34, layer="VISIBLE")
    db.view_label(iso_cx_s, 156.0, "ISOMETRIC VIEW", "NOT TO SCALE (REF ONLY)")

    # ============================================================
    # DIMENSIONS, DATUMS, GD&T, SURFACE FINISH & BALLOONS
    # ============================================================
    # Front View dimensions
    f_l, f_b = tf_front(-65, 0)
    f_r, _ = tf_front(65, 0)
    db.dim_h(f_l, f_r, f_b, f_b, f_b + 16.5, "130.0")
    # Bolt spacing 50 (placed right above bearing cap, clear of A cutting plane arrow!)
    b_l, b_t = tf_front(-25, 68)
    b_r, _ = tf_front(25, 68)
    db.dim_h(b_l, b_r, b_t, b_t, tf_front(0, 74)[1] - 7.5, "50.0")
    # Bore center height 38.0 from Datum A
    h_x, h_b = tf_front(-65, 0)
    _, h_c = tf_front(-65, 38)
    db.dim_v(h_c, h_b, h_x, h_x, h_x - 11.5, "38.0")
    # Overall height 74.0 from Datum A
    _, h_top = tf_front(-34, 74)
    db.dim_v(h_top, h_b, tf_front(-34, 74)[0], h_x, h_x - 22.0, "74.0")

    # Bore diameter leader on Front View (Ø28 H7) + GD&T + clean Surface Finish
    bore_pt = tf_front(14 * math.cos(math.radians(38)), 38 + 14 * math.sin(math.radians(38)))
    note_x = front_cx + 34.0
    note_y = tf_front(0, 68)[1]
    db.leader_note(bore_pt[0], bore_pt[1], note_x, note_y,
                   ["Ø28.00 H7 THRU", "BORE (BUSHING)"])
    # Surface finish Ra 1.6 cleanly to the right of bore note (no overlap!)
    db.surface_finish(note_x + 36.5, note_y + 1.0, "1.6")
    # GD&T Feature Control Frame cleanly between Front View & Section A-A
    db.gdt_fcf(note_x + 4.5, note_y + 6.5, [
        ("", 6.5, "pos"),
        ("Ø0.05", 12.0, None),
        ("A", 5.5, None),
        ("B", 5.5, None),
        ("C", 5.5, None),
    ])

    # Datum A on bottom face of Front View + Flatness callout
    db.datum_symbol(front_cx - 34.0, f_b, "A", side="bottom")
    db.gdt_fcf(front_cx - 28.5, f_b + 6.5, [
        ("", 6.5, "flat"),
        ("0.05", 11.5, None),
    ])
    # Datum B on left bore axis
    db.datum_symbol(front_cx - 65.0 * SCALE, h_c, "B", side="left")

    # Top View dimensions
    t_l, t_top = tf_top(-65, 26)
    t_r, t_bot = tf_top(65, -26)
    ms_l, _ = tf_top(-49, -10)
    ms_r, _ = tf_top(49, -10)
    db.dim_h(ms_l, ms_r, t_bot, t_bot, t_bot + 9.0, "98.0")
    d_y0 = tf_top(21, -28)[1]
    d_y1 = tf_top(21, 36)[1]
    db.dim_v(d_y1, d_y0, tf_top(65, -26)[0], tf_top(21, 36)[0], tf_top(65, 0)[0] + 13.5, "64.0")
    bw_y0 = tf_top(-65, -26)[1]
    bw_y1 = tf_top(-65, 26)[1]
    db.dim_v(bw_y1, bw_y0, tf_top(-65, -26)[0], tf_top(-65, 26)[0], tf_top(-65, 0)[0] - 12.5, "52.0")

    # Mounting slot callout on Top View (placed cleanly inside border above left flank!)
    slot_pt = tf_top(-49, 4)
    db.leader_note(slot_pt[0], slot_pt[1], top_cx - 48.0, tf_top(0, 42)[1],
                   ["2× Ø10.5 SLOTS", "FOR M10 MOUNTING"], align="end")
    # Cap bolt callout on Top View (placed cleanly above right flank, never crossing part!)
    bolt_pt = tf_top(25, 4)
    db.leader_note(bolt_pt[0], bolt_pt[1], top_cx + 42.0, tf_top(0, 42)[1],
                   ["2× M8 × 24 SHCS", "TORQUE 24 N·m"])

    # Section A-A collar & bushing dims (completely clear of BOM table!)
    sc_l = tf_sec(-28, 38)[0]
    sc_r = tf_sec(36, 38)[0]
    db.dim_h(sc_l, sc_r, tf_sec(-28, 57)[1], tf_sec(36, 59)[1], tf_sec(0, 74)[1] - 8.5, "64.0")
    # Datum C on outer collar face
    db.datum_symbol(tf_sec(36, 38)[0], tf_sec(0, 17)[1], "C", side="bottom")
    # Collar OD Ø42
    c_od_y0 = tf_sec(36, 17)[1]
    c_od_y1 = tf_sec(36, 59)[1]
    db.dim_v(c_od_y1, c_od_y0, tf_sec(36, 17)[0], tf_sec(36, 59)[0], tf_sec(36, 38)[0] + 10.5, "Ø42.0")
    # Bushing OD Ø38
    b_od_y0 = tf_sec(-28, 19)[1]
    b_od_y1 = tf_sec(-28, 57)[1]
    db.dim_v(b_od_y1, b_od_y0, tf_sec(-28, 19)[0], tf_sec(-28, 57)[0], tf_sec(-28, 38)[0] - 10.5, "Ø38.0")

    # Isometric View Item Balloons — calibrated directly to each visible part feature!
    # View spans approx X=[288,392], Y=[45,146] centered at (340, 96)
    db.item_balloon(iso_cx_s - 34, iso_cy_s + 14, iso_cx_s - 52, iso_cy_s + 26, 1, dot=True)  # 1: Base Housing
    db.item_balloon(iso_cx_s - 18, iso_cy_s - 20, iso_cx_s - 36, iso_cy_s - 42, 2, dot=True)  # 2: Bearing Cap
    db.item_balloon(iso_cx_s - 14, iso_cy_s + 6,  iso_cx_s - 14, iso_cy_s + 46, 3, dot=True)  # 3: Bronze Bushing (front lip)
    db.item_balloon(iso_cx_s + 29, iso_cy_s - 16, iso_cx_s + 54, iso_cy_s + 4,  4, dot=True)  # 4: Shaft Collar / Rear Housing
    db.item_balloon(iso_cx_s + 9,  iso_cy_s - 20, iso_cx_s + 38, iso_cy_s - 40, 5, dot=True)  # 5: M8 SHCS head

    db.save()
    print(f"Saved:\n  SVG: {SVG_PATH}\n  PNG: {PNG_PATH}\n  DXF: {DXF_PATH}")


if __name__ == "__main__":
    main()
