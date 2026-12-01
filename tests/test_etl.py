"""Automated tests for the penguin ETL pipeline.

Each test uses a small, fixed input and compares the actual result with a
known expected result. The five required test cases map to these sections:

    Extraction               test_extraction_*
    Transformation           test_transformation_*
    Invalid or missing data  test_invalid_*
    Loading                  test_loading_*
    Complete pipeline        test_pipeline_*

The fixture tests/fixtures/sample_penguins.csv has 10 data rows: 6 valid rows
and 4 invalid ones (missing mass, non-numeric mass, negative mass, and a
missing species). Expected values were worked out by hand, for example
Adelie/Torgersen = (3750 g + 3800 g) / 2 = 3.775 kg.
"""

import json
from pathlib import Path

import pandas as pd
import pytest
from sqlalchemy import create_engine, text

from penguin_etl.extract import REQUIRED_COLUMNS, ExtractError, extract_penguins
from penguin_etl.load import (
    ConfigError,
    database_url_from_env,
    load_summary_to_database,
    write_csv,
)
from penguin_etl.pipeline import main, run_pipeline
from penguin_etl.transform import (
    SUMMARY_COLUMNS,
    add_body_mass_kg,
    summarize_by_species_island,
    transform_penguins,
    validate_records,
)

TESTS_DIR = Path(__file__).resolve().parent
FIXTURES = TESTS_DIR / "fixtures"
REPO_ROOT = TESTS_DIR.parent
SAMPLE_CSV = FIXTURES / "sample_penguins.csv"


def make_records(rows: list[tuple[str, str, str]]) -> pd.DataFrame:
    """Build an extracted-records frame (all text) from (species, island, mass) tuples."""
    return pd.DataFrame(rows, columns=list(REQUIRED_COLUMNS), dtype=str)


# --------------------------------------------------------------------------
# 1. Extraction: a known input produces the expected records and fields.
# --------------------------------------------------------------------------


def test_extraction_sample_gives_10_records_with_required_fields_only():
    """The 10-row sample yields 10 records with exactly species, island, body_mass_g."""
    records = extract_penguins(SAMPLE_CSV)

    assert len(records) == 10
    assert list(records.columns) == ["species", "island", "body_mass_g"]
    assert records.iloc[0].to_dict() == {
        "species": "Adelie",
        "island": "Torgersen",
        "body_mass_g": "3750",
    }


def test_extraction_keeps_values_as_text_including_na_marker():
    """Extraction does not convert types: 'NA' and 'heavy' arrive unchanged as text."""
    records = extract_penguins(SAMPLE_CSV)

    assert records.loc[2, "body_mass_g"] == "NA"
    assert records.loc[6, "body_mass_g"] == "heavy"
    assert records.loc[9, "species"] == ""


def test_extraction_full_dataset_has_344_records():
    """The committed Palmer Penguins file has 344 penguins."""
    records = extract_penguins(REPO_ROOT / "data" / "penguins.csv")

    assert len(records) == 344


def test_extraction_missing_column_raises_clear_error(tmp_path):
    """A CSV without body_mass_g is refused with an error that names the column."""
    bad_csv = tmp_path / "no_mass.csv"
    bad_csv.write_text("species,island\nAdelie,Dream\n", encoding="utf-8")

    with pytest.raises(ExtractError, match="body_mass_g"):
        extract_penguins(bad_csv)


def test_extraction_missing_file_raises_file_not_found(tmp_path):
    """A path that does not exist raises FileNotFoundError naming the path."""
    with pytest.raises(FileNotFoundError, match="missing.csv"):
        extract_penguins(tmp_path / "missing.csv")


# --------------------------------------------------------------------------
# 2. Transformation: the transformations produce specific, correct values.
# --------------------------------------------------------------------------


