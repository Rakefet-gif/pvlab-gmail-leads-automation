# Architektur des PV Lab Order Agent

Dieses Dokument beschreibt, **wie der Agent aus [SPEC.de.md](SPEC.de.md) tatsächlich läuft:** was ihn auslöst (Trigger), woher die Informationen kommen, was der Agent zurückgibt und wohin seine Ausgabe geht, und wie das alles mit der Datenbank und dem Dashboard zusammenhängt.

**Die Entscheidung in Kürze:** **Make** übernimmt die „Leitungen“ (auf Ereignisse hören, Dateien holen, Aktionen nach Freigabe ausführen), und **Claude** (über die API von Anthropic) ist das „Gehirn“, das entscheidet, was zu tun ist. **Airtable** ist die Datenbank, und das Dashboard zeigt sie dem Team.

---

## 1. Systemübersicht

```mermaid
flowchart LR
    subgraph SRC["Datenquellen"]
        MAIL["📧 Postfach<br/>sales@"]
        REP["📄 Berichtsordner<br/>Berichtssoftware"]
        LAB["🏭 Laufzettel<br/>Laborstatus"]
        BANK["💶 Buchhaltung<br/>Zahlungen"]
        CLOCK["⏰ Zeitplan<br/>jeden Morgen 07:00"]
    end

    subgraph TRG["Trigger-Ebene · Make"]
        W1["Webhook / Watch emails"]
        W2["Watch files"]
        W3["Watch records"]
        W4["Scheduled scenario"]
    end

    subgraph AG["Agent · Claude API"]
        ORCH["🤖 Orchestrator<br/>Playbook je Schritt"]
    end

    subgraph DATA["Daten"]
        AT[("🗂️ Airtable<br/>Customers · Projects · Offers<br/>Orders · Invoices · Events · Approvals")]
        FILES[("📁 Projektordner<br/>SharePoint / Drive")]
        TPL[("📑 Vorlagen und Preisliste")]
    end

    subgraph OUT["Ausgabe"]
        DOCS["📝 Dokumente<br/>Angebot · Projektstammdaten<br/>Laufzettel · Rechnung"]
        APQ["✅ Freigabe-Warteschlange"]
        NOTE["🔔 Interne Nachrichten<br/>Labor · Team"]
    end

    subgraph PEOPLE["Menschen"]
        SALES["👩‍💼 Vertrieb und Administration"]
        LABT["🔬 Laborteam"]
        CUST["🏢 Kunde / SPV<br/>Spedition"]
    end

    DASH["📊 PV-Lab-Dashboard"]

    MAIL --> W1
    REP --> W2
    LAB --> W3
    BANK --> W4
    CLOCK --> W4
    W1 & W2 & W3 & W4 --> ORCH
    ORCH <--> AT
    ORCH <--> FILES
    ORCH --> TPL
    ORCH --> DOCS --> FILES
    ORCH --> APQ
    ORCH --> NOTE --> LABT
    APQ --> SALES
    SALES -- "freigeben / bearbeiten / ablehnen" --> APQ
    APQ -- "freigegeben: Make sendet" --> CUST
    AT --> DASH --> SALES
    LABT -- "aktualisiert Laufzettel" --> LAB
```

**So liest man das Diagramm:** von links nach rechts. Ein Ereignis kommt aus einer Datenquelle, Make erkennt es und startet den Agenten, der Agent liest und schreibt in die Datenbank und die Ordner und erstellt Entwürfe. Nichts geht an Kunden, bevor ein Mensch es in der Freigabe-Warteschlange freigegeben hat.

## 2. Was den Agenten auslöst (Trigger)

Der Agent „läuft nicht ständig“. Er wird nur gestartet, wenn etwas passiert. Jeder Trigger schickt dem Agenten ein kleines, strukturiertes **Ereignis**, und der Agent lädt den Rest selbst aus der Datenbank.

