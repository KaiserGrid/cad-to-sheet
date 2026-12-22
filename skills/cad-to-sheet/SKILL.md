---
name: cad-to-sheet
description: Generate complete, manufacturing-ready multi-sheet ASME Y14.5-2018 / ISO engineering drawing packages (SVG, 300-DPI PNG, layered DXF, and combined PDF) and styled 8-tab Excel micro-to-macro engineering reports directly from 3D ISO-10303-21 STEP B-Rep CAD assemblies using OpenCASCADE (cadquery-ocp). Use whenever the user asks to draft, create blueprints, auto-draft CAD/STEP files, generate part/detail/assembly drawing packages, run the cad-to-sheet pipeline, or inspect B-Rep geometry for manufacturing drawings.
---

# CAD-to-Sheet Auto-Drafting Skill

This skill encodes the exact engineering drafting standards, OpenCASCADE (`OCP`) B-Rep pipeline, multi-sheet package structure, 8-tab Excel engineering report, and visual QA workflow developed by **Rokala Krishna** and **Gemini Helium** for **`cad-to-sheet`**.

## Core Engineering Principle: Complete Multi-Sheet Packages

An assembly drawing alone is **never** sufficient for manufacturing. Every CAD assembly must be delivered as a **complete multi-sheet package** plus a traceable **Excel micro-to-macro engineering report**:

1. **Sheet 1 of N — Top-Level Assembly Drawing (`ASM-XXX`)**
   - Orthographic views (Front + Top, Third-Angle Projection by default) + full Section view (`A-A`) showing internal mating fits.
   - Isometric reference view (no hidden lines) with item balloons (`1..K`) pointing to each component.
   - **Parts List / BOM** (pulled from STEP `PRODUCT` names + grouped solid counts), cross-referencing detail sheets (`SH 2..N`).
   - Key envelope & interface dimensions (`REF`), mating fit callouts (e.g., `Ø32.00 H7 × Ø31.90 g6`), and numbered General Notes.
2. **Sheets 2..N — One Separate Detail Drawing per Unique Custom-Manufactured Component**
   - Never combine multiple unrelated parts into one detail sheet (*NASA GSFC X-673-64-1F Sec 4.3* & *Machine Drawing Ch. 20*).
   - **COTS bought-out hardware** (`NAS*`, `MS*`, `AN*`, bolts, screws, nuts, washers) is listed in the Assembly BOM **only** — do not create machining detail sheets for purchased fasteners.
   - Auto-select view strategy per part:
     - **`AXISYMMETRIC`** (bushings, collars, flanges, shafts) → **End View + Full Axial Section `A-A` + Isometric + B-Rep Feature Table**.
     - **`PRISMATIC`** (housings, caps, brackets, manifolds) → **Front + Top + Section `A-A` + Isometric + B-Rep Feature Table**.
   - Each detail sheet carries its own **Part / Drawing Number**, `NEXT ASSY`, `QTY REQD`, `MATERIAL`, `FINISH`, `SCALE`, `SHEET k OF N`, complete manufacturing dimensions, explicit Datums (`A`, `B`, `C`), GD&T feature control frames, surface roughness (`Ra`), and enlarged detail views (e.g., `DETAIL B — SCALE 2:1`) where tight features require clarity.
3. **8-Tab Excel Engineering Report (`<ASM-ID>_ENGINEERING_REPORT.xlsx`)**
   - `01_Executive_Summary` — Macro metadata, sheet manifest, provenance legend.
   - `02_Drawing_Package_BOM` — BOM & drawing tree with `=SUM()` formulas and `CUSTOM`/`COTS` badges.
   - `03_Part_Geometry_Macro` — Exact BBox, volume, surface area, COM, face/edge counts, classification, view strategy, scale.
   - `04_Features_Micro` — Every deduplicated cylinder (`Ø`, axis, span, int/ext, callout, `Ra`) & datum-candidate plane.
   - `05_Mating_Fits_Analysis` — Coaxial mating pairs, nominal clearance, ISO fit recommendation (`H7/g6`, `H13`, etc.), rationale.
   - `06_GDnT_and_Datums` — Explicit Datum Reference Frames & GD&T controls per custom part.
   - `07_Drafting_Decisions_Log` — Complete `MACRO` / `MESO` / `MICRO` audit log with evidence, standard basis & provenance.
   - `08_Sheet_QA_Audit` — Automated pass/warn/info verification checks across outputs.

---

## Data Provenance Taxonomy (Never Fabricate CAD Facts)

Tag every value and decision explicitly:
- **`EXTRACTED_BREP`** — Measured directly from OpenCASCADE 3D ISO-10303-21 STEP solid topology.
- **`DERIVED_RULE`** — Computed deterministically from ASME Y14.5 / NASA GSFC / ISO drafting rules.
- **`PROPOSED_ASSUMED`** — Nominal aerospace material, hardness, finish, torque, or tolerance proposed where the `.step` lacks metadata.

---

## Standard Conventions & Parameterization

Default to **Third-Angle Projection (`ASME Y14.5-2018 / ASME Y14.3 / NASA GSFC X-673-64-1F`)** unless the user requests First-Angle ISO/BIS:

