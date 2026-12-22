# cad-to-sheet

Automated **multi-sheet manufacturing engineering drawing package** generator from 3D **ISO-10303-21 `.step` B-Rep** CAD assemblies, built with **OpenCASCADE (`cadquery-ocp`)**.

Generates complete **ASME Y14.5-2018 / ASME Y14.3 / AS9100 Rev D** third-angle projection drawing packages:
- **Sheet 1:** Top-level Assembly Drawing (orthographic + section + isometric views, item balloons, BOM, mating fit & torque notes, GD&T)
- **Sheets 2–N:** Separate, fully dimensioned manufacturing detail drawing for **every custom-manufactured component** (orthographic, full axial/plane sections, enlarged detail views, explicit Datums, GD&T feature control frames, surface roughness `Ra`, and COTS hardware listed in BOM)
- **Outputs per sheet:** Vector `SVG`, 300-DPI `PNG`, layered `DXF` (`R2010`), plus a combined multi-page `PDF` package.

---

## Current Package: `ASM-001` — Pillow Block Bearing Housing Assembly (5 Sheets)

| Sheet | Part / Dwg No. | Title | Views & Highlights |
| :--- | :--- | :--- | :--- |
| **1 of 5** | `ASM-001` | Top-Level Assembly | Front, Top, Section A-A, Iso w/ balloons `1–5`, BOM, `Ø32 H7 × Ø31.90 g6` fit note, torque `24 ± 2 N·m` |
| **2 of 5** | `1001-PBH-01` | Base Housing (Qty 1) | Front, Top, Section A-A, **Detail B (2:1)** mounting slot, Iso, `2× M8×1.25-6H`, `R16 (Ø32 H7)`, Datums `A\|B\|C`, `Ra 1.6` |
| **3 of 5** | `1001-PBH-02` | Bearing Cap (Qty 1) | Front, Top, Section A-A, Iso, `2× Ø8.60 THRU`, `R16 (Ø32 H7)`, Datums `A\|B\|C`, GD&T, `Ra 1.6` |
| **4 of 5** | `1001-PBH-03` | Bronze Bushing (Qty 1) | End View, **Full Axial Section A-A**, Iso, `Ø38×4` flange, `Ø31.90 g6×48` barrel, `Ø28 H7` bore, `Ra 0.8` |
| **5 of 5** | `1001-PBH-04` | Shaft Collar (Qty 1) | End View, **Full Axial Section A-A**, Iso, `Ø42`, `Ø28 H7`, `10.00 ±0.05` width, GD&T, `Ra 1.6` |
| *BOM only* | `NAS1352-08-24` | M8 × 24 SHCS (Qty 2) | Standard bought-out COTS hardware |

Combined PDF: [`drafts/ASM-001_package/ASM-001_COMPLETE_DRAWING_PACKAGE.pdf`](drafts/ASM-001_package/ASM-001_COMPLETE_DRAWING_PACKAGE.pdf)

---

## Project Structure

```text
.
├── draft_asm001_package.py        # Complete 5-sheet manufacturing package generator
├── draft_asm001.py                # Initial single-sheet assembly prototype
├── DATASET_README.md              # Source dataset documentation
├── requirements.txt               # Python dependencies
├── step/
│   └── ASM-001_pillow_block.step  # Source 3D B-Rep assembly (MIT, Rokala dataset)
└── drafts/
    ├── ASM-001_pillow_block_A3.*  # Initial single-sheet prototype outputs
    └── ASM-001_package/           # Approved 5-sheet package (SVG, PNG, DXF, PDF)
```

---

## Quickstart

```bash
pip install -r requirements.txt
python3 draft_asm001_package.py
```

### Data Source
Source `.step` assemblies from [`Rokala/as9100d-asme-y145-vlm-dataset`](https://huggingface.co/datasets/Rokala/as9100d-asme-y145-vlm-dataset) (MIT License).
