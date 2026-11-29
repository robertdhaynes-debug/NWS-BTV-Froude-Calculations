# NWS-BTV-Froude-Calculations
Uses the RRFS and GFS to calculate Froude values along the Green Mountains.

## Run the forecast reports

Install the Python dependencies, then run the script from the repository root:

```sh
python -m pip install -r requirements.txt
python scripts/rrfs_froudecalc.py
```

The script selects the latest completed RRFS cycle and writes HTML reports to
`reports/`. To select a cycle or output directory, use `--cycle` and
`--output-dir`:

```sh
python scripts/rrfs_froudecalc.py --cycle "2026-11-29 06:00" --output-dir reports
```

Importing the module does not download model data or write reports. Call `run()`
when you want to perform the forecast:

```python
from scripts.rrfs_froudecalc import run

results = run(output_dir="reports")
```
