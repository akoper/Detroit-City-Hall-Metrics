"""Turn raw/ into web/data.js: every metric the app charts, plus who was in charge each year.

Run after fetch_official.py (and research.py for the web-sourced series):
    uv run cityhall-decoded/build_data.py
"""

from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).parent
RAW = HERE / "raw"
OUT = HERE / "web" / "data.js"
FIRST_YEAR = 2005

WIKI_MAYORS = "https://en.wikipedia.org/wiki/List_of_mayors_of_Detroit"
WIKI_CHIEFS = "https://en.wikipedia.org/wiki/List_of_chiefs_of_the_Detroit_Police_Department"

# Leadership timeline, gathered with Tavily research from the pages above and checked by hand.
LEADERS = {
    "mayor": [
        {"name": "Kwame Kilpatrick", "start": "2002-01-01", "end": "2008-09-18"},
        {"name": "Kenneth Cockrel Jr.", "start": "2008-09-18", "end": "2009-05-11"},
        {"name": "Dave Bing", "start": "2009-05-11", "end": "2013-12-31"},
        {"name": "Mike Duggan", "start": "2014-01-01", "end": "2025-12-31"},
        {"name": "Mary Sheffield", "start": "2026-01-01", "end": None},
    ],
    "police_chief": [
        {"name": "Ella Bully-Cummings", "start": "2003-11-03", "end": "2008-09-30"},
        {"name": "James Barren", "start": "2008-09-30", "end": "2009-07-04"},
        {"name": "Warren Evans", "start": "2009-07-06", "end": "2010-06-21"},
        {"name": "Ralph Godbee", "start": "2010-06-21", "end": "2012-10-09"},
        {"name": "Chester Logan (interim)", "start": "2012-10-09", "end": "2013-07-01"},
        {"name": "James Craig", "start": "2013-07-01", "end": "2021-06-01"},
        {"name": "James E. White", "start": "2021-06-01", "end": "2024-11-10"},
        {"name": "Todd Bettison", "start": "2024-11-11", "end": None},
    ],
    "council_president": [
        {"name": "Maryann Mahaffey", "start": "2002-01-01", "end": "2005-12-31"},
        {"name": "Kenneth Cockrel Jr.", "start": "2006-01-01", "end": "2008-09-18"},
        {"name": "Monica Conyers", "start": "2008-09-18", "end": "2009-05-11"},
        {"name": "Kenneth Cockrel Jr.", "start": "2009-05-11", "end": "2009-12-31"},
        {"name": "Charles Pugh", "start": "2010-01-01", "end": "2013-07-08"},
        {"name": "Saunteel Jenkins", "start": "2013-07-09", "end": "2015-01-15"},
        {"name": "Brenda Jones", "start": "2015-01-15", "end": "2021-12-31"},
        {"name": "Mary Sheffield", "start": "2022-01-01", "end": "2025-12-31"},
        {"name": "James Tate", "start": "2026-01-05", "end": None},
    ],
    "events": [
        {"label": "State emergency manager (Kevyn Orr)", "start": "2013-03-25", "end": "2014-12-10"},
        {"label": "Chapter 9 bankruptcy", "start": "2013-07-18", "end": "2014-12-10"},
    ],
    "sources": [WIKI_MAYORS, WIKI_CHIEFS, "https://en.wikipedia.org/wiki/Kevyn_Orr"],
}

BLS = {"label": "U.S. Bureau of Labor Statistics, Local Area Unemployment Statistics", "url": "https://www.bls.gov/lau/"}
FBI = {"label": "FBI Crime Data Explorer (Uniform Crime Reporting)", "url": "https://cde.ucr.cjis.gov/"}
ACS = {"label": "U.S. Census Bureau, American Community Survey 1-year estimates", "url": "https://data.census.gov/"}
POP = {"label": "U.S. Census Bureau population estimates", "url": "https://www.census.gov/programs-surveys/popest.html"}
NAEP = {"label": "NAEP Trial Urban District Assessment (The Nation's Report Card)", "url": "https://www.nationsreportcard.gov/"}
MDHHS = {"label": "Michigan Dept. of Health & Human Services, Vital Statistics", "url": "https://vitalstats.michigan.gov/osr/chi/InDx/Trends/LHDs/trd09.html"}
ZILLOW = {"label": "Zillow Home Value Index (typical home value)", "url": "https://www.zillow.com/research/data/"}


