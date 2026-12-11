#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Philipp Gandolfi, Gandolfi Insight
"""Smart Order Routing für Spediteure: Rechenbeispiel zur Kernformel (1).

    o* = argmin_{o in B_delta} [ A(o) + m(o) ]
    B_delta = { o in F : S(o) >= max_{u in F} S(u) - delta }
    S(o) = sum_k w_k * s_k(o)

    F      zulässige Optionen (harte Restriktionen erfüllt, Pflichtgebühren vollständig)
    S      Kundenwert aus normierten Teilwerten (Preis, Transit, Zuverlässigkeit, Platz)
    A      Einkauf all-in im Schnappschuss, in USD
    m      Opportunitätskosten aus Mengenzusagen (MQC)
    delta  Toleranz aus der Policy

Das Skript liest spieldaten.json und policy_beispiel.json (SPIELDATEN) und
schreibt den Ausführungsnachweis nach ausgabe/execution_record.json.
Nur Standardbibliothek, keine Gleitkommazahlen. Zwei Läufe ergeben
byte-gleiche Dateien.

Aufruf: python3 sor_beispiel.py
"""

from __future__ import annotations

import hashlib
import json
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

HIER = Path(__file__).resolve().parent
CENT = Decimal("0.01")
TAUSENDSTEL = Decimal("0.001")
EINS = Decimal("1")
UNTERSTUETZTE_BASIS = {"container", "sendung"}


# --- Hilfsfunktionen ------------------------------------------------------

def d(wert) -> Decimal:
    """Zahl aus JSON als Decimal, ohne Umweg über Gleitkomma."""
    return Decimal(str(wert))


def geld(wert: Decimal) -> Decimal:
    return wert.quantize(CENT, rounding=ROUND_HALF_UP)


def drei(wert: Decimal) -> str:
    return str(wert.quantize(TAUSENDSTEL, rounding=ROUND_HALF_UP))


def lade(name: str) -> dict:
    with open(HIER / name, encoding="utf-8") as datei:
        return json.load(datei)


def kanonisch(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":")).encode("utf-8")


def sha256(obj) -> str:
    return hashlib.sha256(kanonisch(obj)).hexdigest()


# --- S2 Marktbild: All-in-Einkauf aus Gebührenpositionen ------------------

def all_in(option: dict, anfrage: dict, fx: dict) -> tuple[Decimal, list]:
    """A(o): Einkauf all-in in USD. Jede Position wird mit dem Kurs des
    Devisen-Schnappschusses umgerechnet und kaufmännisch auf Cent gerundet."""
    summe = Decimal("0")
    zeilen = []
    for ch in option["charges"]:
        menge = d(anfrage["container"]) if ch["basis"] == "container" else EINS
        betrag = d(ch["betrag"]) * menge
        if ch["waehrung"] != "USD":
            betrag = betrag * d(fx["kurse"][ch["waehrung"] + "USD"])
        betrag = geld(betrag)
        zeilen.append({"code": ch["code"], "usd": str(betrag)})
        summe += betrag
    return geld(summe), zeilen


def kernsystem_simuliert(option: dict, anfrage: dict, fx: dict) -> Decimal:
    """Platzhalter für die Rechnung im führenden Speditionssystem.
    Die echte Schreib- und Leseschnittstelle ist OFFEN. Hier rechnet eine
    getrennte Funktion nach derselben Regel nach, damit der Abgleich sichtbar
    wird; im Betrieb liefert das Kernsystem diesen Wert."""
    total = Decimal("0")
    for ch in option["charges"]:
        faktor = d(anfrage["container"]) if ch["basis"] == "container" else EINS
        kurs = EINS if ch["waehrung"] == "USD" else d(fx["kurse"][ch["waehrung"] + "USD"])
        total += geld(d(ch["betrag"]) * faktor * kurs)
    return geld(total)


# --- S3 Entscheid: Restriktionen, Pflichtgebühren, Opportunität, Kundenwert -

def harte_gruende(option: dict, anfrage: dict) -> list[str]:
    gruende = []
    if option["equipment"] != anfrage["equipment"]:
        gruende.append("Equipment passt nicht")
    if anfrage["gefahrgut"] and not option["gefahrgut_erlaubt"]:
        gruende.append("Gefahrgut nicht zugelassen")
    if option["cut_off"] < anfrage["bereit_ab"]:
        gruende.append("Cut-off vor Bereitstellung")
    if option["sanktionspruefung"] != "frei":
        # Geschlossen bei Fehler: alles ausser «frei» schliesst die Option aus.
        gruende.append("Sanktionsprüfung nicht frei")
    return gruende


