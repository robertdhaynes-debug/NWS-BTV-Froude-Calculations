"""Calculate Green Mountain Froude forecasts from RRFS and GFS data."""

from __future__ import annotations

import argparse
import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

LOGGER = logging.getLogger(__name__)

SECTORS = {
    "Northern_Greens": {"LAT_MIN": 44.4, "LAT_MAX": 45.0, "LON_MIN": -72.9, "LON_MAX": -72.5},
    "Central_Greens": {"LAT_MIN": 44.0, "LAT_MAX": 44.4, "LON_MIN": -73.0, "LON_MAX": -72.75},
    "Southern_Greens": {"LAT_MIN": 43.3, "LAT_MAX": 44.0, "LON_MIN": -73.05, "LON_MAX": -72.70},
}
BARRIER_HEIGHT_M = 1070.0
ORTHOGONAL_DIR_DEG = 270.0
FALLBACK_CYCLE = "2026-11-15 12:00"

MODEL_CONFIGS = {
    "rrfs": {
        "name": "RRFS_3km",
        "report_prefix": "rrfs_hourly",
        "model": "rrfs",
        "product": "prslev",
        "qpf_product": "2dfld",
        "qpf_search": ":APCP:",
        "hours": range(0, 61),
        "levels": [925, 900, 875, 850],
        "search": ":(UGRD|VGRD|TMP|RH|HGT):(925|900|875|850|700) mb",
    },
    "gfs": {
        "name": "GFS_0p25",
        "report_prefix": "gfs_extended",
        "model": "gfs",
        "product": "pgrb2.0p25",
        "qpf_product": None,
        "qpf_search": ":APCP:surface",
        "hours": range(0, 85, 3),
        "levels": [925, 900, 850],
        "search": ":(UGRD|VGRD|TMP|RH|HGT):(925|900|850|700) mb",
    },
}