def load(name: str):
    path = RAW / name
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def research(name: str) -> dict:
    raw = load(f"research_{name}.json")
    content = raw.get("content")
    return json.loads(content) if isinstance(content, str) else (content or {})


def clip(series: dict | None) -> dict:
    return {int(y): v for y, v in (series or {}).items() if int(y) >= FIRST_YEAR and v is not None}


def metric(id, section, tier, title, why, unit, better, series, source, note=None, decimals=0):
    series = [s for s in series if s["values"]]
    if not series:
        return None
    return {
        "id": id, "section": section, "tier": tier, "title": title, "why": why, "unit": unit,
        "better": better, "decimals": decimals, "source": source, "note": note,
        "series": [{"name": s["name"], "values": {str(y): v for y, v in sorted(s["values"].items())}, **({"points": s["points"]} if "points" in s else {})} for s in series],
    }


def research_points(job: str, keyword: str) -> tuple[dict, list]:
    """Pull one web-sourced series (value + citation per year) out of a research result."""
    for s in research(job).get("series", []):
        if keyword.lower() in s.get("metric", "").lower():
            pts = [p for p in s.get("points", []) if p.get("value") is not None and p.get("year", 0) >= FIRST_YEAR]
            pts.sort(key=lambda p: p["year"])
            return {p["year"]: p["value"] for p in pts}, [{"year": p["year"], "source": p.get("source_url", "")} for p in pts]
    return {}, []


