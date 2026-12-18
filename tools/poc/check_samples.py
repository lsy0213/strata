"""Verify the S0.1 inventory offline. Never write to the source or update its pins."""
import argparse
from collections import Counter
import hashlib
import importlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import NamedTemporaryFile

import openpyxl
from PIL import Image

PROJECT = Path(__file__).resolve().parents[2]
from strata.config import ROOT
DEFAULT = ROOT / "s0/samples.json"
REQUIRED = {"scan": 5, "plan": 1, "sketch": 1, "doc": 1, "holes": 1, "faults": 2}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def locations(config):
    config = config.resolve(strict=True)
    cfg = json.loads(config.read_text(encoding="utf-8-sig"))
    root = Path(cfg["source_root"])
    require(root.is_absolute(), "source_root 必须为绝对路径")
    root = root.resolve(strict=True)
    require(root.is_dir(), "原件根目录无效")
    out = (config.parent / cfg["output_dir"]).resolve()
    for protected in (PROJECT, root):
        require(not config.is_relative_to(protected), f"配置须在 {protected} 之外")
        require(not out.is_relative_to(protected), f"禁止输出到 {protected}")
    require(out != config.parent and out.is_relative_to(config.parent),
            "输出必须位于本地配置目录的子目录")
    require(Counter(item["kind"] for item in cfg["samples"]) == REQUIRED,
            f"样本类型或数量不符，预期 {REQUIRED}")
    return cfg, root, out


def describe(path, kind, holes):
    with path.open("rb") as file:
        header = file.read(8)
        if kind == "doc":
            require(path.suffix.lower() == ".doc" and header == bytes.fromhex("D0CF11E0A1B11AE1"),
                    "缺少旧版 Office 复合文件头")
            require("WordDocument".encode("utf-16le") in file.read(), "未发现 WordDocument 流名")
            return "DOC · OLE 文件头及 WordDocument 标记"
        if kind in ("plan", "sketch"):
            require(path.suffix.lower() == ".dwg" and re.fullmatch(rb"AC\d{4}", header[:6]),
                    "DWG 文件头异常")
            return f"DWG · {header[:6].decode()}"
    if kind == "scan":
        with Image.open(path) as image:
            require(image.format == "JPEG", "预期 JPEG")
            image.load()
            return f"JPEG · {image.width} × {image.height} px"
    book = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        if kind == "holes":
            missing = (holes | {"INFO"}) - set(book.sheetnames)
            require(not missing, f"缺少钻孔工作表 {sorted(missing)}")
            ids = {row[0] for row in book["INFO"].iter_rows(min_col=2, max_col=2, values_only=True)}
            require(holes <= ids, f"INFO 缺少孔号 {sorted(holes - ids)}")
            return f"XLSX · INFO 和同名工作表均匹配 {len(holes)} 孔"
        sheet = book.active
        rows = list(sheet.iter_rows(max_row=2, values_only=True))
        require(len(rows) == 2 and all(any(row) for row in rows), "表头前两行存在空行")
        return f"XLSX · {sheet.title} · {sheet.max_row} 行 × {sheet.max_column} 列"
    finally:
        book.close()


def inventory(cfg, root):
    holes = {Path(s["path"]).stem for s in cfg["samples"] if s["kind"] == "scan"}
    require(len(holes) == 5, "需有 5 个不同孔号")
    ids, hashes, rows = set(), set(), []
    for s in cfg["samples"]:
        key, rel = s["id"], Path(s["path"])
        require(key and key not in ids, f"样本编号为空或重复 {key}")
        ids.add(key)
        path = (root / rel).resolve(strict=True)
        require(not rel.anchor and path.is_relative_to(root) and path.is_file(),
                f"{key} 文件不在原件目录内")
        with path.open("rb") as file:
            digest = hashlib.file_digest(file, "sha256").hexdigest()
        require(digest == s["sha256"], f"{key} {rel} SHA-256 不符，请核对原件版本")
        require(digest not in hashes, f"{key} 内容重复")
        hashes.add(digest)
        info = describe(path, s["kind"], holes)
        print(key, digest[:12], info)
        rows.append(f"| {key} | `{rel.as_posix()}` | {info} | `{digest[:12]}` | {s['note']} |")
    return rows


