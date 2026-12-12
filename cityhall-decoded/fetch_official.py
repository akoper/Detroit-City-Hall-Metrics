"""Pull Detroit metrics from official, keyless public APIs into raw/official.json.

Sources:
  - BLS Local Area Unemployment Statistics (Detroit city + U.S.)
  - FBI Crime Data Explorer (Detroit Police Department, Michigan, U.S.)
  - NAEP Trial Urban District Assessment (Detroit Public Schools vs. national public)
  - Zillow Home Value Index (Detroit city)

Run:
    uv run cityhall-decoded/fetch_official.py              # every source
    uv run cityhall-decoded/fetch_official.py fbi census   # only some
"""

from __future__ import annotations

import csv
import io
import json
import os
import re
import sys
import time
from collections import defaultdict
from pathlib import Path

import httpx
from dotenv import find_dotenv, load_dotenv

RAW = Path(__file__).parent / "raw"
FIRST_YEAR = 2005
LAST_FULL_YEAR = 2025
FBI_ORI = "MI8234900"  # Detroit Police Department
# Free personal key at https://api.data.gov/signup/ ; the shared DEMO_KEY is rate-limited.
FBI_KEY_ENV = "FBI_API_KEY"


def cached_get(name: str, url: str, params: dict, attempts: int = 5) -> dict:
    """GET JSON once and keep it in raw/; retries politely on 429 rate limits."""
    path = RAW / f"{name}.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    for attempt in range(attempts):
        r = httpx.get(url, params=params, timeout=120)
        if r.status_code != 429 or attempt == attempts - 1:
            break
        wait = 60 * (attempt + 1)
        print(f"  rate-limited, waiting {wait}s...", flush=True)
        time.sleep(wait)
    r.raise_for_status()
    path.write_text(r.text, encoding="utf-8")
    return r.json()


def bls() -> dict:
    series = {
        "LAUCT262200000000003": "detroit_unemployment_rate",
        "LAUCT262200000000005": "detroit_employed_residents",
        "LNU04000000": "us_unemployment_rate",
        "CUUR0000SA0": "cpi_u",  # to express dollar figures in today's dollars
    }
    monthly: dict[str, dict[int, list[float]]] = {name: defaultdict(list) for name in series.values()}
    for start in range(FIRST_YEAR, LAST_FULL_YEAR + 1, 10):
        end = min(start + 9, LAST_FULL_YEAR)
        r = httpx.post(
            "https://api.bls.gov/publicAPI/v1/timeseries/data/",
            json={"seriesid": list(series), "startyear": str(start), "endyear": str(end)},
            timeout=60,
        )
        r.raise_for_status()
        body = r.json()
        if body["status"] != "REQUEST_SUCCEEDED":
            raise RuntimeError(body["message"])
        for s in body["Results"]["series"]:
            for row in s["data"]:
                if row["period"].startswith("M") and row["period"] != "M13" and row["value"] != "-":
                    monthly[series[s["seriesID"]]][int(row["year"])].append(float(row["value"]))
    # Annual average of the monthly values. BLS published no October 2025 figures (federal
    # shutdown), so a year with at least 11 months counts.
    return {
        name: {y: round(sum(v) / len(v), 0 if "employed" in name else 1) for y, v in sorted(years.items()) if len(v) >= 11}
        for name, years in monthly.items()
    }


ACS_VARS = {
    "B01003_001E": "population",
    "B19013_001E": "median_household_income",
    "B17001_001E": "poverty_universe",
    "B17001_002E": "poverty_below",
    "B25077_001E": "median_home_value",
    "B25002_001E": "housing_units",
    "B25002_003E": "housing_vacant",
    "B25003_001E": "occupied_units",
    "B25003_002E": "owner_occupied",
    "B15002_001E": "adults_25plus",
    # Bachelor's, master's, professional, doctorate - male then female.
    **{f"B15002_0{n}E": f"ba_plus_{n}" for n in (15, 16, 17, 18, 32, 33, 34, 35)},
}


