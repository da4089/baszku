// Page views: course map, lessons, grammar, dictionary, honour board,
// profiles, settings and admin.

import { api } from "./api.js";
import { state, setMe, getView } from "./app.js";
import { runSession } from "./lesson.js";
import { renderMarkdown } from "./md.js";
import { h, mount, icon, pips, playAudio, ROMAN, timeLeft } from "./util.js";

// --- course map ------------------------------------------------------------

export async function mapView() {
  const course = await api.get("/api/course");
  const me = state.me;
  const anyDone = course.units.some((u) => u.lessons.some((l) => l.state === "done"));
  const units = course.units.map((u, ui) => {
    const nodes = u.lessons.map((l, li) => {
      const inner = l.state === "done" ? h("img", { src: "/static/img/star.svg", alt: "done" })
        : l.state === "locked" ? h("img", { src: "/static/img/lock.svg", alt: "locked" })
        : String(li + 1);
      return h("a", { class: `node ${l.state}`, href: l.state === "locked" ? null : `#/lesson/${l.id}`,
        title: l.completions ? `Completed ${l.completions}×` : l.title },
        h("div", { class: "block" }, inner),
        h("div", { class: "label" }, l.title));
    });
    return h("section", { class: "poster unit" },
      h("div", { class: "poster-head unit-head" },
        h("div", { class: "unit-num" }, ROMAN[ui] || ui + 1),
        h("div", { class: "unit-titles" }, h("h2", {}, u.title), h("div", { class: "bz" }, u.bz_title)),
        u.has_grammar ? h("a", { class: "btn btn-small", href: `#/grammar/${u.id}` }, "Manual") : null),
      h("div", { class: "poster-body" },
        u.description ? h("p", { class: "unit-desc" }, u.description) : null,
        h("div", { class: "path" }, nodes)));
  });
  return h("div", {},
    h("section", { class: "panel practice-bar" },
      h("div", { class: "spacer" },
        h("h2", { style: { margin: 0 } }, `Tala, ${me.display_name}!`),
        h("div", { class: "muted" }, me.streak.today ? "Today's shift is done. Keep going for the Honour Board!"
          : me.streak.days ? `Earn XP today to keep your ${me.streak.days}-day streak.` : "Start a lesson to begin your streak.")),
      h("a", { class: "btn btn-red", href: "#/practice", style: anyDone ? {} : { display: "none" } }, "Practice")),
    units);
}

// --- lessons and practice --------------------------------------------------------

export async function lessonView(lessonId) {
  const session = lessonId ? await api.post(`/api/lessons/${lessonId}/start`) : await api.post("/api/practice/start");
  const view = getView();
  runSession(view, session, {
    onExit: () => { location.hash = "#/"; },
    onFinished: (result) => {
      setMe(result.me);
      mount(view, resultView(session, result));
    },
  });
  return null;   // the player mounts itself
}

function resultView(session, r) {
  const me = r.me;
  const goalDone = me.xp_today >= me.daily_goal;
  return h("div", { class: "player" },
    h("section", { class: "poster result" },
      h("div", { class: "poster-head" }, h("h1", {}, session.kind === "practice" ? "Drill complete!" : "Shift complete!")),
      h("div", { class: "poster-body" },
        h("div", { class: "big" }, r.perfect ? "Perfect!" : "Yajid!"),
        h("div", { class: "stats" },
          h("div", { class: "stat" }, h("span", { class: "n" }, `+${r.xp}`), h("span", { class: "l" }, "XP earned")),
          h("div", { class: "stat" }, h("span", { class: "n" }, `${Math.round(r.score * 100)}%`), h("span", { class: "l" }, "right first time")),
          h("div", { class: "stat" }, h("span", { class: "n" }, me.streak.days), h("span", { class: "l" }, "day streak")),
          h("div", { class: "stat" }, h("span", { class: "n" }, `${me.xp_today}/${me.daily_goal}`), h("span", { class: "l" }, goalDone ? "daily goal met!" : "daily goal"))),
        r.freeze_used ? h("p", {}, "A streak freeze covered the day you missed.") : null,
        h("div", { class: "row", style: { justifyContent: "center" } },
          h("a", { class: "btn", href: "#/" }, "Back to the plan"),
          r.next_lesson && session.kind === "lesson" && r.next_lesson !== session.lesson_id
            ? h("a", { class: "btn btn-red", href: `#/lesson/${r.next_lesson}` }, "Next lesson") : null))));
}

// --- grammar --------------------------------------------------------------------------

export async function grammarView(unitId) {
  const g = await api.get(`/api/grammar/${unitId}`);
  return h("section", { class: "poster" },
    h("div", { class: "poster-head" }, h("h2", {}, `Manual: ${g.unit}`), h("span", { class: "spacer" }),
      h("a", { class: "btn btn-small", href: "#/" }, "Back")),
    h("div", { class: "poster-body" }, renderMarkdown(g.markdown)));
}

