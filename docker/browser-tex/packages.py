"""Flatten supplemental package files for the browser worker's filename lookup."""
from pathlib import Path
import shutil
import sys

tree, output = map(Path, sys.argv[1:])
output.mkdir(exist_ok=True)
for path in sorted(tree.rglob("*")):
    if path.is_symlink() or not path.is_file():
        continue
    if path.name.endswith((".sty", ".cls", ".clo", ".def", ".fd", ".cfg", ".ldf", ".bbx", ".cbx", ".lbx", ".code.tex")) or path.name == "hyphen.tex":
        target = output / path.name
        if not target.exists():
            shutil.copyfile(path, target)
