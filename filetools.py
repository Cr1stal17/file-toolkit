#!/usr/bin/env python3
"""
File tools / Файловые утилиты: duplicates, bulk rename, converter, folder monitor.

  python filetools.py dupes   FOLDER [--photos] [--move-to FOLDER] [--report dupes.csv]
  python filetools.py rename  FOLDER --template "Trip_{n:03}" [--sort date] [--yes]
  python filetools.py undo    FOLDER
  python filetools.py convert FILES_OR_FOLDER --to pdf|docx|txt|png|jpg|webp|csv|xlsx [--out FOLDER] [--merge]
  python filetools.py watch   FOLDER [--sort] [--run "command {file}"] [--tg-token .. --tg-chat ..]
"""
import argparse
import csv
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import threading
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import i18n
from i18n import _

IMG_EXT = {".jpg", ".jpeg", ".png", ".bmp", ".gif", ".webp", ".tif", ".tiff"}
UNDO_FILE = ".rename_undo.json"
STOP = threading.Event()  # set() stops folder monitoring (used by the GUI)


def files_in(folder: Path, recursive=True):
    it = folder.rglob("*") if recursive else folder.iterdir()
    return [p for p in it if p.is_file() and not p.name.startswith(".")]


def unique_path(p: Path) -> Path:
    i, out = 1, p
    while out.exists():
        out = p.with_name(f"{p.stem} ({i}){p.suffix}"); i += 1
    return out


def need_folder(s) -> Path:
    p = Path(s).expanduser().resolve()
    if not p.is_dir():
        sys.exit(_("common.no_folder", path=p))
    return p


def pymupdf():
    try:
        import pymupdf as m
    except ImportError:
        import fitz as m
    return m


# ======================= DUPLICATES =======================
def file_hash(p: Path, limit=None) -> str:
    h = hashlib.blake2b(digest_size=20)
    with open(p, "rb") as f:
        if limit:
            h.update(f.read(limit))
        else:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
    return h.hexdigest()


def exact_dupes(files):
    """size -> hash of first 64 KB -> full hash. Fast even for many thousands of files."""
    by_size = defaultdict(list)
    for f in files:
        try:
            by_size[f.stat().st_size].append(f)
        except OSError:
            pass
    groups = []
    for size, same in by_size.items():
        if len(same) < 2 or size == 0:
            continue
        stage = [same]
        for limit in (65536, None):
            nxt = []
            for grp in stage:
                buckets = defaultdict(list)
                for f in grp:
                    try:
                        buckets[file_hash(f, limit)].append(f)
                    except OSError:
                        pass
                nxt += [b for b in buckets.values() if len(b) > 1]
            stage = nxt
        groups += stage
    return groups


def dhash(p: Path, size=8) -> int:
    from PIL import Image, ImageOps
    with Image.open(p) as im:
        im = ImageOps.exif_transpose(im).convert("L").resize((size + 1, size), Image.LANCZOS)
        px = im.tobytes()  # one byte per pixel in L mode
    bits = 0
    for r in range(size):
        for c in range(size):
            bits = (bits << 1) | (px[r * (size + 1) + c] > px[r * (size + 1) + c + 1])
    return bits