| # | Ereignis | Quelle | Erkennung (Webhook oder Polling) | Schritt in der SPEC | Was der Agent erhält |
|---|---|---|---|---|---|
| T1 | Neue E-Mail im Anfrage-Postfach | Outlook / Gmail | **Webhook** (Microsoft-Graph-Subscription oder Gmail Push), als Rückfall Polling alle 5 Minuten | 1, 3 | message_id, Absender, Betreff |
| T2 | Neuer Bericht im Ordner gespeichert | SharePoint / Drive | **Webhook** bei Dateiänderungen im Ordner | 4 → 5 | file_id, Projektnummer aus dem Dateinamen |
| T3 | Labor meldet „gepackt“ | Laufzettel / Airtable | **Webhook** von Airtable (Datensatzänderung) | 6 | project_id, geändertes Feld |
| T4 | Mensch hat einen Entwurf freigegeben oder bearbeitet | Freigabe-Warteschlange | **Webhook** über die Schaltfläche „Freigeben“ | alle Schritte | approval_id, Entscheidung, Korrekturen |
| T5 | Tägliche Prüfung | Make-Zeitplan | **Scheduled** (07:00 jeden Werktag) | 2, 6 | Liste „hängender“ Projekte: Angebote ohne Antwort, überfällige Rechnungen |
| T6 | Zahlung eingegangen | Buchhaltung / Bank | **Polling** täglich (Teil von T5), weil die meisten Banksysteme keine Webhooks senden | 6 | invoice_id, Betrag, Datum |

**Warum meistens Webhooks:** Ein Webhook startet den Agenten in dem Moment, in dem das Ereignis eintritt, und verschwendet keine Läufe (und keine Make-Credits) für leere Abfragen. Polling bleibt nur für Quellen, die keine Webhooks senden können, und für die geplante tägliche Prüfung.

**Schutz vor Duplikaten:** Jedes Ereignis trägt eine eindeutige ID (message_id, file_id, approval_id). Bevor der Agent startet, prüft Make in der Tabelle `Events`, ob das Ereignis schon bearbeitet wurde. So legt eine doppelt eingegangene E-Mail oder ein wiederholter Webhook kein doppeltes Projekt an.

## 3. Was der Agent zurückgibt und was mit der Ausgabe passiert

Der Agent führt **keine** Aktionen direkt in externen Systemen aus. Bei jedem Lauf gibt er einen **Aktionsplan in festem Format (JSON)** zurück. Make prüft ihn und führt nur aus, was ohne Freigabe erlaubt ist. Alles andere kommt in die Freigabe-Warteschlange.

### 3.1 Format der Ausgabe

```json
{
  "project_id": "PVL-2026-0123",
  "stage": "offer",
  "new_status": "OFFER_APPROVAL",
  "summary": "BayWa r.e. fragt EL + STC für 200 Module an. Modultyp fehlt. SPV: Solarpark Brandenburg 3 GmbH.",
  "confidence": 0.91,
  "data_updates": [
    {"table": "Billing_Entities", "action": "create", "fields": {"Name": "Solarpark Brandenburg 3 GmbH"}},
    {"table": "Offer_Lines", "action": "create", "fields": {"Item": "EL-IMG-01", "Qty": 200}}
  ],
  "documents": [
    {"type": "offer", "template": "Offer_Template_v3.docx", "file": "Offer_PVL-2026-0123_v1.docx"}
  ],
  "approvals": [
    {"kind": "send_email", "to": "t.lindner@baywa-re.com", "draft_id": "drf_481",
     "doubts": ["Modultyp nicht angegeben, wird in der E-Mail nachgefragt"]}
  ],
  "notifications": [],
  "needs_human": null
}
```

### 3.2 Wohin welcher Teil der Ausgabe geht

```mermaid
flowchart TD
    OUT["Ausgabe des Agenten (JSON)"] --> V{"Prüfung<br/>Format korrekt?<br/>Konfidenz über Schwelle?"}
    V -- "nein" --> NH["Status NEEDS_HUMAN<br/>+ Nachricht ans Team"]
    V -- "ja" --> SPLIT{{"Aufteilen nach Art"}}
    SPLIT --> DU["data_updates"] --> AT[("Airtable")]
    SPLIT --> DOC["documents"] --> GEN["Word-/Excel-Vorlage füllen"] --> FILES[("Projektordner")]
    SPLIT --> APR["approvals"] --> Q["Freigabe-Warteschlange in Airtable"]
    SPLIT --> NOTI["notifications"] --> TEAMS["Teams / interne E-Mail"]
    SPLIT --> LOG["summary + status"] --> EV[("Events + Projects")]
    Q -- "freigeben" --> EXEC["Make führt aus:<br/>E-Mail · Rechnung · Versandauftrag"]
    Q -- "bearbeiten" --> CORR[("Corrections")] --> EXEC
    Q -- "ablehnen" --> BACK["zurück an den Agenten mit Begründung"]
    EXEC --> CUST["Kunde / SPV / Spedition"]
    AT & EV --> DASH["📊 Dashboard"]
```

