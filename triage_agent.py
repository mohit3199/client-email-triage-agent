#!/usr/bin/env python3
"""
Client Email Triage Agent

Reads client emails and, for each one, decides:
  - category (fraud alert, data discrepancy, outage, billing, ...)
  - priority P1 / P2 / P3 and the SLA that applies
  - which team owns it
  - whether to escalate
  - a draft reply grounded in live system status and the FAQ

It works as a tool-using agent. The model can call these tools before it decides:
  get_pipeline_status  - live status of reports, alerts, API and data feeds
  get_faq              - approved answers to common questions
  get_sla              - response-time target for a priority
  submit_triage        - final structured decision (ends the loop)

Two modes:
  --provider rules      offline keyword agent, no API key needed (default, for demos)
  --provider anthropic  LLM agent via the Anthropic API (needs ANTHROPIC_API_KEY)

Usage:
  python triage_agent.py --input data/sample_emails.json --out output
  python triage_agent.py --provider anthropic --model claude-sonnet-5-5
"""
import argparse
import csv
import json
import logging
import os
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path

CATEGORIES = ["fraud_alert", "data_discrepancy", "report_delay", "system_outage", "access_request", "billing",
              "feature_request", "meeting_request", "how_to_question", "onboarding", "feedback"]

TOOLS = [
    {"name": "get_pipeline_status",
     "description": "Get the live status of a system component before promising anything to the client.",
     "input_schema": {"type": "object", "properties": {"component": {
         "type": "string", "enum": ["daily_report", "hourly_alerts", "reporting_api", "hourly_data"]}},
         "required": ["component"]}},
    {"name": "get_faq",
     "description": "Get the approved answer for a common question.",
     "input_schema": {"type": "object", "properties": {"topic": {"type": "string", "enum": ["click_to_sub", "onboarding"]}},
                      "required": ["topic"]}},
    {"name": "get_sla",
     "description": "Get the response SLA in hours for a priority.",
     "input_schema": {"type": "object", "properties": {"priority": {"type": "string", "enum": ["P1", "P2", "P3"]}},
                      "required": ["priority"]}},
    {"name": "submit_triage",
     "description": "Submit the final triage decision for this email. Call exactly once, last.",
     "input_schema": {"type": "object", "properties": {
         "category": {"type": "string", "enum": CATEGORIES},
         "priority": {"type": "string", "enum": ["P1", "P2", "P3"]},
         "sentiment": {"type": "string", "enum": ["positive", "neutral", "negative", "angry"]},
         "escalate": {"type": "boolean"},
         "summary": {"type": "string", "description": "One line for the ops queue."},
         "draft_reply": {"type": "string", "description": "Reply to the client. Never promise a fix time the status tool did not give."}},
         "required": ["category", "priority", "sentiment", "escalate", "summary", "draft_reply"]}},
]

SYSTEM_PROMPT = """You are the triage agent for a telecom anti-fraud and reporting team.
For each client email: check system status or the FAQ with tools when relevant, then call submit_triage once.
Priority: P1 = client revenue or fraud losses happening now, outage, or an angry repeat complaint;
P2 = wrong or late data, billing questions, blocked work; P3 = questions, requests, meetings, thanks.
Escalate when P1 or when the client is angry. Replies are short, polite, specific, and signed 'Client Operations Team'."""


def setup_logging(log_file: Path) -> logging.Logger:
    log_file.parent.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("triage_agent")
    logger.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s | %(levelname)s | %(message)s")
    for h in (logging.StreamHandler(sys.stdout), logging.FileHandler(log_file, encoding="utf-8")):
        h.setFormatter(fmt)
        logger.addHandler(h)
    return logger


class Tools:
    def __init__(self, kb: dict):
        self.kb = kb

    def run(self, name: str, args: dict) -> dict:
        if name == "get_pipeline_status":
            return self.kb["pipeline_status"].get(args["component"], {"status": "UNKNOWN"})
        if name == "get_faq":
            return {"answer": self.kb["faq"].get(args["topic"], "No approved answer.")}
        if name == "get_sla":
            return {"sla_hours": self.kb["sla_hours"][args["priority"]]}
        raise ValueError(f"unknown tool {name}")


