"""Presný rozpočet strešnej FVE v jadre B2B kalkulačky (presny_rozpocet, components_override, cenotvorba z cenníka).

Spustenie:  python3 -m unittest discover -s tests -p 'test_b2b*.py' -v
"""
import copy
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import b2b_calculator_v2 as eng  # noqa: E402
import stresna_fve as sf  # noqa: E402
from test_b2b_calculator_v2 import FakeSB, f0_rules, load_stacks  # noqa: E402

FIX = json.load(open(os.path.join(ROOT, "tests", "fixtures", "stresna_fve_zlate_pripady.json"), encoding="utf-8"))


def stacks_engine():
    """Huawei stack s technológiou a cenami cenníka enginu 2026-11-30c."""
    st = copy.deepcopy(load_stacks())
    hu = next(s for s in st if s["vendor_key"] == "huawei")
    hu["preferred_panels"] = [{"sku": "LONGI535", "name": "LONGi Hi-MO X10 535 Wp", "wp": 535, "cost": 64.2, "price_per_unit": 77.0},
                              {"sku": "LONGI550", "name": "LONGi Hi-MO X10 550 Wp", "wp": 550, "cost": 66.0, "price_per_unit": 79.16}]
    hu["inverters"] = [{"key": "sun5000_150k", "code": "HUA150", "name": "HUAWEI SUN5000-150K-MG0", "ac_kw": 150, "cost": 4680, "price": 5350},
                       {"key": "sun2000_50k", "code": "HUA50", "name": "HUAWEI SUN2000-50K-MC0", "ac_kw": 50, "cost": 1578.01, "price": 2071.13}]
    hu["optimizers"] = [{"key": "huawei_merc", "name": "HUAWEI MERC-1100W-P", "panels_per_unit": 2, "cost": 57.2, "price_per_panel": 73.9}]
    return st


KK = {"typ_strechy": "vychod_zapad", "vendor_stack": "huawei", "panel_sku": "LONGI535", "pocet_panelov": 947,
      "has_optimizery": True, "has_dc_rozvadzac": True, "distribucka": "ZSD", "vzdialenost_doprava": 120, "margin_pct": 22,
      "inverters_override": [{"key": "sun5000_150k", "qty": 3}],
      "presny_rozpocet": True,
      "presny": {"konstrukcia": "corab", "dl_striedac_m": 100, "dl_rozvodna_m": 100, "vyvod_ulozenie": "zem"}}


def calc(cfg=None, **over):
    c = copy.deepcopy(cfg if cfg is not None else KK)
    c.update(over)
    return eng.calculate_bom_v2(FakeSB(f0_rules(), stacks_engine()), c)


def stresna(res):
    return {i["rule_id"].split(".", 1)[1]: i for i in res["items"] if i["rule_id"].startswith("stresna.")}


