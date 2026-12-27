# evals/

הקוד יכול להיות תקין והסוכן עדיין יכול לטעות. tests בודקים קוד (דטרמיניסטי), ו־evals בודקים את הסוכן (לא דטרמיניסטי). לכן כל מקרה רץ 3 פעמים ונמדד שיעור המעבר.

| קובץ | מה הוא |
|---|---|
| [cases.yaml](cases.yaml) | 15 מקרים: קלט (מייל) ו־expect |
| [grader.py](grader.py) | בדיקות מדויקות על קריאות לכלים ועל שדות מתוך יומן האירועים. `judge()` בודק ניסוח עם מודל שני לפי [rubric.md](rubric.md) |
| [run_evals.py](run_evals.py) | מריץ, מדפיס את 3 המספרים, כותב שורה ל־history.csv ומחזיר exit 1 כשה־gate נכשל |
| [history.csv](history.csv) | שורה לכל הרצה: pass rate, טוקנים ו־$ |
| `runs/` | פלט של כל ריצה (לא בגיט). כאן בודקים למה מקרה נכשל |

```bash
python evals/run_evals.py --runs 3 --judge     # Claude אמיתי, צריך ANTHROPIC_API_KEY
python evals/run_evals.py --mock               # בלי מפתח: רק 2 המקרים שיש להם mock
```

**Gate:** pass rate של 90% לפחות, ירידה של לא יותר מ־10 נקודות מה־baseline, וקפיצה של לא יותר מ־30% בטוקנים לריצה.

> ה־baseline הנוכחי ב־history.csv הוא **mock** (אין עדיין מפתח API). baseline אמיתי: Issue #11.
