"""CLI entrypoint for cad-to-sheet: python3 -m cad_to_sheet <input.step|dir> -o <out_dir> [--standard ASME|ISO]."""

import argparse
import glob
import json
import os
import sys

from .pipeline import run_pipeline


def main():
    parser = argparse.ArgumentParser(
        prog="cad-to-sheet",
        description="End-to-end STEP CAD assembly -> Complete Multi-Sheet Drawing Package + Excel Engineering Report.",
    )
    parser.add_argument("input", help="Path to a .step/.stp file OR a directory containing STEP files.")
    parser.add_argument("-o", "--out", default="./output", help="Output directory (default: ./output).")
    parser.add_argument("--standard", choices=["ASME", "ISO"], default="ASME",
                        help="Drafting standard: ASME (Third-Angle, default) or ISO (First-Angle).")
    args = parser.parse_args()

    if os.path.isdir(args.input):
        step_files = sorted(glob.glob(os.path.join(args.input, "*.step")) + glob.glob(os.path.join(args.input, "*.stp")))
        if not step_files:
            print(f"No .step/.stp files found in {args.input}", file=sys.stderr)
            sys.exit(1)
    else:
        step_files = [args.input]

    results = []
    for sf in step_files:
        print("=" * 72)
        res = run_pipeline(sf, args.out, standard=args.standard)
        results.append(res)
        print(f"DONE: {res['assembly_id']} | Sheets={res['total_sheets']} | QA={res['qa_status']}")
        print(f"  PDF:   {res['pdf_path']}")
        print(f"  EXCEL: {res['excel_path']}")

    if len(results) > 1:
        idx_path = os.path.join(args.out, "batch_summary.json")
        with open(idx_path, "w") as f:
            json.dump(results, f, indent=2)
        print(f"\nBatch summary written to {idx_path}")


if __name__ == "__main__":
    main()
