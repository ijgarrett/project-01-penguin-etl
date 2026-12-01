"""Draw assets/architecture.png and assets/architecture.svg.

The diagram is code so it can be updated together with the pipeline.
matplotlib is not a pipeline dependency; run this with:

    uv run --with matplotlib python docs/draw_architecture.py
"""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402  (backend must be chosen first)
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch  # noqa: E402

ASSETS = Path(__file__).resolve().parents[1] / "assets"

INK = "#1d3a4a"
ACCENT = "#1f6f78"
MUTED = "#4f6570"
BORDER = "#a9bcc3"
ARROW = "#5a6f7a"
CONTAINER_FILL = "#eaf3f5"
OPTIONAL_FILL = "#f6f4ee"
OPTIONAL_BORDER = "#b59f6b"
WHITE = "#ffffff"
SANS = "DejaVu Sans"
MONO = "DejaVu Sans Mono"


def box(ax, x0, y0, x1, y1, fill=WHITE, edge=BORDER, dashed=False, width=2.0, radius=0.18):
    """Draw a rounded rectangle from (x0, y0) to (x1, y1)."""
    ax.add_patch(
        FancyBboxPatch(
            (x0, y0), x1 - x0, y1 - y0,
            boxstyle=f"round,pad=0,rounding_size={radius}",
            facecolor=fill, edgecolor=edge, linewidth=width,
            linestyle=(0, (6, 4)) if dashed else "solid",
        )
    )


def text_lines(ax, x, y, lines, step=0.36, ha="left"):
    """Write lines top-down from (x, y); each line is (text, size, color, font, weight)."""
    for content, size, color, font, weight in lines:
        ax.text(x, y, content, fontsize=size, color=color, family=font, weight=weight,
                ha=ha, va="top")
        y -= step * size / 13


def arrow(ax, start, end, dashed=False, color=ARROW):
    """Draw a data-flow arrow from start to end."""
    ax.add_patch(
        FancyArrowPatch(
            start, end, arrowstyle="-|>", mutation_scale=22, linewidth=2.2, color=color,
            linestyle=(0, (5, 3)) if dashed else "solid", shrinkA=0, shrinkB=0,
        )
    )


def label(ax, x, y, content, ha="left", size=12.5, color=MUTED, font=SANS):
    """Write an arrow label."""
    ax.text(x, y, content, fontsize=size, color=color, family=font, ha=ha, va="center")


def heading(content, size=13, color=ACCENT):
    """Return a bold section-heading line for text_lines()."""
    return (content, size, color, SANS, "bold")


def body(content, size=12.5, color=INK, font=SANS):
    """Return a regular text line for text_lines()."""
    return (content, size, color, font, "normal")