# ---------------------------------------------------------------- rules agent
KEYWORDS = [  # order matters: more specific intents first
    ("access_request", r"\b(log ?in|access denied)\b"),
    ("billing", r"\b(invoice|payment|credit note|paid)\b"),
    ("onboarding", r"\b(launching|onboard|new service)\b"),
    ("system_outage", r"\b(500|down|stopped|not received any|failing)\b"),
    ("fraud_alert", r"\b(fraud|bot|spike|device farm|block|suspicious)"),
    ("report_delay", r"\b(not received|missing|delayed|behind|eta)\b"),
    ("data_discrepancy", r"\b(mismatch|do not match|difference|look wrong|wrong)\b"),
    ("feature_request", r"\b(could you add|request:)"),
    ("meeting_request", r"\b(meeting|schedule|call next)\b"),
    ("how_to_question", r"\b(what does|why are|how do)\b"),
    ("feedback", r"\b(thanks|thank you)\b"),
]
COMPONENT_HINTS = [("reporting_api", r"\bapi\b"), ("hourly_alerts", r"alert"), ("hourly_data", r"hourly data|delayed by|behind"),
                   ("daily_report", r"report")]


def rules_agent(email: dict, tools: Tools, trace: list) -> dict:
    text = f"{email['subject']} {email['body']}".lower()
    category = next((c for c, rx in KEYWORDS if re.search(rx, text)), "how_to_question")
    angry = bool(re.search(r"very unhappy|second time|unacceptable|escalate", text))
    urgent = bool(re.search(r"urgent|asap|critical|still happening|blocked|losses", text))
    sentiment = "angry" if angry else "positive" if category == "feedback" else "negative" if urgent else "neutral"

    if category in ("system_outage", "fraud_alert", "report_delay") and urgent or angry:
        priority = "P1"
    elif category in ("system_outage", "fraud_alert", "report_delay", "data_discrepancy", "billing"):
        priority = "P2"
    else:
        priority = "P3"

    status_note = ""
    if category in ("system_outage", "report_delay", "data_discrepancy"):
        comp = next((c for c, rx in COMPONENT_HINTS if re.search(rx, text)), "daily_report")
        st = tools.run("get_pipeline_status", {"component": comp})
        trace.append(("get_pipeline_status", comp, st.get("status")))
        if st.get("status") not in (None, "UNKNOWN", "OK"):
            status_note = f" Current status: {st['note']} Expected resolution: {st['eta']}."
    faq_note = ""
    if category in ("how_to_question", "onboarding"):
        topic = "onboarding" if category == "onboarding" else "click_to_sub"
        faq_note = " " + tools.run("get_faq", {"topic": topic})["answer"]
        trace.append(("get_faq", topic, "ok"))
    sla = tools.run("get_sla", {"priority": priority})["sla_hours"]
    trace.append(("get_sla", priority, sla))

    opener = {
        "feedback": "Thank you for the kind words, we will share them with the team.",
        "meeting_request": "Happy to set up the review. We will send an invite with a few slot options shortly.",
    }.get(category, f"Thank you for flagging this. We have logged it as {priority} and the "
                    f"{tools.kb['routing'][category]} team is on it.")
    if angry:
        opener = "We are sorry this has happened again. " + opener + " We will share a root cause today."
    reply = (f"Hi,\n\n{opener}{status_note}{faq_note}\n\n"
             f"We will update you within {sla} hour{'s' if sla != 1 else ''}.\n\nRegards,\nClient Operations Team")
    return {"category": category, "priority": priority, "sentiment": sentiment, "escalate": priority == "P1" or angry,
            "summary": f"{email['client']}: {email['subject']}", "draft_reply": reply}


