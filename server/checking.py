"""Answer checking.

Rules:
- case, punctuation and extra spaces never matter;
- English: articles (a/an/the) are ignored, contractions are expanded, and
  templates like "[He|She] works." accept every alternative;
- Baszku: a leading subject pronoun may be dropped or added when it agrees
  with the verb ("La hi" = "Hi"), and a missing article hyphen is accepted
  with a note;
- a small typo is accepted with a note, except that in Baszku a typo that
  produces another real word (e.g. a different verb ending) is wrong.
"""

from __future__ import annotations

import itertools
import re
import unicodedata
from dataclasses import dataclass

from server.baszku import NOMINATIVE_PERSON, PRONOUNS, Analyzer

CONTRACTIONS = {
    "don't": "do not", "doesn't": "does not", "didn't": "did not",
    "isn't": "is not", "aren't": "are not", "wasn't": "was not",
    "weren't": "were not", "won't": "will not", "can't": "cannot",
    "i'm": "i am", "you're": "you are", "we're": "we are",
    "they're": "they are", "he's": "he is", "she's": "she is",
    "it's": "it is", "that's": "that is", "what's": "what is",
    "i'll": "i will", "you'll": "you will", "we'll": "we will",
    "they'll": "they will", "he'll": "he will", "she'll": "she will",
    "i've": "i have", "you've": "you have", "we've": "we have",
    "they've": "they have", "y'all": "yall", "ya'll": "yall",
}
EN_ARTICLES = {"a", "an", "the"}
_ALT_RE = re.compile(r"\[([^\[\]]*)\]")


@dataclass
class Result:
    status: str          # correct | typo | wrong
    note: str = ""
    expected: str = ""   # the best answer to show

    @property
    def ok(self) -> bool:
        return self.status != "wrong"

    def as_dict(self):
        return {"status": self.status, "note": self.note, "expected": self.expected}


def expand(template: str, limit: int = 128) -> list[str]:
    """'[He|She] [works|labours].' -> all 4 combinations, first one first."""
    parts = _ALT_RE.split(template)
    literals, choices = parts[0::2], [p.split("|") for p in parts[1::2]]
    out = []
    for combo in itertools.islice(itertools.product(*choices), limit):
        s = literals[0]
        for choice, lit in zip(combo, literals[1:]):
            s += choice + lit
        out.append(re.sub(r"\s+", " ", s).strip())
    return out


def display(template: str) -> str:
    return expand(template, 1)[0]


def _basic(s: str) -> str:
    s = unicodedata.normalize("NFKC", s).lower()
    s = s.replace("’", "'").replace("‘", "'").replace("`", "'")
    return s


def normalize_en(s: str) -> str:
    s = _basic(s)
    words = []
    for w in re.findall(r"[a-z0-9']+", s):
        w = CONTRACTIONS.get(w, w).replace("'", "")
        words.extend(w.split())
    kept = [w for w in words if w not in EN_ARTICLES]
    return " ".join(kept or words)   # an answer that is only "a"/"the" keeps it


def normalize_bz(s: str, keep_hyphens: bool = True) -> str:
    s = _basic(s)
    s = re.sub(r"[^a-z\s-]", " ", s)
    if not keep_hyphens:
        s = s.replace("-", " ")
    s = re.sub(r"\s*-\s*", "-", s) if keep_hyphens else s
    return " ".join(s.split()).strip("-")


def levenshtein(a: str, b: str) -> int:
    """Edit distance where swapping two adjacent letters counts as one edit."""
    if a == b:
        return 0
    rows = [list(range(len(b) + 1))]
    for i in range(1, len(a) + 1):
        row = [i] + [0] * len(b)
        for j in range(1, len(b) + 1):
            cost = a[i - 1] != b[j - 1]
            row[j] = min(rows[-1][j] + 1, row[j - 1] + 1, rows[-1][j - 1] + cost)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                row[j] = min(row[j], rows[-2][j - 2] + 1)
        rows.append(row)
    return rows[-1][-1]


