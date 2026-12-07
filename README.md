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

## Scheduled report generation

The `Generate Froude reports` GitHub Actions workflow runs at 05:00, 11:00,
17:00, and 23:00 UTC and can also be started manually from the Actions tab.
Each run generates the HTML reports and `latest.json` in `reports/`, commits
any changes back to the repository, and publishes the contents of `reports/`
with GitHub Pages. Runs are serialized, and the workflow rebases its report
commit if the branch advances before it can push. When your local `main` falls
behind these automated report commits, update it with
`git pull --rebase origin main`.

Set the repository's Pages source to **GitHub Actions** in Settings → Pages.
After the first successful deployment, the report index is available at:

`https://robertdhaynes-debug.github.io/NWS-BTV-Froude-Calculations/`

The RRFS Central Greens report is also available directly at:

`https://robertdhaynes-debug.github.io/NWS-BTV-Froude-Calculations/rrfs_hourly_central_greens.html`
