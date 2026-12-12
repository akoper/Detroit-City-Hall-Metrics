# City Hall Decoded · Detroit

Twenty years of Detroit quality-of-life data as line charts, lined up against who was in charge
(mayor, police chief, council president), with a report card of how each metric moved during each
mayor's term.

Open `web/index.html` in a browser. No server or build step.

## Refresh the data

```bash
uv run cityhall-decoded/fetch_official.py      # official APIs -> raw/official.json
uv run cityhall-decoded/research.py            # Tavily research -> raw/research_*.json (slow, a few minutes)
uv run cityhall-decoded/build_data.py          # raw/ -> web/data.js
uv run cityhall-decoded/briefings.py           # Claude writes the plain-English briefings -> web/briefings.js
```

`briefings.py` only calls Claude when the data has changed (about 5 cents per run on `claude-sonnet-5-5`;
`--model claude-opus-5-5` for Opus, `--force` to regenerate). Python pre-computes every change and
better/worse verdict, so Claude summarizes rather than calculates; the briefings are labeled as Claude-written on the page.

`fetch_official.py fbi census` refetches only those sources; FBI responses are cached in `raw/`
(delete `raw/fbi_*.json` to refresh them).

Keys in the repo's `.env`:

| Key | Needed for | Get one |
|---|---|---|
| `ANTHROPIC_API_KEY` | briefings.py (Claude-written briefings) | https://console.anthropic.com/ |
| `TAVILY_API_KEY` | research.py (budget, response times, leadership) | https://app.tavily.com/ |
| `CENSUS_API_KEY` | income, poverty, home values, vacancy, homeownership, degrees | https://api.census.gov/data/key_signup.html |
| `FBI_API_KEY` | homicide, violent and property crime (falls back to the rate-limited `DEMO_KEY`) | https://api.data.gov/signup/ |

BLS, NAEP, Census population estimates, Michigan infant mortality and Zillow need no key.

## Sources and caveats

- **Official series** (BLS, FBI, Census, NAEP, MDHHS, Zillow) are pulled straight from the publisher.
- **Web-sourced series** (EMS and police response times, budgets, positions) come from Tavily research
  over city budget books and news reports; every point links to its source in the chart's table view.
  Measurement methods change between years, and gaps are years no source was found.
- Detroit crime rates are FBI offense counts divided by Census population estimates, because the FBI's
  own 2005–2009 rates used an overstated population.
- Leadership dates come from Wikipedia (gathered with Tavily, checked by hand) and live in `build_data.py`.