def typo_allowance(s: str) -> int:
    n = len(s.replace(" ", ""))
    return 0 if n < 4 else 1 if n < 12 else 2


def bz_variants(expected: str, analyzer: Analyzer | None) -> list[str]:
    """The expected sentence, plus pronoun-dropped/added forms."""
    base = normalize_bz(expected)
    out = [base]
    if analyzer is None:
        return out
    words = base.split()
    if len(words) >= 2 and words[0] in NOMINATIVE_PERSON:
        # Skip a negator between pronoun and verb: "la yu ni"
        verb = words[2] if words[1] == "yu" and len(words) > 2 else words[1]
        if NOMINATIVE_PERSON[words[0]] in analyzer.verb_person(verb):
            out.append(" ".join(words[1:]))
    elif words:
        verb = words[1] if words[0] == "yu" and len(words) > 1 else words[0]
        persons = analyzer.verb_person(verb)
        # Only one person fits (3sg/3pl share -u/-us only within a person).
        if len(persons) == 1:
            out.append(PRONOUNS["nominative"][persons.pop()] + " " + base)
    return out


def _check_bz_typo(answer: str, target: str, analyzer: Analyzer | None) -> bool:
    a, t = answer.split(), target.split()
    if len(a) != len(t):
        return False
    budget = typo_allowance(target)
    used = 0
    for wa, wt in zip(a, t):
        if wa == wt:
            continue
        if analyzer is not None and analyzer.known(wa):
            return False          # a real but different word or form
        d = levenshtein(wa, wt)
        if len(wt) < 4 or d > 1:
            return False
        used += d
    return 0 < used <= budget


def check_baszku(answer: str, accepted: list[str], analyzer: Analyzer | None = None) -> Result:
    shown = accepted[0]
    targets = []
    for acc in accepted:
        for v in bz_variants(acc, analyzer):
            if v not in targets:
                targets.append(v)
    ans = normalize_bz(answer)
    if not ans:
        return Result("wrong", expected=shown)
    if ans in targets:
        return Result("correct", expected=shown)
    loose = {normalize_bz(t, keep_hyphens=False): t for t in targets}
    if normalize_bz(ans, keep_hyphens=False) in loose:
        return Result("typo", "Articles attach with a hyphen, e.g. a-baj.", shown)
    for t in targets:
        if _check_bz_typo(ans, t, analyzer):
            return Result("typo", f"Watch the spelling: {t}", shown)
    return Result("wrong", expected=shown)


def check_english(answer: str, accepted_templates: list[str]) -> Result:
    shown = display(accepted_templates[0])
    targets = []
    for tpl in accepted_templates:
        for v in expand(tpl):
            n = normalize_en(v)
            if n not in targets:
                targets.append(n)
    ans = normalize_en(answer)
    if not ans:
        return Result("wrong", expected=shown)
    if ans in targets:
        return Result("correct", expected=shown)
    for t in targets:
        d = levenshtein(ans, t)
        if 0 < d <= typo_allowance(t):
            return Result("typo", f"Watch the spelling: {display(accepted_templates[0])}", shown)
    return Result("wrong", expected=shown)


def check(answer: str, accepted: list[str], lang: str, analyzer: Analyzer | None = None) -> Result:
    if lang == "bz":
        return check_baszku(answer, accepted, analyzer)
    return check_english(answer, accepted)


def gloss_answers(entry: dict) -> list[str]:
    """English answers accepted for a lexicon entry: each gloss, without
    parentheticals, and with 'to ' allowed in front of verbs."""
    out = []
    for g in entry["en"]:
        plain = re.sub(r"\s*\([^)]*\)", "", g).strip()
        for v in (g, plain):
            if v and v not in out:
                out.append(v)
        if "verb" in entry.get("pos", []) and plain:
            out.append("to " + plain)
    return out
