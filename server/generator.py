"""Turns a lesson's authored content into a session of exercises.

A lesson in content/units/*.json looks like:

  {"id": "u03l2", "title": "...",
   "words": ["hin.v", "baj.n"],                    # new words, by lexicon id
   "sentences": [{"bz": "La hi a-baj.", "en": "I eat the bread.",
                  "bz_alt": [...], "en_alt": [...]}],   # en may use [a|b]
   "drills": [{"type": "conjugate", "verbs": ["hin.v"], "tenses": ["present"]},
              {"type": "plural", "words": ["baj.n"]},
              {"type": "number", "range": [1, 20]}],
   "exercises": [{"type": "choice", "prompt": "...", "options": [...], "answer": 0},
                 {"type": "fill", "bz": "Yu ___ Baszku.", "en": "...", "options": [...], "answer": 0},
                 {"type": "type", "prompt": "...", "lang": "bz", "accept": [...]}]}

Each generated exercise is a dict. Keys starting with "_" hold the answer
and stay on the server; public() strips them before sending to the browser.
"""

from __future__ import annotations

import random
import re

from server import baszku as b
from server.checking import Result, check, display, expand, gloss_answers

MAX_EXERCISES = 18   # per lesson, intro cards included
MIN_BODY = 7         # exercises after the intro cards, at least
MAX_SENTENCES = 6
PRACTICE_WORDS = 8


def public(ex: dict) -> dict:
    return {k: v for k, v in ex.items() if not k.startswith("_")}


def grade(ex: dict, answer, analyzer) -> Result:
    kind = ex["type"]
    if kind == "intro":
        return Result("correct")
    if kind in ("choice", "fill"):
        right = ex["options"][ex["_answer"]]
        try:
            ok = int(answer) == ex["_answer"]
        except (TypeError, ValueError):
            ok = False
        return Result("correct" if ok else "wrong", ex.get("explain", ""), right)
    if kind == "match":
        mistakes = (answer or {}).get("mistakes", 0) if isinstance(answer, dict) else 0
        return Result("correct" if not mistakes else "typo",
                      "" if not mistakes else f"{mistakes} mismatched pair(s)")
    return check(str(answer or ""), ex["_accept"], ex["answer_lang"], analyzer)


def short_en(entry: dict) -> str:
    return ", ".join(entry["en"][:3])


def word_card(entry: dict, content) -> dict:
    return {"id": entry["id"], "bz": entry["bz"], "en": entry["en_text"] if "en_text" in entry
            else ", ".join(entry["en"]), "pos": entry["pos"][0], "info": entry.get("info", ""),
            "ipa": b.to_ipa(entry["bz"]), "audio": content.audio_url(entry["bz"])}


def _clean_tokens(text: str) -> list[str]:
    return re.findall(r"[A-Za-z0-9']+(?:-[A-Za-z0-9']+)*", text)


