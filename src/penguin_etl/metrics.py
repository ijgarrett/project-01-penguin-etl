"""Run metrics: record counts and elapsed time for one pipeline run."""

import time
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime


@dataclass
class RunMetrics:
    """Counts and timings collected while the pipeline runs.

    ``database_rows_written`` stays ``None`` when the optional database load
    is skipped. Times are in seconds; ``stage_seconds`` has one entry per stage.
    """

    input_file: str
    started_at_utc: str = field(
        default_factory=lambda: datetime.now(UTC).isoformat(timespec="seconds")
    )
    records_read: int = 0
    records_valid: int = 0
    records_rejected: int = 0
    rejection_reasons: dict[str, int] = field(default_factory=dict)
    summary_rows_written: int = 0
    database_rows_written: int | None = None
    stage_seconds: dict[str, float] = field(default_factory=dict)
    elapsed_seconds: float = 0.0

    @contextmanager
    def time_stage(self, stage_name: str):
        """Record how long the code inside the ``with`` block takes, under ``stage_name``."""
        start = time.perf_counter()
        try:
            yield
        finally:
            self.stage_seconds[stage_name] = round(time.perf_counter() - start, 4)

    def to_dict(self) -> dict:
        """Return the metrics as a JSON-serializable dictionary."""
        return asdict(self)
