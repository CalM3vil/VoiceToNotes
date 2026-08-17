from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from voice_to_notes.exporter import render_markdown
from voice_to_notes.repository import JobRepository


def main() -> None:
    parser = argparse.ArgumentParser(description="Export a completed transcription job to Markdown")
    parser.add_argument("job_id")
    parser.add_argument("output", type=Path)
    parser.add_argument("--database", type=Path, default=Path("var/voice-to-notes.sqlite3"))
    parser.add_argument("--web-url", default="http://127.0.0.1:5173")
    parser.add_argument("--quality-note", default="机器转写初稿，请结合原音校对。")
    args = parser.parse_args()

    try:
        job = JobRepository(args.database).get_job(args.job_id)
    except KeyError:
        raise SystemExit("job does not exist") from None
    if job["status"] != "completed":
        raise SystemExit("job has not completed")
    markdown = render_markdown(job, args.web_url, args.quality_note)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(markdown, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