| Teil der Ausgabe | Was damit passiert | Wer führt aus | Freigabe nötig? |
|---|---|---|---|
| `data_updates` | In Airtable-Tabellen schreiben | Make | Nein (außer neuer Kunde und geänderte Rechnungsdaten) |
| `documents` | Vorlage füllen und im Projektordner speichern | Dokumentendienst (Python), von Make gestartet | Die Datei entsteht als Entwurf |
| `approvals` | Eintrag in der Freigabe-Warteschlange mit Entwurf und Zweifeln | Make | **Ja**, genau dafür ist sie da |
| `notifications` | Interne Nachricht an Labor oder Team | Make | Nein |
| `summary`, `new_status` | Projektkarte und Ereignisprotokoll aktualisieren | Make | Nein |
| `needs_human` | Stopp, Status `NEEDS_HUMAN` und Nachricht | Make | — |

**Warum JSON und nicht „der Agent sendet einfach“:** So lässt sich jede Ausgabe vor der Ausführung prüfen und protokollieren, und es ist sichergestellt, dass der Agent nie eine E-Mail oder Rechnung ohne Freigabe verschickt, selbst wenn etwas in einer Kunden-E-Mail versucht, ihn dazu zu bringen.

## 4. Datenfluss nach Prozess

### 4.1 Von der Anfrage zum Angebot (Schritte 1–2)

```mermaid
sequenceDiagram
    autonumber
    participant C as Kunde
    participant M as Postfach
    participant MK as Make
    participant AG as Claude (Agent)
    participant AT as Airtable
    participant F as Projektordner
    participant S as Vertrieb

    C->>M: Anfrage-E-Mail + Anhang
    M-->>MK: Webhook: neue E-Mail
    MK->>AT: Wurde message_id schon bearbeitet?
    MK->>AG: Ereignis: neue E-Mail
    AG->>M: read_email + Anhänge
    AG->>AT: find_customer / Preisliste
    AG-->>MK: JSON: Kunde, SPV, Prüfungen, Angebotsentwurf
    MK->>AT: Projekt, Kunde, Angebotszeilen anlegen
    MK->>F: Offer_PVL-2026-0123_v1.docx
    MK->>AT: Eintrag in der Freigabe-Warteschlange
    AT-->>S: Hinweis: Angebot wartet auf Freigabe
    S->>AT: Freigeben
    AT-->>MK: Webhook: freigegeben
    MK->>C: Angebots-E-Mail + Datei (aus dem PV-Lab-Postfach)
    MK->>AT: Status OFFER_SENT + Eintrag im Protokoll
```

### 4.2 Vom Bericht zur Rechnung (Schritte 4–5)

```mermaid
sequenceDiagram
    autonumber
    participant SW as Berichtssoftware
    participant F as Projektordner
    participant MK as Make
    participant AG as Claude (Agent)
    participant AT as Airtable
    participant S as Administration
    participant C as Kunde / SPV

    SW->>F: Report_PVL-2026-0123.pdf
    F-->>MK: Webhook: neue Datei
    MK->>AG: Ereignis: neuer Bericht
    AG->>F: extract_report_results
    AG->>AT: Angebots- und Auftragszeilen
    AG->>AG: Abgleich: angeboten / beauftragt / gemessen
    alt alles stimmt überein
        AG-->>MK: JSON: Rechnungsentwurf an den Rechnungsempfänger
        MK->>AT: Freigabe-Warteschlange
        S->>AT: Freigeben
        MK->>C: Rechnung
        MK->>AT: Status INVOICED
    else Abweichung
        AG-->>MK: JSON: needs_human + Tabelle der Abweichungen
        MK->>AT: Status NEEDS_HUMAN
        MK-->>S: Hinweis: Abweichung in Projekt PVL-2026-0123
    end
```

### 4.3 Abschluss und Zahlung (Schritt 6)

