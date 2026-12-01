# Palmer Penguins ETL pipeline

A containerized ETL pipeline that reads the Palmer Penguins CSV, rejects records with missing or invalid body mass, converts grams to kilograms, and saves the **penguin count and average body mass (kg) for each species and island**. One `docker run` command runs all three stages. Results are written to a host folder, so they remain after the container exits. Optionally, the summary is also loaded into MySQL.

DS 2022, Data Project 1, Fall 2026.

## Architecture

![Architecture: data/penguins.csv on the host is mounted read-only into the penguin-etl container, where Extract, Transform, and Load run; Load writes summary.csv, rejected_records.csv, and metrics.json to the mounted output folder and, when DBHOST is set, loads the summary into an optional MySQL container](assets/architecture.png)

| Stage | Module | Responsibility |
|---|---|---|
| Extract | [`extract.py`](src/penguin_etl/extract.py) | Read the CSV as text, stop with a clear error if `species`, `island`, or `body_mass_g` is missing, and keep only those three columns |
| Transform | [`transform.py`](src/penguin_etl/transform.py) | Trim text and convert `body_mass_g` to a number; reject rows with a missing species or island, or a missing, non-numeric, or non-positive mass, recording a reason; convert g → kg; group by species and island; count penguins and average mass, rounded to 3 decimals |
| Load | [`load.py`](src/penguin_etl/load.py) | Write `summary.csv`, `rejected_records.csv`, and `metrics.json`; if `DBHOST` is set, replace the MySQL table `species_island_summary` in one transaction |
| Orchestration | [`pipeline.py`](src/penguin_etl/pipeline.py), [`metrics.py`](src/penguin_etl/metrics.py) | Command line, logging, error handling (exit status 1 on failure), and run metrics |

The diagram is generated from [`docs/draw_architecture.py`](docs/draw_architecture.py) (SVG version: [`assets/architecture.svg`](assets/architecture.svg)). The first sketch, drawn before coding, is [`assets/architecture-initial-sketch.png`](assets/architecture-initial-sketch.png). The final design keeps its three stages and adds the rejected-records file, run metrics, and the optional MySQL load.

## Data source

[`data/penguins.csv`](data/penguins.csv) is the `penguins` dataset from the **palmerpenguins** package: 344 penguins (Adelie, Chinstrap, Gentoo) from three islands in the Palmer Archipelago, Antarctica, 2007–2009, with 8 columns. Two rows have no measurements (`NA`). The file is a fixed copy, so the pipeline needs no download or account.

- Download: <https://raw.githubusercontent.com/allisonhorst/palmerpenguins/main/inst/extdata/penguins.csv>
- Dataset page: <https://allisonhorst.github.io/palmerpenguins/>

## Requirements

Only **Docker** (Docker Desktop, Rancher Desktop, or Docker Engine). Python and every package are inside the image. Run all commands from the top directory of the repository.

## Build

```bash
docker build -t penguin-etl:1.0.0 .
```

## Run the pipeline

```bash
docker run --rm -v "$(pwd)/data:/app/data:ro" -v "$(pwd)/output:/app/output" penguin-etl:1.0.0
```

- `-v "$(pwd)/data:/app/data:ro"` mounts the input folder **read-only**.
- `-v "$(pwd)/output:/app/output"` mounts the output folder **writable**. The results stay in `./output/` after the container exits and `--rm` removes it.
- In Windows PowerShell, write `${PWD}` instead of `$(pwd)`.

