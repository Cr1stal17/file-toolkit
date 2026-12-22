import threading
import time
from argparse import Namespace
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

import filetools


def picture(path, size=(400, 300), seed=1, fmt=None, mode="RGB"):
    im = Image.new(mode, size, (255, 255, 255, 0) if mode == "RGBA" else "white")
    d = ImageDraw.Draw(im)
    for i in range(0, size[0], 25):
        d.rectangle([i, 0, i + 12, size[1]], fill=((i * seed) % 255, 90, 200))
    d.ellipse([size[0] // 4, size[1] // 4, size[0] * 3 // 4, size[1] * 3 // 4], fill="orange")
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path, fmt)
    return path


def ns(**kw):
    base = dict(photos=False, threshold=5, report=None, move_to=None)
    base.update(kw)
    return Namespace(**base)


# ---------------- duplicates
def test_exact_duplicates(tmp_path, make_files):
    make_files(tmp_path, {"a.txt": "same" * 100, "sub/a2.txt": "same" * 100, "b.txt": "same" * 100,
                          "c.txt": "other", "empty1": "", "empty2": ""})
    groups = filetools.exact_dupes(filetools.files_in(tmp_path))
    assert len(groups) == 1 and len(groups[0]) == 3  # empty files are ignored


def smaller_copy(src, dst, size):
    with Image.open(src) as im:
        im.resize(size).save(dst)


def test_similar_photos(tmp_path):
    picture(tmp_path / "big.jpg", (800, 600))
    smaller_copy(tmp_path / "big.jpg", tmp_path / "small.png", (200, 150))  # same shot, other size and format
    picture(tmp_path / "different.jpg", seed=7, size=(800, 600))
    Image.new("RGB", (800, 600), "black").save(tmp_path / "black.jpg")
    groups = filetools.similar_photos(filetools.files_in(tmp_path), threshold=5)
    assert [sorted(p.name for p in g) for g in groups] == [["big.jpg", "small.png"]]


def test_move_duplicates_and_report(tmp_path, make_files):
    root = make_files(tmp_path / "data", {"a.txt": "x" * 50, "b.txt": "x" * 50, "keep.txt": "y"})
    report = tmp_path / "dupes.csv"
    filetools.cmd_dupes(ns(folder=str(root), move_to=str(tmp_path / "dups"), report=str(report)))
    assert len(list(root.glob("*.txt"))) == 2 and len(list((tmp_path / "dups").glob("*.txt"))) == 1
    assert report.read_text(encoding="utf-8-sig").count("\n") == 3


def test_photo_keeps_highest_resolution(tmp_path):
    picture(tmp_path / "big.png", (800, 600))
    smaller_copy(tmp_path / "big.png", tmp_path / "small.jpg", (200, 150))
    filetools.cmd_dupes(ns(folder=str(tmp_path), photos=True, move_to=str(tmp_path / "x")))
    assert (tmp_path / "big.png").exists() and not (tmp_path / "small.jpg").exists()


# ---------------- rename
def rn(folder, **kw):
    base = dict(folder=str(folder), template=None, find=None, replace=None, case=None, sort="name", start=1,
                filter=None, ext=None, dry_run=False, yes=True)
    base.update(kw)
    filetools.cmd_rename(Namespace(**base))


def names(folder):
    return sorted(p.name for p in Path(folder).iterdir() if not p.name.startswith("."))


def test_rename_template_and_undo(tmp_path, make_files):
    make_files(tmp_path, {"IMG_2.JPG": "", "IMG_1.jpg": "", "notes.txt": ""})
    rn(tmp_path, template="Trip_{n:03}", ext=["jpg"])
    assert names(tmp_path) == ["Trip_001.jpg", "Trip_002.JPG", "notes.txt"]
    filetools.cmd_undo(Namespace(folder=str(tmp_path)))
    assert names(tmp_path) == ["IMG_1.jpg", "IMG_2.JPG", "notes.txt"]


def test_rename_regex_and_case(tmp_path, make_files):
    make_files(tmp_path, {"IMG 001.JPG": "", "IMG_002.JPG": ""})
    rn(tmp_path, find=r"IMG[ _]", replace="Photo-", case="lower")
    assert names(tmp_path) == ["photo-001.jpg", "photo-002.jpg"]


def test_rename_swap_names_without_conflict(tmp_path, make_files):
    make_files(tmp_path, {"1.txt": "one", "2.txt": "two"})
    rn(tmp_path, template="{n}", start=1, sort="size")  # "one"/"two" same size: name order keeps them
    assert (tmp_path / "1.txt").read_text() in ("one", "two")
    assert len(names(tmp_path)) == 2


def test_rename_refuses_identical_names(tmp_path, make_files):
    make_files(tmp_path, {"a.txt": "", "b.txt": ""})
    with pytest.raises(SystemExit):
        rn(tmp_path, template="same")
    assert names(tmp_path) == ["a.txt", "b.txt"]


def test_rename_preview_changes_nothing(tmp_path, make_files):
    make_files(tmp_path, {"a.txt": ""})
    rn(tmp_path, template="b", dry_run=True)
    assert names(tmp_path) == ["a.txt"]


def test_rename_cleans_forbidden_characters(tmp_path, make_files):
    make_files(tmp_path, {"a.txt": ""})
    rn(tmp_path, template="what?is:this")
    assert names(tmp_path) == ["what_is_this.txt"]


def test_bad_template(tmp_path, make_files):
    make_files(tmp_path, {"a.txt": ""})
    with pytest.raises(SystemExit):
        rn(tmp_path, template="{unknown}")


# ---------------- convert
def conv(inputs, to, out, **kw):
    base = dict(inputs=[str(i) for i in inputs], to=to, out=str(out), merge=False, quality=85, max_size=None, dpi=72)
    base.update(kw)
    filetools.cmd_convert(Namespace(**base))


def test_images(tmp_path):
    src = picture(tmp_path / "a.png", (1000, 500), mode="RGBA")
    conv([src], "jpg", tmp_path / "out", max_size=200)
    with Image.open(tmp_path / "out" / "a.jpg") as im:
        assert im.size == (200, 100) and im.mode == "RGB"
    conv([src], "webp", tmp_path / "out")
    assert (tmp_path / "out" / "a.webp").exists()


def test_merge_images_and_pdf(tmp_path):
    pymupdf = filetools.pymupdf()
    a, b = picture(tmp_path / "1.jpg"), picture(tmp_path / "3.png")
    doc = pymupdf.open()
    doc.new_page()
    doc.new_page()
    doc.save(tmp_path / "2.pdf")
    conv([a, tmp_path / "2.pdf", b], "pdf", tmp_path / "out", merge=True)
    merged = next((tmp_path / "out").glob("*.pdf"))
    assert pymupdf.open(merged).page_count == 4


def test_pdf_to_images_and_text(tmp_path):
    pymupdf = filetools.pymupdf()
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "Hello PDF")
    doc.save(tmp_path / "t.pdf")
    conv([tmp_path / "t.pdf"], "png", tmp_path / "out")
    conv([tmp_path / "t.pdf"], "txt", tmp_path / "out")
    assert (tmp_path / "out" / "t_p001.png").exists()
    assert "Hello PDF" in (tmp_path / "out" / "t.txt").read_text(encoding="utf-8")