class PresnyRozpocet(unittest.TestCase):
    def test_riadky_celkov_sa_zhoduju_s_enginom(self):
        res = calc()
        self.assertTrue(res["ok"])
        self.assertTrue(res["totals"]["presny_rozpocet"])
        nase = stresna(res)
        ocak = {r["kod"]: r for r in FIX["kk_507_corab"]["riadky"] if r["kod"] not in sf.TECH_KODY and r["mn"]}
        self.assertEqual(sorted(nase), sorted(ocak))
        for kod, e in ocak.items():
            if kod == "DC-07":
                continue
            self.assertAlmostEqual(nase[kod]["cost_per_unit"], e["nakup"], places=2, msg=kod)
            self.assertAlmostEqual(nase[kod]["price_per_unit"], e["predaj"], places=2, msg=kod)
            self.assertAlmostEqual(nase[kod]["total_price"], e["predaj_c"], places=2, msg=kod)

    def test_pausaly_na_kwp_su_prec(self):
        ids = [i["rule_id"] for i in calc()["items"]]
        for zakazane in ("konstrukcia.", "zatiaz.", "rozvadzac_dc", "rozvadzac.", "vodice.", "spotrebny.", "kablove_zlaby", "montaz.", "doprava."):
            self.assertFalse([r for r in ids if r == zakazane or r.startswith(zakazane)], zakazane)
        for ostava in ("panel.", "menic.", "optimizer.", "pd.", "dispecing."):
            self.assertTrue([r for r in ids if r.startswith(ostava)], ostava)

    def test_rozvadzac_dc_po_prvkoch(self):
        dc = stresna(calc())["DC-07"]
        self.assertEqual(dc["qty"], 3)
        self.assertAlmostEqual(dc["cost_per_unit"], 1321.66, places=2)   # 9 stringov na striedač 150 kW
        self.assertEqual(sum(p["mn"] for p in dc["kusovnik"] if "SPD DC" in p["popis"]), 9)

    def test_rozvadzac_ac_ma_kusovnik(self):
        ac = stresna(calc())["AC-02"]
        self.assertAlmostEqual(ac["cost_per_unit"], 6928.33, places=2)
        self.assertTrue(any("Hlavný istič" in p["popis"] for p in ac["kusovnik"]))

    def test_dlzky_tras_menia_kable(self):
        kratke = stresna(calc(presny={"konstrukcia": "corab", "dl_striedac_m": 40, "dl_rozvodna_m": 60, "vyvod_ulozenie": "vzduch"}))
        dlhe = stresna(calc())
        self.assertIn("AC-09", kratke)    # 40 m → 3×185
        self.assertIn("AC-11", dlhe)      # 100 m → 3×240
        self.assertLess(kratke["AC-03"]["qty"], dlhe["AC-03"]["qty"])

    def test_bez_dlzok_varuje(self):
        res = calc(presny={"konstrukcia": "novotegra"})
        self.assertTrue([w for w in res["warnings"] if w["kind"] == "dlzky_tras"])
        self.assertFalse([w for w in calc()["warnings"] if w["kind"] == "dlzky_tras"])

    def test_konstrukcia_novotegra_vs_corab(self):
        nov = stresna(calc(presny={"konstrukcia": "novotegra", "dl_striedac_m": 100, "dl_rozvodna_m": 100}))
        cor = stresna(calc())
        self.assertIn("KON-01", nov); self.assertNotIn("KON-04", nov)
        self.assertIn("KON-04", cor); self.assertNotIn("KON-01", cor)
        self.assertGreater(nov["KON-01"]["cost_per_unit"], cor["KON-04"]["cost_per_unit"])

    def test_stringy_vo_vystupe(self):
        res = calc()
        self.assertEqual(len(res["presny"]["stringy"]), 3)
        self.assertEqual(sum(len(s["optimizery"]) for s in res["presny"]["stringy"]), 27)

    def test_neplatny_vstup_sa_vynecha_s_varovanim(self):
        res = calc(presny={"konstrukcia": "drevo", "dl_striedac_m": 100, "dl_rozvodna_m": 100, "nieco": 5})
        self.assertTrue(res["ok"])
        w = [w for w in res["warnings"] if w["kind"] == "presny_vstup"]
        self.assertEqual(sorted(w[0]["items"]), ["konstrukcia", "nieco"])


class Cenotvorba(unittest.TestCase):
    def test_predaj_je_z_cennika_nie_z_marze(self):
        res = calc()
        panel = next(i for i in res["items"] if i["rule_id"].startswith("panel."))
        self.assertAlmostEqual(panel["price_per_unit"], 77.0)
        inv = next(i for i in res["items"] if i["rule_id"].startswith("menic."))
        self.assertAlmostEqual(inv["price_per_unit"], 5350.0)
        self.assertNotAlmostEqual(res["totals"]["margin_pct_effective"], 22.0, places=1)

    def test_marza_z_configu_nemeni_cennikove_ceny(self):
        a = calc(margin_pct=22)["totals"]["total_price"]
        b = calc(margin_pct=30)["totals"]["total_price"]
        self.assertLess(abs(a - b) / a, 0.03)   # líšiť sa smú len položky bez cenníkovej ceny

    def test_cielova_marza(self):
        for ciel in (19.0, 22.0, 25.0):
            res = calc(cielova_marza_pct=ciel)
            self.assertAlmostEqual(res["totals"]["margin_pct_effective"], ciel, delta=0.15)
            for it in res["items"]:
                self.assertGreaterEqual(it["price_per_unit"], it["cost_per_unit"] * 1.03 - 0.005, it["product_name"])

    def test_ziadne_interne_pole_vo_vystupe(self):
        for it in calc()["items"]:
            self.assertFalse([k for k in it if k.startswith("_")], it)


