import json
from dataclasses import replace
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from app import pipeline
from app.config import ROOT, load_settings
from app.db import DB
from app.jev import JevTriage
from app.llm import Meter, OpenAIDrafter
from app.sources.base import SearchResult, post


class FakeSource:
    name = "fake"

    def __init__(self, posts):
        self.posts = posts
        self.calls = []

    def search(self, query, since_id, limit, top=False):
        self.calls.append((query, since_id, top))
        if query.startswith("@") and not any(query.split()[0] in p["text"] for p in self.posts):
            return SearchResult(newest_id=max(p["id"] for p in self.posts))  # nobody mentions me
        return SearchResult(posts=self.posts, newest_id=max(p["id"] for p in self.posts))

    def replies(self, post_id, limit):
        return [post(id="9" + post_id, author_username="carol", text="we tried this and it broke on dates")]

    def following(self, handle, limit):
        return []


def answers(worth, low=0.0, on_topic=None):
    a = {"worth_seeing": {"noul": worth}, "low_value": {"noul": low}}
    if on_topic is not None:
        a["on_topic"] = {"noul": on_topic}
    return a


class FakeJudge:
    def __init__(self):
        self.calls = []

    def judge_posts(self, about, posts):
        self.calls.append((about, [p["id"] for p in posts]))
        out = {p["id"]: answers(0.9 if "agents" in p["text"] else 0.2) for p in posts}
        for a in out.values():
            a["repost_better"] = {"noul": 0.7}
        return out


class FakeCompletions:
    """Stands in for openai's chat.completions; records requests, answers with two drafts."""

    def __init__(self):
        self.requests = []

    def create(self, **kw):
        self.requests.append(kw)
        out = {"reason": "On topic", "drafts": [
            {"text": "draft one", "mode": "experience", "context_used": "views: data"},
            {"text": "draft two", "mode": "question", "context_used": ""},
        ]}
        return SimpleNamespace(
            usage=SimpleNamespace(prompt_tokens=3000, completion_tokens=800,
                                  prompt_tokens_details=SimpleNamespace(cached_tokens=2000)),
            choices=[SimpleNamespace(finish_reason="stop",
                                     message=SimpleNamespace(content=json.dumps(out), refusal=None))],
        )


@pytest.fixture
def env(tmp_path):
    settings = replace(load_settings(), db_path=tmp_path / "t.db", daily_run_at="", replies_per_post=10, score_threshold=70,
                       search_gap_seconds="0")
    db = DB(settings.db_path)
    db.save_profile({
        "handle": "me", "about_me": "founder", "background": "We make scheduling software.",
        "never_say": "revenue", "voice": "short", "sample_posts": ["hi"],
        "directions": [{"name": "agents", "want": "AI agents", "accounts": ["alice", "bob"],
                        "keywords": ["travel tech"]}],
    })
    meter = Meter()
    completions = FakeCompletions()
    drafter = OpenAIDrafter("gpt-5-mini", client=SimpleNamespace(chat=SimpleNamespace(completions=completions)),
                            meter=meter)
    return settings, db, FakeJudge(), drafter, meter, completions


def test_build_queries_splits_long_account_lists():
    accounts = [f"user{i:03d}" for i in range(60)]
    d = pipeline.directions({"handle": "me", "directions": [{"name": "a", "accounts": accounts, "keywords": ["ai"]}]})
    qs = pipeline.build_queries(d[0])
    from_qs = [s for s in qs if s["query"].startswith("(from:")]
    assert len(from_qs) > 1
    assert all(len(s["query"]) <= pipeline.QUERY_MAX_LEN for s in from_qs)
    assert sum(s["query"].count("from:") for s in from_qs) == 60
    assert all(not s["top"] and s["every"] == pipeline.ACCOUNTS_EVERY for s in from_qs)
    # A keyword is searched newest-first and through "Top" for the last two days, the latter less often
    # and under a key that does not change with the date in the query.
    kw = [s for s in qs if s["query"].startswith("(ai)")]
    assert (kw[0]["query"], kw[0]["top"]) == ("(ai) lang:en -is:retweet -is:reply", False)
    assert kw[1]["top"] and " since:" in kw[1]["query"] and kw[1]["key"] == "top:(ai)"
    assert kw[1]["every"] == pipeline.TOP_EVERY
    assert [s["query"] for s in pipeline.build_queries(d[-1])] == ["@me -from:me -is:retweet"]


def test_a_round_spends_its_searches_on_what_is_most_overdue():
    from datetime import datetime, timedelta, timezone
    now = datetime(2026, 11, 2, 15, tzinfo=timezone.utc)
    ago = lambda m: (now - timedelta(minutes=m)).isoformat()
    d = pipeline.directions({"handle": "me", "directions": [
        {"name": "a", "accounts": [f"user{i:03d}" for i in range(60)], "keywords": ["k1", "k2", "k3"]}]})
    plan = [(x, pipeline.build_queries(x)) for x in d]
    accounts = [s["key"] for s in plan[0][1] if s["kind"] == pipeline.ACCOUNTS_SEARCH]
    searched = {"top:(k1)": ago(60), "(k1) lang:en -is:retweet -is:reply": ago(15),
                "(k2) lang:en -is:retweet -is:reply": ago(45)}
    base = 1 + 2 * len(accounts)  # mentions is one request, each account chunk two pages
    keys = [s["key"] for _, s in pipeline.plan_round(plan, searched, budget=base + 1, now=now)]
    # Mentions first, then the column's own turn, the keyword waited longest (k3 never ran), then every account chunk.
    assert keys == ["@me -from:me -is:retweet", "(k3) lang:en -is:retweet -is:reply", *accounts]
    # More budget brings in k2 (45 minutes ago) before k1 (15 minutes ago), then the "Top" searches
    # that are due: k2 and k3 never ran, k1 ran an hour ago and waits for its three hours.
    keys = [s["key"] for _, s in pipeline.plan_round(plan, searched, budget=99, now=now)]
    assert keys[2 + len(accounts):] == ["(k2) lang:en -is:retweet -is:reply", "(k1) lang:en -is:retweet -is:reply",
                                        "top:(k2)", "top:(k3)"]


