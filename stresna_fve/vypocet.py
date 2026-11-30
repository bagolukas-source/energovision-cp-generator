"""Výpočet rozpočtu strešnej FVE z cenníka (prenos jadra EPC enginu, bez vstupov/výstupov do súborov).

`rozpocet(vstup)` vráti riadky rozpočtu okrem technológie (moduly, striedače, optimizéry, monitoring, PD, PBS,
dispečing) — tú dodáva jadro kalkulačky z katalógu výrobcu. Vzorce a ceny sú v `cennik_stresna_fve.json`.
"""
import json
import math
import os
from decimal import Decimal, ROUND_HALF_UP

from . import navrh

_TU = os.path.dirname(os.path.abspath(__file__))
_D2 = Decimal("0.01")
_CENNIK = None

# položky cenníka, ktoré v kalkulačke dodáva jadro z katalógu výrobcu a z pásmových pravidiel
TECH_KODY = ("MOD-01", "INV-01", "INV-02", "MON-01", "MON-02", "MER-01", "PB-01", "IN-01")

# kód položky → kategória riadka v kalkulačke (predvolene podľa kapitoly)
_KAT_KAPITOLA = {"1": "Panely", "2": "Striedače", "3": "Konštrukcia", "4": "Vodiče", "5": "Vodiče", "6": "Meranie",
                 "7": "Uzemnenie a pospájanie", "8": "Požiarna bezpečnosť", "9": "Montáž", "10": "Montáž",
                 "11": "Inžiniering", "12": "Skúšky a revízie"}
KATEGORIE = {"DC-07": "Rozvádzač", "AC-02": "Rozvádzač", "AC-08": "Rozvádzač", "DC-04": "Káblové žľaby",
             "DC-05": "Káblové žľaby", "DC-06": "Káblové žľaby", "AC-10": "Káblové žľaby", "MTZ-05": "Spotrebný materiál"}

PRIRAZKA_ROZVADZAC_DC = 0.243   # ako v cenníku enginu: 745 / 599,96 a 1 630 / 1 311,05


def r2(x):
    return float(Decimal(repr(float(x))).quantize(_D2, rounding=ROUND_HALF_UP))


def krat(q, p):
    return float((Decimal(repr(float(q))) * Decimal(repr(float(p)))).quantize(_D2, rounding=ROUND_HALF_UP))


def obch(x):
    """Obchodné zaokrúhlenie jednotkovej ceny: ≥10 tis. na 50, ≥1 tis. na 10, ≥100 na 1, ≥10 na 0,10, inak na cent."""
    k = 50 if x >= 10000 else 10 if x >= 1000 else 1 if x >= 100 else 0.1 if x >= 10 else 0.01
    return r2(round(x / k) * k)


def nacitaj_cennik() -> dict:
    global _CENNIK
    if _CENNIK is None:
        with open(os.path.join(_TU, "cennik_stresna_fve.json"), encoding="utf-8") as f:
            _CENNIK = json.load(f)
    return _CENNIK


_BEZP = {"round": round, "ceil": math.ceil, "floor": math.floor, "max": max, "min": min, "abs": abs, "True": True, "False": False,
         "rozv_fve": navrh.rozv_fve_cena,
         "prierez_kabla": lambda kw, dl, ul="vzduch": navrh.navrh_kabel_striedac(kw, dl, ul)[0],
         "paralely_vyvodu": lambda kw, dl, ul="zem": navrh.navrh_vyvod(kw, dl, ul)[0]}


def _vyraz(v, P):
    # výrazy sú z vlastného cenníka v repozitári (nie z požiadavky); builtins sú vypnuté
    return v if isinstance(v, (int, float, bool)) else eval(str(v), {"__builtins__": {}}, {**_BEZP, **P})


class ChybaVstupu(ValueError):
    pass


