"""Read back delivered bytes in the task container. Standard library only."""
import ast
import csv
import hashlib
import json
import math
from pathlib import Path
import stat
import sys
import zipfile
import xml.etree.ElementTree as ET


def finite(value):
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError("nonfinite numeric value")
    if isinstance(value, dict):
        for v in value.values():
            finite(v)
    if isinstance(value, list):
        for v in value:
            finite(v)


def inspect(path, level=4):
    p = Path(path)
    try:
        info = p.lstat()
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("expected regular file")
        if not level:
            return {"ok": True}
        if not info.st_size:
            raise ValueError("empty")
        if level == 1:
            return {"ok": True}
        if info.st_size > 256 * 1024**2:
            raise ValueError("too large for automatic review")
        with p.open('rb') as f:
            h = hashlib.sha256()
            for block in iter(lambda: f.read(1024 * 1024), b""):
                h.update(block)
            digest = h.hexdigest()
        ext = p.suffix.lower()
        note = "bytes only"
        if ext == ".zip":
            with zipfile.ZipFile(p) as z:
                entries = [item for item in z.infolist() if not item.is_dir()]
                if not entries or sum(item.file_size for item in entries) > 256 * 1024**2:
                    raise ValueError("archive empty or too large to inspect")
                names = [item.filename for item in entries]
                if len(names) != len(set(names)) or any(
                        name.startswith("/") or ".." in name.split("/") or "\\" in name
                        for name in names):
                    raise ValueError("check archive paths or duplicate names")
                if z.testzip():
                    raise ValueError("CRC mismatch")
                note = f"{len(names)} files. Check requested paths against {names[:12]}"[:600]
        elif ext in (".xlsx", ".docx", ".pptx"):
            main = {".xlsx": "xl/workbook.xml", ".docx": "word/document.xml",
                    ".pptx": "ppt/presentation.xml"}[ext]
            with zipfile.ZipFile(p) as z:
                if sum(i.file_size for i in z.infolist()) > 128 * 1024**2:
                    raise ValueError("archive exceeds review limit")
                if z.testzip():
                    raise ValueError("CRC mismatch")
                ET.fromstring(z.read("[Content_Types].xml"))
                ET.fromstring(z.read(main))
                note = "OOXML container"
                if level >= 3 and ext == ".xlsx":
                    for name in z.namelist():
                        if name.startswith("xl/worksheets/") and name.endswith(".xml"):
                            for cell in ET.fromstring(z.read(name)).iter():
                                if cell.tag.split('}')[-1] == "c" and cell.get("t") == "e":
                                    raise ValueError(f"{name} error cell {cell.get('r')}")
        elif ext == ".pdf":
            with p.open("rb") as f:
                if not f.read(8).startswith(b"%PDF-"):
                    raise ValueError("missing PDF header")
                f.seek(max(0, info.st_size - 2048))
                if b"%%EOF" not in f.read():
                    raise ValueError("missing PDF trailer")
            note = "PDF envelope only"
        elif ext == ".ifc":
            with p.open("rb") as f:
                if b"ISO-10303-21;" not in f.read(4096):
                    raise ValueError("missing STEP header")
                f.seek(max(0, info.st_size - 4096))
                if b"END-ISO-10303-21;" not in f.read():
                    raise ValueError("missing STEP trailer")
            note = "STEP envelope only, verify geometry separately"
        elif ext in (".py", ".json", ".csv", ".tsv", ".md", ".txt") and info.st_size < 16 * 1024**2:
            text = p.read_text(encoding="utf-8-sig")
            if not text.strip():
                raise ValueError("whitespace only")
            note = "text"
            if ext == ".py":
                ast.parse(text)
                note = "syntax"
            elif ext == ".json":
                obj = json.loads(text)
                if level >= 3:
                    finite(obj)
                note = "JSON parsed"
            elif ext in (".csv", ".tsv"):
                rows = csv.reader(text.splitlines(keepends=True),
                                  delimiter="," if ext == ".csv" else "\t", strict=True)
                header = next(rows)
                count = 0
                for row in rows:
                    if not row:
                        continue
                    count += 1
                    if level >= 3 and len(row) != len(header):
                        raise ValueError(f"ragged row {rows.line_num}")
                    if level >= 3 and any(x.strip().lower() in {"nan","inf","-inf","+inf","#ref!","#div/0!"} for x in row):
                        raise ValueError(f"check numeric values in row {rows.line_num}")
                note = f"{count} data rows"
        return dict(ok=True, sha=digest, check=note, size=info.st_size)
    except Exception as exc:
        return dict(ok=False, issue=f"{type(exc).__name__} {str(exc)[:155]}")


if __name__ == "__main__":
    print(json.dumps({p: inspect(p) for p in sys.argv[1:]}))