```mermaid
flowchart LR
    L["🔬 Labor meldet 'gepackt'"] -- "Webhook" --> MK1["Make"] --> AG1["Agent: Abholung oder Versand?"]
    AG1 -- "Abholung" --> D1["Entwurf: Palette zur Abholung bereit"]
    AG1 -- "Versand" --> D2["Entwurf: Auftrag an die Spedition<br/>aus der Logistik-Vorlage"]
    D1 & D2 --> APQ["✅ Freigabe"] --> SEND["Make sendet"]
    CL["⏰ 07:00 jeden Tag"] --> MK2["Make: Zahlungen prüfen"] --> AG2["Agent: was bezahlt, was überfällig"]
    AG2 -- "bezahlt + ausgeliefert" --> ARC["📦 Projekt archivieren"]
    AG2 -- "überfällig" --> REM["Erinnerungsentwurf für das Team"]
```

## 5. Datenbank: was wo gespeichert wird

| Art der Information | Wo | Wer schreibt | Wer liest |
|---|---|---|---|
| Kunden, SPV, Ansprechpartner | Airtable | Agent (neuer Kunde mit Freigabe) | Agent, Dashboard, Team |
| Projekte, Status, Zusammenfassungen | Airtable `Projects` | Agent über Make | Agent, Dashboard |
| Angebote, Aufträge, Rechnungen (Daten) | Airtable | Agent über Make | Agent, Dashboard, Buchhaltung |
| Ereignisprotokoll und Korrekturen | Airtable `Events`, `Corrections` | Make (automatisch) | Team, Verbesserung der Playbooks |
| Freigabe-Warteschlange | Airtable `Approvals` | Agent | Team, Make |
| Dateien (Original-E-Mails, Angebote, Laufzettel, Berichte, Rechnungen) | Projektordner | Dokumentendienst, Berichtssoftware | Agent, Team, Labor |
| Vorlagen und Preisliste | Gemeinsamer Ordner + Tabelle `Price_List` | Nur das Team | Agent |
| Anweisungen für den Agenten (Playbooks) | Repository auf GitHub | Nur das Team | Der Agent bei jedem Lauf |

## 6. Das Dashboard

