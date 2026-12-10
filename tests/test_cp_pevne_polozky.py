"""Pevné položky B2C cenovky z CRM (Backup / HUS) v rozpise „Z čoho sa cena skladá“.
Beží bez pytestu: `python3 tests/test_cp_pevne_polozky.py` (treba openpyxl kvôli importu generate_cp).
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from generate_cp_html import priprav_bom_rozpis  # noqa: E402

fails = []


def check(name, cond, detail=""):
    print(("OK   " if cond else "FAIL ") + name, detail)
    if not cond:
        fails.append(name)


BOM = [
    {"sku": "PAN-002", "name": "Panel LONGi", "qty": 10, "unit": "ks", "total": 1000},
    {"sku": "PRC-INST-5", "name": "Balík inštalácie 5 kW (Solar Services)", "qty": 1, "unit": "ks", "total": 500},
]
BACKUP = {"sku": "PRC-BACKUP", "name": "Backup / Zálohovanie okruhov", "qty": 1, "unit": "kpl", "total": 227.64, "fixed": True, "price_with_vat": 280}
HUS = {"sku": "PRC-HUS", "name": "Vybudovanie hl. uzemňovacej svorky", "qty": 1, "unit": "kpl", "total": 284.55, "fixed": True, "price_with_vat": 350}


def eur(s):
    return float(s.replace(" €", "").replace(" ", "").replace(",", "."))


# 1) bez pevných položiek = pôvodné správanie (škálovanie celého BOM)
r = priprav_bom_rozpis(BOM, 1800.0, 2214.0)
check("bez pevných: súčet = cena bez DPH", abs(eur(r["material_spolu_eur"]) + eur(r["praca_spolu_eur"]) - 1800.0) < 0.005)
check("bez pevných: žiadny riadok s cenou s DPH", all(not row["s_dph_eur"] for row in r["material"] + r["praca"]))

# 2) iba HUS: riadok v „Práca a služby“, presný názov, 1 kpl, 350 € s DPH, neškálovaný
cena_s = 2214.0 + 350.0
cena_bez = cena_s / 1.23
r = priprav_bom_rozpis(BOM + [HUS], cena_bez, cena_s)
hus = [row for row in r["praca"] if row["name"] == "Vybudovanie hl. uzemňovacej svorky"]
check("HUS v Práca a služby práve raz", len(hus) == 1)
check("HUS nie je v materiáli", not any("uzemňovacej" in row["name"] for row in r["material"]))
check("HUS 1 kpl", hus and hus[0]["qty_txt"] == "1 kpl", hus and hus[0]["qty_txt"])
check("HUS 350 € s DPH", hus and hus[0]["s_dph_eur"] == "350,00 €", hus and hus[0]["s_dph_eur"])
check("HUS bez DPH neškálované 284,55 €", hus and hus[0]["total_eur"] == "284,55 €", hus and hus[0]["total_eur"])
check("iba HUS: súčet = cena bez DPH", abs(eur(r["material_spolu_eur"]) + eur(r["praca_spolu_eur"]) - round(cena_bez, 2)) < 0.005)
check("iba HUS: Backup nie je", not any("Zálohovanie" in row["name"] for row in r["praca"]))
check("balík inštalácie stále ako „Práca“", any(row["name"] == "Práca" for row in r["praca"]))

# 3) obe: obe v Práca a služby, systém sa škáluje len na zvyšok
cena_s = 2214.0 + 630.0
r = priprav_bom_rozpis(BOM + [BACKUP, HUS], cena_s / 1.23, cena_s)
mena = [row["name"] for row in r["praca"]]
check("obe v Práca a služby", mena.count("Backup / Zálohovanie okruhov") == 1 and mena.count("Vybudovanie hl. uzemňovacej svorky") == 1)
bk = [row for row in r["praca"] if row["name"] == "Backup / Zálohovanie okruhov"][0]
check("Backup 1 kpl, 280 € s DPH, 227,64 € bez DPH", (bk["qty_txt"], bk["s_dph_eur"], bk["total_eur"]) == ("1 kpl", "280,00 €", "227,64 €"))
mat = sum(eur(row["total_eur"]) for row in r["material"])
check("materiál = (cena bez DPH − pevné) × podiel", abs(mat - (cena_s / 1.23 - 227.64 - 284.55) * 1000 / 1500) < 0.02, mat)

# 4) šablóna vypíše cenu s DPH pri riadku a skupinu „Práca a služby“
tpl = open(os.path.join(ROOT, "cp_template.html"), encoding="utf8").read()
check("šablóna: skupina Práca a služby", '<tr class="group"><td colspan="3">Práca a služby</td></tr>' in tpl)
check("šablóna: cena s DPH pri pevnej položke", tpl.count("{{ i.s_dph_eur }} s DPH") == 2)

sys.exit(1 if fails else 0)