def test_a_long_list_of_accounts_leaves_every_column_a_turn(env):
    settings, db, judge, drafter, meter, _ = env
    profile = {"handle": "me", "directions": [
        {"name": "follow", "accounts": [f"user{i:03d}" for i in range(300)]},
        {"name": "b", "accounts": ["ann"], "keywords": ["k1", "k2"]},
        {"name": "c", "keywords": ["k3"]}]}
    plan = [(d, pipeline.build_queries(d)) for d in pipeline.directions(profile)]
    chosen = pipeline.plan_round(plan, {}, budget=9)
    assert [d["name"] for d, _ in chosen[:4]] == [pipeline.MENTIONS, "follow", "b", "c"]
    assert chosen[2][1]["kind"] == pipeline.KEYWORD_SEARCH  # not b's one account
    # Too little for everyone: the column left out goes first next time.
    few = pipeline.plan_round(plan, {}, budget=4)
    assert "c" not in [d["name"] for d, _ in few]
    ran = {s["key"]: "2026-11-02T15:00:00+00:00" for _, s in few}
    assert "c" in [d["name"] for d, _ in pipeline.plan_round(plan, ran, budget=4)]


def test_columns_share_a_round_evenly():
    profile = {"handle": "me", "directions": [
        {"name": "follow", "accounts": [f"user{i:03d}" for i in range(600)]},
        {"name": "b", "keywords": [f"b{i}" for i in range(9)]},
        {"name": "c", "keywords": [f"c{i}" for i in range(9)]},
        {"name": "small", "keywords": ["k"]}]}
    plan = [(d, pipeline.build_queries(d)) for d in pipeline.directions(profile)]
    used = {}
    for d, s in pipeline.plan_round(plan, {}, budget=27):
        used[d["name"]] = used.get(d["name"], 0) + s["limit"] // pipeline.PAGE
    # Mentions and "small" have one and two searches; what they leave is split between the others.
    assert used == {pipeline.MENTIONS: 1, "small": 2, "follow": 8, "b": 8, "c": 8}


def test_directions_can_be_switched_off():
    profile = {"handle": "me", "directions": [{"name": "on", "per_day": 3}, {"name": "off", "enabled": False},
                                              {"name": "  "}]}
    assert [(d["name"], d["per_day"]) for d in pipeline.directions(profile)] == [("on", 3), (pipeline.MENTIONS, 10)]
    assert [d["name"] for d in pipeline.directions({**profile, "mentions_enabled": False})] == ["on"]


def test_run_picks_drafts_and_skips(env):
    settings, db, judge, drafter, meter, completions = env
    posts = [
        post(id="101", author_username="alice", text="what are people building with AI agents?"),
        post(id="102", author_username="bob", text="lunch was good"),
        post(id="103", author_username="me", text="my own post about agents"),
    ]
    source = FakeSource(posts)
    stats = pipeline.run(db, settings, source, judge, drafter, meter)

    assert stats["picked"] == 1
    pending = db.list_items("pending")
    assert [i["post_id"] for i in pending] == ["101"]
    assert pending[0]["reason"] == "On topic"
    assert pending[0]["suggested_action"] == "repost"
    assert [d["text"] for d in pending[0]["drafts"]] == ["draft one", "draft two"]
    assert [i["post_id"] for i in db.list_items("skipped_by_ai")] == ["102"]
    # My own post is never judged; the judge sees my profile and my context.
    about, judged = judge.calls[0]
    assert judged == ["101", "102"]
    assert "founder" in about and "We make scheduling software." in about
    # Picked posts carry the replies others left, and the drafter sees them and my context.
    assert pending[0]["thread"][0]["author_username"] == "carol"
    req = completions.requests[-1]
    assert "we tried this and it broke on dates" in req["messages"][1]["content"]
    assert "<my_context>" in req["messages"][0]["content"]
    assert "This will be posted as: repost" in req["messages"][1]["content"]
    assert req["response_format"]["json_schema"]["strict"] is True
    # 1000 uncached in, 2000 cached in, 800 out at gpt-5-mini prices.
    assert stats["llm_cost_usd"] == pytest.approx((1000 * 0.25 + 2000 * 0.025 + 800 * 2.0) / 1e6)

    # Second run: cursors are remembered and seen posts are not judged again.
    first, judged_before = len(source.calls), len(judge.calls)
    pipeline.run(db, settings, source, judge, drafter, meter)
    second = source.calls[first:]
    # Newest-first searches resume from the cursor; tracked accounts and "Top" are not due again for hours.
    assert second and all(since == "103" and not top for _, since, top in second)
    assert len(second) == first - 2
    # Nothing new, so nothing is judged.
    assert len(judge.calls) == judged_before


def test_feedback_reaches_the_next_drafts(env):
    settings, db, judge, drafter, meter, completions = env
    pipeline.run(db, settings, FakeSource([post(id="201", author_username="alice", text="AI agents in travel?")]),
                 judge, drafter, meter)
    db.decide("201", "sent", final_text="my edited reply")
    pipeline.run(db, settings, FakeSource([post(id="202", author_username="bob", text="agents for hotels")]),
                 judge, drafter, meter)
    system = completions.requests[-1]["messages"][0]["content"]
    assert "they changed it to: my edited reply" in system


