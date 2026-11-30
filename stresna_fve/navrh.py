"""Technický návrh a kusovníky: stringy, rozvádzač DC, rozvádzač FVE (AC), AC káble.

Ceny prvkov: `hagard_ceny.json` (cena feedu × zľava), alebo ručná cena so zdrojom / ODHAD. Bez siete a bez DB.
"""
import json
import math
import os

_TU = os.path.dirname(os.path.abspath(__file__))
_FEED = None
SADZBA_PRACE = 25.0   # €/h nákladová sadzba vlastnej výroby rozvádzačov — ODHAD, kým ju nepotvrdí vedenie


def feed() -> dict:
    global _FEED
    if _FEED is None:
        with open(os.path.join(_TU, "hagard_ceny.json"), encoding="utf-8") as f:
            _FEED = json.load(f)
    return _FEED


def zlava() -> float:
    return float(feed()["_meta"]["zlava"])


# limity optimizéra MERC-1100/1300W-P (katalógový list 01-202411): min/max optimizérov v stringu, max W stringu,
# max rozdiel W medzi stringmi pod jedným striedačom
def limit_merc(kw_striedac: float):
    return (8, 20, 20000, 2000) if kw_striedac <= 60 else (12, 20, 20000, 2000)


def stringy(n_modulov, n_striedacov, stringov_na_striedac, wp, modulov_na_opt, limit, kw_ac):
    """Vráti (zoznam striedačov so stringmi, zoznam chýb); stringy čo najrovnomernejšie."""
    mn, mx, pmax, drozdiel = limit
    chyby = []
    n_opt = math.ceil(n_modulov / modulov_na_opt)
    if not stringov_na_striedac:   # najmenší počet stringov, ktorý splní limit optimizérov aj výkonu
        strop = min(mx, int(pmax // (modulov_na_opt * wp)))
        stringov_na_striedac = math.ceil(math.ceil(n_opt / n_striedacov) / strop)
    n_s = n_striedacov * stringov_na_striedac
    zakl, zv = divmod(n_opt, n_s)
    opt = [zakl + 1] * zv + [zakl] * (n_s - zv)
    inv = [[] for _ in range(n_striedacov)]
    for i, o in enumerate(opt):
        inv[i % n_striedacov].append(o)
    von = []
    for k, ss in enumerate(inv):
        kwp = sum(ss) * modulov_na_opt * wp / 1000.0
        von.append(dict(striedac=k + 1, stringy_opt=ss, stringy_mod=[o * modulov_na_opt for o in ss], kwp=kwp,
                        dc_ac=kwp / kw_ac if kw_ac else 0))
        for o in ss:
            p = o * modulov_na_opt * wp
            if not mn <= o <= mx:
                chyby.append("striedač %d: string s %d optimizérmi je mimo %d–%d" % (k + 1, o, mn, mx))
            if p > pmax:
                chyby.append("striedač %d: string %.2f kWp je nad %.0f kW" % (k + 1, p / 1000, pmax / 1000))
        if ss and (max(ss) - min(ss)) * modulov_na_opt * wp > drozdiel:
            chyby.append("striedač %d: rozdiel stringov nad %.0f kW" % (k + 1, drozdiel / 1000))
    return von, chyby


class Kusovnik:
    """Zostava po kusoch; `spolu` = nákup, `polozky()` = rozpis pre interný pohľad."""

    def __init__(self, nazov, sadzba_h=SADZBA_PRACE, sadzba_odhad=True):
        self.nazov, self.sadzba, self.sadzba_odhad, self.r = nazov, sadzba_h, sadzba_odhad, []

    def hag(self, popis, mn, kod):
        p = feed()[kod]
        c = round(p["cena"] * zlava(), 2)
        self.r.append(dict(kod=kod, popis=popis, mn=mn, mj=p["mj"], cena=c, spolu=round(mn * c, 2), odhad=False,
                           zdroj="Hagard %s −35 %% (feed %.2f)" % (kod, p["cena"])))

    def rucne(self, popis, mn, cena, zdroj, odhad=True, mj="ks"):
        self.r.append(dict(kod=None, popis=popis, mn=mn, mj=mj, cena=cena, spolu=round(mn * cena, 2), odhad=odhad,
                           zdroj=("ODHAD — " if odhad else "") + zdroj))

    def praca(self, popis, hodin):
        self.r.append(dict(kod=None, popis=popis, mn=hodin, mj="h", cena=self.sadzba, spolu=round(hodin * self.sadzba, 2),
                           odhad=self.sadzba_odhad,
                           zdroj=("ODHAD — " if self.sadzba_odhad else "") + "vlastná výroba, %g €/h" % self.sadzba))

    @property
    def spolu(self):
        return round(sum(x["spolu"] for x in self.r), 2)

    @property
    def odhad(self):
        return round(sum(x["spolu"] for x in self.r if x["odhad"]), 2)

    def polozky(self):
        return [dict(x) for x in self.r]


# ── rozvádzač DC pri striedači — sekcia na string: SPD DC + poistkový odpínač 2P + 2 poistky gPV
def rozvadzac_dc(n_stringov: int, sadzba=SADZBA_PRACE) -> Kusovnik:
    """Kusovník rozvádzača DC pre jeden striedač. Overené: 4 stringy 599,96 € (Gašparík), 9 stringov 1 321,66 € (KK Group)."""
    n = max(1, int(n_stringov))
    k = Kusovnik("Rozvádzač DC pri striedači, %d stringov" % n, sadzba)
    if n <= 4:
        k.hag("Rozvodnica plastová 24M IP65", 1, "ERS000004940")
    elif n <= 10:
        k.hag("Rozvodnica plechová 48M IP65", 1, "ERS000009487")
    else:
        k.hag("Rozvodnica plechová 96M IP65", math.ceil(n / 20), "ERS000009435")
    k.hag("SPD DC SALTEK FLP-PV1000/Y", n, "EFV000000897")
    k.hag("Poistkový odpínač 2P 1000 V DC 10×38", n, "EPO000002732")
    k.hag("Poistka gPV 20 A 1000 V DC", 2 * n, "EFV000000740")
    k.hag("Vývodka Pg11", 2 * n + 2, "EKR000004028")
    k.hag("Vodič H07Z-K 1×25 z/ž", 2, "KVO000000623")
    k.rucne("Svorky, DIN lišta, štítky, drobný materiál", 1, 12.0 if n <= 4 else 20.0, "drobný materiál", mj="kpl")
    k.praca("Zapojenie a skúška", round(1.3 + 0.3 * n, 1))
    return k


# zaťažiteľnosť viacžilových káblov PVC, 3 zaťažené žily (STN 33 2000-5-52, orientačne): vzduch 30 °C (E) / zem 20 °C (D)
IZ = {"Cu": {16: (80, 81), 25: (101, 104), 35: (126, 125), 50: (153, 148), 70: (196, 183), 95: (238, 216), 120: (276, 246),
             150: (319, 278), 185: (364, 312), 240: (430, 361)},
      "Al": {50: (117, 113), 70: (150, 140), 95: (183, 166), 120: (212, 189), 150: (245, 213), 185: (280, 240), 240: (330, 277)}}
RO = {"Cu": 0.0225, "Al": 0.036}   # Ω·mm²/m pri prevádzkovej teplote


def kabel_ac(material, prierez, dlzka_m, i_max, i_istenie, ulozenie="vzduch", k_zoskupenie=1.0, paralelne=1, u=400.0):
    iz = IZ[material][prierez][0 if ulozenie == "vzduch" else 1] * k_zoskupenie * paralelne
    du = math.sqrt(3) * i_max * RO[material] * dlzka_m / (prierez * paralelne) / u * 100
    return dict(iz=round(iz, 1), ok_prud=iz >= i_max, ok_istenie=iz >= i_istenie, du_pct=round(du, 2), ok_du=du <= 1.5)


# ── rozvádzač FVE (AC) po kusoch — vzor: kusovníky KK Group 450 kW (6 949 €) a Gašparík RFV2 200 kW (4 717 €)
HLAVNY_ISTIC = [(250, 411.48, False, "Hagard EVI000002782 3VA2225 250 A −35 %"),
                (400, 581.24, False, "Hagard EVI000002779 3VA2340 400 A −35 %"),
                (630, 900.61, False, "Hagard EVI000002921 3VA2463 630 A −35 %"),
                (800, 1700, True, "istič 800 A s el. spúšťou, nie je vo feede"),
                (1000, 2200, True, "istič 1 000 A, nie je vo feede"), (1250, 2700, True, "istič 1 250 A, nie je vo feede"),
                (1600, 3300, True, "ACB 1 600 A, nie je vo feede"), (2000, 4800, True, "ACB 2 000 A, nie je vo feede"),
                (2500, 6200, True, "ACB 2 500 A, nie je vo feede")]


def rozvadzac_fve(kw_ac, n_vyvodov, sadzba=SADZBA_PRACE) -> Kusovnik:
    """Kusovník rozvádzača FVE: hlavný istič podľa súčtového prúdu × 1,1, ističe vývodov podľa prúdu striedača, SPD, skrine."""
    n_vyvodov = max(1, int(n_vyvodov))
    i_tot = kw_ac * 1000 / (math.sqrt(3) * 400)
    i_v = i_tot / n_vyvodov
    k = Kusovnik("Rozvádzač FVE %.0f kW, %d vývodov" % (kw_ac, n_vyvodov), sadzba)
    polia = 1 if i_tot <= 420 and n_vyvodov <= 5 else 2 if i_tot <= 1050 and n_vyvodov <= 8 else 3
    k.hag("Skriňa oceloplechová 2000×800×600", polia, "ERO000019522")
    k.rucne("Montážne dosky, sokel, bočnice, tesnenie", polia, 200.0, "príslušenstvo skríň, nie je vo feede", mj="pole")
    ist = next((x for x in HLAVNY_ISTIC if x[0] >= i_tot * 1.1), HLAVNY_ISTIC[-1])
    k.rucne("Hlavný istič %d A" % ist[0], 1, ist[1], ist[3], odhad=ist[2])
    k.hag("Istič vývodu striedača %s A" % (160 if i_v <= 160 else 250), n_vyvodov, "EVI000002664" if i_v <= 160 else "EVI000002782")
    k.hag("SPD B+C SALTEK FLP-B+C MAXI V/3", 1, "EZV000000414")
    k.rucne("Poistkový odpínač 3P 160 A pre SPD", 1, 90.0, "nie je vo feede")
    k.hag("Poistka nožová 160 A gG", 3, "EPO000000868")
    k.rucne("Prípojnice Cu (%.0f kg), držiaky, kryty" % (i_tot * 0.05), 1, round(i_tot * 0.05 * 12, 2), "~0,05 kg/A × 12 €/kg", mj="kpl")
    k.rucne("Svorkovnice, vodiče, žľaby, štítky", 1, 150.0 + 30 * n_vyvodov, "drobný materiál", mj="kpl")
    k.praca("Výroba a zapojenie rozvádzača", 8 + 4 * n_vyvodov + 6 * polia)
    k.rucne("Kusová skúška a protokol STN EN IEC 61439", 1, 150.0 + 50 * polia, "vlastná skúška", mj="kpl")
    return k


def rozv_fve_cena(kw_ac, n_vyvodov):
    return rozvadzac_fve(kw_ac, n_vyvodov).spolu


# ── AC káble: prierez (striedač → rozvádzač) a počet paralelných káblov (rozvádzač → rozvodňa), Al, 400 V, ΔU ≤ 1,5 %
KZ_ZEM = {1: 1.0, 2: 0.85, 3: 0.8, 4: 0.75, 5: 0.7, 6: 0.65, 7: 0.62, 8: 0.6}


def navrh_kabel_striedac(kw_s, dl_m, ulozenie="vzduch"):
    i = kw_s * 1000 / (math.sqrt(3) * 400)
    for pr in (150, 185, 240):
        k = kabel_ac("Al", pr, dl_m, i, i, ulozenie, 0.8)
        if k["ok_prud"] and k["ok_du"]:
            return pr, k
    return 240, kabel_ac("Al", 240, dl_m, i, i, ulozenie, 0.8)


def navrh_vyvod(kw_ac, dl_m, ulozenie="zem"):
    i = kw_ac * 1000 / (math.sqrt(3) * 400)
    k = None
    for n in range(1, 13):
        k = kabel_ac("Al", 240, dl_m, i, i, ulozenie, KZ_ZEM.get(n, 0.58) if ulozenie == "zem" else 0.8, n)
        if k["ok_prud"] and k["ok_du"]:
            return n, k
    return 12, k
