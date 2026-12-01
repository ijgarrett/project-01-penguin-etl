"""Run the complete penguin ETL pipeline: extract, transform, load.

Usage (inside the container the defaults point at the mounted folders):

    python -m penguin_etl.pipeline --input data/penguins.csv --output-dir output
"""

import argparse
import logging
import sys
import time
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine

from penguin_etl.extract import ExtractError, extract_penguins
from penguin_etl.load import (
    ConfigError,
    LoadError,
    database_url_from_env,
    load_summary_to_database,
    write_csv,
    write_json,
)
from penguin_etl.metrics import RunMetrics
from penguin_etl.transform import transform_penguins

logger = logging.getLogger("penguin_etl")

DEFAULT_INPUT = Path("data/penguins.csv")
DEFAULT_OUTPUT_DIR = Path("output")
SUMMARY_FILE = "summary.csv"
REJECTED_FILE = "rejected_records.csv"
METRICS_FILE = "metrics.json"


def run_pipeline(
    input_path: str | Path, output_dir: str | Path, db_engine: Engine | None = None
) -> RunMetrics:
    """Extract, transform, and load one input file; return the run metrics.

    Writes ``summary.csv``, ``rejected_records.csv`` and ``metrics.json`` to
    ``output_dir``. When ``db_engine`` is given, the summary is also loaded
    into the database table ``species_island_summary``.
    """
    output_dir = Path(output_dir)
    metrics = RunMetrics(input_file=str(input_path))
    run_start = time.perf_counter()

    with metrics.time_stage("extract"):
        records = extract_penguins(input_path)
    metrics.records_read = len(records)

    with metrics.time_stage("transform"):
        result = transform_penguins(records)
    metrics.records_valid = result.valid_count
    metrics.records_rejected = len(result.rejected)
    metrics.rejection_reasons = {
        reason: int(count)
        for reason, count in result.rejected["rejection_reason"].value_counts().sort_index().items()
    }

    with metrics.time_stage("load"):
        # "%.3f" keeps a fixed number of decimals, e.g. 3.710 rather than 3.71.
        metrics.summary_rows_written = write_csv(
            result.summary, output_dir / SUMMARY_FILE, float_format="%.3f"
        )
        write_csv(result.rejected, output_dir / REJECTED_FILE)
        if db_engine is not None:
            metrics.database_rows_written = load_summary_to_database(result.summary, db_engine)

    metrics.elapsed_seconds = round(time.perf_counter() - run_start, 4)
    write_json(metrics.to_dict(), output_dir / METRICS_FILE)
    log_metrics(metrics)
    return metrics


def log_metrics(metrics: RunMetrics) -> None:
    """Log a one-line run summary followed by the per-stage timings."""
    database_part = (
        "skipped" if metrics.database_rows_written is None else metrics.database_rows_written
    )
    logger.info(
        "Run metrics: read=%d valid=%d rejected=%d summary_rows_written=%d "
        "database_rows_written=%s elapsed=%.3fs",
        metrics.records_read,
        metrics.records_valid,
        metrics.records_rejected,
        metrics.summary_rows_written,
        database_part,
        metrics.elapsed_seconds,
    )
    logger.info(
        "Stage timings: %s",
        ", ".join(f"{stage}={seconds:.3f}s" for stage, seconds in metrics.stage_seconds.items()),
    )


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse the command-line options."""
    parser = argparse.ArgumentParser(
        prog="python -m penguin_etl.pipeline",
        description="Summarize Palmer Penguins body mass (kg) by species and island."
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=DEFAULT_INPUT,
        help=f"input CSV file (default: {DEFAULT_INPUT})",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help=f"directory for the output files (default: {DEFAULT_OUTPUT_DIR})",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        help="logging verbosity (default: INFO)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Run the pipeline from the command line; return 0 on success, 1 on failure."""
    args = parse_args(argv)
    logging.basicConfig(
        level=args.log_level,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S",
    )

    db_engine = None
    try:
        database_url = database_url_from_env()
        if database_url is None:
            logger.info("DBHOST is not set: skipping the optional MySQL load")
        else:
            # The password is never logged; only host and database name.
            logger.info(
                "MySQL load enabled: %s:%s/%s",
                database_url.host,
                database_url.port,
                database_url.database,
            )
            db_engine = create_engine(database_url, pool_pre_ping=True)
        run_pipeline(args.input, args.output_dir, db_engine)
    except (FileNotFoundError, ExtractError, ConfigError, LoadError) as exc:
        logger.error("Pipeline failed: %s", exc)
        return 1
    finally:
        if db_engine is not None:
            db_engine.dispose()

    logger.info("Pipeline finished; results are in %s", args.output_dir.resolve())
    return 0


if __name__ == "__main__":
    sys.exit(main())
