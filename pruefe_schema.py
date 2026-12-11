#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Philipp Gandolfi, Gandolfi Insight
"""Prüft schema.sql in einer SQLite-Datenbank im Arbeitsspeicher.

Geprüft werden: Laden des Schemas, Rückblick auf den Wissensstand zur
Entscheidzeit trotz späterer Korrektur, Sperre gegen Ändern und Löschen,
Idempotenz bei Eingang und Buchung, Stand der Mengenzusage und die
Prüfsumme des gespeicherten Ausführungsnachweises.

Aufruf: python3 pruefe_schema.py   (Exit-Code 0 = alle Prüfungen bestanden)
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import sys
from pathlib import Path

HIER = Path(__file__).resolve().parent
FEHLER: list[str] = []

ALS_OF = """
SELECT r.rate_id, r.version, c.betrag
  FROM rate r JOIN charge c ON c.rate_id = r.rate_id AND c.version = r.version AND c.code = :code
 WHERE r.erfasst_am <= :t
   AND NOT EXISTS (SELECT 1 FROM rate n
                    WHERE n.rate_id = r.rate_id AND n.erfasst_am <= :t AND n.version > r.version)
   AND r.gueltig_von <= :g AND r.gueltig_bis >= :g
   AND r.rate_id = :rate_id