def test_jev_scores_and_meters():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen.append(body)
        worth = 0.9 if "agents" in body["state"] else 0.3
        return httpx.Response(200, json={
            "answers": {"worth_seeing": {"noul": worth}, "low_value": {"noul": 0.1}},
            "usage": {"input_tokens": 1000, "output_tokens": 30},
        })

    meter = Meter()
    jev = JevTriage("key", meter=meter, transport=httpx.MockTransport(handler))
    got = jev.judge_posts("ABOUT", [post(id="1", author_username="a", text="AI agents"),
                                    post(id="2", author_username="b", text="lunch")])
    assert {k: v["worth_seeing"]["noul"] for k, v in got.items()} == {"1": 0.9, "2": 0.3}
    assert set(seen[0]["questions"]) == {"worth_seeing", "on_topic", "repost_better"}
    assert seen[0]["state"].startswith("ABOUT ME\nABOUT")
    assert meter.cost_usd == pytest.approx(2000 * 0.042 / 1e6)


def test_jev_failure_leaves_post_unscored():
    jev = JevTriage("key", transport=httpx.MockTransport(lambda r: httpx.Response(500)))
    assert jev.judge_posts("ABOUT", [post(id="1", author_username="a", text="x")]) == {}


def test_send_opens_the_right_x_intent(env, monkeypatch):
    settings, db, judge, drafter, meter, _ = env
    posts = [post(id=str(i), author_username="alice", text="agents?") for i in (301, 302)]
    pipeline.run(db, settings, FakeSource(posts), judge, drafter, meter)
    from fastapi.testclient import TestClient
    from app import server
    monkeypatch.setattr(server, "db", db)
    client = TestClient(server.app)

    def go(pid, **body):
        r = client.post(f"/api/items/{pid}/send", json=body)
        assert r.status_code == 200, r.text
        u = urlparse(r.json()["intent_url"])
        return u.netloc + u.path, parse_qs(u.query)

    assert go("301", text="hello & welcome") == (
        "x.com/intent/tweet", {"in_reply_to": ["301"], "text": ["hello & welcome"]})
    assert go("302", text="my take", action="repost") == (
        "x.com/intent/tweet", {"text": ["my take\nhttps://x.com/alice/status/302"]})
    assert db.get_item("301")["status"] == "sent" and db.get_item("302")["action"] == "repost"
    assert client.post("/api/items/301/send", json={"text": " "}).status_code == 400
    assert client.post("/api/items/301/send", json={"text": "x", "action": "like"}).status_code == 422


def test_password_guards_the_api(env, monkeypatch):
    from fastapi.testclient import TestClient
    from app import server
    _, db, *_ = env
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server, "WRONG_PASSWORD_DELAY", 0)
    monkeypatch.setattr(server, "settings", replace(server.settings, app_password="s3cret"))
    client = TestClient(server.app)

    assert client.get("/").status_code == 200  # the page itself holds no data
    for path in ("/api/queue", "/api/profile", "/api/status"):
        assert client.get(path).status_code == 401
    for wrong in ("nope", "caf\u00e9"):
        assert client.post("/api/login", json={"password": wrong}).status_code == 403

    https = client.post("/api/login", json={"password": "s3cret"}, headers={"x-forwarded-proto": "https"})
    assert "Secure" in https.headers["set-cookie"]
    client.cookies.clear()
    assert client.post("/api/login", json={"password": "s3cret"}).status_code == 200
    assert client.get("/api/queue").status_code == 200  # cookie kept by the client


def test_setup_answers_fill_the_profile(env, monkeypatch):
    from fastapi.testclient import TestClient
    from app import server, setup
    _, db, *_ = env
    monkeypatch.setattr(server, "db", db)
    client = TestClient(server.app)

    # The example in the interview is what an AI copies, so it has to be accepted.
    example = (ROOT / "setup" / "interview.md").read_text().split("```json")[1].split("```")[0]
    assert setup.read_answers(example, {})["directions"][0]["per_day"] == 10

    reply = 'Here you go!\n```json\n{"handle": "@sam", "directions": [{"name": "A", "want": "a"}]}\n```\nEnjoy'
    got = client.post("/api/setup/answers", json={"text": reply}).json()
    assert got["handle"] == "sam" and got["directions"][0]["enabled"] is True
    assert got["voice"] == "short"  # not in the answers, so kept
    assert db.get_profile()["handle"] == "me"  # nothing saved until the person reviews it

    for bad in ("no json here", '{"handle": ', '{"directions": [{"name": "A"}]}', '{"other": 1}'):
        r = client.post("/api/setup/answers", json={"text": bad})
        assert r.status_code == 400 and r.json()["detail"]


def test_each_direction_has_its_own_filter_and_daily_cap(env):
    settings, db, judge, drafter, meter, completions = env
    db.save_profile({
        "handle": "me", "about_me": "founder", "voice": "short", "mentions_enabled": False,
        "directions": [
            {"name": "agents", "want": "AI agents talk", "accounts": ["alice"], "per_day": 1},
            {"name": "friends", "want": "friends' news", "reply_style": "warm congrats", "accounts": ["bob"],
             "per_day": 5},
        ],
    })

    class TwoFeeds:
        def search(self, query, since_id, limit, top=False):
            if "alice" in query:
                ps = [post(id=str(i), author_username="alice", text=f"agents thread {i}") for i in (11, 12, 13)]
            else:
                ps = [post(id="21", author_username="bob", text="we raised! agents for pets")]
            return SearchResult(posts=ps, newest_id=max(p["id"] for p in ps))

        def replies(self, post_id, limit):
            return []

        def following(self, handle, limit):
            return []

    stats = pipeline.run(db, settings, TwoFeeds(), judge, drafter, meter)
    assert stats["directions"] == {"agents": {"new": 3, "picked": 1}, "friends": {"new": 1, "picked": 1}}
    pending = {i["post_id"]: i["direction"] for i in db.list_items("pending")}
    # All three agents posts tie at 90; the cap keeps exactly one of them.
    assert sorted(pending.values()) == ["agents", "friends"] and pending["21"] == "friends"
    # Each direction is judged against its own "want"; the drafter is told the direction and its style.
    assert "AI agents talk" in judge.calls[0][0] and "friends' news" in judge.calls[1][0]
    last_user = completions.requests[-1]["messages"][1]["content"]
    assert "This post reached them through: friends" in last_user and "warm congrats" in last_user


