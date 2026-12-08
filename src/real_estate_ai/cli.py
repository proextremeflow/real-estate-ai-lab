"""Command line: generate synthetic data and evaluate the baselines on a file."""
import argparse
import sys
from datetime import date
from typing import get_args

from .dataset import load_csv, save_csv
from .evaluation import evaluate
from .models import PriceKind
from .synthetic import generate
from .valuation import MODEL_VERSION, Method


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m real_estate_ai")
    commands = parser.add_subparsers(dest="command", required=True)
    make = commands.add_parser("generate", help="write made-up listings to a CSV file")
    make.add_argument("--seed", type=int, required=True)
    make.add_argument("--count", type=int, required=True)
    make.add_argument("--out", required=True)
    score = commands.add_parser("evaluate", help="temporal hold-out evaluation of both baselines")
    score.add_argument("--data", required=True)
    score.add_argument("--cutoff", type=date.fromisoformat, required=True)
    score.add_argument("--price-kind", choices=get_args(PriceKind), required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "generate":
            save_csv(args.out, generate(seed=args.seed, count=args.count))
            print(f"Wrote {args.count} synthetic listings to {args.out}")
            return 0
        listings = load_csv(args.data)
        results = [evaluate(listings, cutoff=args.cutoff, price_kind=args.price_kind, method=method)
                   for method in reversed(get_args(Method))]
    except (OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    sources = ", ".join(sorted({item.source for item in listings}))
    newest = max(item.observed_on for item in listings)
    print(f"model {MODEL_VERSION} | sources: {sources} | newest observation {newest} | "
          f"{args.price_kind} prices | cutoff {args.cutoff}")
    print(f"{'method':<12} {'tested':>6} {'estimated':>9} {'MAE PLN':>9} {'MAPE %':>7} {'in range %':>10}")
    for r in results:
        print(f"{r.method:<12} {r.tested:>6} {r.estimated:>9} {str(r.mae_pln):>9} "
              f"{str(r.mape_percent):>7} {str(r.within_range_percent):>10}")
    return 0