def fehlende_pflichtgebuehren(option: dict, policy: dict) -> list[str]:
    gedeckt: set[str] = set()
    for ch in option["charges"]:
        gedeckt.update(policy["gebuehrenkatalog"].get(ch["code"], [ch["code"]]))
    return sorted(set(policy["pflichtgebuehren"]) - gedeckt)


def opportunitaet(option: dict, anfrage: dict, allokationen: list) -> Decimal | None:
    """m(o): Für jeden Kontrakt, dem am Periodenende eine Unterdeckung droht und
    den die Option nicht nutzt, die vertragliche Strafe je fehlendem Container.
    None heisst: Strafregel nicht maschinenlesbar, der Pricing-Desk entscheidet."""
    m = Decimal("0")
    for k in allokationen:
        luecke = k["mqc_container"] - k["erfuellt_bestaetigt"] - k["erwartet_bis_periodenende"]
        if luecke <= 0 or option.get("kontrakt_id") == k["kontrakt_id"]:
            continue
        if not k["strafregel_maschinenlesbar"]:
            return None
        m += d(k["strafe_je_container_usd"]) * min(luecke, int(anfrage["container"]))
    return geld(m)


def verkaufspreis(einkauf: Decimal, policy: dict, anfrage: dict) -> Decimal:
    untergrenze = d(policy["preisuntergrenze_usd_je_container"]) * d(anfrage["container"])
    return geld(max(einkauf * (EINS + d(policy["marge"])), untergrenze))


def kundenwerte(optionen: list, policy: dict) -> None:
    """S(o): gewichtete Summe normierter Teilwerte; 1 ist der beste Wert in F."""
    w = {k: d(v) for k, v in policy["gewichte"].items()}
    bester_preis = min(o["verkauf_usd"] for o in optionen)
    kuerzeste = min(d(o["transit_tage"]) for o in optionen)
    for o in optionen:
        o["teilwerte"] = {
            "preis": bester_preis / o["verkauf_usd"],
            "transit": kuerzeste / d(o["transit_tage"]),
            "zuverlaessigkeit": d(o["zuverlaessigkeit"]),
            "platz": d(policy["platzwerte"][o["platz"]]),
        }
        o["S"] = sum(w[k] * o["teilwerte"][k] for k in w)


def fuer_nachweis(k: dict) -> dict:
    aus = {}
    for schluessel, wert in k.items():
        if schluessel.startswith("_"):
            continue
        if schluessel == "S":
            aus["kundenwert_S"] = drei(wert)
        elif schluessel == "teilwerte":
            aus["teilwerte"] = {n: drei(v) for n, v in wert.items()}
        else:
            aus[schluessel] = str(wert) if isinstance(wert, Decimal) else wert
    return aus


def mit_hash(nachweis: dict) -> dict:
    nachweis["nachweis_hash"] = sha256(nachweis)
    return nachweis


# --- Entscheid und Nachweis -------------------------------------------------