def draw():
    """Lay out the full diagram and save it as PNG and SVG."""
    fig, ax = plt.subplots(figsize=(20, 13))
    ax.set_xlim(0, 20)
    ax.set_ylim(0, 13)
    ax.axis("off")
    fig.patch.set_facecolor(WHITE)

    ax.text(0.5, 12.75, "Palmer Penguins ETL pipeline", fontsize=30, weight="bold",
            color=INK, family=SANS, va="top")
    ax.text(0.5, 12.05, "Final architecture, version 1.0.0. Solid lines: every run.  "
            "Dashed lines: optional MySQL load (only when DBHOST is set).",
            fontsize=13, color=MUTED, family=SANS, va="top")

    # Host input file.
    box(ax, 0.5, 9.6, 6.9, 11.4)
    text_lines(ax, 0.8, 11.2, [
        heading("Input on host"),
        body("data/penguins.csv", size=17, font=MONO),
        body("Palmer Penguins CSV: 344 rows, 8 columns"),
        body("2 rows have NA body mass", color=MUTED),
    ], step=0.42)

    # Optional configuration from .env.
    box(ax, 13.4, 9.6, 19.7, 11.4, fill=OPTIONAL_FILL, edge=OPTIONAL_BORDER, dashed=True)
    text_lines(ax, 13.7, 11.2, [
        heading("Optional configuration on host", color=OPTIONAL_BORDER),
        body(".env  (from .env.example)", size=15, font=MONO),
        body("DBHOST  DBPORT  DBUSER  DBPASS  DBNAME", size=12, font=MONO),
        body("never in the image or in git", color=MUTED),
    ], step=0.42)

    # Pipeline container boundary.
    box(ax, 0.3, 3.3, 19.7, 8.9, fill=CONTAINER_FILL, edge=ARROW, dashed=True, width=2.2)
    ax.text(10.0, 8.73, "Docker container   penguin-etl:1.0.0", fontsize=17, weight="bold",
            color=ACCENT, family=SANS, ha="center", va="top")
    ax.text(10.0, 8.25, "python:3.13-slim  ·  runs as user app  ·  "
            "ENTRYPOINT python -m penguin_etl.pipeline  (pipeline.py)",
            fontsize=12, color=MUTED, family=SANS, ha="center", va="top")

    # Extract.
    box(ax, 0.8, 4.3, 5.6, 7.75)
    text_lines(ax, 1.05, 7.55, [
        ("Extract", 20, INK, SANS, "bold"),
        body("extract.py", size=11.5, color=MUTED, font=MONO),
        body("Read the CSV as text"),
        body("Fail fast if a required"),
        body("column is missing"),
        body("Keep species, island,"),
        body("body_mass_g", font=MONO),
    ], step=0.36)

    # Transform.
    box(ax, 7.2, 4.3, 12.75, 7.75)
    text_lines(ax, 7.45, 7.55, [
        ("Transform", 20, INK, SANS, "bold"),
        body("transform.py", size=11.5, color=MUTED, font=MONO),
        body("Trim text, convert mass to a number"),
        body("Reject missing or invalid rows, with"),
        body("   a reason (NA, non-numeric, ≤ 0 g, ...)"),
        body("Convert grams to kilograms"),
        body("Group by species and island"),
        body("Count penguins, mean mass (kg)"),
    ], step=0.36)

    # Load.
    box(ax, 14.35, 3.55, 19.2, 7.75)
    text_lines(ax, 14.6, 7.55, [
        ("Load", 20, INK, SANS, "bold"),
        body("load.py", size=11.5, color=MUTED, font=MONO),
        body("Write summary.csv"),
        body("Write rejected_records.csv"),
        body("Write metrics.json"),
        body("If DBHOST is set: replace", color=OPTIONAL_BORDER),
        body("the MySQL table in one", color=OPTIONAL_BORDER),
        body("transaction", color=OPTIONAL_BORDER),
    ], step=0.36)

    # Run metrics strip.
    box(ax, 0.8, 3.55, 12.75, 4.05, fill="#f7fbfc", radius=0.12)
    ax.text(1.05, 3.8, "Run metrics (metrics.py): records read / valid / rejected / written, "
            "seconds per stage + total → log, metrics.json",
            fontsize=11.5, color=INK, family=SANS, va="center")

    # Data flow inside the container.
    arrow(ax, (5.6, 6.0), (7.2, 6.0))
    label(ax, 6.4, 6.45, "344 records", ha="center")
    label(ax, 6.4, 6.15, "text table", ha="center", size=11.5)
    arrow(ax, (12.75, 6.0), (14.35, 6.0))
    label(ax, 13.55, 6.75, "5 summary", ha="center")
    label(ax, 13.55, 6.45, "rows +", ha="center")
    label(ax, 13.55, 5.6, "2 rejected", ha="center")
    label(ax, 13.55, 5.3, "rows", ha="center")

    # Input into the container.
    arrow(ax, (3.2, 9.6), (3.2, 7.75))
    label(ax, 3.4, 9.25, "CSV file · read-only bind mount → /app/data")

    # Environment variables into Load.
    arrow(ax, (16.8, 9.6), (16.8, 7.75), dashed=True, color=OPTIONAL_BORDER)
    label(ax, 16.6, 9.25, "environment variables", ha="right", color=OPTIONAL_BORDER)

    # Host output directory.
    box(ax, 6.2, 0.3, 13.0, 2.45)
    text_lines(ax, 6.5, 2.25, [
        heading("Output on host  (persists after the container exits)"),
        body("output/summary.csv", size=15, font=MONO),
        body("output/rejected_records.csv", size=12.5, font=MONO),
        body("output/metrics.json", size=12.5, font=MONO),
    ], step=0.4)
    arrow(ax, (15.0, 3.55), (13.0, 1.6))
    label(ax, 12.7, 2.9, "CSV + JSON files · writable bind mount ↔ /app/output", ha="right")

    # Optional MySQL service in its own container.
    box(ax, 14.35, 0.3, 19.7, 2.45, fill=OPTIONAL_FILL, edge=OPTIONAL_BORDER, dashed=True, width=2.2)
    text_lines(ax, 14.6, 2.25, [
        heading("Optional external service", color=OPTIONAL_BORDER),
        body("MySQL 8.4: compose service db", size=12.5),
        body("(its own container) or AWS RDS", size=12.5),
        body("table species_island_summary", size=12, font=MONO),
        body("data persists in volume mysql-data", size=11.5, color=MUTED),
    ], step=0.36)
    arrow(ax, (18.4, 3.55), (18.4, 2.45), dashed=True, color=OPTIONAL_BORDER)
    label(ax, 18.2, 3.05, "5 rows · SQLAlchemy", ha="right", color=OPTIONAL_BORDER, size=11.5)
    label(ax, 18.2, 2.75, "MySQL protocol, TCP 3306", ha="right", color=OPTIONAL_BORDER, size=11.5)

    for suffix in ("png", "svg"):
        fig.savefig(ASSETS / f"architecture.{suffix}", dpi=110, bbox_inches="tight",
                    facecolor=WHITE, metadata={"Date": None} if suffix == "svg" else None)
    plt.close(fig)


if __name__ == "__main__":
    draw()
