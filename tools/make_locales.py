import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from make_locales_de import DE
from make_locales_en import EN
from make_locales_inv import INV_DE, INV_EN
from make_locales_fld import FLD_DE, FLD_EN
DE = {**DE, **INV_DE, **FLD_DE}
EN = {**EN, **INV_EN, **FLD_EN}
out = Path(__file__).resolve().parent.parent / "sortybox" / "locales"
out.mkdir(exist_ok=True)
for name, d in (("de", DE), ("en", EN)):
    (out / f"{name}.json").write_text(json.dumps(d, ensure_ascii=False, indent=1, sort_keys=True), "utf-8")
print(len(DE), len(EN), "missing in en:", sorted(set(DE) - set(EN)), "missing in de:", sorted(set(EN) - set(DE)))
