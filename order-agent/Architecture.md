# Architecture.md — ארכיטקטורת המערכת של PV Lab Order Agent

המסמך מתאר **איך הסוכן מ-[SPEC.md](SPEC.md) רץ בפועל:** מה מפעיל אותו (טריגרים), מאיפה מגיע המידע, מה הסוכן מחזיר ולאן הפלט שלו הולך, ואיך כל זה מתחבר לבסיס הנתונים ולדאשבורד.

**הבחירה בקצרה:** **Make** אחראי על "הצנרת" (להאזין לאירועים, להביא קבצים, לבצע פעולות אחרי אישור), ו-**Claude** (דרך ה-API של Anthropic) הוא "המוח" שמחליט מה לעשות. **Airtable** הוא בסיס הנתונים, והדאשבורד מציג אותו לצוות.

---

## 1. תמונת המערכת

```mermaid
flowchart LR
    subgraph SRC["מקורות מידע"]
        MAIL["📧 תיבת מייל<br/>sales@"]
        REP["📄 תיקיית דוחות<br/>תוכנת הדוחות"]
        LAB["🏭 Laufzettel<br/>סטטוס מעבדה"]
        BANK["💶 הנהלת חשבונות<br/>תשלומים"]
        CLOCK["⏰ מתזמן<br/>כל בוקר 07:00"]
    end

    subgraph TRG["שכבת טריגרים · Make"]
        W1["Webhook / Watch emails"]
        W2["Watch files"]
        W3["Watch records"]
        W4["Scheduled scenario"]
    end

    subgraph AG["הסוכן · Claude API"]
        ORCH["🤖 Orchestrator<br/>Playbook לפי שלב"]
    end

    subgraph DATA["נתונים"]
        AT[("🗂️ Airtable<br/>Customers · Projects · Offers<br/>Orders · Invoices · Events · Approvals")]
        FILES[("📁 תיקיות פרויקט<br/>SharePoint / Drive")]
        TPL[("📑 תבניות ומחירון")]
    end

    subgraph OUT["פלט"]
        DOCS["📝 מסמכים<br/>הצעה · נתוני פרויקט<br/>Laufzettel · חשבונית"]
        APQ["✅ תור אישורים"]
        NOTE["🔔 הודעות פנימיות<br/>מעבדה · צוות"]
    end

    subgraph PEOPLE["אנשים"]
        SALES["👩‍💼 מכירות ואדמיניסטרציה"]
        LABT["🔬 צוות המעבדה"]
        CUST["🏢 לקוח / SPV<br/>חברת משלוחים"]
    end

    DASH["📊 דאשבורד PV Lab"]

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
    SALES -- "אשר / ערוך / דחה" --> APQ
    APQ -- "אושר: Make שולח" --> CUST
    AT --> DASH --> SALES
    LABT -- "מעדכנים Laufzettel" --> LAB
```

**איך קוראים את התרשים:** משמאל לימין. אירוע מגיע ממקור מידע, Make מזהה אותו ומפעיל את הסוכן, הסוכן קורא וכותב לבסיס הנתונים ולתיקיות ויוצר טיוטות. שום דבר לא יוצא ללקוח לפני שאדם אישר בתור האישורים.

## 2. מה מפעיל את הסוכן (טריגרים)

הסוכן לא "רץ כל הזמן". הוא מופעל רק כשקורה משהו. כל טריגר שולח לסוכן **אירוע** קטן ומובנה, והסוכן טוען בעצמו את שאר המידע מבסיס הנתונים.

