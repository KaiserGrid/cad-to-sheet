# cad-to-sheet

End-to-end automated **multi-sheet manufacturing engineering drawing package** and **Excel micro-to-macro engineering report** pipeline for **any ISO-10303-21 `.step` CAD assembly**, built with **OpenCASCADE (`cadquery-ocp`)**.

## What It Generates for Any `.step` Assembly

1. **Complete Multi-Sheet A3 Drawing Package** (`SVG`, 300-DPI `PNG`, layered `DXF R2010`, and combined multi-page `PDF`):
   - **Sheet 1 of N:** Top-level Assembly Drawing (`FRONT`, `TOP`, `SECTION A-A`, `ISOMETRIC` w/ auto-placed item balloons `1..K`, cross-referenced BOM, mating fit callout, General Notes, Revision & Title blocks, Zoning).
   - **Sheets 2..N:** One separate detail drawing per **unique custom-manufactured component** — auto-classified as `AXISYMMETRIC` (End View + Full Axial Section) or `PRISMATIC` (Front + Top + Section A-A), with auto-scaled OpenCASCADE HLR projections, envelope dimensions, Datums `A | B | C`, GD&T feature control frames, surface roughness `Ra`, Isometric reference, and an embedded **B-Rep Cylindrical Feature Table**.
   - **COTS bought-out hardware** (bolts, screws, nuts, washers, `NAS*`/`MS*`/`AN*`) is listed in the Assembly BOM **only**.
2. **8-Tab Styled Excel Engineering Report** (`<ASM-ID>_ENGINEERING_REPORT.xlsx`):
   - `01_Executive_Summary` — Macro metadata, sheet manifest, provenance legend
   - `02_Drawing_Package_BOM` — Complete BOM & Drawing Tree with `SUM` formulas & Make/Buy badges
   - `03_Part_Geometry_Macro` — BBox, dimensions, volume, surface area, COM, face/edge counts, view strategies
   - `04_Features_Micro` — Every extracted cylinder (`Ø`, axis, span, int/ext, callout, `Ra`) & datum-candidate plane
   - `05_Mating_Fits_Analysis` — Auto-detected coaxial mating pairs, nominal clearance, ISO fit recommendation
   - `06_GDnT_and_Datums` — Explicit Datum Reference Frames & GD&T controls per sheet
   - `07_Drafting_Decisions_Log` — Complete `MACRO` / `MESO` / `MICRO` decision audit log with provenance (`EXTRACTED_BREP`, `DERIVED_RULE`, `PROPOSED_ASSUMED`)
   - `08_Sheet_QA_Audit` — Automated verification checks across every sheet & output file
3. **Machine-Readable Summary** (`<ASM-ID>_summary.json`)

---

## CLI Usage

```bash
pip install -r requirements.txt

# Single STEP assembly
python3 -m cad_to_sheet step/ASM-001_pillow_block.step -o output --standard ASME

# Batch folder of STEP assemblies (ISO First-Angle or ASME Third-Angle)
python3 -m cad_to_sheet step/ -o output --standard ASME
```

## Python API

```python
from cad_to_sheet import run_pipeline

summary = run_pipeline("step/ASM-002_rigid_coupling.step", "output", standard="ASME")
print(summary["pdf_path"], summary["excel_path"], summary["qa_status"])
```

---

## Project Structure

```text
.
├── cad_to_sheet/                  # End-to-end pipeline package
│   ├── __init__.py                # Exports run_pipeline()
│   ├── __main__.py                # CLI entrypoint
│   ├── analyzer.py                # OpenCASCADE B-Rep macro/meso/micro analyzer
│   ├── drafter.py                 # Generic multi-sheet A3 SVG/PNG/DXF/PDF engine
│   ├── excel_report.py            # Styled 8-tab openpyxl Excel report generator
│   └── pipeline.py                # Orchestrator + automated QA audit
├── skills/cad-to-sheet/SKILL.md   # Reusable Antigravity drafting skill
├── draft_asm001_package.py        # Approved bespoke 5-sheet ASM-001 reference package
├── draft_asm001.py                # Initial single-sheet prototype
├── step/                          # Sample STEP assemblies (ASM-001..ASM-003)
├── drafts/                        # Approved ASM-001 reference package outputs
├── output/                        # Generated end-to-end pipeline outputs + Excel reports
├── requirements.txt
└── README.md
```

### Data Source
Sample `.step` assemblies from [`Rokala/as9100d-asme-y145-vlm-dataset`](https://huggingface.co/datasets/Rokala/as9100d-asme-y145-vlm-dataset) (MIT License).