def census() -> dict:
    """ACS 1-year estimates for Detroit city and the U.S. (2020 had no standard 1-year release)."""
    api_key = os.getenv("CENSUS_API_KEY")
    if not api_key:
        print("  CENSUS_API_KEY not set; skipping (free key: https://api.census.gov/data/key_signup.html)")
        return {}
    out: dict[str, dict[int, float]] = defaultdict(dict)
    for year in range(FIRST_YEAR, LAST_FULL_YEAR + 1):
        if year == 2020:
            continue
        for who, geo in (("detroit", {"for": "place:22000", "in": "state:26"}), ("us", {"for": "us:1"})):
            r = httpx.get(
                f"https://api.census.gov/data/{year}/acs/acs1",
                params={"get": ",".join(ACS_VARS), **geo, "key": api_key},
                timeout=60,
            )
            if r.status_code == 404 or not r.text.startswith("["):
                break  # that year's release isn't published yet
            r.raise_for_status()
            header, values = r.json()
            v = {ACS_VARS[h]: float(x) for h, x in zip(header, values) if h in ACS_VARS and x not in (None, "")}
            out[f"{who}_population"][year] = v["population"]
            out[f"{who}_median_household_income"][year] = v["median_household_income"]
            out[f"{who}_poverty_rate"][year] = round(100 * v["poverty_below"] / v["poverty_universe"], 1)
            out[f"{who}_median_home_value"][year] = v["median_home_value"]
            out[f"{who}_vacancy_rate"][year] = round(100 * v["housing_vacant"] / v["housing_units"], 1)
            out[f"{who}_homeownership_rate"][year] = round(100 * v["owner_occupied"] / v["occupied_units"], 1)
            ba = sum(v[k] for k in v if k.startswith("ba_plus_"))
            out[f"{who}_bachelors_rate"][year] = round(100 * ba / v["adults_25plus"], 1)
    return dict(out)


def population() -> dict:
    """Census Bureau population estimates (July 1). Each year comes from the latest vintage covering it."""
    base = "https://www2.census.gov/programs-surveys/popest/datasets"
    files = (
        ("2000-2010/intercensal/cities/sub-est00int.csv", range(2005, 2010)),
        ("2010-2020/cities/SUB-EST2020_26.csv", range(2010, 2020)),
        ("2020-2025/cities/totals/sub-est2025_26.csv", range(2020, 2026)),
    )
    out = {}
    for path, years in files:
        r = httpx.get(f"{base}/{path}", timeout=300)
        r.raise_for_status()
        for row in csv.DictReader(io.StringIO(r.content.decode("latin-1"))):
            if row["SUMLEV"] == "162" and row["STATE"] == "26" and row["NAME"] == "Detroit city":
                out.update({y: int(row[f"POPESTIMATE{y}"]) for y in years})
                break
    return {"census_population_estimate": out}


def infant_mortality() -> dict:
    """Michigan Dept. of Health and Human Services: infant deaths per 1,000 live births, Detroit residents."""
    r = httpx.get("https://vitalstats.michigan.gov/osr/chi/InDx/Trends/LHDs/trd09.html", timeout=60)
    r.raise_for_status()
    text = re.sub(r"<[^>]+>", " ", r.content.decode("latin-1"))
    single_year = text.split("Three-Year")[0]
    rate, births = {}, {}
    # Rows read: year, infant deaths, live births, rate (± 95% CI).
    for y, _deaths, b, rt in re.findall(r"\b(19\d\d|20\d\d)\s+(\d[\d,]*)\D+?([\d,]{4,})\D+?(\d+\.\d)", single_year):
        if int(y) >= FIRST_YEAR:
            rate[int(y)] = float(rt)
            births[int(y)] = int(b.replace(",", ""))
    return {"infant_mortality_rate": dict(sorted(rate.items())), "live_births": dict(sorted(births.items()))}


