#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Philipp Gandolfi, Gandolfi Insight
"""Prüfläufe für sor_beispiel.py.

Jeder Fall ändert die SPIELDATEN gezielt und prüft das erwartete Ergebnis.
Aufruf: python3 pruefe_kit.py   (Exit-Code 0 = alle Fälle bestanden)
"""

from __future__ import annotations

import copy
import json
import sys
from decimal import Decimal

import sor_beispiel as sor

DATEN = sor.lade("spieldaten.json")
POLICY = sor.lade("policy_beispiel.json")
FEHLER: list[str] = []


def lauf(daten_aendern=None, policy_aendern=None, kernsystem=sor.kernsystem_simuliert) -> dict:
    daten, policy = copy.deepcopy(DATEN), copy.deepcopy(POLICY)
    if daten_aendern:
        daten_aendern(daten)
    if policy_aendern:
        policy_aendern(policy)
    return sor.entscheide(daten, policy, kernsystem)


def option(daten: dict, option_id: str) -> dict:
    return next(o for o in daten["rate_snapshot"]["optionen"] if o["option_id"] == option_id)


def kandidat(n: dict, option_id: str) -> dict:
    return next(k for k in n["kandidaten"] if k["option_id"] == option_id)


def pruefe(nr: int, titel: str, n: dict, erwartet: dict) -> None:
    abweichungen = []
    for pfad, soll in erwartet.items():
        ist = pfad(n) if callable(pfad) else n.get(pfad)
        if ist != soll:
            abweichungen.append(f"{getattr(pfad, '__name__', pfad)}: erwartet {soll!r}, erhalten {ist!r}")
    if abweichungen:
        FEHLER.append(f"Fall {nr}")
        print(f"FEHLER {nr:>2} {titel}")
        for a in abweichungen:
            print(f"         {a}")
    else:
        print(f"OK     {nr:>2} {titel}")


def kundenwerte(n):
    return {k["option_id"]: k["kundenwert_S"] for k in n["kandidaten"] if "kundenwert_S" in k}


def status(option_id):
    def lesen(n):
        return kandidat(n, option_id)["status"]
    lesen.__name__ = f"status {option_id}"
    return lesen


def db_im_band(n):
    return {v["option_id"]: v["db_nach_opportunitaet_usd"] for v in n.get("vergleich_im_band", [])}


def hindernis_enthaelt(text):
    def lesen(n):
        return any(text in h for h in n.get("hindernisse", []))
    lesen.__name__ = f"Hindernis «{text}»"
    return lesen