def entscheide(daten: dict, policy: dict, kernsystem=kernsystem_simuliert) -> dict:
    anfrage = daten["anfrage"]
    fx = daten["fx_snapshot"]
    snap = daten["rate_snapshot"]
    allokationen = daten["allokation"]
    ks = daten["kernsystem"]

    kopf = {
        "art": "Ausführungsnachweis",
        "hinweis": daten["hinweis"],
        "request_id": anfrage["request_id"],
        "entscheidzeit": daten["entscheidzeit"],
        "policy": {"id": policy["policy_id"], "version": policy["version"]},
        "rate_snapshot_id": snap["rate_snapshot_id"],
        "fx_snapshot_id": fx["fx_snapshot_id"],
        "katalog_version": snap["katalog_version"],
        "rundung": snap["rundung"],
        "eingabe_hash": sha256({"anfrage": anfrage, "fx": fx, "snapshot": snap,
                                "policy": policy, "allokation": allokationen,
                                "kernsystem": ks}),
    }

    kandidaten = []
    for opt in snap["optionen"]:
        k = {"option_id": opt["option_id"], "quelle": opt["quelle"], "carrier": opt["carrier"]}
        basis_fehlt = sorted(ch["code"] for ch in opt["charges"]
                             if ch["basis"] not in UNTERSTUETZTE_BASIS)
        if not basis_fehlt:
            k["einkauf_all_in_usd"], k["positionen"] = all_in(opt, anfrage, fx)
        gruende = harte_gruende(opt, anfrage)
        luecken = fehlende_pflichtgebuehren(opt, policy)
        if gruende:
            k.update(status="ausgeschlossen", grund="; ".join(gruende))
        elif luecken or basis_fehlt or opt["geschaetzt"]:
            teile = []
            if luecken:
                teile.append("Pflichtgebühr fehlt: " + ", ".join(luecken))
            if basis_fehlt:
                teile.append("Gebührenbasis nicht unterstützt: " + ", ".join(basis_fehlt))
            if opt["geschaetzt"]:
                teile.append("Rate geschätzt")
            k.update(status="unvollständig", grund="; ".join(teile))
        else:
            m = opportunitaet(opt, anfrage, allokationen)
            if m is None:
                k.update(status="offen",
                         grund="Opportunitätskosten nicht berechenbar (Strafregel nicht maschinenlesbar)")
            else:
                einkauf = k["einkauf_all_in_usd"]
                k.update(status="zulässig", m_usd=m, effektiv_usd=einkauf + m,
                         verkauf_usd=verkaufspreis(einkauf, policy, anfrage),
                         transit_tage=opt["transit_tage"],
                         zuverlaessigkeit=opt["zuverlaessigkeit"], platz=opt["platz"],
                         _option=opt)
        kandidaten.append(k)

    zulaessig = [k for k in kandidaten if k["status"] == "zulässig"]
    offen = [k for k in kandidaten if k["status"] == "offen"]
    if offen or not zulaessig:
        return mit_hash(dict(
            kopf,
            kandidaten=[fuer_nachweis(k) for k in kandidaten],
            entscheid="Pricing-Desk",
            grund=("Opportunitätskosten nicht berechenbar" if offen
                   else "Keine zulässige Option"),
            offerte="keine automatische Offerte",
            naechster_schritt="Pricing-Desk entscheidet",
        ))

    kundenwerte(zulaessig, policy)
    s_max = max(k["S"] for k in zulaessig)
    delta = d(policy["toleranz_delta"])
    band = [k for k in zulaessig if k["S"] >= s_max - delta]
    for k in zulaessig:
        k["im_band"] = k in band
    beste = min(zulaessig, key=lambda k: (-k["S"], k["effektiv_usd"], k["option_id"]))
    gewaehlt = min(band, key=lambda k: (k["effektiv_usd"], -k["S"], k["option_id"]))
    ohne_m = min(band, key=lambda k: (k["einkauf_all_in_usd"], -k["S"], k["option_id"]))

    # Preisangleich: Weicht die Wahl von der besten Kundenoption ab, erhält der
    # Kunde deren Verkaufspreis, sofern er Untergrenze und Einkauf der Wahl deckt.
    untergrenze = d(policy["preisuntergrenze_usd_je_container"]) * d(anfrage["container"])
    verkauf = gewaehlt["verkauf_usd"]
    preisangleich = False
    if (policy["preis_der_besten_kundenoption_uebernehmen"]
            and gewaehlt is not beste
            and beste["verkauf_usd"] < verkauf
            and beste["verkauf_usd"] >= max(untergrenze, gewaehlt["einkauf_all_in_usd"])):
        verkauf = beste["verkauf_usd"]
        preisangleich = True
    alternative_offenlegen = gewaehlt is not beste and not preisangleich

    w = {n: d(v) for n, v in policy["gewichte"].items()}
    teile_nach = dict(gewaehlt["teilwerte"])
    teile_nach["preis"] = min(k["verkauf_usd"] for k in zulaessig) / verkauf
    s_nach = sum(w[n] * teile_nach[n] for n in w)

    # S4 Ausführung: verbindlich nur über die bewachte Kante
    hindernisse = []
    differenz = None
    if not ks["schnittstelle_belegt"]:
        hindernisse.append("Schnittstelle zum Kernsystem nicht belegt")
    else:
        differenz = kernsystem(gewaehlt["_option"], anfrage, fx) - gewaehlt["einkauf_all_in_usd"]
        if abs(differenz) > d(policy["abgleich_toleranz_usd"]):
            hindernisse.append("Abgleich mit dem Kernsystem ausserhalb der Toleranz")
    if verkauf < untergrenze:
        hindernisse.append("Verkauf unter der Preisuntergrenze")
    if hindernisse:
        offerte = "indikativ"
        schritt = "Indikative Offerte senden; Pricing-Desk klärt die Hindernisse"
    elif gewaehlt["platz"] != "fest":
        offerte = "mit Platzvorbehalt"
        schritt = "Offerte senden; Platz beim Carrier bestätigen lassen"
    else:
        offerte = "verbindlich"
        schritt = "Offerte senden"

    # S5 Kontrolle: Ausführungsnachweis, nur Einfügen
    return mit_hash(dict(
        kopf,
        kandidaten=[fuer_nachweis(k) for k in kandidaten],
        entscheid="automatisch",
        s_max=drei(s_max),
        delta=policy["toleranz_delta"],
        band=[k["option_id"] for k in band],
        beste_kundenoption=beste["option_id"],
        gewaehlt=gewaehlt["option_id"],
        gewaehlt_ohne_opportunitaet=ohne_m["option_id"],
        verkauf_final_usd=str(verkauf),
        preisangleich=preisangleich,
        alternative_offenlegen=alternative_offenlegen,
        kundenwert_wahl_nach_preis=drei(s_nach),
        deckungsbeitrag_usd=str(geld(verkauf - gewaehlt["einkauf_all_in_usd"])),
        vergleich_im_band=[{
            "option_id": k["option_id"],
            "einkauf_all_in_usd": str(k["einkauf_all_in_usd"]),
            "m_usd": str(k["m_usd"]),
            "db_nach_opportunitaet_usd": str(geld(verkauf - k["einkauf_all_in_usd"] - k["m_usd"])),
        } for k in band],
        abgleich=ks["abgleich"],
        abgleich_differenz_usd=None if differenz is None else str(differenz),
        offerte=offerte,
        hindernisse=hindernisse,
        naechster_schritt=schritt,
    ))