// --- dictionary ---------------------------------------------------------------------------

let lexiconCache = null;

export async function dictionaryView() {
  if (!lexiconCache) lexiconCache = await api.get("/api/lexicon");
  const lex = lexiconCache;
  lexiconCache = null;   // refetch next visit so strengths stay current
  const search = h("input", { type: "search", placeholder: "Search Baszku or English…", autofocus: true });
  const filter = h("select", {},
    h("option", { value: "all" }, "All words"),
    h("option", { value: "learned" }, "Words I'm learning"),
    h("option", { value: "course" }, "Taught in the course"),
    h("option", { value: "names" }, "Traditional names"),
    ...["noun", "verb", "adjective", "phrase"].map((p) => h("option", { value: `pos:${p}` }, `${p}s`)));
  const list = h("ul", { class: "dict-list" });
  const count = h("p", { class: "muted" });

  function draw() {
    const q = search.value.trim().toLowerCase();
    const f = filter.value;
    if (f === "names") {
      const rows = lex.names.filter((n) => !q || n.name.toLowerCase().includes(q) || n.meaning.toLowerCase().includes(q));
      count.textContent = `${rows.length} names`;
      mount(list, rows.slice(0, 300).map((n) => h("li", {},
        h("span", { class: "bz" }, n.name), h("span", {}, n.meaning, n.notes ? h("div", { class: "info" }, n.notes) : null), h("span"))));
      return;
    }
    let rows = lex.entries;
    if (f === "learned") rows = rows.filter((e) => e.s != null);
    else if (f === "course") rows = rows.filter((e) => e.t);
    else if (f.startsWith("pos:")) rows = rows.filter((e) => e.pos.includes(f.slice(4)));
    if (q) {
      rows = rows.filter((e) => e.bz.toLowerCase().includes(q) || e.en.toLowerCase().includes(q));
      rows.sort((a, b) => (b.bz.toLowerCase() === q || b.en.toLowerCase() === q) - (a.bz.toLowerCase() === q || a.en.toLowerCase() === q));
    }
    count.textContent = `${rows.length} of ${lex.entries.length} entries`;
    mount(list, rows.slice(0, 300).map((e) => h("li", {},
      h("span", { class: "bz" }, e.bz,
        e.audio ? h("button", { class: "btn btn-small", style: { marginLeft: ".4rem" }, onclick: () => playAudio(e.audio) }, "🔊") : null),
      h("span", {}, e.en, e.info ? h("div", { class: "info" }, e.info) : null),
      h("span", { class: "row" },
        h("span", { class: "tag" }, e.pos.join("/")),
        e.flags.includes("indecent") ? h("span", { class: "tag tag-red" }, "rude") : null,
        e.t ? pips(e.s) : null))));
    if (rows.length > 300) list.append(h("li", { class: "muted" }, "…keep typing to narrow the list"));
  }
  search.addEventListener("input", draw);
  filter.addEventListener("change", draw);
  draw();
  return h("section", { class: "poster" },
    h("div", { class: "poster-head" }, h("h2", {}, "Dictionary"), h("span", { class: "spacer" }),
      h("span", { class: "tag tag-gold" }, `Lexicon V${lex.version}`)),
    h("div", { class: "poster-body" }, h("div", { class: "dict-controls" }, search, filter), count, list));
}

// --- honour board -----------------------------------------------------------------------------

