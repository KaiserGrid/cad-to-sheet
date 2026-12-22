<div align="center">

# 📐 `cad-to-sheet`

**Turn any 3D ISO-10303-21 `.step` B-Rep CAD assembly into a complete, manufacturing-ready multi-sheet engineering drawing package — plus an 8-tab Excel micro-to-macro engineering report.**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![OpenCASCADE OCP](https://img.shields.io/badge/CAD%20Kernel-OpenCASCADE%20(OCP)-0369A1)](https://github.com/CadQuery/OCP)
[![Standards: ASME Y14.5 | ISO 128](https://img.shields.io/badge/Standards-ASME%20Y14.5--2018%20%7C%20ISO%20128-0F172A)](#standards-matrix)
[![Outputs: SVG | PNG | DXF | PDF | XLSX](https://img.shields.io/badge/Outputs-SVG%20%7C%20PNG%20%7C%20DXF%20%7C%20PDF%20%7C%20XLSX-166534)](#what-it-generates)

**Authors:** **Rokala Krishna** & **Gemini Helium**

</div>

---

## ✨ Why `cad-to-sheet`?

An assembly drawing alone cannot be manufactured. Real engineering packages require:
1. A **top-level assembly sheet** showing how parts fit together, item balloons, a cross-referenced BOM, mating fits, and torque/assembly notes.
2. **One separate detail drawing for every custom-manufactured component** — with orthographic views, axial/plane sections, enlarged detail views, explicit datums, GD&T feature control frames, surface roughness (`Ra`), and tolerances (while standard **COTS** fasteners stay in the BOM only).
3. A **traceable engineering decision & inspection workbook** capturing every macro, meso, and micro detail — clearly separating exact CAD facts from derived rules and proposed nominal specs.

`cad-to-sheet` automates all three directly from `.step` B-Rep solid geometry using **OpenCASCADE** exact Hidden Line Removal (`HLRBRep_Algo`) and plane intersection (`BRepAlgoAPI_Section`) — zero screenshots, zero approximations, zero part-specific hardcoding.

---

## 🧭 Pipeline Architecture

```mermaid
flowchart LR
    A["Input .step / .stp<br/>Single File or Batch Dir"] --> B["analyzer.py<br/>OpenCASCADE B-Rep<br/>Macro / Meso / Micro"]
    B --> C["drafter.py<br/>HLR + Section Cuts<br/>Multi-Sheet A3 Engine"]
    B --> D["excel_report.py<br/>8-Tab Styled Workbook<br/>(openpyxl)"]
    C --> E["SVG · 300-DPI PNG<br/>Layered DXF R2010<br/>Combined PDF"]
    C --> F["pipeline.py<br/>Automated QA Audit<br/>& summary.json"]
    D --> F
```

---

## 🖼️ Showcase — Verified Outputs

| Assembly (`ASM-001` — Approved 5-Sheet Reference) | Auto-Drafted `ASM-002` — Rigid Shaft Coupling |
| :---: | :---: |
| ![ASM-001 Pillow Block Assembly](drafts/ASM-001_package/Sheet1_ASM-001_Assembly.png) | ![ASM-002 Rigid Shaft Coupling](output/ASM-002_package/Sheet01_ASM-002_Assembly.png) |

| Detail View `ASM-001` — Base Housing w/ Detail B (2:1) | Auto-Drafted `ASM-002` — Drive Flange (`1002-RFC-01`) |
| :---: | :---: |
| ![ASM-001 Base Housing Detail](drafts/ASM-001_package/Sheet2_1001-PBH-01_Base_Housing.png) | ![ASM-002 Drive Flange Detail](output/ASM-002_package/Sheet02_1002-RFC-01.png) |

| Assembly | Solids | Custom / COTS | Sheets | Combined PDF | 8-Tab Excel Report |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **`ASM-001`** Pillow Block | 6 | 4 / 1 | 5 | [PDF](output/ASM-001_package/ASM-001_COMPLETE_DRAWING_PACKAGE.pdf) | [XLSX](output/ASM-001_package/ASM-001_ENGINEERING_REPORT.xlsx) |
| **`ASM-002`** Rigid Coupling | 7 | 3 / 1 | 4 | [PDF](output/ASM-002_package/ASM-002_COMPLETE_DRAWING_PACKAGE.pdf) | [XLSX](output/ASM-002_package/ASM-002_ENGINEERING_REPORT.xlsx) |
| **`ASM-003`** Clevis Bracket | 4 | 3 / 1 | 4 | [PDF](output/ASM-003_package/ASM-003_COMPLETE_DRAWING_PACKAGE.pdf) | [XLSX](output/ASM-003_package/ASM-003_ENGINEERING_REPORT.xlsx) |

> Also inspect the bespoke approved 5-sheet reference package for `ASM-001` in [`drafts/ASM-001_package/`](drafts/ASM-001_package/ASM-001_COMPLETE_DRAWING_PACKAGE.pdf).

---

## 📦 What It Generates

For every input `<ASM>.step`, the pipeline creates `<out_dir>/<ASM-ID>_package/` containing:

### 1. Multi-Sheet A3 Engineering Drawing Package
- **Sheet 1 of N — Top-Level Assembly (`ASM-XXX`)**: Front, Top, exact mid-plane Section `A-A` with alternating cross-hatching per component, Isometric reference with auto-placed item balloons `1..K`, BOM cross-referencing Sheets `2..N`, mating fit note, General Notes, Revision Block, Title Block with projection symbol, and `8 × 6` zoning grid.
- **Sheets 2..N — Individual Part Detail Drawings**: Auto-classified per solid:
  - `AXISYMMETRIC` parts (bushings, collars, flanges, shafts) → **End View + Full Axial Section `A-A` + Isometric + B-Rep Feature Table**
  - `PRISMATIC` parts (housings, caps, brackets, manifolds) → **Front + Top + Section `A-A` + Isometric + B-Rep Feature Table**
- **Standard COTS Hardware** (`NAS*`, `MS*`, `AN*`, bolts, screws, nuts, washers) → Listed in the Assembly BOM **only** (never given a machining sheet).
- **Per-sheet formats:**
  - `*.svg` — Crisp vector A3 (`420 × 297 mm`)
  - `*.png` — Print-ready 300-DPI raster (`3508 × 2480 px`)
  - `*.dxf` — Layered AutoCAD `R2010` (`VISIBLE`, `HIDDEN`, `CENTER`, `DIM`)
  - `<ASM-ID>_COMPLETE_DRAWING_PACKAGE.pdf` — Combined multi-page PDF

### 2. Styled 8-Tab Excel Engineering Report (`<ASM-ID>_ENGINEERING_REPORT.xlsx`)

| Tab | Contents |
| :--- | :--- |
| `01_Executive_Summary` | Macro metadata, bounding box, mass, sheet manifest, provenance legend |
| `02_Drawing_Package_BOM` | Full BOM & drawing tree with `=SUM()` formulas and `CUSTOM`/`COTS` badges |
| `03_Part_Geometry_Macro` | Exact B-Rep BBox, volume, surface area, COM, face/edge counts, view strategy, scale |
| `04_Features_Micro` | Every deduplicated cylindrical bore/hole/OD & datum-candidate plane (`Ø`, axis, span, `Ra`) |
| `05_Mating_Fits_Analysis` | Auto-detected coaxial part pairs, nominal clearance, ISO fit recommendation (`H7/g6`, `H13`, etc.) |
| `06_GDnT_and_Datums` | Explicit Datum Reference Frames (`A \| B \| C`) & GD&T Feature Control Frames |
| `07_Drafting_Decisions_Log` | Full `MACRO` / `MESO` / `MICRO` decision audit log with evidence, standard basis & provenance |
| `08_Sheet_QA_Audit` | Automated pass/warn/info checks across completeness, COTS rules, datums, DXF & PDF outputs |

#### Provenance Taxonomy
Every value and decision is explicitly tagged so engineers know what is CAD fact vs. heuristic suggestion:
- 🟢 **`EXTRACTED_BREP`** — Measured directly from OpenCASCADE 3D ISO-10303-21 STEP topology.
- 🔵 **`DERIVED_RULE`** — Computed deterministically from ASME Y14.5 / NASA GSFC / ISO drafting rules.
- 🟡 **`PROPOSED_ASSUMED`** — Nominal aerospace material/finish/tolerance proposed where the `.step` lacks metadata.

### 3. Machine-Readable Summary (`<ASM-ID>_summary.json`)
JSON payload with counts, paths, mating fits, decision count, and overall `qa_status`.

---

## ⚙️ Standards Matrix

| Rule | `--standard ASME` *(Default)* | `--standard ISO` |
| :--- | :--- | :--- |
| **Projection Angle** | Third-angle (ASME Y14.5-2018 / Y14.3 / NASA GSFC X-673-64-1F) | First-angle (ISO 128 / BIS SP-46) |
| **Zoning Grid** | Horizontal `1..8` right-to-left, Vertical `A..F` bottom-to-top | Horizontal `1..8` left-to-right, Vertical `A..F` top-to-bottom |
| **Dimension Text** | Unidirectional (horizontal) | Unidirectional (horizontal) |
| **Extension Lines** | Visible gap (`1.2 mm`) from part outline | Visible gap (`1.2 mm`) from part outline |
| **Section Letters** | Hyphenated (`A-A`), skips `I`, `O`, `Q`, `X` | Standard alphabetical |
| **Fasteners in Section** | Never cross-hatched longitudinally | Never cross-hatched longitudinally |

---

## 🚀 Installation & Quickstart

### Prerequisites
- Python **3.10+**
- `libcairo` system library (required by `cairosvg` on Linux/macOS)

```bash
# Clone the repository
git clone https://github.com/KaiserGrid/cad-to-sheet.git
cd cad-to-sheet

# Create and activate a virtual environment (recommended)
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate

# Install Python dependencies
pip install -r requirements.txt
```

### CLI Usage

```bash
# Draft a single STEP assembly (ASME Third-Angle, default)
python3 -m cad_to_sheet step/ASM-001_pillow_block.step -o output --standard ASME

# Draft using ISO First-Angle projection
python3 -m cad_to_sheet step/ASM-002_rigid_coupling.step -o output_iso --standard ISO

# Batch-process an entire folder of .step / .stp assemblies
python3 -m cad_to_sheet step/ -o output --standard ASME
```

### Python API

```python
from cad_to_sheet import run_pipeline

summary = run_pipeline(
    step_path="step/ASM-002_rigid_coupling.step",
    out_dir="output",
    standard="ASME",  # or "ISO"
)

print("QA Status:", summary["qa_status"])
print("PDF Package:", summary["pdf_path"])
print("Excel Report:", summary["excel_path"])
```

---

## 📁 Repository Structure

```text
cad-to-sheet/
├── cad_to_sheet/                  # Core end-to-end Python package
│   ├── __init__.py                # Public API export (run_pipeline, __version__)
│   ├── __main__.py                # CLI entrypoint (single file or batch directory)
│   ├── analyzer.py                # OpenCASCADE B-Rep macro/meso/micro analyzer
│   ├── drafter.py                 # Multi-sheet A3 SVG/PNG/DXF/PDF drafting engine
│   ├── excel_report.py            # Styled 8-tab openpyxl Excel report generator
│   └── pipeline.py                # Orchestrator, automated QA audit, summary JSON
├── skills/
│   └── cad-to-sheet/SKILL.md      # Reusable AI agent skill capturing drafting rules & pipeline
├── step/                          # Sample ISO-10303-21 STEP assemblies (ASM-001..ASM-003)
├── drafts/                        # Approved ASM-001 bespoke 5-sheet reference & v1 prototype
├── output/                        # Verified end-to-end outputs (ASM-001..ASM-003 + XLSX)
├── draft_asm001_package.py        # Bespoke 5-sheet ASM-001 reference generator (w/ Detail B 2:1)
├── draft_asm001.py                # Initial single-sheet assembly prototype
├── DATASET_README.md              # Source dataset card documentation
├── requirements.txt               # Python package dependencies
├── LICENSE                        # MIT License
└── README.md
```

---

## 🛠️ Development Guide

### Module Responsibilities
- **`cad_to_sheet/analyzer.py`** — STEP ingestion, assembly-header `PRODUCT` filtering, solid grouping, COTS classification, B-Rep plane/cylinder extraction, coaxial mating-fit detection, material heuristics, datum/GD&T assignment, and `DecisionRecord` logging.
- **`cad_to_sheet/drafter.py`** — Exact `HLRBRep_Algo` projections, `BRepAlgoAPI_Section` hatching loops, auto-scaling, title/revision/BOM/feature-table rendering, DXF layer export, and combined PDF generation.
- **`cad_to_sheet/excel_report.py`** — Formatting, styling, Excel formulas, provenance badges, column auto-fit, and freeze panes for all 8 tabs.
- **`cad_to_sheet/pipeline.py`** — Coordinates analysis → drafting → QA audit → Excel export → JSON summary.

### Known OpenCASCADE (`OCP 7.9+`) Notes
- Always use `BRepBndLib.AddOptimal_s(shape, b)` with `b.CornerMin()` / `b.CornerMax()` instead of `b.Get()` (which raises `TypeError: Unregistered type : Bnd_Box::Limits` in OCP 7.9+).
- Use `TopoDS.Solid(...)`, `TopoDS.Face(...)`, `TopoDS.Edge(...)` without `_s` suffixes.
- `HLRAlgo_Projector.Project(gp_Pnt)` can return either a `(u, v)` tuple or `gp_Pnt2d`; use `_safe_proj(...)`.

### Running Verification Checks
```bash
# Run pipeline on all sample assemblies
python3 -m cad_to_sheet step/ -o /tmp/cad_test --standard ASME

# Confirm QA status across generated summaries
python3 -c "
import json
data = json.load(open('/tmp/cad_test/batch_summary.json'))
for item in data:
    print(item['assembly_id'], item['total_sheets'], item['qa_status'])
    assert item['qa_status'] == 'PASS'
"
```

---

## 🤝 Contributing

Contributions are warmly welcome! To contribute:

1. **Fork** the repository and create a feature branch:
   ```bash
   git checkout -b feat/my-improvement
   ```
2. **Follow the core engineering principles:**
   - Every custom-manufactured part gets its own detail sheet; keep COTS hardware BOM-only.
   - Never fabricate B-Rep facts — tag heuristics as `PROPOSED_ASSUMED` and deterministic rules as `DERIVED_RULE`.
   - Avoid excluded section letters (`I`, `O`, `Q`, `X`).
   - Visually inspect generated PNG sheets for zero overlaps before submitting a PR.
3. **Verify** your changes on `step/ASM-001_pillow_block.step`, `step/ASM-002_rigid_coupling.step`, and `step/ASM-003_clevis_bracket.step`.
4. **Open a Pull Request** describing the change, affected standard rules, and before/after sheet previews.

### Roadmap Ideas
- Automatic **2:1 Detail View** generation for tight slot/chamfer/thread clusters in `drafter.py`
- True-position **Hole Table** generation (`X`, `Y`, `Ø`, depth) on prismatic parts
- ANSI `B / C / D` sheet size selector in CLI (`--sheet A3|B|C|D`)
- Native STEP AP242 **PMI** extraction (material, tolerances, GD&T) when present in input files
- Full batch runner & web UI upload wrapper

---

## 🙏 Acknowledgments & Data Source
- Sample 3D `.step` assemblies sourced from [`Rokala/as9100d-asme-y145-vlm-dataset`](https://huggingface.co/datasets/Rokala/as9100d-asme-y145-vlm-dataset) (MIT License).
- Drafting rules synthesized from *Machine Drawing* (K. L. Narayana et al., BIS SP-46), *NASA GSFC Engineering Drawing Standards Manual* (`X-673-64-1F`), and *ISO Drafting Made Efficient*.

---

## 📄 License & Authors

Licensed under the **[MIT License](LICENSE)** — Copyright © 2026 **Rokala Krishna** and **Gemini Helium**.

```bibtex
@software{cad_to_sheet_2026,
  author  = {Rokala Krishna and Gemini Helium},
  title   = {cad-to-sheet: Automated Multi-Sheet Engineering Drawing and Excel Report Pipeline from STEP CAD},
  year    = {2026},
  url     = {https://github.com/KaiserGrid/cad-to-sheet},
  license = {MIT}
}
```