"""


def kanonisch(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def ok(nr: int, titel: str, bedingung: bool, detail: str = "") -> None:
    if bedingung:
        print(f"OK     {nr:>2} {titel}")
    else:
        FEHLER.append(str(nr))
        print(f"FEHLER {nr:>2} {titel} {detail}")


def bricht_ab(db: sqlite3.Connection, sql: str, params=()) -> bool:
    try:
        db.execute(sql, params)
    except (sqlite3.IntegrityError, sqlite3.DatabaseError):
        return True
    return False


def main() -> int:
    daten = json.loads((HIER / "spieldaten.json").read_text(encoding="utf-8"))
    policy = json.loads((HIER / "policy_beispiel.json").read_text(encoding="utf-8"))
    nachweis = json.loads((HIER / "ausgabe" / "execution_record.json").read_text(encoding="utf-8"))

    db = sqlite3.connect(":memory:")
    db.executescript((HIER / "schema.sql").read_text(encoding="utf-8"))
    ok(1, "Schema geladen", True)

    # Stammdaten aus den SPIELDATEN
    db.execute("INSERT INTO policy VALUES (?,?,?,?,?,?,?)",
               (policy["policy_id"], policy["version"], policy["gueltig_ab"],
                json.dumps(policy, sort_keys=True, ensure_ascii=False),
                hashlib.sha256(kanonisch(policy)).hexdigest(),
                policy["freigegeben_von"], "2026-12-01T08:00:00Z"))
    fx = daten["fx_snapshot"]
    db.execute("INSERT INTO fx_snapshot VALUES (?,?,?)",
               (fx["fx_snapshot_id"], fx["quelle"], "2026-12-10T09:55:00Z"))
    for paar, kurs in fx["kurse"].items():
        db.execute("INSERT INTO fx_kurs VALUES (?,?,?)", (fx["fx_snapshot_id"], paar, kurs))

    anfrage = daten["anfrage"]
    snap = daten["rate_snapshot"]
    db.execute("INSERT INTO rate_snapshot VALUES (?,?,?,?)",
               (snap["rate_snapshot_id"], "2026-12-10T09:55:00Z", snap["katalog_version"],
                fx["fx_snapshot_id"]))
    for o in snap["optionen"]:
        rate_id = "R-" + o["option_id"]
        db.execute("INSERT INTO rate VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (rate_id, 1, o["quelle"], o["carrier"], o["kontrakt_id"],
                    anfrage["von_locode"], anfrage["nach_locode"], o["equipment"],
                    o["transit_tage"], o["zuverlaessigkeit"], o["cut_off"], o["platz"],
                    int(o["geschaetzt"]), "2026-12-01", "2026-12-31",
                    "2026-12-10T09:00:00Z", "SPIELDATEN"))
        for ch in o["charges"]:
            db.execute("INSERT INTO charge VALUES (?,?,?,?,?,?)",
                       (rate_id, 1, ch["code"], ch["basis"], ch["betrag"], ch["waehrung"]))
        db.execute("INSERT INTO rate_snapshot_eintrag VALUES (?,?,?)",
                   (snap["rate_snapshot_id"], rate_id, 1))

    # Korrektur der Spot-Rate B um 11:00 Uhr: neue Version, alte bleibt erhalten
    db.execute("INSERT INTO rate SELECT rate_id, 2, quelle, carrier, kontrakt_id, von_locode, nach_locode,"
               " equipment, transit_tage, zuverlaessigkeit, cut_off, platz, geschaetzt, gueltig_von,"
               " gueltig_bis, '2026-12-10T11:00:00Z', nutzungsrecht FROM rate WHERE rate_id = 'R-B' AND version = 1")
    db.execute("INSERT INTO charge SELECT rate_id, 2, code, basis,"
               " CASE code WHEN 'ALL' THEN '1465' ELSE betrag END, waehrung"
               " FROM charge WHERE rate_id = 'R-B' AND version = 1")

    um_zehn = db.execute(ALS_OF, {"code": "ALL", "t": "2026-12-10T10:00:00Z",
                                  "g": anfrage["bereit_ab"], "rate_id": "R-B"}).fetchall()
    um_zwoelf = db.execute(ALS_OF, {"code": "ALL", "t": "2026-12-10T12:00:00Z",
                                    "g": anfrage["bereit_ab"], "rate_id": "R-B"}).fetchall()
    ok(2, "Rückblick 10:00 Uhr zeigt die damals bekannte Rate (Version 1, 1445)",
       um_zehn == [("R-B", 1, "1445")], str(um_zehn))
    ok(3, "Rückblick 12:00 Uhr zeigt die Korrektur (Version 2, 1465)",
       um_zwoelf == [("R-B", 2, "1465")], str(um_zwoelf))

    ok(4, "Rate lässt sich nicht ändern",
       bricht_ab(db, "UPDATE rate SET transit_tage = 20 WHERE rate_id = 'R-A'"))
    ok(5, "Gebühr lässt sich nicht löschen",
       bricht_ab(db, "DELETE FROM charge WHERE rate_id = 'R-A'"))

    # Eingang: dieselbe Nachricht nur einmal
    zeile = (anfrage["request_id"], anfrage["kanal"], anfrage["quelle_nachricht_id"],
             anfrage["von_locode"], anfrage["nach_locode"], anfrage["equipment"],
             anfrage["container"], int(anfrage["gefahrgut"]), anfrage["bereit_ab"],
             "2026-12-10T09:58:00Z")
    db.execute("INSERT INTO anfrage VALUES (?,?,?,?,?,?,?,?,?,?)", zeile)
    doppelt = ("REQ-0002",) + zeile[1:]
    ok(6, "Doppelte Eingangsnachricht wird abgewiesen",
       bricht_ab(db, "INSERT INTO anfrage VALUES (?,?,?,?,?,?,?,?,?,?)", doppelt))

    # Offerte und Buchung: Idempotenz-Schlüssel nur einmal
    db.execute("INSERT INTO offerte VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
               ("OFF-0001", 1, anfrage["request_id"], nachweis["offerte"], "R-A", 1,
                nachweis["verkauf_final_usd"], "USD", "2026-12-13T10:00:00Z",
                policy["policy_id"], policy["version"], snap["rate_snapshot_id"],
                "2026-12-10T10:00:01Z"))
    db.execute("INSERT INTO buchung VALUES (?,?,?,?,?,?,?)",
               ("BKG-0001", 1, "OFF-0001", 1, "OFF-0001/1/BKG", "angefragt", "2026-12-10T10:05:00Z"))
    ok(7, "Zweiter Buchungsversuch mit gleichem Schlüssel wird abgewiesen",
       bricht_ab(db, "INSERT INTO buchung VALUES (?,?,?,?,?,?,?)",
                 ("BKG-0001", 2, "OFF-0001", 1, "OFF-0001/1/BKG", "angefragt", "2026-12-10T10:05:02Z")))
    ok(8, "Offerte lässt sich nicht ändern",
       bricht_ab(db, "UPDATE offerte SET verkauf = '1500.00' WHERE offerte_id = 'OFF-0001'"))

    # Mengenzusage: 120 zugesagt, 112 bestätigt (100 + 14 − 2), Prognose zuerst 4, dann 5
    a = daten["allokation"][0]
    db.execute("INSERT INTO allokation VALUES (?,?,?,?,?,?,?)",
               (a["kontrakt_id"], a["carrier"], "2026-01-01", a["periode_ende"],
                a["mqc_container"], a["strafe_je_container_usd"], "USD"))
    db.executemany("INSERT INTO allokation_ereignis VALUES (?,?,?,?,?,?)", [
        ("E1", a["kontrakt_id"], "bestaetigt", 100, None, "2026-11-30T00:00:00Z"),
        ("E2", a["kontrakt_id"], "bestaetigt", 14, None, "2026-12-08T00:00:00Z"),
        ("E3", a["kontrakt_id"], "storniert", 2, None, "2026-12-09T00:00:00Z"),
    ])
    db.executemany("INSERT INTO allokation_prognose VALUES (?,?,?)", [
        (a["kontrakt_id"], "2026-12-01T00:00:00Z", 4),
        (a["kontrakt_id"], "2026-12-09T00:00:00Z", a["erwartet_bis_periodenende"]),
    ])
    stand = db.execute("SELECT mqc_container, erfuellt_bestaetigt, erwartet_bis_periodenende,"
                       " strafe_je_container FROM allokation_stand").fetchone()
    ok(9, "Stand der Mengenzusage: 120 / 112 / 5, Lücke 3, Strafe 400",
       stand == (120, a["erfuellt_bestaetigt"], 5, "400") and stand[0] - stand[1] - stand[2] == 3,
       str(stand))

    # Ausführungsnachweis: Prüfsumme stimmt, Datensatz unveränderlich
    inhalt = dict(nachweis)
    gespeicherter_hash = inhalt.pop("nachweis_hash")
    neu = hashlib.sha256(kanonisch(inhalt)).hexdigest()
    db.execute("INSERT INTO ausfuehrungsnachweis VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
               ("EXR-0001", anfrage["request_id"], nachweis["entscheidzeit"],
                policy["policy_id"], policy["version"], nachweis["rate_snapshot_id"],
                nachweis["fx_snapshot_id"], nachweis["katalog_version"], nachweis["eingabe_hash"],
                json.dumps(nachweis, sort_keys=True, ensure_ascii=False), gespeicherter_hash,
                "2026-12-10T10:00:02Z"))
    ok(10, "Prüfsumme des Ausführungsnachweises stimmt", neu == gespeicherter_hash)
    ok(11, "Ausführungsnachweis lässt sich nicht ändern",
       bricht_ab(db, "UPDATE ausfuehrungsnachweis SET erfasst_am = 'x'"))
    ok(12, "Ausführungsnachweis lässt sich nicht löschen",
       bricht_ab(db, "DELETE FROM ausfuehrungsnachweis"))
    ok(13, "Fremdschlüssel sind eingeschaltet",
       db.execute("PRAGMA foreign_keys").fetchone() == (1,))

    print("Alle Prüfungen bestanden." if not FEHLER else f"Nicht bestanden: {', '.join(FEHLER)}")
    return 1 if FEHLER else 0


if __name__ == "__main__":
    sys.exit(main())
