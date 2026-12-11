"""Check course content against the lexicon and grammar rules.

    uv run python -m tools.lint_content      (or: make lint)

Errors (exit status 1; `make deploy` refuses to deploy):
  - a lesson refers to a word id that is not in the lexicon or phrases
  - a sentence contains a word that is neither in the lexicon nor derivable
    from it by the grammar rules (list deliberate exceptions in the
    sentence's "allow": [...])
  - a custom exercise is malformed
Warnings:
  - a word id only resolves through content/renames.json (update the lesson)
  - a lesson uses a word flagged indecent
  - a unit's grammar notes file is missing
"""

from __future__ import annotations

import difflib
import sys

from server.baszku import tokenize
from server.checking import expand
from server.content import ContentError, load_content


def _issue(level, where, message):
    return {"level": level, "where": where, "message": message}


def lint(content) -> list[dict]:
    issues = []
    forms = list(content.analyzer.index)
    for unit in content.units:
        if unit.get("grammar") and not content.grammar.get(unit["id"]):
            issues.append(_issue("warning", unit["id"], f"grammar notes {unit['grammar']} missing or empty"))
        for lesson in unit["lessons"]:
            where = lesson["id"]
            for wid in lesson.get("words", []):
                resolved = content.resolve(wid)
                if resolved not in content.words:
                    near = difflib.get_close_matches(wid, list(content.words), n=3)
                    hint = f" (did you mean {', '.join(near)}?)" if near else ""
                    issues.append(_issue("error", where, f"unknown word id {wid}{hint}"))
                    continue
                if resolved != wid:
                    issues.append(_issue("warning", where, f"{wid} was renamed to {resolved}"))
                if "indecent" in content.words[resolved].get("flags", []):
                    issues.append(_issue("warning", where, f"{wid} is flagged indecent"))
            for n, s in enumerate(lesson.get("sentences", []), start=1):
                if not s.get("bz") or not s.get("en"):
                    issues.append(_issue("error", where, f"sentence {n} needs both bz and en"))
                    continue
                allowed = {a.lower() for a in s.get("allow", [])}
                for alt in [s["bz"]] + s.get("bz_alt", []):
                    for seg in content.analyzer.gloss_segments(alt):
                        word = seg["t"]
                        if seg["g"] is None and tokenize(word) and word.lower() not in allowed:
                            near = difflib.get_close_matches(word.lower(), forms, n=3)
                            hint = f" (close: {', '.join(near)})" if near else ""
                            issues.append(_issue("error", where,
                                                 f"sentence {n}: unknown word '{word}' in "
                                                 f"\"{alt}\"{hint}"))
                for tpl in [s["en"]] + s.get("en_alt", []):
                    if tpl.count("[") != tpl.count("]"):
                        issues.append(_issue("error", where, f"sentence {n}: unbalanced [ ] in \"{tpl}\""))
                    elif len(expand(tpl)) >= 128:
                        issues.append(_issue("warning", where, f"sentence {n}: very many alternatives"))
            for n, ex in enumerate(lesson.get("exercises", []), start=1):
                kind = ex.get("type")
                if kind in ("choice", "fill"):
                    opts = ex.get("options", [])
                    if len(opts) < 2 or not isinstance(ex.get("answer"), int) \
                            or not 0 <= ex["answer"] < len(opts):
                        issues.append(_issue("error", where, f"exercise {n}: needs options and a valid answer index"))
                    if kind == "fill" and "___" not in ex.get("bz", ""):
                        issues.append(_issue("error", where, f"exercise {n}: fill needs ___ in bz"))
                elif kind == "type":
                    if not ex.get("prompt") or not ex.get("accept"):
                        issues.append(_issue("error", where, f"exercise {n}: type needs prompt and accept"))
                else:
                    issues.append(_issue("error", where, f"exercise {n}: unknown type {kind!r}"))
            for n, d in enumerate(lesson.get("drills", []), start=1):
                for wid in d.get("verbs", []) + d.get("words", []):
                    if content.resolve(wid) not in content.words:
                        issues.append(_issue("error", where, f"drill {n}: unknown word id {wid}"))
                if d.get("type") not in ("conjugate", "plural", "number"):
                    issues.append(_issue("error", where, f"drill {n}: unknown type {d.get('type')!r}"))
    return issues


def main():
    try:
        content = load_content()
    except ContentError as e:
        print(f"error: {e}")
        return 1
    issues = lint(content)
    errors = [i for i in issues if i["level"] == "error"]
    for i in issues:
        print(f"{i['level']:7} {i['where']:8} {i['message']}")
    print(f"\n{len(content.units)} units, {len(content.lesson_order)} lessons, "
          f"lexicon {content.lexicon_version}: {len(errors)} errors, "
          f"{len(issues) - len(errors)} warnings")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
