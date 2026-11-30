# PV Lab Order Agent — Übersicht (Deutsch)

KI-Agent für den gesamten Auftragsprozess der PV Lab Germany GmbH: **Anfrage → Angebot → Auftrag → Bericht → Rechnung → Abschluss.** Der Agent liest, erkennt, füllt aus, gleicht ab und schreibt Entwürfe. Alles, was an Kunden geht oder mit Geld zu tun hat, gibt ein Mensch frei.

## Dokumente

| Dokument | Inhalt |
|---|---|
| [SPEC.de.md](SPEC.de.md) | Konzept: die sechs Prozessschritte im Detail, Werkzeuge, Gedächtnis, Datenmodell, Freigaben, Einführungsphasen und **10 offene Fragen an PV Lab** (Abschnitt 15) |
| [Architecture.de.md](Architecture.de.md) | Systemarchitektur: was den Agenten auslöst, was mit seiner Ausgabe passiert, Datenflüsse, Datenbank, Dashboard, Make vs. Anthropic |
| [agent/AGENT_CONFIG.de.md](agent/AGENT_CONFIG.de.md) | Erster Prototyp (Schritte 1–2): Modell, Aufwand, Werkzeuge, Prompts, Tests und Beispielergebnisse |

## Wo anfangen?

1. **Für einen schnellen Überblick:** Abschnitt 1–5 der [SPEC](SPEC.de.md) und das Diagramm in Abschnitt 1 der [Architektur](Architecture.de.md).
2. **Um mit der Umsetzung weiterzukommen:** die offenen Fragen in [SPEC.de.md, Abschnitt 15](SPEC.de.md#15-offene-fragen-an-pv-lab).
3. **Um zu sehen, was der Prototyp erzeugt:** die beiden Angebote in [`agent/examples/`](agent/examples) (Word).

> Hinweis: Preisliste und Kundendaten im Prototyp sind Beispieldaten, nicht die echte PV-Lab-Preisliste.
