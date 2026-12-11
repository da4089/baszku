"""Generate pronunciation audio with espeak-ng.

    uv run python -m tools.make_audio [--course-only] [--force]   (or: make audio)

Baszku spelling is phonemic, and so is Esperanto's, so each word or
sentence is respelled into Esperanto letters (cz→ĉ, sz→ŝ, j→ĵ, y→j,
q→kŭ) and read by espeak-ng's Esperanto voice. The result is robotic but
consistent. Files go to audio/ with a manifest.json that the server reads;
existing files are kept unless --force. Needs `espeak-ng` (apt install
espeak-ng) and, for small MP3 files, `ffmpeg`; without ffmpeg it writes WAV.
A human recording can replace any file later: keep its name.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from server.content import AUDIO_DIR, audio_key, load_content
from server.generator import course_pool

RESPELL = [("cz", "ĉ"), ("sz", "ŝ"), ("j", "ĵ"), ("y", "j"), ("q", "kŭ")]


def to_esperanto(text: str) -> str:
    s = text.lower().replace("-", " ")
    out, i = [], 0
    while i < len(s):
        for graph, eo in RESPELL:
            if s.startswith(graph, i):
                out.append(eo)
                i += len(graph)
                break
        else:
            out.append(s[i])
            i += 1
    return "".join(out)


def filename(key: str, ext: str) -> str:
    return hashlib.sha1(key.encode()).hexdigest()[:16] + "." + ext


def synthesize(text: str, target: Path, use_mp3: bool, speed: int):
    with tempfile.TemporaryDirectory() as tmp:
        wav = Path(tmp) / "out.wav"
        subprocess.run(["espeak-ng", "-v", "eo", "-s", str(speed), "-w", str(wav), to_esperanto(text)],
                       check=True, capture_output=True)
        if use_mp3:
            subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(wav),
                            "-codec:a", "libmp3lame", "-q:a", "6", str(target)],
                           check=True, capture_output=True)
        else:
            shutil.move(wav, target)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--course-only", action="store_true",
                    help="only words and sentences used in lessons (default: whole lexicon too)")
    ap.add_argument("--force", action="store_true", help="regenerate existing files")
    ap.add_argument("--speed", type=int, default=140, help="words per minute (espeak -s)")
    ap.add_argument("--out", type=Path, default=AUDIO_DIR)
    args = ap.parse_args(argv)

    if not shutil.which("espeak-ng"):
        print("espeak-ng is not installed (apt install espeak-ng): no audio generated.")
        return 0
    use_mp3 = shutil.which("ffmpeg") is not None
    ext = "mp3" if use_mp3 else "wav"

    content = load_content()
    texts = []
    pool = set(course_pool(content))
    for wid, e in content.words.items():
        if args.course_only and wid not in pool:
            continue
        if "indecent" not in e.get("flags", []):
            texts.append(e["bz"])
    for lesson in content.lessons.values():
        texts.extend(s["bz"] for s in lesson.get("sentences", []))

    args.out.mkdir(parents=True, exist_ok=True)
    manifest_path = args.out / "manifest.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
    made = kept = 0
    for text in dict.fromkeys(texts):
        key = audio_key(text)
        name = manifest.get(key) or filename(key, ext)
        target = args.out / name
        if target.exists() and not args.force:
            kept += 1
        else:
            try:
                synthesize(text, target, use_mp3 and name.endswith(".mp3"), args.speed)
            except subprocess.CalledProcessError as e:
                print(f"failed: {text!r}: {e.stderr.decode(errors='replace')[:200]}", file=sys.stderr)
                continue
            made += 1
        manifest[key] = name
    tmp = manifest_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(manifest, ensure_ascii=False, indent=0, sort_keys=True))
    tmp.replace(manifest_path)
    print(f"audio: {made} generated, {kept} kept, {len(manifest)} in manifest ({args.out})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