def test_old_database_gets_direction_column(tmp_path):
    import sqlite3
    path = tmp_path / "old.db"
    c = sqlite3.connect(path)
    c.execute("CREATE TABLE items (post_id TEXT PRIMARY KEY, score INTEGER NOT NULL, reason TEXT, angle TEXT, "
              "drafts TEXT, thread TEXT, status TEXT NOT NULL, final_text TEXT, skip_reason TEXT, run_id INTEGER, "
              "created_at TEXT NOT NULL, decided_at TEXT)")
    c.commit()
    c.close()
    DB(path)
    cols = {r[1] for r in sqlite3.connect(path).execute("PRAGMA table_info(items)")}
    assert "direction" in cols



def test_heat_adds_to_relevance_not_instead_of_it():
    from datetime import datetime, timedelta, timezone
    from app import scoring
    now = datetime(2026, 11, 1, 12, tzinfo=timezone.utc)
    fresh_hot = {"created_at": (now - timedelta(hours=1)).isoformat(), "likes": 800, "replies": 100, "reposts": 50}
    old_quiet = {"created_at": (now - timedelta(hours=30)).isoformat(), "likes": 3, "replies": 0, "reposts": 0}
    assert scoring.heat(fresh_hot, now) > 0.9
    assert scoring.heat(old_quiet, now) < 0.05
    assert scoring.heat({"created_at": "not a date"}, now) == 0.0

    # A quiet post squarely in my area still clears the bar on relevance alone.
    assert scoring.final_score(answers(0.8, on_topic=0.9), 0.0) == 80
    # A hot post in my area moves up, by at most HEAT_POINTS.
    assert scoring.final_score(answers(0.6, on_topic=0.9), 1.0) == 60 + round(25 * 0.9)
    # A viral post I do not care about gains almost nothing.
    assert scoring.final_score(answers(0.1, on_topic=0.05), 1.0) == 11
    # An announcement Jev calls "promotional" is not penalised for it; worth alone decides.
    assert scoring.final_score(answers(0.7, low=0.95, on_topic=0.8), 0.0) == 70
    assert scoring.final_score({}, 1.0) is None


def test_following_is_cached_for_a_week_and_survives_a_failed_refresh(env):
    _, db, *_ = env

    class Src:
        calls = 0
        fail = False

        def following(self, handle, limit):
            Src.calls += 1
            if Src.fail:
                raise RuntimeError("rate limited")
            return ["a", "b"]

    src = Src()
    assert pipeline.following_of(db, src, "me") == ["a", "b"]
    assert pipeline.following_of(db, src, "me") == ["a", "b"] and Src.calls == 1
    with db.conn() as c:
        c.execute("UPDATE following SET fetched_at = '2026-01-01T00:00:00+00:00'")
    Src.fail = True
    assert pipeline.following_of(db, src, "me") == ["a", "b"] and Src.calls == 2


def test_direction_can_include_everyone_i_follow(env):
    settings, db, judge, drafter, meter, _ = env
    db.save_profile({"handle": "me", "mentions_enabled": False,
                     "directions": [{"name": "follows", "use_following": True, "accounts": ["zed"]}]})

    class Src(FakeSource):
        def following(self, handle, limit):
            return ["amy", "zed"]

    src = Src([post(id="1", author_username="amy", text="agents")])
    pipeline.run(db, settings, src, judge, drafter, meter)
    assert src.calls[0][0] == "(from:zed OR from:amy) -is:retweet -is:reply"



def test_later_drafts_see_what_was_already_said(env):
    settings, db, judge, drafter, meter, completions = env
    posts = [post(id="401", author_username="alice", text="agents one"),
             post(id="402", author_username="bob", text="agents two")]
    pipeline.run(db, settings, FakeSource(posts), judge, drafter, meter)
    first, second = (r["messages"][1]["content"] for r in completions.requests[-2:])
    assert "Already drafted today" not in first
    assert "Already drafted today:\n- draft one" in second


def test_same_person_is_picked_at_most_twice_a_day(env):
    settings, db, judge, drafter, meter, _ = env
    db.save_profile({"handle": "me", "directions": [
        {"name": "a", "accounts": ["alice"], "per_day": 10},
        {"name": "b", "keywords": ["agents"], "per_day": 10},
    ]})
    first = [post(id=str(500 + i), author_username="Alice", text=f"AI agents take {i}") for i in range(3)]
    pipeline.run(db, settings, FakeSource(first), judge, drafter, meter)
    assert len(db.list_items("pending")) == pipeline.PER_AUTHOR_PER_DAY
    capped = db.list_items("skipped_by_ai")
    assert len(capped) == 1 and "by this person today" in capped[0]["reason"]

    # A later run the same day finds more from alice: still capped, others go through.
    more = [post(id="510", author_username="alice", text="agents again"),
            post(id="511", author_username="dan", text="agents question")]
    pipeline.run(db, settings, FakeSource(more), judge, drafter, meter)
    assert sorted(i["post_id"] for i in db.list_items("pending")) == ["500", "501", "511"]


