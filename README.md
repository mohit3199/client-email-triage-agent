# Client Email Triage Agent

[![Run project](https://github.com/mohit3199/client-email-triage-agent/actions/workflows/run.yml/badge.svg)](https://github.com/mohit3199/client-email-triage-agent/actions/workflows/run.yml)

**▶ [Open the live dashboard](https://mohit3199.github.io/client-email-triage-agent/)**

![Dashboard preview](docs/preview.png)


An AI agent that reads incoming client emails for a telecom anti-fraud and reporting team, then decides **category, priority, owning team and escalation**, checks live system status, and drafts a reply grounded in facts.

> Emails, clients and system status in this repo are **fictional**, written for the demo.

## Why

Operations teams get mixed queues: fraud alerts, late reports, outages, billing questions and thank-you notes all arrive in one inbox. The urgent ones (fraud happening now, alerts down, an angry repeat complaint) get buried. Replies often promise fix times nobody has checked.

The agent:

1. Sorts every email into one of 11 categories and P1 / P2 / P3.
2. **Calls tools before answering:** it checks pipeline status, the approved FAQ and the SLA table, so replies never promise what the system can't deliver.
3. Routes each email to a team, sets a respond-by time and flags escalations.
4. Writes a draft reply for a human to approve. Nothing is sent automatically.

## How the agent works

```
email ──► model ──► tool call? ──yes──► get_pipeline_status / get_faq / get_sla ──► result back to model ─┐
            ▲                                                                                           │
            └───────────────────────────────────────────────────────────────────────────────────────────┘
                      │ no more tools needed
                      ▼
               submit_triage {category, priority, sentiment, escalate, summary, draft_reply}
                      ▼
        triage_results.csv  +  drafts/<id>.md   (human reviews before sending)
```

Two modes share the same tools and output:

| Mode | Use |
| --- | --- |
| `--provider rules` | Offline keyword agent. No API key; good for demos and as a fallback. |
| `--provider anthropic` | LLM agent with tool use via the Anthropic API. |

If the LLM fails on an email, it goes to the queue as P2 + escalated for manual triage instead of being dropped.

## Results on the 18 sample emails (rules mode)

| Priority | Emails | Examples |
| --- | --- | --- |
| P1 | 6 | Live bot attack, alerts stopped, API returning 500, angry repeat data complaint |
| P2 | 6 | Count mismatch, invoice query, delayed hourly data |
| P3 | 6 | Access request, meeting, feature request, thank-you |

Example draft (E007, alerts stopped):

> Thank you for flagging this. We have logged it as P1 and the Tech Operations team is on it. Current status: Alert mailer queue backed up since 06:00; engineering restarting service. Expected resolution: within 1 hour.

## Run it

```bash
pip install -r requirements.txt

# offline demo
python triage_agent.py
python build_dashboard.py      # writes docs/index.html

# LLM agent
export ANTHROPIC_API_KEY=...        # Windows: set ANTHROPIC_API_KEY=...
python triage_agent.py --provider anthropic --model claude-sonnet-5-5

# tests (LLM loop tested with a scripted fake client)
python -m pytest tests -q
```

Output goes to `output/triage_results.csv` (Power BI-ready: one row per email with team, SLA and respond-by time) and `output/drafts/`. Logs go to the console and `logs/`.

## Built with

Python · Anthropic tool-use API · Google Antigravity (agent-assisted development) · pytest

## Next steps

- Connect to a real inbox (Gmail / Outlook API) in read-only mode.
- Post P1 escalations to Slack or Teams.
- Power BI view of queue volume, SLA breaches and category trends from `triage_results.csv`.
