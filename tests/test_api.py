"""End-to-end API tests through a WSGI test client (no network)."""

import datetime as dt
import io
import json
from http.cookies import SimpleCookie

import pytest

from server import db, progress
from server.app import ensure_invite_code, make_app
from server.checking import display
from server.content import ContentStore


class Client:
    def __init__(self, app):
        self.app, self.cookies = app, {}

    def request(self, method, path, data=None, csrf=True):
        raw = json.dumps(data).encode() if data is not None else b""
        env = {
            "REQUEST_METHOD": method, "PATH_INFO": path, "QUERY_STRING": "",
            "SERVER_NAME": "test", "SERVER_PORT": "80", "wsgi.url_scheme": "http",
            "wsgi.input": io.BytesIO(raw), "CONTENT_LENGTH": str(len(raw)),
            "CONTENT_TYPE": "application/json", "wsgi.errors": io.StringIO(),
        }
        if csrf:
            env["HTTP_X_BASZKU"] = "1"
        if self.cookies:
            env["HTTP_COOKIE"] = "; ".join(f"{k}={v}" for k, v in self.cookies.items())
        status = {}

        def start(s, headers, exc_info=None):
            status["code"] = int(s.split()[0])
            for k, v in headers:
                if k.lower() == "set-cookie":
                    c = SimpleCookie(v)
                    for key, morsel in c.items():
                        if morsel.value:
                            self.cookies[key] = morsel.value
                        else:
                            self.cookies.pop(key, None)
        out = b"".join(self.app(env, start))
        try:
            payload = json.loads(out)
        except ValueError:
            payload = out
        return status["code"], payload

    def get(self, path):
        return self.request("GET", path)

    def post(self, path, data=None, **kw):
        return self.request("POST", path, data or {}, **kw)


@pytest.fixture
def env(tmp_path):
    path = tmp_path / "test.db"
    db.migrate(path)
    code = ensure_invite_code(path)
    app = make_app(db_path=path, store=ContentStore())
    app.catchall = False
    return app, code, path


def register(app, username, code=None):
    c = Client(app)
    status, body = c.post("/api/register", {"username": username, "password": "password123",
                                            "invite": code})
    return c, status, body


def test_first_user_is_admin_and_others_need_invite(env):
    app, code, _ = env
    admin, status, body = register(app, "ana")
    assert status == 200 and body["is_admin"]
    _, status, _ = register(app, "bo", "wrong")
    assert status == 403
    _, status, body = register(app, "bo", code)
    assert status == 200 and not body["is_admin"]
    _, status, _ = register(app, "BO", code)
    assert status == 409


def test_csrf_header_required(env):
    app, _, _ = env
    c = Client(app)
    status, _ = c.post("/api/register", {"username": "x", "password": "y"}, csrf=False)
    assert status == 403


def test_login_logout(env):
    app, _, _ = env
    register(app, "ana")
    c = Client(app)
    assert c.post("/api/login", {"username": "ana", "password": "nope"})[0] == 401
    assert c.post("/api/login", {"username": "ana", "password": "password123"})[0] == 200
    assert c.get("/api/me")[0] == 200
    c.post("/api/logout")
    assert c.get("/api/me")[0] == 401


def play(c, lesson_id=None, wrong_first=False):
    path = f"/api/lessons/{lesson_id}/start" if lesson_id else "/api/practice/start"
    status, s = c.post(path)
    assert status == 200, s
    store = c.app.config["baszku.store"]
    conn = db.connect(c.app.config["test.db"])
    row = conn.execute("SELECT exercises FROM lesson_sessions WHERE id = ?",
                       (s["session"],)).fetchone()
    full = json.loads(row[0])
    for i, ex in enumerate(full):
        if ex["type"] in ("choice", "fill"):
            right = ex["_answer"]
        elif ex["type"] == "match":
            right = {"mistakes": 0}
        elif ex["type"] == "intro":
            right = None
        else:
            right = display(ex["_accept"][0])
        if wrong_first and ex["type"] not in ("intro", "match"):
            bad = (right + 1) % len(ex["options"]) if isinstance(right, int) else "zzzz"
            assert c.post(f"/api/sessions/{s['session']}/answer",
                          {"index": i, "answer": bad})[1]["status"] == "wrong"
        r = c.post(f"/api/sessions/{s['session']}/answer", {"index": i, "answer": right})[1]
        assert r["status"] == "correct", (ex, r)
    return c.post(f"/api/sessions/{s['session']}/finish")


