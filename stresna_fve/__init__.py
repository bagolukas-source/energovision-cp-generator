"""Presný rozpočet strešnej FVE (plochá strecha východ–západ) pre B2B kalkulačku.

Prenos výpočtu z EPC enginu Energovision (cenník 2026-11-30c): namiesto paušálov na kWp sa rozpočet skladá
z celkov — stringy, rozvádzač DC po prvkoch, rozvádzač AC po prvkoch, AC káble z dĺžok trás, práca podľa výkonu.
"""
from .vypocet import rozpocet, na_ciel_marzu, obch, TECH_KODY, KATEGORIE, nacitaj_cennik  # noqa: F401
