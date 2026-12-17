"""The bottle application: JSON API under /api, plus the static front end."""

from __future__ import annotations

import datetime as dt
import functools
import json
import random
import re
import secrets
from pathlib import Path

import bottle
from bottle import HTTPResponse, request, response, static_file

from server import auth, db, progress
from server.content import AUDIO_DIR, ContentStore
from server.generator import Builder, course_pool, grade, public

ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = ROOT / "static"
COOKIE = "baszku_session"
CSRF_HEADER = "X-Baszku"
USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{2,32}$")
DAILY_GOALS = (10, 20, 30, 50)


def revision() -> str:
    f = ROOT / "REVISION"
    return f.read_text().strip() if f.exists() else "dev"


def fail(status: int, message: str):
    raise HTTPResponse(json.dumps({"error": message}), status=status,
                       headers={"Content-Type": "application/json"})


def body() -> dict:
    try:
        data = request.json
    except Exception:
        fail(400, "invalid JSON")
    return data if isinstance(data, dict) else {}


class DBPlugin:
    """Opens one SQLite connection per request and enforces the CSRF header
    on state-changing API calls (a custom header cannot be sent cross-site
    without a CORS preflight, which this app never grants)."""
    name, api = "baszku_db", 2

    def __init__(self, db_path):
        self.db_path = db_path

    def apply(self, callback, route):
        @functools.wraps(callback)
        def wrapper(*args, **kwargs):
            if (request.path.startswith("/api/") and request.method in ("POST", "PUT", "DELETE")
                    and request.get_header(CSRF_HEADER) != "1"):
                fail(403, "missing request header")
            conn = db.connect(self.db_path)
            request.environ["baszku.db"] = conn
            try:
                result = callback(*args, **kwargs)
                conn.commit()
                return result
            except HTTPResponse:
                conn.commit()
                raise
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()
        return wrapper


def conn():
    return request.environ["baszku.db"]


