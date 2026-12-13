"""Laufprotokoll: jede Aktion wird VOR und NACH dem Ausfuehren aufgeschrieben (absturzsicher)."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from .. import paths
from .models import Plan


def _atomic_write(path: Path, text: str) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


class RunStore:
    def __init__(self, run_id: str, base: Path | None = None):
        self.run_id = run_id
        self.dir = (base or paths.runs_dir()) / run_id
        self.plan_file = self.dir / "plan.json"
        self.journal_file = self.dir / "journal.jsonl"
        self.undo_file = self.dir / "undo.jsonl"
        self.meta_file = self.dir / "meta.json"
        self.report_file = self.dir / "report.json"

    # -- Anlegen / Laden
    def create(self, plan: Plan) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        self.save_plan(plan)
        self.set_meta(status="planned", created=plan.created, mode=plan.mode, verify_mode=plan.verify_mode)

    def exists(self) -> bool:
        return self.plan_file.exists()

    def save_plan(self, plan: Plan) -> None:
        _atomic_write(self.plan_file, json.dumps(plan.to_dict(), ensure_ascii=False))

    def load_plan(self) -> Plan:
        return Plan.from_dict(json.loads(self.plan_file.read_text("utf-8")))

    # -- Meta
    def meta(self) -> dict:
        try:
            return json.loads(self.meta_file.read_text("utf-8"))
        except (OSError, ValueError):
            return {}

    def set_meta(self, **kw) -> None:
        m = self.meta()
        m.update(kw)
        m["updated"] = time.time()
        self.dir.mkdir(parents=True, exist_ok=True)
        _atomic_write(self.meta_file, json.dumps(m, ensure_ascii=False))

    # -- Journal
    def append(self, entry: dict, undo: bool = False) -> None:
        entry = dict(entry, ts=time.time())
        f = self.undo_file if undo else self.journal_file
        self.dir.mkdir(parents=True, exist_ok=True)
        with open(f, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
            fh.flush()
            os.fsync(fh.fileno())

    def entries(self, undo: bool = False) -> list[dict]:
        f = self.undo_file if undo else self.journal_file
        out: list[dict] = []
        try:
            with open(f, "r", encoding="utf-8") as fh:
                for line in fh:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        out.append(json.loads(line))
                    except ValueError:
                        continue  # abgebrochene letzte Zeile
        except OSError:
            pass
        return out

    def state(self, undo: bool = False) -> dict[int, dict]:
        """Letzter Stand je Eintrag (seq): {'status': intent|done|failed, ...}"""
        st: dict[int, dict] = {}
        for e in self.entries(undo):
            if "seq" in e:
                cur = st.setdefault(e["seq"], {})
                cur.update({k: v for k, v in e.items()})
        return st


def list_runs(base: Path | None = None) -> list[dict]:
    """Alle bekannten Laeufe, neueste zuerst."""
    root = base or paths.runs_dir()
    out: list[dict] = []
    for d in sorted(root.iterdir(), reverse=True) if root.exists() else []:
        if d.is_dir() and (d / "meta.json").exists():
            s = RunStore(d.name, root)
            m = s.meta()
            m["run_id"] = d.name
            out.append(m)
    return out
