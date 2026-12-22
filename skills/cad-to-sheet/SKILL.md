---
name: cad-to-sheet
description: Generate complete, manufacturing-ready multi-sheet ASME Y14.5-2018 / ISO engineering drawing packages (SVG, 300-DPI PNG, layered DXF, and combined PDF) directly from 3D ISO-10303-21 STEP B-Rep CAD assemblies using OpenCASCADE (cadquery-ocp). Use whenever the user asks to draft, create blueprints, auto-draft CAD/STEP files, generate part/detail/assembly drawing packages, or inspect B-Rep geometry for manufacturing drawings.
---

# CAD-to-Sheet Auto-Drafting Skill

This skill encodes the exact engineering drafting standards, OpenCASCADE (`OCP`) B-Rep pipeline, multi-sheet package structure, and visual QA workflow developed for **cad-to-sheet**.

## Core Engineering Principle: Complete Multi-Sheet Packages

An assembly drawing alone is **never** sufficient for manufacturing. Every CAD assembly must be delivered as a **complete multi-sheet package**:

1. **Sheet 1 of N — Top-Level Assembly Drawing (`ASM-XXX`)**
   - Orthographic views (Front + Top, Third-Angle Projection by default) + full Section view (`A-A`) showing internal mating fits.
   - Isometric reference view (no hidden lines) with item balloons (`1..N`) pointing directly to each visible part.
   - **Parts List / BOM** (pulled from STEP `PRODUCT` names + solid counts), cross-referencing detail sheets (`SH 2..N`).
   - Key envelope & interface dimensions (`REF`), explicit Datums (`A`, `B`, `C`), assembly mating fit callouts (e.g., `Ø32.00 H7 × Ø31.90 g6`), torque specs, and numbered General Notes.
2. **Sheets 2..N — One Separate Detail Drawing per Custom-Manufactured Component**
   - Never combine multiple unrelated parts into one detail sheet (*NASA GSFC X-673-64-1F Sec 4.3* & *Machine Drawing Ch. 20*).
   - **COTS bought-out hardware** (standard bolts, screws, pins, washers, e.g., `NAS1352-*`) is listed in the Assembly BOM **only** — do not create machining detail sheets for purchased fasteners.
   - Each detail sheet carries its own **Part / Drawing Number**, `NEXT ASSY`, `QTY REQD`, `MATERIAL`, `FINISH`, `SCALE`, `SHEET k OF N`, complete manufacturing dimensions, tolerances, Datums, GD&T feature control frames, surface roughness (`Ra`), **axial/plane section views**, and **enlarged detail views** (e.g., `DETAIL B — SCALE 2:1`) wherever small features like slots, grooves, chamfers, or threads need clarity.

---

## Standard Conventions & Parameterization

Default to **Third-Angle Projection (`ASME Y14.5-2018 / ASME Y14.3 / NASA GSFC X-673-64-1F`)** unless the user requests First-Angle ISO/BIS:

| Rule | ASME / NASA (Default) | ISO / BIS (Alternative) |
| :--- | :--- | :--- |
| **Projection Angle** | Third-angle (Top above Front, Right on Right) | First-angle (Top below Front, Left on Right) |
| **Sheet Format** | A3 landscape (`420 × 297 mm`, `10 mm` border) or ANSI B/C/D/E/F/J | ISO A0–A4 (`1 : √2`, `20 mm` A0–A1, `10 mm` A2–A4) |
| **Zoning** | Horizontal `1..N` **right-to-left**, Vertical `A..F` **bottom-to-top** | Grid divisions `25–75 mm`, divisible by 2 |
| **Dimension Reading** | Unidirectional (horizontal text) | Aligned (parallel to dim line) or Unidirectional |
| **Extension Lines** | Start with **visible gap** (`1.2 mm`) from outline | Contact feature outline |
| **Dim Line Break** | Broken for inserted value | Unbroken (aligned) / Broken (unidirectional) |
| **Section Letters** | Hyphenated (`A-A`), Details single (`B`); **skip `I`, `O`, `Q`, `X`** | Standard alphabetical |
| **Section Placement** | Opposite cutting-plane arrowhead direction (*NASA Sec 3.5.2c*) | Arrow direction per ISO |
| **Hatching** | General 45° thin lines; alternate angle/spacing for adjacent parts | Material-class conventions; alternate for adjacent |
| **Fasteners in Section** | **Never cross-hatch** bolts, screws, shafts, ribs, or spokes longitudinally | Same |