def test_daily_cap_and_what_was_said_carry_across_rounds(env):
    settings, db, judge, drafter, meter, completions = env
    db.save_profile({"handle": "me", "directions": [{"name": "a", "keywords": ["agents"], "per_day": 2}]})
    pipeline.run(db, settings, FakeSource([post(id="701", author_username="ann", text="agents one")]),
                 judge, drafter, meter)
    # A later round the same day: the drafter sees both drafts already written, and the cap of 2 leaves room for one.
    pipeline.run(db, settings, FakeSource([post(id="702", author_username="ben", text="agents two"),
                                           post(id="703", author_username="cat", text="agents three")]),
                 judge, drafter, meter)
    assert sorted(i["post_id"] for i in db.list_items("pending")) == ["701", "702"]
    assert "Already drafted today:\n- draft one\n- draft two" in completions.requests[-1]["messages"][1]["content"]


def test_quiet_hours():
    from app.server import in_quiet_hours
    assert in_quiet_hours(3, "01-07") and not in_quiet_hours(7, "01-07") and not in_quiet_hours(0, "01-07")
    assert in_quiet_hours(23, "23-07") and in_quiet_hours(2, "23-07") and not in_quiet_hours(12, "23-07")
    assert not in_quiet_hours(3, "")


def test_past_replies_are_shown_with_the_post_they_answered():
    from app.prompts import profile_block
    only_replies = profile_block({"sample_posts": ["nice", "this is longer"]})
    assert "<things_i_have_written>" in only_replies and "under 14 characters" in only_replies
    pairs = profile_block({"sample_posts": ["nice"], "sample_pairs": [
        {"post": "we raised a seed", "reply": "congrats!"}, {"post": "agents?", "reply": "  "}]})
    assert "<post>we raised a seed</post>\n<their_reply>congrats!</their_reply>" in pairs
    assert "<things_i_have_written>" not in pairs and "under 9 characters" in pairs


def test_each_post_lands_in_exactly_one_column(env):
    """Followed people go to the follow column whatever found them; other posts go to the topic
    column whose "want" fits best; nothing appears twice."""
    settings, db, _, drafter, meter, _ = env
    db.save_profile({
        "handle": "me", "voice": "short", "mentions_enabled": False,
        "directions": [
            {"name": "AI agents", "want": "WANT-AGENTS", "keywords": ["ai agents"], "per_day": 10},
            {"name": "consumer AI", "want": "WANT-CONSUMER", "keywords": ["consumer ai"], "per_day": 10},
            {"name": "People I follow", "want": "WANT-FRIENDS", "use_following": True, "per_day": 10},
        ],
    })
    feeds = {
        "ai agents": [post(id="1", author_username="amy", text="agents eval harness"),       # followed
                      post(id="2", author_username="stranger", text="agents for shoppers")],  # fits consumer
        "consumer ai": [post(id="3", author_username="other", text="agents memory infra")],  # fits agents
        "from:amy": [post(id="4", author_username="amy", text="we raised a seed round")],
    }

    class Src(FakeSource):
        def search(self, query, since_id, limit, top=False):
            ps = next((v for k, v in feeds.items() if k in query), [])
            return SearchResult(posts=ps, newest_id=max((p["id"] for p in ps), default=None))

        def following(self, handle, limit):
            return ["amy"]

    class Judge:
        def judge_posts(self, about, posts):
            def worth(p):
                if "WANT-FRIENDS" in about:
                    return 0.9
                consumer = "shoppers" in p["text"]
                return 0.9 if ("WANT-CONSUMER" in about) == consumer else 0.3
            return {p["id"]: answers(worth(p)) for p in posts}

    pipeline.run(db, settings, Src([]), Judge(), drafter, meter)
    where = {i["post_id"]: i["direction"] for i in db.list_items("pending")}
    assert where == {"1": "People I follow", "4": "People I follow", "2": "consumer AI", "3": "AI agents"}


def test_a_failed_search_does_not_lose_what_was_already_read(env):
    """X's rate limit mid-round: posts already read are judged and kept; the rest stays due."""
    settings, db, judge, drafter, meter, _ = env
    db.save_profile({"handle": "me", "voice": "short", "mentions_enabled": False, "directions": [
        {"name": "A", "want": "a", "keywords": ["first"], "per_day": 10},
        {"name": "B", "want": "b", "keywords": ["second"], "per_day": 10}]})

    class Src(FakeSource):
        def search(self, query, since_id, limit, top=False):
            if "second" in query:
                raise RuntimeError("No account available for queue SearchTimeline")
            return SearchResult(posts=[post(id="11", author_username="ann", text="agents one")], newest_id="11")

    stats = pipeline.run(db, settings, Src([]), judge, drafter, meter)
    assert [i["post_id"] for i in db.list_items("pending")] == ["11"]
    run = db.latest_run()
    assert run["status"] == "done" and "No account available" in run["error"]
    assert not any("second" in k for k in db.searched_at())


