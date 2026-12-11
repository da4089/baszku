"""Morphology tests, built from the examples on the wiki grammar page."""

import pytest

from server import baszku as b


@pytest.mark.parametrize("inf,person,tense,expected", [
    ("hin", "1sg", "present", "hi"),          # "I eat"
    ("hin", "1pl", "present", "hisa"),        # "we eat"
    ("iyacan", "3pl", "present", "iyacus"),   # "they (pl.) run"
    ("iyacan", "3pl", "future", "kiyacus"),   # "they (pl.) will run"
    ("iyacan", "3sg", "past", "miyacu"),      # "A-Kaqetebe tara miyacu"
    ("qanin", "1sg", "present", "qani"),      # "Yu qani"
    ("suzin", "1sg", "present", "suzi"),      # "Suzi Baszku"
    ("kreqan", "2sg", "present", "kreqaz"),   # "He kreqaz?"
    ("nin", "1pl", "present", "nisa"),        # "Nisa a-hadi gaqi..."
    ("hin", "1sg", "future", "kahi"),         # ka- before a consonant
    ("hin", "1sg", "past", "mahi"),
    ("akan", "3pl", "present", "akus"),       # "bear" = they hibernate
    ("laszan", "2pl", "present", "laszasz"),
])
def test_conjugate(inf, person, tense, expected):
    assert b.conjugate(inf, person, tense) == expected


def test_irregular_verb_override():
    irr = {"verbs": {"vanar": {"present": {"3sg": "vanaru"}}}}
    assert b.conjugate("vanar", "3sg", "present", irr) == "vanaru"
    assert b.conjugate("vanar", "3sg", "past", irr) == "mavanaru"
    assert b.conjugate("vanar", "1sg", "present", irr) is None
    assert b.conjugate("sadu", "1sg") is None


@pytest.mark.parametrize("noun,plural", [
    ("zeqeb", "zeqebaku"), ("abus", "abusku"), ("hadul", "hadulku"),
    ("udasz", "udaszku"), ("dafa", "dafaku"), ("geyab", "geyabaku"),
    ("qeg", "qegaku"), ("fek", "feku"),
])
def test_pluralize(noun, plural):
    assert b.pluralize(noun) == plural


@pytest.mark.parametrize("adj,degree,expected", [
    ("yuna", "more", "yunate"),
    ("hada", "most", "hadatebe"),
    ("dafa", "less", "dafaqel"),
    ("basztya", "least", "basztyaqela"),
    ("akurt", "more", "akurtete"),    # assumed consonant form
    ("akurt", "less", "akurtaqel"),
])
def test_comparative(adj, degree, expected):
    assert b.comparative(adj, degree) == expected


def test_greatest_of_all():
    assert b.comparative("czuyi", "greatest") == "haczuyitebe"
    assert b.comparative("akurt", "greatest") == "halakurtetebe"


def test_derivations():
    assert b.derive("hajat", "ya") == "hajatya"
    assert b.derive("askan", "ji") == "askanji"
    assert b.derive("sagun", "gal") == "sagungal"
    assert b.derive("x", "ya", {"adjectives": {"x": "xiya"}}) == "xiya"


@pytest.mark.parametrize("n,words", [
    (1, "yega"), (10, "dej"), (20, "dekej"), (98, "najakej-uczi"),
    (100, "sel"), (200, "dek-sel"), (298, "dek-sel ul najakej-uczi"),
    (1000, "arij"),
])
def test_numbers(n, words):
    assert b.number_to_baszku(n) == words


@pytest.mark.parametrize("token,value", [
    ("dek-sel", 200), ("najakej-uczi", 98), ("sel", 100), ("hasz", None),
])
def test_numeral_value(token, value):
    assert b.numeral_value(token) == value


def test_ipa():
    assert b.to_ipa("czusani") == "t̠ʃusani"
    assert b.to_ipa("qabus") == "kʷabus"
    assert b.to_ipa("jayuga") == "ʒajuga"


def test_tokenize_keeps_article_hyphen():
    assert b.tokenize("Nisa a-hadi gaqi si A-Zilasaya.") == ["Nisa", "a-hadi", "gaqi", "si", "A-Zilasaya"]


LEX = [
    {"id": "hin.v", "bz": "hin", "en": ["eat", "consume"], "pos": ["verb"]},
    {"id": "la.pron", "bz": "la", "en": ["I"], "pos": ["pronoun"]},
    {"id": "baj.n", "bz": "baj", "en": ["bread"], "pos": ["noun"]},
    {"id": "yuna.adj", "bz": "yuna", "en": ["mighty"], "pos": ["adjective"]},
    {"id": "hajat.n", "bz": "hajat", "en": ["nation"], "pos": ["noun"]},
    {"id": "ahu_taj.phr", "bz": "ahu taj", "en": ["what's up?"], "pos": ["phrase"]},
]


@pytest.fixture
def analyzer():
    return b.Analyzer(LEX)


def test_analyze_forms(analyzer):
    assert analyzer.analyze("hisa")[0].features == {"person": "1pl", "tense": "present"}
    assert analyzer.analyze("kahi")[0].features["tense"] == "future"
    assert analyzer.analyze("bajku")[0].kind == "plural"
    a = analyzer.analyze("a-baj")[0]
    assert a.lemma_id == "baj.n" and a.features["article"] == "a"
    assert analyzer.analyze("yunate")[0].kind == "comparative"
    assert analyzer.analyze("hajatya")[0].kind == "derived"
    assert analyzer.analyze("lade")[0].features["case"] == "accusative"
    assert analyzer.analyze("dek-sel")[0].features["value"] == 200
    assert analyzer.analyze("zzz") == []


def test_lemma_ids(analyzer):
    assert analyzer.lemma_ids("La hi a-baj.") == ["la.pron", "hin.v", "baj.n"]


def test_gloss_segments(analyzer):
    segs = analyzer.gloss_segments("Hi a-baj!")
    assert [s["t"] for s in segs] == ["Hi", " ", "a-baj", "!"]
    assert "eat" in segs[0]["g"] and segs[1]["g"] is None
    phrase = analyzer.gloss_segments("Ahu taj?")
    assert "what's up" in phrase[0]["g"]
