"""Import the Baszku lexicon spreadsheet into content/lexicon.json.

    uv run python -m tools.import_lexicon "docs/Baszku Lexicon V1.4.xlsx"
    (or: make import XLSX="docs/Baszku Lexicon V1.4.xlsx")

Prints a report of what changed against the current lexicon.json. Learner
progress is stored against entry ids, so ids are built to survive re-sorting
and edits: <word>.<pos>, plus the first gloss when that is not unique.
When a word looks renamed (same part of speech and meaning, new spelling)
the report proposes an entry for content/renames.json; pass
--accept-renames to write the proposals so learners keep their progress.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path

from tools.xlsx import read_xlsx

ROOT = Path(__file__).resolve().parent.parent
CONTENT = ROOT / "content"

POS_MAP = {
    "noun": "noun", "nonu": "noun", "n": "noun",
    "adjective": "adjective", "adj": "adjective",
    "verb": "verb", "v": "verb",
    "determiner": "determiner",
    "prep": "preposition", "preposition": "preposition",
    "pronoun": "pronoun",
    "inter": "interrogative", "interrogative": "interrogative",
    "phrase": "phrase",
    "adv": "adverb", "adverb": "adverb",
    "demonstrative": "demonstrative",
    "conj": "conjunction", "conjunction": "conjunction",
    "article": "article",
    "particle": "particle",
}
POS_ABBR = {
    "noun": "n", "adjective": "adj", "verb": "v", "determiner": "det",
    "preposition": "prep", "pronoun": "pron", "interrogative": "q",
    "phrase": "phr", "adverb": "adv", "demonstrative": "dem",
    "conjunction": "conj", "article": "art", "particle": "part",
}
INDECENT_RE = re.compile(r"indecent|offensive|insult|genital|inappropriate", re.I)
VERSION_RE = re.compile(r"V(\d+(?:\.\d+)*)", re.I)


def slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9-]+", "_", text.lower()).strip("_")
    return s or "x"


def split_glosses(english: str) -> list[str]:
    return [g.strip() for g in re.split(r"[,;]", english) if g.strip()]


def normalize_pos(raw: str, warnings: list[str], word: str) -> list[str]:
    out = []
    for part in re.split(r"[/,]", raw.lower()):
        part = part.strip()
        if not part:
            continue
        pos = POS_MAP.get(part)
        if pos is None:
            warnings.append(f"unknown part of speech {part!r} for {word!r}; kept as is")
            pos = part
        if pos not in out:
            out.append(pos)
    if not out:
        warnings.append(f"no part of speech for {word!r}; assuming phrase" if " " in word
                        else f"no part of speech for {word!r}")
        out = ["phrase"] if " " in word else ["unknown"]
    return out


def find_header(rows: list[list[str]], first_cell: str) -> int:
    for i, row in enumerate(rows):
        if row and row[0].strip().lower() == first_cell.lower():
            return i
    raise SystemExit(f"could not find a header row starting with {first_cell!r}")


def parse_entries(rows: list[list[str]], warnings: list[str]) -> list[dict]:
    header = find_header(rows, "Baszku Word")
    entries, seen = [], {}
    for n, row in enumerate(rows[header + 1:], start=header + 2):
        row = row + [""] * (4 - len(row))
        bz, en, pos_raw, info = (c.strip() for c in row[:4])
        if not bz and not en:
            continue
        if not bz or not en:
            warnings.append(f"row {n}: incomplete entry {row[:4]!r}; skipped")
            continue
        bz = re.sub(r"\s+", " ", bz)
        pos = normalize_pos(pos_raw, warnings, bz)
        key = (bz.lower(), tuple(pos), en.lower(), info.lower())
        if key in seen:
            warnings.append(f"row {n}: exact duplicate of row {seen[key]} ({bz}); merged")
            continue
        seen[key] = n
        flags = []
        if INDECENT_RE.search(info):
            flags.append("indecent")
        if bz[:1].isupper():
            flags.append("proper")
        if " " in bz or pos == ["phrase"]:
            flags.append("phrase")
        entries.append({"bz": bz, "en": split_glosses(en), "en_text": en,
                        "pos": pos, "info": info, "flags": flags, "row": n})
    return entries


def assign_ids(entries: list[dict], warnings: list[str]):
    def base(e):
        return f"{slug(e['bz'])}.{POS_ABBR.get(e['pos'][0], slug(e['pos'][0]))}"

    groups: dict[str, list[dict]] = {}
    for e in entries:
        groups.setdefault(base(e), []).append(e)
    for b, group in groups.items():
        if len(group) == 1:
            group[0]["id"] = b
            continue
        by_gloss: dict[str, list[dict]] = {}
        for e in group:
            by_gloss.setdefault(f"{b}.{slug(e['en'][0])}", []).append(e)
        for gid, sub in by_gloss.items():
            if len(sub) == 1:
                sub[0]["id"] = gid
            else:
                warnings.append(f"{len(sub)} entries share id {gid}; numbered by "
                                "spreadsheet order, which is not stable: please "
                                "make their first glosses differ")
                for i, e in enumerate(sub, start=1):
                    e["id"] = gid if i == 1 else f"{gid}-{i}"


def parse_names(rows: list[list[str]]) -> list[dict]:
    try:
        header = find_header(rows, "Name")
    except SystemExit:
        return []
    names = []
    for row in rows[header + 1:]:
        row = row + [""] * (3 - len(row))
        name, meaning, notes = (c.strip() for c in row[:3])
        if name:
            names.append({"name": name, "meaning": meaning, "notes": notes})
    return names


def dump_lexicon(data: dict, path: Path):
    """One entry per line, so git diffs of lexicon updates stay readable."""
    head = {k: v for k, v in data.items() if k not in ("entries", "names")}
    lines = ["{"]
    for k, v in head.items():
        lines.append(f"  {json.dumps(k)}: {json.dumps(v, ensure_ascii=False)},")
    for key in ("entries", "names"):
        lines.append(f'  "{key}": [')
        items = [json.dumps(x, ensure_ascii=False) for x in data[key]]
        lines.extend(f"    {item}{',' if i < len(items) - 1 else ''}"
                     for i, item in enumerate(items))
        lines.append("  ]," if key == "entries" else "  ]")
    lines.append("}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def compare(old: list[dict], new: list[dict]) -> dict:
    old_by, new_by = {e["id"]: e for e in old}, {e["id"]: e for e in new}
    added = [new_by[i] for i in new_by if i not in old_by]
    removed = [old_by[i] for i in old_by if i not in new_by]
    changed = []
    for i in old_by.keys() & new_by.keys():
        fields = [f for f in ("bz", "en", "pos", "info", "flags")
                  if old_by[i].get(f) != new_by[i].get(f)]
        if fields:
            changed.append((old_by[i], new_by[i], fields))
    renames = {}
    for r in removed:
        for a in added:
            if (a["pos"][0] == r["pos"][0]
                    and (set(a["en"]) == set(r["en"]) or a["en"][0] == r["en"][0])
                    and a["id"] not in renames.values()):
                renames[r["id"]] = a["id"]
                break
    return {"added": added, "removed": removed, "changed": sorted(changed, key=lambda c: c[0]["id"]),
            "renames": renames}


def print_report(diff: dict, warnings: list[str], total: int, version: str, out=sys.stdout):
    p = lambda *a: print(*a, file=out)  # noqa: E731
    p(f"Lexicon version {version}: {total} entries")
    if warnings:
        p(f"\nWarnings ({len(warnings)}):")
        for w in warnings:
            p(f"  - {w}")
    renamed_new = set(diff["renames"].values())
    renamed_old = set(diff["renames"])
    added = [e for e in diff["added"] if e["id"] not in renamed_new]
    removed = [e for e in diff["removed"] if e["id"] not in renamed_old]
    p(f"\nAdded ({len(added)}):")
    for e in added:
        p(f"  + {e['id']:28} {e['en_text']}")
    p(f"\nProbably renamed ({len(diff['renames'])}):")
    for old, new in diff["renames"].items():
        p(f"  ~ {old} -> {new}")
    p(f"\nChanged ({len(diff['changed'])}):")
    for o, n, fields in diff["changed"]:
        detail = "; ".join(f"{f}: {o.get(f)!r} -> {n.get(f)!r}" for f in fields)
        p(f"  * {o['id']:28} {detail}")
    p(f"\nRemoved ({len(removed)}):")
    for e in removed:
        p(f"  - {e['id']:28} {e['en_text']}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("xlsx", type=Path)
    ap.add_argument("--out", type=Path, default=CONTENT / "lexicon.json")
    ap.add_argument("--dry-run", action="store_true", help="report only; write nothing")
    ap.add_argument("--accept-renames", action="store_true",
                    help="add the proposed renames to content/renames.json")
    args = ap.parse_args(argv)

    sheets = read_xlsx(args.xlsx)
    warnings: list[str] = []
    lexicon_sheet = next((rows for name, rows in sheets.items() if "lexicon" in name.lower()),
                         next(iter(sheets.values())))
    entries = parse_entries(lexicon_sheet, warnings)
    assign_ids(entries, warnings)
    names = next((parse_names(rows) for name, rows in sheets.items() if "name" in name.lower()), [])
    m = VERSION_RE.search(args.xlsx.stem)
    version = m.group(1) if m else dt.date.today().isoformat()

    for e in entries:
        e.pop("row")
    entries.sort(key=lambda e: (e["bz"].lower(), e["id"]))
    old = []
    if args.out.exists():
        old = json.loads(args.out.read_text(encoding="utf-8"))["entries"]
    diff = compare(old, entries)
    print_report(diff, warnings, len(entries), version)

    if args.dry_run:
        print("\n(dry run: nothing written)")
        return 0
    dump_lexicon({"version": version, "source": args.xlsx.name,
                  "imported": dt.datetime.now().isoformat(timespec="seconds"),
                  "entries": entries, "names": names}, args.out)
    print(f"\nWrote {args.out.relative_to(ROOT) if args.out.is_relative_to(ROOT) else args.out}")

    renames_path = CONTENT / "renames.json"
    if diff["renames"]:
        if args.accept_renames:
            current = json.loads(renames_path.read_text()) if renames_path.exists() else {}
            current.update(diff["renames"])
            renames_path.write_text(json.dumps(current, indent=2, sort_keys=True) + "\n")
            print(f"Added {len(diff['renames'])} renames to content/renames.json")
        else:
            print("Renames were proposed but not written; re-run with --accept-renames "
                  "to keep learners' progress on those words.")
    print("Next: run `make lint` to see which lessons these changes affect.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