def test_transformation_converts_grams_to_kilograms():
    """3750 g -> 3.75 kg and 5700 g -> 5.7 kg."""
    valid = pd.DataFrame(
        {"species": ["Adelie", "Gentoo"], "island": ["Dream", "Biscoe"], "body_mass_g": [3750.0, 5700.0]}
    )

    result = add_body_mass_kg(valid)

    assert result["body_mass_kg"].tolist() == [3.75, 5.7]


def test_transformation_text_mass_becomes_float():
    """Valid text masses (with stray spaces) are converted to float grams."""
    valid, rejected = validate_records(make_records([("Adelie", "Dream", " 4000 ")]))

    assert rejected.empty
    assert valid["body_mass_g"].dtype == float
    assert valid["body_mass_g"].tolist() == [4000.0]
    assert valid["species"].tolist() == ["Adelie"]


def test_transformation_summary_counts_and_mean_mass_per_group():
    """Two Adelie/Dream penguins (3.5, 4.0 kg) average 3.75; one Gentoo/Biscoe is 5.0."""
    penguins = pd.DataFrame(
        {
            "species": ["Gentoo", "Adelie", "Adelie"],
            "island": ["Biscoe", "Dream", "Dream"],
            "body_mass_kg": [5.0, 3.5, 4.0],
        }
    )

    summary = summarize_by_species_island(penguins)

    expected = pd.DataFrame(
        {
            "species": ["Adelie", "Gentoo"],
            "island": ["Dream", "Biscoe"],
            "penguin_count": [2, 1],
            "mean_body_mass_kg": [3.75, 5.0],
        }
    )
    pd.testing.assert_frame_equal(summary, expected)


def test_transformation_mean_is_rounded_to_three_decimals():
    """3.8, 3.8, 3.9 kg average 3.8333... and are saved as 3.833."""
    penguins = pd.DataFrame(
        {"species": ["Adelie"] * 3, "island": ["Dream"] * 3, "body_mass_kg": [3.8, 3.8, 3.9]}
    )

    summary = summarize_by_species_island(penguins)

    assert summary.loc[0, "mean_body_mass_kg"] == 3.833


def test_transformation_sample_summary_values():
    """The 10-row sample summarizes to 4 groups with hand-computed counts and means."""
    result = transform_penguins(extract_penguins(SAMPLE_CSV))

    assert result.valid_count == 6
    assert result.summary.to_dict("records") == [
        {"species": "Adelie", "island": "Biscoe", "penguin_count": 1, "mean_body_mass_kg": 3.4},
        {"species": "Adelie", "island": "Torgersen", "penguin_count": 2, "mean_body_mass_kg": 3.775},
        {"species": "Chinstrap", "island": "Dream", "penguin_count": 1, "mean_body_mass_kg": 3.5},
        {"species": "Gentoo", "island": "Biscoe", "penguin_count": 2, "mean_body_mass_kg": 5.1},
    ]


# --------------------------------------------------------------------------
# 3. Invalid or missing data: bad rows are rejected with a clear reason.
# --------------------------------------------------------------------------


def test_invalid_rows_are_rejected_with_specific_reasons():
    """Each kind of bad row is rejected with its reason; only the good row stays."""
    records = make_records(
        [
            ("Adelie", "Dream", "3700"),  # valid
            ("Adelie", "Dream", "NA"),  # missing mass
            ("Adelie", "Dream", ""),  # blank mass
            ("Adelie", "Dream", "heavy"),  # not a number
            ("Adelie", "Dream", "0"),  # not positive
            ("Adelie", "", "3700"),  # missing island
            ("NA", "Dream", "3700"),  # missing species
        ]
    )

    valid, rejected = validate_records(records)

    assert len(valid) == 1
    assert valid.loc[0, "body_mass_g"] == 3700.0
    assert rejected["rejection_reason"].tolist() == [
        "missing body_mass_g",
        "missing body_mass_g",
        "non-numeric body_mass_g",
        "non-positive body_mass_g",
        "missing island",
        "missing species",
    ]
    # Line numbers point back to the CSV file (header is line 1, first data row is line 2).
    assert rejected["source_line"].tolist() == [3, 4, 5, 6, 7, 8]