# ------------------------------------------------------------------ LLM agent
def llm_agent(email: dict, tools: Tools, trace: list, client, model: str, max_steps: int = 6) -> dict:
    messages = [{"role": "user", "content": (
        f"Client: {email['client']}\nFrom: {email['from']}\nReceived: {email['received']}\n"
        f"Subject: {email['subject']}\n\n{email['body']}")}]
    for _ in range(max_steps):
        resp = client.messages.create(model=model, max_tokens=1200, system=SYSTEM_PROMPT, tools=TOOLS, messages=messages)
        messages.append({"role": "assistant", "content": resp.content})
        results = []
        for block in resp.content:
            if getattr(block, "type", None) != "tool_use":
                continue
            if block.name == "submit_triage":
                trace.append(("submit_triage", block.input.get("category"), block.input.get("priority")))
                return dict(block.input)
            out = tools.run(block.name, block.input)
            trace.append((block.name, json.dumps(block.input), json.dumps(out)[:80]))
            results.append({"type": "tool_result", "tool_use_id": block.id, "content": json.dumps(out)})
        if not results:
            messages.append({"role": "user", "content": "Please call submit_triage with your decision."})
        else:
            messages.append({"role": "user", "content": results})
    raise RuntimeError("agent did not submit a decision within the step limit")


# ---------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description="Triage client emails with a tool-using agent.")
    ap.add_argument("--input", default="data/sample_emails.json")
    ap.add_argument("--kb", default="data/knowledge_base.json")
    ap.add_argument("--out", default="output")
    ap.add_argument("--provider", choices=["rules", "anthropic"], default="rules")
    ap.add_argument("--model", default="claude-sonnet-5-5")
    args = ap.parse_args()

    log = setup_logging(Path("logs") / "triage_agent.log")
    emails = json.loads(Path(args.input).read_text(encoding="utf-8"))
    kb = json.loads(Path(args.kb).read_text(encoding="utf-8"))
    tools = Tools(kb)

    client = None
    if args.provider == "anthropic":
        if not os.getenv("ANTHROPIC_API_KEY"):
            sys.exit("Set ANTHROPIC_API_KEY or use --provider rules")
        import anthropic
        client = anthropic.Anthropic()

    out = Path(args.out)
    (out / "drafts").mkdir(parents=True, exist_ok=True)
    rows = []
    for e in emails:
        trace = []
        try:
            d = rules_agent(e, tools, trace) if client is None else llm_agent(e, tools, trace, client, args.model)
        except Exception as exc:  # keep the queue moving; a human picks it up
            log.error("%s failed: %s", e["id"], exc)
            d = {"category": "how_to_question", "priority": "P2", "sentiment": "neutral", "escalate": True,
                 "summary": f"{e['client']}: {e['subject']} (agent error, needs manual triage)", "draft_reply": ""}
        received = datetime.fromisoformat(e["received"])
        sla = kb["sla_hours"][d["priority"]]
        rows.append({
            "email_id": e["id"], "client": e["client"], "received": e["received"], "subject": e["subject"],
            "category": d["category"], "priority": d["priority"], "sentiment": d["sentiment"],
            "team": kb["routing"].get(d["category"], "Business Operations"), "escalate": d["escalate"],
            "sla_hours": sla, "respond_by": (received + timedelta(hours=sla)).isoformat(timespec="minutes"),
            "tools_used": "; ".join(t[0] for t in trace), "summary": d["summary"],
        })
        (out / "drafts" / f"{e['id']}.md").write_text(
            f"**To:** {e['from']}\n**Re:** {e['subject']}\n**Priority:** {d['priority']} | **Team:** {rows[-1]['team']}\n\n"
            f"{d['draft_reply']}\n", encoding="utf-8")
        log.info("%s | %-16s | %s | %-19s | escalate=%s | tools: %s", e["id"], e["client"], d["priority"],
                 d["category"], d["escalate"], rows[-1]["tools_used"])

    with open(out / "triage_results.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    p1 = sum(r["priority"] == "P1" for r in rows)
    log.info("Triaged %d emails: %d P1, %d escalated. Results in %s", len(rows), p1,
             sum(bool(r["escalate"]) for r in rows), out.resolve())


if __name__ == "__main__":
    main()