export async function leagueView() {
  const L = await api.get("/api/league");
  const active = L.standings.filter((s) => s.xp_week > 0).length;
  const promote = Math.ceil(active / 3);
  let last = null;
  if (L.last_week) {
    const lw = L.last_week, up = lw.new_rank > lw.old_rank, down = lw.new_rank < lw.old_rank;
    last = h("section", { class: "panel" },
      h("b", {}, "Last week: "),
      up ? `promoted to ${L.ranks[lw.new_rank].en} (${L.ranks[lw.new_rank].bz})! Glory to the worker!`
        : down ? `no XP earned, so you dropped to ${L.ranks[lw.new_rank].en}.`
        : `you held your rank with ${lw.xp} XP.`);
  }
  // Rank and streak have their own columns, or sit under the name on phones.
  const rank = (s) => h("span", { class: "rank-badge" }, L.ranks[Math.min(s.rank, L.ranks.length - 1)].en);
  const streak = (s) => h("span", { class: `row streak ${s.streak ? "" : "cold"}` }, icon("flame", "streak"), s.streak);
  const rows = L.standings.map((s, i) => h("tr", {
    class: [s.username === L.me ? "me" : "", s.xp_week > 0 && i < promote ? "promote" : ""].join(" ") },
    h("td", { class: "pos" }, s.xp_week > 0 ? i + 1 : "–"),
    h("td", {}, h("a", { href: `#/u/${encodeURIComponent(s.username)}` }, s.display_name),
      h("div", { class: "row narrow-only" }, rank(s), streak(s))),
    h("td", { class: "wide-only" }, rank(s)),
    h("td", { class: "wide-only" }, streak(s)),
    h("td", { class: "xp" }, h("b", {}, s.xp_week), " XP")));
  return h("div", {},
    last,
    h("section", { class: "poster" },
      h("div", { class: "poster-head" }, h("h2", {}, "Honour Board"), h("span", { class: "spacer" }),
        h("span", { class: "tag tag-gold" }, timeLeft(L.ends_at))),
      h("div", { class: "poster-body" },
        h("p", {}, "Everyone competes on one board each week. The top third (gold) move up a rank; anyone who earns no XP drops one."),
        h("table", { class: "board" },
          h("thead", {}, h("tr", {}, h("th", {}, "#"), h("th", {}, "Comrade"), h("th", { class: "wide-only" }, "Rank"), h("th", { class: "wide-only" }, "Streak"), h("th", {}, "This week"))),
          h("tbody", {}, rows)),
        h("div", { class: "ranks" }, L.ranks.map((r, i) => h("span", { class: "rank-badge", title: r.en }, `${i + 1}. ${r.bz} · ${r.en}`))))));
}

// --- profile ---------------------------------------------------------------------------------

export async function profileView(username) {
  const p = await api.get(`/api/users/${encodeURIComponent(username)}`);
  const max = Math.max(10, ...p.history.map((d) => d.xp));
  const isMe = state.me && state.me.username === p.username;
  return h("section", { class: "poster" },
    h("div", { class: "poster-head" },
      h("h2", {}, p.display_name), h("span", { class: "rank-badge" }, `${p.rank_name.bz} · ${p.rank_name.en}`),
      h("span", { class: "spacer" }), isMe ? h("a", { class: "btn btn-small", href: "#/settings" }, "Settings") : null),
    h("div", { class: "poster-body" },
      h("div", { class: "stats" },
        h("div", { class: "stat" }, h("span", { class: "n" }, p.streak), h("span", { class: "l" }, "day streak")),
        h("div", { class: "stat" }, h("span", { class: "n" }, p.streak_best), h("span", { class: "l" }, "best streak")),
        h("div", { class: "stat" }, h("span", { class: "n" }, p.xp_total), h("span", { class: "l" }, "total XP")),
        h("div", { class: "stat" }, h("span", { class: "n" }, `${p.lessons_done}/${p.lessons_total}`), h("span", { class: "l" }, "lessons")),
        h("div", { class: "stat" }, h("span", { class: "n" }, p.words_known), h("span", { class: "l" }, "words learned"))),
      h("h3", {}, "Last two weeks"),
      h("div", { class: "history" }, p.history.map((d, i) => h("div", {
        class: i === p.history.length - 1 ? "today" : "", title: `${d.day}: ${d.xp} XP`,
        style: { height: `${Math.round((d.xp / max) * 100)}%` } }))),
      h("div", { class: "history-labels" }, h("span", {}, p.history[0].day), h("span", {}, "today")),
      p.units_done.length ? [h("h3", {}, "Units completed"), h("div", { class: "row" }, p.units_done.map((u) => h("span", { class: "tag tag-gold" }, u)))] : null,
      h("p", { class: "muted" }, `Joined ${p.joined}`)));
}

// --- settings ------------------------------------------------------------------------------------

export function settingsView() {
  const me = state.me;
  const msg = h("div", { class: "error" });
  const name = h("input", { type: "text", value: me.display_name, maxlength: 40 });
  const goal = h("select", {}, [10, 20, 30, 50].map((g) =>
    h("option", { value: g, selected: g === me.daily_goal }, `${g} XP a day${{ 10: " · casual", 20: " · regular", 30: " · serious", 50: " · Stakhanovite" }[g]}`)));
  const oldPw = h("input", { type: "password", autocomplete: "current-password" });
  const newPw = h("input", { type: "password", autocomplete: "new-password" });
  async function save(data) {
    msg.style.color = "";
    try {
      setMe(await api.post("/api/me", data));
      msg.style.color = "var(--ok)";
      msg.textContent = "Saved.";
    } catch (e) { msg.textContent = e.message; }
  }
  return h("section", { class: "poster", style: { maxWidth: "560px", margin: "0 auto" } },
    h("div", { class: "poster-head" }, h("h2", {}, "Settings")),
    h("div", { class: "poster-body" },
      me.must_change_pw ? h("p", { class: "error" }, "Your password was reset: please choose a new one.") : null,
      h("label", {}, "Display name"), name,
      h("label", {}, "Daily goal"), goal,
      h("p", {}, h("button", { class: "btn", onclick: () => save({ display_name: name.value, daily_goal: Number(goal.value) }) }, "Save")),
      h("h3", {}, "Change password"),
      me.must_change_pw ? null : [h("label", {}, "Current password"), oldPw],
      h("label", {}, "New password"), newPw,
      h("p", {}, h("button", { class: "btn", onclick: async () => {
        await save({ old_password: oldPw.value, new_password: newPw.value });
        oldPw.value = newPw.value = "";
        if (!state.me.must_change_pw && location.hash === "#/settings" && me.must_change_pw) location.hash = "#/";
      } }, "Change password")),
      msg,
      h("hr"),
      h("button", { class: "btn btn-red", onclick: async () => { await api.post("/api/logout"); setMe(null); location.hash = "#/"; location.reload(); } }, "Sign out")));
}

