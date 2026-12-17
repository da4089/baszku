// App shell: routing, sign-in, and the header chips.

import { api } from "./api.js";
import { h, mount, icon } from "./util.js";
import * as views from "./views.js";

const view = document.getElementById("view");
const menuBtn = document.getElementById("menu-btn");
export const state = { me: null, status: null };

// --- header -------------------------------------------------------------

export function renderHeader() {
  const me = state.me;
  document.getElementById("nav").classList.toggle("hidden", !me);
  document.getElementById("chips").classList.toggle("hidden", !me);
  document.getElementById("nav-admin").classList.toggle("hidden", !(me && me.is_admin));
  menuBtn.classList.toggle("hidden", !me);
  document.body.classList.toggle("signed-in", !!me);
  if (!me) return;
  document.getElementById("nav-profile").href = `#/u/${encodeURIComponent(me.username)}`;
  const pct = Math.min(100, Math.round((me.xp_today / me.daily_goal) * 100));
  const streak = me.streak;
  mount(document.getElementById("chips"),
    h("a", { class: `chip ${streak.today ? "" : "cold"}`, href: `#/u/${encodeURIComponent(me.username)}`,
      title: streak.today ? "Shift streak: today is done" : streak.days ? "Earn XP today to keep your streak" : "Start a streak today" },
      icon("flame", "streak"), streak.days),
    h("a", { class: "chip", href: `#/u/${encodeURIComponent(me.username)}`, title: `Daily goal: ${me.xp_today}/${me.daily_goal} XP` },
      h("span", { class: "goal-ring", style: { "--p": pct } }), `${me.xp_today}/${me.daily_goal}`),
    h("a", { class: "chip chip-name", href: "#/settings", title: "Settings" }, me.display_name));
}

export function setMe(me) {
  state.me = me;
  renderHeader();
}

// The ☰ menu (narrow screens only; elsewhere the nav is always shown).
function setMenu(open) {
  document.getElementById("topbar").classList.toggle("menu-open", open);
  menuBtn.setAttribute("aria-expanded", String(open));
}
menuBtn.addEventListener("click", () => setMenu(menuBtn.getAttribute("aria-expanded") !== "true"));
document.addEventListener("click", (e) => {
  if (!menuBtn.contains(e.target)) setMenu(false);   // a menu link or anywhere else
});
document.addEventListener("keydown", (e) => { if (e.key === "Escape") setMenu(false); });

function setActiveNav(name) {
  document.querySelectorAll("#nav a").forEach((a) => a.classList.toggle("active", a.dataset.nav === name));
}

// --- auth ---------------------------------------------------------------------

function authView() {
  const firstUser = state.status && !state.status.has_users;
  let mode = firstUser ? "register" : "login";
  const err = h("div", { class: "error" });
  const form = h("form");
  const tabs = h("div", { class: "tabs" });

  function draw() {
    mount(tabs,
      h("button", { type: "button", class: `btn ${mode === "login" ? "active" : ""}`, onclick: () => { mode = "login"; draw(); } }, "Sign in"),
      h("button", { type: "button", class: `btn ${mode === "register" ? "active" : ""}`, onclick: () => { mode = "register"; draw(); } }, "Join"));
    const fields = [
      h("label", { for: "f-user" }, "Username"),
      h("input", { id: "f-user", name: "username", type: "text", autocomplete: "username", required: true }),
      h("label", { for: "f-pass" }, "Password"),
      h("input", { id: "f-pass", name: "password", type: "password", required: true,
        autocomplete: mode === "login" ? "current-password" : "new-password" }),
    ];
    if (mode === "register") {
      fields.push(h("label", { for: "f-name" }, "Display name"),
        h("input", { id: "f-name", name: "display_name", type: "text", placeholder: "optional" }));
      if (!firstUser) {
        fields.push(h("label", { for: "f-invite" }, "Invite code"),
          h("input", { id: "f-invite", name: "invite", type: "text", required: true, autocomplete: "off" }));
      }
    }
    mount(form, fields, err,
      h("button", { class: "btn btn-red btn-block", type: "submit" }, mode === "login" ? "Sign in" : "Join the course"),
      firstUser && mode === "register" ? h("p", { class: "muted" }, "You are the first one here: your account will be the admin.") : null);
  }
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const data = Object.fromEntries(new FormData(form));
    err.textContent = "";
    try {
      const me = await api.post(mode === "login" ? "/api/login" : "/api/register", data);
      state.status.has_users = true;
      setMe(me);
      location.hash = me.must_change_pw ? "#/settings" : "#/";
      route();
    } catch (ex) {
      err.textContent = ex.message;
    }
  });
  draw();
  return h("div", { class: "auth" },
    h("section", { class: "poster" },
      h("div", { class: "poster-head" }, h("img", { src: "/static/img/star.svg", alt: "" }),
        h("div", {}, h("h1", {}, "Tala, qilu!"), h("div", { class: "brand-sub" }, "HELLO, COMRADE!"))),
      h("div", { class: "poster-body" },
        h("p", {}, "Learn Baszku, the language of Zilatra, one shift at a time."),
        tabs, form)));
}

// --- routing ---------------------------------------------------------------------

const routes = [
  [/^#?\/?$/, "map", () => views.mapView()],
  [/^#\/lesson\/([\w-]+)$/, "map", (id) => views.lessonView(id)],
  [/^#\/practice$/, "map", () => views.lessonView(null)],
  [/^#\/grammar\/([\w-]+)$/, "map", (id) => views.grammarView(id)],
  [/^#\/dictionary$/, "dictionary", () => views.dictionaryView()],
  [/^#\/league$/, "league", () => views.leagueView()],
  [/^#\/u\/([^/]+)$/, "league", (u) => views.profileView(decodeURIComponent(u))],
  [/^#\/settings$/, "settings", () => views.settingsView()],
  [/^#\/admin$/, "admin", () => views.adminView()],
];

export async function route() {
  document.body.classList.remove("in-lesson");   // set by the lesson player
  if (!state.me) {
    setActiveNav("");
    mount(view, authView());
    return;
  }
  if (state.me.must_change_pw && location.hash !== "#/settings") {
    location.hash = "#/settings";
    return;
  }
  const hash = location.hash || "#/";
  for (const [re, nav, fn] of routes) {
    const m = hash.match(re);
    if (m) {
      setActiveNav(hash === document.getElementById("nav-profile").hash ? "profile" : nav);
      window.scrollTo(0, 0);
      try {
        const el = await fn(...m.slice(1));
        if (el) mount(view, el);
      } catch (e) {
        if (e.status !== 401) mount(view, h("section", { class: "panel" }, h("p", { class: "error" }, e.message)));
      }
      return;
    }
  }
  location.hash = "#/";
}

export function getView() { return view; }

window.addEventListener("hashchange", route);
window.addEventListener("baszku:unauthorized", () => {
  if (state.me) { setMe(null); route(); }
});

async function boot() {
  try {
    state.status = await api.get("/api/status");
    document.getElementById("lexicon-version").textContent = `V${state.status.lexicon_version}`;
    document.getElementById("revision").textContent = state.status.revision;
    document.getElementById("draft-banner").classList.toggle("hidden", !state.status.draft);
  } catch (e) {
    mount(view, h("section", { class: "panel" }, h("p", { class: "error" }, "The server is not responding.")));
    return;
  }
  try { setMe(await api.get("/api/me")); } catch { setMe(null); }
  route();
}

boot();
