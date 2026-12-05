"""Imports the sample recordings listed in a manifest.json (file, device_id, recorded_at) and queues
them for the worker exactly like uploads. Run: python -m app.ingest sample-recordings/manifest.json"""

import argparse
import json
import re
import sys
from pathlib import Path

from app import db, recordings


def title_from_filename(name: str) -> str:
    # rec_01_vendor_call.wav becomes "Vendor call", the style of the brief's example source line.
    stem = re.sub(r"^rec[_-]?\d+[_-]", "", Path(name).stem, flags=re.IGNORECASE)
    words = re.sub(r"[_-]+", " ", stem).strip()
    return words[:1].upper() + words[1:] if words else Path(name).stem


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Queue the recordings listed in a manifest.json")
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--audio-dir", type=Path,
                        help="folder that holds the audio files (default: the manifest's folder)")
    args = parser.parse_args(argv)

    # utf-8-sig also reads files saved by Windows tools, which start with an invisible BOM marker.
    entries = json.loads(args.manifest.read_text(encoding="utf-8-sig"))
    audio_dir = args.audio_dir or args.manifest.parent
    db.init()
    problems = 0
    for entry in entries:
        path = audio_dir / entry["file"]
        try:
            clip = recordings.parse_clip(entry.get("device_id"), entry.get("recorded_at"),
                                         entry.get("duration_ms"), entry.get("battery_pct"))
            with db.connect() as conn, path.open("rb") as audio:
                added = recordings.save(conn, clip, audio, path.name, source="sample",
                                        title=title_from_filename(path.name))
        except (OSError, recordings.InvalidClip) as problem:
            problems += 1
            print(f"skipped {entry.get('file')}: {problem}")
            continue
        print(f"{'queued' if added else 'already stored'}  {clip.id}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