| Rule | ASME / NASA (`--standard ASME`) | ISO / BIS (`--standard ISO`) |
| :--- | :--- | :--- |
| **Projection Angle** | Third-angle (Top above Front, Right on Right) | First-angle |
| **Sheet Format** | A3 landscape (`420 × 297 mm`, `10 mm` border) | ISO A0–A4 (`1 : √2`, `10 mm` A2–A4) |
| **Zoning** | Horizontal `1..8` **right-to-left**, Vertical `A..F` **bottom-to-top** | Left-to-right, top-to-bottom |
| **Dimension Reading** | Unidirectional (horizontal text) | Unidirectional (or aligned when bespoke) |
| **Extension Lines** | Start with **visible gap** (`1.2 mm`) from outline | Contact outline (ISO bespoke) |
| **Section Letters** | Hyphenated (`A-A`), Details single (`B`); **skip `I`, `O`, `Q`, `X`** | Standard alphabetical |
| **Section Placement** | Opposite cutting-plane arrowhead direction (*NASA Sec 3.5.2c*) | Arrow direction per ISO |
| **Hatching** | Alternating 45° / -45° thin lines per adjacent part | Material-class / alternating |
| **Fasteners in Section** | **Never cross-hatch** bolts, screws, shafts, ribs, or spokes longitudinally | Same |

### Drafting Rules Applied on Every Sheet
- **Line Priority:** `Visible (0.44–0.50 mm)` > `Hidden dashed (0.20–0.24 mm)` > `Cutting plane thick ends (0.68–0.80 mm)` > `Centerline chain thin red (0.17–0.18 mm)` > `Extension/Dimension/Leader (0.18–0.19 mm)`.
- **Shape Prefixes:** Use `Ø` **only** for circular/diametral dimensions (never prefix `Ø` on a linear axial length/width in an end/side profile view!). Use `R`, `THRU`, `TYP`, `REF`, `2×`.
- **Notes Language:** Clear, concise, uppercase; numbered consecutively in the upper-left corner; use `SHALL` for requirements and imperative mood for instructions (*ISO Drafting Made Efficient*).
- **Leader Terminations:** Filled **dot** inside a surface; **arrowhead** (`15°` filled) on an outline/edge.

---

## Using the End-to-End `cad_to_sheet` Pipeline App

### Dependencies
```bash
pip install cadquery-ocp svgwrite cairosvg ezdxf Pillow openpyxl
```

### CLI & Python API
```bash
# Single STEP assembly
python3 -m cad_to_sheet path/to/assembly.step -o output --standard ASME

# Batch folder of STEP assemblies
python3 -m cad_to_sheet step/ -o output --standard ASME
```
```python
from cad_to_sheet import run_pipeline
summary = run_pipeline("step/ASM-002_rigid_coupling.step", "output", standard="ASME")
```

### Verified OpenCASCADE (`OCP 7.9+`) & STEP Gotchas
- **BBox API:** Use `BRepBndLib.AddOptimal_s(shape, b)` with `b.CornerMin()` / `b.CornerMax()` (do **not** call `b.Get()` — raises `TypeError: Unregistered type : Bnd_Box::Limits`).
- **TopoDS casts:** Use `TopoDS.Solid(...)`, `TopoDS.Face(...)`, `TopoDS.Edge(...)` (no `_s` suffix).
- **Projector return:** `HLRAlgo_Projector.Project(gp_Pnt)` may return a Python tuple `(u, v)` instead of `gp_Pnt2d`; handle both safely.
- **STEP `PRODUCT` headers:** Always filter out a leading assembly-level `PRODUCT` name (matching `assembly|coupling|subassy` or the `ASM-*` stem) even when `len(raw_products) == len(solids)` — otherwise part names shift by 1.
- **Exact HLR & Sections:** Use `HLRBRep_Algo` + `HLRBRep_HLRToShape` (`VCompound`, `OutLineVCompound`, `Rg1LineVCompound`, `HCompound`, `OutLineHCompound`) and `BRepAlgoAPI_Section` chained into closed polygon loops for hatching.

---

## Mandatory Visual QA Checklist (Inspect Every Sheet!)

After rendering, **visually inspect generated PNGs** before delivering:
1. **No View-to-Block Overlaps:** Section views, datums, and dimensions must clear the BOM, Title Block (`X >= 252 mm` on A3), Revision Block, and sheet frame borders.
2. **No Annotation Collisions:** Surface finish triangles (`Ra`), cutting-plane arrows (`A`), and parallel diameter callouts must not touch or overlap adjacent text.
3. **No Datum/GD&T Collisions:** Datum boxes (`A`, `B`, `C`) must not touch feature control frames or dimension values.
4. **Accurate `Ø` Usage:** Confirm `Ø` appears only on diameters, never on axial profile lengths.
5. **BOM ↔ Detail Sheet Parity:** Every custom part has a matching detail sheet; COTS hardware stays BOM-only; no assembly-level `PRODUCT` name leaks into the BOM rows.
6. **Scale Consistency:** Title block `SCALE` matches the primary orthographic views; alternate-scale views (Detail / Iso) are explicitly labeled.