def main() -> None:
    o = {k: clip(v) for k, v in load("official.json").items()}
    pop = o.get("census_population_estimate", {})
    cpi = o.get("cpi_u", {})
    metrics = []

    # ---------- Primary: safety ----------
    def per_100k(counts: dict) -> dict:
        return {y: round(c / pop[y] * 100_000, 1) for y, c in counts.items() if y in pop}

    crime_note = (
        "Detroit's rate is the FBI's reported offense count divided by the Census population estimate "
        "(the FBI's own 2005–2009 rates used an overstated population of ~900,000)."
    )
    metrics.append(metric(
        "homicide", "Public safety", "primary", "Homicide rate",
        "The most serious measure of whether residents are safe. Every point is lives lost.",
        "per 100,000 residents", "down",
        [{"name": "Detroit", "values": per_100k(o.get("homicide_detroit_count", {}))},
         {"name": "U.S.", "values": o.get("homicide_us_rate", {})}],
        FBI, crime_note, 1))
    metrics.append(metric(
        "violent", "Public safety", "primary", "Violent crime rate",
        "Homicide, rape, robbery and aggravated assault reported to police.",
        "per 100,000 residents", "down",
        [{"name": "Detroit", "values": per_100k(o.get("violent_detroit_count", {}))},
         {"name": "U.S.", "values": o.get("violent_us_rate", {})}],
        FBI, crime_note))
    metrics.append(metric(
        "property", "Public safety", "primary", "Property crime rate",
        "Burglary, larceny-theft and motor vehicle theft reported to police.",
        "per 100,000 residents", "down",
        [{"name": "Detroit", "values": per_100k(o.get("property_detroit_count", {}))},
         {"name": "U.S.", "values": o.get("property_us_rate", {})}],
        FBI, crime_note))

    # ---------- Primary: economy ----------
    metrics.append(metric(
        "unemployment", "Jobs & income", "primary", "Unemployment rate",
        "Share of Detroit residents who want work and can't find it (annual average).",
        "%", "down",
        [{"name": "Detroit", "values": o.get("detroit_unemployment_rate", {})},
         {"name": "U.S.", "values": o.get("us_unemployment_rate", {})}],
        BLS, "2025 averages 11 months: BLS published no October 2025 data during the federal shutdown.", 1))
    metrics.append(metric(
        "employed", "Jobs & income", "primary", "Detroit residents with a job",
        "Number of employed Detroit residents (annual average), wherever they work.",
        "people", "up",
        [{"name": "Detroit", "values": o.get("detroit_employed_residents", {})}],
        BLS))

    acs_years = o.get("detroit_median_household_income", {})
    if acs_years and cpi:
        base_year = max(acs_years)
        real = lambda s: {y: round(v * cpi[base_year] / cpi[y]) for y, v in s.items() if y in cpi}
        metrics.append(metric(
            "income", "Jobs & income", "primary", f"Median household income ({base_year} dollars)",
            "What a typical household earns, adjusted for inflation so years compare fairly.",
            "$", "up",
            [{"name": "Detroit", "values": real(o["detroit_median_household_income"])},
             {"name": "U.S.", "values": real(o.get("us_median_household_income", {}))}],
            ACS, f"Adjusted with the BLS CPI-U to {base_year} dollars. No standard 1-year ACS release for 2020."))
    metrics.append(metric(
        "poverty", "Jobs & income", "primary", "Poverty rate",
        "Share of residents living below the federal poverty line.",
        "%", "down",
        [{"name": "Detroit", "values": o.get("detroit_poverty_rate", {})},
         {"name": "U.S.", "values": o.get("us_poverty_rate", {})}],
        ACS, "No standard 1-year ACS release for 2020.", 1))
    metrics.append(metric(
        "population", "Jobs & income", "primary", "Population",
        "People choosing to live in Detroit: the city's most basic vote of confidence.",
        "people", "up",
        [{"name": "Detroit", "values": pop}],
        POP, "Each year from the latest Census vintage covering it; the 2019→2020 step reflects the 2020 Census count resetting the estimates."))

    # ---------- Secondary: housing ----------
    metrics.append(metric(
        "home_value", "Housing & neighborhoods", "secondary", "Typical home value",
        "Household wealth for homeowners, and a signal of neighborhood demand.",
        "$", "up",
        [{"name": "Detroit", "values": o.get("zillow_home_value", {})}],
        ZILLOW, "Annual average of Zillow's monthly mid-tier home value index, not inflation-adjusted."))
    metrics.append(metric(
        "homeownership", "Housing & neighborhoods", "secondary", "Homeownership rate",
        "Share of occupied homes lived in by their owners.",
        "%", "up",
        [{"name": "Detroit", "values": o.get("detroit_homeownership_rate", {})},
         {"name": "U.S.", "values": o.get("us_homeownership_rate", {})}],
        ACS, None, 1))
    metrics.append(metric(
        "vacancy", "Housing & neighborhoods", "secondary", "Vacant housing",
        "Share of housing units sitting empty: blight, lost tax base, and safety risks.",
        "%", "down",
        [{"name": "Detroit", "values": o.get("detroit_vacancy_rate", {})},
         {"name": "U.S.", "values": o.get("us_vacancy_rate", {})}],
        ACS, None, 1))

    # ---------- Secondary: education ----------
    for subject, grade in (("reading", 4), ("mathematics", 4), ("reading", 8), ("mathematics", 8)):
        metrics.append(metric(
            f"naep_{subject[:4]}_{grade}", "Education", "secondary",
            f"Grade {grade} {subject}: students proficient",
            "Share of Detroit Public Schools Community District students at or above NAEP 'Proficient'.",
            "%", "up",
            [{"name": "Detroit", "values": o.get(f"naep_{subject}_g{grade}_proficient_detroit", {})},
             {"name": "U.S.", "values": o.get(f"naep_{subject}_g{grade}_proficient_national_public", {})}],
            NAEP, "U.S. = national public schools. NAEP tests every two years (2021 moved to 2022).", 1))
    metrics.append(metric(
        "bachelors", "Education", "secondary", "Adults with a bachelor's degree",
        "Share of residents 25 and older with a four-year degree or higher.",
        "%", "up",
        [{"name": "Detroit", "values": o.get("detroit_bachelors_rate", {})},
         {"name": "U.S.", "values": o.get("us_bachelors_rate", {})}],
        ACS, None, 1))

    # ---------- Secondary: health & city services ----------
    metrics.append(metric(
        "infant_mortality", "Health & city services", "secondary", "Infant mortality",
        "Babies who die before their first birthday: a core measure of community health.",
        "per 1,000 live births", "down",
        [{"name": "Detroit", "values": o.get("infant_mortality_rate", {})}],
        MDHHS, "Year-to-year swings are partly noise: the 95% confidence interval is about ±2.5.", 1))
    ems, ems_pts = research_points("health", "EMS")
    metrics.append(metric(
        "ems_response", "Health & city services", "secondary", "EMS response time (priority calls)",
        "Minutes from a 911 medical emergency call to an ambulance arriving.",
        "minutes", "down",
        [{"name": "Detroit", "values": ems, "points": ems_pts}],
        {"label": "News and city reports found with Tavily (see each point)", "url": ""},
        "Reported figures, gathered from news and city reports; measurement methods differ between years.", 1))
    dpd, dpd_pts = research_points("health", "Priority 1")
    metrics.append(metric(
        "police_response", "Health & city services", "secondary", "Police response time (Priority 1 calls)",
        "Minutes from a 911 call for a crime in progress to police arriving.",
        "minutes", "down",
        [{"name": "Detroit", "values": dpd, "points": dpd_pts}],
        {"label": "Detroit Police and Board of Police Commissioners reports found with Tavily", "url": ""},
        "Reported figures; the department changed how it measures response times more than once.", 1))

    # ---------- Accountability: money & people ----------
    positions, pos_pts = {}, []
    general_fund, gf_pts = {}, []
    for job in ("budget", "budget2"):
        v, p = research_points(job, "positions" if job == "budget" else "FTE")
        positions.update(v); pos_pts += [x for x in p if x["year"] not in {q["year"] for q in pos_pts}]
        v, p = research_points(job, "General Fund")
        general_fund.update(v); gf_pts += [x for x in p if x["year"] not in {q["year"] for q in gf_pts}]
    metrics.append(metric(
        "general_fund", "Budget & workforce", "secondary", "General Fund budget",
        "The city's main operating budget: the money leaders control to deliver services.",
        "$", None,
        [{"name": "Detroit", "values": general_fund, "points": sorted(gf_pts, key=lambda p: p["year"])}],
        {"label": "City of Detroit budget documents found with Tavily (see each point)", "url": "https://detroitmi.gov/departments/office-chief-financial-officer/ocfo-divisions/office-budget"},
        "Adopted budget by fiscal year (ending June 30), in nominal dollars. Gaps are years no source was found."))
    police, police_pts = {}, []
    for job in ("budget", "budget2"):
        v, p = research_points(job, "police")
        police.update(v); police_pts += [x for x in p if x["year"] not in {q["year"] for q in police_pts}]
    metrics.append(metric(
        "police_budget", "Budget & workforce", "secondary", "Police department budget",
        "What the city spends on the Detroit Police Department. Compare it with the crime charts.",
        "$", None,
        [{"name": "Detroit", "values": police, "points": sorted(police_pts, key=lambda p: p["year"])}],
        {"label": "City of Detroit and Michigan Treasury budget documents found with Tavily (see each point)", "url": "https://detroitmi.gov/departments/office-chief-financial-officer/ocfo-divisions/office-budget"},
        "Fiscal year (ending June 30), nominal dollars. Gaps are years no source was found."))
    metrics.append(metric(
        "positions", "Budget & workforce", "secondary", "Budgeted city positions",
        "How many employees the city budgets for to deliver services.",
        "positions", None,
        [{"name": "Detroit", "values": {y: round(v) for y, v in positions.items()}, "points": sorted(pos_pts, key=lambda p: p["year"])}],
        {"label": "City of Detroit budget documents found with Tavily (see each point)", "url": "https://detroitmi.gov/departments/office-chief-financial-officer/ocfo-divisions/office-budget"},
        "Fiscal year (ending June 30). Pre-bankruptcy totals counted functions later moved out of city "
        "government in the 2013–2014 restructuring, so not all of the drop is service cuts. Gaps are years no source was found."))

    metrics = [m for m in metrics if m]
    missing = sorted({
        "Census (income, poverty, housing, degrees)" for m in ["income"] if not acs_years
    } | ({"FBI homicide and property crime (demo key rate-limited)"} if "homicide_detroit_count" not in o else set()))
    payload = {"metrics": metrics, "leaders": LEADERS, "pending": missing, "firstYear": FIRST_YEAR}
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text("// Generated by build_data.py - do not edit.\nwindow.CHD = " + json.dumps(payload, indent=1) + ";\n", encoding="utf-8")
    print(f"wrote {OUT.relative_to(HERE)}: {len(metrics)} metrics; pending: {missing or 'none'}")
    for m in metrics:
        d = m["series"][0]["values"]
        print(f"  {m['id']:18s} {min(d)}-{max(d)} n={len(d)}")


if __name__ == "__main__":
    main()