def fbi() -> dict:
    offenses = {"V": "violent", "HOM": "homicide", "P": "property"}
    api_key = os.getenv(FBI_KEY_ENV) or "DEMO_KEY"
    out = {}
    for code, name in offenses.items():
        try:
            d = cached_get(
                f"fbi_{code}",
                f"https://api.usa.gov/crime/fbi/cde/summarized/agency/{FBI_ORI}/{code}",
                {"from": f"01-{FIRST_YEAR}", "to": f"12-{LAST_FULL_YEAR}", "API_KEY": api_key},
                attempts=5 if api_key != "DEMO_KEY" else 1,
            )
        except httpx.HTTPStatusError as exc:  # keep the offenses we already have
            print(f"  skipped {name}: {exc.response.status_code}", flush=True)
            continue
        rates = d["offenses"]["rates"]
        actual = d["offenses"]["actuals"]["Detroit Police Department Offenses"]
        series = {
            "detroit_rate": rates["Detroit Police Department Offenses"],
            "michigan_rate": rates["Michigan Offenses"],
            "us_rate": rates["United States Offenses"],
            "detroit_count": actual,
        }
        for key, by_month in series.items():
            yearly: dict[int, list[float]] = defaultdict(list)
            for mm_yyyy, value in by_month.items():
                if value is not None:
                    yearly[int(mm_yyyy[3:])].append(value)
            # Monthly rates are per 100k for that month, so the annual rate is their sum.
            out[f"{name}_{key}"] = {y: round(sum(v), 1) for y, v in sorted(yearly.items()) if len(v) == 12}
        out["fbi_population_detroit"] = {
            int(k[3:]): v for k, v in d["populations"]["population"]["Detroit Police Department"].items() if k.startswith("01-")
        }
    return out


def naep() -> dict:
    out = {}
    years = "2009,2011,2013,2015,2017,2019,2022,2024"
    for subject, scale in (("mathematics", "MRPCM"), ("reading", "RRPCM")):
        for grade in (4, 8):
            r = httpx.get(
                "https://www.nationsreportcard.gov/DataService/GetAdhocData.aspx",
                params={
                    "type": "data", "subject": subject, "grade": grade, "subscale": scale,
                    "variable": "TOTAL", "jurisdiction": "XR,NP", "stattype": "ALC:AP", "Year": years,
                },
                timeout=60,
            )
            r.raise_for_status()
            for row in r.json()["result"]:
                who = "detroit" if row["jurisdiction"] == "XR" else "national_public"
                key = f"naep_{subject}_g{grade}_proficient_{who}"
                out.setdefault(key, {})[row["year"]] = round(row["value"], 1)
    return out


def zillow() -> dict:
    url = "https://files.zillowstatic.com/research/public_csvs/zhvi/City_zhvi_uc_sfrcondo_tier_0.33_0.67_sm_sa_month.csv"
    with httpx.stream("GET", url, timeout=300) as r:
        r.raise_for_status()
        lines = r.iter_lines()
        header = next(lines)
        for line in lines:
            if ",Detroit," in line and ",MI," in line:
                row = next(csv.DictReader(io.StringIO(header + "\n" + line)))
                if row["RegionName"] == "Detroit" and row["State"] == "MI":
                    break
        else:
            raise RuntimeError("Detroit not found in Zillow file")
    yearly: dict[int, list[float]] = defaultdict(list)
    for col, value in row.items():
        if col[:4].isdigit() and value:
            yearly[int(col[:4])].append(float(value))
    return {"zillow_home_value": {y: round(sum(v) / len(v)) for y, v in sorted(yearly.items()) if FIRST_YEAR <= y and len(v) == 12}}


def main() -> None:
    load_dotenv(find_dotenv())
    RAW.mkdir(exist_ok=True)
    out_path = RAW / "official.json"
    # Keep earlier results so one failing source doesn't wipe the others.
    data = json.loads(out_path.read_text(encoding="utf-8")) if out_path.exists() else {}
    steps = (
        ("bls", bls), ("census", census), ("population", population), ("infant_mortality", infant_mortality),
        ("fbi", fbi), ("naep", naep), ("zillow", zillow),
    )
    wanted = sys.argv[1:] or [name for name, _ in steps]
    for name, fn in steps:
        if name not in wanted:
            continue
        print(f"fetching {name}...", flush=True)
        try:
            data.update({k: {str(y): v for y, v in series.items()} for k, series in fn().items()})
        except Exception as exc:  # report and move on to the next source
            print(f"  FAILED {name}: {exc}", flush=True)
        out_path.write_text(json.dumps(data, indent=1), encoding="utf-8")
    for key, series in sorted(data.items()):
        ys = sorted(series)
        print(f"{key:45s} {ys[0]}-{ys[-1]} n={len(ys)}  first={series[ys[0]]}  last={series[ys[-1]]}")


if __name__ == "__main__":
    main()