def _premenne(vstup: dict, C: dict):
    n_modulov = int(vstup["n_modulov"])
    wp = float(vstup["wp"])
    n_str = int(vstup["n_striedacov"])
    kw_ac = float(vstup["kw_ac"])
    kw_s = float(vstup.get("kw_striedac") or (kw_ac / n_str if n_str else 0))
    opt = bool(vstup.get("optimizery"))
    mno = int(vstup.get("modulov_na_optimizer") or 1)
    if n_modulov <= 0 or wp <= 0 or n_str <= 0 or kw_ac <= 0:
        raise ChybaVstupu("Presný rozpočet potrebuje počet modulov, výkon modulu a zostavu striedačov.")
    P = {"n_modulov": n_modulov, "wp": wp, "kwp": n_modulov * wp / 1000.0, "n_striedacov": n_str, "kw_ac": kw_ac,
         "optimizery": opt, "modulov_na_optimizer": mno if opt else 1, "kw_striedac": kw_s,
         "n_stringov_navrh": round(n_modulov / 22), "_stringy": None}
    limit = vstup.get("limit_opt") or (navrh.limit_merc(kw_s) if opt else None)
    if opt and limit:
        P["_stringy"] = navrh.stringy(n_modulov, n_str, None, wp, mno, tuple(limit), kw_s)
        P["n_stringov_navrh"] = sum(len(x["stringy_opt"]) for x in P["_stringy"][0])
    P["_limit_opt"] = tuple(limit) if limit else None
    zad = dict(vstup.get("vstupy") or {})
    zname = [d[0] for d in C["predvolene"]]
    nezn = sorted(set(zad) - set(zname))
    if nezn:
        raise ChybaVstupu("Neznáme vstupy presného rozpočtu: %s." % ", ".join(nezn))
    odhady = []
    ac_s = ("ac_150_m", "ac_185_m", "ac_240_m")
    if set(ac_s) & set(zad):
        zad = {**{k: 0 for k in ac_s}, **zad}
    for meno, expr, je_odhad, popis in C["predvolene"]:
        if meno in zad:
            P[meno] = zad[meno]
        else:
            P[meno] = _vyraz(expr, P)
            if je_odhad:
                odhady.append(dict(meno=meno, hodnota=P[meno], popis=popis))
    return P, odhady


def _cena(it, P):
    odh = bool(it.get("odhad"))
    zdroj = it.get("zdroj", "")
    if "stupne" in it:
        st = next(t for t in it["stupne"] if t["do"] is None or P[it["podla"]] <= t["do"])
        nak, pre = st.get("nakup"), st.get("predaj")
        odh = bool(st.get("odhad", odh))
        zdroj = st.get("zdroj", zdroj)
    elif "nakup_vzorec" in it:
        nak = r2(_vyraz(it["nakup_vzorec"], P))
        pre = r2(_vyraz(it["predaj_vzorec"], P)) if "predaj_vzorec" in it else obch(nak * (1 + it["prirazka"]))
    else:
        nak, pre = it.get("nakup"), it.get("predaj")
    return nak, pre, zdroj, odh


def _stringov_na_striedac(P) -> list:
    """Počet stringov pod každým striedačom: z návrhu podľa limitov, inak rovnomerne zo zadaného počtu."""
    n = int(P["n_striedacov"])
    st = P.get("_stringy")
    if st and sum(len(x["stringy_opt"]) for x in st[0]) == int(P["n_stringov"]):
        return [len(x["stringy_opt"]) for x in st[0]]
    spolu = max(n, int(math.ceil(P["n_stringov"])))
    zakl, zv = divmod(spolu, n)
    return [zakl + 1] * zv + [zakl] * (n - zv)


