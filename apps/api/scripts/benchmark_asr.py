#!/usr/bin/env python3
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from voice_to_notes.benchmarking import parse_clip, run_benchmark, write_result


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark local ASR without printing transcript text")
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--model", required=True)
    parser.add_argument("--clip", action="append", required=True,
                        help="START:DURATION in seconds; repeat for multiple clips")
    parser.add_argument("--device", default="cuda")
    parser.add_argument("--compute-type", default="float16")
    parser.add_argument("--cache-only", action="store_true")
    parser.add_argument("--temp-root", type=Path)
    args = parser.parse_args()
    result = run_benchmark(
        args.source, args.model, [parse_clip(value) for value in args.clip],
        device=args.device, compute_type=args.compute_type,
        cache_only=args.cache_only, temp_root=args.temp_root,
    )
    write_result(result, args.output)
    print(f"benchmark completed: {args.model}; result={args.output}")


if __name__ == "__main__":
    main()
