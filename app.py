#!/usr/bin/env python3
"""FileToolkit — window app: duplicates, bulk rename, converter, folder monitor. Command-line: filetools.py"""
import tkinter as tk
from argparse import Namespace
from tkinter import filedialog

import customtkinter as ctk

import background
import filetools
from gui_common import ToolPage, open_path, run_app
from i18n import _

UPDATE_REPO = "Cr1stal17/file-toolkit"  # where new versions are published (GitHub Releases)
APP_NAME, VERSION = "FileToolkit", "1.6.0"


class DupesPage(ToolPage):
    nav_key = "nav_dupes"

    def build(self):
        self.folder = self.path_row(_("gui.folder_source"))
        (self.photos,) = self.checks_row([(_("gui.photos"), False)])
        r = self.next_row()
        self.label(_("gui.threshold"), r)
        f = ctk.CTkFrame(self.form, fg_color="transparent")
        f.grid(row=r, column=1, sticky="w")
        self.thr = tk.IntVar(value=5)
        lbl = ctk.CTkLabel(f, text="5", width=30)
        ctk.CTkSlider(f, from_=0, to=12, number_of_steps=12, variable=self.thr,
                      command=lambda v: lbl.configure(text=str(int(v)))).pack(side="left")
        lbl.pack(side="left", padx=8)
        self.move_to = self.path_row(_("gui.move_to_opt"))
        self.button(_("gui.find"), lambda: self.go(False))
        self.button(_("gui.find_move"), lambda: self.go(True))
        self.button(_("gui.save_csv"), self.csv, color="secondary")

    def ns(self, move=False, report=None):
        return Namespace(folder=self.folder.get(), photos=self.photos.get(), threshold=int(self.thr.get()),
                         report=report, move_to=self.move_to.get().strip() if move else None)

    def go(self, move):
        if not self.need_dir(self.folder.get()):
            return
        if move:
            if not self.move_to.get().strip():
                return self.error(_("gui.need_move_to"))
            if not self.ask(_("gui.confirm_move", path=self.move_to.get())):
                return
        a = self.ns(move)
        self.run(lambda: filetools.cmd_dupes(a), _("gui.find_move") if move else _("gui.find"))

    def csv(self):
        if not self.need_dir(self.folder.get()):
            return
        p = filedialog.asksaveasfilename(parent=self, defaultextension=".csv", filetypes=[("CSV", "*.csv")],
                                         initialfile="duplicates.csv")
        if p:
            a = self.ns(report=p)
            self.run(lambda: filetools.cmd_dupes(a), _("gui.save_csv"), done=lambda r: open_path(p))


class RenamePage(ToolPage):
    nav_key = "nav_rename"

    def build(self):
        self.folder = self.path_row(_("gui.folder_source"))
        self.template = self.entry_row(_("gui.template"), hint="Photo_{n:03}")
        self.hint_row(_("gui.template_hint"))
        self.find = self.entry_row(_("gui.find_text"))
        self.replace = self.entry_row(_("gui.replace_with"))
        self.case = self.options_row(_("gui.case"), {"": _("gui.case_none"), "lower": "abc", "upper": "ABC",
                                                     "title": "Abc"}, "")
        self.sort = self.options_row(_("gui.sort_by"), {"name": _("gui.sort_name"), "date": _("gui.sort_date"),
                                                        "size": _("gui.sort_size")}, "name")
        self.start = self.entry_row(_("gui.start_num"), "1", width=100)
        self.ext = self.entry_row(_("gui.ext_filter"), hint="jpg png")
        self.button(_("gui.preview"), lambda: self.go(True))
        self.button(_("gui.do_rename"), lambda: self.go(False))
        self.button(_("gui.undo"), self.undo, color="secondary")

    def go(self, dry):
        if not self.need_dir(self.folder.get()):
            return
        try:
            start = int(self.start.get() or 1)
        except ValueError:
            return self.error(_("gui.bad_number"))
        if not dry and not self.ask(_("gui.confirm_rename")):
            return
        a = Namespace(folder=self.folder.get(), template=self.template.get().strip() or None,
                      find=self.find.get() or None, replace=self.replace.get(), case=self.case() or None,
                      sort=self.sort(), start=start, filter=None, ext=self.ext.get().split() or None,
                      dry_run=dry, yes=True)
        self.run(lambda: filetools.cmd_rename(a), _("gui.preview") if dry else _("gui.do_rename"))

    def undo(self):
        if self.need_dir(self.folder.get()):
            a = Namespace(folder=self.folder.get())
            self.run(lambda: filetools.cmd_undo(a), _("gui.undo"))


