// The lesson player: shows exercises one at a time, sends each answer to
// the server for grading, re-queues mistakes until they are answered
// correctly, then finishes the session.

import { api } from "./api.js";
import { h, mount, shuffle, playAudio } from "./util.js";

const PRAISE = ["Yajid!", "Yajid!", "Taj!", "Ihi!"];   // good · alright · "for victory"

export function runSession(view, session, { onExit, onFinished }) {
  const exercises = session.exercises;
  const queue = exercises.map((_, i) => i);
  const solved = new Set();
  let current = null;       // { index, getAnswer, ready, checked }
  let busy = false;

  const bar = h("div", { style: { width: "0%" } });
  const panel = h("section", { class: "panel exercise" });
  const top = h("div", { class: "player-top" },
    h("button", { class: "close-btn", title: "Quit lesson", onclick: quit }, "✕"),
    h("div", { class: "xpbar" }, bar));
  mount(view, h("div", { class: "player" }, top, panel));

  function quit() {
    if (solved.size === 0 || confirm("Quit this lesson? Progress in it will be lost.")) {
      cleanup();
      onExit();
    }
  }

  function onKey(e) {
    if (!panel.isConnected) return document.removeEventListener("keydown", onKey);   // left with the Back button
    if (!current || e.target.closest("textarea")) return;
    if (e.key === "Enter") {
      e.preventDefault();
      if (current.checked || current.type === "intro") next();
      else if (current.ready()) check();
    } else if (/^[1-9]$/.test(e.key) && current.pick && !e.target.matches("input")) {
      current.pick(Number(e.key) - 1);
    }
  }
  document.addEventListener("keydown", onKey);
  document.body.classList.add("in-lesson");   // hides the header and banner
  function cleanup() {
    document.removeEventListener("keydown", onKey);
    document.body.classList.remove("in-lesson");
  }

  function progress() {
    bar.style.width = `${Math.round((solved.size / exercises.length) * 100)}%`;
  }

  // --- building blocks ----------------------------------------------------

  function promptEl(ex) {
    const wrap = h("div", { class: `prompt ${ex.prompt_lang === "bz" ? "bz" : ""}` });
    if (ex.audio) {
      wrap.append(h("button", { class: "speak", title: "Listen", onclick: () => playAudio(ex.audio) }, "🔊"));
    }
    if (ex.segments) {
      const line = h("span");
      for (const seg of ex.segments) {
        if (seg.g) {
          const word = h("span", { class: "hint-word", tabindex: 0 }, seg.t, h("span", { class: "hint" }, seg.g));
          word.addEventListener("click", () => word.classList.toggle("show"));
          line.append(word);
        } else line.append(seg.t);
      }
      wrap.append(line);
    } else if (ex.prompt) {
      wrap.append(h("span", {}, ex.prompt));
    }
    return wrap;
  }

  function footer(label = "Check") {
    const btn = h("button", { class: "btn btn-green", disabled: true }, label);
    btn.onclick = () => (current.checked ? next() : check());   // a property, so renderers can replace it
    const fb = h("div", { class: "feedback" }, h("div", { class: "detail" }), btn);
    return { fb, btn };
  }

  // --- exercise renderers -----------------------------------------------------

  function renderIntro(ex) {
    const w = ex.word;
    const { fb, btn } = footer("Continue");
    btn.disabled = false;
    btn.onclick = () => next();
    if (w.audio) setTimeout(() => playAudio(w.audio), 200);
    mount(panel,
      h("h2", { class: "ex-instruction" }, ex.instruction),
      h("div", { class: "intro-card" },
        h("div", { class: "tag tag-red" }, w.pos),
        h("div", { class: "word" }, w.bz),
        h("div", { class: "ipa" }, `/${w.ipa}/`,
          w.audio ? h("button", { class: "speak", style: { marginLeft: ".6rem" }, onclick: () => playAudio(w.audio) }, "🔊") : null),
        h("div", { class: "meaning" }, w.en),
        w.info ? h("div", { class: "muted" }, w.info) : null),
      fb);
    return { ready: () => true, getAnswer: () => null };
  }

  function renderChoice(ex) {
    const { fb, btn } = footer();
    let picked = null;
    const buttons = ex.options.map((opt, i) =>
      h("button", { class: "btn", onclick: () => pick(i) }, h("span", { class: "key" }, i + 1), opt));
    function pick(i) {
      if (current.checked || i >= buttons.length) return;
      picked = i;
      buttons.forEach((b, j) => b.classList.toggle("selected", j === i));
      btn.disabled = false;
    }
    let promptNode;
    if (ex.type === "fill") {
      const [before, after] = ex.prompt.split("___");
      promptNode = h("div", { class: "prompt bz" }, before, h("span", { class: "tag" }, "  ?  "), after);
    } else {
      promptNode = promptEl(ex);
    }
    mount(panel,
      h("h2", { class: "ex-instruction" }, ex.instruction),
      promptNode,
      ex.translation ? h("div", { class: "translation" }, `“${ex.translation}”`) : null,
      h("div", { class: "options" }, buttons),
      fb);
    return {
      ready: () => picked !== null, getAnswer: () => picked, pick,
      lock: (result) => buttons.forEach((b, j) => {
        b.disabled = true;
        const text = ex.options[j];
        if (result && text === result.expected) b.classList.add("right");
        else if (j === picked && result && result.status === "wrong") b.classList.add("wrong");
      }),
    };
  }

  function renderType(ex) {
    const { fb, btn } = footer();
    const input = h("input", {
      type: "text", autocomplete: "off", autocapitalize: "off", spellcheck: "false",
      placeholder: ex.answer_lang === "bz" ? "Type in Baszku" : "Type in English",
      oninput: () => (btn.disabled = !input.value.trim()),
    });
    const parts = [h("h2", { class: "ex-instruction" }, ex.instruction)];
    if (ex.listen) {
      parts.push(h("div", { class: "prompt" },
        h("button", { class: "speak", style: { width: "80px", height: "80px", fontSize: "2.2rem" }, onclick: () => playAudio(ex.audio) }, "🔊")));
      setTimeout(() => playAudio(ex.audio), 250);
    } else {
      parts.push(promptEl(ex));
    }
    if (ex.type === "drill" && ex.detail) parts.push(h("div", { class: "drill-detail" }, ex.detail));
    mount(panel, parts, input, fb);
    setTimeout(() => input.focus(), 30);
    return { ready: () => !!input.value.trim(), getAnswer: () => input.value, lock: () => (input.disabled = true) };
  }

  function renderBuild(ex) {
    const { fb, btn } = footer();
    const line = h("div", { class: "answer-line" });
    const bank = h("div", { class: "bank" });
    const chosen = [];
    ex.tiles.forEach((text, i) => {
      const tile = h("button", { class: "tile" }, text);
      tile.onclick = () => {
        if (current.checked) return;
        tile.classList.add("used");
        const placed = h("button", { class: "tile" }, text);
        placed.onclick = () => {
          if (current.checked) return;
          placed.remove();
          chosen.splice(chosen.findIndex((c) => c.i === i), 1);
          tile.classList.remove("used");
          btn.disabled = chosen.length === 0;
        };
        chosen.push({ i, text });
        line.append(placed);
        btn.disabled = false;
      };
      bank.append(tile);
    });
    mount(panel, h("h2", { class: "ex-instruction" }, ex.instruction), promptEl(ex), line, bank, fb);
    const lineOrder = () => [...line.children].map((c) => c.textContent);
    return { ready: () => line.children.length > 0, getAnswer: () => lineOrder().join(" ") };
  }

  function renderMatch(ex) {
    const { fb, btn } = footer("Continue");
    let mistakes = 0, left = null, right = null, matched = 0;
    const lefts = shuffle(ex.pairs.map((p, i) => ({ i, text: p[0] })));
    const rights = shuffle(ex.pairs.map((p, i) => ({ i, text: p[1] })));
    const grid = h("div", { class: "match-grid" });
    const lb = lefts.map((x) => h("button", { class: "btn", onclick: () => sel("l", x, lb[lefts.indexOf(x)]) }, x.text));
    const rb = rights.map((x) => h("button", { class: "btn", onclick: () => sel("r", x, rb[rights.indexOf(x)]) }, x.text));
    for (let k = 0; k < ex.pairs.length; k++) grid.append(lb[k], rb[k]);
    function sel(side, item, el) {
      if (side === "l") { lb.forEach((b) => b.classList.remove("sel")); left = { item, el }; }
      else { rb.forEach((b) => b.classList.remove("sel")); right = { item, el }; }
      el.classList.add("sel");
      if (left && right) {
        const [l, r] = [left, right];
        left = right = null;
        if (l.item.i === r.item.i) {
          l.el.classList.add("matched"); r.el.classList.add("matched");
          if (++matched === ex.pairs.length) check();
        } else {
          mistakes++;
          for (const x of [l.el, r.el]) {
            x.classList.add("shake");
            setTimeout(() => x.classList.remove("shake", "sel"), 350);
          }
        }
      }
    }
    mount(panel, h("h2", { class: "ex-instruction" }, ex.instruction), grid, fb);
    btn.disabled = true;
    return { ready: () => matched === ex.pairs.length, getAnswer: () => ({ mistakes }) };
  }

  // --- flow -----------------------------------------------------------------------

  function show() {
    progress();
    if (queue.length === 0) return finish();
    const index = queue[0];
    const ex = exercises[index];
    const render = { intro: renderIntro, choice: renderChoice, fill: renderChoice, type: renderType,
      drill: renderType, build: renderBuild, match: renderMatch }[ex.type];
    current = { index, type: ex.type, checked: false, ...render(ex) };
  }

  async function check() {
    if (busy || !current || current.checked) return;
    busy = true;
    const ex = exercises[current.index];
    let result;
    try {
      result = await api.post(`/api/sessions/${session.session}/answer`, { index: current.index, answer: current.getAnswer() });
    } catch (e) {
      busy = false;
      alert(e.message);
      return;
    }
    busy = false;
    current.checked = true;
    if (current.lock) current.lock(result);
    const fb = panel.querySelector(".feedback");
    const detail = fb.querySelector(".detail");
    const btn = fb.querySelector("button");
    const ok = result.status !== "wrong";
    fb.classList.add(ok ? "ok" : "bad");
    btn.textContent = "Continue";
    btn.disabled = false;
    btn.className = ok ? "btn btn-green" : "btn btn-red";
    const verdict = ok ? (result.status === "typo" ? "Almost!" : PRAISE[Math.floor(Math.random() * PRAISE.length)]) : "Not quite";
    mount(detail,
      h("div", { class: "verdict" }, verdict),
      result.note ? h("div", {}, result.note) : null,
      !ok && result.expected ? h("div", {}, "Correct answer: ", h("b", {}, result.expected)) : null,
      ex.explain && ex.explain !== result.note && (!ok || ex.type === "choice") ? h("div", { class: "muted" }, ex.explain) : null);
    const q = queue.shift();
    if (ok) solved.add(q); else queue.push(q);
    progress();
    btn.focus();
  }

  async function next() {
    if (busy) return;
    if (current && current.type === "intro" && !current.checked) {
      busy = true;
      try { await api.post(`/api/sessions/${session.session}/answer`, { index: current.index, answer: null }); }
      catch (e) { busy = false; alert(e.message); return; }
      busy = false;
      solved.add(queue.shift());
    }
    show();
  }

  async function finish() {
    current = null;
    cleanup();
    try {
      const result = await api.post(`/api/sessions/${session.session}/finish`);
      onFinished(result);
    } catch (e) {
      mount(panel, h("p", { class: "error" }, e.message), h("button", { class: "btn", onclick: onExit }, "Back"));
    }
  }

  show();
}