| # | אירוע | מקור | איך מזהים (Webhook או Polling) | שלב ב-SPEC | מה נשלח לסוכן |
|---|---|---|---|---|---|
| T1 | מייל חדש בתיבת הפניות | Outlook / Gmail | **Webhook** (Microsoft Graph subscription או Gmail Push), ובגיבוי Polling כל 5 דקות | 1, 3 | message_id, שולח, נושא |
| T2 | דוח חדש נשמר בתיקייה | SharePoint / Drive | **Webhook** של שינוי קבצים בתיקייה | 4 → 5 | file_id, מספר פרויקט משם הקובץ |
| T3 | המעבדה סימנה "ארוז" | Laufzettel / Airtable | **Webhook** של Airtable (שינוי רשומה) | 6 | project_id, שדה שהשתנה |
| T4 | אדם אישר או ערך טיוטה | תור האישורים | **Webhook** מכפתור "אשר" | כל השלבים | approval_id, החלטה, תיקונים |
| T5 | בדיקה יומית | מתזמן Make | **Scheduled** (07:00 כל יום עבודה) | 2, 6 | רשימת פרויקטים "תקועים": הצעות בלי תשובה, חשבוניות שעבר מועדן |
| T6 | תשלום התקבל | הנהלת חשבונות / בנק | **Polling** יומי (חלק מ-T5), כי רוב מערכות הבנק לא שולחות Webhook | 6 | invoice_id, סכום, תאריך |

**למה Webhook ברוב המקרים:** לפי מה שלמדנו במשימת "API מול Webhook", Webhook מפעיל את הסוכן מיד כשהאירוע קורה, ולא מבזבז הרצות (וקרדיטים ב-Make) על בדיקות ריקות. Polling נשאר רק למקורות שלא יודעים לשלוח Webhook, ולבדיקה יומית מתוכננת.

**הגנה מכפילויות:** כל אירוע נושא מזהה ייחודי (message_id, file_id, approval_id). לפני הפעלת הסוכן Make בודק בטבלת `Events` אם האירוע כבר טופל. כך מייל שמגיע פעמיים, או Webhook שנשלח שוב, לא יוצר פרויקט כפול.

## 3. מה הסוכן מחזיר ומה עושים עם הפלט

הסוכן **לא** מבצע פעולות ישירות במערכות חיצוניות. בכל הפעלה הוא מחזיר **תוכנית פעולה במבנה קבוע (JSON)**. Make מאמת אותה ומבצע רק את מה שמותר בלי אישור. כל השאר נכנס לתור האישורים.

### 3.1 מבנה הפלט

```json
{
  "project_id": "PVL-2026-0123",
  "stage": "offer",
  "new_status": "OFFER_APPROVAL",
  "summary": "BayWa r.e. ביקשה EL + STC ל-200 מודולים. חסר סוג מודול. SPV: Solarpark Brandenburg 3 GmbH.",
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
     "doubts": ["סוג המודול לא צוין, נשאל במייל"]}
  ],
  "notifications": [],
  "needs_human": null
}
```

### 3.2 לאן כל חלק בפלט הולך

```mermaid
flowchart TD
    OUT["פלט הסוכן (JSON)"] --> V{"אימות<br/>מבנה תקין?<br/>ביטחון מעל הסף?"}
    V -- "לא" --> NH["סטטוס NEEDS_HUMAN<br/>+ הודעה לצוות"]
    V -- "כן" --> SPLIT{{"פיצול לפי סוג"}}
    SPLIT --> DU["data_updates"] --> AT[("Airtable")]
    SPLIT --> DOC["documents"] --> GEN["מילוי תבנית Word / Excel"] --> FILES[("תיקיית פרויקט")]
    SPLIT --> APR["approvals"] --> Q["תור אישורים ב-Airtable"]
    SPLIT --> NOTI["notifications"] --> TEAMS["Teams / מייל פנימי"]
    SPLIT --> LOG["summary + status"] --> EV[("Events + Projects")]
    Q -- "אשר" --> EXEC["Make מבצע:<br/>שליחת מייל · חשבונית · בקשת משלוח"]
    Q -- "ערוך" --> CORR[("Corrections")] --> EXEC
    Q -- "דחה" --> BACK["חזרה לסוכן עם הסבר"]
    EXEC --> CUST["לקוח / SPV / חברת משלוחים"]
    AT & EV --> DASH["📊 דאשבורד"]
```

