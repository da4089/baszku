// Small DOM helpers. Text is always set with textContent, never innerHTML,
// so content from the server cannot inject markup.

export function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") el.className = v;
    else if (k === "style" && typeof v === "object") {
      for (const [prop, val] of Object.entries(v)) {
        if (prop.startsWith("--")) el.style.setProperty(prop, val);   // custom properties
        else el.style[prop] = val;
      }
    }
    else if (k.startsWith("on") && typeof v === "function") el.addEventListener(k.slice(2), v);
    else if (k === "dataset") Object.assign(el.dataset, v);
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children.flat(Infinity)) {
    if (c === null || c === undefined || c === false) continue;
    el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return el;
}

export function mount(el, ...children) {
  el.replaceChildren(...children.flat(Infinity).filter(Boolean));
  return el;
}

export function shuffle(list) {
  const a = list.slice();
  for (let i = a.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [a[i], a[j]] = [a[j], a[i]];
  }
  return a;
}

export const ROMAN = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X",
  "XI", "XII", "XIII", "XIV", "XV", "XVI", "XVII", "XVIII", "XIX", "XX"];

export function icon(name, alt = "") {
  return h("img", { src: `/static/img/${name}.svg`, alt, width: 18, height: 18 });
}

export function playAudio(url) {
  if (!url) return;
  new Audio(url).play().catch(() => {});
}

export function pips(strength, max = 6) {
  const el = h("span", { class: "pips", title: strength == null ? "not learned yet" : `strength ${strength}/${max}` });
  for (let i = 0; i < max; i++) el.append(h("i", { class: strength != null && i < strength ? "on" : "" }));
  return el;
}

export function timeLeft(iso) {
  const ms = new Date(iso) - new Date();
  if (ms <= 0) return "ending now";
  const d = Math.floor(ms / 86400000), hrs = Math.floor((ms % 86400000) / 3600000);
  return d ? `${d}d ${hrs}h left` : `${hrs}h ${Math.floor((ms % 3600000) / 60000)}m left`;
}