// --- admin -------------------------------------------------------------------------------------------

export async function adminView() {
  const A = await api.get("/api/admin");
  const inviteEl = h("span", { class: "invite" }, A.invite_code);
  const out = h("div", { class: "error" });
  async function act(user, action, confirmText) {
    if (confirmText && !confirm(confirmText)) return;
    try {
      const r = await api.post(`/api/admin/users/${user.id}`, { action });
      if (r.password) alert(`New password for ${user.username}: ${r.password}\nThey will be asked to change it.`);
      location.reload();
    } catch (e) { out.textContent = e.message; }
  }
  const lintList = (items) => h("ul", { class: "lint" }, items.map((i) => h("li", {}, `${i.where}: ${i.message}`)));
  return h("div", {},
    h("section", { class: "poster" },
      h("div", { class: "poster-head" }, h("h2", {}, "Invite code")),
      h("div", { class: "poster-body" },
        h("p", {}, "Give this code to friends so they can join."),
        h("div", { class: "row" }, inviteEl,
          h("button", { class: "btn btn-small", onclick: async () => {
            if (!confirm("Make a new code? The old one stops working.")) return;
            inviteEl.textContent = (await api.post("/api/admin/invite")).invite_code;
          } }, "New code")))),
    h("section", { class: "poster" },
      h("div", { class: "poster-head" }, h("h2", {}, `Comrades (${A.users.length})`)),
      h("div", { class: "poster-body" }, out,
        h("table", { class: "admin-table" },
          h("thead", {}, h("tr", {}, ["User", "Joined", "Last active", "XP", "Flags", ""].map((t) => h("th", {}, t)))),
          h("tbody", {}, A.users.map((u) => h("tr", {},
            h("td", {}, h("a", { href: `#/u/${encodeURIComponent(u.username)}` }, u.display_name), h("div", { class: "muted" }, u.username)),
            h("td", { dataset: { label: "Joined" } }, u.created_at.slice(0, 10)),
            h("td", { dataset: { label: "Last active" } }, u.last_active_day || "–"),
            h("td", { dataset: { label: "XP" } }, u.xp_total),
            h("td", {}, u.is_admin ? h("span", { class: "tag tag-red" }, "admin") : null, " ", u.unlock_all ? h("span", { class: "tag" }, "all unlocked") : null),
            h("td", {}, h("div", { class: "row" },
              h("button", { class: "btn btn-small", onclick: () => act(u, "toggle_unlock") }, u.unlock_all ? "Relock" : "Unlock all"),
              h("button", { class: "btn btn-small", onclick: () => act(u, "reset_password", `Reset ${u.username}'s password?`) }, "Reset password"),
              u.username === state.me.username ? null : [
                h("button", { class: "btn btn-small", onclick: () => act(u, "toggle_admin", `Change admin rights for ${u.username}?`) }, u.is_admin ? "Remove admin" : "Make admin"),
                h("button", { class: "btn btn-small btn-red", onclick: () => act(u, "delete", `Delete ${u.username} and all their progress? This cannot be undone.`) }, "Delete")])))))))),
    h("section", { class: "poster" },
      h("div", { class: "poster-head" }, h("h2", {}, "Content")),
      h("div", { class: "poster-body" },
        h("p", {}, `Lexicon V${A.lexicon_version} · ${A.units} units · ${A.lessons} lessons · revision ${A.revision}`),
        A.content_error ? h("p", { class: "error" }, `Content failed to reload (still serving the last good version): ${A.content_error}`) : null,
        h("p", {}, `${A.lint.errors.length} errors, ${A.lint.warnings.length} warnings from the content check.`),
        A.lint.errors.length ? lintList(A.lint.errors) : null,
        A.lint.warnings.length ? lintList(A.lint.warnings) : null)));
}