### Drafting Rules Applied on Every Sheet
- **Line Priority:** `Visible (0.44–0.50 mm)` > `Hidden dashed (0.20–0.24 mm)` > `Cutting plane thick ends (0.72–0.80 mm)` > `Centerline chain thin red (0.17–0.18 mm)` > `Extension/Dimension/Leader (0.19 mm)`.
- **No Over-Dimensioning & No Crossed Lines:** Place dimensions outside views, from visible outlines (never hidden lines), dimension each feature once, and avoid implied datums.
- **Shape Prefixes:** `Ø` (diameter), `R` (radius), `SØ` / `SR` (spherical), `□` (square), `THRU`, `TYP`, `REF`, `2×`.
- **Notes Language:** Clear, concise, unambiguous, uppercase; numbered consecutively in the upper-left corner; use `SHALL` for requirements and imperative mood for instructions (*ISO Drafting Made Efficient* principles).
- **Leader Terminations:** Filled **dot** when ending inside a surface; **arrowhead** (`15°` filled) when ending on an outline/edge.
- **CAD Storage:** Keep source geometry at `1:1` full scale in neutral formats (`.step`, `.dxf`). Explicitly label view scale when differing from title block, and flag any non-STEP-derived specs (e.g., proposed materials, hardness, torque, surface finish) honestly as nominal/proposed.

---

## Step-by-Step Auto-Drafting Pipeline

### 1. Inspect the STEP B-Rep Before Drafting
**Never guess dimensions from the assembly bounding box alone.** Always run an `OCP` solid-by-solid inspection first to extract:
- STEP `PRODUCT` names (for exact BOM part numbers & descriptions).
- Each solid's exact bounding box (`X/Y/Z` min/max) and volume.
- All planar face coordinates (`X/Y/Z` planes) to get flange heights, step depths, boss widths, and split planes.
- All cylindrical faces (`Ø`, axis direction, origin location, axial span) to identify exact bores, mating clearances/fits, holes, tapped holes, counterbores, and slot end-radii.

#### Verified OpenCASCADE (`OCP 7.9+`) API Notes
- Use `BRepBndLib.AddOptimal_s(shape, b)` with `b.CornerMin()` / `b.CornerMax()` (do **not** call `b.Get()` — raises `TypeError: Unregistered type : Bnd_Box::Limits` in OCP 7.9+).
- Use `TopoDS.Solid(...)`, `TopoDS.Face(...)`, `TopoDS.Edge(...)` (no `_s` suffix).
- `HLRAlgo_Projector.Project(gp_Pnt)` may return a Python tuple `(u, v)` rather than `gp_Pnt2d`; handle both safely.
- **Exact HLR projection:** `HLRBRep_Algo` + `HLRBRep_HLRToShape` extracting `VCompound()`, `OutLineVCompound()`, `Rg1LineVCompound()` (visible) and `HCompound()`, `OutLineHCompound()` (hidden). Deduplicate polylines to keep SVG/DXF clean and fast.
- **Exact Section Cuts:** `BRepAlgoAPI_Section(solid, gp_Pln(...), False)` followed by segment chaining (`chain_segments_to_loops`) into closed SVG polygons for clean alternating 45° / -45° hatching.
- **Enlarged Detail Views:** Clip exact 2D HLR polylines within a local `(umin, umax, vmin, vmax)` window and render at `2:1` (or higher) with dedicated tolerances and leader callouts.

### 2. Build the Multi-Sheet Generator
Follow the architecture in `draft_asm001_package.py`:
- Reusable `SheetBuilder` class writing **A3 vector SVG** (`svgwrite`), **layered DXF R2010** (`ezdxf`: `VISIBLE`, `HIDDEN`, `CENTER`, `DIM` layers), and **300-DPI PNG** (`cairosvg`, `3508 × 2480`).
- One builder function per sheet: `build_sheet1_assembly(...)`, `build_sheet2_<part>(...)`, ..., `build_sheetN_<part>(...)`.
- Bundle all rendered PNG sheets into one combined multi-page PDF (`<ASM-ID>_COMPLETE_DRAWING_PACKAGE.pdf`) via `PIL.Image.save(..., save_all=True, append_images=...)`.

### 3. Dependencies
```bash
pip install cadquery-ocp svgwrite cairosvg ezdxf Pillow
```

---

## Mandatory Visual QA Checklist (Inspect Every Sheet!)

After rendering, **visually inspect every single generated PNG** before presenting to the user. Check and fix:

1. **No View-to-Block Overlaps:** Section views, datums, and dimension values must have clear whitespace from the BOM table, Title Block (`X >= 252 mm` on A3), Revision Block, and sheet frame borders.
2. **No Annotation Collisions:** Surface finish triangles (`Ra`) must not overlap adjacent text (e.g., `H7`, `THRU`); cutting-plane arrows (`A`) must clear dimensions above the view; adjacent parallel diameter callouts (e.g., `Ø31.90 g6` vs. `Ø28.00 H7`) must be cleanly staggered.
3. **No Datum/GD&T Collisions:** Datum boxes (`A`, `B`, `C`) must not touch feature control frames or dimension values.
4. **Accurate Balloons:** Every item balloon dot on the assembly isometric view must visibly land on the actual component it references.
5. **Scale Consistency:** The title block `SCALE` field must match the primary orthographic view scale, and any alternate-scale view (Detail / Iso) must be explicitly labeled.
6. **Exact B-Rep Fidelity:** Cross-check every hole/bore/fit diameter against the per-solid B-Rep dump so assembly-level assumptions never leak into detail sheets.
