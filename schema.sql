-- SPDX-License-Identifier: Apache-2.0
-- Copyright 2026 Philipp Gandolfi, Gandolfi Insight
--
-- Smart Order Routing für Spediteure: Datenmodell (Referenz, SQLite-kompatibel)
--
-- Grundsätze
--  1. Bitemporal: gueltig_von/gueltig_bis = kaufmännische Gültigkeit (Geschäftszeit);
--     erfasst_am = Systemzeit, ab wann das Unternehmen die Version kannte.
--     Eine Korrektur ist eine neue Version, nie ein UPDATE.
--  2. Nur Einfügen: Raten, Gebühren, Kurse, Policies, Schnappschüsse, Offerten,
--     Buchungsversuche und Ausführungsnachweise lassen sich weder ändern noch löschen.
--  3. Beträge und Kurse als Dezimaltext, nie als Gleitkommazahl.
--  4. Idempotenz: dieselbe Eingangsnachricht und derselbe Buchungsschlüssel
--     werden nur einmal angelegt.
-- Im Betrieb übernimmt eine Server-Datenbank diese Regeln, zum Beispiel mit
-- systemversionierten temporalen Tabellen für die Systemzeit.

PRAGMA foreign_keys = ON;

CREATE TABLE policy (
    policy_id        TEXT NOT NULL,
    version          TEXT NOT NULL,
    gueltig_ab       TEXT NOT NULL,
    inhalt_json      TEXT NOT NULL,
    inhalt_sha256    TEXT NOT NULL,
    freigegeben_von  TEXT NOT NULL,
    erfasst_am       TEXT NOT NULL,
    PRIMARY KEY (policy_id, version)
);

CREATE TABLE fx_snapshot (
    fx_snapshot_id   TEXT PRIMARY KEY,
    quelle           TEXT NOT NULL,
    zeitpunkt        TEXT NOT NULL
);

CREATE TABLE fx_kurs (
    fx_snapshot_id   TEXT NOT NULL REFERENCES fx_snapshot (fx_snapshot_id),
    paar             TEXT NOT NULL CHECK (length(paar) = 6),
    kurs             TEXT NOT NULL,
    PRIMARY KEY (fx_snapshot_id, paar)
);

CREATE TABLE rate (
    rate_id          TEXT    NOT NULL,
    version          INTEGER NOT NULL CHECK (version >= 1),
    quelle           TEXT    NOT NULL CHECK (quelle IN ('Kontrakt', 'Spot', 'Agent', 'Tarif')),
    carrier          TEXT    NOT NULL,
    kontrakt_id      TEXT,
    von_locode       TEXT    NOT NULL CHECK (length(von_locode) = 5),
    nach_locode      TEXT    NOT NULL CHECK (length(nach_locode) = 5),
    equipment        TEXT    NOT NULL,
    transit_tage     INTEGER,
    zuverlaessigkeit TEXT,
    cut_off          TEXT,
    platz            TEXT    NOT NULL CHECK (platz IN ('fest', 'vorlaeufig', 'unbestaetigt')),
    geschaetzt       INTEGER NOT NULL DEFAULT 0 CHECK (geschaetzt IN (0, 1)),
    gueltig_von      TEXT    NOT NULL,
    gueltig_bis      TEXT    NOT NULL,
    erfasst_am       TEXT    NOT NULL,
    nutzungsrecht    TEXT    NOT NULL,
    PRIMARY KEY (rate_id, version),
    CHECK (gueltig_bis >= gueltig_von)
);

CREATE TABLE charge (
    rate_id          TEXT    NOT NULL,
    version          INTEGER NOT NULL,
    code             TEXT    NOT NULL,
    basis            TEXT    NOT NULL CHECK (basis IN ('container', 'kg', 'wm', 'sendung', 'prozent')),
    betrag           TEXT    NOT NULL,
    waehrung         TEXT    NOT NULL CHECK (length(waehrung) = 3),
    PRIMARY KEY (rate_id, version, code),
    FOREIGN KEY (rate_id, version) REFERENCES rate (rate_id, version)
);

CREATE TABLE rate_snapshot (
    rate_snapshot_id TEXT PRIMARY KEY,
    zeitpunkt        TEXT NOT NULL,
    katalog_version  TEXT NOT NULL,
    fx_snapshot_id   TEXT NOT NULL REFERENCES fx_snapshot (fx_snapshot_id)
);

CREATE TABLE rate_snapshot_eintrag (
    rate_snapshot_id TEXT    NOT NULL REFERENCES rate_snapshot (rate_snapshot_id),
    rate_id          TEXT    NOT NULL,
    version          INTEGER NOT NULL,
    PRIMARY KEY (rate_snapshot_id, rate_id),
    FOREIGN KEY (rate_id, version) REFERENCES rate (rate_id, version)
);

