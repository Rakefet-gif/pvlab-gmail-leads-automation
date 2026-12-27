# practice.md: how every change is made

> שיעור 9, חלק 3 (Manage). תקף לכל שינוי בריפו, בין אם אדם עושה אותו ובין אם Claude.
> לוח המשימות: GitHub Project עם העמודות To do / In progress / Done. כל כרטיס הוא Issue. Milestones: M1 Design & Place, M2 Manage, M3 Test & Eval, M4 Deploy.

## 8 השלבים

1. **לקרוא את ה־Issue.** לנסח אותו מחדש במשפט אחד. אם הוא לא מופיע ב־[spec.md](spec.md), או סותר אותו, לעצור ולשאול.
2. **תוכנית של 3 עד 5 שורות** שמציינת אילו קבצים ישתנו. **לחכות לאישור** לפני שכותבים קוד.
3. **Branch** בשם מספר ה־Issue ותיאור קצר: `git checkout -b 12-stream-reply`.
4. **השינוי הקטן ביותר** שמקיים את כל שורות "Done when" ב־Issue. לא יותר.
5. **בדיקות:**
   - `pytest` (כל ה־suite).
   - להוסיף את ה־test שנקבע ב־Issue (שדה *Test file*).
   - אם השתנו פרומפט, כלים, מודל או effort (`order-agent/agent/prompts/`, `tools.py`, `config.yaml`), להריץ גם evals: `python evals/run_evals.py --runs 3`.
6. **לעדכן את [architecture.md](architecture.md)** אם החלטה השתנתה (שורה חדשה בטבלת Decisions).
7. **Commit** עם הכותרת של ה־Issue ומספרו: `Title (#12)`. Issue אחד = commit אחד.
8. **Pull Request** שכולל את פלט הבדיקות ואת 3 המספרים (tests, eval pass rate מול baseline, tokens לריצת eval). באג שמתגלה בדרך לא מתוקן באותו PR: פותחים לו Issue חדש.

## Never

- **Never** edit `.env`, or put a key in any file.
- **Never** touch `order-agent/agent/data/` seed data or real customer data without an Issue.
- **Never** push to `main`. Only PRs, and only when CI is green.
- **Never** skip step 5.
- **Never** give the agent a tool that sends email (spec §3).

## מה ה־CI בודק (ה־gate)

| מה נכשל | מה עושים |
|---|---|
| tests | מתקנים את הקוד |
| eval pass rate ירד מתחת ל־baseline | בודקים את המקרים שנכשלו ב־`evals/runs/`, ואם אין הסבר עושים revert |
| tokens לריצת eval קפצו ביותר מ־30% | בודקים את ה־effort, את אורך הפרומפט ואת מספר הסבבים |
