"""Offline tests for the GTM pipeline; PostHog and HubSpot are faked at the HTTP layer."""
import json
from datetime import datetime, timedelta, timezone

import httpx2 as httpx
import pytest

from gtm import hubspot, outreach, posthog
from gtm.events import Event, generate
from gtm.scoring import build_accounts, funnel

NOW = datetime(2026, 12, 15, tzinfo=timezone.utc)


def ev(person, name, days_ago, email="a@acme.ai", company="Acme", **props):
    return Event(person, name, NOW - timedelta(days=days_ago), email, company, props)


def call(person, days_ago, status="ok", code=200, tokens=1000, model="openai/gpt-oss-120b", **kw):
    return ev(person, "inference_request", days_ago, status=status, http_status=code, tokens=tokens,
              model=model, **kw)


def by_person(events):
    return {a.person: a for a in build_accounts(events, NOW)}


def test_401_on_every_call_is_stuck_with_key_diagnosis():
    a = by_person([ev("p", "signed_up", 3), ev("p", "api_key_created", 3)] +
                  [call("p", 3, "error", 401, 0) for _ in range(4)])["p"]
    assert a.stage == "first_call" and a.tier == "stuck" and a.cause.startswith("401")
    assert "Authorization" in outreach.draft(a)


def test_key_without_call_is_stuck():
    a = by_person([ev("p", "signed_up", 2), ev("p", "api_key_created", 2)])["p"]
    assert a.stage == "key_created" and a.tier == "stuck"


def test_repeat_usage_with_volume_is_pql():
    events = [ev("p", "signed_up", 6), ev("p", "api_key_created", 6), ev("p", "pricing_viewed", 1)]
    events += [call("p", d, tokens=20000) for d in (5, 4, 3, 1) for _ in range(5)]
    a = by_person(events)["p"]
    assert a.stage == "repeat_usage" and a.tier == "pql" and a.score >= 55


def test_heavy_rate_limited_usage_is_dedicated_candidate():
    events = [ev("p", "signed_up", 9), ev("p", "api_key_created", 9)]
    for d in range(1, 8):
        events += [call("p", d, tokens=400_000) for _ in range(20)]
        events += [call("p", d, "error", 429, 0) for _ in range(3)]
    a = by_person(events)["p"]
    assert a.tier == "dedicated_candidate"
    msg = outreach.draft(a)
    assert "dedicated endpoint" in msg and "rate limit" in msg


def test_funnel_counts_people_who_reached_each_stage():
    events = [ev("a", "signed_up", 2), ev("b", "signed_up", 2), ev("b", "api_key_created", 2),
              call("b", 1)]
    assert dict(funnel(build_accounts(events, NOW))) == {
        "signed_up": 2, "key_created": 1, "first_call": 1, "first_success": 1, "repeat_usage": 0}


def test_demo_data_is_deterministic_and_has_every_tier():
    e1, e2 = generate(60, seed=3), generate(60, seed=3)
    assert [x.to_json() for x in e1] == [x.to_json() for x in e2]
    tiers = {a.tier for a in build_accounts(generate(200, seed=7), NOW)}
    assert {"dedicated_candidate", "pql", "stuck", "nurture", "inactive"} <= tiers


def test_rewrite_falls_back_when_llm_changes_a_number():
    class Fake:
        def __init__(self, text):
            self.chat = type("C", (), {"completions": type("X", (), {
                "create": staticmethod(lambda **k: type("R", (), {"choices": [type("Ch", (), {
                    "message": type("M", (), {"content": text})()})()]})())})()})()
    original = "Hi, you sent 1.9M tokens a day to qwen/qwen3-32b and 24% hit 429."
    assert outreach.rewrite(original, Fake("Hi, you sent lots of tokens!"), "m") == original
    good = "Hey! 1.9M tokens a day on qwen/qwen3-32b, with 24% getting 429."
    assert outreach.rewrite(original, Fake(good), "m") == good


def test_posthog_fetch_parses_hogql_results(monkeypatch):
    seen = {}

    def handler(request):
        seen["url"], seen["body"] = str(request.url), json.loads(request.content)
        return httpx.Response(200, json={
            "columns": ["distinct_id", "event", "timestamp", "person.properties.email",
                        "person.properties.company", "properties"],
            "results": [["u1", "inference_request", "2026-12-14T10:00:00Z", "a@acme.ai", "Acme",
                         json.dumps({"status": "ok", "tokens": 50, "model": "m"})]]})

    monkeypatch.setenv("POSTHOG_API_KEY", "phx_test")
    monkeypatch.setenv("POSTHOG_PROJECT_ID", "42")
    events = posthog.fetch(7, client=httpx.Client(transport=httpx.MockTransport(handler)))
    assert seen["url"].endswith("/api/projects/42/query/")
    assert seen["body"]["query"]["kind"] == "HogQLQuery" and "INTERVAL 7 DAY" in seen["body"]["query"]["query"]
    assert events[0].person == "u1" and events[0].props["tokens"] == 50 and events[0].company == "Acme"


def test_hubspot_send_upserts_then_attaches_note():
    calls = []

    def handler(request):
        body = json.loads(request.content)
        calls.append((request.url.path, body))
        if request.url.path.endswith("/batch/upsert"):
            return httpx.Response(200, json={"results": [
                {"id": "101", "properties": {"email": i["id"]}} for i in body["inputs"]]})
        return httpx.Response(201, json={"id": "n1"})

    events = [ev("p", "signed_up", 2), ev("p", "api_key_created", 2)]
    reqs = hubspot.plan(build_accounts(events, NOW), {})
    sent = hubspot.send(reqs, token="pat", client=httpx.Client(transport=httpx.MockTransport(handler)))
    assert sent == ["a@acme.ai"]
    assert calls[0][0] == "/crm/v3/objects/contacts/batch/upsert"
    assert calls[0][1]["inputs"][0]["properties"]["hs_lead_status"] == "OPEN"
    note = calls[1][1]
    assert note["associations"][0]["to"]["id"] == "101"
    assert note["associations"][0]["types"][0]["associationTypeId"] == 202


def test_hubspot_live_without_token_stops_cleanly(monkeypatch):
    monkeypatch.delenv("HUBSPOT_TOKEN", raising=False)
    with pytest.raises(SystemExit):
        hubspot.send([])
