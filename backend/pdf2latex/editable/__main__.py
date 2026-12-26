"""Generate editable source with python -m pdf2latex.editable PDF [--out DIR] [--json]. Use browser import for verification."""

from __future__ import annotations

import argparse
import json
import pathlib
import sys
import tempfile

from ..extract import extract_document
from . import run as R


def main(argv=None):
    ap = argparse.ArgumentParser(prog="pdf2latex.editable")
    ap.add_argument("pdf")
    ap.add_argument("--out", default=None, help="output directory (default: a temp dir)")
    ap.add_argument("--json", action="store_true", help="print the structure summary as JSON")
    ap.add_argument("--max-pages", type=int, default=50)
    args = ap.parse_args(argv)

    out = pathlib.Path(args.out) if args.out else pathlib.Path(tempfile.mkdtemp()) / "output"
    out.mkdir(parents=True, exist_ok=True)
    data = pathlib.Path(args.pdf).read_bytes()
    extract, doc = extract_document(data, out, "assets/pdf_cli", args.max_pages)
    tex, dm, lm = R._assemble_enriched(extract, doc, out, args.pdf)
    (out / "main.tex").write_text(tex, encoding="utf-8")
    summary = R.structure_summary(dm)
    if args.json:
        print(json.dumps(summary, indent=2))
    else:
        print(f"Wrote {out/'main.tex'}  ({summary['blocks']} blocks, "
              f"{summary['headings']} headings, {summary['lists']} lists, "
              f"{summary['tables']} tables, {summary['figures']} figures)")
    doc.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
