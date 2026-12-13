"""Gemeinsame Ablaeufe: endgueltiges Loeschen (zwei Abfragen), Rueckgaengig, Ordner oeffnen."""
from __future__ import annotations

import os

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox, QProgressDialog, QWidget

from ..core import trash, undo
from ..core.journal import RunStore
from ..i18n import tr, tr_msg
from .runner import TaskRunner
from .widgets import CountdownDialog

WAIT_SECONDS = 5


def fmt_size(n: int) -> str:
    v = float(n)
    for u in ("B", "KB", "MB", "GB", "TB"):
        if v < 1024 or u == "TB":
            return f"{v:.0f} {u}" if u == "B" else f"{v:.1f} {u}"
        v /= 1024
    return f"{n} B"


def open_folder(path: str) -> None:
    if os.path.isdir(path):
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))


def open_trash(store: RunStore, parent: QWidget | None = None) -> None:
    try:
        sm = trash.summary(store)
    except Exception:
        sm = None
    dirs = [d for d in (sm.trash_dirs if sm else []) if os.path.isdir(d)]
    if not dirs:
        QMessageBox.information(parent, tr("app_title"), tr("trash_empty"))
        return
    open_folder(dirs[0])


def final_delete_flow(store: RunStore, parent: QWidget | None = None, wait: int = WAIT_SECONDS, auto_skip_wait: bool = False,
                      on_done=None) -> dict | None:
    """Test-Hinweis -> Abfrage 1 -> Abfrage 2 -> loeschen. Jede Abfrage hat 'Abbrechen' als Standard und eine Wartezeit.
    auto_skip_wait ist nur fuer automatische Tests."""
    try:
        ticket = trash.begin_final_delete(store, wait=max(0.0, wait - 0.5))
    except trash.DeleteRefused:
        QMessageBox.information(parent, tr("app_title"), tr("trash_empty"))
        return None
    sm = ticket.summary
    details = "\n".join(p for p, _ in sm.files[:300])
    if len(sm.files) > 300:
        details += "\n" + tr("del_more", n=len(sm.files) - 300)
    d1 = CountdownDialog(tr("del1_title"), tr("del1_text", count=len(sm.files), size=fmt_size(sm.total_size)), tr("del1_confirm"),
                         wait, danger=False, details=details, parent=parent)
    if auto_skip_wait:
        d1.skip_wait()
    if d1.exec() != QDialog.DialogCode.Accepted:
        return None
    try:
        trash.confirm_stage(ticket, 1)
    except trash.DeleteRefused as e:
        QMessageBox.warning(parent, tr("app_title"), tr(e.key))
        return None
    d2 = CountdownDialog(tr("del2_title"), tr("del2_text", count=len(sm.files), size=fmt_size(sm.total_size)), tr("del2_confirm"),
                         wait, danger=True, parent=parent)
    if auto_skip_wait:
        d2.skip_wait()
    if d2.exec() != QDialog.DialogCode.Accepted:
        return None
    try:
        trash.confirm_stage(ticket, 2)
    except trash.DeleteRefused as e:
        QMessageBox.warning(parent, tr("app_title"), tr(e.key))
        return None
    res = _run_blocking(parent, tr("del_running"), lambda prog, cancel, pause: trash.final_delete(store, ticket, progress=lambda a, b, p: prog("del", a, b, p)))
    if res is None:
        return None
    txt = tr("del_done", n=res["deleted"], size=fmt_size(res["bytes"]))
    if res["failed"]:
        txt += "\n\n" + tr("del_failed", n=len(res["failed"])) + "\n" + "\n".join(tr_msg(f) for f in res["failed"][:10])
    QMessageBox.information(parent, tr("app_title"), txt)
    if on_done:
        on_done()
    return res


def undo_flow(store: RunStore, parent: QWidget | None = None, on_done=None, confirm: bool = True) -> dict | None:
    if confirm:
        r = QMessageBox.question(parent, tr("undo_title"), tr("undo_text"), QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel)
        if r != QMessageBox.Yes:
            return None
    res = _run_blocking(parent, tr("undo_running"), lambda prog, cancel, pause: undo.undo_run(store, cancel=cancel,
                                                                                                     progress=lambda a, b, p: prog("undo", a, b, p)))
    if res is None:
        return None
    txt = tr("undo_done", n=res["restored"], skipped=res["skipped"])
    problems = res["conflicts"] + res["failed"]
    if problems:
        txt += "\n\n" + tr("undo_problems", n=len(problems)) + "\n" + "\n".join(tr_msg(p) for p in problems[:10])
    if res["modified"]:
        txt += "\n\n" + tr("undo_modified_note", n=len(res["modified"]))
    QMessageBox.information(parent, tr("undo_title"), txt)
    if on_done:
        on_done()
    return res


def _run_blocking(parent, text: str, fn):
    """Fuehrt fn im Hintergrund aus und haelt die Oberflaeche mit einem Fortschrittsdialog am Leben."""
    runner = TaskRunner()
    dlg = QProgressDialog(text, tr("btn_cancel"), 0, 0, parent)
    dlg.setWindowTitle(tr("app_title"))
    dlg.setMinimumDuration(0)
    dlg.setModal(True)
    out: dict = {}

    def prog(stage, a, b, d):
        if b > 0:
            dlg.setMaximum(b)
            dlg.setValue(min(a, b))
        dlg.setLabelText(f"{text}\n{d[-80:]}")
    runner.progress.connect(prog)
    runner.finished.connect(lambda r: out.update(res=r, done=True))
    runner.failed.connect(lambda e: out.update(err=e, done=True))
    runner.cancelled.connect(lambda: out.update(done=True))
    dlg.canceled.connect(runner.request_cancel)
    runner.start(fn)
    dlg.show()
    app = QApplication.instance()
    while not out.get("done"):
        app.processEvents()
        import time
        time.sleep(0.01)
    dlg.close()
    if "err" in out:
        QMessageBox.warning(parent, tr("app_title"), f"{type(out['err']).__name__}: {out['err']}")
        return None
    return out.get("res")
