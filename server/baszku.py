"""Baszku morphology, following the grammar on the Stoneworks MC wiki.

Everything here is pure functions plus the Analyzer, which indexes every
form the rules can derive from the lexicon so that sentences can be
checked (lint), glossed (tap-for-hint) and graded (pronoun agreement).

Rules marked ASSUMPTION are not stated by the wiki and were chosen from
its examples; change them here if the language authority decides otherwise.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

VOWELS = set("aeiu")
ALPHABET = set("abcdefghijklmnqrstuvyz")  # Baszku never uses o, p, w, x

PERSONS = [(1, "sg"), (2, "sg"), (3, "sg"), (1, "pl"), (2, "pl"), (3, "pl")]
PERSON_KEYS = ["1sg", "2sg", "3sg", "1pl", "2pl", "3pl"]
PERSON_LABELS = {
    "1sg": "I", "2sg": "you (sg.)", "3sg": "they (sg.)",
    "1pl": "we", "2pl": "y'all", "3pl": "they (pl.)",
}
TENSES = ["present", "past", "future"]

VERB_ENDINGS = {
    "an": {"1sg": "a", "2sg": "az", "3sg": "u", "1pl": "asa", "2pl": "asz", "3pl": "us"},
    "in": {"1sg": "i", "2sg": "iz", "3sg": "u", "1pl": "isa", "2pl": "isz", "3pl": "us"},
}
TENSE_PREFIX = {"future": ("k", "ka"), "past": ("m", "ma")}

ARTICLES = {
    "a": "the (sg.)",
    "u": "the (pl.)",
    "va": "a/an",
    "vu": "some",
}

PRONOUNS = {
    "nominative": {"1sg": "la", "2sg": "czu", "3sg": "hu",
                   "1pl": "laku", "2pl": "czuku", "3pl": "huku"},
    "accusative": {"1sg": "lade", "2sg": "czu", "3sg": "hude",
                   "1pl": "ladeku", "2pl": "czuku", "3pl": "hudeku"},
    "genitive": {"1sg": "laqe", "2sg": "czuqe", "3sg": "huqe",
                 "1pl": "laqeku", "2pl": "czuqeku", "3pl": "huqeku"},
}
PRONOUN_GLOSS = {
    "nominative": {"1sg": "I", "2sg": "you", "3sg": "they (sg.)",
                   "1pl": "we", "2pl": "y'all", "3pl": "they (pl.)"},
    "accusative": {"1sg": "me", "2sg": "you", "3sg": "them (sg.)",
                   "1pl": "us", "2pl": "y'all", "3pl": "them (pl.)"},
    "genitive": {"1sg": "my, mine", "2sg": "your, yours", "3sg": "their (sg.)",
                 "1pl": "our, ours", "2pl": "y'all's", "3pl": "their (pl.)"},
}
NOMINATIVE_PERSON = {v: k for k, v in PRONOUNS["nominative"].items()}

NUMERALS = {1: "yega", 2: "dek", 3: "ta", 4: "sta", 5: "basz", 6: "gaz",
            7: "ista", 8: "uczi", 9: "naja"}
TENS = {1: "dej", 2: "dekej", 3: "takej", 4: "stakej", 5: "baszkej",
        6: "gakej", 7: "istakej", 8: "uczikej", 9: "najakej"}
HUNDRED, THOUSAND, MILLION = "sel", "arij", "taqij"
NUMBER_WORDS = ({v: k for k, v in NUMERALS.items()}
                | {v: k * 10 for k, v in TENS.items()}
                | {HUNDRED: 100, THOUSAND: 1000, MILLION: 1_000_000})

COMPARATIVES = {
    # degree: (after a vowel, after a consonant)   ASSUMPTION: the wiki's
    # examples all end in vowels and take the short form.
    "more": ("te", "ete"),
    "most": ("tebe", "etebe"),
    "less": ("qel", "aqel"),
    "least": ("qela", "aqela"),
}
COMPARATIVE_GLOSS = {"more": "more", "most": "most", "less": "less",
                     "least": "least", "greatest": "most of all"}

DERIVATIONS = {
    # suffix: (applies to POS, resulting POS, label)
    "ya": ({"noun"}, "adjective", "adjective of"),
    "ji": ({"verb"}, "noun", "the act of"),
    "li": ({"noun"}, "noun", "little/young"),
    "gal": ({"noun"}, "noun", "-ism of"),
    "ni": ({"adjective"}, "noun", "the quality of being"),
}


def _starts_with_vowel(word: str) -> bool:
    return word[:1].lower() in VOWELS


def _ends_with_vowel(word: str) -> bool:
    return word[-1:].lower() in VOWELS


# --- Verbs ---------------------------------------------------------------

def verb_class(infinitive: str) -> str | None:
    inf = infinitive.lower()
    for ending in VERB_ENDINGS:
        if inf.endswith(ending) and len(inf) > len(ending):
            return ending
    return None


def add_tense_prefix(form: str, tense: str) -> str:
    """'k-'/'m-' before a vowel, 'ka-'/'ma-' before a consonant."""
    if tense == "present":
        return form
    short, long = TENSE_PREFIX[tense]
    return (short if _starts_with_vowel(form) else long) + form


def conjugate(infinitive: str, person: str, tense: str = "present",
              irregulars: dict | None = None) -> str | None:
    """Conjugate an infinitive, e.g. conjugate('hin', '1pl') == 'hisa'.

    `person` is one of PERSON_KEYS. Returns None for a verb that is neither
    regular nor listed in irregulars['verbs'].
    """
    inf = infinitive.lower()
    irregular = (irregulars or {}).get("verbs", {}).get(inf)
    if irregular:
        table = irregular.get(tense)
        if table and person in table:
            return table[person]
        present = irregular.get("present", {}).get(person)
        return add_tense_prefix(present, tense) if present else None
    cls = verb_class(inf)
    if cls is None:
        return None
    return add_tense_prefix(inf[: -len(cls)] + VERB_ENDINGS[cls][person], tense)


def negate(phrase: str) -> str:
    return "yu " + phrase


# --- Nouns, articles, adjectives ----------------------------------------

def pluralize(noun: str, irregulars: dict | None = None) -> str:
    """-aku after b/g, -u after k, -ku otherwise."""
    override = (irregulars or {}).get("plurals", {}).get(noun.lower())
    if override:
        return override
    last = noun[-1:].lower()
    if last in ("b", "g"):
        return noun + "aku"
    if last == "k":
        return noun + "u"
    return noun + "ku"


def with_article(word: str, article: str) -> str:
    if article not in ARTICLES:
        raise ValueError(f"unknown article {article!r}")
    return f"{article}-{word}"


def comparative(adjective: str, degree: str) -> str:
    """degree: more, most, less, least, or greatest (ha-/hal- + most)."""
    if degree == "greatest":
        most = comparative(adjective, "most")
        return ("ha" if not _starts_with_vowel(most) else "hal") + most
    after_vowel, after_consonant = COMPARATIVES[degree]
    return adjective + (after_vowel if _ends_with_vowel(adjective) else after_consonant)


def derive(word: str, suffix: str, irregulars: dict | None = None) -> str:
    if suffix == "ya":
        override = (irregulars or {}).get("adjectives", {}).get(word.lower())
        if override:
            return override
    return word + suffix


# --- Numbers -------------------------------------------------------------

def _below_thousand(n: int) -> str:
    """ASSUMPTION: 11-19 follow the tens-units pattern (dej-yega), and 100
    is plain 'sel'; the wiki only shows 'dek-sel ul najakej-uczi' (298)."""
    parts = []
    hundreds, rest = divmod(n, 100)
    if hundreds:
        parts.append(HUNDRED if hundreds == 1 else f"{NUMERALS[hundreds]}-{HUNDRED}")
    if rest:
        tens, units = divmod(rest, 10)
        if tens and units:
            word = f"{TENS[tens]}-{NUMERALS[units]}"
        else:
            word = TENS[tens] if tens else NUMERALS[units]
        parts.append(word)
    return " ul ".join(parts)


def number_to_baszku(n: int) -> str:
    if not 1 <= n < 1_000_000:
        raise ValueError("supported range is 1..999999")
    thousands, rest = divmod(n, 1000)
    parts = []
    if thousands:
        parts.append(THOUSAND if thousands == 1 else f"{_below_thousand(thousands)}-{THOUSAND}")
    if rest:
        parts.append(_below_thousand(rest))
    return " ul ".join(parts)


def numeral_value(token: str) -> int | None:
    """Value of a single hyphenated numeral token like 'najakej-uczi' or
    'dek-sel'; None if it is not one."""
    parts = token.lower().split("-")
    if not all(p in NUMBER_WORDS for p in parts):
        return None
    total, current = 0, 0
    for p in parts:
        v = NUMBER_WORDS[p]
        if v >= 100:
            current = max(current, 1) * v
            total, current = total + current, 0
        else:
            current += v
    return total + current


# --- Pronunciation -------------------------------------------------------

IPA = [("cz", "t̠ʃ"), ("sz", "ʃ"), ("c", "ts"), ("j", "ʒ"), ("y", "j"),
       ("q", "kʷ"), ("r", "ɾ")]


def to_ipa(text: str) -> str:
    out, i, s = [], 0, text.lower()
    while i < len(s):
        for graph, ipa in IPA:
            if s.startswith(graph, i):
                out.append(ipa)
                i += len(graph)
                break
        else:
            out.append(s[i] if s[i] != "-" else "")
            i += 1
    return "".join(out)


# --- Tokenising ----------------------------------------------------------

WORD_RE = re.compile(r"[A-Za-z]+(?:[-'][A-Za-z]+)*")


def tokenize(sentence: str) -> list[str]:
    """Words only; article hyphens stay attached ('a-hadi')."""
    return WORD_RE.findall(sentence)


def split_segments(sentence: str) -> list[tuple[str, bool]]:
    """The sentence as (text, is_word) pieces, punctuation preserved."""
    out, pos = [], 0
    for m in WORD_RE.finditer(sentence):
        if m.start() > pos:
            out.append((sentence[pos:m.start()], False))
        out.append((m.group(), True))
        pos = m.end()
    if pos < len(sentence):
        out.append((sentence[pos:], False))
    return out


# --- Analysis ------------------------------------------------------------

@dataclass
class Analysis:
    lemma_id: str | None      # lexicon id, or None for grammar words
    lemma: str                # dictionary form
    kind: str                 # word, verb, plural, comparative, derived, pronoun, number
    features: dict = field(default_factory=dict)
    gloss: str = ""

    def describe(self) -> str:
        f = self.features
        bits = []
        if "article" in f:
            bits.append(ARTICLES[f["article"]])
        if self.kind == "verb":
            bits.append(f"{PERSON_LABELS[f['person']]}, {f['tense']}")
        elif self.kind == "plural":
            bits.append("plural")
        elif self.kind == "comparative":
            bits.append(COMPARATIVE_GLOSS[f["degree"]])
        elif self.kind == "derived":
            bits.append(DERIVATIONS[f["suffix"]][2] + " " + self.lemma)
        elif self.kind == "pronoun":
            bits.append(f["case"])
        elif self.kind == "number":
            bits.append(str(f["value"]))
        suffix = f" ({'; '.join(bits)})" if bits else ""
        return f"{self.gloss}{suffix}"


def _short_gloss(entry: dict) -> str:
    return ", ".join(entry["en"][:2])


class Analyzer:
    """Index of every surface form derivable from the lexicon."""

    def __init__(self, entries: list[dict], irregulars: dict | None = None):
        self.irregulars = irregulars or {}
        self.index: dict[str, list[Analysis]] = {}
        self.phrases: dict[tuple[str, ...], dict] = {}
        self.by_id = {e["id"]: e for e in entries}
        self._build(entries)

    def _add(self, form: str, a: Analysis):
        bucket = self.index.setdefault(form.lower(), [])
        if not any(x.lemma_id == a.lemma_id and x.kind == a.kind
                   and x.features == a.features for x in bucket):
            bucket.append(a)

    def _build(self, entries: list[dict]):
        # Grammar words first so they are preferred in hints.
        lex_by_form: dict[str, list[dict]] = {}
        for e in entries:
            lex_by_form.setdefault(e["bz"].lower(), []).append(e)

        def lex_id(form, pos=None):
            for e in lex_by_form.get(form, []):
                if pos is None or pos in e["pos"]:
                    return e["id"]
            return None

        for case, table in PRONOUNS.items():
            for person, form in table.items():
                nom = PRONOUNS["nominative"][person]
                self._add(form, Analysis(lex_id(nom, "pronoun"), nom, "pronoun",
                                         {"case": case, "person": person},
                                         PRONOUN_GLOSS[case][person]))
            for person, form in PRONOUNS["nominative"].items():
                self._add(f"{form}-abus", Analysis(
                    lex_id(form, "pronoun"), form, "pronoun",
                    {"case": "reflexive", "person": person},
                    PRONOUN_GLOSS["accusative"][person] + "self"))

        for e in entries:
            bz = e["bz"].lower()
            if " " in bz:
                self.phrases[tuple(bz.split())] = e
                continue
            pos = set(e["pos"])
            gloss = _short_gloss(e)
            self._add(bz, Analysis(e["id"], e["bz"], "word", {}, gloss))
            if "verb" in pos:
                for tense in TENSES:
                    for person in PERSON_KEYS:
                        form = conjugate(bz, person, tense, self.irregulars)
                        if form:
                            self._add(form, Analysis(e["id"], e["bz"], "verb",
                                                     {"person": person, "tense": tense},
                                                     e["en"][0]))
            if "noun" in pos:
                self._add(pluralize(bz, self.irregulars),
                          Analysis(e["id"], e["bz"], "plural", {}, gloss))
            if "adjective" in pos:
                for degree in (*COMPARATIVES, "greatest"):
                    self._add(comparative(bz, degree),
                              Analysis(e["id"], e["bz"], "comparative",
                                       {"degree": degree}, e["en"][0]))
            for suffix, (applies, _result, _label) in DERIVATIONS.items():
                if pos & applies:
                    form = derive(bz, suffix, self.irregulars)
                    self._add(form, Analysis(e["id"], e["bz"], "derived",
                                             {"suffix": suffix}, e["en"][0]))
                    if suffix in ("ji", "li", "gal", "ni"):  # derived nouns pluralise
                        self._add(pluralize(form, self.irregulars),
                                  Analysis(e["id"], e["bz"], "derived",
                                           {"suffix": suffix, "plural": True}, e["en"][0]))

        # Headword analyses outrank derived look-alikes.
        rank = {"pronoun": 0, "word": 1, "verb": 2, "plural": 3, "comparative": 4,
                "derived": 5, "number": 6}
        for bucket in self.index.values():
            bucket.sort(key=lambda a: rank.get(a.kind, 9))

    def analyze(self, token: str) -> list[Analysis]:
        t = token.lower().strip("'")
        if t in self.index:
            return self.index[t]
        if "-" in t:
            head, rest = t.split("-", 1)
            if head in ARTICLES and rest:
                return [Analysis(a.lemma_id, a.lemma, a.kind,
                                 {**a.features, "article": head}, a.gloss)
                        for a in self.analyze(rest)]
            value = numeral_value(t)
            if value is not None:
                return [Analysis(None, t, "number", {"value": value}, str(value))]
            parts = [self.analyze(p) for p in t.split("-")]
            if all(parts):
                return [Analysis(None, t, "compound", {},
                                 " ".join(p[0].gloss for p in parts))]
        return []

    def known(self, token: str) -> bool:
        return bool(self.analyze(token))

    def lemma_ids(self, sentence: str, allowed: set[str] | None = None) -> list[str]:
        """Lexicon ids of the phrases and words in a sentence.

        Many forms are ambiguous (he = "what" or "to"), so `allowed` limits
        the result to those ids: a word counts as its first allowed meaning,
        or not at all."""
        def ok(i):
            return i is not None and (allowed is None or i in allowed)

        tokens, ids, i = tokenize(sentence), [], 0
        while i < len(tokens):
            found, step = None, 1
            for n in (4, 3, 2):
                key = tuple(t.lower() for t in tokens[i:i + n])
                if len(key) == n and key in self.phrases and ok(self.phrases[key]["id"]):
                    found, step = self.phrases[key]["id"], n
                    break
            else:
                found = next((a.lemma_id for a in self.analyze(tokens[i]) if ok(a.lemma_id)), None)
            if found and found not in ids:
                ids.append(found)
            i += step
        return ids

    def gloss_segments(self, sentence: str) -> list[dict]:
        """[{t: text, g: hint or None}] for tap-to-see-meaning hints.
        Multi-word lexicon phrases get one hint on their first word."""
        segs = split_segments(sentence)
        words = [i for i, (_, w) in enumerate(segs) if w]
        out = [{"t": text, "g": None} for text, _ in segs]
        i = 0
        while i < len(words):
            matched = False
            for n in (4, 3, 2):
                key = tuple(segs[j][0].lower() for j in words[i:i + n])
                if len(key) == n and key in self.phrases:
                    e = self.phrases[key]
                    out[words[i]]["g"] = f"{' '.join(key)}: {_short_gloss(e)}"
                    for j in words[i + 1:i + n]:
                        out[j]["g"] = "↖ (phrase)"
                    i += n
                    matched = True
                    break
            if matched:
                continue
            analyses = self.analyze(segs[words[i]][0])
            if analyses:
                out[words[i]]["g"] = " / ".join(a.describe() for a in analyses[:2])
            i += 1
        return out

    def verb_person(self, token: str) -> set[str]:
        return {a.features["person"] for a in self.analyze(token)
                if a.kind == "verb"}
