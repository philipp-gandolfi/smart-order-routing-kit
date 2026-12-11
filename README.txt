SMART ORDER ROUTING FÜR SPEDITEURE · TECHNISCHES KIT · VERSION 1.0
Begleitmaterial zum Arbeitspapier «Smart Order Routing für Spediteure» (Gandolfi Insight)
Lizenz: Apache License 2.0 (Datei LICENSE) · © 2026 Philipp Gandolfi, Gandolfi Insight

WICHTIG
Alle Daten in diesem Kit sind SPIELDATEN. Sie sind erfunden und haben keinen Bezug
zu Kunden, Carriern oder Verträgen. Die Werte der Policy sind keine Empfehlung.
Die Schnittstelle zum Kernsystem (z. B. CargoWise) ist simuliert.


1. WAS DAS KIT ZEIGT

Das Kit rechnet die Kernformel (1) des Papiers an einem Beispiel durch:

    o* = argmin über o in B_delta von [ A(o) + m(o) ]
    B_delta = { o in F : S(o) >= max S - delta }

Unter den zulässigen Optionen F bilden jene, deren Kundenwert S höchstens um delta
unter dem besten liegt, ein Band. Darin gewinnt die Option mit den tiefsten
Gesamtkosten aus Einkauf all-in A und Opportunitätskosten offener Mengenzusagen m.
Jeder Entscheid hinterlässt einen Ausführungsnachweis mit Prüfsummen.


2. DATEIEN

sor_beispiel.py          Rechenbeispiel: Prüfung, Kundenwert, Band, Wahl, Preisangleich,
                         Art der Offerte, Ausführungsnachweis
spieldaten.json          Anfrage, vier Optionen, Devisen-Schnappschuss, Mengenzusage
policy_beispiel.json     Gewichte, Toleranz, Marge, Untergrenze, Pflichtgebühren
pruefe_kit.py            Elf Prüffälle mit erwarteten Ergebnissen
schema.sql               Datenmodell (SQLite-kompatibel): bitemporal, nur Einfügen
pruefe_schema.py         Dreizehn Prüfungen des Datenmodells
inventur_vorlage.csv     Vorlage der Daten-Inventur (UTF-8, Semikolon, 22 Datenobjekte)
diagramme/*.mmd          Fünf Diagramme in Mermaid: Kontext, Bausteine, Ablauf,
                         Zustände der Offerte, Datenmodell
ausgabe/                 entsteht beim ersten Lauf: execution_record.json
LICENSE                  Apache License 2.0


3. AUSFÜHREN

Voraussetzung: Python 3 mit Standardbibliothek. Getestet mit Python 3.13 und SQLite 3.53.
Keine Pakete, kein Netzwerk.

    python3 sor_beispiel.py      schreibt ausgabe/execution_record.json
    python3 pruefe_kit.py        elf Fälle, Exit-Code 0 bei Erfolg
    python3 pruefe_schema.py     dreizehn Prüfungen, Exit-Code 0 bei Erfolg

Reihenfolge einhalten: Die Prüfskripte lesen die Ausgabe des Rechenbeispiels.
Zwei Läufe von sor_beispiel.py ergeben byte-gleiche Dateien.


4. ERWARTETES ERGEBNIS

Option   Quelle     Einkauf A   m      Gesamtkosten   Verkauf   Kundenwert S
D        Spot       1435.00     –      ausgeschlossen: Cut-off vor Bereitstellung
B        Spot       1500.00     400    1900.00        1725.00   0.970  im Band
A        Kontrakt   1560.00       0    1560.00        1794.00   0.953  im Band
C        Agent      1600.00     400    2000.00        1840.00   0.839  ausserhalb

Band (delta = 0.03): A und B. Gewählt: A. Ohne Opportunitätskosten wäre B gewählt.
Preisangleich: A wird zum Preis von B offeriert, USD 1725.00.
Kundenwert von A danach: 0.972. Deckungsbeitrag: USD 165.00
(B hätte nach Opportunitätskosten USD -175.00 erbracht).
Offerte: verbindlich (Pflichtgebühren vollständig, Platz fest, Abgleich 0.00 USD).

Prüfsumme der Ausgabe beim Probelauf vom 10. Dezember 2026 (SHA-256):
siehe PRUEFSUMMEN.txt


5. WAS SIMULIERT IST UND WAS OFFEN BLEIBT

- Kernsystem: Die Funktion kernsystem_simuliert() rechnet den All-in-Betrag getrennt
  nach. Im Betrieb liefert ihn das führende Speditionssystem. Solange die Schreib-
  und Leseschnittstelle dafür nicht belegt ist, gibt es keine verbindliche Offerte
  (Prüffall 7).
- Opportunitätskosten: Das Kit rechnet eine sichere Unterdeckung. Eine Prognose mit
  Unsicherheit verlangt einen Erwartungswert; das ist im Papier als offen markiert.
- Geschätzte Raten schliesst das Kit von der automatischen Wahl aus. Eine Schätzung
  ist nur mit einem in der Policy benannten Schätzer zulässig, und dann bleibt die
  Offerte indikativ.
- Gebührenbasen: Das Rechenbeispiel kennt «je Container» und «je Sendung». Das
  Datenmodell sieht auch kg, W/M und Prozent vor.


6. ANPASSEN

- Policy: Gewichte, Toleranz delta, Marge, Untergrenze und Pflichtgebühren in
  policy_beispiel.json ändern. Danach pruefe_kit.py laufen lassen; einige erwartete
  Werte ändern sich dann bewusst.
- Daten-Inventur: inventur_vorlage.csv in einer Tabellenkalkulation öffnen und je
  Datenobjekt Quelle, Verantwortung, Gültigkeit, Herkunft, Nutzungsrecht,
  Vollständigkeit und Lücke eintragen. Einkauf und Datenverantwortliche zeichnen
  die Lückenliste; sie ist die Grundlage für das erste Entscheidungstor.
- Diagramme: Jede .mmd-Datei lässt sich mit einem Mermaid-Werkzeug darstellen.
  Alle fünf wurden mit Mermaid 11.17 geprüft und gezeichnet.
