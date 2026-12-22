"""
Styled 8-tab Excel Engineering Report generator (openpyxl).
Captures every Macro, Meso, and Micro geometry detail, BOM, mating fit, datum,
GD&T control, drafting decision log (with provenance tags), and QA audit result.
"""

import os
from typing import Dict, List

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from .analyzer import AssemblyAnalysis

# Palette (clean aerospace slate & navy)
NAVY = "0F172A"
SLATE_HDR = "1E293B"
BLUE_ACCENT = "0369A1"
LIGHT_BG = "F1F5F9"
ALT_ROW = "F8FAFC"
BORDER_CLR = "CBD5E1"
GREEN_BG = "DCFCE7"
GREEN_FG = "166534"
BLUE_BG = "DBEAFE"
BLUE_FG = "1E40AF"
AMBER_BG = "FEF3C7"
AMBER_FG = "92400E"
RED_BG = "FEE2E2"
RED_FG = "991B1B"

THIN_SIDE = Side(style="thin", color=BORDER_CLR)
CELL_BORDER = Border(left=THIN_SIDE, right=THIN_SIDE, top=THIN_SIDE, bottom=THIN_SIDE)


def _style_title_banner(ws, max_col: int, title: str, subtitle: str):
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=max_col)
    c = ws.cell(row=1, column=1, value=title)
    c.font = Font(name="Calibri", size=14, bold=True, color="FFFFFF")
    c.fill = PatternFill("solid", fgColor=NAVY)
    c.alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws.row_dimensions[1].height = 28

    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=max_col)
    s = ws.cell(row=2, column=1, value=subtitle)
    s.font = Font(name="Calibri", size=9.5, italic=True, color="E2E8F0")
    s.fill = PatternFill("solid", fgColor=SLATE_HDR)
    s.alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws.row_dimensions[2].height = 18


def _style_header_row(ws, row: int, headers: List[str]):
    for col, h in enumerate(headers, 1):
        c = ws.cell(row=row, column=col, value=h)
        c.font = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor=BLUE_ACCENT)
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = CELL_BORDER
    ws.row_dimensions[row].height = 24


def _style_data_row(ws, row: int, values: List, alignments: List[str] = None, num_formats: Dict[int, str] = None):
    bg = ALT_ROW if row % 2 == 0 else "FFFFFF"
    for col, val in enumerate(values, 1):
        c = ws.cell(row=row, column=col, value=val)
        c.font = Font(name="Calibri", size=9.5, color="0F172A")
        c.fill = PatternFill("solid", fgColor=bg)
        al = alignments[col - 1] if alignments and col - 1 < len(alignments) else "left"
        c.alignment = Alignment(horizontal=al, vertical="center", wrap_text=True)
        c.border = CELL_BORDER
        if num_formats and col in num_formats:
            c.number_format = num_formats[col]
    ws.row_dimensions[row].height = 19


def _apply_badge(cell, value: str):
    v = str(value).upper()
    if v in ("EXTRACTED_BREP", "PASS", "OK"):
        cell.fill = PatternFill("solid", fgColor=GREEN_BG)
        cell.font = Font(name="Calibri", size=9, bold=True, color=GREEN_FG)
    elif v in ("DERIVED_RULE", "INFO", "CUSTOM"):
        cell.fill = PatternFill("solid", fgColor=BLUE_BG)
        cell.font = Font(name="Calibri", size=9, bold=True, color=BLUE_FG)
    elif v in ("PROPOSED_ASSUMED", "WARN", "COTS", "HARDWARE"):
        cell.fill = PatternFill("solid", fgColor=AMBER_BG)
        cell.font = Font(name="Calibri", size=9, bold=True, color=AMBER_FG)
    elif v in ("FAIL", "ERROR"):
        cell.fill = PatternFill("solid", fgColor=RED_BG)
        cell.font = Font(name="Calibri", size=9, bold=True, color=RED_FG)
    cell.alignment = Alignment(horizontal="center", vertical="center")


def _autofit_columns(ws, min_w: int = 10, max_w: int = 44):
    for col_idx in range(1, ws.max_column + 1):
        col_letter = get_column_letter(col_idx)
        best = min_w
        for row_idx in range(3, ws.max_row + 1):
            val = ws.cell(row=row_idx, column=col_idx).value
            if val is None or str(val).startswith("="):
                continue
            longest = max((len(line) for line in str(val).splitlines()), default=0)
            best = max(best, min(longest + 3, max_w))
        ws.column_dimensions[col_letter].width = best