def test_more_brings_posts_the_daily_cap_held_back(env):
    from datetime import datetime, timedelta, timezone
    settings, db, judge, drafter, meter, _ = env
    db.save_profile(db.get_profile() | {"mentions_enabled": False, "directions": [
        {"name": "A", "want": "a", "keywords": ["k"], "per_day": 1}]})
    now = datetime.now(timezone.utc)

    def found(id, author, text="agents", days=0):
        return post(id=id, author_username=author, text=text, created_at=(now - timedelta(days=days)).isoformat())

    posts = [found(str(i), f"u{i}") for i in range(1, 8)]
    posts += [found("8", "old", days=9), found("9", "dull", text="lunch")]
    source = FakeSource(posts)
    pipeline.run(db, settings, source, judge, drafter, meter)
    assert [i["post_id"] for i in db.list_items("pending")] == ["1"]
    assert len(pipeline.spare_posts(db, settings)["A"]) == 6  # not the old one, not the dull one

    searches = len(source.calls)
    assert [pipeline.more(db, settings, source, drafter, "A") for _ in range(3)] == [5, 1, 0]
    assert len(source.calls) == searches  # nothing new is searched on X
    items = db.list_items("pending")
    assert {i["post_id"] for i in items} == {str(i) for i in range(1, 8)}
    assert all(i["drafts"] and i["direction"] == "A" for i in items)


def test_language_applies_to_searches_and_drafts(env):
    settings, db, judge, drafter, meter, completions = env
    db.save_profile(db.get_profile() | {"language": "es"})
    source = FakeSource([post(id="1", author_username="ann", text="agents")])
    pipeline.run(db, settings, source, judge, drafter, meter)
    assert any("lang:es" in q for q, *_ in source.calls) and not any("lang:en" in q for q, *_ in source.calls)
    assert 'the code "es"' in completions.requests[-1]["messages"][0]["content"]


def test_official_api_pays_for_authors_only_when_picked(env, tmp_path):
    from datetime import datetime, timedelta, timezone
    from app.sources.x_api import XApiSource
    settings, db, judge, drafter, meter, _ = env
    db.save_profile(db.get_profile() | {"mentions_enabled": False, "directions": [
        {"name": "A", "want": "a", "keywords": ["agents"], "per_day": 10}]})
    users = {"7": {"id": "7", "username": "ann", "name": "Ann", "description": "bio",
                   "public_metrics": {"followers_count": 5}}}
    now = datetime.now(timezone.utc)
    fresh = str((int(now.timestamp() * 1000) - 1288834974657) << 22)
    seen = []

    def handler(req):
        q = dict(req.url.params)
        seen.append((req.url.path, q))
        assert req.headers["authorization"] == "Bearer token"
        if req.url.path == "/2/users":
            return httpx.Response(200, json={"data": [users[i] for i in q["ids"].split(",")]})
        if "conversation_id" in q["query"]:
            return httpx.Response(200, json={"meta": {"result_count": 0}})
        return httpx.Response(200, json={"data": [
            {"id": fresh, "author_id": "7", "text": "short", "note_tweet": {"text": "agents &amp; evals, in full"},
             "created_at": now.isoformat(), "public_metrics": {"like_count": 3, "reply_count": 1, "retweet_count": 0}},
            {"id": str(int(fresh) + 1), "author_id": "8", "text": "lunch", "created_at": now.isoformat()}]})

    def source():
        return XApiSource("token", tmp_path / "authors.json", httpx.Client(transport=httpx.MockTransport(handler)))

    x = source()
    stats = pipeline.run(db, settings, x, judge, drafter, meter)
    [item] = db.list_items("pending")
    assert (item["author_username"], item["author_name"], item["text"]) == ("ann", "Ann", "agents & evals, in full")
    assert item["url"] == f"https://x.com/ann/status/{fresh}"
    # Two searches of two posts each, and one author: the post nobody sees costs no author lookup.
    assert [q["ids"] for path, q in seen if path == "/2/users"] == ["7"]
    assert stats["x_cost_usd"] == pytest.approx(4 * 0.005 + 0.010)
    top = next(q for path, q in seen if q.get("sort_order") == "relevancy" and "start_time" in q)
    assert "since:" not in top["query"]

    # The author is remembered, the cursor is used, and one too old for the API is left out.
    again = source()
    assert again.search("agents", fresh, 20).posts[0]["author_username"] == "ann"
    assert seen[-1][1]["since_id"] == fresh
    again.search("agents", str((int((now - timedelta(days=9)).timestamp() * 1000) - 1288834974657) << 22), 20)
    assert "since_id" not in seen[-1][1]


def test_official_api_reads_new_and_old_field_names(tmp_path):
    """Shapes taken from X's OpenAPI definition (2.175) and from its older documentation."""
    from app.sources.x_api import XApiSource
    new = {"id": "10", "author_id": "7", "text": "cut", "note_post": {"text": "whole"},
           "public_metrics": {"like_count": 4, "reply_count": 2, "repost_count": 3, "quote_count": 0}}
    old = {"id": "11", "author_id": "7", "text": "cut", "note_tweet": {"text": "whole"},
           "public_metrics": {"like_count": 4, "reply_count": 2, "retweet_count": 3, "quote_count": 0}}

    def client(accepts, body):
        def handler(req):
            if accepts not in req.url.params:
                return httpx.Response(400, json={"title": "Invalid Request", "errors": [{"message": "bad parameter"}]})
            return httpx.Response(200, json={"data": [body]})
        return httpx.Client(transport=httpx.MockTransport(handler))

    for accepts, body in (("post.fields", new), ("tweet.fields", old)):
        x = XApiSource("t", tmp_path / "a.json", client(accepts, body))
        [p] = x.search("q", None, 10).posts
        assert (p["text"], p["likes"], p["replies"], p["reposts"]) == ("whole", 4, 2, 3)
        assert x.cost_usd == pytest.approx(0.005)

    def no_author_field(req):
        if "author_id" in req.url.params.get("post.fields", "author_id"):
            return httpx.Response(400, json={"title": "Invalid Request"})
        return httpx.Response(200, json={"data": [new], "includes": {"users": [{"id": "7", "username": "ann"}]}})
    x = XApiSource("t", tmp_path / "b.json", httpx.Client(transport=httpx.MockTransport(no_author_field)))
    assert x.search("q", None, 10).posts[0]["author_username"] == "ann"
    assert x.cost_usd == pytest.approx(0.005 + 0.010)

    picky = XApiSource("t", tmp_path / "a.json", client("nothing", new))
    with pytest.raises(RuntimeError, match="400: Invalid Request"):
        picky.search("a bad query", None, 10)
    picky.client = client("post.fields", new)  # the next query still gets the best way of asking
    assert picky.search("q", None, 10).posts[0]["text"] == "whole"
    assert len(picky.post_fields) == 3


