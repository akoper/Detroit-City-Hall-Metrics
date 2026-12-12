"""Write plain-English briefings for every chart and every mayor with Claude.

Reads web/data.js (from build_data.py), pre-computes the facts in Python so Claude summarizes
rather than calculates, and writes web/briefings.js. Skips the API call when the data is unchanged.

Run after build_data.py:
    uv run cityhall-decoded/briefings.py
    uv run cityhall-decoded/briefings.py --model claude-opus-5-5 --force
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

import anthropic
from dotenv import find_dotenv, load_dotenv

HERE = Path(__file__).parent
DATA_JS = HERE / "web" / "data.js"
OUT_JS = HERE / "web" / "briefings.js"
DEFAULT_MODEL = "claude-sonnet-5-5"
PREFIX = "window.CHD = "

SYSTEM = """You write the plain-English briefings for City Hall Decoded, a public dashboard that holds \
Detroit's elected leaders accountable for quality-of-life outcomes.

Rules:
- Use only the numbers in the data you are given. For changes during a term, use the pre-computed "change", \
"direction" and "verdict_for_residents" fields rather than comparing values yourself. Never invent, estimate, or round in a way that changes meaning.
- Be direct and specific: name years, values, and who was in office. Residents should finish each briefing \
knowing whether things got better or worse and by how much.
- Be fair. Note national context when a U.S. comparison is provided, and the city's big shocks where they line up \
with the data: the 2008-09 recession, the 2013-14 bankruptcy and state emergency manager (Kevyn Orr), and COVID in 2020.
- Say "during X's term", not "X caused". A mayor answers for city departments (police, fire/EMS, budget, \
staffing, blight) but does not run the schools: Detroit Public Schools Community District has its own board.
- Budget, police budget and positions are fiscal years ending June 30, adopted the spring before: fiscal year N \
belongs to whoever was mayor in spring of year N-1 (FY2026 was adopted under Mike Duggan in 2025; FY2027 is the first \
Mary Sheffield budget). The bankruptcy was filed in July 2013, before Mike Duggan took office, and ended in December 2014.
- Flag weak data honestly when a metric's note says methods changed or years are missing.
- Plain words, no jargon, no hype, no partisan framing. Use digits for numbers."""


def load_data() -> dict:
    text = DATA_JS.read_text(encoding="utf-8")
    start = text.index(PREFIX) + len(PREFIX)
    return json.loads(text[start:].rstrip().rstrip(";"))


def year_of(iso: str | None, default: int) -> int:
    return int(iso[:4]) if iso else default


def facts(data: dict) -> dict:
    """The compact, pre-computed fact sheet Claude writes from."""
    mayors = data["leaders"]["mayor"]
    out = []
    for m in data["metrics"]:
        det = {int(y): v for y, v in m["series"][0]["values"].items()}
        us = {int(y): v for y, v in m["series"][1]["values"].items()} if len(m["series"]) > 1 else {}
        years = sorted(det)
        terms = []
        for p in mayors:
            start, end = year_of(p["start"], 0), year_of(p["end"], max(years))
            inside = [y for y in years if start - 1 <= y <= end]
            if len(inside) >= 2:
                a, b = det[inside[0]], det[inside[-1]]
                diff = b - a
                if not m["better"] or abs(diff) < 1e-9:
                    verdict = "no judgment" if not m["better"] else "unchanged"
                else:
                    verdict = "better" if (diff > 0) == (m["better"] == "up") else "worse"
                terms.append({
                    "mayor": p["name"], "from": [inside[0], a], "to": [inside[-1], b],
                    "change": round(diff, 2), "direction": "up" if diff > 0 else "down" if diff < 0 else "flat",
                    "verdict_for_residents": verdict,
                })
        out.append({
            "id": m["id"], "title": m["title"], "unit": m["unit"],
            "better_when": {"up": "higher", "down": "lower"}.get(m["better"], "no judgment (context metric)"),
            "note": m.get("note"),
            "detroit": det,
            "us": us or None,
            "first": [years[0], det[years[0]]], "latest": [years[-1], det[years[-1]]],
            "best": list(max(det.items(), key=lambda kv: kv[1] if m["better"] != "down" else -kv[1])) if m["better"] else None,
            "worst": list(min(det.items(), key=lambda kv: kv[1] if m["better"] != "down" else -kv[1])) if m["better"] else None,
            "by_mayor_term": terms,
        })
    return {
        "metrics": out,
        "mayors": [{"name": p["name"], "start": p["start"], "end": p["end"] or "in office"} for p in mayors],
        "police_chiefs": data["leaders"]["police_chief"],
        "events": data["leaders"]["events"],
        "missing_data": data.get("pending", []),
    }


def schema(metric_ids: list[str], mayor_names: list[str]) -> dict:
    return {
        "type": "object",
        "properties": {
            "overview": {"type": "string", "description": "3-4 sentences: the big picture across all metrics."},
            "metrics": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "string", "enum": metric_ids},
                        "headline": {"type": "string", "description": "Under 12 words, the single takeaway."},
                        "briefing": {"type": "string", "description": "2-3 sentences."},
                    },
                    "required": ["id", "headline", "briefing"],
                    "additionalProperties": False,
                },
            },
            "mayors": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "name": {"type": "string", "enum": mayor_names},
                        "briefing": {"type": "string", "description": "2-4 sentences on what the data shows during this term."},
                    },
                    "required": ["name", "briefing"],
                    "additionalProperties": False,
                },
            },
        },
        "required": ["overview", "metrics", "mayors"],
        "additionalProperties": False,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate Claude briefings for City Hall Decoded.")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--force", action="store_true", help="Regenerate even if the data is unchanged.")
    args = parser.parse_args()
    load_dotenv(find_dotenv())

    data = load_data()
    sheet = facts(data)
    sheet_json = json.dumps(sheet, sort_keys=True)
    digest = hashlib.sha256((args.model + sheet_json + SYSTEM).encode()).hexdigest()[:16]
    if OUT_JS.exists() and digest in OUT_JS.read_text(encoding="utf-8") and not args.force:
        print("briefings are up to date; use --force to regenerate")
        return

    ids = [m["id"] for m in sheet["metrics"]]
    names = [p["name"] for p in sheet["mayors"]]
    client = anthropic.Anthropic()
    try:
        response = client.beta.messages.create(
            model=args.model,
            max_tokens=16000,
            system=SYSTEM,
            messages=[{
                "role": "user",
                "content": "Write one briefing per metric and one per mayor from this fact sheet "
                f"(Detroit unless labeled U.S.; today is {time.strftime('%Y-%m-%d')}):\n\n{sheet_json}",
            }],
            output_config={"effort": "medium", "format": {"type": "json_schema", "schema": schema(ids, names)}},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
    except anthropic.AuthenticationError:
        sys.exit("Claude rejected ANTHROPIC_API_KEY. Copy it again from https://console.anthropic.com/ into .env.")
    except anthropic.APIStatusError as exc:
        sys.exit(f"Claude API error ({exc.status_code}): {exc.message}")

    if response.stop_reason in ("refusal", "max_tokens"):
        sys.exit(f"Claude stopped early ({response.stop_reason}); nothing written.")
    text = "".join(b.text for b in response.content if b.type == "text")
    result = json.loads(text)

    payload = {
        "model": response.model,
        "generated": time.strftime("%Y-%m-%d"),
        "digest": digest,
        "overview": result["overview"],
        "metrics": {m["id"]: {"headline": m["headline"], "briefing": m["briefing"]} for m in result["metrics"] if m["id"] in ids},
        "mayors": {m["name"]: m["briefing"] for m in result["mayors"] if m["name"] in names},
    }
    OUT_JS.write_text(
        "// Generated by briefings.py with Claude - do not edit.\nwindow.CHD_BRIEFINGS = " + json.dumps(payload, indent=1) + ";\n",
        encoding="utf-8",
    )
    u = response.usage
    print(f"wrote {OUT_JS.relative_to(HERE)}: {len(payload['metrics'])} metric briefings, {len(payload['mayors'])} mayor briefings "
          f"({response.model}, {u.input_tokens} in / {u.output_tokens} out tokens)")


if __name__ == "__main__":
    main()
