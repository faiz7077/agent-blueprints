"""Support agent that routes each question to a cheap or a strong model.

1. Retrieve the most relevant doc sections for the question.
2. The cheap model labels the question `simple` (answered directly by one section) or `complex`
   (troubleshooting, comparing options, or combining several sections).
3. `simple` questions are answered by the cheap model. If it says the answer is not in the docs,
   the question escalates once to the strong model, so a cheap miss never becomes a wrong answer.
4. `complex` questions go straight to the strong model.
5. If neither model finds the answer in the docs, the agent says so and hands off to a human.

Every model call and every final answer is written to a JSONL usage log.
"""
from __future__ import annotations

import time
from dataclasses import dataclass

from ..providers import Provider
from ..usage import UsageLog
from .kb import Retriever, Section

NOT_IN_DOCS = "NOT_IN_DOCS"

ROUTER_PROMPT = """You triage support questions for a software product.
Reply with exactly one word:
simple  - the answer is a single fact, command, flag or step that one doc section states directly
complex - troubleshooting, a comparison, a design question, or anything needing several sections"""

ANSWER_PROMPT = f"""You are a support engineer. Answer using ONLY the documentation excerpts provided.
- Be concise and exact. Copy commands and flag names exactly as written in the excerpts.
- End with "Source: <section title>" for each section you used.
- If the excerpts do not contain the answer, reply with exactly {NOT_IN_DOCS} and nothing else."""

HANDOFF = ("I couldn't find this in the documentation, so I don't want to guess. "
           "I've flagged it for a human on the team to follow up.")


@dataclass
class Answer:
    question: str
    text: str
    route: str
    model: str
    escalated: bool
    sources: list[str]
    ok: bool
    latency_s: float


class SupportAgent:
    def __init__(self, client, provider: Provider, retriever: Retriever, log: UsageLog, max_tokens: int = 2000, k: int = 4):
        self.client, self.provider, self.retriever, self.log = client, provider, retriever, log
        self.max_tokens = max_tokens
        self.k = k

    def _chat(self, model: str, system: str, user: str, purpose: str) -> str | None:
        t0 = time.time()
        try:
            r = self.client.chat.completions.create(
                model=model, max_tokens=self.max_tokens,
                messages=[{"role": "system", "content": system}, {"role": "user", "content": user}])
            text = (r.choices[0].message.content or "").strip()
            u = getattr(r, "usage", None)
            self.log.record(kind="call", purpose=purpose, provider=self.provider.name, model=model, ok=True,
                            latency_s=round(time.time() - t0, 3),
                            prompt_tokens=getattr(u, "prompt_tokens", None),
                            completion_tokens=getattr(u, "completion_tokens", None),
                            empty=not text)
            return text
        except Exception as e:  # noqa: BLE001 - every provider error is logged, then reported
            self.log.record(kind="call", purpose=purpose, provider=self.provider.name, model=model, ok=False,
                            latency_s=round(time.time() - t0, 3), error=f"{type(e).__name__}: {str(e)[:160]}")
            return None

    def route(self, question: str) -> str:
        label = self._chat(self.provider.cheap_model, ROUTER_PROMPT, question, "route")
        return "simple" if label and label.strip().lower().startswith("simple") else "complex"

    def _answer(self, model: str, question: str, sections: list[Section]) -> str | None:
        context = "\n\n---\n\n".join(f"[{s.title}]\n{s.text[:3000]}" for s in sections)
        return self._chat(model, ANSWER_PROMPT, f"Documentation excerpts:\n\n{context}\n\nQuestion: {question}",
                          "answer")

    def ask(self, question: str) -> Answer:
        t0 = time.time()
        sections = self.retriever.search(question, k=self.k)
        route = self.route(question)
        model = self.provider.cheap_model if route == "simple" else self.provider.strong_model
        text = self._answer(model, question, sections)
        escalated = False
        if route == "simple" and (not text or NOT_IN_DOCS in text):
            escalated, model = True, self.provider.strong_model
            text = self._answer(model, question, sections)
        ok = bool(text) and NOT_IN_DOCS not in text
        final = text if ok else HANDOFF
        ans = Answer(question, final, route, model, escalated, [s.title for s in sections], ok,
                     round(time.time() - t0, 3))
        self.log.record(kind="answer", question=question, route=route, model=model, escalated=escalated,
                        ok=ok, handoff=not ok, latency_s=ans.latency_s, sources=ans.sources,
                        answer=final)
        return ans
