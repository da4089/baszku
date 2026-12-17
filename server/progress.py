"""XP, daily goals, streaks, word strength (spaced repetition) and leagues.

Days and weeks follow BASZKU_TZ (an IANA zone such as Australia/Sydney);
without it, the server's local time. Weeks start on Monday.
"""

from __future__ import annotations

import datetime as dt
import math
import os
from zoneinfo import ZoneInfo

from server.db import get_setting, set_setting

INTERVALS = [0, 1, 2, 4, 8, 16, 32]   # days until review, by strength
MAX_STRENGTH = len(INTERVALS) - 1
FREEZE_EVERY_DAYS = 7                 # one missed day forgiven per week

LESSON_XP = 10
PERFECT_BONUS = 5
PRACTICE_XP = 10


def _tz():
    name = os.environ.get("BASZKU_TZ")
    return ZoneInfo(name) if name else None


def today() -> dt.date:
    return dt.datetime.now(_tz()).date()


def week_start(day: dt.date | None = None) -> dt.date:
    day = day or today()
    return day - dt.timedelta(days=day.weekday())


def week_end(start: dt.date) -> dt.datetime:
    """When the week starting `start` ends, as an aware datetime."""
    return dt.datetime.combine(start + dt.timedelta(days=7), dt.time(), _tz() or dt.timezone.utc)


def _d(s: str | None) -> dt.date | None:
    return dt.date.fromisoformat(s) if s else None


# --- XP and streaks --------------------------------------------------------

def award_xp(conn, user_id: int, xp: int) -> dict:
    t = today()
    conn.execute("INSERT INTO daily_xp (user_id, day, xp) VALUES (?, ?, ?) "
                 "ON CONFLICT(user_id, day) DO UPDATE SET xp = xp + excluded.xp",
                 (user_id, t.isoformat(), xp))
    u = conn.execute("SELECT streak, streak_best, last_active_day, last_freeze_day "
                     "FROM users WHERE id = ?", (user_id,)).fetchone()
    last, freeze = _d(u["last_active_day"]), _d(u["last_freeze_day"])
    streak, froze = u["streak"], False
    if last == t:
        pass
    elif last == t - dt.timedelta(days=1):
        streak += 1
    elif last == t - dt.timedelta(days=2) and freeze_available(freeze, t):
        streak += 1
        freeze, froze = t - dt.timedelta(days=1), True
    else:
        streak = 1
    conn.execute("UPDATE users SET xp_total = xp_total + ?, streak = ?, "
                 "streak_best = MAX(streak_best, ?), last_active_day = ?, last_freeze_day = ? "
                 "WHERE id = ?",
                 (xp, streak, streak, t.isoformat(), freeze.isoformat() if freeze else None,
                  user_id))
    return {"streak": streak, "freeze_used": froze}


def freeze_available(last_freeze: dt.date | None, t: dt.date | None = None) -> bool:
    t = t or today()
    return last_freeze is None or (t - last_freeze).days >= FREEZE_EVERY_DAYS


def current_streak(user) -> dict:
    """The streak as it stands now: 0 if broken, 'at_risk' if today has no XP."""
    t = today()
    last, freeze = _d(user["last_active_day"]), _d(user["last_freeze_day"])
    if last is None:
        return {"days": 0, "today": False, "at_risk": False}
    gap = (t - last).days
    if gap == 0:
        return {"days": user["streak"], "today": True, "at_risk": False}
    if gap == 1:
        return {"days": user["streak"], "today": False, "at_risk": True}
    if gap == 2 and freeze_available(freeze, t):
        return {"days": user["streak"], "today": False, "at_risk": True, "freeze": True}
    return {"days": 0, "today": False, "at_risk": False}


def xp_today(conn, user_id: int) -> int:
    row = conn.execute("SELECT xp FROM daily_xp WHERE user_id = ? AND day = ?",
                       (user_id, today().isoformat())).fetchone()
    return row[0] if row else 0


def xp_between(conn, user_id: int, start: dt.date, days: int = 7) -> int:
    row = conn.execute("SELECT COALESCE(SUM(xp), 0) FROM daily_xp WHERE user_id = ? "
                       "AND day >= ? AND day < ?",
                       (user_id, start.isoformat(),
                        (start + dt.timedelta(days=days)).isoformat())).fetchone()
    return row[0]


# --- Word strength ---------------------------------------------------------