def word_registered():
    if sys.platform != "win32":
        return False
    import winreg
    try:
        clsid = winreg.QueryValue(winreg.HKEY_CLASSES_ROOT, r"Word.Application\CLSID")
        command = winreg.QueryValue(winreg.HKEY_CLASSES_ROOT, rf"CLSID\{clsid}\LocalServer32")
        exe = re.match(r'^"?(.+?\.exe)"?(?:\s|$)', command, re.IGNORECASE)
        return bool(exe and Path(exe[1]).is_file())
    except OSError:
        return False


def environment(cfg):
    yield f"Python {sys.version.split()[0]} · `{sys.executable}`"
    for pkg, module in [("Pillow", "PIL"), ("openpyxl", "openpyxl"), ("numpy", "numpy"),
                        ("ezdxf", "ezdxf"), ("pywin32", "win32com.client"), ("python-docx", "docx"),
                        ("xlrd", "xlrd"), ("PyMuPDF", "pymupdf"), ("openai", "openai"),
                        ("opencv-python-headless", "cv2"), ("rapidocr", "rapidocr"),
                        ("paddleocr", "paddleocr"), ("pdfplumber", "pdfplumber")]:
        try:
            mod = importlib.import_module(module)
            v = getattr(mod, "__version__", None) or version(pkg)
            yield f"{module} {v} · 可导入"
        except Exception as exc:
            yield f"{module} · 未通过导入或版本检查（{exc}）"
    yield "Word COM · " + ("已注册且程序存在" if word_registered() else "未确认")
    yield "ODA File Converter · " + ("程序存在" if Path(cfg["oda"]).is_file() else "未找到程序")
    yield "Ollama · " + (shutil.which("ollama") or "当前 PATH 未找到")


def run(config, ocr_python=None):
    cfg, root, out = locations(config)
    rows = inventory(cfg, root)
    deps = list(environment(cfg))
    if ocr_python:
        probe = Path(__file__).with_name("check_ocr_env.py")
        result = subprocess.run([ocr_python, "-I", "-B", "-X", "utf8", probe],
                                check=True, stdout=subprocess.PIPE, encoding="utf-8", timeout=90)
        deps.append("独立 OCR 环境 · " + result.stdout.strip())
    print(*deps, sep="\n")
    report = "\n".join([
        "# S0.1 本机样本清单", "", f"原件根目录 `{root}`", "", f"输出目录 `{out}`", "",
        f"已核验 {len(rows)} 个原件。版本列只显示前 12 位，完整 SHA-256 见配置。表名匹配仅用于定位。",
        "", "| 编号 | 相对路径 | 文件检查 | 版本 | 选样说明 |", "|---|---|---|---|---|",
        *rows, "", "## 本机依赖", "", "模块列表对应主解释器，独立 OCR 环境另列。未启动 Word 或 CAD，未调用 API。",
        "", *("- " + line for line in deps), ""
    ])
    out.mkdir(parents=True, exist_ok=True)
    target = out / "inventory.md"
    with NamedTemporaryFile(dir=out, mode="w", encoding="utf-8", delete=False) as tmp:
        tmp.write(report)
    try:
        os.replace(tmp.name, target)
    finally:
        Path(tmp.name).unlink(missing_ok=True)
    print(f"PASS · {len(rows)} 个原件 · {target}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT)
    parser.add_argument("--ocr-python", type=Path, help="独立 OCR 解释器，指定后额外检查模型加载")
    try:
        args = parser.parse_args()
        run(args.config, args.ocr_python)
    except (ValueError, KeyError, OSError, subprocess.SubprocessError) as error:
        parser.exit(1, f"FAIL · {error}\n")