CREATE TABLE allokation (
    kontrakt_id          TEXT PRIMARY KEY,
    carrier              TEXT NOT NULL,
    periode_von          TEXT NOT NULL,
    periode_bis          TEXT NOT NULL,
    mqc_container        INTEGER NOT NULL CHECK (mqc_container >= 0),
    strafe_je_container  TEXT,            -- NULL: Strafregel nicht maschinenlesbar
    waehrung             TEXT NOT NULL DEFAULT 'USD'
);

CREATE TABLE allokation_ereignis (
    ereignis_id      TEXT PRIMARY KEY,
    kontrakt_id      TEXT    NOT NULL REFERENCES allokation (kontrakt_id),
    art              TEXT    NOT NULL CHECK (art IN ('bestaetigt', 'storniert')),
    container        INTEGER NOT NULL CHECK (container > 0),
    buchung_id       TEXT,
    erfasst_am       TEXT    NOT NULL
);

CREATE TABLE allokation_prognose (
    kontrakt_id      TEXT    NOT NULL REFERENCES allokation (kontrakt_id),
    erfasst_am       TEXT    NOT NULL,
    erwartet_bis_periodenende INTEGER NOT NULL CHECK (erwartet_bis_periodenende >= 0),
    PRIMARY KEY (kontrakt_id, erfasst_am)
);

CREATE TABLE anfrage (
    request_id           TEXT PRIMARY KEY,
    kanal                TEXT    NOT NULL,
    quelle_nachricht_id  TEXT    NOT NULL,
    von_locode           TEXT    NOT NULL CHECK (length(von_locode) = 5),
    nach_locode          TEXT    NOT NULL CHECK (length(nach_locode) = 5),
    equipment            TEXT    NOT NULL,
    container            INTEGER NOT NULL CHECK (container > 0),
    gefahrgut            INTEGER NOT NULL CHECK (gefahrgut IN (0, 1)),
    bereit_ab            TEXT    NOT NULL,
    eingang_am           TEXT    NOT NULL,
    UNIQUE (kanal, quelle_nachricht_id)
);

CREATE TABLE offerte (
    offerte_id       TEXT    NOT NULL,
    version          INTEGER NOT NULL CHECK (version >= 1),
    request_id       TEXT    NOT NULL REFERENCES anfrage (request_id),
    art              TEXT    NOT NULL CHECK (art IN ('indikativ', 'mit Platzvorbehalt', 'verbindlich')),
    rate_id          TEXT    NOT NULL,
    rate_version     INTEGER NOT NULL,
    verkauf          TEXT    NOT NULL,
    waehrung         TEXT    NOT NULL CHECK (length(waehrung) = 3),
    gueltig_bis      TEXT    NOT NULL,
    policy_id        TEXT    NOT NULL,
    policy_version   TEXT    NOT NULL,
    rate_snapshot_id TEXT    NOT NULL REFERENCES rate_snapshot (rate_snapshot_id),
    erstellt_am      TEXT    NOT NULL,
    PRIMARY KEY (offerte_id, version),
    FOREIGN KEY (rate_id, rate_version) REFERENCES rate (rate_id, version),
    FOREIGN KEY (policy_id, policy_version) REFERENCES policy (policy_id, version)
);

CREATE TABLE buchung (
    buchung_id            TEXT    NOT NULL,
    versuch               INTEGER NOT NULL CHECK (versuch >= 1),
    offerte_id            TEXT    NOT NULL,
    offerte_version       INTEGER NOT NULL,
    idempotenz_schluessel TEXT    NOT NULL UNIQUE,
    status                TEXT    NOT NULL CHECK (status IN ('angefragt', 'bestaetigt', 'abgelehnt', 'storniert')),
    erfasst_am            TEXT    NOT NULL,
    PRIMARY KEY (buchung_id, versuch),
    FOREIGN KEY (offerte_id, offerte_version) REFERENCES offerte (offerte_id, version)
);

CREATE TABLE ausfuehrungsnachweis (
    nachweis_id      TEXT PRIMARY KEY,
    request_id       TEXT NOT NULL REFERENCES anfrage (request_id),
    entscheidzeit    TEXT NOT NULL,
    policy_id        TEXT NOT NULL,
    policy_version   TEXT NOT NULL,
    rate_snapshot_id TEXT NOT NULL REFERENCES rate_snapshot (rate_snapshot_id),
    fx_snapshot_id   TEXT NOT NULL REFERENCES fx_snapshot (fx_snapshot_id),
    katalog_version  TEXT NOT NULL,
    eingabe_sha256   TEXT NOT NULL,
    inhalt_json      TEXT NOT NULL,
    nachweis_sha256  TEXT NOT NULL UNIQUE,
    erfasst_am       TEXT NOT NULL,
    FOREIGN KEY (policy_id, policy_version) REFERENCES policy (policy_id, version)
);