def touch_word(conn, user_id: int, word_id: str, ok: bool | None):
    """ok=None: the word was introduced; True/False: answered right/wrong."""
    t = today()
    row = conn.execute("SELECT strength FROM word_progress WHERE user_id = ? AND word_id = ?",
                       (user_id, word_id)).fetchone()
    if row is None:
        strength = 1 if ok is not False else 0
    elif ok is None:
        strength = max(row[0], 1)
    elif ok:
        strength = min(MAX_STRENGTH, row[0] + 1)
    else:
        strength = max(0, row[0] - 2)
    due = (t + dt.timedelta(days=INTERVALS[strength])).isoformat()
    conn.execute(
        "INSERT INTO word_progress (user_id, word_id, strength, correct, wrong, last_seen, due) "
        "VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(user_id, word_id) DO UPDATE SET "
        "strength = excluded.strength, correct = correct + excluded.correct, "
        "wrong = wrong + excluded.wrong, last_seen = excluded.last_seen, due = excluded.due",
        (user_id, word_id, strength, int(ok is True), int(ok is False), t.isoformat(), due))


def due_words(conn, user_id: int, taught: set[str], limit: int = 8) -> list[str]:
    """The words most in need of review, among those the user was taught."""
    rows = conn.execute("SELECT word_id FROM word_progress WHERE user_id = ? "
                        "ORDER BY due ASC, strength ASC, last_seen ASC", (user_id,))
    return [r[0] for r in rows if r[0] in taught][:limit]


def known_words(conn, user_id: int) -> set[str]:
    return {r[0] for r in conn.execute(
        "SELECT word_id FROM word_progress WHERE user_id = ? AND strength > 0", (user_id,))}


def word_strengths(conn, user_id: int) -> dict[str, int]:
    """Strength now, decayed by one level per missed review interval."""
    t = today()
    out = {}
    for r in conn.execute("SELECT word_id, strength, due FROM word_progress WHERE user_id = ?",
                          (user_id,)):
        s, due = r["strength"], _d(r["due"])
        if due and due < t:
            overdue = (t - due).days
            s = max(0, s - 1 - overdue // max(1, INTERVALS[s] or 1))
        out[r["word_id"]] = s
    return out


# --- Leagues -----------------------------------------------------------------

def process_leagues(conn, rank_count: int) -> list[str]:
    """Settle every finished week since the last run. In each week the top
    third of users who earned XP move up a rank; users with no XP move down.
    Returns the week starts that were settled."""
    current = week_start()
    last = get_setting(conn, "league_settled_until")
    if last is None:
        set_setting(conn, "league_settled_until", current.isoformat())
        return []
    start, settled = dt.date.fromisoformat(last), []
    while start < current:
        users = conn.execute("SELECT id, rank FROM users").fetchall()
        scores = sorted(((xp_between(conn, u["id"], start), u["id"], u["rank"]) for u in users),
                        key=lambda x: (-x[0], x[1]))
        active = [s for s in scores if s[0] > 0]
        promote = {uid for _xp, uid, _r in active[:math.ceil(len(active) / 3)]}
        for position, (xp, uid, rank) in enumerate(scores, start=1):
            if uid in promote:
                new = min(rank + 1, rank_count - 1)
            elif xp == 0:
                new = max(rank - 1, 0)
            else:
                new = rank
            conn.execute("INSERT OR REPLACE INTO league_results "
                         "(week_start, user_id, xp, position, old_rank, new_rank) "
                         "VALUES (?, ?, ?, ?, ?, ?)",
                         (start.isoformat(), uid, xp, position if xp else None, rank, new))
            conn.execute("UPDATE users SET rank = ? WHERE id = ?", (new, uid))
        settled.append(start.isoformat())
        start += dt.timedelta(days=7)
    set_setting(conn, "league_settled_until", current.isoformat())
    return settled


def standings(conn) -> list[dict]:
    start = week_start()
    rows = conn.execute("SELECT id, username, display_name, rank, streak, last_active_day, "
                        "last_freeze_day, xp_total FROM users").fetchall()
    out = []
    for r in rows:
        out.append({"username": r["username"], "display_name": r["display_name"],
                    "rank": r["rank"], "xp_week": xp_between(conn, r["id"], start),
                    "xp_total": r["xp_total"], "streak": current_streak(r)["days"]})
    out.sort(key=lambda x: (-x["xp_week"], x["display_name"].lower()))
    return out