def test_invalid_missing_markers_are_case_insensitive():
    """'na', ' N/A ' and 'null' all count as missing; 'inf' is not a usable number."""
    records = make_records(
        [("Gentoo", "Biscoe", "na"), ("Gentoo", "Biscoe", " N/A "), ("Gentoo", "Biscoe", "null"),
         ("Gentoo", "Biscoe", "inf")]
    )

    valid, rejected = validate_records(records)

    assert valid.empty
    assert rejected["rejection_reason"].tolist() == ["missing body_mass_g"] * 3 + [
        "non-numeric body_mass_g"
    ]


def test_invalid_sample_rows_are_excluded_from_the_mean():
    """The sample's -3900 g Chinstrap is rejected, so Chinstrap/Dream is 3.5 kg, not -0.2."""
    result = transform_penguins(extract_penguins(SAMPLE_CSV))

    chinstrap = result.summary.query("species == 'Chinstrap'")
    assert chinstrap["penguin_count"].tolist() == [1]
    assert chinstrap["mean_body_mass_kg"].tolist() == [3.5]
    assert len(result.rejected) == 4


def test_invalid_all_rows_rejected_gives_empty_summary_with_header():
    """If every row is invalid, the summary is empty but keeps its columns."""
    result = transform_penguins(make_records([("Adelie", "Dream", "NA")]))

    assert result.summary.empty
    assert list(result.summary.columns) == SUMMARY_COLUMNS
    assert result.valid_count == 0


# --------------------------------------------------------------------------
# 4. Loading: the saved file / database contains the expected fields and values.
# --------------------------------------------------------------------------


def test_loading_csv_has_expected_header_and_rows(tmp_path):
    """write_csv saves the header and values exactly, with three decimals for kg."""
    summary = pd.DataFrame(
        {
            "species": ["Adelie", "Gentoo"],
            "island": ["Dream", "Biscoe"],
            "penguin_count": [2, 1],
            "mean_body_mass_kg": [3.75, 5.0],
        }
    )
    output_file = tmp_path / "nested" / "summary.csv"

    rows_written = write_csv(summary, output_file, float_format="%.3f")

    assert rows_written == 2
    assert output_file.read_text(encoding="utf-8").splitlines() == [
        "species,island,penguin_count,mean_body_mass_kg",
        "Adelie,Dream,2,3.750",
        "Gentoo,Biscoe,1,5.000",
    ]


def test_loading_database_table_contains_summary_and_rerun_replaces_rows(tmp_path):
    """The database load writes the summary rows; loading again does not duplicate them.

    SQLite stands in for MySQL here: the code uses SQLAlchemy, so the same
    table definition and statements run on both.
    """
    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}")
    summary = transform_penguins(extract_penguins(SAMPLE_CSV)).summary

    assert load_summary_to_database(summary, engine) == 4
    assert load_summary_to_database(summary, engine) == 4

    with engine.connect() as connection:
        rows = connection.execute(
            text(
                "SELECT species, island, penguin_count, mean_body_mass_kg "
                "FROM species_island_summary ORDER BY species, island"
            )
        ).all()
    engine.dispose()
    assert [tuple(row) for row in rows] == [
        ("Adelie", "Biscoe", 1, 3.4),
        ("Adelie", "Torgersen", 2, 3.775),
        ("Chinstrap", "Dream", 1, 3.5),
        ("Gentoo", "Biscoe", 2, 5.1),
    ]


def test_loading_database_is_skipped_without_dbhost():
    """No DBHOST means no database URL, so the optional MySQL load is skipped."""
    assert database_url_from_env({}) is None
    assert database_url_from_env({"DBHOST": "  "}) is None


