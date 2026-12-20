"""pm-sim-scenarios: record labelled scenario sessions for surveillance (AG27).

    pm-sim-scenarios list
    pm-sim-scenarios record NAME --out DIR [--minutes M] [--seed N] [--config FILE]
    pm-sim-scenarios corpus --out DIR [--store STORE] [--only a,b] [--minutes M] [--seed N] [--config FILE]

Each scenario reproduces one pattern of the Audit GUI design (or a benign
look-alike) through an in-process engine, with ordinary market activity
around it, and labels its episodes. Nothing connects to a deployment. The
engine configuration (built in, or ``--config``) must say
``simulation: true``.

Exit codes: 0 done, 1 an error, 2 refused (not a simulation, bad arguments).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from edumatcher.cli_version import add_version_argument
from edumatcher.sim_scenarios import corpus, scenarios
from edumatcher.sim_scenarios.marker import NotASimulation


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="pm-sim-scenarios", description=(__doc__ or "").splitlines()[0])  # fmt: skip
    add_version_argument(parser, "pm-sim-scenarios")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list", help="the scenarios and what each one does")
    rec = sub.add_parser("record", help="record one scenario session")
    rec.add_argument("name", choices=sorted(scenarios.CATALOGUE))
    cor = sub.add_parser("corpus", help="record every scenario (or --only some), pinned with --store")  # fmt: skip
    cor.add_argument("--store", type=Path, help="an Audit GUI store to pin each session into")  # fmt: skip
    cor.add_argument("--only", help="comma-separated scenario names")
    for p in (rec, cor):
        p.add_argument("--out", type=Path, required=True, help="a directory that does not exist yet")  # fmt: skip
        p.add_argument("--minutes", type=float, default=10.0, help="the continuous phase's length (default 10)")  # fmt: skip
        p.add_argument("--seed", type=int, default=0)
        p.add_argument("--config", type=Path, help="an engine configuration with `simulation: true` (default: built in)")  # fmt: skip
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "list":
        for name, sc in scenarios.CATALOGUE.items():
            kind = (
                "benign look-alike of " + ", ".join(sc.resembles)
                if sc.benign
                else "pattern"
            )
            print(f"{name:28} {kind}: {sc.description}")
        return 0
    if args.out.exists():
        print(
            f"pm-sim-scenarios: {args.out} exists; give a new directory",
            file=sys.stderr,
        )
        return 2
    try:
        if args.command == "record":
            collection = corpus.record(args.name, args.out, minutes=args.minutes, seed=args.seed, config=args.config)  # fmt: skip
            print(collection)
        else:
            only = [n.strip() for n in args.only.split(",")] if args.only else None
            unknown = sorted(set(only or ()) - set(scenarios.CATALOGUE))
            if unknown:
                print(f"pm-sim-scenarios: unknown scenario(s): {', '.join(unknown)}", file=sys.stderr)  # fmt: skip
                return 2
            index = corpus.corpus(args.out, minutes=args.minutes, seed=args.seed, only=only, store=args.store, config=args.config)  # fmt: skip
            print(f"{len(index['scenarios'])} scenario session(s) in {args.out}")
    except NotASimulation as exc:
        print(f"pm-sim-scenarios: refused: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