def _kontrola(P, Q) -> list:
    """Orientačná technická kontrola stringov a AC káblov → varovania (úroveň, druh, správa)."""
    N = []
    lim = P.get("_limit_opt")
    if P["optimizery"] and lim:
        mn, mx, pmax, _ = lim
        n_opt = math.ceil(P["n_modulov"] / P["modulov_na_optimizer"])
        priem = n_opt / P["n_stringov"] if P["n_stringov"] else 0
        if not mn <= priem <= mx or priem * P["modulov_na_optimizer"] * P["wp"] > pmax:
            N.append(("warning", "stringy_limit",
                      "Stringy: %d stringov = priemerne %.1f optimizéra (%.1f kW) na string, limit optimizéra je %d–%d a %.0f kW — "
                      "návrh podľa limitov: %d stringov." % (P["n_stringov"], priem, priem * P["modulov_na_optimizer"] * P["wp"] / 1000,
                                                             mn, mx, pmax / 1000, P["n_stringov_navrh"])))
        if P["_stringy"] and P["_stringy"][1]:
            N.append(("warning", "stringy_limit", "Stringy: " + "; ".join(P["_stringy"][1])))
    i_inv = P["kw_striedac"] * 1000 / (math.sqrt(3) * 400)
    n = P["n_striedacov"]
    for kod, pr in (("AC-01", 150), ("AC-09", 185), ("AC-11", 240)):
        if Q.get(kod):
            dl = (Q.get("AC-01", 0) + Q.get("AC-09", 0) + Q.get("AC-11", 0)) / n
            k = navrh.kabel_ac("Al", pr, dl, i_inv, i_inv, "vzduch", 0.8)
            if not (k["ok_prud"] and k["ok_du"]):
                N.append(("warning", "kabel_striedac",
                          "Kábel striedač → rozvádzač 3×%d Al pri priemernej dĺžke %.0f m: zaťažiteľnosť %.0f A proti %.0f A, "
                          "úbytok %.2f %% (hranica 1,5 %%) — zváž väčší prierez alebo kratšiu trasu." % (pr, dl, k["iz"], i_inv, k["du_pct"])))
    if Q.get("AC-03"):
        np_ = P["n_paralel"]
        i = P["kw_ac"] * 1000 / (math.sqrt(3) * 400)
        ul = P.get("vyvod_ulozenie", "zem")
        k = navrh.kabel_ac("Al", 240, Q["AC-03"] / np_, i, i, ul, navrh.KZ_ZEM.get(np_, 0.58) if ul == "zem" else 0.8, np_)
        if not (k["ok_prud"] and k["ok_du"]):
            N.append(("warning", "kabel_vyvod",
                      "Vývod rozvádzač FVE → rozvodňa: %d× 3×240 Al unesie %.0f A, výkon %g kW dáva %.0f A (úbytok %.2f %%) — "
                      "rieš prípojnicami, viacerými rozvádzačmi alebo skrátením trasy." % (np_, k["iz"], P["kw_ac"], i, k["du_pct"])))
    return N