def test_official_api_says_what_went_wrong(tmp_path):
    from app.sources.x_api import XApiSource
    out_of_credits = httpx.MockTransport(lambda r: httpx.Response(402, json={"title": "CreditsDepleted"}))
    with pytest.raises(RuntimeError, match="402: CreditsDepleted"):
        XApiSource("t", tmp_path / "a.json", httpx.Client(transport=out_of_credits)).search("x", None, 10)


def test_find_posts_says_which_keys_are_missing(env, monkeypatch):
    from fastapi.testclient import TestClient
    from app import server
    settings, db, *_ = env
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server, "settings", replace(settings, x_source="x_api", x_bearer_token="", jev_api_key="",
                                                    draft_model="gpt-5.5", app_password=""))
    monkeypatch.setenv("OPENAI_API_KEY", "k")
    r = TestClient(server.app).post("/api/run")
    assert r.status_code == 400 and "X_BEARER_TOKEN" in r.json()["detail"] and "JEV" not in r.json()["detail"]


AI_SETTINGS = ("AI_API_KEY", "AI_BASE_URL", "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY", "OPENROUTER_API_KEY",
               "DRAFT_MODEL", "SCORE_MODEL", "JEV_API_KEY")


@pytest.mark.parametrize("key, draft, score, kept_in", [
    ("sk-ant-x", "claude-opus-5-5", "claude-haiku-5-5", "ANTHROPIC_API_KEY"),
    ("sk-or-x", "anthropic/claude-opus-5.5", "anthropic/claude-haiku-5.5", "OPENROUTER_API_KEY"),
    ("AIzaX", "gemini-4-hydrogen", "gemini-3.5-flash-lite", "GEMINI_API_KEY"),
    ("sk-proj-x", "gpt-5.5", "gpt-6-luna", "OPENAI_API_KEY"),
])
def test_one_ai_key_is_enough(monkeypatch, key, draft, score, kept_in):
    import os
    from app.judge import ModelJudge, make_judge
    from app.setup import keys
    for name in AI_SETTINGS:
        monkeypatch.setenv(name, "")
    monkeypatch.setenv("AI_API_KEY", key)
    settings = load_settings()
    assert (settings.draft_model, settings.score_model, os.environ[kept_in]) == (draft, score, key)
    assert keys(settings)[1][1]
    judge = make_judge(settings, Meter())
    assert isinstance(judge, ModelJudge) and judge.asker.model == score
    monkeypatch.setenv("DRAFT_MODEL", "my-choice")
    assert load_settings().draft_model == "my-choice"


def test_any_other_provider_by_its_address(monkeypatch):
    from app.llm import make_drafter
    from app.setup import keys
    for name in AI_SETTINGS:
        monkeypatch.setenv(name, "")
    monkeypatch.setenv("AI_BASE_URL", "http://localhost:11434/v1")
    assert not keys(load_settings())[1][1]  # nobody can guess which model is there
    monkeypatch.setenv("DRAFT_MODEL", "qwen/local")
    settings = load_settings()
    assert keys(settings)[1][1] and settings.score_model == "qwen/local"
    assert str(make_drafter(settings, Meter()).client.base_url) == "http://localhost:11434/v1/"


def test_an_ordinary_model_scores_posts():
    from app.judge import ModelJudge

    class Asker:
        def ask_json(self, *, system, user, schema, name):
            if "broken" in user:
                raise RuntimeError("no answer")
            assert "ABOUT" in system
            return {"posts": [{"number": 1, "worth_seeing": 80, "on_topic": 120, "repost_better": 0},
                              {"number": 99, "worth_seeing": 1, "on_topic": 1, "repost_better": 1}]}
    posts = [post(id=str(i), author_username="a", text="broken" if i == 10 else "x") for i in range(11)]
    got = ModelJudge(Asker()).judge_posts("ABOUT", posts)
    assert got == {"0": {"worth_seeing": {"noul": 0.8}, "on_topic": {"noul": 1.0}, "repost_better": {"noul": 0.0}}}


def test_following_is_read_once_when_it_costs_money(env):
    settings, db, *_ = env

    class Paid(FakeSource):
        charges_for_following = True
        reads = 0

        def following(self, handle, limit):
            self.reads += 1
            return ["amy"]

    source = Paid([])
    assert pipeline.following_of(db, source, "me") == ["amy"]
    with db.conn() as c:
        c.execute("UPDATE following SET fetched_at = '2020-01-01T00:00:00+00:00'")
    assert pipeline.following_of(db, source, "me") == ["amy"] and source.reads == 1


def test_follow_list_in_settings_is_used_and_costs_nothing(env):
    from app.setup import read_answers
    settings, db, judge, drafter, meter, _ = env

    class Paid(FakeSource):
        charges_for_following = True

        def following(self, handle, limit):
            raise AssertionError("this would cost money")

        def search(self, query, since_id, limit, top=False):
            # The official API does not say who wrote a post until it is asked.
            found = [post(id="5", author_username="user-77", text="agents", matched_by=query)] if "from:bob_2" in query else []
            return SearchResult(posts=found, newest_id="5" if found else None)

    profile = db.get_profile() | {"mentions_enabled": False, "directions": [
        {"name": "Topic", "want": "t", "keywords": ["k"]}, {"name": "Friends", "want": "f", "use_following": True}]}
    db.save_profile(read_answers('{"following": ["@amy", "bob_2"]}', profile))
    pipeline.run(db, settings, Paid([]), judge, drafter, meter)
    assert [i["direction"] for i in db.list_items("pending")] == ["Friends"]


