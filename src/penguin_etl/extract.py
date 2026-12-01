"""Extract stage: read the Palmer Penguins CSV file."""

import logging
from pathlib import Path

import pandas as pd

logger = logging.getLogger(__name__)

# The only columns the summary needs; everything else in the file is dropped.
REQUIRED_COLUMNS = ("species", "island", "body_mass_g")


class ExtractError(Exception):
    """Raised when the input file exists but cannot be used as pipeline input."""


def extract_penguins(input_path: str | Path) -> pd.DataFrame:
    """Read the penguin CSV and return the required columns as text.

    Every value is read as a string, and markers such as ``NA`` are kept
    verbatim, so the transform stage decides explicitly how to convert types
    and what counts as missing. The returned frame has one row per data line
    of the file, in file order, with the columns in ``REQUIRED_COLUMNS``.

    Raises:
        FileNotFoundError: if ``input_path`` does not exist.
        ExtractError: if the file cannot be parsed or lacks a required column.
    """
    path = Path(input_path)
    if not path.is_file():
        raise FileNotFoundError(f"Input file not found: {path}")

    try:
        raw = pd.read_csv(path, dtype=str, keep_default_na=False)
    except (pd.errors.ParserError, pd.errors.EmptyDataError, UnicodeDecodeError) as exc:
        raise ExtractError(f"Could not parse CSV file {path}: {exc}") from exc

    raw.columns = raw.columns.str.strip()
    missing_columns = [column for column in REQUIRED_COLUMNS if column not in raw.columns]
    if missing_columns:
        raise ExtractError(
            f"{path} is missing required column(s): {', '.join(missing_columns)}. "
            f"Found: {', '.join(raw.columns)}"
        )

    records = raw.loc[:, list(REQUIRED_COLUMNS)].reset_index(drop=True)
    logger.info("Extracted %d records from %s", len(records), path)
    return records