def main() -> int:
    # 1 Basisfall: Kontrakt A gewinnt dank Mengenzusage und erhält den Preis von B.
    pruefe(1, "Basisfall", lauf(), {
        kundenwerte: {"A": "0.953", "B": "0.970", "C": "0.839"},
        status("D"): "ausgeschlossen",
        "band": ["A", "B"],
        "beste_kundenoption": "B",
        "gewaehlt": "A",
        "gewaehlt_ohne_opportunitaet": "B",
        "verkauf_final_usd": "1725.00",
        "preisangleich": True,
        "kundenwert_wahl_nach_preis": "0.972",
        "deckungsbeitrag_usd": "165.00",
        db_im_band: {"A": "165.00", "B": "-175.00"},
        "offerte": "verbindlich",
    })

    # 2 Keine drohende Unterdeckung: m = 0, die günstigste Option im Band gewinnt.
    def keine_luecke(daten):
        daten["allokation"][0]["erwartet_bis_periodenende"] = 8
    pruefe(2, "Keine drohende Unterdeckung", lauf(keine_luecke), {
        "gewaehlt": "B", "preisangleich": False, "verkauf_final_usd": "1725.00",
        "deckungsbeitrag_usd": "225.00", "offerte": "verbindlich",
    })

    # 3 Strafregel nicht maschinenlesbar: keine automatische Wahl.
    def strafregel_frei(daten):
        daten["allokation"][0]["strafregel_maschinenlesbar"] = False
    pruefe(3, "Strafregel nicht maschinenlesbar", lauf(strafregel_frei), {
        "entscheid": "Pricing-Desk", "grund": "Opportunitätskosten nicht berechenbar",
        status("B"): "offen",
    })

    # 4 Sanktionsprüfung von A offen: geschlossen bei Fehler, A fällt weg.
    def sanktion_offen(daten):
        option(daten, "A")["sanktionspruefung"] = "offen"
    pruefe(4, "Sanktionsprüfung offen", lauf(sanktion_offen), {
        status("A"): "ausgeschlossen", "band": ["B"], "gewaehlt": "B",
    })

    # 5 Pflichtgebühr fehlt: A ist unvollständig und nicht wählbar.
    def thc_fehlt(daten):
        a = option(daten, "A")
        a["charges"] = [ch for ch in a["charges"] if ch["code"] != "THC"]
    pruefe(5, "Pflichtgebühr THC fehlt", lauf(thc_fehlt), {
        status("A"): "unvollständig", "gewaehlt": "B",
    })

    # 6 Abgleich weicht ab: die Offerte bleibt indikativ.
    def kernsystem_plus_fuenf(opt, anfrage, fx):
        return sor.kernsystem_simuliert(opt, anfrage, fx) + Decimal("5.00")
    pruefe(6, "Abgleich ausserhalb der Toleranz", lauf(kernsystem=kernsystem_plus_fuenf), {
        "offerte": "indikativ", "abgleich_differenz_usd": "5.00",
        hindernis_enthaelt("Abgleich"): True,
    })

    # 7 Schnittstelle nicht belegt: nie verbindlich.
    def ohne_schnittstelle(daten):
        daten["kernsystem"]["schnittstelle_belegt"] = False
    pruefe(7, "Schnittstelle zum Kernsystem nicht belegt", lauf(ohne_schnittstelle), {
        "offerte": "indikativ", "abgleich_differenz_usd": None,
        hindernis_enthaelt("Schnittstelle"): True,
    })

    # 8 Platz nur vorläufig (mit breiterem Band): Offerte mit Platzvorbehalt.
    def a_vorlaeufig(daten):
        option(daten, "A")["platz"] = "vorlaeufig"
    def breites_band(policy):
        policy["toleranz_delta"] = "0.10"
    pruefe(8, "Platz vorläufig", lauf(a_vorlaeufig, breites_band), {
        "gewaehlt": "A", "band": ["A", "B"], "offerte": "mit Platzvorbehalt",
    })

    # 9 Alle Cut-offs vor der Bereitstellung: keine zulässige Option.
    def spaet_bereit(daten):
        daten["anfrage"]["bereit_ab"] = "2026-12-20"
    pruefe(9, "Keine zulässige Option", lauf(spaet_bereit), {
        "entscheid": "Pricing-Desk", "grund": "Keine zulässige Option",
    })

    # 10 Determinismus: zwei Läufe, derselbe Nachweis.
    a, b = lauf(), lauf()
    pruefe(10, "Zwei Läufe, gleicher Nachweis", a, {"nachweis_hash": b["nachweis_hash"]})

    # 11 Integrität: Hash über den Nachweis ohne das Hash-Feld stimmt,
    #    und die Datei in ausgabe/ entspricht dem aktuellen Lauf.
    with open(sor.HIER / "ausgabe" / "execution_record.json", encoding="utf-8") as f:
        datei = json.load(f)
    gespeichert = datei.pop("nachweis_hash")

    def hash_neu(_n):
        return sor.sha256(datei)
    hash_neu.__name__ = "Hash neu berechnet"
    pruefe(11, "Nachweis-Hash und Datei", {"nachweis_hash": a["nachweis_hash"]}, {
        hash_neu: gespeichert, "nachweis_hash": gespeichert,
    })

    print("Alle Fälle bestanden." if not FEHLER else f"Nicht bestanden: {', '.join(FEHLER)}")
    return 1 if FEHLER else 0


if __name__ == "__main__":
    sys.exit(main())
