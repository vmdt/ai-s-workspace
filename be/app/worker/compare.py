"""Compare models on the same keywords and pages. Costs money, and never touches the database."""

import argparse
import statistics
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from app.core.config import ConfigError, load_worker_settings
from app.worker.research import NoSources, Sleep, Summary, find_pages, write_summary
from app.worker.search import PROVIDERS, Pace, SearchBlocked, SearchProvider, ServiceError
from app.worker.writer import WRITERS, Writer, WriterBlocked, WriterLimited

TARGET_SECONDS = 60

# US dollars per million tokens, input and output: commandcode.ai's list prices on 2026-12-29.
PRICES = {
    "claude-opus-5-6": (4.0, 20.0),
    "claude-sonnet-5-6": (2.0, 10.0),
    "claude-haiku-5-5": (0.10, 0.50),
    # Its peak price. At other times it is half of this.
    "deepseek/deepseek-v4-flash": (0.30, 1.20),
    "deepseek/deepseek-v4.1-flash": (0.15, 0.60),
    "z-ai/glm-5.3-flash": (0.15, 0.50),
    "moonshotai/Kimi-K3": (3.0, 15.0),
}


@dataclass
class Tally:
    """The results of one model so far."""

    seconds: list[float] = field(default_factory=list)
    costs: list[float | None] = field(default_factory=list)
    blocked: bool = False


def compare(
    keywords: Sequence[str],
    models: Sequence[str],
    search: SearchProvider,
    make_writer: Callable[[str], Writer],
    pace: Pace,
    sleep: Sleep = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> int:
    """Print each model's definitions, then its totals. Returns the exit status."""
    writers = {model: make_writer(model) for model in models}
    tallies = {model: Tally() for model in models}
    search_blocked = False
    for keyword in keywords:
        # More searches would only cost credits.
        if all(tally.blocked for tally in tallies.values()):
            break
        print(f"== {keyword}")
        started = clock()
        try:
            pages = find_pages(search, pace, sleep, keyword, "Comparison")
        except SearchBlocked as error:
            print(f"Search failed: {_describe(error)}", file=sys.stderr)
            # The totals still follow, for what was already paid for.
            search_blocked = True
            break
        except (ServiceError, NoSources) as error:
            print(f"Search failed: {_describe(error)}\n")
            continue
        search_seconds = clock() - started
        for model in models:
            tally = tallies[model]
            if tally.blocked:
                continue
            started = clock()
            try:
                summary = write_summary(writers[model], sleep, keyword, pages, "Comparison")
            except (ServiceError, NoSources) as error:
                tally.blocked = isinstance(error, (WriterBlocked, WriterLimited))
                print(f"-- {model}\nFailed: {_describe(error)}\n")
                continue
            # What a learner would wait: the shared search and this model's writing.
            seconds = search_seconds + clock() - started
            cost = _cost(model, summary)
            tally.seconds.append(seconds)
            tally.costs.append(cost)
            _print_summary(model, summary, seconds, cost)
    for model, tally in tallies.items():
        _print_totals(model, tally, len(keywords))
    return 1 if search_blocked or all(tally.blocked for tally in tallies.values()) else 0


def _cost(model: str, summary: Summary) -> float | None:
    prices = PRICES.get(model)
    if prices is None:
        return None
    draft = summary.draft
    return (draft.input_tokens * prices[0] + draft.output_tokens * prices[1]) / 1_000_000


def _dollars(cost: float | None) -> str:
    return "unknown" if cost is None else f"{cost:.4f} USD"


def _describe(error: Exception) -> str:
    cause = getattr(error, "cause", None)
    return type(error).__name__ + (f" ({cause})" if cause is not None else "")


def _print_summary(model: str, summary: Summary, seconds: float, cost: float | None) -> None:
    draft = summary.draft
    print(f"-- {model}")
    if draft.model != model:
        print(f"Answered by: {draft.model}")
    print(summary.definition)
    print("Sources:")
    for source in summary.sources:
        print(f"  {source.title} <{source.url}>")
    print(f"Time: {seconds:.1f} s")
    print(f"Tokens: {draft.input_tokens} in, {draft.output_tokens} out")
    print(f"Cost: {_dollars(cost)}\n")


def _print_totals(model: str, tally: Tally, keyword_count: int) -> None:
    print(f"== Totals for {model}")
    if tally.seconds:
        print(f"Median time: {statistics.median(tally.seconds):.1f} s")
        print(f"Slowest time: {max(tally.seconds):.1f} s")
    else:
        print("Median time: none finished\nSlowest time: none finished")
    known = [cost for cost in tally.costs if cost is not None]
    total = sum(known) if len(known) == len(tally.costs) else None
    # Failed and repeated answers also cost money, but their tokens are not counted here.
    print(f"Total cost of finished definitions: {_dollars(total)}")
    in_time = sum(seconds <= TARGET_SECONDS for seconds in tally.seconds)
    share = in_time / keyword_count
    print(f"Within {TARGET_SECONDS} s: {in_time} of {keyword_count} ({share:.0%})\n")


def _split_models(value: str) -> list[str]:
    # Without repeats, in the order given.
    models = list(dict.fromkeys(name for part in value.split(",") if (name := part.strip())))
    if not models:
        raise argparse.ArgumentTypeError("name at least one model")
    return models


def main(argv: Sequence[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.worker.compare",
        description="Compare models on the same keywords. Uses search credits and paid tokens.",
    )
    parser.add_argument("--file", required=True, type=Path, help="one keyword per line")
    parser.add_argument("--models", required=True, type=_split_models, help="separated by commas")
    args = parser.parse_args(argv)

    try:
        settings = load_worker_settings(keys_required=True)
        lines = args.file.read_text(encoding="utf-8").splitlines()
    except ConfigError as error:
        print(error, file=sys.stderr)
        return 1
    except (OSError, UnicodeDecodeError) as error:
        print(f"Cannot read the keyword file: {type(error).__name__}", file=sys.stderr)
        return 1
    keywords = [keyword for line in lines if (keyword := line.strip())]
    if not keywords:
        print("The keyword file is empty.", file=sys.stderr)
        return 1

    make_writer = WRITERS[settings.summary_provider]
    writer_key = settings.commandcode_api_key.get_secret_value()
    return compare(
        keywords,
        args.models,
        PROVIDERS[settings.search_provider](settings.search_api_key.get_secret_value()),
        lambda model: make_writer(writer_key, model),
        Pace(settings.search_requests_per_second),
    )


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