class ConvertPage(ToolPage):
    nav_key = "nav_convert"
    FORMATS = ["pdf", "docx", "txt", "png", "jpg", "webp", "csv", "xlsx"]

    def build(self):
        self.files = self.files_row()
        r = self.next_row()
        self.label(_("gui.target"), r)
        self.to = ctk.CTkSegmentedButton(self.form, values=self.FORMATS)
        self.to.set("pdf")
        self.to.grid(row=r, column=1, sticky="w", pady=5)
        self.out = self.path_row(_("gui.out_folder_opt"))
        self.quality = self.entry_row(_("gui.quality"), "90", width=100)
        self.max_size = self.entry_row(_("gui.max_size"), "", width=100, hint="1920")
        (self.merge,) = self.checks_row([(_("gui.merge"), False)])
        self.hint_row(_("gui.convert_hint"))
        self.button(_("gui.convert"), self.go)

    def go(self):
        if not self.files:
            return self.info(_("gui.add_files_first"))
        try:
            q = int(self.quality.get() or 90)
            ms = int(self.max_size.get()) if self.max_size.get().strip() else None
        except ValueError:
            return self.error(_("gui.bad_number"))
        a = Namespace(inputs=list(self.files), to=self.to.get(), out=self.out.get().strip() or None,
                      merge=self.merge.get(), quality=q, max_size=ms, dpi=150)
        self.run(lambda: filetools.cmd_convert(a), _("gui.convert"))


class MonitorPage(ToolPage):
    nav_key = "nav_monitor"

    def build(self):
        self.folder = self.path_row(_("gui.folder_source"))
        self.pattern = self.entry_row(_("gui.pattern"), hint=r"\.pdf$")
        self.cmd = self.entry_row(_("gui.run_cmd"), hint="python process.py {file}")
        self.sort, self.rec, self.deleted = self.checks_row([(_("gui.sort_new"), False), (_("gui.recursive"), False),
                                                             (_("gui.log_deleted"), False)])
        self.hint_row(_("gui.monitor_hint"))
        self.b_start = self.button(_("gui.start"), self.start)
        self.b_stop = self.button(_("gui.stop"), self.stop, color="danger")
        self.b_stop.configure(state="disabled")
        self.button(_("gui.open_folder"), lambda: self.need_dir(self.folder.get()) and open_path(self.folder.get()),
                    color="secondary")

    def start(self):
        if not self.need_dir(self.folder.get()):
            return
        tok, chat = self.app.tg()
        a = Namespace(folder=self.folder.get(), interval=2.0, recursive=self.rec.get(),
                      pattern=self.pattern.get().strip() or None, sort=self.sort.get(),
                      run=self.cmd.get().strip() or None, deleted=self.deleted.get(), log=None,
                      tg_token=tok, tg_chat=chat)
        filetools.STOP.clear()
        self.run(lambda: filetools.cmd_watch(a), _("gui.start"))

    def stop(self):
        filetools.STOP.set()
        self.write(_("gui.stopping") + "\n")

    def on_busy(self, busy):
        self.b_stop.configure(state="normal" if busy else "disabled")
        self.b_start.configure(state="disabled" if busy else "normal")


def setup(app):
    def mon_text():
        page = app.pages.get("monitor")
        return _("gui.tray_watch_stop") if page is not None and page.busy() else _("gui.tray_watch_open")

    def mon_action():
        page = app.pages["monitor"]
        if page.busy():
            page.stop()
        else:
            app.show_window()
            app.show("monitor")
    background.setup(app, items=[(mon_text, mon_action)])


def settings_extra(page):
    background.settings_section(page, with_autostart=False)


KW = dict(app_name=APP_NAME, version=VERSION, update_repo=UPDATE_REPO, accent=("#7b61ff", "#6a50ea", "#ffffff"), telegram=True, stop_events=[filetools.STOP], size="1100x800",
          pages=[("dupes", DupesPage, "🔍"), ("rename", RenamePage, "✏️"),
                 ("convert", ConvertPage, "🔄"), ("monitor", MonitorPage, "👁")],
          setup=setup, close_hook=background.close_hook, settings_extra=settings_extra)


if __name__ == "__main__":
    run_app(single_instance=True, **KW)