| חלק בפלט | מה עושים איתו | מי מבצע | צריך אישור? |
|---|---|---|---|
| `data_updates` | כתיבה לטבלאות ב-Airtable | Make | לא (מלבד לקוח חדש ושינוי פרטי חיוב) |
| `documents` | מילוי התבנית ושמירה בתיקיית הפרויקט | שירות מסמכים (Python) שמופעל מ-Make | הקובץ נוצר כטיוטה |
| `approvals` | רשומה בתור האישורים עם הטיוטה והספקות | Make | **כן**, זו בדיוק המטרה |
| `notifications` | הודעה פנימית למעבדה או לצוות | Make | לא |
| `summary`, `new_status` | עדכון כרטיס הפרויקט ויומן האירועים | Make | לא |
| `needs_human` | עצירה, סטטוס `NEEDS_HUMAN` והודעה | Make | — |

**למה JSON ולא "הסוכן פשוט שולח":** כך אפשר לבדוק כל פלט לפני ביצוע, לרשום אותו ביומן, ולוודא שהסוכן לעולם לא שולח מייל או חשבונית בלי אישור, גם אם משהו בתוך מייל של לקוח ניסה לשכנע אותו לעשות זאת.

## 4. זרימת מידע לפי תהליך

### 4.1 מפנייה להצעת מחיר (שלבים 1–2)

```mermaid
sequenceDiagram
    autonumber
    participant C as לקוח
    participant M as תיבת מייל
    participant MK as Make
    participant AG as Claude (סוכן)
    participant AT as Airtable
    participant F as תיקיית פרויקט
    participant S as מכירות

    C->>M: מייל בקשה + קובץ מצורף
    M-->>MK: Webhook: מייל חדש
    MK->>AT: האם message_id כבר טופל?
    MK->>AG: אירוע: מייל חדש
    AG->>M: read_email + קבצים מצורפים
    AG->>AT: find_customer / מחירון
    AG-->>MK: JSON: לקוח, SPV, בדיקות, טיוטת הצעה
    MK->>AT: יצירת פרויקט, לקוח, שורות הצעה
    MK->>F: Offer_PVL-2026-0123_v1.docx
    MK->>AT: רשומה בתור האישורים
    AT-->>S: הודעה: הצעה מחכה לאישור
    S->>AT: אשר
    AT-->>MK: Webhook: אושר
    MK->>C: מייל הצעה + קובץ (מהתיבה של PV Lab)
    MK->>AT: סטטוס OFFER_SENT + אירוע ביומן
```

### 4.2 מדוח לחשבונית (שלבים 4–5)

```mermaid
sequenceDiagram
    autonumber
    participant SW as תוכנת הדוחות
    participant F as תיקיית פרויקט
    participant MK as Make
    participant AG as Claude (סוכן)
    participant AT as Airtable
    participant S as אדמיניסטרציה
    participant C as לקוח / SPV

    SW->>F: Report_PVL-2026-0123.pdf
    F-->>MK: Webhook: קובץ חדש
    MK->>AG: אירוע: דוח חדש
    AG->>F: extract_report_results
    AG->>AT: שורות הצעה + הזמנה
    AG->>AG: השוואה: הוצע / הוזמן / נמדד
    alt הכול תואם
        AG-->>MK: JSON: טיוטת חשבונית לישות החיוב
        MK->>AT: תור אישורים
        S->>AT: אשר
        MK->>C: חשבונית
        MK->>AT: סטטוס INVOICED
    else יש פער
        AG-->>MK: JSON: needs_human + טבלת פערים
        MK->>AT: סטטוס NEEDS_HUMAN
        MK-->>S: הודעה: פער בפרויקט PVL-2026-0123
    end
```

### 4.3 סגירה ותשלום (שלב 6)