def make_app(db_path=None, store: ContentStore | None = None, secure_cookies: bool = False,
             static_dir: Path = STATIC_DIR, audio_dir: Path = AUDIO_DIR) -> bottle.Bottle:
    db_path = db_path or db.DEFAULT_DB
    store = store or ContentStore()
    store.on_reload.append(lambda c: db.apply_renames(db_path, c.renames))
    limiter = auth.LoginLimiter()
    app = bottle.Bottle()
    app.install(DBPlugin(db_path))
    app.config["baszku.store"] = store

    # --- helpers ------------------------------------------------------------

    def current_user():
        return auth.session_user(conn(), request.get_cookie(COOKIE))

    def need_user():
        u = current_user()
        if u is None:
            fail(401, "please log in")
        return u

    def need_admin():
        u = need_user()
        if not u["is_admin"]:
            fail(403, "admins only")
        return u

    def ranks():
        return store.get().course.get("ranks") or [{"bz": "Zaru", "en": "Citizen"}]

    def set_session_cookie(token):
        response.set_cookie(COOKIE, token, path="/", httponly=True, samesite="lax",
                            secure=secure_cookies, max_age=auth.SESSION_DAYS * 86400)

    def settle_leagues():
        progress.process_leagues(conn(), len(ranks()))

    def completed_lessons(user_id) -> dict:
        return {r["lesson_id"]: r for r in conn().execute(
            "SELECT * FROM lesson_progress WHERE user_id = ?", (user_id,))}

    def taught_words(done) -> set[str]:
        """Ids of the words taught by the given lessons."""
        c = store.get()
        return {c.resolve(w) for lid in done if lid in c.lessons
                for w in c.lessons[lid].get("words", [])}

    def lesson_states(user) -> dict[str, str]:
        content = store.get()
        done = completed_lessons(user["id"])
        states, open_next = {}, True
        for lid in content.lesson_order:
            if lid in done:
                states[lid] = "done"
            elif open_next or user["unlock_all"]:
                states[lid] = "current" if open_next else "open"
                open_next = False
            else:
                states[lid] = "locked"
        return states

    def me_payload(user):
        rank_list = ranks()
        r = min(user["rank"], len(rank_list) - 1)
        return {
            "username": user["username"], "display_name": user["display_name"],
            "is_admin": bool(user["is_admin"]), "unlock_all": bool(user["unlock_all"]),
            "must_change_pw": bool(user["must_change_pw"]),
            "daily_goal": user["daily_goal"], "xp_today": progress.xp_today(conn(), user["id"]),
            "xp_total": user["xp_total"], "streak": progress.current_streak(user),
            "streak_best": user["streak_best"], "rank": r, "rank_name": rank_list[r],
        }

    # --- static ---------------------------------------------------------------

    @app.get("/")
    def index():
        return static_file("index.html", root=str(static_dir))

    @app.get("/static/<path:path>")
    def static(path):
        return static_file(path, root=str(static_dir))

    @app.get("/audio/<path:path>")
    def audio(path):
        return static_file(path, root=str(audio_dir))

    # --- accounts ---------------------------------------------------------------

    @app.get("/api/status")
    def status():
        c = store.get()
        has_users = conn().execute("SELECT 1 FROM users LIMIT 1").fetchone() is not None
        return {"has_users": has_users, "revision": revision(),
                "lexicon_version": c.lexicon_version,
                "course_title": c.course.get("title", "Baszku"),
                "draft": bool(c.course.get("draft"))}

    @app.post("/api/register")
    def register():
        data = body()
        username = (data.get("username") or "").strip()
        password = data.get("password") or ""
        display = (data.get("display_name") or username).strip()[:40]
        if not USERNAME_RE.match(username):
            fail(400, "Usernames are 2–32 letters, digits, '.', '_' or '-'.")
        if len(password) < auth.MIN_PASSWORD:
            fail(400, f"Passwords need at least {auth.MIN_PASSWORD} characters.")
        first = conn().execute("SELECT 1 FROM users LIMIT 1").fetchone() is None
        if not first:
            code = db.get_setting(conn(), "invite_code")
            given = (data.get("invite") or "").strip().lower()
            if not code or not secrets.compare_digest(given, code.lower()):
                fail(403, "That invite code is not valid.")
        if conn().execute("SELECT 1 FROM users WHERE username = ?", (username,)).fetchone():
            fail(409, "That username is taken.")
        cur = conn().execute(
            "INSERT INTO users (username, display_name, pw_hash, is_admin) VALUES (?, ?, ?, ?)",
            (username, display or username, auth.hash_password(password), int(first)))
        set_session_cookie(auth.create_session(conn(), cur.lastrowid))
        user = conn().execute("SELECT * FROM users WHERE id = ?", (cur.lastrowid,)).fetchone()
        return me_payload(user)

    @app.post("/api/login")
    def login():
        data = body()
        username = (data.get("username") or "").strip()
        key = username.lower()
        if limiter.blocked(key):
            fail(429, "Too many failed attempts; try again in a few minutes.")
        user = conn().execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
        if user is None or not auth.verify_password(data.get("password") or "", user["pw_hash"]):
            limiter.fail(key)
            fail(401, "Wrong username or password.")
        limiter.clear(key)
        auth.purge_sessions(conn())
        set_session_cookie(auth.create_session(conn(), user["id"]))
        settle_leagues()
        return me_payload(user)

    @app.post("/api/logout")
    def logout():
        token = request.get_cookie(COOKIE)
        if token:
            auth.delete_session(conn(), token)
        response.delete_cookie(COOKIE, path="/")
        return {"ok": True}

    @app.get("/api/me")
    def me():
        return me_payload(need_user())

    @app.post("/api/me")
    def update_me():
        user = need_user()
        data = body()
        if "display_name" in data:
            name = str(data["display_name"]).strip()[:40]
            if not name:
                fail(400, "Display name cannot be empty.")
            conn().execute("UPDATE users SET display_name = ? WHERE id = ?", (name, user["id"]))
        if "daily_goal" in data:
            if data["daily_goal"] not in DAILY_GOALS:
                fail(400, "Unknown daily goal.")
            conn().execute("UPDATE users SET daily_goal = ? WHERE id = ?",
                           (data["daily_goal"], user["id"]))
        if data.get("new_password"):
            if not user["must_change_pw"] and not auth.verify_password(
                    data.get("old_password") or "", user["pw_hash"]):
                fail(403, "Your current password is not right.")
            if len(data["new_password"]) < auth.MIN_PASSWORD:
                fail(400, f"Passwords need at least {auth.MIN_PASSWORD} characters.")
            conn().execute("UPDATE users SET pw_hash = ?, must_change_pw = 0 WHERE id = ?",
                           (auth.hash_password(data["new_password"]), user["id"]))
        return me_payload(conn().execute("SELECT * FROM users WHERE id = ?",
                                         (user["id"],)).fetchone())

    # --- course ---------------------------------------------------------------------

    @app.get("/api/course")
    def course():
        user = need_user()
        c = store.get()
        states = lesson_states(user)
        done = completed_lessons(user["id"])
        units = []
        for u in c.units:
            lessons = [{"id": l["id"], "title": l["title"], "state": states[l["id"]],
                        "completions": done[l["id"]]["completions"] if l["id"] in done else 0}
                       for l in u["lessons"]]
            units.append({"id": u["id"], "title": u["title"], "bz_title": u.get("bz_title", ""),
                          "description": u.get("description", ""),
                          "has_grammar": bool(c.grammar.get(u["id"])), "lessons": lessons})
        return {"title": c.course.get("title"), "draft": bool(c.course.get("draft")),
                "units": units}

    @app.get("/api/grammar/<unit_id>")
    def grammar(unit_id):
        need_user()
        c = store.get()
        unit = next((u for u in c.units if u["id"] == unit_id), None)
        if unit is None or not c.grammar.get(unit_id):
            fail(404, "No grammar notes for that unit.")
        return {"unit": unit["title"], "markdown": c.grammar[unit_id]}

    @app.get("/api/lexicon")
    def lexicon():
        user = need_user()
        c = store.get()
        strengths = progress.word_strengths(conn(), user["id"])
        taught = {c.resolve(w) for w in course_pool(c)}
        learned = taught_words(completed_lessons(user["id"]))
        entries = [{"id": e["id"], "bz": e["bz"], "en": e["en_text"], "pos": e["pos"],
                    "info": e.get("info", ""), "flags": e.get("flags", []),
                    "s": strengths.get(e["id"]) if e["id"] in learned else None,
                    "t": e["id"] in taught,
                    "audio": c.audio_url(e["bz"])} for e in c.entries]
        return {"version": c.lexicon_version, "entries": entries, "names": c.names}

    # --- sessions -------------------------------------------------------------------

    def start_session(user, kind, lesson_id, exercises):
        sid = secrets.token_urlsafe(12)
        conn().execute("DELETE FROM lesson_sessions WHERE user_id = ? AND finished_at IS NULL "
                       "AND created_at < datetime('now', '-2 days')", (user["id"],))
        conn().execute("INSERT INTO lesson_sessions (id, user_id, kind, lesson_id, exercises) "
                       "VALUES (?, ?, ?, ?, ?)",
                       (sid, user["id"], kind, lesson_id, json.dumps(exercises)))
        return {"session": sid, "kind": kind, "lesson_id": lesson_id,
                "exercises": [public(e) for e in exercises]}

    @app.post("/api/lessons/<lesson_id>/start")
    def start_lesson(lesson_id):
        user = need_user()
        c = store.get()
        lesson = c.lessons.get(lesson_id)
        if lesson is None:
            fail(404, "No such lesson.")
        if lesson_states(user)[lesson_id] == "locked":
            fail(403, "That lesson is still locked.")
        first_time = lesson_id not in completed_lessons(user["id"])
        builder = Builder(c, random.Random(), course_pool(c, lesson_id))
        exercises = builder.lesson(lesson, progress.known_words(conn(), user["id"]), first_time)
        payload = start_session(user, "lesson", lesson_id, exercises)
        payload["title"] = lesson["title"]
        return payload

    @app.post("/api/practice/start")
    def start_practice():
        user = need_user()
        c = store.get()
        done = completed_lessons(user["id"])
        taught = taught_words(done)
        words = progress.due_words(conn(), user["id"], taught)
        if not words:
            fail(400, "Finish a lesson first: practice reviews words you have learned.")
        sentences = [s for lid in c.lesson_order if lid in done
                     for s in c.lessons[lid].get("sentences", [])]
        exercises = Builder(c, random.Random(), course_pool(c), taught).practice(words, sentences)
        payload = start_session(user, "practice", None, exercises)
        payload["title"] = "Practice"
        return payload

    def load_session(sid, user):
        row = conn().execute("SELECT * FROM lesson_sessions WHERE id = ? AND user_id = ?",
                             (sid, user["id"])).fetchone()
        if row is None:
            fail(404, "That session has expired; start the lesson again.")
        return row

    @app.post("/api/sessions/<sid>/answer")
    def answer(sid):
        user = need_user()
        row = load_session(sid, user)
        if row["finished_at"]:
            fail(409, "That session is finished.")
        data = body()
        exercises = json.loads(row["exercises"])
        try:
            index = int(data.get("index"))
            ex = exercises[index]
        except (TypeError, ValueError, IndexError):
            fail(400, "Unknown exercise.")
        result = grade(ex, data.get("answer"), store.get().analyzer)
        results = json.loads(row["results"])
        entry = results.setdefault(str(index), {"first": result.status})
        entry["last"] = result.status
        conn().execute("UPDATE lesson_sessions SET results = ? WHERE id = ?",
                       (json.dumps(results), sid))
        return result.as_dict()

    @app.post("/api/sessions/<sid>/finish")
    def finish(sid):
        user = need_user()
        row = load_session(sid, user)
        if row["finished_at"]:
            fail(409, "That session is finished.")
        exercises = json.loads(row["exercises"])
        results = json.loads(row["results"])
        if len(results) < len(exercises):
            fail(400, "Some exercises have not been answered.")
        graded = [i for i, e in enumerate(exercises) if e["type"] != "intro"]
        first_ok = [i for i in graded if results[str(i)]["first"] == "correct"
                    or (results[str(i)]["first"] == "typo" and exercises[i]["type"] != "match")]
        score = len(first_ok) / len(graded) if graded else 1.0
        perfect = len(first_ok) == len(graded)
        for i, ex in enumerate(exercises):
            ok = None if ex["type"] == "intro" else i in first_ok
            for w in ex.get("words", []):
                progress.touch_word(conn(), user["id"], w, ok)
        base = progress.LESSON_XP if row["kind"] == "lesson" else progress.PRACTICE_XP
        xp = base + (progress.PERFECT_BONUS if perfect else 0)
        settle_leagues()
        streak = progress.award_xp(conn(), user["id"], xp)
        now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
        if row["kind"] == "lesson":
            conn().execute(
                "INSERT INTO lesson_progress (user_id, lesson_id, completions, best_score, "
                "first_completed, last_completed) VALUES (?, ?, 1, ?, ?, ?) "
                "ON CONFLICT(user_id, lesson_id) DO UPDATE SET completions = completions + 1, "
                "best_score = MAX(best_score, excluded.best_score), "
                "last_completed = excluded.last_completed",
                (user["id"], row["lesson_id"], score, now, now))
        conn().execute("UPDATE lesson_sessions SET finished_at = ? WHERE id = ?", (now, sid))
        fresh = conn().execute("SELECT * FROM users WHERE id = ?", (user["id"],)).fetchone()
        nxt = next((lid for lid, s in lesson_states(fresh).items() if s in ("current", "open")),
                   None)
        return {"xp": xp, "perfect": perfect, "score": round(score, 3),
                "freeze_used": streak["freeze_used"], "next_lesson": nxt,
                "me": me_payload(fresh)}

    # --- league and profiles ---------------------------------------------------------

    @app.get("/api/league")
    def league():
        user = need_user()
        settle_leagues()
        start = progress.week_start()
        last = conn().execute(
            "SELECT * FROM league_results WHERE user_id = ? ORDER BY week_start DESC LIMIT 1",
            (user["id"],)).fetchone()
        return {"week_start": start.isoformat(),
                "ends_at": progress.week_end(start).isoformat(),
                "ranks": ranks(), "standings": progress.standings(conn()),
                "me": user["username"],
                "last_week": dict(last) if last else None}

    @app.get("/api/users/<username>")
    def profile(username):
        need_user()
        u = conn().execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
        if u is None:
            fail(404, "No such user.")
        c = store.get()
        done = completed_lessons(u["id"])
        units_done = [un["title"] for un in c.units
                      if un["lessons"] and all(l["id"] in done for l in un["lessons"])]
        today = progress.today()
        history = []
        for back in range(13, -1, -1):
            day = today - dt.timedelta(days=back)
            r = conn().execute("SELECT xp FROM daily_xp WHERE user_id = ? AND day = ?",
                               (u["id"], day.isoformat())).fetchone()
            history.append({"day": day.isoformat(), "xp": r[0] if r else 0})
        rank_list = ranks()
        r = min(u["rank"], len(rank_list) - 1)
        words = len(progress.known_words(conn(), u["id"]) & taught_words(done))
        return {"username": u["username"], "display_name": u["display_name"],
                "joined": u["created_at"][:10], "xp_total": u["xp_total"],
                "streak": progress.current_streak(u)["days"], "streak_best": u["streak_best"],
                "rank": r, "rank_name": rank_list[r], "lessons_done": len(done),
                "lessons_total": len(c.lesson_order), "units_done": units_done,
                "words_known": words, "history": history}

    # --- admin ------------------------------------------------------------------------

    @app.get("/api/admin")
    def admin_overview():
        need_admin()
        from tools.lint_content import lint
        c = store.get()
        issues = lint(c)
        users = [dict(id=r["id"], username=r["username"], display_name=r["display_name"],
                      is_admin=bool(r["is_admin"]), unlock_all=bool(r["unlock_all"]),
                      xp_total=r["xp_total"], last_active_day=r["last_active_day"],
                      created_at=r["created_at"])
                 for r in conn().execute("SELECT * FROM users ORDER BY created_at")]
        return {"users": users, "invite_code": db.get_setting(conn(), "invite_code"),
                "revision": revision(), "lexicon_version": c.lexicon_version,
                "content_error": store.error,
                "lessons": len(c.lesson_order), "units": len(c.units),
                "lint": {"errors": [i for i in issues if i["level"] == "error"],
                         "warnings": [i for i in issues if i["level"] == "warning"]}}

    @app.post("/api/admin/users/<user_id:int>")
    def admin_user(user_id):
        admin = need_admin()
        action = body().get("action")
        target = conn().execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if target is None:
            fail(404, "No such user.")
        if action == "reset_password":
            pw = auth.random_password()
            conn().execute("UPDATE users SET pw_hash = ?, must_change_pw = 1 WHERE id = ?",
                           (auth.hash_password(pw), user_id))
            conn().execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
            return {"ok": True, "password": pw}
        if action == "toggle_unlock":
            conn().execute("UPDATE users SET unlock_all = 1 - unlock_all WHERE id = ?", (user_id,))
            return {"ok": True}
        if action in ("toggle_admin", "delete") and user_id == admin["id"]:
            fail(400, "You cannot do that to your own account.")
        if action == "toggle_admin":
            conn().execute("UPDATE users SET is_admin = 1 - is_admin WHERE id = ?", (user_id,))
            return {"ok": True}
        if action == "delete":
            conn().execute("DELETE FROM users WHERE id = ?", (user_id,))
            return {"ok": True}
        fail(400, "Unknown action.")

    @app.post("/api/admin/invite")
    def admin_invite():
        need_admin()
        code = auth.new_invite_code()
        db.set_setting(conn(), "invite_code", code)
        return {"invite_code": code}

    @app.error(404)
    def not_found(err):
        if request.path.startswith("/api/"):
            response.content_type = "application/json"
            return json.dumps({"error": "not found"})
        return err.body

    return app


def ensure_invite_code(db_path) -> str:
    c = db.connect(db_path)
    try:
        with c:
            code = db.get_setting(c, "invite_code")
            if not code:
                code = auth.new_invite_code()
                db.set_setting(c, "invite_code", code)
        return code
    finally:
        c.close()