def write_excel_report(analysis: AssemblyAnalysis, draft_info: Dict, out_path: str) -> str:
    wb = Workbook()

    # ==================================================================
    # TAB 1: 01_Executive_Summary
    # ==================================================================
    ws = wb.active
    ws.title = "01_Executive_Summary"
    ws.views.sheetView[0].showGridLines = False
    _style_title_banner(
        ws, 6,
        f"CAD-TO-SHEET ENGINEERING REPORT — {analysis.assembly_id}: {analysis.assembly_title}",
        f"Source STEP: {os.path.basename(analysis.step_path)}  |  Standard: {'ASME Y14.5-2018 / Third-Angle' if analysis.standard == 'ASME' else 'ISO 128 / First-Angle'}  |  Generated: 2026-12-22",
    )

    ws.cell(row=4, column=1, value="MACRO ASSEMBLY METADATA").font = Font(size=10.5, bold=True, color=BLUE_ACCENT)
    meta_rows = [
        ("Assembly ID", analysis.assembly_id, "Total Solids (B-Rep)", analysis.total_solids, "Overall Length X (mm)", analysis.overall_dims[0]),
        ("Assembly Title", analysis.assembly_title, "Unique BOM Items", analysis.unique_parts, "Overall Width Y (mm)", analysis.overall_dims[1]),
        ("Raw STEP Name", analysis.raw_assembly_name, "Custom Parts (Drafted)", analysis.custom_parts_count, "Overall Height Z (mm)", analysis.overall_dims[2]),
        ("Projection Standard", f"{analysis.standard} ({'Third-Angle' if analysis.standard == 'ASME' else 'First-Angle'})", "COTS Hardware (BOM Only)", analysis.cots_parts_count, "Total Volume (mm³)", analysis.total_volume_mm3),
        ("Assembly Sheet Scale", analysis.assembly_scale, "Total Drawing Sheets", analysis.total_sheets, "Est. Total Mass (kg)", analysis.total_est_mass_kg),
        ("Sheet Format", "ISO A3 (420 × 297 mm)", "Detected Mating Fits", len(analysis.mating_fits), "Logged Decisions", len(analysis.decisions)),
    ]
    for i, r in enumerate(meta_rows, 5):
        for col_offset in (0, 2, 4):
            lbl = ws.cell(row=i, column=col_offset + 1, value=r[col_offset])
            lbl.font = Font(size=9.5, bold=True, color="334155")
            lbl.fill = PatternFill("solid", fgColor=LIGHT_BG)
            lbl.border = CELL_BORDER
            val = ws.cell(row=i, column=col_offset + 2, value=r[col_offset + 1])
            val.font = Font(size=9.5, bold=True, color=NAVY)
            val.fill = PatternFill("solid", fgColor="FFFFFF")
            val.alignment = Alignment(horizontal="center", vertical="center")
            val.border = CELL_BORDER
        ws.row_dimensions[i].height = 20

    # Drawing Package Sheet Manifest
    r0 = 13
    ws.cell(row=r0 - 1, column=1, value="DRAWING PACKAGE SHEET MANIFEST").font = Font(size=10.5, bold=True, color=BLUE_ACCENT)
    _style_header_row(ws, r0, ["Sheet #", "Drawing / Part No.", "Title", "Sheet Type", "Scale", "DXF / PNG Output"])
    for idx, sh in enumerate(draft_info["sheets"], r0 + 1):
        _style_data_row(
            ws, idx,
            [f"{sh['sheet']} of {analysis.total_sheets}", sh["dwg_no"], sh["title"], sh["type"], sh["scale"],
             os.path.basename(sh["png"])],
            ["center", "center", "left", "center", "center", "left"],
        )

    # Provenance Legend
    lr = r0 + len(draft_info["sheets"]) + 2
    ws.cell(row=lr, column=1, value="DATA PROVENANCE LEGEND").font = Font(size=10.5, bold=True, color=BLUE_ACCENT)
    for off, (tag, desc) in enumerate([
        ("EXTRACTED_BREP", "Measured directly from OpenCASCADE 3D ISO-10303-21 STEP B-Rep geometry."),
        ("DERIVED_RULE", "Computed deterministically from ASME Y14.5 / NASA GSFC / ISO drafting rules."),
        ("PROPOSED_ASSUMED", "Nominal aerospace material/finish/tolerance proposed where STEP lacks metadata."),
    ], lr + 1):
        tc = ws.cell(row=off, column=1, value=tag)
        _apply_badge(tc, tag)
        tc.border = CELL_BORDER
        ws.merge_cells(start_row=off, start_column=2, end_row=off, end_column=6)
        dc = ws.cell(row=off, column=2, value=desc)
        dc.font = Font(size=9.5, color="1E293B")
        dc.border = CELL_BORDER
        ws.row_dimensions[off].height = 19

    ws.freeze_panes = "A3"
    _autofit_columns(ws, 14, 46)

    # ==================================================================
    # TAB 2: 02_Drawing_Package_BOM
    # ==================================================================
    ws2 = wb.create_sheet("02_Drawing_Package_BOM")
    _style_title_banner(ws2, 12, f"BILL OF MATERIALS & DRAWING TREE — {analysis.assembly_id}",
                        "Custom parts receive separate manufacturing detail sheets; COTS hardware is BOM-only.")
    headers2 = ["Item", "Part Number", "Description", "Qty", "Make / Buy", "Sheet Ref", "Scale",
                "Unit Vol (mm³)", "Unit Mass (kg)", "Total Mass (kg)", "Material Spec (Nominal)", "Provenance"]
    _style_header_row(ws2, 4, headers2)
    for i, p in enumerate(analysis.parts, 5):
        _style_data_row(
            ws2, i,
            [p.item_no, p.part_number, p.description, p.qty,
             "COTS" if p.is_cots else "CUSTOM",
             f"SH {p.sheet_number}" if p.sheet_number else "BOM ONLY",
             p.sheet_scale, p.volume_mm3, p.est_mass_kg,
             f"=D{i}*I{i}", p.material_spec, "PROPOSED_ASSUMED"],
            ["center", "center", "left", "center", "center", "center", "center", "right", "right", "right", "left", "center"],
            {8: "#,##0.0", 9: "0.0000", 10: "0.0000"},
        )
        _apply_badge(ws2.cell(row=i, column=5), "COTS" if p.is_cots else "CUSTOM")
        _apply_badge(ws2.cell(row=i, column=12), "PROPOSED_ASSUMED")

    tot_r = 5 + len(analysis.parts)
    ws2.cell(row=tot_r, column=3, value="TOTAL").font = Font(bold=True, color=NAVY)
    ws2.cell(row=tot_r, column=4, value=f"=SUM(D5:D{tot_r-1})").font = Font(bold=True, color=NAVY)
    ws2.cell(row=tot_r, column=4).alignment = Alignment(horizontal="center")
    ws2.cell(row=tot_r, column=10, value=f"=SUM(J5:J{tot_r-1})").font = Font(bold=True, color=NAVY)
    ws2.cell(row=tot_r, column=10).number_format = "0.0000"
    ws2.cell(row=tot_r, column=10).alignment = Alignment(horizontal="right")
    for col in range(1, 13):
        ws2.cell(row=tot_r, column=col).fill = PatternFill("solid", fgColor=LIGHT_BG)
        ws2.cell(row=tot_r, column=col).border = CELL_BORDER
    ws2.freeze_panes = "A5"
    _autofit_columns(ws2)

    # ==================================================================
    # TAB 3: 03_Part_Geometry_Macro
    # ==================================================================
    ws3 = wb.create_sheet("03_Part_Geometry_Macro")
    _style_title_banner(ws3, 15, f"PART GEOMETRY & CLASSIFICATION (MESO/MACRO) — {analysis.assembly_id}",
                        "Exact OpenCASCADE B-Rep bounding boxes, volumes, areas, topology counts, and view strategies.")
    _style_header_row(ws3, 4, [
        "Item", "Part Number", "Class", "Primary Axis", "L_x (mm)", "W_y (mm)", "H_z (mm)",
        "BBox [Xmin..Zmax]", "Volume (mm³)", "Surface Area (mm²)", "COM (X,Y,Z)",
        "Faces (Cyl/Pln/Oth)", "Edges", "View Strategy", "Sheet Scale",
    ])
    for i, p in enumerate(analysis.parts, 5):
        bb = p.bbox
        _style_data_row(
            ws3, i,
            [p.item_no, p.part_number, p.part_class, p.primary_axis,
             p.dims[0], p.dims[1], p.dims[2],
             f"[{bb[0]:.1f}..{bb[3]:.1f}, {bb[1]:.1f}..{bb[4]:.1f}, {bb[2]:.1f}..{bb[5]:.1f}]",
             p.volume_mm3, p.surface_area_mm2,
             f"({p.com[0]:.1f}, {p.com[1]:.1f}, {p.com[2]:.1f})",
             f"{p.num_faces} ({p.cyl_faces}/{p.plane_faces}/{p.other_faces})",
             p.num_edges, p.view_strategy, p.sheet_scale],
            ["center", "center", "center", "center", "right", "right", "right",
             "center", "right", "right", "center", "center", "center", "left", "center"],
            {5: "0.00", 6: "0.00", 7: "0.00", 9: "#,##0.0", 10: "#,##0.0"},
        )
    ws3.freeze_panes = "A5"
    _autofit_columns(ws3)

    # ==================================================================
    # TAB 4: 04_Features_Micro
    # ==================================================================
    ws4 = wb.create_sheet("04_Features_Micro")
    _style_title_banner(ws4, 11, f"MICRO FEATURES INVENTORY (CYLINDERS & PLANES) — {analysis.assembly_id}",
                        "Every deduplicated cylindrical bore/hole/OD and datum-candidate planar surface extracted from B-Rep.")
    _style_header_row(ws4, 4, [
        "Feature ID", "Part Number", "Geometry", "Class", "Ø / Coord (mm)", "Axis / Normal",
        "Location (X,Y,Z)", "Axial Len / Area", "Int / Ext", "Suggested Callout", "Ra (µm)",
    ])
    row = 5
    for p in analysis.parts:
        for cf in p.cylinders:
            _style_data_row(
                ws4, row,
                [cf.feature_id, p.part_number, "CYLINDER", cf.feature_class, cf.diameter,
                 cf.axis_label, f"({cf.location[0]:.1f}, {cf.location[1]:.1f}, {cf.location[2]:.1f})",
                 f"{cf.axial_length:.2f} mm", "INTERNAL" if cf.is_internal else "EXTERNAL",
                 cf.suggested_callout, cf.suggested_ra],
                ["center", "center", "center", "center", "right", "center", "center", "right", "center", "left", "center"],
                {5: "0.00", 11: "0.0"},
            )
            row += 1
        for pf in [pl for pl in p.planes if pl.is_datum_candidate][:8]:
            _style_data_row(
                ws4, row,
                [pf.feature_id, p.part_number, "PLANE", "DATUM_CAND", pf.coord,
                 pf.normal_label, f"{pf.normal_label}={pf.coord:.2f}",
                 f"{pf.area:,.1f} mm²", "EXTREME", "Candidate physical datum surface", p.default_ra],
                ["center", "center", "center", "center", "right", "center", "center", "right", "center", "left", "center"],
                {5: "0.00", 11: "0.0"},
            )
            row += 1
    ws4.freeze_panes = "A5"
    _autofit_columns(ws4)

    # ==================================================================
    # TAB 5: 05_Mating_Fits_Analysis
    # ==================================================================
    ws5 = wb.create_sheet("05_Mating_Fits_Analysis")
    _style_title_banner(ws5, 10, f"MATING FITS & COAXIAL INTERFACES — {analysis.assembly_id}",
                        "Automatically detected coaxial cylindrical pairs between mating assembly solids.")
    _style_header_row(ws5, 4, [
        "Fit ID", "Part A", "Part B", "Axis", "Center (X,Y,Z)",
        "Ø A (mm)", "Ø B (mm)", "Nom. Clearance (mm)", "Fit Type / ISO Rec", "Engineering Rationale",
    ])
    if analysis.mating_fits:
        for i, mf in enumerate(analysis.mating_fits, 5):
            _style_data_row(
                ws5, i,
                [mf.fit_id, mf.part_a, mf.part_b, mf.axis_label,
                 f"({mf.axis_center[0]:.1f}, {mf.axis_center[1]:.1f}, {mf.axis_center[2]:.1f})",
                 mf.dia_a, mf.dia_b, mf.nominal_clearance,
                 f"{mf.fit_type} / {mf.recommended_iso_fit}", mf.rationale],
                ["center", "center", "center", "center", "center", "right", "right", "right", "center", "left"],
                {6: "0.00", 7: "0.00", 8: "0.000"},
            )
    else:
        _style_data_row(ws5, 5, ["—", "—", "—", "—", "—", "—", "—", "—", "NONE DETECTED",
                                 "No coaxial overlapping cylindrical pairs found within tolerance."])
    ws5.freeze_panes = "A5"
    _autofit_columns(ws5)

    # ==================================================================
    # TAB 6: 06_GDnT_and_Datums
    # ==================================================================
    ws6 = wb.create_sheet("06_GDnT_and_Datums")
    _style_title_banner(ws6, 7, f"DATUMS & GD&T CONTROL SCHEME — {analysis.assembly_id}",
                        "Explicit datum reference frames (no implied datums per NASA GSFC App A(c) / ASME Y14.5-2018).")
    _style_header_row(ws6, 4, ["Part Number", "Sheet #", "Type", "Datum / Control", "Tolerance / Precedence", "DRF / Feature", "Rationale / Standard"])
    r6 = 5
    for p in analysis.parts:
        if p.is_cots:
            continue
        for d in p.datums:
            _style_data_row(ws6, r6, [p.part_number, p.sheet_number, "DATUM", f"Datum {d['datum']}",
                                      d["precedence"], d["feature"], d["basis"]],
                            ["center", "center", "center", "center", "center", "left", "left"])
            r6 += 1
        for g in p.gdt_controls:
            _style_data_row(ws6, r6, [p.part_number, p.sheet_number, "GD&T FCF", g["control"],
                                      g["tol"], f"{g['drf']}  ({g['target']})", g["basis"]],
                            ["center", "center", "center", "center", "center", "left", "left"])
            r6 += 1
    ws6.freeze_panes = "A5"
    _autofit_columns(ws6)

    # ==================================================================
    # TAB 7: 07_Drafting_Decisions_Log
    # ==================================================================
    ws7 = wb.create_sheet("07_Drafting_Decisions_Log")
    _style_title_banner(ws7, 8, f"MICRO-TO-MACRO DRAFTING DECISIONS AUDIT LOG — {analysis.assembly_id}",
                        "Complete traceable engineering rationale for every CAD analysis, view, scale, datum, fit, and spec decision.")
    _style_header_row(ws7, 4, ["Decision ID", "Level", "Scope / Part", "Category", "Decision Taken", "Input Evidence", "Standard Basis", "Provenance"])
    for i, d in enumerate(analysis.decisions, 5):
        _style_data_row(ws7, i, [d.decision_id, d.level, d.scope, d.category, d.decision, d.evidence, d.standard_basis, d.provenance],
                        ["center", "center", "center", "center", "left", "left", "left", "center"])
        _apply_badge(ws7.cell(row=i, column=8), d.provenance)
    ws7.freeze_panes = "A5"
    _autofit_columns(ws7, 12, 48)

    # ==================================================================
    # TAB 8: 08_Sheet_QA_Audit
    # ==================================================================
    ws8 = wb.create_sheet("08_Sheet_QA_Audit")
    _style_title_banner(ws8, 5, f"AUTOMATED DRAWING PACKAGE QA AUDIT — {analysis.assembly_id}",
                        "Rule-based verification of package completeness, standards compliance, and generated files.")
    _style_header_row(ws8, 4, ["Check ID", "Category", "Check Description", "Status", "Details"])
    for i, chk in enumerate(analysis.qa_checks, 5):
        _style_data_row(ws8, i, [chk["id"], chk["category"], chk["description"], chk["status"], chk["details"]],
                        ["center", "center", "left", "center", "left"])
        _apply_badge(ws8.cell(row=i, column=4), chk["status"])
    ws8.freeze_panes = "A5"
    _autofit_columns(ws8, 12, 52)

    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    wb.save(out_path)
    return out_path
