"""Load stage: save results to files and, optionally, to a MySQL database.

File outputs always run. The database load runs only when the environment
variable ``DBHOST`` is set; credentials come from ``DBUSER``, ``DBPASS``,
``DBNAME`` and, optionally, ``DBPORT`` (see ``.env.example``).
"""

import json
import logging
import os
from collections.abc import Mapping
from pathlib import Path

import pandas as pd
from sqlalchemy import Column, Integer, MetaData, Numeric, String, Table, func, select
from sqlalchemy.engine import URL, Engine
from sqlalchemy.exc import SQLAlchemyError

logger = logging.getLogger(__name__)

SUMMARY_TABLE = "species_island_summary"
DEFAULT_DB_PORT = 3306
REQUIRED_DB_VARIABLES = ("DBUSER", "DBPASS", "DBNAME")


class LoadError(Exception):
    """Raised when results cannot be written to their destination."""


class ConfigError(Exception):
    """Raised when the database environment variables are incomplete or invalid."""


def write_csv(frame: pd.DataFrame, output_path: str | Path, float_format: str | None = None) -> int:
    """Write ``frame`` to ``output_path`` as CSV without the index.

    Parent directories are created if needed. Returns the number of data rows
    written. Raises ``LoadError`` if the file cannot be written.
    """
    path = Path(output_path)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        frame.to_csv(path, index=False, float_format=float_format)
    except OSError as exc:
        raise LoadError(f"Could not write {path}: {exc}") from exc
    logger.info("Wrote %d rows to %s", len(frame), path)
    return len(frame)


def write_json(content: Mapping, output_path: str | Path) -> None:
    """Write ``content`` to ``output_path`` as indented JSON. Raises ``LoadError`` on failure."""
    path = Path(output_path)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(content, indent=2) + "\n", encoding="utf-8")
    except OSError as exc:
        raise LoadError(f"Could not write {path}: {exc}") from exc
    logger.info("Wrote %s", path)


def database_url_from_env(environ: Mapping[str, str] = os.environ) -> URL | None:
    """Build a MySQL connection URL from environment variables.

    Returns ``None`` when ``DBHOST`` is unset or empty, which means the
    database load is skipped. Raises ``ConfigError`` when ``DBHOST`` is set
    but another required variable is missing or ``DBPORT`` is not a number.
    """
    host = environ.get("DBHOST", "").strip()
    if not host:
        return None

    missing = [name for name in REQUIRED_DB_VARIABLES if not environ.get(name, "").strip()]
    if missing:
        raise ConfigError(f"DBHOST is set, but {', '.join(missing)} is not set")

    port_text = environ.get("DBPORT", "").strip() or str(DEFAULT_DB_PORT)
    try:
        port = int(port_text)
    except ValueError as exc:
        raise ConfigError(f"DBPORT must be a whole number, got {port_text!r}") from exc

    return URL.create(
        drivername="mysql+mysqlconnector",
        username=environ["DBUSER"].strip(),
        password=environ["DBPASS"],
        host=host,
        port=port,
        database=environ["DBNAME"].strip(),
    )


def _summary_table(metadata: MetaData, table_name: str) -> Table:
    """Describe the summary table; (species, island) is the primary key."""
    return Table(
        table_name,
        metadata,
        Column("species", String(32), primary_key=True),
        Column("island", String(32), primary_key=True),
        Column("penguin_count", Integer, nullable=False),
        # DECIMAL(6,3) stores the kilogram means exactly; floats come back in Python.
        Column("mean_body_mass_kg", Numeric(6, 3, asdecimal=False), nullable=False),
    )


def load_summary_to_database(
    summary: pd.DataFrame, engine: Engine, table_name: str = SUMMARY_TABLE
) -> int:
    """Replace the contents of the summary table with ``summary``.

    The table is created if it does not exist. The delete and the inserts run
    in one transaction, so a rerun never leaves duplicate or partial rows.
    Returns the number of rows in the table afterwards. Raises ``LoadError``
    if the database cannot be reached or the write fails.
    """
    metadata = MetaData()
    table = _summary_table(metadata, table_name)
    rows = [
        {
            "species": str(record.species),
            "island": str(record.island),
            "penguin_count": int(record.penguin_count),
            "mean_body_mass_kg": float(record.mean_body_mass_kg),
        }
        for record in summary.itertuples(index=False)
    ]

    try:
        metadata.create_all(engine)
        with engine.begin() as connection:
            connection.execute(table.delete())
            if rows:
                connection.execute(table.insert(), rows)
            row_count = connection.execute(select(func.count()).select_from(table)).scalar_one()
    except SQLAlchemyError as exc:
        raise LoadError(f"Database load into table {table_name} failed: {exc}") from exc

    logger.info(
        "Loaded %d rows into %s.%s on %s",
        row_count,
        engine.url.database,
        table_name,
        engine.url.host or "local database",
    )
    return row_count
