"""Generate every real lesson and check each exercise accepts its own answer."""

import random

import pytest

from server.checking import display
from server.content import load_content
from server.generator import Builder, course_pool, grade, public

CONTENT = load_content()


def right_answer(ex):
    if ex["type"] in ("choice", "fill"):
        return ex["_answer"]
    if ex["type"] == "match":
        return {"mistakes": 0}
    if ex["type"] == "intro":
        return None
    return display(ex["_accept"][0])


@pytest.mark.parametrize("lesson_id", CONTENT.lesson_order)
@pytest.mark.parametrize("first_time", [True, False])
@pytest.mark.parametrize("seed", range(5))
def test_lesson_exercises_accept_their_answers(lesson_id, first_time, seed):
    b = Builder(CONTENT, random.Random(seed), course_pool(CONTENT, lesson_id))
    exercises = b.lesson(CONTENT.lessons[lesson_id], set(), first_time)
    assert 5 <= len(exercises) <= 24
    for ex in exercises:
        r = grade(ex, right_answer(ex), CONTENT.analyzer)
        assert r.status == "correct", (ex, r)
        assert not any(k.startswith("_") for k in public(ex))


def test_choice_wrong_answer():
    b = Builder(CONTENT, random.Random(0), course_pool(CONTENT, "u01l1"))
    ex = b.choice_to_en(CONTENT.word("tala.phr"))
    wrong = (ex["_answer"] + 1) % len(ex["options"])
    assert grade(ex, wrong, CONTENT.analyzer).status == "wrong"


def test_distractors_exclude_indecent_and_duplicates():
    b = Builder(CONTENT, random.Random(0), [])
    target = CONTENT.word("szali.n")
    for _ in range(20):
        ds = b.distractors(target)
        assert len(ds) == 3
        assert all("indecent" not in d.get("flags", []) for d in ds)
        assert len({d["bz"] for d in ds}) == 3
        assert target["bz"] not in {d["bz"] for d in ds}


def test_build_bz_tiles_contain_answer():
    b = Builder(CONTENT, random.Random(3), course_pool(CONTENT, "u05l1"))
    s = CONTENT.lessons["u05l1"]["sentences"][0]
    ex = b.sentence(s, "build_bz", CONTENT.lessons["u05l1"]["sentences"][1:])
    for tok in ["la", "hi", "a-baj"]:
        assert tok in ex["tiles"]
    assert len(ex["tiles"]) > 3


def test_practice_session():
    words = CONTENT.lessons["u03l2"]["words"]
    sentences = CONTENT.lessons["u03l2"]["sentences"]
    ex = Builder(CONTENT, random.Random(0), course_pool(CONTENT)).practice(words, sentences)
    assert ex and all(grade(e, right_answer(e), CONTENT.analyzer).ok for e in ex)


def test_sentences_only_credit_taught_words():
    """'tate' must not count as ta (slow), nor 'Uza czu' as uzan (feel)."""
    for lid in CONTENT.lesson_order:
        taught = set(course_pool(CONTENT, lid))
        b = Builder(CONTENT, random.Random(0), course_pool(CONTENT, lid))
        for s in CONTENT.lessons[lid]["sentences"]:
            assert set(b._sentence_words(s)) <= taught, (lid, s["bz"])


def test_homonyms_and_phrases_credit_the_taught_meaning():
    b = Builder(CONTENT, random.Random(0), course_pool(CONTENT))
    assert b._sentence_words({"bz": "He?"}) == ["he.q"]
    assert b._sentence_words({"bz": "Uza czu!"}) == ["p.uza_czu"]
    assert "nalan.v.know" in b._sentence_words({"bz": "Czu nalaz a-zaru."})


def test_match_never_repeats_a_word():
    b = Builder(CONTENT, random.Random(0), course_pool(CONTENT))
    words = ["he.q", "he.part", "safadal.adj", "muluya.adj", "heba.q", "nin.v"]
    pairs = b.match([CONTENT.word(w) for w in words])["pairs"]
    assert len(pairs) == 5
    assert len({p[0].lower() for p in pairs}) == len({p[1].lower() for p in pairs}) == 5
    assert b.match([CONTENT.word(w) for w in ["he.q", "he.part", "nin.v", "heba.q"]]) is None
