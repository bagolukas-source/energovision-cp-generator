"""Presný rozpočet strešnej FVE — zlaté prípady proti EPC enginu (cenník 2026-11-30c).

Očakávané riadky v tests/fixtures/stresna_fve_zlate_pripady.json vyrobil EPC engine (engine.spocitaj) 30. 11. 2026.
Spustenie:  python3 -m unittest tests.test_stresna_fve -v
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import stresna_fve as sf  # noqa: E402
from stresna_fve import navrh  # noqa: E402

FIX = json.load(open(os.path.join(ROOT, "tests", "fixtures", "stresna_fve_zlate_pripady.json"), encoding="utf-8"))
C = sf.nacitaj_cennik()


def vstup_z_pripadu(p):
    m = C["moduly"][p["modul"]]; s = C["striedace"][p["striedac"]]; o = C["optimizery"][s["optimizery"][0]]
    return dict(n_modulov=p["n_modulov"], wp=m["wp"], n_striedacov=p["n_striedacov"], kw_ac=p["n_striedacov"] * s["kw"],
                kw_striedac=s["kw"], optimizery=True, modulov_na_optimizer=o["modulov"], limit_opt=s["limit_opt"],
                vstupy=p["vstupy"])


class ZlatePripady(unittest.TestCase):
    def test_riadky_sa_zhoduju_s_enginom(self):
        for meno, pr in FIX.items():
            with self.subTest(pripad=meno):
                R = sf.rozpocet(vstup_z_pripadu(pr["projekt"]))
                nase = {r["kod"]: r for r in R["riadky"]}
                ocak = {r["kod"]: r for r in pr["riadky"] if r["kod"] not in sf.TECH_KODY and r["mn"]}   # alternatíva s množstvom 0 (interný rozpočet enginu) sa do kalkulačky nedáva
                self.assertEqual(sorted(nase), sorted(ocak))
                for kod, e in ocak.items():
                    if kod == "DC-07":
                        continue   # v kalkulačke po prvkoch podľa počtu stringov (test nižšie)
                    n = nase[kod]
                    self.assertAlmostEqual(n["mn"], e["mn"], places=6, msg=kod)
                    self.assertAlmostEqual(n["nakup"], e["nakup"], places=2, msg=kod)
                    self.assertAlmostEqual(n["predaj"], e["predaj"], places=2, msg=kod)
                    self.assertAlmostEqual(n["predaj_c"], e["predaj_c"], places=2, msg=kod)

    def test_premenne_ako_engine(self):
        for meno, pr in FIX.items():
            with self.subTest(pripad=meno):
                R = sf.rozpocet(vstup_z_pripadu(pr["projekt"]))
                for k in ("n_stringov", "prierez_striedac", "n_paralel", "nn_m", "ac_150_m", "ac_185_m", "ac_240_m", "ftp_m"):
                    self.assertEqual(R["P"][k], pr["P"][k], "%s %s" % (meno, k))


class RozvadzacDC(unittest.TestCase):
    def test_overene_kusovniky(self):
        self.assertEqual(navrh.rozvadzac_dc(4).spolu, 599.96)     # Gašparík, striedač 50 kW
        self.assertEqual(navrh.rozvadzac_dc(9).spolu, 1321.66)    # KK Group, striedač 150 kW

    def test_cena_rastie_so_stringmi(self):
        ceny = [navrh.rozvadzac_dc(n).spolu for n in range(1, 21)]
        self.assertEqual(ceny, sorted(ceny))

    def test_riadok_v_rozpocte(self):
        R = sf.rozpocet(vstup_z_pripadu(FIX["kk_507_corab"]["projekt"]))
        dc = next(r for r in R["riadky"] if r["kod"] == "DC-07")
        self.assertEqual(dc["mn"], 3)
        self.assertEqual(dc["nakup"], 1321.66)
        self.assertGreater(dc["predaj"], dc["nakup"] * 1.03)
        self.assertTrue(any("SPD DC" in p["popis"] for p in dc["kusovnik"]))


class RozvadzacAC(unittest.TestCase):
    def test_referencie(self):
        self.assertEqual(navrh.rozv_fve_cena(450, 3), 6928.33)
        self.assertEqual(navrh.rozv_fve_cena(200, 4), 4620.15)
        self.assertEqual(navrh.rozv_fve_cena(1000, 7), 12327.17)


class Kable(unittest.TestCase):
    def test_prierez_rastie_s_dlzkou(self):
        self.assertEqual(navrh.navrh_kabel_striedac(150, 40)[0], 185)
        self.assertEqual(navrh.navrh_kabel_striedac(150, 100)[0], 240)
        self.assertEqual(navrh.navrh_kabel_striedac(50, 40)[0], 150)

    def test_paralely_vyvodu(self):
        self.assertEqual(navrh.navrh_vyvod(450, 100, "zem")[0], 3)
        self.assertGreater(navrh.navrh_vyvod(450, 150, "zem")[0], 3)
        self.assertGreater(navrh.navrh_vyvod(1000, 100, "zem")[0], navrh.navrh_vyvod(450, 100, "zem")[0])

    def test_varovanie_bez_dlzok(self):
        R = sf.rozpocet(vstup_z_pripadu(FIX["stredna_800_predvolene"]["projekt"]))
        self.assertTrue(any(k == "dlzky_tras" for _, k, _ in R["varovania"]))
        R = sf.rozpocet(vstup_z_pripadu(FIX["kk_507_corab"]["projekt"]))
        self.assertFalse(any(k == "dlzky_tras" for _, k, _ in R["varovania"]))


class Vstupy(unittest.TestCase):
    def test_neznamy_vstup(self):
        v = vstup_z_pripadu(FIX["mala_107"]["projekt"]); v["vstupy"] = {"neexistuje": 1}
        with self.assertRaises(sf.vypocet.ChybaVstupu):
            sf.rozpocet(v)

    def test_bez_optimizerov(self):
        v = vstup_z_pripadu(FIX["mala_107"]["projekt"]); v["optimizery"] = False; v["limit_opt"] = None
        R = sf.rozpocet(v)
        self.assertEqual(R["P"]["n_stringov"], round(200 / 22))
        self.assertIsNone(R["stringy"])


class CielovaMarza(unittest.TestCase):
    def test_sadne_na_ciel(self):
        R = sf.rozpocet(vstup_z_pripadu(FIX["kk_507_corab"]["projekt"]))
        pol = [dict(cost=r["nakup"], price0=r["predaj"], qty=r["mn"]) for r in R["riadky"]]
        for ciel in (18.0, 22.0, 25.0):
            f, ceny = sf.na_ciel_marzu(pol, ciel)
            predaj = sum(p["qty"] * c for p, c in zip(pol, ceny)); nakup = sum(p["qty"] * p["cost"] for p in pol)
            self.assertAlmostEqual((predaj - nakup) / predaj * 100, ciel, delta=0.15)
            for p, c in zip(pol, ceny):
                self.assertGreaterEqual(c, p["cost"] * 1.03 - 0.005)


if __name__ == "__main__":
    unittest.main()
