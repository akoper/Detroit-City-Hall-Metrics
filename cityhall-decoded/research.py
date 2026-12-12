"""Use Tavily research to gather Detroit metrics that have no keyless official API.

Each job asks for a year-by-year series as structured JSON, with a source URL per value.
Results land in raw/research_<name>.json and are reviewed before going into build_data.py.

Run:
    uv run cityhall-decoded/research.py            # all jobs
    uv run cityhall-decoded/research.py income     # one job
"""

from __future__ import annotations

import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from dotenv import find_dotenv, load_dotenv
from tavily import TavilyClient

RAW = Path(__file__).parent / "raw"

SERIES_SCHEMA = {
    "properties": {
        "series": {
            "type": "array",
            "description": "One entry per metric requested.",
            "items": {
                "type": "object",
                "properties": {
                    "metric": {"type": "string", "description": "Metric name"},
                    "unit": {"type": "string", "description": "Unit, e.g. dollars, percent, people"},
                    "points": {
                        "type": "array",
                        "description": "Year-by-year values, only those found in a source.",
                        "items": {
                            "type": "object",
                            "properties": {
                                "year": {"type": "integer", "description": "Calendar or fiscal year"},
                                "value": {"type": "number", "description": "Reported value"},
                                "source_url": {"type": "string", "description": "URL the value came from"},
                            },
                        },
                    },
                },
            },
        },
        "notes": {"type": "string", "description": "Caveats: methodology changes, gaps, estimates."},
    },
    "required": ["series", "notes"],
}

JOBS = {
    "income": (
        "For the CITY of Detroit, Michigan (not the metro area, not Wayne County), list the U.S. Census "
        "Bureau American Community Survey 1-year estimates for every year 2005 through 2024 (2020 has no "
        "standard 1-year release): (1) median household income in dollars (nominal), (2) poverty rate "
        "(percent of people below poverty level), (3) percent of residents 25+ with a bachelor's degree or "
        "higher, (4) median home value in dollars, (5) percent of people without health insurance (2008+). "
        "Only report values found in a source; cite the source URL for each value."
    ),
    "population": (
        "List the U.S. Census Bureau population estimate for the CITY of Detroit, Michigan for every year "
        "2005 through 2025 (Vintage population estimates, July 1 of each year; use the 2010 and 2020 "
        "decennial census counts for those years). Cite the source URL for each value."
    ),
    "budget": (
        "List the City of Detroit, Michigan adopted budget for every fiscal year from FY2006 through FY2027: "
        "(1) total all-funds budget in dollars, (2) General Fund budget in dollars, (3) budgeted police "
        "department (DPD) appropriation in dollars, and (4) total budgeted city employees (full-time "
        "positions). Use the fiscal year END year as 'year'. Cite the source URL for each value."
    ),
    "budget2": (
        "City of Detroit, Michigan: for each fiscal year FY2013 through FY2027 (fiscal year ends June 30; "
        "use the end year), report (1) the adopted General Fund budget in dollars, (2) the total number of "
        "budgeted full-time-equivalent (FTE) city positions, and (3) the Detroit Police Department budget in "
        "dollars. Search the City of Detroit Office of the Chief Financial Officer budget books, 'Budget in "
        "Brief' documents, Citizens Research Council of Michigan reports, and Detroit News / Free Press / "
        "BridgeDetroit / Outlier budget coverage. Cite the source URL for each value."
    ),
    "health": (
        "For the CITY of Detroit, Michigan, list year-by-year values from 2005 to the latest available for: "
        "(1) infant mortality rate per 1,000 live births (Michigan Department of Health and Human Services), "
        "(2) life expectancy at birth in years, (3) fire department / EMS median or average emergency "
        "response time in minutes, (4) Detroit Police average response time to priority 1 calls in minutes. "
        "Only report values found in a source; cite the source URL for each value."
    ),
    "housing": (
        "For the CITY of Detroit, Michigan, list year-by-year values 2005 to the latest available for: "
        "(1) number of residential demolitions completed by the city / Detroit Land Bank, (2) vacant housing "
        "units as a percent of all housing units (Census ACS), (3) number of residential property tax "
        "foreclosures by Wayne County within Detroit, (4) homeownership rate percent. Cite the source URL "
        "for each value."
    ),
    "leaders": (
        "List every Mayor of Detroit, Michigan since 2002 with exact start and end dates, plus Detroit's "
        "state-appointed emergency manager (Kevyn Orr) and the bankruptcy filing and exit dates, plus every "
        "Detroit Police Chief since 2002 with start and end dates, plus every Detroit City Council President "
        "since 2002 with start and end dates. Include the current officeholders as of December 2026. "
        "Return them as series where metric is the role, each point year = start year, value = end year "
        "(use 2026 if still serving), and put the person's name and exact dates in source_url as "
        "'Name | YYYY-MM-DD to YYYY-MM-DD | url'."
    ),
}


def run_job(client: TavilyClient, name: str, prompt: str) -> str:
    request_id = client.research(
        input=prompt, model="pro", output_schema=SERIES_SCHEMA
    )["request_id"]
    while True:
        time.sleep(15)
        response = client.get_research(request_id)
        if response["status"] in ("completed", "failed"):
            break
    (RAW / f"research_{name}.json").write_text(json.dumps(response, indent=2), encoding="utf-8")
    return f"{name}: {response['status']}"


def main() -> None:
    load_dotenv(find_dotenv())
    RAW.mkdir(exist_ok=True)
    client = TavilyClient()
    wanted = sys.argv[1:] or list(JOBS)
    with ThreadPoolExecutor(max_workers=len(wanted)) as pool:
        futures = [pool.submit(run_job, client, n, JOBS[n]) for n in wanted]
        for f in futures:
            print(f.result(), flush=True)


if __name__ == "__main__":
    main()
