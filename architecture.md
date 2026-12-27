# architecture.md: PV Lab Order Agent, v1

> שיעור 9, חלק 1 (Design) וחלק 2 (Place). מממש את [spec.md](spec.md).
> הפירוט של הטריגרים, הפלט וזרימת הנתונים בשלבים 1 עד 6 נמצא ב־[order-agent/Architecture.md](order-agent/Architecture.md).
> כל שינוי בהחלטה כאן מתעדכן בטבלת [Decisions](#decisions) ([practice.md](practice.md) שלב 6).

## Components

ארבע שכבות, מודל חיצוני וטריגר מתוזמן:

```mermaid
flowchart LR
  subgraph UI["1 · UI"]
    DASH["Dashboard<br/>(pvlab-leads-dashboard)"]
  end
  subgraph BE["2 · Backend + agent loop"]
    MAKE["Make scenario<br/>Gmail → webhook"]
    WORKER["agent-worker<br/>Python · order-agent/agent"]
    SENDER["Make scenario<br/>send approved email"]
  end
  subgraph DB["3 · Database"]
    AT[("Airtable<br/>customers · projects · offers<br/>drafts · approvals · events · usage")]
  end
  subgraph TOOLS["4 · Tools"]
    T["10 tools<br/>find_customer · search_price_list<br/>generate_offer_document · draft_email<br/>request_approval · submit_result …"]
  end
  CRON(["cron 07:30<br/>morning digest"])
  MODEL{{"Anthropic API<br/>claude-sonnet-5-5"}}

  MAKE -->|new email| WORKER
  WORKER <-->|messages + tool_use| MODEL
  WORKER --> T --> AT
  DASH -->|read / approve| AT
  AT -->|approved| SENDER
  CRON --> WORKER
```

| רכיב | מה הוא עושה | קוד |
|---|---|---|
| Make: Gmail trigger | בודק את תיבת sales כל 5 דקות, מסנן קבצים מעל 10 MB ושולח את המייל ל־worker | [blueprints/](blueprints/) |
| agent-worker | מריץ את לולאת הסוכן: בודק מגבלות, קורא למודל, מריץ כלים ורושם שימוש | [order-agent/agent/pvlab_agent/agent.py](order-agent/agent/pvlab_agent/agent.py) |
| Tools | 10 כלים. אין כלי ששולח מייל | [tools.py](order-agent/agent/pvlab_agent/tools.py) |
| Limits | מגבלת שולח, תקרת $ יומית, חיתוך טקסט ורישום טוקנים | [limits.py](order-agent/agent/pvlab_agent/limits.py) |
| Database | Airtable. בריפו יש תחליף מקומי (JSON) עם אותן טבלאות | [store.py](order-agent/agent/pvlab_agent/store.py) |
| Dashboard | תור אישורים, עלות ושימוש | [pvlab-leads-dashboard](https://github.com/Rakefet-gif/pvlab-leads-dashboard) |
| Make: sender | שולח את הטיוטה **רק** כש־`approvals.decision = approved` | Make |

## Flows

| Flow | Job | סוג | מה קורה |
|---|---|---|---|
| F1 | J1 | **async job** | Make ← מייל חדש → webhook ל־worker → `check_sender` → לולאת הסוכן (עד 15 סבבים) → הצעה + טיוטה + אישור ממתין → `submit_result` |
| F2 | J2 | **request/response + webhook** | אדם מאשר בדשבורד → Airtable מתעדכן → Make שולח את המייל ששמור בטיוטה. הסוכן לא מעורב |
| F3 | J3 | **scheduled** | cron 07:30 (Europe/Berlin) → שאילתה על approvals ו־projects → מייל סיכום לצוות |
| F4 | J4 | **request/response** | הדשבורד קורא את טבלת `usage` |

אין streaming ב־v1 (spec §4).

```mermaid
sequenceDiagram
  participant G as Gmail / Make
  participant W as agent-worker
  participant L as Limits
  participant M as Claude (Anthropic)
  participant A as Airtable
  G->>W: new email (JSON)
  W->>L: check_sender(from)
  alt more than 5 per hour
    L-->>W: RATE_LIMITED (no model call)
  else allowed
    loop up to 15 turns
      W->>L: can_spend(today)?
      W->>M: messages.create(tools, effort=medium)
      M-->>W: tool_use + usage
      W->>L: record(usage) → $
      W->>A: tool call (find_customer, …)
    end
    W->>A: offer + draft + approval (pending)
  end
```

## Storage

| טבלה | שדות עיקריים | נכתב על ידי |
|---|---|---|
| customers | id, name, vat_id, domain, language, status | find/create_customer |
| billing_entities | id, customer_id, name, address | upsert_billing_entity |
| projects | id, customer_id, source_message_id (ייחודי), status | create_project |
| offers | offer_no, project_id, lines, net, vat, gross, file | generate_offer_document |
| drafts | id, to, subject, body, status = draft | draft_email |
| approvals | id, draft_id, doubts, decision | request_approval / דשבורד |
| events | at, project_id, kind, detail | כל קריאה לכלי |
| usage | date, model_calls, input/output tokens, usd, sender log | limits.py |

**החלטה: Airtable ולא Postgres ב־v1.** פחות מ־1,000 פרויקטים בשנה, הצוות כבר עובד ב־Airtable והדשבורד קורא ממנו. `Store` חושף רק `all / get / insert / update`, כך שמעבר ל־Postgres מחליף מחלקה אחת. **מה ישנה את ההחלטה:** יותר מ־50,000 רשומות, צורך בטרנזקציות, או ריצות מקבילות שכותבות לאותה טבלה.

## Model

| | ערך | למה |
|---|---|---|
| מודל | `claude-sonnet-5-5` | שימוש בכלים ברמה גבוהה במחיר סביר (2 $ / 10 $ למיליון טוקנים, input/output) |
| effort | `medium` | העבודה היא חיפוש במחירון ומילוי שדות. `high` מוסיף טוקנים בלי שיפור ב־evals. `low` מפספס שאלות פתוחות |
| thinking | `adaptive` | המודל מחליט מתי לחשוב (למשל במייל עם prompt injection) |
| max_tokens | 8,000 | תשובה אחת כוללת לכל היותר טיוטת מייל ורשימת שורות |
| max_turns | 15 | ריצה רגילה לוקחת 8 עד 10 סבבים |
| מודל שופט ל־evals | `claude-haiku-5-5` | בודק ניסוח לפי rubric בלבד. זול, ולא אותו מודל שנבדק |

## Limits

שלוש שכבות, עם מספרים (spec §6):

| שכבה | מגבלה | מה קורה כשחוצים אותה | קוד |
|---|---|---|---|
| 1. לכל משתמש לשעה | 5 ריצות לשולח, 40 ביום | `RATE_LIMITED` לפני קריאה למודל, ונרשם אירוע | `Limits.check_sender` |
| 2. לדקה מול המודל | 429 או 5xx → ה־SDK מנסה שוב עד 4 פעמים עם backoff אקספוננציאלי. ב־Tier נמוך: ריצה אחת בכל פעם | אחרי 4 ניסיונות: שגיאה, והמייל חוזר לתור של Make | `anthropic.Anthropic(max_retries=4)` |
| 3. ליום ב־$ | 10 $ | `BUDGET_EXCEEDED` לפני הקריאה הבאה. הסוכן לא ממשיך, ואדם מקבל את המייל | `Limits.can_spend` |

כל קריאה למודל נרשמת עם `input_tokens`, `output_tokens` ו־`usd` (מתוך `resp.usage`).

## Hosting

*Place, שיעור 9 חלק 2. ההקמה בפועל היא בשיעור 10 (Issue #12).*

| מה | איפה |
|---|---|
| agent-worker | Railway service (Python 3.12) |
| morning digest | Railway cron service, `30 6 * * 1-5` (UTC, כלומר 07:30 בחורף בגרמניה) |
| Database | Airtable (בהמשך Railway Postgres, ראו Decisions) |
| המודל | Anthropic API |
| טריגר מייל ושליחה | Make |
| סודות | Railway Variables |

### Resource sheet

הערכות. מתעדכנות אחרי הרצת ה־baseline האמיתי (Issue #11):

| משאב | הערכה | חישוב |
|---|---|---|
| בקשות ביום | 15 (שיא 40) | נפח המיילים של sales היום |
| קריאות למודל לריצה | 8–10 | סבב לכל שלב: לקוח, מחירון, פרויקט, הצעה, טיוטה, אישור, תוצאה |
| טוקנים לריצה | כ־90,000 input ו־5,000 output | ההקשר גדל בכל סבב: 9 × 4k בסיס + 1.2k לסבב |
| עלות לריצה | כ־0.23 $ | 90k × 2 $/M + 5k × 10 $/M |
| עלות ליום | כ־3.5 $ (שיא כ־9 $) | לכן התקרה היא 10 $ |
| vCPU / זיכרון | 0.5 vCPU, 512 MB | רוב הזמן מחכים לרשת. python-docx קל |
| מקביליות | 1 ב־Tier נמוך, 2 אחרי שדרוג | כ־120k input tokens לדקה בשתי ריצות במקביל. לבדוק מול מגבלות ה־Tier ב־Console |
| Disk | אין (Railway ephemeral). הקבצים ב־Airtable | — |

## Secrets

| שם | איפה | בגיט? |
|---|---|---|
| `ANTHROPIC_API_KEY` | Railway Variables, GitHub Actions secret (ל־evals), `.env` מקומי | לא |
| `AIRTABLE_TOKEN`, `AIRTABLE_BASE_ID` | Railway Variables, `.env` | לא |
| `MAKE_WEBHOOK_SECRET` | Railway Variables, Make | לא |

- `.env` נמצא ב־[.gitignore](.gitignore). ב־[.env.example](.env.example) יש שמות בלבד.
- בדיקה: `tests/test_no_secrets.py` סורק קבצים, ו־CI מריץ `git log -p --all | grep sk-ant` על כל ההיסטוריה.
- הסוכן לא רואה סודות: הם לא נכנסים לפרומפט ולא לקלט של כלים.

## Decisions

| תאריך | בחירה | למה | מה ישנה את זה |
|---|---|---|---|
| 2026-12-02 | לסוכן אין כלי שליחה. רק Make שולח, אחרי אישור | טעות במחיר מול לקוח עולה יותר מכמה דקות המתנה | evals של 99% לאורך 3 חודשים, ובקשה מפורשת של PV Lab |
| 2026-12-02 | Airtable ולא Postgres | הצוות כבר שם, נפח קטן | 50k רשומות, טרנזקציות, ריצות מקבילות |
| 2026-12-03 | `claude-sonnet-5-5`, effort medium | איזון בין דיוק לעלות (ראו Model) | ירידה ב־evals: לנסות high. עלות גבוהה: לנסות low |
| 2026-12-27 | async job ולא streaming | אף אחד לא מחכה מול המסך | צ'אט עם הסוכן בדשבורד |
| 2026-12-27 | תקרה יומית של 10 $ | כ־3 פעמים העלות הצפויה (resource sheet) | נפח גבוה יותר שמתועד ב־`usage` |
| 2026-12-27 | 5 ריצות לשולח לשעה | לקוח אמיתי לא שולח יותר. לולאת auto-reply כן | לקוח עם הרבה פרויקטים במקביל: רשימת חריגים |
| 2026-12-27 | Railway (service + cron) | שירות אחד, cron ו־Variables במקום אחד | צורך ב־GPU או בתאימות נתונים לאיחוד האירופי (אז שרת באיחוד) |