def test_posts_nobody_looked_at_move_to_older_after_three_days(env, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from fastapi.testclient import TestClient
    from app import server
    settings, db, *_ = env
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server, "settings", replace(settings, app_password=""))
    for id, days in (("1", 1), ("2", 4)):
        made = datetime.now(timezone.utc) - timedelta(days=days)
        db.insert_posts([post(id=id, author_username="a", text="t", created_at=made.isoformat())])
        db.insert_item(id, 90, "", "", [], "pending", 1)
    client = TestClient(server.app)
    for page, ids in (("pending", ["1"]), ("older", ["2"])):
        r = client.get(f"/api/queue?status={page}").json()
        assert [i["post_id"] for i in r["items"]] == ids
        assert r["counts"] == {"pending": 1, "older": 1}


def test_posts_of_an_interrupted_round_are_scored_by_the_next(env):
    settings, db, judge, drafter, meter, _ = env
    cut_off = db.start_run()
    db.insert_posts([post(id="1", author_username="ann", text="agents")])  # read, then the process died
    pipeline.run(db, settings, FakeSource([post(id="2", author_username="ben", text="lunch")]), judge, drafter, meter)
    assert [i["post_id"] for i in db.list_items("pending")] == ["1"]
    with db.conn() as c:
        assert c.execute("SELECT status, error FROM runs WHERE id = ?", (cut_off,)).fetchone()[:] == ("failed", "Interrupted")
    calls = len(judge.calls)
    pipeline.run(db, settings, FakeSource([post(id="2", author_username="ben", text="lunch")]), judge, drafter, meter)
    assert len(judge.calls) == calls  # each post is scored once


def test_old_posts_are_neither_scored_nor_drafted(env):
    from datetime import datetime, timedelta, timezone
    settings, db, judge, drafter, meter, _ = env
    old = (datetime.now(timezone.utc) - timedelta(days=20)).isoformat()
    pipeline.run(db, settings, FakeSource([post(id="1", author_username="ann", text="agents", created_at=old)]),
                 judge, drafter, meter)
    assert not judge.calls and not db.list_items("pending")


def test_a_search_says_what_each_column_got(env):
    settings, db, judge, drafter, meter, _ = env
    db.save_profile({"handle": "me", "directions": [{"name": "a", "keywords": ["agents"]}, {"name": "b"}]})
    pipeline.run(db, settings, FakeSource([post(id="1", author_username="ann", text="agents")]), judge, drafter, meter)
    got = {c["name"]: (c["searches"] > 0, c["new"], c["picked"]) for c in db.latest_run()["columns"]}
    assert got == {"a": (True, 1, 1), "b": (False, 0, 0), pipeline.MENTIONS: (True, 0, 0)}


def test_every_outcome_is_said_in_words():
    import openai
    from app.explain import explain, summary
    assert summary(0, 0, 0, 0, "X asks for a break") == "The search did not work. X asks for a break."
    assert summary(9, 9, 1, 0, None) == "Found 1 post for you in 9 new ones."
    assert summary(9, 9, 5, 2, None, "AI") == "Found 5 posts for AI in 9 new ones. 2 more good posts are ready: press Find more again."
    assert summary(9, 9, 2, 0, "Oops") == "Found 2 posts for you in 9 new ones. It stopped early. Oops."
    assert "full for today" in summary(9, 9, 0, 3, None)
    assert "worth your time" in summary(9, 9, 0, 0, None)
    assert "Nothing new" in summary(0, 0, 0, 0, None)
    refused = httpx.Response(401, request=httpx.Request("POST", "https://a.test"))
    assert "AI_API_KEY" in explain(openai.AuthenticationError("no", response=refused, body=None))
    assert "connection" in explain(httpx.ConnectError("x"))
    assert "KeyError" in explain(KeyError("data"))


def test_posts_nobody_could_score_are_not_called_worthless(env):
    settings, db, _, drafter, meter, _ = env

    class Broken:
        problem = "Your AI account is out of credit"

        def judge_posts(self, about, posts):
            return {}
    with pytest.raises(RuntimeError):
        pipeline.run(db, settings, FakeSource([post(id="901", author_username="alice", text="agents?")]), Broken(), drafter, meter)
    assert db.latest_run()["summary"] == "The search did not work. Your AI account is out of credit."


def test_find_more_searches_one_column_past_its_daily_cap(env):
    settings, db, judge, drafter, meter, _ = env
    column = {"name": "A", "want": "agents", "keywords": ["agents"], "per_day": 1}
    db.save_profile(db.get_profile() | {"handle": "", "directions": [column, {**column, "name": "B", "keywords": ["nurses"]}]})
    asked = []

    class Source(FakeSource):
        def search(self, query, since_id, limit, top=False):
            asked.append((query, since_id))
            return super().search(query, since_id, limit, top)
    posts = [post(id=str(i), author_username=f"p{i}", text="agents?") for i in range(950, 958)]
    stats = pipeline.run(db, settings, Source(posts), judge, drafter, meter, only="A")
    assert stats["picked"] == pipeline.MORE_AT_ONCE
    assert asked and all("agents" in q and since is None for q, since in asked)
    assert {i["direction"] for i in db.list_items("pending")} == {"A"}
    assert pipeline.column_minutes(replace(settings, search_gap_seconds="4-20")) == 3
