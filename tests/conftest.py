import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def pytest_configure(config):
    """Der Standard-Temp-Ordner liegt unter Windows (AppData) und macOS (/private/var) in einem Bereich, den SortyBox
    absichtlich schuetzt. Dann Testdaten in einen Ordner im Projekt legen."""
    import tempfile
    from sortybox.core.safety import protected_reason
    if not config.option.basetemp and protected_reason(tempfile.gettempdir()):
        config.option.basetemp = str(Path(__file__).resolve().parent.parent / ".testtmp")


@pytest.fixture(autouse=True)
def sortybox_home(tmp_path, monkeypatch):
    home = tmp_path / "_home"
    monkeypatch.setenv("SORTYBOX_HOME", str(home))
    return home


@pytest.fixture
def work(tmp_path):
    p = tmp_path / "work"
    p.mkdir()
    return p


def make_config(sources, dest_by_cat: dict, **kw):
    from sortybox.core.config import Config, default_category
    cfg = Config(sources=[str(s) for s in sources])
    for cat, dest in dest_by_cat.items():
        cc = default_category(cat)
        cc.enabled = True
        cc.dest_root = str(dest)
        cfg.categories[cat] = cc
    for k, v in kw.items():
        setattr(cfg, k, v)
    return cfg
