"""Penguin ETL: summarize Palmer Penguins body mass by species and island.

The package is split by stage so that each part can be tested on its own:

- ``extract``   reads the raw CSV and keeps the columns the pipeline needs
- ``transform`` validates records, converts units, and builds the summary
- ``load``      saves the results to CSV/JSON files and, optionally, MySQL
- ``metrics``   collects record counts and timings for each run
- ``pipeline``  wires the stages together and provides the command line
"""

__version__ = "1.0.0"
