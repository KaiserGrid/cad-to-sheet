---
pretty_name: AS9100 Rev D & ASME Y14.5-2018 Aerospace Machine Assembly Drawings VLM Dataset
license: mit
task_categories:
  - image-to-text
  - visual-question-answering
  - document-question-answering
language:
  - en
tags:
  - cad
  - engineering-drawings
  - aerospace
  - as9100
  - asme-y14-5
  - gd-and-t
  - step
  - vlm
  - multimodal
  - multiturn
  - airfoil
  - nasa-sc2
  - naca
size_categories:
  - 1K<n<10K
dataset_info:
  features:
    - name: id
      dtype: string
    - name: image
      dtype: image
    - name: conversations
      list:
        - name: from
          dtype: string
        - name: value
          dtype: string
    - name: base_assembly_id
      dtype: string
    - name: variant_id
      dtype: string
    - name: task
      dtype: string
    - name: num_turns
      dtype: int64
    - name: unit_system
      dtype: string
    - name: template
      dtype: string
  splits:
    - name: train
      num_bytes: 100284139
      num_examples: 1342
    - name: validation
      num_bytes: 25432101
      num_examples: 335
    - name: test
      num_bytes: 15178027
      num_examples: 212
  download_size: 140894267
  dataset_size: 140894267
configs:
  - config_name: default
    data_files:
      - split: train
        path: data/train-*
      - split: validation
        path: data/validation-*
      - split: test
        path: data/test-*
---

# ✈️ AS9100 Rev D & ASME Y14.5-2018 Aerospace Machine Assembly VLM Dataset

<p align="center">
  <img alt="License: MIT" src="https://img.shields.io/badge/License-MIT-blue.svg" />
  <img alt="Samples: 1,889" src="https://img.shields.io/badge/VLM%20Samples-1%2C889-brightgreen.svg" />
  <img alt="3D STEP Assemblies: 17" src="https://img.shields.io/badge/3D%20STEP%20Assemblies-17-orange.svg" />
  <img alt="Standards: ASME Y14.5-2018 & AS9100D" src="https://img.shields.io/badge/Standards-ASME%20Y14.5--2018%20%7C%20AS9100D-purple.svg" />
  <img alt="Format: Parquet" src="https://img.shields.io/badge/Format-Parquet%20%7C%20JSONL%20%7C%20STEP-informational.svg" />
</p>

> **A multi-modal, multi-turn engineering drawing & 3D B-Rep STEP dataset** built with **OpenCASCADE / Build123d** for fine-tuning and evaluating small Vision-Language Models (**Qwen2.5-VL-3B, SmolVLM, PaliGemma, InternVL2-1B/2B, LLaVA-OneVision**) on real-world **aerospace & precision mechanical blueprints**.

---

## ✨ Highlights at a Glance

| Metric | Value |
| :--- | :--- |
| **Total VLM Conversations** | **1,889** (`1,342` train · `335` validation · `212` test) |
| **Unique Engineering Sheets** | **255** parametrically randomized sheets + **12** base sheets + **510+** region crops |
| **3D CAD Assemblies (`.step`)** | **17** ISO-10303-21 B-Rep assemblies (`step/`) |
| **Split Strategy** | **Zero-leakage by assembly family** (no variant of a test/val assembly appears in train) |
| **GD&T Coverage** | All **14 ASME Y14.5-2018** vector-drawn symbols + modifiers (`M`, `L`, `P`, `T`, `U`) |
| **Unit Systems** | `METRIC (mm)`, `IMPERIAL (in)`, and `DUAL (mm [in])` |
| **Aerospace Standards** | `AS9100 Rev D`, `AS9102 FAI`, `ASME Y14.5-2018`, `ASME Y14.3`, `ASME Y14.34` |
| **Parquet Size** | **140.89 MB** (Snappy-compressed, embedded `Image` bytes for instant Hub viewer rendering) |

---

## 🧭 Generation Pipeline

```mermaid
flowchart LR
    A["Build123d / OpenCASCADE<br/>17 3D B-Rep Assemblies"] --> B["ISO-10303-21 .STEP<br/>& HLR 2D Projections"]
    B --> C["Parametric Randomizer<br/>Scale · Units · Templates · GD&T"]
    C --> D["255 Drawing Sheets<br/>+ 510 High-Res Crops"]
    D --> E["Multi-Turn QA Builder<br/>FAI · BOM · GD&T · Grounding"]
    E --> F["Hugging Face Hub<br/>Parquet · JSONL · STEP"]
```

---

## 🛠️ Complete Assembly Catalog (`17` Families)