-- Stand einer Mengenzusage: bestätigte Container und jüngste Prognose
CREATE VIEW allokation_stand AS
SELECT a.kontrakt_id,
       a.mqc_container,
       COALESCE((SELECT SUM(CASE e.art WHEN 'bestaetigt' THEN e.container ELSE -e.container END)
                 FROM allokation_ereignis e WHERE e.kontrakt_id = a.kontrakt_id), 0) AS erfuellt_bestaetigt,
       COALESCE((SELECT p.erwartet_bis_periodenende FROM allokation_prognose p
                 WHERE p.kontrakt_id = a.kontrakt_id
                 ORDER BY p.erfasst_am DESC LIMIT 1), 0) AS erwartet_bis_periodenende,
       a.strafe_je_container
FROM allokation a;

-- Nur Einfügen: Änderungen und Löschungen brechen ab.
CREATE TRIGGER policy_kein_update BEFORE UPDATE ON policy BEGIN SELECT RAISE(ABORT, 'policy: nur Einfügen'); END;
CREATE TRIGGER policy_kein_delete BEFORE DELETE ON policy BEGIN SELECT RAISE(ABORT, 'policy: nur Einfügen'); END;
CREATE TRIGGER fx_kurs_kein_update BEFORE UPDATE ON fx_kurs BEGIN SELECT RAISE(ABORT, 'fx_kurs: nur Einfügen'); END;
CREATE TRIGGER fx_kurs_kein_delete BEFORE DELETE ON fx_kurs BEGIN SELECT RAISE(ABORT, 'fx_kurs: nur Einfügen'); END;
CREATE TRIGGER rate_kein_update BEFORE UPDATE ON rate BEGIN SELECT RAISE(ABORT, 'rate: Korrektur als neue Version'); END;
CREATE TRIGGER rate_kein_delete BEFORE DELETE ON rate BEGIN SELECT RAISE(ABORT, 'rate: nur Einfügen'); END;
CREATE TRIGGER charge_kein_update BEFORE UPDATE ON charge BEGIN SELECT RAISE(ABORT, 'charge: nur Einfügen'); END;
CREATE TRIGGER charge_kein_delete BEFORE DELETE ON charge BEGIN SELECT RAISE(ABORT, 'charge: nur Einfügen'); END;
CREATE TRIGGER snapshot_kein_update BEFORE UPDATE ON rate_snapshot_eintrag BEGIN SELECT RAISE(ABORT, 'rate_snapshot_eintrag: nur Einfügen'); END;
CREATE TRIGGER snapshot_kein_delete BEFORE DELETE ON rate_snapshot_eintrag BEGIN SELECT RAISE(ABORT, 'rate_snapshot_eintrag: nur Einfügen'); END;
CREATE TRIGGER ereignis_kein_update BEFORE UPDATE ON allokation_ereignis BEGIN SELECT RAISE(ABORT, 'allokation_ereignis: nur Einfügen'); END;
CREATE TRIGGER ereignis_kein_delete BEFORE DELETE ON allokation_ereignis BEGIN SELECT RAISE(ABORT, 'allokation_ereignis: nur Einfügen'); END;
CREATE TRIGGER offerte_kein_update BEFORE UPDATE ON offerte BEGIN SELECT RAISE(ABORT, 'offerte: neue Version statt Änderung'); END;
CREATE TRIGGER offerte_kein_delete BEFORE DELETE ON offerte BEGIN SELECT RAISE(ABORT, 'offerte: nur Einfügen'); END;
CREATE TRIGGER buchung_kein_update BEFORE UPDATE ON buchung BEGIN SELECT RAISE(ABORT, 'buchung: neuer Versuch statt Änderung'); END;
CREATE TRIGGER buchung_kein_delete BEFORE DELETE ON buchung BEGIN SELECT RAISE(ABORT, 'buchung: nur Einfügen'); END;
CREATE TRIGGER nachweis_kein_update BEFORE UPDATE ON ausfuehrungsnachweis BEGIN SELECT RAISE(ABORT, 'ausfuehrungsnachweis: unveränderlich'); END;
CREATE TRIGGER nachweis_kein_delete BEFORE DELETE ON ausfuehrungsnachweis BEGIN SELECT RAISE(ABORT, 'ausfuehrungsnachweis: unveränderlich'); END;

-- Abfrage «Was wusste das Unternehmen zur Systemzeit :t über Raten, die am Geschäftstag :g gelten?»
-- (im Prüfskript als Parameter gesetzt)
--
-- SELECT r.* FROM rate r
--  WHERE r.erfasst_am <= :t
--    AND NOT EXISTS (SELECT 1 FROM rate n
--                     WHERE n.rate_id = r.rate_id AND n.erfasst_am <= :t AND n.version > r.version)
--    AND r.gueltig_von <= :g AND r.gueltig_bis >= :g;