class Strazcovia(unittest.TestCase):
    def test_marza_pod_podlahou_je_chyba(self):
        res = calc(cielova_marza_pct=15)
        w = [w for w in res["warnings"] if w["kind"] == "marza_pod_podlahou"]
        self.assertEqual(w[0]["severity"], "error")

    def test_povolenie_pod_podlahu_zmeni_chybu_na_varovanie(self):
        res = calc(cielova_marza_pct=15, povol_pod_podlahu=True)
        w = [w for w in res["warnings"] if w["kind"] == "marza_pod_podlahou"]
        self.assertEqual(w[0]["severity"], "warning")

    def test_porovnanie_s_trhom(self):
        res = calc()
        self.assertIn("trh", res["presny"])
        self.assertGreater(res["presny"]["trh"]["oni_eur_kwp"], 500)


class Zaloha(unittest.TestCase):
    def test_iny_typ_strechy_ostava_pausalny(self):
        res = calc(typ_strechy="trapez")
        self.assertNotIn("presny_rozpocet", res["totals"])
        self.assertTrue([w for w in res["warnings"] if w["kind"] == "presny_nepodporovany"])
        self.assertTrue([i for i in res["items"] if i["rule_id"].startswith("montaz.")])

    def test_bez_priznaku_ako_doteraz(self):
        cfg = copy.deepcopy(KK); cfg.pop("presny_rozpocet"); cfg.pop("presny")
        res = calc(cfg)
        self.assertNotIn("presny", res)
        self.assertAlmostEqual(res["totals"]["margin_pct_effective"], 22.0, places=1)
        self.assertFalse([i for i in res["items"] if i["rule_id"].startswith("stresna.")])


class ComponentsOverride(unittest.TestCase):
    OV = [{"rule_id": "stresna.AC-02", "name": "Rozvádzač AC podľa konfigurátora", "qty": 1, "unit": "ks", "cost": 7100.0,
           "price": 8900.0, "kusovnik": [{"popis": "Istič MC3", "ks": 3, "cena": 500}]}]

    def test_nahradi_riadok_jadra(self):
        res = calc(components_override=self.OV)
        ac = [i for i in res["items"] if i["rule_id"] == "stresna.AC-02"]
        self.assertEqual(len(ac), 1)
        self.assertEqual(ac[0]["product_name"], "Rozvádzač AC podľa konfigurátora")
        self.assertAlmostEqual(ac[0]["cost_per_unit"], 7100.0)
        self.assertAlmostEqual(ac[0]["price_per_unit"], 8900.0)
        self.assertTrue(ac[0]["override"])

    def test_v_pausalnom_rezime_nahradi_pasmo_rozvadzaca(self):
        cfg = copy.deepcopy(KK); cfg.pop("presny_rozpocet"); cfg.pop("presny")
        cfg["components_override"] = [dict(self.OV[0], rule_id="rozvadzac")]
        res = calc(cfg)
        rz = [i for i in res["items"] if i["rule_id"].startswith("rozvadzac.")]
        self.assertEqual(len(rz), 1)
        self.assertAlmostEqual(rz[0]["cost_per_unit"], 7100.0)
        self.assertAlmostEqual(rz[0]["price_per_unit"], 8900.0)

    def test_neplatny_celok_sa_vynecha(self):
        res = calc(components_override=[{"rule_id": "stresna.AC-02", "name": "", "qty": 1, "cost": 5}])
        self.assertTrue([w for w in res["warnings"] if w["kind"] == "components_override_invalid"])
        self.assertAlmostEqual(stresna(res)["AC-02"]["cost_per_unit"], 6928.33, places=2)

    def test_pozicie_su_suvisle(self):
        res = calc(components_override=self.OV + [{"rule_id": "vlastny.x", "name": "Navyše", "qty": 2, "cost": 10, "price": 15}])
        self.assertEqual([i["position"] for i in res["items"]], list(range(1, len(res["items"]) + 1)))


if __name__ == "__main__":
    unittest.main()