| ID | Assembly System | Domain | Airfoil / Key Feature | Split |
| :--- | :--- | :--- | :--- | :--- |
| `ASM-001` | Pillow Block Bearing Housing | Mechanical | Split cap, bronze bushing, M8 SHCS | `train` |
| `ASM-002` | Flanged Rigid Shaft Coupling | Mechanical | 4x bolt circle, centering spacer | `train` |
| `ASM-003` | Actuator Clevis Bracket & Pin | Mechanical | Ti-6Al-4V clevis, 4340 pin, rod eye | `train` |
| `ASM-004` | Gearbox Input Cover & Seal Retainer | Propulsion | 6x bolt circle, H7 seal bore, dowels | `train` |
| `ASM-005` | Linear Guide Rail Carriage & Stop | Actuation | 440C rail, sliding carriage, end stop | `train` |
| `ASM-006` | Avionics Actuator Gimbal Yoke | Avionics | Coaxial trunnion bores, bushings | `validation` |
| `ASM-007` | Swept Main Wing & Aileron | Aerostructure | **NASA SC(2)-0714 → SC(2)-0410** + **NACA 0012** | `train` |
| `ASM-008` | Vertical Stabilizer (V-Fin) & Rudder | Empennage | **NACA 0012 → NACA 0009** + hinges | `train` |
| `ASM-009` | Horizontal Stabilizer & Elevator | Empennage | **NACA 0012 → NACA 0009** + torque tube | `train` |
| `ASM-010` | Empennage Tailcone & Tri-Surface | Empennage | Tailcone + V-Fin + L/R H-Stabs (**NACA 0012 → 0009**) | `validation` |
| `ASM-011` | Actuator Flange Hub | Precision / Hydraulic | `M42x1.5-6g`, `8x 45°` BCD, stacked limits | `train` |
| `ASM-012` | Hydraulic Ported Manifold Flange | Precision / Hydraulic | `Rc 1/4`, ISO `H8`/`H7`/`g6`, offset `B-B`, `Ra 3.2` | `test` |
| `ASM-013` | Swept Canted Winglet & Tip Spar | Aerostructure | **NASA SC(2)-0410 → NACA 0009**, static wick | `train` |
| `ASM-014` | Wing Flap Track Fairing & Carriage | Flight Control | **NACA 0012** shroud, Ti-6Al-4V track, 4x rollers | `train` |
| `ASM-015` | Fuselage Bulkhead Ring Frame | Aerostructure | 8x lightening holes, 6x stringer cleats | `train` |
| `ASM-016` | Landing Gear Trunnion & Pintle | Landing Gear | 300M pintle, Ti-6Al-4V yoke, Cu-Be bushings | `validation` |
| `ASM-017` | Engine Nacelle Pylon Rib & Mount | Propulsion | **NACA 0012** rib, Inconel 718 thrust links | `test` |

---

## 🎯 Multi-Turn VLM Tasks

Every drawing sheet supports rich **1-turn, 2-turn, and 3-turn ShareGPT/LLaVA conversations**:

- **3-Turn AS9100D & Metrology Pass/Fail Audit**: Title block JSON → Key Characteristic (`<KC>`) min/max inspection limits → simulated CMM reading judged `PASS` / `FAIL` with **AS9100 Rev D Clause 8.7** MRB/NCR disposition & **AS9102 FAI** actions.
- **2-Turn BOM & Process/NDT Verification**: Complete BOM extraction & part count → material specs, finishes, `Ra` roughness, and `FPI` / `MPI` / `UT` flag notes.
- **2-Turn ASME Y14.5 GD&T & MMC Bonus Math**: Datum reference frame precedence (`A | B | C`), datum targets, all 14 GD&T controls, and bonus tolerance calculation under `M` modifier.
- **2-Turn Layout Grounding & Hole Tables**: Coordinate Hole Table extraction + normalized `[x1, y1, x2, y2]` bounding boxes for views, BOM, notes, and title block.
- **High-Res Region Crops**: Focused OCR/QA crops (`title_and_notes`, `bom_and_rev`) tailored for 1B–4B VLM encoders.

---

## 🚀 Quickstart

### Load in Python (`datasets`)
```python
from datasets import load_dataset

ds = load_dataset("Rokala/as9100d-asme-y145-vlm-dataset")
print(ds)

sample = ds["train"][0]
sample["image"].show()
for msg in sample["conversations"]:
    print(f"[{msg['from']}] {msg['value']}\n")
```

### Download the 3D `.step` Assemblies
```python
from huggingface_hub import snapshot_download

local_dir = snapshot_download(
    repo_id="Rokala/as9100d-asme-y145-vlm-dataset",
    repo_type="dataset",
    allow_patterns=["step/*.step"],
)
print("STEP files downloaded to:", local_dir)
```

---

## 📁 Repository Structure

```text
.
├── data/                   # Snappy Parquet shards (embedded PNG bytes)
│   ├── train-00000..00005-of-00006.parquet
│   ├── validation-00000..00001-of-00002.parquet
│   └── test-00000-of-00001.parquet
├── jsonl/                  # ShareGPT/LLaVA JSONL splits
│   ├── train.jsonl
│   ├── validation.jsonl
│   └── test.jsonl
├── step/                   # 17 parametric ISO-10303-21 .step assemblies
├── dataset_summary.json
├── upload_to_hf.py
├── LICENSE                 # MIT License (Copyright © 2026 Krishna Reddy)
└── README.md
```

---

## 📜 Citation

```bibtex
@dataset{reddy2026as9100_asme_vlm,
  author    = {Rokala Krishna},
  title     = {AS9100 Rev D \& ASME Y14.5-2018 Aerospace Machine Assembly Drawings VLM Dataset},
  year      = {2026},
  publisher = {Hugging Face},
  url       = {https://huggingface.co/datasets/Rokala/as9100d-asme-y145-vlm-dataset},
  license   = {MIT}
}
```

## ⚖️ License

This dataset is released under the **MIT License** — Copyright (c) 2026 **Rokala Krishna**. See [LICENSE](./LICENSE) for full details.