def schreibe(nachweis: dict) -> Path:
    ziel = HIER / "ausgabe"
    ziel.mkdir(exist_ok=True)
    pfad = ziel / "execution_record.json"
    with open(pfad, "w", encoding="utf-8", newline="\n") as datei:
        json.dump(nachweis, datei, sort_keys=True, ensure_ascii=False, indent=2)
        datei.write("\n")
    return pfad


def main() -> None:
    daten = lade("spieldaten.json")
    policy = lade("policy_beispiel.json")
    n = entscheide(daten, policy)
    schreibe(n)

    print(f"SPIELDATEN · Policy {n['policy']['id']} {n['policy']['version']}"
          f" · Snapshot {n['rate_snapshot_id']} · FX {n['fx_snapshot_id']}")
    for k in n["kandidaten"]:
        if k["status"] != "zulässig":
            print(f"  {k['option_id']} {k['quelle']:9} A={k.get('einkauf_all_in_usd', '-'):>8}"
                  f"  {k['status']}: {k['grund']}")
    for k in sorted((k for k in n["kandidaten"] if k["status"] == "zulässig"),
                    key=lambda k: k["kundenwert_S"], reverse=True):
        print(f"  {k['option_id']} {k['quelle']:9} A={k['einkauf_all_in_usd']:>8}"
              f"  m={k['m_usd']:>7}  c={k['effektiv_usd']:>8}  Verkauf={k['verkauf_usd']:>8}"
              f"  S={k['kundenwert_S']}  {'im Band' if k['im_band'] else 'ausserhalb'}")
    if n["entscheid"] != "automatisch":
        print(f"Entscheid: {n['entscheid']} ({n['grund']})")
        return
    print(f"S_max={n['s_max']}  delta={n['delta']}  Band={n['band']}")
    print(f"Beste Kundenoption={n['beste_kundenoption']}  gewählt={n['gewaehlt']}"
          f"  ohne Opportunität gewählt={n['gewaehlt_ohne_opportunitaet']}")
    print(f"Verkauf final={n['verkauf_final_usd']} USD  Preisangleich={n['preisangleich']}"
          f"  Kundenwert der Wahl danach={n['kundenwert_wahl_nach_preis']}"
          f"  Deckungsbeitrag={n['deckungsbeitrag_usd']} USD")
    for v in n["vergleich_im_band"]:
        print(f"  Vergleich {v['option_id']}: DB nach Opportunität {v['db_nach_opportunitaet_usd']} USD")
    print(f"Offerte={n['offerte']}  Abgleich ({n['abgleich']})={n['abgleich_differenz_usd']} USD"
          f"  Nachweis={n['nachweis_hash'][:16]}…")


if __name__ == "__main__":
    main()