def test_loading_database_url_is_built_from_environment_variables():
    """DBHOST/DBPORT/DBUSER/DBPASS/DBNAME become a mysql-connector URL."""
    url = database_url_from_env(
        {"DBHOST": "db", "DBPORT": "3307", "DBUSER": "penguin", "DBPASS": "secret", "DBNAME": "penguins"}
    )

    assert url.drivername == "mysql+mysqlconnector"
    assert (url.host, url.port, url.username, url.password, url.database) == (
        "db", 3307, "penguin", "secret", "penguins",
    )
    # The password must never be printed in logs.
    assert "secret" not in str(url)


def test_loading_database_incomplete_config_raises_clear_error():
    """DBHOST without DBPASS, or a non-numeric DBPORT, is a configuration error."""
    with pytest.raises(ConfigError, match="DBPASS"):
        database_url_from_env({"DBHOST": "db", "DBUSER": "penguin", "DBNAME": "penguins"})
    with pytest.raises(ConfigError, match="DBPORT"):
        database_url_from_env(
            {"DBHOST": "db", "DBPORT": "abc", "DBUSER": "u", "DBPASS": "p", "DBNAME": "n"}
        )


# --------------------------------------------------------------------------
# 5. Complete pipeline: extract -> transform -> load on fixed samples.
# --------------------------------------------------------------------------


def test_pipeline_sample_produces_expected_output_files(tmp_path):
    """The 10-row sample produces the expected summary, rejected rows, and metrics."""
    metrics = run_pipeline(SAMPLE_CSV, tmp_path)

    expected_summary = (FIXTURES / "expected_sample_summary.csv").read_text(encoding="utf-8")
    expected_rejected = (FIXTURES / "expected_sample_rejected.csv").read_text(encoding="utf-8")
    assert (tmp_path / "summary.csv").read_text(encoding="utf-8") == expected_summary
    assert (tmp_path / "rejected_records.csv").read_text(encoding="utf-8") == expected_rejected

    saved_metrics = json.loads((tmp_path / "metrics.json").read_text(encoding="utf-8"))
    assert saved_metrics == metrics.to_dict()
    assert saved_metrics["records_read"] == 10
    assert saved_metrics["records_valid"] == 6
    assert saved_metrics["records_rejected"] == 4
    assert saved_metrics["summary_rows_written"] == 4
    assert saved_metrics["rejection_reasons"] == {
        "missing body_mass_g": 1,
        "missing species": 1,
        "non-numeric body_mass_g": 1,
        "non-positive body_mass_g": 1,
    }
    assert saved_metrics["database_rows_written"] is None
    assert set(saved_metrics["stage_seconds"]) == {"extract", "transform", "load"}
    assert saved_metrics["elapsed_seconds"] >= 0


def test_pipeline_full_dataset_matches_committed_expected_output(tmp_path):
    """data/penguins.csv reproduces expected_output/summary.csv and rejected_records.csv."""
    metrics = run_pipeline(REPO_ROOT / "data" / "penguins.csv", tmp_path)

    for file_name in ("summary.csv", "rejected_records.csv"):
        expected = (REPO_ROOT / "expected_output" / file_name).read_text(encoding="utf-8")
        assert (tmp_path / file_name).read_text(encoding="utf-8") == expected
    assert (metrics.records_read, metrics.records_valid, metrics.records_rejected) == (344, 342, 2)
    assert metrics.summary_rows_written == 5


def test_pipeline_command_line_succeeds_and_fails_with_exit_codes(tmp_path, monkeypatch):
    """main() returns 0 on the sample and 1 (with no output) for a missing input file."""
    monkeypatch.delenv("DBHOST", raising=False)

    assert main(["--input", str(SAMPLE_CSV), "--output-dir", str(tmp_path / "ok")]) == 0
    assert (tmp_path / "ok" / "summary.csv").is_file()

    assert main(["--input", str(tmp_path / "nope.csv"), "--output-dir", str(tmp_path / "bad")]) == 1
    assert not (tmp_path / "bad").exists()
