#!/bin/bash
# Double-click to rebuild the PDF catalogues from the photos folder.
cd "$(dirname "$0")/.." || exit 1
[ -x .venv/bin/python ] || python3 -m venv .venv
.venv/bin/python -c "import fitz, PIL" 2>/dev/null || .venv/bin/python -m pip install --quiet pymupdf pillow
if .venv/bin/python catalogues/build.py; then
  echo; echo "Done. Opening the catalogues so you can check them."
  open static/catalogues
fi