```mermaid
flowchart LR
    L["🔬 מעבדה מסמנת 'ארוז'"] -- "Webhook" --> MK1["Make"] --> AG1["סוכן: איסוף או משלוח?"]
    AG1 -- "איסוף" --> D1["טיוטה: המשטח מוכן לאיסוף"]
    AG1 -- "משלוח" --> D2["טיוטה: בקשה לחברת משלוחים<br/>מתבנית לוגיסטיקה"]
    D1 & D2 --> APQ["✅ אישור"] --> SEND["Make שולח"]
    CL["⏰ 07:00 כל יום"] --> MK2["Make: בדיקת תשלומים"] --> AG2["סוכן: מה שולם, מה באיחור"]
    AG2 -- "שולם + נשלח" --> ARC["📦 ארכוב הפרויקט"]
    AG2 -- "באיחור" --> REM["טיוטת תזכורת לצוות"]
```

## 5. בסיס הנתונים: מה נשמר איפה

| סוג מידע | איפה | מי כותב | מי קורא |
|---|---|---|---|
| לקוחות, SPV, אנשי קשר | Airtable | הסוכן (לקוח חדש באישור) | סוכן, דאשבורד, צוות |
| פרויקטים, סטטוסים, סיכומים | Airtable `Projects` | הסוכן דרך Make | סוכן, דאשבורד |
| הצעות, הזמנות, חשבוניות (נתונים) | Airtable | הסוכן דרך Make | סוכן, דאשבורד, הנהלת חשבונות |
| יומן אירועים ותיקונים | Airtable `Events`, `Corrections` | Make (אוטומטית) | צוות, שיפור ה-Playbooks |
| תור אישורים | Airtable `Approvals` | הסוכן | צוות, Make |
| קבצים (מיילים מקוריים, הצעות, Laufzettel, דוחות, חשבוניות) | תיקיית פרויקט | שירות המסמכים, תוכנת הדוחות | סוכן, צוות, מעבדה |
| תבניות ומחירון | תיקייה משותפת + טבלת `Price_List` | צוות בלבד | סוכן |
| הוראות לסוכן (Playbooks) | ריפו ב-GitHub | צוות בלבד | הסוכן בכל הפעלה |

## 6. הדאשבורד