def rozpocet(vstup: dict, cennik: dict = None) -> dict:
    """Riadky presného rozpočtu strešnej FVE (bez technológie z katalógu výrobcu).

    vstup: n_modulov, wp, n_striedacov, kw_ac, kw_striedac, optimizery, modulov_na_optimizer, limit_opt (voliteľné),
           vstupy {konstrukcia, dl_striedac_m, dl_rozvodna_m, vyvod_ulozenie, n_stringov, fasada_m, povolenie, …}.
    """
    C = cennik or nacitaj_cennik()
    P, odhady = _premenne(vstup, C)
    zadane = set((vstup.get("vstupy") or {}).keys())
    riadky = []
    for it in C["polozky"]:
        kod = it["kod"]
        if kod in TECH_KODY or it.get("z"):
            continue
        if "ak" in it and not _vyraz(it["ak"], P):
            continue
        q = _vyraz(it["mn"], P)
        if not q:
            continue
        nak, pre, zdroj, odh = _cena(it, P)
        if nak is None or pre is None:
            raise ChybaVstupu("%s: cenník nemá cenu pre tento rozsah." % kod)
        kus = None
        if kod == "DC-07":   # rozvádzač DC po prvkoch podľa počtu stringov pod každým striedačom
            ks = [navrh.rozvadzac_dc(s) for s in _stringov_na_striedac(P)]
            nak = r2(sum(k.spolu for k in ks) / len(ks))
            pre = obch(nak * (1 + PRIRAZKA_ROZVADZAC_DC))
            najv = max(ks, key=lambda k: k.spolu)
            kus = najv.polozky()
            odh = najv.odhad / najv.spolu > 0.5
            zdroj = "kusovník po prvkoch (Hagard −35 %%); stringov na striedač: %s" % ", ".join(str(s) for s in sorted(set(_stringov_na_striedac(P))))
        elif kod == "AC-02" and P["kw_ac"] <= 1000:
            k = navrh.rozvadzac_fve(P["kw_ac"], P["n_striedacov"])
            kus = k.polozky()
            odh = k.odhad / k.spolu > 0.5
        riadky.append(dict(kod=kod, kap=str(it["kap"]), kategoria=KATEGORIE.get(kod) or _KAT_KAPITOLA.get(str(it["kap"]), "Ostatné"),
                           nazov=it.get("nazov_zakaznik") or it.get("nazov"), mn=q, mj=it["mj"], nakup=nak, predaj=pre,
                           nakup_c=krat(q, nak), predaj_c=krat(q, pre), zdroj=zdroj, odhad=odh, kusovnik=kus))
    Q = {r["kod"]: r["mn"] for r in riadky}
    varovania = _kontrola(P, Q)
    if not {"nn_m", "ac_150_m", "ac_185_m", "ac_240_m"} & zadane:
        chyba = [d for d in ("dl_striedac_m", "dl_rozvodna_m") if d not in zadane]
        if chyba:
            varovania.append(("warning", "dlzky_tras",
                              "Dĺžky káblových trás nie sú zadané (%s) — počítam so 100 m; prierez a počet káblov sú orientačné. "
                              "Zadaj dĺžky z dispozície alebo obhliadky." % ", ".join(
                                  "striedač → rozvádzač" if d == "dl_striedac_m" else "rozvádzač → rozvodňa" for d in chyba)))
    S = C["strazcovia"]
    mont = sum(r["predaj_c"] for r in riadky if r["kap"] == "9") / P["kwp"]
    strop = _vyraz(S["montaz_predaj_max_kwp"], P)
    if mont > strop + 0.05:
        varovania.append(("warning", "montaz_strop", "Montáž spolu %.1f €/kWp v predaji — strop je %.0f €/kWp." % (mont, strop)))
    stringy = None
    if P.get("_stringy"):
        stringy = [dict(striedac=x["striedac"], moduly=x["stringy_mod"], optimizery=x["stringy_opt"], kwp=round(x["kwp"], 2),
                        dc_ac=round(x["dc_ac"], 3)) for x in P["_stringy"][0]]
    return dict(P={k: v for k, v in P.items() if not k.startswith("_")}, riadky=riadky, odhady=odhady, varovania=varovania,
                stringy=stringy, strazcovia=dict(S), verzia_cennika=C.get("verzia"))


def na_ciel_marzu(polozky: list, ciel_pct: float, min_prirazka: float = 0.03):
    """Škáluje prirážky všetkých položiek rovnakým násobkom f tak, aby marža z predaja sadla na cieľ.

    polozky: [{cost, price0, qty}] (jednotkové ceny). Vráti (f, [nová jednotková cena]). Rozdiely prirážok medzi položkami
    ostávajú, ceny sa obchodne zaokrúhlia a žiadna neklesne pod nákup × (1 + min_prirazka)."""
    def ceny(f):
        von = []
        for p in polozky:
            c, p0 = float(p["cost"]), float(p["price0"])
            von.append(max(obch(c + f * (p0 - c)), r2(math.ceil(c * (1 + min_prirazka) * 100) / 100)) if c > 0 else p0)
        return von

    def marza(f):
        cs = ceny(f)
        predaj = sum(krat(p["qty"], c) for p, c in zip(polozky, cs))
        nakup = sum(krat(p["qty"], p["cost"]) for p in polozky)
        return (predaj - nakup) / predaj * 100 if predaj > 0 else 0.0

    lo, hi = 0.0, 8.0
    for _ in range(60):
        mid = (lo + hi) / 2
        if marza(mid) < ciel_pct:
            lo = mid
        else:
            hi = mid
    f = lo if abs(marza(lo) - ciel_pct) <= abs(marza(hi) - ciel_pct) else hi
    return f, ceny(f)