The published image runs the same way, with no build (see [Extra credit](#extra-credit)):

```bash
docker run --rm -v "$(pwd)/data:/app/data:ro" -v "$(pwd)/output:/app/output" ghcr.io/ijgarrett/penguin-etl:1.0.0
```

The image also contains the sample file, so `docker run --rm -v "$(pwd)/output:/app/output" penguin-etl:1.0.0` works without the data mount. To process another file in the same format, put it in `data/` and append `--input data/OTHER.csv`. `--help` lists all options.

## Output

The output goes to `output/` on the host. That folder is mounted at `/app/output` in the container and is ignored by git. A copy of the expected result for the sample is committed in [`expected_output/`](expected_output/).

| File | Content |
|---|---|
| `output/summary.csv` | One row per species and island: `species, island, penguin_count, mean_body_mass_kg` |
| `output/rejected_records.csv` | Each rejected input row with its CSV line number and the reason |
| `output/metrics.json` | Records read, valid, rejected (by reason), and written; seconds per stage and in total |

Expected `output/summary.csv` for `data/penguins.csv` (342 of 344 records are valid; the 2 rows with `NA` body mass on lines 5 and 273 are rejected):

| species | island | penguin_count | mean_body_mass_kg |
|---|---|---:|---:|
| Adelie | Biscoe | 44 | 3.710 |
| Adelie | Dream | 56 | 3.688 |
| Adelie | Torgersen | 51 | 3.706 |
| Chinstrap | Dream | 68 | 3.733 |
| Gentoo | Biscoe | 123 | 5.076 |

The container log ends with the run metrics:

```text
INFO penguin_etl: Run metrics: read=344 valid=342 rejected=2 summary_rows_written=5 database_rows_written=skipped elapsed=0.021s
INFO penguin_etl: Stage timings: extract=0.003s, transform=0.014s, load=0.004s
```

## Run the tests

```bash
docker run --rm --entrypoint pytest penguin-etl:1.0.0
```

pytest runs the 22 tests in [`tests/test_etl.py`](tests/test_etl.py) inside the container. It prints `PASSED`/`FAILED` for each test and exits with status 1 if any test fails ([`results/docker-test-failure-check.txt`](results/docker-test-failure-check.txt) shows that check). The tests use the fixed 10-row sample [`tests/fixtures/sample_penguins.csv`](tests/fixtures/sample_penguins.csv), which has 6 valid rows and 4 invalid ones, with hand-computed expected results in `tests/fixtures/`:

| Required case | Tests | Example assertion |
|---|---|---|
| Extraction | `test_extraction_*` (5) | The sample gives 10 records with exactly `species, island, body_mass_g`; a file without `body_mass_g` raises an error naming it |
| Transformation | `test_transformation_*` (5) | 3750 g → 3.75 kg; Adelie/Torgersen (3750 g, 3800 g) → count 2, mean 3.775 kg; 3.8333 → 3.833 |
| Invalid or missing data | `test_invalid_*` (4) | `NA`, blank, `heavy`, `0`, a missing island, and a missing species are each rejected with their reason; a −3900 g row is excluded from the mean |
| Loading | `test_loading_*` (5) | `summary.csv` has the exact header and rows; the database table holds the 4 expected rows, also after a second load; DB settings come from env vars |
| Complete pipeline | `test_pipeline_*` (3) | The sample produces exactly the expected `summary.csv`, `rejected_records.csv`, and metrics; `data/penguins.csv` reproduces `expected_output/`; exit status 0 on success, 1 for a missing input |

## Configuration

| Setting | Default | Purpose |
|---|---|---|
| `--input PATH` | `data/penguins.csv` | Input CSV (needs the columns `species`, `island`, `body_mass_g`) |
| `--output-dir PATH` | `output` | Folder for the three output files |
| `--log-level LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, or `ERROR` |
| `DBHOST` | not set | If set, the summary is also loaded into MySQL; if not set, that load is skipped |
| `DBPORT`, `DBUSER`, `DBPASS`, `DBNAME` | `3306`, none, none, none | MySQL connection; required when `DBHOST` is set |

The default run needs no configuration. The environment variables are only for the optional MySQL load. Copy [`.env.example`](.env.example) to `.env` and change the passwords. `.env` is excluded from git and from the image.

### Optional: load into MySQL

[`compose.yaml`](compose.yaml) starts MySQL 8.4 in a second container and runs the pipeline against it:

```bash
cp .env.example .env                    # then change both passwords
docker compose run --rm --build etl
docker compose exec db sh -c 'mysql -u"$MYSQL_USER" -p"$MYSQL_PASSWORD" "$MYSQL_DATABASE" -e "SELECT * FROM species_island_summary"'
docker compose down                     # add -v to delete the MySQL data volume
```

To use another MySQL server, such as the Class 04 RDS instance, set its host and credentials in `.env` and add `--env-file .env` to the `docker run` command above.

## Extra credit

| Item | Status | Evidence |
|---|---|---|
| Run metrics (read, rejected, written, elapsed time) | Done | [`results/docker-run.txt`](results/docker-run.txt), [`expected_output/metrics.json`](expected_output/metrics.json) |
| Load into MySQL with credentials from env vars and `.env.example` | Done | [`results/compose-mysql-run.txt`](results/compose-mysql-run.txt), [`results/mysql-query.txt`](results/mysql-query.txt) |
| Image `ghcr.io/ijgarrett/penguin-etl:1.0.0` on GitHub Container Registry ([public package](https://github.com/users/ijgarrett/packages/container/package/penguin-etl)) | Done | [`results/ghcr-image.txt`](results/ghcr-image.txt), [`results/ghcr-run.txt`](results/ghcr-run.txt) (run while logged out, with no local image) |
| Cloud run on an EC2 instance | Not attempted (extra credit is capped at 15; steps kept in the guide) | — |

The steps for every item are in [`docs/EXTRA_CREDIT.md`](docs/EXTRA_CREDIT.md).

## Evidence of local runs

[`results/`](results/) holds the saved output of the commands above: [`docker-build.txt`](results/docker-build.txt), [`docker-run.txt`](results/docker-run.txt) (pipeline run and output listed after the container exited), [`docker-test.txt`](results/docker-test.txt) (22 passed), [`docker-test-failure-check.txt`](results/docker-test-failure-check.txt), [`compose-mysql-run.txt`](results/compose-mysql-run.txt), [`mysql-query.txt`](results/mysql-query.txt), [`metrics-with-mysql.json`](results/metrics-with-mysql.json), [`ghcr-image.txt`](results/ghcr-image.txt) (registry name, digest, platform), and [`ghcr-run.txt`](results/ghcr-run.txt) (run of the published image).

## Repository layout

```text
src/penguin_etl/       pipeline code: extract.py, transform.py, load.py, metrics.py, pipeline.py
tests/                 test_etl.py and fixtures/ (small fixed input and expected outputs)
data/penguins.csv      sample input (mounted read-only)
expected_output/       expected result of a run on data/penguins.csv
output/                run output (mounted writable; contents ignored by git)
assets/                architecture diagram (final and initial sketch)
docs/                  extra-credit guide and the diagram script
scripts/               EC2 user-data and evidence scripts
results/               saved evidence of builds, runs, and tests
Dockerfile, .dockerignore, compose.yaml, pyproject.toml, uv.lock, .env.example
```

## Local development (optional)

Not needed to run the project. With [uv](https://docs.astral.sh/uv/) installed:

```bash
uv sync
uv run pytest
PYTHONPATH=src uv run python -m penguin_etl.pipeline
uv run --with matplotlib python docs/draw_architecture.py   # redraw the diagram
```

## Troubleshooting

- **`PermissionError` writing to `/app/output` (Linux hosts).** The container runs as the non-root user `app` (UID 1000). If your host user has another UID, add `--user "$(id -u):$(id -g)"` after `docker run`.
- **`Input file not found: data/penguins.csv`.** Run the command from the top directory of the repository so that `$(pwd)/data` exists.
- **`DBHOST is set, but ... is not set`.** Set all of `DBUSER`, `DBPASS`, and `DBNAME`, or leave `DBHOST` empty to skip the MySQL load.

## Credits and license

- **Data:** Horst AM, Hill AP, Gorman KB (2020). *palmerpenguins: Palmer Archipelago (Antarctica) penguin data.* R package version 0.1.0. <https://allisonhorst.github.io/palmerpenguins/>. doi:[10.5281/zenodo.3960218](https://doi.org/10.5281/zenodo.3960218). Data collected by Dr. Kristen Gorman and the Palmer Station Long Term Ecological Research (LTER) Program, released under [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/).
- **Software:** [pandas](https://pandas.pydata.org/), [SQLAlchemy](https://www.sqlalchemy.org/), [MySQL Connector/Python](https://dev.mysql.com/doc/connector-python/en/), [pytest](https://pytest.org/), [uv](https://docs.astral.sh/uv/), the [python](https://hub.docker.com/_/python) and [mysql](https://hub.docker.com/_/mysql) Docker images, and [matplotlib](https://matplotlib.org/) for the diagram.
- **Course materials:** the `Dockerfile` follows the pattern from DS 2022 Lab 09, and the MySQL variable names follow Class 04.
- **AI assistance:** developed with help from Claude Code (Anthropic).
- **License:** code under the [MIT License](LICENSE); the data is CC0.