def test_excel_csv_round_trip(tmp_path):
    pd = pytest.importorskip("pandas")
    pd.DataFrame({"Name": ["Ann", "Борис"], "Sum": [1.5, 2]}).to_excel(tmp_path / "t.xlsx", index=False, sheet_name="S")
    conv([tmp_path / "t.xlsx"], "csv", tmp_path / "out")
    csv = tmp_path / "out" / "t_S.csv"
    assert "Борис" in csv.read_text(encoding="utf-8-sig")
    conv([csv], "xlsx", tmp_path / "back")
    assert pd.read_excel(tmp_path / "back" / "t_S.xlsx")["Name"].tolist() == ["Ann", "Борис"]


def test_docx_to_text(tmp_path):
    docx = pytest.importorskip("docx")
    d = docx.Document()
    d.add_paragraph("Привет, мир")
    d.save(tmp_path / "d.docx")
    conv([tmp_path / "d.docx"], "txt", tmp_path / "out")
    assert "Привет, мир" in (tmp_path / "out" / "d.txt").read_text(encoding="utf-8")


def test_unsupported_conversion(tmp_path, capsys):
    src = picture(tmp_path / "a.png")
    conv([src], "mp3", tmp_path / "out")
    assert "errors: 1" in capsys.readouterr().out


# ---------------- folder monitor
def test_watch_sorts_new_files_and_runs_command(tmp_path):
    folder = tmp_path / "in"
    folder.mkdir()
    marker = tmp_path / "ran.txt"
    import sys
    cmd = f'"{sys.executable}" -c "open(r\'{marker}\', \'w\').write(\'ok\')" {{file}}'
    a = Namespace(folder=str(folder), interval=0.2, recursive=False, pattern=None, sort=True, run=cmd, deleted=True,
                  log=None, tg_token=None, tg_chat=None)
    filetools.STOP.clear()
    t = threading.Thread(target=filetools.cmd_watch, args=(a,), daemon=True)
    t.start()
    time.sleep(0.6)
    (folder / "report.pdf").write_text("x")
    (folder / "download.crdownload").write_text("partial")  # ignored while downloading
    deadline = time.time() + 10
    while time.time() < deadline and not (folder / "Documents" / "report.pdf").exists():
        time.sleep(0.2)
    time.sleep(1)
    filetools.STOP.set()
    t.join(5)
    filetools.STOP.clear()
    assert (folder / "Documents" / "report.pdf").exists()
    assert marker.read_text() == "ok"
    log = (folder / "watch.log").read_text(encoding="utf-8")
    assert "New file: report.pdf" in log and "Deleted" not in log
    assert (folder / "download.crdownload").exists()


@pytest.mark.parametrize("name,copy", [
    ("IMG_1 (2).jpg", True), ("IMG_1 - Copy.jpg", True), ("IMG_1 - копия.jpg", True), ("Copy of IMG_1.jpg", True),
    ("IMG_1 copy 3.jpg", True), ("IMG_20181117_182707.jpg", False), ("Report (final).pdf", False),
    ("Trip (2018).jpg", False),
])
def test_copy_names(name, copy):
    assert filetools.looks_like_copy(Path(name)) is copy


def test_original_is_kept_not_the_copy(tmp_path, make_files):
    import os
    make_files(tmp_path, {"IMG_0001 (2).jpg": "same" * 50, "IMG_0001.jpg": "same" * 50, "IMG_0001 - копия.jpg": "same" * 50})
    for f in tmp_path.iterdir():  # Windows copies keep the modification time of the original
        os.utime(f, (1_600_000_000, 1_600_000_000))
    filetools.cmd_dupes(ns(folder=str(tmp_path), move_to=str(tmp_path / "dups")))
    assert names(tmp_path) == ["IMG_0001.jpg", "dups"]