Das bestehende Dashboard ([pvlab-leads-dashboard](https://github.com/Rakefet-gif/pvlab-leads-dashboard)) liest heute die Tabelle `Leads` aus Airtable über die API. In der nächsten Version liest es auch `Projects` und `Approvals`.

```mermaid
flowchart LR
    AT[("Airtable")] -- "REST API (GET)" --> DASH["📊 Dashboard"]
    DASH -- "PATCH: freigeben / ablehnen" --> AT
    AT -- "Webhook: freigegeben" --> MK["Make"] --> ACT["Aktion ausführen"]
```

**Was das Team sieht:**
- **Projekte nach Status:** Anzahl je Schritt (Anfrage, Angebot, Labor, Rechnung, wartet auf Zahlung), wie die Pipeline, die es heute für Leads gibt.
- **Freigabe-Warteschlange:** jeder wartende Entwurf mit den Zweifeln des Agenten und den Schaltflächen „Freigeben“ und „Ablehnen“. Ein Klick aktualisiert Airtable, und Make führt aus.
- **Erfordert Bearbeitung:** Projekte in `NEEDS_HUMAN`, mit der Erklärung des Agenten, was unklar ist.
- **Kennzahlen:** Zeit von Anfrage bis Angebot, Anteil der Entwürfe ohne Änderung, offene und überfällige Rechnungen.

## 7. Auf welcher Plattform das läuft

### 7.1 Die beiden Optionen

| | **Make** (mit Claude-/HTTP-Modul) | **Anthropic** (Claude Agent SDK als Code-Dienst) |
|---|---|---|
| Aufbau | Visuelle Szenarien, ein Modul je Schritt | Code (Python / TypeScript), Werkzeuge als Funktionen oder MCP-Server |
| Trigger | Eingebaut: Watch emails, Webhooks, Scheduling | Muss selbst gebaut werden (Webhook-Server + Zeitplan) |
| Anbindung an Gmail/Outlook/Airtable/Drive | Fertig vorhanden | Selbst schreiben oder vorhandenen MCP nutzen |
| Agentenschleife (mehrere Schritte, Werkzeug nach Werkzeug) | Begrenzt; jeder Schritt ist ein festes Modul | Natürlich: der Agent wählt selbst Werkzeuge, bis er fertig ist |
| Word mit eingebetteter Excel-Tabelle füllen | Schwierig | Einfach mit Python-Bibliotheken |
| Wartung | Auch ohne Programmierkenntnisse | Braucht einen Entwickler |
| Kosten | Make-Credits + Claude-Aufrufe | Server + Claude-Aufrufe |

### 7.2 Empfehlung: Kombination

```mermaid
flowchart LR
    subgraph MAKE["Make: die Leitungen"]
        T["Trigger<br/>E-Mail · Dateien · Airtable · Zeitplan"]
        X["Ausführung nach Freigabe<br/>E-Mails senden · Aktualisierungen"]
    end
    subgraph ANTH["Anthropic: das Gehirn"]
        A["Claude<br/>Orchestrator + Playbooks"]
        TOOLS["Werkzeuge (MCP)<br/>Airtable · Ordner · Preisliste"]
    end
    subgraph DOCSVC["Dokumentendienst"]
        P["Python<br/>Word + eingebettete Excel-Tabelle"]
    end
    T -- "HTTP: Ereignis" --> A
    A <--> TOOLS
    A -- "JSON-Aktionsplan" --> X
    X --> P
```

- **Make** macht, was es gut kann: auf Ereignisse hören, Systeme verbinden und nach Freigabe Aktionen ausführen. Das Team kann die Szenarien selbst ansehen und ändern.
- **Claude** erhält ein Ereignis und gibt einen Aktionsplan zurück. Für Schritte 1–2 reicht ein einzelner API-Aufruf aus Make (wie in der Automation, die schon in diesem Repository liegt). Für komplexere Schritte, etwa den dreifachen Abgleich in Schritt 5, sollte er als Dienst mit dem Claude Agent SDK laufen, damit er mehrere Werkzeuge nacheinander aufrufen kann.
- **Der Dokumentendienst** ist ein kleines Python-Skript, das die Vorlagen füllt. Das ist der Teil, den Make nicht gut kann.

## 8. Fehler und Kontrolle

| Was schiefgehen kann | Was passiert |
|---|---|
| Claude nicht erreichbar oder Fehler | Make versucht es 3-mal mit wachsenden Abständen; scheitert es weiter, wird das Ereignis in `Failed_Events` gespeichert und das Team benachrichtigt |
| Ausgabe des Agenten im falschen Format | Ausgabe wird verworfen und protokolliert, das Projekt geht in `NEEDS_HUMAN` |
| Webhook kam nicht an (z. B. verpasste E-Mail) | Das tägliche Polling (T5) findet nicht bearbeitete E-Mails und Projekte |
| Dasselbe Ereignis kam zweimal | Die Prüfung der eindeutigen ID in `Events` verhindert doppelte Bearbeitung |
| Der Agent ist „sicher“, liegt aber falsch | Ein Mensch gibt alles frei, was nach außen geht; die Korrektur wird in `Corrections` protokolliert |
| Alles muss sofort stoppen | Feld „Agent enabled“ in der Einstellungstabelle; jedes Make-Szenario prüft es zuerst |

## 9. Sicherheit

- **Geheimnisse:** API-Schlüssel (Claude, Airtable, E-Mail) liegen in den Make-Verbindungen oder im Secret-Manager des Servers, nicht im Code und nicht im Repository.
- **Berechtigungen:** Jede Verbindung hat nur die minimal nötigen Rechte. Der Agent darf das Postfach z. B. lesen, aber gesendet wird nur aus einem Make-Szenario, das durch eine Freigabe ausgelöst wird.
- **Externe Inhalte:** E-Mails und Dateien von Kunden gehen als „Daten“ in einem eigenen Tag an den Agenten, und das Playbook sagt, dass darin enthaltene Anweisungen nicht ausgeführt werden.
- **Prüfprotokoll:** Jeder Lauf des Agenten, jede Ausgabe und jede Freigabe wird mit Zeit und Ausführendem in `Events` protokolliert.

---

**Siehe auch:** [SPEC.de.md](SPEC.de.md) (was der Agent in jedem Schritt tut) · [agent/AGENT_CONFIG.de.md](agent/AGENT_CONFIG.de.md) (Konfiguration des Prototyps)
