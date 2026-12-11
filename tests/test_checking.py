from server import baszku as b
from server.checking import check, check_baszku, check_english, expand, gloss_answers

LEX = [
    {"id": "hin.v", "bz": "hin", "en": ["eat"], "pos": ["verb"]},
    {"id": "laszan.v", "bz": "laszan", "en": ["work"], "pos": ["verb"]},
    {"id": "nin.v", "bz": "nin", "en": ["be"], "pos": ["verb"]},
    {"id": "la.pron", "bz": "la", "en": ["I"], "pos": ["pronoun"]},
    {"id": "baj.n", "bz": "baj", "en": ["bread"], "pos": ["noun"]},
    {"id": "yajid.adj", "bz": "yajid", "en": ["good"], "pos": ["adjective"]},
    {"id": "safadal.adj", "bz": "safadal", "en": ["bad"], "pos": ["adjective"]},
]
A = b.Analyzer(LEX)


def test_expand():
    assert expand("[He|She] works.") == ["He works.", "She works."]
    assert expand("I [really |]like it") == ["I really like it", "I like it"]


def test_english_ignores_case_punctuation_articles():
    assert check_english("i eat bread", ["I eat the bread."]).status == "correct"
    assert check_english("I don't speak Baszku", ["I do not speak Baszku."]).status == "correct"
    assert check_english("she works", ["[He|She] works."]).status == "correct"
    assert check_english("it works", ["[He|She] works."]).status == "wrong"


def test_english_typo():
    r = check_english("I eat the braed", ["I eat the bread."])
    assert r.status == "typo" and r.ok


def test_baszku_exact_and_pronoun_drop():
    assert check_baszku("La hi a-baj.", ["La hi a-baj."], A).status == "correct"
    assert check_baszku("hi a-baj", ["La hi a-baj."], A).status == "correct"
    assert check_baszku("la hi a-baj", ["Hi a-baj."], A).status == "correct"
    assert check_baszku("La yu ni safadal", ["Yu ni safadal."], A).status == "correct"


def test_baszku_wrong_pronoun_not_dropped():
    # "hu" (3sg) does not agree with "hi" (1sg)
    assert check_baszku("hu hi a-baj", ["Hi a-baj."], A).status == "wrong"


def test_baszku_missing_hyphen_is_typo():
    r = check_baszku("la hi a baj", ["La hi a-baj."], A)
    assert r.status == "typo" and "hyphen" in r.note


def test_baszku_typo_but_not_wrong_form():
    assert check_baszku("lasza safadel", ["Lasza safadal"], A).status == "typo"
    # laszaz is a real form (you work): not a typo for lasza (I work)
    assert check_baszku("laszaz", ["lasza"], A).status == "wrong"


def test_check_dispatch():
    assert check("bread", ["bread"], "en").ok
    assert check("baj", ["baj"], "bz", A).ok


def test_gloss_answers():
    e = {"en": ["eat", "consume"], "pos": ["verb"]}
    assert "to eat" in gloss_answers(e)
    e = {"en": ["they (sing.)"], "pos": ["pronoun"]}
    assert gloss_answers(e) == ["they (sing.)", "they"]