def test_lesson_flow_unlocks_next_and_awards_xp(env):
    app, _, path = env
    app.config["test.db"] = path
    c, _, _ = register(app, "ana")
    course = c.get("/api/course")[1]
    lessons = [l for u in course["units"] for l in u["lessons"]]
    assert lessons[0]["state"] == "current" and lessons[1]["state"] == "locked"
    assert c.post(f"/api/lessons/{lessons[1]['id']}/start")[0] == 403
    status, result = play(c, lessons[0]["id"])
    assert status == 200
    assert result["perfect"] and result["xp"] == progress.LESSON_XP + progress.PERFECT_BONUS
    assert result["me"]["streak"]["days"] == 1
    assert result["next_lesson"] == lessons[1]["id"]
    course = c.get("/api/course")[1]
    states = [l["state"] for u in course["units"] for l in u["lessons"]]
    assert states[:2] == ["done", "current"]
    # Practice now has words to review
    status, result = play(c)
    assert status == 200 and result["xp"] >= progress.PRACTICE_XP


def test_mistakes_are_not_perfect(env):
    app, _, path = env
    app.config["test.db"] = path
    c, _, _ = register(app, "ana")
    status, result = play(c, "u01l1", wrong_first=True)
    assert status == 200 and not result["perfect"] and result["xp"] == progress.LESSON_XP


def test_finish_requires_all_answers(env):
    app, _, _ = env
    c, _, _ = register(app, "ana")
    s = c.post("/api/lessons/u01l1/start")[1]
    assert c.post(f"/api/sessions/{s['session']}/finish")[0] == 400


def test_league_and_profile(env):
    app, code, path = env
    app.config["test.db"] = path
    a, _, _ = register(app, "ana")
    b, _, _ = register(app, "bo", code)
    play(a, "u01l1")
    league = b.get("/api/league")[1]
    assert [s["username"] for s in league["standings"]][0] == "ana"
    prof = b.get("/api/users/ana")[1]
    assert prof["lessons_done"] == 1 and prof["words_known"] > 0


def test_league_settlement(env):
    _, _, path = env
    conn = db.connect(path)
    for name in ("a", "b", "c", "d"):
        conn.execute("INSERT INTO users (username, display_name, pw_hash, rank) "
                     "VALUES (?, ?, 'x', 1)", (name, name))
    last_week = progress.week_start() - dt.timedelta(days=7)
    db.set_setting(conn, "league_settled_until", last_week.isoformat())
    day = last_week + dt.timedelta(days=2)
    for uid, xp in ((1, 50), (2, 30), (3, 10)):
        conn.execute("INSERT INTO daily_xp VALUES (?, ?, ?)", (uid, day.isoformat(), xp))
    assert progress.process_leagues(conn, 6) == [last_week.isoformat()]
    ranks = dict(conn.execute("SELECT username, rank FROM users").fetchall())
    assert ranks == {"a": 2, "b": 1, "c": 1, "d": 0}
    assert progress.process_leagues(conn, 6) == []


def test_admin(env):
    app, _, _ = env
    admin, _, _ = register(app, "ana")
    over = admin.get("/api/admin")[1]
    assert over["invite_code"] and over["lint"]["errors"] == []
    new = admin.post("/api/admin/invite")[1]["invite_code"]
    assert new != over["invite_code"]
    user, _, _ = register(app, "bo", new)
    assert user.get("/api/admin")[0] == 403
    bo_id = [u for u in admin.get("/api/admin")[1]["users"] if u["username"] == "bo"][0]["id"]
    pw = admin.post(f"/api/admin/users/{bo_id}", {"action": "reset_password"})[1]["password"]
    c = Client(app)
    assert c.post("/api/login", {"username": "bo", "password": pw})[1]["must_change_pw"]


def test_streak_freeze():
    today = progress.today()

    class Row(dict):
        pass
    two_days = Row(streak=5, last_active_day=(today - dt.timedelta(days=2)).isoformat(),
                   last_freeze_day=None)
    assert progress.current_streak(two_days)["days"] == 5
    three_days = Row(streak=5, last_active_day=(today - dt.timedelta(days=3)).isoformat(),
                     last_freeze_day=None)
    assert progress.current_streak(three_days)["days"] == 0


def test_practice_skips_words_never_taught(env):
    """Old progress rows for words credited by mistake are ignored."""
    app, _, path = env
    app.config["test.db"] = path
    c, _, _ = register(app, "ana")
    play(c, "u01l1")
    before = c.get("/api/users/ana")[1]["words_known"]
    conn = db.connect(path)
    for w in ("ta.adj", "he.part"):
        conn.execute("INSERT INTO word_progress (user_id, word_id, strength, due) "
                     "VALUES (1, ?, 1, '2000-01-01')", (w,))
    conn.commit()
    s = c.post("/api/practice/start")[1]
    row = conn.execute("SELECT exercises FROM lesson_sessions WHERE id = ?",
                       (s["session"],)).fetchone()
    used = {w for ex in json.loads(row[0]) for w in ex["words"]}
    assert used and not used & {"ta.adj", "he.part"}
    assert c.get("/api/users/ana")[1]["words_known"] == before
    entry = next(e for e in c.get("/api/lexicon")[1]["entries"] if e["id"] == "ta.adj")
    assert entry["s"] is None