הדאשבורד הקיים ([pvlab-leads-dashboard](https://github.com/Rakefet-gif/pvlab-leads-dashboard)) קורא היום את טבלת `Leads` מ-Airtable דרך ה-API. בגרסה הבאה הוא יקרא גם את `Projects` ו-`Approvals`.

```mermaid
flowchart LR
    AT[("Airtable")] -- "REST API (GET)" --> DASH["📊 דאשבורד"]
    DASH -- "PATCH: אשר / דחה" --> AT
    AT -- "Webhook: אושר" --> MK["Make"] --> ACT["ביצוע הפעולה"]
```

**מה הצוות רואה:**
- **פרויקטים לפי סטטוס:** כמה בכל שלב (בקשה, הצעה, מעבדה, חשבונית, ממתין לתשלום), כמו ה-Pipeline שיש היום ללידים.
- **תור אישורים:** כל טיוטה שמחכה, עם הספקות של הסוכן וכפתורי "אשר" ו"דחה". לחיצה מעדכנת את Airtable, ו-Make מבצע.
- **דורש טיפול:** פרויקטים ב-`NEEDS_HUMAN`, עם ההסבר של הסוכן מה לא ברור.
- **מדדים:** זמן מפנייה להצעה, אחוז טיוטות שאושרו בלי שינוי, חשבוניות פתוחות ובאיחור.

## 7. על איזו פלטפורמה זה רץ

### 7.1 שתי האפשרויות שלמדנו

| | **Make** (עם מודול Claude / HTTP) | **Anthropic** (Claude Agent SDK כשירות קוד) |
|---|---|---|
| איך בונים | תרחישים ויזואליים, מודול לכל שלב | קוד (Python / TypeScript), הכלים מוגדרים כפונקציות או כשרת MCP |
| טריגרים | מובנים: Watch emails, Webhooks, Scheduling | צריך לבנות לבד (שרת Webhooks + מתזמן) |
| חיבורים ל-Gmail/Outlook/Airtable/Drive | מוכנים | צריך לכתוב או להשתמש ב-MCP קיים |
| לולאת סוכן (כמה צעדים, כלי אחרי כלי) | מוגבלת; כל צעד הוא מודול קבוע | טבעית: הסוכן בוחר כלים לבד עד שסיים |
| מילוי Word עם Excel מוטמע | קשה | קל עם ספריות Python |
| מי יכול לתחזק | גם מי שלא מתכנת | צריך מפתח |
| עלות | לפי קרדיטים של Make + קריאות ל-Claude | שרת + קריאות ל-Claude |

### 7.2 ההמלצה: שילוב

```mermaid
flowchart LR
    subgraph MAKE["Make: הצנרת"]
        T["טריגרים<br/>מייל · קבצים · Airtable · מתזמן"]
        X["ביצוע אחרי אישור<br/>שליחת מיילים · עדכונים"]
    end
    subgraph ANTH["Anthropic: המוח"]
        A["Claude<br/>Orchestrator + Playbooks"]
        TOOLS["כלים (MCP)<br/>Airtable · תיקיות · מחירון"]
    end
    subgraph DOCSVC["שירות מסמכים"]
        P["Python<br/>Word + Excel מוטמע"]
    end
    T -- "HTTP: אירוע" --> A
    A <--> TOOLS
    A -- "JSON תוכנית פעולה" --> X
    X --> P
```

- **Make** עושה את מה שהוא טוב בו: להאזין לאירועים, להתחבר למערכות ולבצע פעולות אחרי אישור. הצוות יכול לראות ולשנות את התרחישים בעצמו.
- **Claude** מקבל אירוע ומחזיר תוכנית פעולה. בשלבים 1–2 מספיקה קריאה אחת ל-API מתוך Make (כמו באוטומציה שכבר בנינו בריפו). בשלבים מורכבים יותר, כמו ההשוואה המשולשת בשלב 5, כדאי להריץ אותו כשירות עם Claude Agent SDK, כדי שיוכל להפעיל כמה כלים ברצף.
- **שירות המסמכים** הוא סקריפט Python קטן שממלא את התבניות. זה החלק ש-Make לא יודע לעשות טוב.

## 8. תקלות ובקרה

| מה יכול להיכשל | מה קורה |
|---|---|
| Claude לא זמין או מחזיר שגיאה | Make מנסה שוב 3 פעמים בהפרשים גדלים; אם עדיין נכשל, האירוע נשמר בטבלת `Failed_Events` ונשלחת הודעה לצוות |
| הפלט של הסוכן לא במבנה הנכון | הפלט נדחה, נרשם ביומן, והפרויקט עובר ל-`NEEDS_HUMAN` |
| Webhook לא הגיע (למשל, מייל פוספס) | ה-Polling היומי (T5) תופס מיילים ופרויקטים שלא טופלו |
| אותו אירוע הגיע פעמיים | בדיקת המזהה הייחודי ב-`Events` מונעת טיפול כפול |
| הסוכן "בטוח" אבל טועה | אדם מאשר כל יציאה החוצה; התיקון נרשם ב-`Corrections` |
| צריך לעצור הכול | שדה "Agent enabled" בטבלת ההגדרות; כל תרחיש ב-Make בודק אותו ראשון |

## 9. אבטחה

- **סודות:** מפתחות API (Claude, Airtable, מייל) נשמרים בחיבורים של Make או במנהל סודות של השרת, לא בקוד ולא בריפו.
- **הרשאות:** לכל חיבור ההרשאות המינימליות. למשל, לסוכן יש קריאה לתיבת המייל, אבל השליחה נעשית רק מתרחיש Make שמופעל מאישור.
- **תוכן חיצוני:** מיילים וקבצים של לקוחות מועברים לסוכן כ"נתונים" בתוך תגית נפרדת, וה-Playbook אומר לא לבצע הוראות שמופיעות בהם.
- **ביקורת:** כל הפעלה של הסוכן, כל פלט וכל אישור נרשמים ב-`Events` עם זמן ומבצע.

---

**קשור:** [SPEC.md](SPEC.md) (מה הסוכן עושה בכל שלב) · [README](../README.md) (האוטומציות הקיימות בריפו)