def similar_photos(files, threshold):
    """Same shot saved in a different size, quality or format."""
    hashes = []
    for f in files:
        if f.suffix.lower() in IMG_EXT:
            try:
                hashes.append((f, dhash(f)))
            except Exception:
                pass
    parent = list(range(len(hashes)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]; i = parent[i]
        return i
    for i in range(len(hashes)):
        for j in range(i + 1, len(hashes)):
            if bin(hashes[i][1] ^ hashes[j][1]).count("1") <= threshold:
                parent[find(i)] = find(j)
    groups = defaultdict(list)
    for i, (f, _h) in enumerate(hashes):
        groups[find(i)].append(f)
    return [g for g in groups.values() if len(g) > 1]


# Names that copies get in Windows, macOS, Linux and phones: "x (2)", "x - Copy", "x - копия", "Copy of x", "x copy 3"
COPY_NAME = re.compile(r"(\s*\(\d{1,3}\)$)|(\s*[-–—_]\s*(copy|копия|копія|kopie|copia|copie)(\s*\(?\d+\)?)?$)"
                       r"|(^(copy of|копия|kopie von|copia de|copie de)\s)|(\s(copy|копия)(\s\d+)?$)", re.I)


def looks_like_copy(p: Path) -> bool:
    return bool(COPY_NAME.search(p.stem))


def keep_choice(group, photos: bool) -> Path:
    """
    Which file of a duplicate group stays:
      photos: highest resolution first; then
      a name that does not look like a copy, the oldest file, the shortest name.
    """
    def key(f):
        try:
            mtime = f.stat().st_mtime
        except OSError:
            mtime = float("inf")
        base = (looks_like_copy(f), mtime, len(f.name), f.name.lower())
        return ((-pixels(f), -f.stat().st_size) + base) if photos else base
    return min(group, key=key)


def pixels(p: Path) -> int:
    try:
        from PIL import Image
        with Image.open(p) as im:
            return im.width * im.height
    except Exception:
        return 0


def cmd_dupes(a):
    root = need_folder(a.folder)
    files = files_in(root)
    mv = Path(a.move_to).expanduser().resolve() if a.move_to else None
    if mv:
        files = [f for f in files if mv not in f.parents]
    print(_("ft.scanning", n=len(files), what=_("ft.what_photos" if a.photos else "ft.what_files")))
    groups = similar_photos(files, a.threshold) if a.photos else exact_dupes(files)
    if not groups:
        return print(_("ft.no_dupes"))

    rows, wasted = [], 0
    keep_w, dup_w = _("ft.keep"), _("ft.dup")
    for gi, g in enumerate(groups, 1):
        keep = keep_choice(g, a.photos)
        print("\n" + _("ft.group", n=gi))
        for f in sorted(g, key=lambda f: f != keep):
            is_keep = f == keep
            print(f"  [{keep_w if is_keep else dup_w}] {f.relative_to(root)}  ({i18n.human(f.stat().st_size)})")
            rows.append([gi, keep_w if is_keep else dup_w, str(f), f.stat().st_size, is_keep])
            if not is_keep:
                wasted += f.stat().st_size
    print("\n" + _("ft.dupe_total", g=len(groups), n=sum(len(g) - 1 for g in groups), size=i18n.human(wasted)))

    if a.report:
        with open(a.report, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.writer(fh, delimiter=";")
            w.writerow([_("ft.r_group"), _("ft.r_status"), _("ft.r_path"), _("ft.r_size")])
            w.writerows(r[:4] for r in rows)
        print(_("ft.report_saved", path=a.report))
    if mv:
        n = 0
        for _g, _s, path, _sz, is_keep in rows:
            if not is_keep:
                src = Path(path)
                tgt = unique_path(mv / src.relative_to(root))
                tgt.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(src), str(tgt)); n += 1
        print(_("ft.moved_dupes", n=n, path=mv))


# ======================= RENAME =======================
def photo_date(p: Path) -> datetime:
    if p.suffix.lower() in {".jpg", ".jpeg", ".tif", ".tiff"}:
        try:
            from PIL import Image
            with Image.open(p) as im:
                ex = im.getexif()
                raw = ex.get_ifd(0x8769).get(36867) or ex.get(306)
                if raw:
                    return datetime.strptime(str(raw)[:19], "%Y:%m:%d %H:%M:%S")
        except Exception:
            pass
    return datetime.fromtimestamp(p.stat().st_mtime)


YES = {"y", "yes", "д", "да", "j", "ja", "s", "si", "sí", "o", "oui", "т", "так"}


def cmd_rename(a):
    root = need_folder(a.folder)
    files = [f for f in files_in(root, recursive=False) if f.name != UNDO_FILE]
    if a.filter:
        files = [f for f in files if re.search(a.filter, f.name, re.I)]
    if a.ext:
        exts = {("." + e.lstrip(".")).lower() for e in a.ext}
        files = [f for f in files if f.suffix.lower() in exts]
    files.sort(key={"name": lambda f: f.name.lower(), "date": photo_date, "size": lambda f: f.stat().st_size}[a.sort])
    if not files:
        return print(_("ft.no_match"))
    if not (a.template or a.find or a.case):
        sys.exit(_("ft.need_rule"))

    plan = []
    for n, f in enumerate(files, a.start):
        name = re.sub(a.find, a.replace or "", f.stem) if a.find else f.stem
        if a.template:
            try:
                new = a.template.format(n=n, name=name, ext=f.suffix.lower(), date=photo_date(f),
                                        parent=f.parent.name, orig=f.stem)
            except (KeyError, ValueError, IndexError) as e:
                sys.exit(_("ft.bad_template", err=e))
            if not Path(new).suffix or "{ext}" not in a.template and Path(new).suffix.lower() != f.suffix.lower():
                new += f.suffix
        else:
            new = name + f.suffix
        stem, suf = Path(new).stem, Path(new).suffix
        if a.case == "lower":
            new = new.lower()
        elif a.case == "upper":
            new = stem.upper() + suf.lower()
        elif a.case == "title":
            new = stem.title() + suf.lower()
        new = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", new).strip().rstrip(".")  # Windows-safe
        if new and new != f.name:
            plan.append((f, root / new))

    targets = [t.name.lower() for _f, t in plan]  # Windows/macOS: case-insensitive names
    clash = {t for t in targets if targets.count(t) > 1}
    if clash:
        sys.exit(_("ft.clash", name=next(iter(clash))))

    for f, t in plan[:15]:
        print(f"  {f.name}  →  {t.name}")
    if len(plan) > 15:
        print("  " + _("ft.and_more", n=len(plan) - 15))
    print("\n" + _("ft.will_rename", n=len(plan)))
    if not plan or a.dry_run:
        return
    if not a.yes and input(_("ft.confirm") + " ").strip().lower() not in YES:
        return print(_("ft.cancelled"))

    # two passes via temporary names: avoids clashes like a→b, b→a
    tmp = []
    for i, (f, t) in enumerate(plan):
        tp = f.with_name(f".__tmp_{i}_{os.getpid()}{f.suffix}")
        f.rename(tp); tmp.append((tp, t, f))
    log = []
    for tp, t, orig in tmp:
        final = unique_path(t)
        tp.rename(final)
        log.append({"from": str(orig), "to": str(final)})
    (root / UNDO_FILE).write_text(json.dumps(log, ensure_ascii=False, indent=1), encoding="utf-8")
    print(_("ft.renamed", cmd=f'python filetools.py undo "{root}"'))


def cmd_undo(a):
    root = need_folder(a.folder)
    lf = root / UNDO_FILE
    if not lf.exists():
        sys.exit(_("ft.no_undo"))
    log = json.loads(lf.read_text(encoding="utf-8"))
    tmp = []
    for i, m in enumerate(log):
        cur = Path(m["to"])
        if cur.exists():
            tp = cur.with_name(f".__undo_{i}{cur.suffix}"); cur.rename(tp); tmp.append((tp, Path(m["from"])))
    for tp, orig in tmp:
        tp.rename(unique_path(orig))
    lf.unlink()
    print(_("ft.undone", n=len(tmp)))


# ======================= CONVERTER =======================
def soffice():
    for c in ["soffice", "libreoffice",
              r"C:\Program Files\LibreOffice\program\soffice.exe",
              r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
              "/Applications/LibreOffice.app/Contents/MacOS/soffice"]:
        found = shutil.which(c) or (c if Path(c).exists() else None)
        if found:
            return found
    return None


def office_convert(src: Path, fmt: str, out: Path) -> Path:
    if fmt == "pdf" and src.suffix.lower() in {".docx", ".doc"} and sys.platform in ("win32", "darwin"):
        try:  # via installed Microsoft Word
            from docx2pdf import convert
            dst = unique_path(out / (src.stem + ".pdf")); convert(str(src), str(dst)); return dst
        except Exception:
            pass
    exe = soffice()
    if not exe:
        raise RuntimeError(_("ft.need_office"))
    subprocess.run([exe, "--headless", "--convert-to", fmt, "--outdir", str(out), str(src)],
                   check=True, capture_output=True, timeout=300)
    res = out / f"{src.stem}.{fmt}"
    if not res.exists():
        raise RuntimeError(_("ft.office_failed"))
    return res


def convert_one(src: Path, to: str, out: Path, a) -> list:
    ext = src.suffix.lower()
    out.mkdir(parents=True, exist_ok=True)
    dst = unique_path(out / f"{src.stem}.{to}")

    if ext in IMG_EXT and to in {"jpg", "jpeg", "png", "webp", "bmp", "tiff", "gif"}:
        from PIL import Image, ImageOps
        with Image.open(src) as im:
            im = ImageOps.exif_transpose(im)
            if a.max_size:
                im.thumbnail((a.max_size, a.max_size))
            if to in {"jpg", "jpeg", "bmp"} and im.mode not in ("RGB", "L"):
                im = im.convert("RGBA")
                bg = Image.new("RGB", im.size, "white"); bg.paste(im, mask=im.split()[-1]); im = bg
            im.save(dst, quality=a.quality)
        return [dst]
    if ext in IMG_EXT and to == "pdf":
        from PIL import Image, ImageOps
        with Image.open(src) as im:
            ImageOps.exif_transpose(im).convert("RGB").save(dst)
        return [dst]
    if ext == ".pdf" and to in {"png", "jpg", "jpeg"}:
        doc, res = pymupdf().open(src), []
        for i, page in enumerate(doc, 1):
            p = unique_path(out / f"{src.stem}_p{i:03}.{to}")
            page.get_pixmap(dpi=a.dpi).save(p); res.append(p)
        return res
    if ext == ".pdf" and to == "txt":
        dst.write_text("\n\n".join(p.get_text() for p in pymupdf().open(src)), encoding="utf-8")
        return [dst]
    if ext == ".pdf" and to == "docx":
        from pdf2docx import Converter
        cv = Converter(str(src)); cv.convert(str(dst)); cv.close()
        return [dst]
    if ext == ".docx" and to == "txt":
        import docx
        dst.write_text("\n".join(p.text for p in docx.Document(src).paragraphs), encoding="utf-8")
        return [dst]
    if ext in {".xlsx", ".xls"} and to == "csv":
        import pandas as pd
        res = []
        for sheet, df in pd.read_excel(src, sheet_name=None).items():
            p = unique_path(out / f"{src.stem}_{sheet}.csv")
            df.to_csv(p, index=False, sep=";", encoding="utf-8-sig"); res.append(p)
        return res
    if ext == ".csv" and to == "xlsx":
        import pandas as pd
        df = None
        for enc in ("utf-8-sig", "cp1251", "latin-1"):
            try:
                df = pd.read_csv(src, sep=None, engine="python", encoding=enc); break
            except UnicodeDecodeError:
                continue
        df.to_excel(dst, index=False)
        return [dst]
    if ext in {".docx", ".doc", ".odt", ".rtf", ".xlsx", ".xls", ".ods", ".pptx", ".ppt", ".odp", ".txt"} \
            and to in {"pdf", "docx", "odt", "xlsx", "ods", "pptx"}:
        return [office_convert(src, to, out)]
    raise ValueError(_("ft.cant_convert", src=ext, dst=to))


def merge_pdf(srcs, a):
    """Join images and PDFs into a single PDF."""
    from PIL import Image, ImageOps
    import io
    m = pymupdf()
    out = Path(a.out or ".").expanduser(); out.mkdir(parents=True, exist_ok=True)
    doc = m.open()
    for s in sorted(srcs, key=lambda p: p.name.lower()):
        if s.suffix.lower() == ".pdf":
            doc.insert_pdf(m.open(s))
        elif s.suffix.lower() in IMG_EXT:
            buf = io.BytesIO()
            with Image.open(s) as im:
                ImageOps.exif_transpose(im).convert("RGB").save(buf, "PDF")
            doc.insert_pdf(m.open(stream=buf.getvalue(), filetype="pdf"))
    if doc.page_count == 0:
        sys.exit(_("ft.no_match"))
    dst = unique_path(out / f"{_('ft.merged_name')}.pdf")
    doc.save(dst)
    print(_("ft.merged", path=dst, n=doc.page_count))


def cmd_convert(a):
    to = a.to.lower().lstrip(".")
    srcs = []
    for i in a.inputs:
        p = Path(i).expanduser()
        srcs += files_in(p, recursive=False) if p.is_dir() else [p]
    srcs = [s for s in srcs if s.exists()]
    if a.merge and to == "pdf":
        return merge_pdf(srcs, a)
    srcs = [s for s in srcs if s.suffix.lower() != "." + to]
    ok = bad = 0
    for s in srcs:
        out = Path(a.out).expanduser() if a.out else s.parent
        try:
            res = convert_one(s, to, out, a)
            ok += 1
            print(f"  ✓ {s.name} → {', '.join(r.name for r in res[:3])}{' …' if len(res) > 3 else ''}")
        except Exception as e:
            bad += 1
            print(f"  ✗ {s.name}: {e}")
    print("\n" + _("ft.conv_done", ok=ok, bad=bad))


# ======================= MONITOR =======================
SORT_MAP = {"cat.images": IMG_EXT | {".heic", ".svg"}, "cat.video": {".mp4", ".mov", ".avi", ".mkv", ".webm"},
            "cat.music": {".mp3", ".wav", ".flac", ".m4a", ".ogg"},
            "cat.docs": {".pdf", ".doc", ".docx", ".txt", ".rtf", ".odt"},
            "cat.sheets": {".xls", ".xlsx", ".csv", ".ods"}, "cat.archives": {".zip", ".rar", ".7z", ".tar", ".gz"},
            "cat.programs": {".exe", ".msi", ".dmg", ".pkg", ".deb"}}
TEMP_EXT = {".part", ".crdownload", ".tmp", ".download", ".partial"}


def snapshot(root: Path, recursive: bool, skip: set):
    res = {}
    for p in (root.rglob("*") if recursive else root.iterdir()):
        try:
            if p.is_file() and not p.name.startswith((".", "~$")) and p.suffix.lower() not in TEMP_EXT and p not in skip:
                st = p.stat(); res[p] = (st.st_size, st.st_mtime)
        except OSError:
            pass
    return res


def log_line(logf, text):
    line = f"{datetime.now():%Y-%m-%d %H:%M:%S}  {text}"
    print(line)
    with open(logf, "a", encoding="utf-8") as fh:
        fh.write(line + "\n")


def handle_new(p: Path, root: Path, a, logf):
    size = i18n.human(p.stat().st_size)
    log_line(logf, _("ft.w_new", name=p.relative_to(root), size=size))
    i18n.telegram(a.tg_token, a.tg_chat, "📄 " + _("ft.w_tg", folder=root.name, name=p.name, size=size))
    target = p
    if a.sort:
        cat = next((_(k) for k, e in SORT_MAP.items() if p.suffix.lower() in e), _("cat.other"))
        target = unique_path(root / cat / p.name)
        target.parent.mkdir(exist_ok=True)
        shutil.move(str(p), str(target))
        log_line(logf, "  → " + _("ft.w_moved", cat=cat))
    if a.run:
        quoted = subprocess.list2cmdline([str(target)]) if os.name == "nt" else shlex.quote(str(target))
        r = subprocess.run(a.run.replace("{file}", quoted), shell=True, capture_output=True)
        log_line(logf, "  → " + _("ft.w_cmd", code=r.returncode))
    return target


def cmd_watch(a):
    root = need_folder(a.folder)
    logf = Path(a.log).expanduser().resolve() if a.log else root / "watch.log"
    pattern = re.compile(a.pattern, re.I) if a.pattern else None
    print(_("ft.w_start", path=root, sec=a.interval, log=logf))
    recursive = a.recursive or a.sort  # with --sort, files land in subfolders: don't report them twice
    known = snapshot(root, recursive, {logf})
    pending = {}  # wait until the file has finished copying (size stops changing)
    try:
        while not i18n.wait_or_stop(a.interval, STOP):
            now = snapshot(root, recursive, {logf})
            fresh = set()  # files created/moved during this pass (not in `now` yet)
            for p, sig in now.items():
                if p in known:
                    continue
                if (pattern and not pattern.search(p.name)) or (a.sort and not a.recursive and p.parent != root):
                    known[p] = sig; continue
                if pending.get(p) != sig:
                    pending[p] = sig; continue
                pending.pop(p, None)
                try:
                    t = handle_new(p, root, a, logf)
                except OSError as e:
                    log_line(logf, f"  ✗ {p.name}: {e}")
                    t = p
                known[t] = sig
                fresh.add(t)
            for p in list(known):
                if p not in now and p not in fresh:
                    if a.deleted and p.parent.exists():
                        log_line(logf, _("ft.w_deleted", name=p.name))
                    known.pop(p)
            for p in list(pending):
                if p not in now:
                    pending.pop(p)
    except KeyboardInterrupt:
        print("\n" + _("common.stopped"))


# ======================= CLI =======================
def main():
    ap = argparse.ArgumentParser(description=_("ft.desc"))
    i18n.add_lang_arg(ap)
    sub = ap.add_subparsers(dest="cmd", required=True, metavar="dupes|rename|undo|convert|watch")

    d = sub.add_parser("dupes", help=_("ft.h_dupes"), description=_("ft.h_dupes"))
    d.add_argument("folder", help=_("ft.h_folder"))
    d.add_argument("--photos", action="store_true", help=_("ft.h_photos"))
    d.add_argument("--threshold", type=int, default=5, help=_("ft.h_threshold"))
    d.add_argument("--report", help=_("ft.h_report"))
    d.add_argument("--move-to", help=_("ft.h_move_to"))
    d.set_defaults(func=cmd_dupes)

    r = sub.add_parser("rename", help=_("ft.h_rename"), description=_("ft.h_rename_desc"))
    r.add_argument("folder", help=_("ft.h_folder"))
    r.add_argument("--template", "-t", help=_("ft.h_template"))
    r.add_argument("--find", help=_("ft.h_find"))
    r.add_argument("--replace", help=_("ft.h_replace"))
    r.add_argument("--case", choices=["lower", "upper", "title"], help=_("ft.h_case"))
    r.add_argument("--sort", choices=["name", "date", "size"], default="name", help=_("ft.h_sort"))
    r.add_argument("--start", type=int, default=1, help=_("ft.h_start"))
    r.add_argument("--filter", help=_("ft.h_filter"))
    r.add_argument("--ext", nargs="*", help=_("ft.h_ext"))
    r.add_argument("--dry-run", action="store_true", help=_("ft.h_dry"))
    r.add_argument("--yes", "-y", action="store_true", help=_("ft.h_yes"))
    r.set_defaults(func=cmd_rename)

    u = sub.add_parser("undo", help=_("ft.h_undo"), description=_("ft.h_undo"))
    u.add_argument("folder", help=_("ft.h_folder"))
    u.set_defaults(func=cmd_undo)

    c = sub.add_parser("convert", help=_("ft.h_convert"), description=_("ft.h_convert"))
    c.add_argument("inputs", nargs="+", help=_("ft.h_inputs"))
    c.add_argument("--to", required=True, help=_("ft.h_to"))
    c.add_argument("--out", help=_("ft.h_out"))
    c.add_argument("--merge", action="store_true", help=_("ft.h_merge"))
    c.add_argument("--quality", type=int, default=90, help=_("ft.h_quality"))
    c.add_argument("--max-size", type=int, help=_("ft.h_max_size"))
    c.add_argument("--dpi", type=int, default=150, help=_("ft.h_dpi"))
    c.set_defaults(func=cmd_convert)

    w = sub.add_parser("watch", help=_("ft.h_watch"), description=_("ft.h_watch"))
    w.add_argument("folder", help=_("ft.h_folder"))
    w.add_argument("--interval", type=float, default=2, help=_("ft.h_interval"))
    w.add_argument("--recursive", action="store_true", help=_("ft.h_recursive"))
    w.add_argument("--pattern", help=_("ft.h_pattern"))
    w.add_argument("--sort", action="store_true", help=_("ft.h_wsort"))
    w.add_argument("--run", help=_("ft.h_run"))
    w.add_argument("--deleted", action="store_true", help=_("ft.h_deleted"))
    w.add_argument("--log", help=_("ft.h_log"))
    w.add_argument("--tg-token", help=_("common.h_tg_token"))
    w.add_argument("--tg-chat", help=_("common.h_tg_chat"))
    w.set_defaults(func=cmd_watch)

    for p in (d, r, u, c, w):
        i18n.add_lang_arg(p, sub=True)
    a = ap.parse_args()
    if a.cmd == "watch":
        print(_("common.ctrl_c"))
    a.func(a)


if __name__ == "__main__":
    i18n.setup()
    main()
