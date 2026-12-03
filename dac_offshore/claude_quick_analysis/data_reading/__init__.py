"""
Reading the optimization_results.h5 files of a results folder into tables (see extract.py).

- runs.py: finds the runs and parses the case names
- h5_reader.py: reads one h5 file in a single pass, only the datasets needed
- tsa_hours.py: expands typical-day series to 8760 h
- inputs.py: model inputs that aren't in the h5 files (generic production profiles)
- extract.py: reads all runs in parallel (with a local cache) and writes the tables
"""
