"""Tests for the triage agent. The LLM loop is tested with a scripted fake client, so no API key is needed.

Run:  python -m pytest tests -q
"""
import json
import sys
from pathlib import Path
from types import SimpleNamespace as NS

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import triage_agent as ta  # noqa: E402

KB = json.loads((ROOT / "data" / "knowledge_base.json").read_text())
EMAILS = {e["id"]: e for e in json.loads((ROOT / "data" / "sample_emails.json").read_text())}


class FakeClient:
    """Plays back a fixed sequence of model turns and records what the agent sent."""

    def __init__(self, turns):
        self.turns = list(turns)
        self.calls = []
        self.messages = self

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return NS(content=self.turns.pop(0))


def tool_use(id_, name, inp):
    return NS(type="tool_use", id=id_, name=name, input=inp)


def test_llm_agent_calls_status_tool_then_submits():
    decision = {"category": "system_outage", "priority": "P1", "sentiment": "negative", "escalate": True,
                "summary": "Alerts stopped", "draft_reply": "We are on it."}
    client = FakeClient([
        [NS(type="text", text="Checking alerts."), tool_use("t1", "get_pipeline_status", {"component": "hourly_alerts"})],
        [tool_use("t2", "submit_triage", decision)],
    ])
    trace = []
    out = ta.llm_agent(EMAILS["E007"], ta.Tools(KB), trace, client, "test-model")
    assert out == decision
    assert [t[0] for t in trace] == ["get_pipeline_status", "submit_triage"]
    # messages: user email, assistant tool call, user tool result, ...
    second_msgs = client.calls[1]["messages"]
    assert second_msgs[2]["content"][0]["tool_use_id"] == "t1"
    assert "DEGRADED" in second_msgs[2]["content"][0]["content"]


def test_llm_agent_nudges_when_model_only_talks():
    decision = {"category": "feedback", "priority": "P3", "sentiment": "positive", "escalate": False,
                "summary": "Thanks", "draft_reply": "Thank you!"}
    client = FakeClient([[NS(type="text", text="This is a thank-you note.")], [tool_use("t1", "submit_triage", decision)]])
    assert ta.llm_agent(EMAILS["E006"], ta.Tools(KB), [], client, "m")["priority"] == "P3"


def test_rules_agent_priorities():
    tools = ta.Tools(KB)
    expect = {"E003": ("fraud_alert", "P1"), "E004": ("access_request", "P3"), "E010": ("data_discrepancy", "P1"),
              "E013": ("billing", "P2"), "E014": ("how_to_question", "P3"), "E017": ("onboarding", "P3")}
    for eid, (cat, pri) in expect.items():
        d = ta.rules_agent(EMAILS[eid], tools, [])
        assert (d["category"], d["priority"]) == (cat, pri), eid


def test_outage_reply_uses_live_status():
    d = ta.rules_agent(EMAILS["E012"], ta.Tools(KB), [])
    assert "rollback started" in d["draft_reply"] and d["escalate"]
