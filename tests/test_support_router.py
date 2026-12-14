"""Offline tests: a fake OpenAI-compatible client stands in for the provider."""
from types import SimpleNamespace

from blueprints.providers import PROVIDERS
from blueprints.support_router.agent import HANDOFF, NOT_IN_DOCS, SupportAgent
from blueprints.support_router.kb import Retriever, Section
from blueprints.usage import UsageLog, load, report

SECTIONS = [
    Section("a.md", "Install", "Run pip install -e . to install."),
    Section("b.md", "Sandbox", "Docker runs with --network none and a read-only filesystem."),
]


class FakeClient:
    """Replies by (model, purpose); raises for models listed in `fail`."""

    def __init__(self, replies, fail=()):
        self.replies, self.fail, self.calls = replies, set(fail), []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, model, messages, max_tokens):
        purpose = "route" if "triage" in messages[0]["content"] else "answer"
        self.calls.append((model, purpose))
        if model in self.fail:
            raise RuntimeError("401 invalid api key")
        text = self.replies[(model, purpose)]
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text))],
                               usage=SimpleNamespace(prompt_tokens=10, completion_tokens=5))


P = PROVIDERS["groq"]
CHEAP, STRONG = P.cheap_model, P.strong_model


def make(tmp_path, replies, fail=()):
    client = FakeClient(replies, fail)
    log = UsageLog(tmp_path / "u.jsonl")
    return SupportAgent(client, P, Retriever(SECTIONS), log), client, tmp_path / "u.jsonl"


def test_retriever_finds_relevant_section():
    assert Retriever(SECTIONS).search("how do I install it")[0].title == "Install"


def test_simple_question_uses_cheap_model(tmp_path):
    agent, client, _ = make(tmp_path, {(CHEAP, "route"): "simple", (CHEAP, "answer"): "Run pip install -e ."})
    a = agent.ask("How do I install?")
    assert a.ok and a.route == "simple" and a.model == CHEAP and not a.escalated
    assert (STRONG, "answer") not in client.calls


def test_cheap_miss_escalates_to_strong(tmp_path):
    agent, _, _ = make(tmp_path, {(CHEAP, "route"): "simple", (CHEAP, "answer"): NOT_IN_DOCS,
                                  (STRONG, "answer"): "It uses --network none."})
    a = agent.ask("Is the network disabled?")
    assert a.ok and a.escalated and a.model == STRONG


def test_complex_question_goes_to_strong(tmp_path):
    agent, client, _ = make(tmp_path, {(CHEAP, "route"): "complex", (STRONG, "answer"): "Compare both."})
    a = agent.ask("Docker or subprocess, and why?")
    assert a.route == "complex" and a.model == STRONG and (CHEAP, "answer") not in client.calls


def test_handoff_when_docs_lack_answer(tmp_path):
    agent, _, _ = make(tmp_path, {(CHEAP, "route"): "complex", (STRONG, "answer"): NOT_IN_DOCS})
    a = agent.ask("What is the pricing?")
    assert not a.ok and a.text == HANDOFF


def test_report_shows_blocker_when_never_activated(tmp_path):
    agent, _, log = make(tmp_path, {}, fail=(CHEAP, STRONG))
    agent.ask("How do I install?")
    r = report(load(log))
    assert r["activated"] is False and r["answered"] == 0
    assert "401 invalid api key" in r["blockers"][0][0]
