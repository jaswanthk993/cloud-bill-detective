# PRD: Cloud Bill Detective

**Owner:** Jaswanth | **Event:** Code Vipassana S17 Skill-Ville | **Deadline:** Jan 31, 2027
**Repo:** https://github.com/jaswanthk993/cloud-bill-detective

## 1. Problem
Small teams on Google Cloud get a bill they cannot explain. Waste hides in idle machines, forgotten test resources and heavy queries. Finding it by hand takes days.

## 2. Goal
Ask "Why did my bill jump?" and get the cause, the monthly cost (USD and INR) and the fix command in seconds. Ship it as an **Agent Skill** (plus repo and technical blog) for Skill-Ville.

## 3. Users
- Startup developer who owns the GCP bill.
- Founder who wants a weekly "where can I save" report.
- Judges who run the skill end to end from a clean clone.

## 4. Scope
**In (must ship)**
1. Skill: `skills/cloud-bill-detective/SKILL.md` that any coding agent can follow.
2. Synthetic bill generator with 5 planted leaks and an answer key.
3. Offline leak detector and scorer (recall 100%, zero false alarms on practice data).
4. BigQuery: tables, ARIMA_PLUS forecast, anomaly detection, waste rules.
5. ADK multi-agent app (orchestrator + spend analyst, forecaster, waste finder, action writer).
6. README with quick start, status and architecture.
7. Technical blog draft.

**Should ship:** AlloyDB live leak table, Knowledge Catalog descriptions, Iceberg history tables, MCP Toolbox for BigQuery access.
**Out:** auto-fixing resources, multi-cloud, a web dashboard, paid services beyond free credits.

## 5. Functional requirements
| ID | Requirement | Acceptance test |
|---|---|---|
| F1 | Generate 90 days of fake billing + resources + `leaks.json` | Same seed gives same files |
| F2 | Detect idle VM, unattached disk, BigQuery full scan, Cloud Run min-instances, forgotten test cluster | `evals/score.py` prints Recall 100%, no false alarms |
| F3 | Report each leak with resource, monthly USD and INR, reason, fix command | Test `test_report_has_inr_and_fix` passes |
| F4 | Forecast next 30 days per service | `forecast_30d` table has rows for each service |
| F5 | Flag cost spikes | `cost_anomalies` shows the day the BigQuery leak starts |
| F6 | Agent answers "why did my bill jump", "biggest leak", "weekly report" | Manual demo script passes |
| F7 | Agents are read-only | `is_safe_select` blocks every write; no tool runs a fix |
| F8 | Skill works from a clean clone | Fresh Cloud Shell run follows SKILL.md with no edits |

## 6. Non-functional requirements
- **Safety:** read-only everywhere. Fix commands are text for a human.
- **Cost:** stay within free credits. Set a budget alert before any run.
- **Clarity:** plain English in README and SKILL.md.
- **Repeatable:** seeded data, tests in `pytest`.
- **Honesty:** README states what is tested and what is not.

## 7. Success metrics
- 5/5 planted leaks found, 0 false alarms.
- A judge reaches a report in under 15 minutes from clone.
- Blog and repo submitted before Jan 31, 2027 at goo.gle/skill-ville-challenge.

## 8. Milestones
| Dates | Deliverable |
|---|---|
| Dec 13-20 | Finish 5 labs, claim credits, note reusable pieces |
| Dec 21-27 | Data in BigQuery, models running live |
| Dec 28-Jan 3 | AlloyDB, agents, Cloud Run deploy |
| Jan 4-10 | Skill hardened by a clean-project run |
| Jan 11-17 | Blog and 90-second demo |
| Jan 18-25 | Polish and submit |

## 9. Risks
| Risk | Plan |
|---|---|
| SQL or agents fail on live GCP | Run early (Dec 21-27), fix, then update README status |
| Credits run out | Budget alert; use synthetic data |
| Lab steps differ from assumptions | Re-read each lab repo after cloning and adapt |
| Too similar to other entries | Lead the blog with the planted-leak scoring and the read-only safety design |