class Builder:
    def __init__(self, content, rng: random.Random | None = None,
                 pool_ids: list[str] | None = None, taught_ids: list[str] | None = None):
        self.c = content
        self.rng = rng or random.Random()
        # Words learners have met in the course so far: preferred distractors.
        self.pool = [e for e in (content.word(i) for i in (pool_ids or [])) if e]
        # Words a sentence may give credit for (default: the pool).
        self.taught = {content.resolve(i) for i in taught_ids} if taught_ids is not None \
            else {e["id"] for e in self.pool}

    # --- helpers ---------------------------------------------------------

    def _usable(self, e: dict, target: dict) -> bool:
        flags = set(e.get("flags", []))
        return ("indecent" not in flags
                and ("proper" in flags) == ("proper" in target.get("flags", []))
                and e["bz"].lower() != target["bz"].lower()
                and e["en"][0].lower() != target["en"][0].lower()
                and e["pos"][0] == target["pos"][0])

    def distractors(self, target: dict, n: int = 3) -> list[dict]:
        chosen, seen = [], {target["bz"].lower(), target["en"][0].lower()}
        candidates = [e for e in self.pool if self._usable(e, target)]
        self.rng.shuffle(candidates)
        if len(candidates) < n:
            more = [e for e in self.c.entries if self._usable(e, target)]
            candidates += self.rng.sample(more, min(len(more), 4 * n))
        for e in candidates:
            if e["bz"].lower() in seen or e["en"][0].lower() in seen:
                continue
            seen.update({e["bz"].lower(), e["en"][0].lower()})
            chosen.append(e)
            if len(chosen) == n:
                break
        return chosen

    def _shuffled_options(self, right: str, wrong: list[str]) -> tuple[list[str], int]:
        options = [right] + [w for w in wrong if w != right]
        self.rng.shuffle(options)
        return options, options.index(right)

    # --- word exercises --------------------------------------------------

    def intro(self, e: dict) -> dict:
        return {"type": "intro", "instruction": "New word", "word": word_card(e, self.c),
                "words": [e["id"]]}

    def choice_to_en(self, e: dict) -> dict:
        options, ans = self._shuffled_options(short_en(e), [short_en(d) for d in self.distractors(e)])
        return {"type": "choice", "instruction": "What does this mean?",
                "prompt": e["bz"], "prompt_lang": "bz", "audio": self.c.audio_url(e["bz"]),
                "options": options, "options_lang": "en", "_answer": ans, "words": [e["id"]]}

    def choice_to_bz(self, e: dict) -> dict:
        options, ans = self._shuffled_options(e["bz"], [d["bz"] for d in self.distractors(e)])
        return {"type": "choice", "instruction": "Choose the Baszku word",
                "prompt": short_en(e), "prompt_lang": "en",
                "options": options, "options_lang": "bz", "_answer": ans, "words": [e["id"]]}

    def type_bz(self, e: dict) -> dict:
        return {"type": "type", "instruction": "Write this in Baszku",
                "prompt": short_en(e), "prompt_lang": "en", "answer_lang": "bz",
                "_accept": [e["bz"]], "words": [e["id"]]}

    def type_en(self, e: dict) -> dict:
        return {"type": "type", "instruction": "Write this in English",
                "prompt": e["bz"], "prompt_lang": "bz", "answer_lang": "en",
                "audio": self.c.audio_url(e["bz"]),
                "_accept": gloss_answers(e), "words": [e["id"]]}

    def match(self, entries: list[dict]) -> dict | None:
        """Up to 5 pairs, never with two identical tiles (he = "what" and
        he = "to" cannot be told apart). None if fewer than 4 are left."""
        chosen, seen_bz, seen_en = [], set(), set()
        for e in entries:
            bz, en = e["bz"].lower(), short_en(e).lower()
            if bz not in seen_bz and en not in seen_en:
                chosen.append(e)
                seen_bz.add(bz)
                seen_en.add(en)
        chosen = chosen[:5]
        if len(chosen) < 4:
            return None
        return {"type": "match", "instruction": "Match the pairs",
                "pairs": [[e["bz"], short_en(e)] for e in chosen],
                "words": [e["id"] for e in chosen]}

    # --- sentence exercises ----------------------------------------------

    def _sentence_words(self, s: dict) -> list[str]:
        return self.c.analyzer.lemma_ids(s["bz"], self.taught)

    def _bz_tile_distractors(self, s: dict, others: list[dict], n: int = 3) -> list[str]:
        tokens = [t.lower() for t in _clean_tokens(s["bz"])]
        cands = []
        for tok in tokens:   # other persons/tenses of the same verb: the best traps
            for a in self.c.analyzer.analyze(tok):
                if a.kind == "verb":
                    for p in b.PERSON_KEYS:
                        form = b.conjugate(a.lemma, p, a.features["tense"], self.c.irregulars)
                        if form and form not in tokens:
                            cands.append(form)
        self.rng.shuffle(cands)
        extra = [t.lower() for o in others for t in _clean_tokens(o["bz"])]
        self.rng.shuffle(extra)
        out = []
        for c in cands[:2] + extra:
            if c not in tokens and c not in out:
                out.append(c)
            if len(out) == n:
                break
        return out

    def _en_tile_distractors(self, words: list[str], others: list[dict], n: int = 3) -> list[str]:
        extra = [t.lower() for o in others for t in _clean_tokens(display(o["en"]))]
        self.rng.shuffle(extra)
        out = []
        for t in extra:
            if t not in words and t not in out:
                out.append(t)
            if len(out) == n:
                break
        return out

    def sentence(self, s: dict, kind: str, others: list[dict]) -> dict:
        bz_accept = [s["bz"]] + s.get("bz_alt", [])
        en_accept = [s["en"]] + s.get("en_alt", [])
        words = self._sentence_words(s)
        bz_prompt = {"prompt": s["bz"], "prompt_lang": "bz",
                     "segments": self.c.analyzer.gloss_segments(s["bz"]),
                     "audio": self.c.audio_url(s["bz"])}
        en_prompt = {"prompt": display(s["en"]), "prompt_lang": "en"}
        if kind == "build_en":
            tiles = [t.lower() for t in _clean_tokens(display(s["en"]))]
            tiles += self._en_tile_distractors(tiles, others)
            self.rng.shuffle(tiles)
            return {"type": "build", "instruction": "Translate this sentence", **bz_prompt,
                    "answer_lang": "en", "tiles": tiles, "_accept": en_accept, "words": words}
        if kind == "build_bz":
            tokens = _clean_tokens(s["bz"])
            tiles = [t if self._is_proper(t) else t.lower() for t in tokens]
            tiles += self._bz_tile_distractors(s, others)
            self.rng.shuffle(tiles)
            return {"type": "build", "instruction": "Translate this sentence", **en_prompt,
                    "answer_lang": "bz", "tiles": tiles, "_accept": bz_accept, "words": words}
        if kind == "type_en":
            return {"type": "type", "instruction": "Write this in English", **bz_prompt,
                    "answer_lang": "en", "_accept": en_accept, "words": words}
        if kind == "listen":
            return {"type": "type", "instruction": "Type what you hear", "prompt": "",
                    "prompt_lang": "bz", "audio": self.c.audio_url(s["bz"]), "listen": True,
                    "answer_lang": "bz", "_accept": bz_accept, "words": words}
        return {"type": "type", "instruction": "Write this in Baszku", **en_prompt,
                "answer_lang": "bz", "_accept": bz_accept, "words": words}

    def _is_proper(self, token: str) -> bool:
        return any(a.lemma_id and "proper" in self.c.words.get(a.lemma_id, {}).get("flags", [])
                   for a in self.c.analyzer.analyze(token))

    def sentence_kind(self, s: dict, first_time: bool) -> str:
        kinds = ["build_en", "build_bz", "build_en", "build_bz"] if first_time else \
                ["build_en", "build_bz", "type_en", "type_bz"]
        if self.c.audio_url(s["bz"]) and not first_time:
            kinds.append("listen")
        return self.rng.choice(kinds)

    # --- drills ----------------------------------------------------------

    def drill(self, spec: dict) -> list[dict]:
        kind, count = spec["type"], spec.get("count", 3)
        out = []
        if kind == "conjugate":
            verbs = [e for e in (self.c.word(v) for v in spec["verbs"]) if e]
            tenses = spec.get("tenses", ["present"])
            persons = spec.get("persons", b.PERSON_KEYS)
            combos = [(v, p, t) for v in verbs for p in persons for t in tenses]
            for v, p, t in self.rng.sample(combos, min(count, len(combos))):
                form = b.conjugate(v["bz"], p, t, self.c.irregulars)
                if not form:
                    continue
                out.append({"type": "drill", "instruction": "Conjugate the verb",
                            "prompt": v["bz"], "prompt_lang": "bz",
                            "detail": f"{v['en'][0]} · {b.PERSON_LABELS[p]} · {t}",
                            "answer_lang": "bz", "_accept": [form], "words": [v["id"]]})
        elif kind == "plural":
            nouns = [e for e in (self.c.word(w) for w in spec["words"]) if e]
            for n in self.rng.sample(nouns, min(count, len(nouns))):
                out.append({"type": "drill", "instruction": "Make it plural",
                            "prompt": n["bz"], "prompt_lang": "bz",
                            "detail": f"{n['en'][0]} → more than one",
                            "answer_lang": "bz",
                            "_accept": [b.pluralize(n["bz"], self.c.irregulars)],
                            "words": [n["id"]]})
        elif kind == "number":
            lo, hi = spec.get("range", [1, 10])
            for n in self.rng.sample(range(lo, hi + 1), min(count, hi - lo + 1)):
                out.append({"type": "drill", "instruction": "Write the number in Baszku",
                            "prompt": str(n), "prompt_lang": "en", "detail": "",
                            "answer_lang": "bz", "_accept": [b.number_to_baszku(n)],
                            "words": []})
        return out

    def custom(self, spec: dict) -> dict | None:
        kind = spec["type"]
        if kind in ("choice", "fill"):
            right = spec["options"][spec["answer"]]
            wrong = [o for i, o in enumerate(spec["options"]) if i != spec["answer"]]
            options, ans = self._shuffled_options(right, wrong)
            ex = {"type": kind, "options": options, "_answer": ans,
                  "explain": spec.get("explain", ""), "words": spec.get("words", [])}
            if kind == "fill":
                ex.update({"instruction": "Fill in the blank", "prompt": spec["bz"],
                           "prompt_lang": "bz", "translation": spec.get("en", ""),
                           "options_lang": "bz"})
            else:
                ex.update({"instruction": spec.get("instruction", "Choose the right answer"),
                           "prompt": spec["prompt"], "prompt_lang": spec.get("prompt_lang", "en"),
                           "options_lang": spec.get("options_lang", "bz")})
            return ex
        if kind == "type":
            return {"type": "type", "instruction": spec.get("instruction", "Answer"),
                    "prompt": spec["prompt"], "prompt_lang": spec.get("prompt_lang", "en"),
                    "answer_lang": spec.get("lang", "bz"), "_accept": spec["accept"],
                    "explain": spec.get("explain", ""), "words": spec.get("words", [])}
        return None

    # --- sessions --------------------------------------------------------

    def lesson(self, lesson: dict, known: set[str], first_time: bool) -> list[dict]:
        entries = [e for e in (self.c.word(w) for w in lesson.get("words", [])) if e]
        new = [e for e in entries if first_time or e["id"] not in known]
        head = []
        for e in new:
            head += [self.intro(e), self.choice_to_en(e)]
        rest = []
        match = self.match(self.rng.sample(entries, len(entries)))
        if match:
            rest.append(match)
        for e in entries:
            pick = self.rng.choice(["choice_to_bz", "type_bz", "type_en"] if not first_time
                                   else ["choice_to_bz", "choice_to_bz", "type_bz"])
            rest.append(getattr(self, pick)(e))
        sentences = list(lesson.get("sentences", []))
        chosen = self.rng.sample(sentences, min(MAX_SENTENCES, len(sentences)))
        sentence_ex = [self.sentence(s, self.sentence_kind(s, first_time),
                                     [o for o in sentences if o is not s]) for s in chosen]
        drills = [ex for spec in lesson.get("drills", []) for ex in self.drill(spec)]
        customs = [ex for ex in (self.custom(s) for s in lesson.get("exercises", [])) if ex]

        # Fit the body into what is left after the intro cards: sentences
        # first, then drills, then extra word practice.
        room = max(MIN_BODY, MAX_EXERCISES - len(head) - len(customs))
        n_sent = min(len(sentence_ex), max(3, (room + 1) // 2))
        n_drill = min(len(drills), max(1, room // 4)) if drills else 0
        self.rng.shuffle(rest)
        self.rng.shuffle(drills)
        body = sentence_ex[:n_sent] + drills[:n_drill]
        body += rest[:max(0, room - len(body))]
        self.rng.shuffle(body)
        return head + body + customs

    def practice(self, word_ids: list[str], sentences: list[dict]) -> list[dict]:
        entries = [e for e in (self.c.word(w) for w in word_ids[:PRACTICE_WORDS]) if e]
        out = []
        match = self.match(entries)
        if match:
            out.append(match)
        for e in entries:
            out.append(getattr(self, self.rng.choice(["choice_to_bz", "choice_to_en",
                                                      "type_bz", "type_en"]))(e))
        ids = {e["id"] for e in entries}
        relevant = [s for s in sentences if ids & set(self._sentence_words(s))]
        for s in self.rng.sample(relevant, min(5, len(relevant))):
            out.append(self.sentence(s, self.sentence_kind(s, False),
                                     [o for o in relevant if o is not s]))
        self.rng.shuffle(out)
        return out[:MAX_EXERCISES]


def course_pool(content, upto_lesson_id: str | None = None) -> list[str]:
    """Word ids taught in lessons up to and including the given lesson."""
    ids = []
    for lid in content.lesson_order:
        ids.extend(content.lessons[lid].get("words", []))
        if lid == upto_lesson_id:
            break
    return ids


__all__ = ["Builder", "public", "grade", "course_pool", "expand"]
