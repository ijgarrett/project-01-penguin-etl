"""Transform stage: validate records, convert units, and summarize.

Steps, in order:

1. ``validate_records``   trims text, converts ``body_mass_g`` to a number,
                          and rejects rows that cannot be used (with a reason)
2. ``add_body_mass_kg``   converts grams to kilograms
3. ``summarize_by_species_island``  counts penguins and averages mass per group
"""

import logging
from dataclasses import dataclass

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)

GRAMS_PER_KILOGRAM = 1000
# Three decimals in kilograms keeps gram-level precision.
KILOGRAM_DECIMALS = 3

# Text values treated as "no value", compared case-insensitively after trimming.
MISSING_MARKERS = frozenset({"", "NA", "N/A", "NAN", "NULL", "NONE"})

# Data lines start on line 2 of the CSV file, after the header on line 1.
FIRST_DATA_LINE = 2

SUMMARY_COLUMNS = ["species", "island", "penguin_count", "mean_body_mass_kg"]
REJECTED_COLUMNS = ["source_line", "species", "island", "body_mass_g", "rejection_reason"]

REASON_MISSING_SPECIES = "missing species"
REASON_MISSING_ISLAND = "missing island"
REASON_MISSING_MASS = "missing body_mass_g"
REASON_NON_NUMERIC_MASS = "non-numeric body_mass_g"
REASON_NON_POSITIVE_MASS = "non-positive body_mass_g"


@dataclass(frozen=True)
class TransformResult:
    """Outputs of the transform stage.

    Attributes:
        summary: one row per (species, island) with ``SUMMARY_COLUMNS``.
        rejected: every rejected input row with ``REJECTED_COLUMNS``.
        valid_count: number of input rows that passed validation.
    """

    summary: pd.DataFrame
    rejected: pd.DataFrame
    valid_count: int


def _is_missing(values: pd.Series) -> pd.Series:
    """Return a boolean mask that is True where a text value counts as missing."""
    return values.str.upper().isin(MISSING_MARKERS)


def validate_records(records: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Split extracted records into valid rows and rejected rows.

    A row is rejected, with the first matching reason, when its species or
    island is missing, or when ``body_mass_g`` is missing, not a finite
    number, or not greater than zero.

    Returns:
        ``(valid, rejected)``. ``valid`` has columns species, island, and a
        float ``body_mass_g``. ``rejected`` has ``REJECTED_COLUMNS`` and keeps
        the original text value of ``body_mass_g`` for auditing.
    """
    cleaned = records.loc[:, ["species", "island", "body_mass_g"]].copy()
    for column in cleaned.columns:
        cleaned[column] = cleaned[column].fillna("").astype(str).str.strip()
    cleaned.insert(0, "source_line", cleaned.index + FIRST_DATA_LINE)

    mass_missing = _is_missing(cleaned["body_mass_g"])
    # errors="coerce" turns unparseable text into NaN, which is flagged below.
    mass_grams = pd.to_numeric(cleaned["body_mass_g"].where(~mass_missing), errors="coerce")
    mass_not_number = ~mass_missing & ~np.isfinite(mass_grams)

    # np.select applies the first condition that matches, so the order of
    # these lists sets the priority of the rejection reasons.
    conditions = [
        _is_missing(cleaned["species"]),
        _is_missing(cleaned["island"]),
        mass_missing,
        mass_not_number,
        mass_grams <= 0,
    ]
    reasons = [
        REASON_MISSING_SPECIES,
        REASON_MISSING_ISLAND,
        REASON_MISSING_MASS,
        REASON_NON_NUMERIC_MASS,
        REASON_NON_POSITIVE_MASS,
    ]
    rejection_reason = pd.Series(
        np.select(conditions, reasons, default=""), index=cleaned.index
    )
    is_rejected = rejection_reason != ""

    rejected = cleaned.loc[is_rejected].assign(rejection_reason=rejection_reason[is_rejected])
    valid = cleaned.loc[~is_rejected, ["species", "island"]].assign(
        body_mass_g=mass_grams[~is_rejected].astype(float)
    )
    return valid.reset_index(drop=True), rejected.loc[:, REJECTED_COLUMNS].reset_index(drop=True)


def add_body_mass_kg(valid: pd.DataFrame) -> pd.DataFrame:
    """Return a copy of ``valid`` with a ``body_mass_kg`` column (grams / 1000)."""
    return valid.assign(body_mass_kg=valid["body_mass_g"] / GRAMS_PER_KILOGRAM)


def summarize_by_species_island(penguins: pd.DataFrame) -> pd.DataFrame:
    """Count penguins and average body mass (kg) per species and island.

    Rows are sorted by species, then island. ``mean_body_mass_kg`` is rounded
    to ``KILOGRAM_DECIMALS`` decimals. An empty input gives an empty frame
    that still has ``SUMMARY_COLUMNS``.
    """
    summary = (
        penguins.groupby(["species", "island"], sort=True)
        .agg(
            penguin_count=("body_mass_kg", "size"),
            mean_body_mass_kg=("body_mass_kg", "mean"),
        )
        .reset_index()
    )
    summary["penguin_count"] = summary["penguin_count"].astype(int)
    summary["mean_body_mass_kg"] = summary["mean_body_mass_kg"].astype(float).round(KILOGRAM_DECIMALS)
    return summary.loc[:, SUMMARY_COLUMNS]


def transform_penguins(records: pd.DataFrame) -> TransformResult:
    """Run every transform step on extracted records and return the results."""
    valid, rejected = validate_records(records)
    for reason, count in rejected["rejection_reason"].value_counts().sort_index().items():
        logger.warning("Rejected %d record(s): %s", count, reason)

    summary = summarize_by_species_island(add_body_mass_kg(valid))
    if summary.empty:
        logger.warning("No valid records left; the summary is empty")
    logger.info(
        "Transformed %d valid records into %d summary rows (%d rejected)",
        len(valid),
        len(summary),
        len(rejected),
    )
    return TransformResult(summary=summary, rejected=rejected, valid_count=len(valid))