def find_latest_completed_cycle() -> str:
    """Return the latest RRFS cycle with available F00 and F60 data."""
    from herbie import Herbie

    now_utc = datetime.now(timezone.utc)
    candidate_hour = (now_utc.hour // 6) * 6
    candidate_time = now_utc.replace(
        hour=candidate_hour, minute=0, second=0, microsecond=0
    )

    for offset in range(6):
        check_cycle = candidate_time - timedelta(hours=offset * 6)
        cycle_str = check_cycle.strftime("%Y-%m-%d %H:%M")
        try:
            for forecast_hour in (0, 60):
                run = Herbie(
                    cycle_str,
                    model="rrfs",
                    product="prslev",
                    fxx=forecast_hour,
                    priority="aws",
                )
                _ = run.index_as_dataframe
        except Exception as exc:
            LOGGER.debug("RRFS cycle %s is not complete: %s", cycle_str, exc)
            continue

        LOGGER.info("Found completed RRFS cycle: %s UTC", cycle_str)
        return cycle_str

    LOGGER.warning("No completed RRFS cycle found; using %s", FALLBACK_CYCLE)
    return FALLBACK_CYCLE


def format_ddff_to_standard(ddff_str: str) -> str:
    """Format a direction/speed string with a three-digit direction."""
    try:
        if len(ddff_str) >= 5:
            wind_direction = int(ddff_str[:-2])
            wind_speed = ddff_str[-2:]
            rounded_direction = int(round(wind_direction / 10.0) * 10)
            if rounded_direction >= 360 or rounded_direction == 0:
                rounded_direction = 360
            return f"{rounded_direction // 10:02d}{wind_speed}"
    except ValueError:
        LOGGER.warning("Could not format DDFF value %r", ddff_str)
    return ddff_str


def generate_sector_html(
    results_list: list[dict[str, Any]],
    model_name: str,
    sector_display_name: str,
    cycle_str: str,
    output_filename: str | Path,
) -> Path:
    """Write an HTML report for one model and sector."""
    import pandas as pd

    output_path = Path(output_filename)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    frame = pd.DataFrame(results_list)

    if "DDFF" in frame.columns:
        frame["DDFF"] = frame["DDFF"].apply(
            lambda value: format_ddff_to_standard(str(value))
            if len(str(value)) >= 5
            else str(value)
        )

    total_qpf = 0.0
    if "QPF_(in)" in frame.columns:
        total_qpf = (
            pd.to_numeric(frame["QPF_(in)"], errors="coerce").fillna(0.0).sum()
        )

    html = f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <title>{model_name} Froude Number - {sector_display_name}</title>
    <style>
        body {{ font-family: monospace; background-color: #f7f9fa; color: #111; padding: 20px; }}
        pre {{ background: #fff; border: 1px solid #ccc; padding: 15px; border-radius: 4px; overflow-x: auto; }}
        .header {{ font-weight: bold; margin-bottom: 10px; }}
        .summary-box {{ background-color: #e6f7ff; border: 1px solid #91d5ff; padding: 12px; border-radius: 4px; font-weight: bold; margin: 15px 0; font-size: 1.1em; }}
        .legend {{ margin-top: 20px; border-top: 1px dashed #aaa; padding-top: 10px; font-size: 0.9em; }}
    </style>
</head>
<body>
    <div class="header">
        Model Run: {model_name} ({cycle_str}Z) - Sector: {sector_display_name}<br>
        Using 925mb to 850mb layer, assuming Greens are orthogonal to 90/270 degree winds
    </div>
    <pre>{frame.to_string(index=False)}</pre>
    <div class="summary-box">
        Sector total areal avg QPF: {total_qpf:.2f} inches.
    </div>
    <div class="legend">
        <strong>Legend:</strong><br>
        Froude &lt; 0.5: subcritical and blocked; upslope precipitation can favor the Champlain Valley and western slopes.<br>
        Froude 0.5-1: slow or blocked flow; upslope precipitation favors slopes immediately upwind of the crest.<br>
        Froude 1-2: critical flow; mountain waves and downslope winds are possible.<br>
        Froude &gt; 2: supercritical and unblocked; persistent upslope snow is less favored.<br><br>
        RH 925-850 mb &gt; 90% supports upslope precipitation; 700 mb RH &gt; 70% favors upslope snow,<br>
        and 700 mb RH &gt; 90% can support greater upslope snow amounts.<br><br>
        Westerly upslope snow ratios from 850 mb temperature: above -11 C: 10-15:1;<br>
        -11 to -15 C: 25-35:1; below -15 C: 15-20:1.<br>
        DDFF is wind direction (rounded to the nearest 10 degrees) and speed in knots.
    </div>
</body>
</html>
"""
    output_path.write_text(html, encoding="utf-8")
    LOGGER.info("Wrote report: %s", output_path)
    return output_path


def generate_combined_results(
    sector_dict: dict[str, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    """Average each forecast hour across sectors."""
    import numpy as np

    sectors = list(sector_dict)
    if not sectors or not sector_dict[sectors[0]]:
        return []

    combined = []
    for index, reference_row in enumerate(sector_dict[sectors[0]]):
        rows = [sector_dict[sector][index] for sector in sectors]
        combined.append(
            {
                "Day": reference_row["Day"],
                "Date": reference_row["Date"],
                "Time": reference_row["Time"],
                "Frd#": f"{np.mean([float(row['Frd#']) for row in rows]):.2f}",
                "DDFF": reference_row["DDFF"],
                "RH%": f"{int(np.mean([float(row['RH%']) for row in rows])):d}",
                "700_RH%": f"{int(np.mean([float(row['700_RH%']) for row in rows])):d}",
                "850T_(C)": f"{np.mean([float(row['850T_(C)']) for row in rows]):.1f}",
                "QPF_(in)": f"{np.mean([float(row['QPF_(in)']) for row in rows]):.2f}",
            }
        )
    return combined


def _process_model(
    cycle: str,
    output_results: dict[str, list[dict[str, Any]]],
    config: dict[str, Any],
) -> None:
    """Fetch one model's forecast hours and calculate sector results."""
    import numpy as np
    import pandas as pd
    import metpy.calc as mpcalc
    from herbie import Herbie
    from metpy.units import units

    LOGGER.info("Processing %s forecasts", config["name"])
    for forecast_hour in config["hours"]:
        try:
            run = Herbie(
                cycle,
                model=config["model"],
                product=config["product"],
                fxx=forecast_hour,
                verbose=False,
            )
            pressure_data = run.xarray(config["search"], verbose=False)
            latitude_key = (
                "latitude" if "latitude" in pressure_data.variables else "lat"
            )
            longitude_key = (
                "longitude" if "longitude" in pressure_data.variables else "lon"
            )

            qpf_data = None
            if forecast_hour > 0:
                try:
                    if config["qpf_product"] is None:
                        qpf_data = run.xarray(config["qpf_search"], verbose=False)
                    else:
                        qpf_run = Herbie(
                            cycle,
                            model=config["model"],
                            product=config["qpf_product"],
                            fxx=forecast_hour,
                            verbose=False,
                        )
                        qpf_data = qpf_run.xarray(
                            config["qpf_search"], verbose=False
                        )
                except Exception:
                    LOGGER.warning(
                        "%s QPF unavailable at forecast hour %s",
                        config["name"],
                        forecast_hour,
                        exc_info=True,
                    )

            level_dimension = next(
                (
                    dimension
                    for dimension in ("isobaricInhPa", "isobaric", "level")
                    if dimension in pressure_data.dims
                    or dimension in pressure_data.coords
                ),
                None,
            )
            if level_dimension is None:
                raise ValueError("Could not find pressure-level coordinate")

            profile_levels = config["levels"]
            for sector_name, bounds in SECTORS.items():
                mask = (
                    (pressure_data[latitude_key] >= bounds["LAT_MIN"])
                    & (pressure_data[latitude_key] <= bounds["LAT_MAX"])
                    & (pressure_data[longitude_key] >= 360 + bounds["LON_MIN"])
                    & (pressure_data[longitude_key] <= 360 + bounds["LON_MAX"])
                )
                mean_dimensions = (
                    ["x", "y"]
                    if "x" in pressure_data.dims
                    else [longitude_key, latitude_key]
                )
                subset = pressure_data.where(mask, drop=True).mean(dim=mean_dimensions)

                qpf_value = 0.0
                if qpf_data is not None:
                    qpf_latitude = (
                        "latitude" if "latitude" in qpf_data.variables else "lat"
                    )
                    qpf_longitude = (
                        "longitude" if "longitude" in qpf_data.variables else "lon"
                    )
                    qpf_mask = (
                        (qpf_data[qpf_latitude] >= bounds["LAT_MIN"])
                        & (qpf_data[qpf_latitude] <= bounds["LAT_MAX"])
                        & (qpf_data[qpf_longitude] >= 360 + bounds["LON_MIN"])
                        & (qpf_data[qpf_longitude] <= 360 + bounds["LON_MAX"])
                    )
                    precipitation_variable = next(
                        (
                            name
                            for name in ("tp", "apcp", "APCP")
                            if name in qpf_data.variables
                        ),
                        None,
                    )
                    if precipitation_variable:
                        qpf_value = (
                            float(
                                qpf_data[precipitation_variable]
                                .where(qpf_mask, drop=True)
                                .mean()
                                .values
                            )
                            / 25.4
                        )

                mean_rh = np.mean(
                    [
                        float(subset["r"].sel({level_dimension: level}).values)
                        for level in profile_levels
                    ]
                )
                rh700 = float(
                    subset["r"].sel({level_dimension: 700}).values
                )
                t850 = (
                    subset["t"].sel({level_dimension: 850}).values * units.kelvin
                ).to("degC")

                u_values = (
                    np.array(
                        [
                            float(subset["u"].sel({level_dimension: level}).values)
                            for level in profile_levels
                        ]
                    )
                    * units("m/s")
                )
                v_values = (
                    np.array(
                        [
                            float(subset["v"].sel({level_dimension: level}).values)
                            for level in profile_levels
                        ]
                    )
                    * units("m/s")
                )
                wind_direction = mpcalc.wind_direction(
                    np.mean(u_values), np.mean(v_values)
                )
                wind_speed = mpcalc.wind_speed(
                    np.mean(u_values), np.mean(v_values)
                )
                orthogonal_wind = abs(
                    wind_speed.magnitude
                    * np.cos(
                        np.radians(wind_direction.magnitude - ORTHOGONAL_DIR_DEG)
                    )
                )

                potential_temperatures = [
                    mpcalc.potential_temperature(
                        level * units.hPa,
                        float(subset["t"].sel({level_dimension: level}).values)
                        * units.kelvin,
                    ).magnitude
                    for level in profile_levels
                ]
                heights = [
                    float(subset["gh"].sel({level_dimension: level}).values)
                    for level in profile_levels
                ]
                lapse_rate = np.polyfit(heights, potential_temperatures, 1)[0]
                buoyancy_frequency = np.sqrt(
                    max(
                        (9.81 / np.mean(potential_temperatures)) * lapse_rate,
                        1e-6,
                    )
                )
                froude_number = orthogonal_wind / (
                    buoyancy_frequency * BARRIER_HEIGHT_M
                )

                valid_time = pd.to_datetime(pressure_data.time.values) + pd.Timedelta(
                    hours=forecast_hour
                )
                direction_tens = min(
                    int(round(int(wind_direction.magnitude) / 10.0) * 10) // 10,
                    36,
                )
                output_results[sector_name].append(
                    {
                        "Day": valid_time.strftime("%a"),
                        "Date": valid_time.strftime("%m/%d"),
                        "Time": valid_time.strftime("%H") + "Z",
                        "Frd#": f"{froude_number:.2f}",
                        "DDFF": (
                            f"{direction_tens:02d}"
                            f"{int(wind_speed.to('kt').magnitude):02d}"
                        ),
                        "RH%": f"{int(mean_rh):d}",
                        "700_RH%": f"{int(rh700):d}",
                        "850T_(C)": f"{t850.magnitude:.1f}",
                        "QPF_(in)": f"{qpf_value:.2f}",
                    }
                )
        except Exception:
            LOGGER.exception(
                "%s forecast hour %s failed",
                config["name"],
                forecast_hour,
            )


def run(
    cycle: str | None = None,
    output_dir: str | Path = "reports",
) -> dict[str, dict[str, list[dict[str, Any]]]]:
    """Calculate forecasts and write sector and combined HTML reports.

    This function performs network access and writes report files. Importing the
    module alone does neither.
    """
    selected_cycle = cycle or find_latest_completed_cycle()
    report_dir = Path(output_dir)
    report_dir.mkdir(parents=True, exist_ok=True)
    LOGGER.info("Processing cycle %s UTC", selected_cycle)

    results = {
        model_key: {sector: [] for sector in SECTORS}
        for model_key in MODEL_CONFIGS
    }
    for model_key, config in MODEL_CONFIGS.items():
        _process_model(selected_cycle, results[model_key], config)

    for model_key, config in MODEL_CONFIGS.items():
        model_results = results[model_key]
        for sector_name, sector_results in model_results.items():
            generate_sector_html(
                sector_results,
                config["name"],
                sector_name.replace("_", " "),
                selected_cycle,
                report_dir
                / f"{config['report_prefix']}_{sector_name.lower()}.html",
            )

        combined = generate_combined_results(model_results)
        if combined:
            generate_sector_html(
                combined,
                config["name"],
                "Combined Greens",
                selected_cycle,
                report_dir / f"{config['report_prefix']}_combined_greens.html",
            )

    published_results = {
        model_key: {
            **model_results,
            "Combined_Greens": generate_combined_results(model_results),
        }
        for model_key, model_results in results.items()
    }
    data = {
        "cycle": selected_cycle,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "models": published_results,
    }
    data_path = report_dir / "latest.json"
    data_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    LOGGER.info("Wrote data feed: %s", data_path)

    return results


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate RRFS and GFS Green Mountain Froude reports."
    )
    parser.add_argument(
        "--cycle",
        help="Model cycle in 'YYYY-MM-DD HH:MM' UTC format; defaults to latest complete RRFS cycle.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("reports"),
        help="Directory for generated HTML reports (default: reports).",
    )
    arguments = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    run(cycle=arguments.cycle, output_dir=arguments.output_dir)


if __name__ == "__main__":
    main()
