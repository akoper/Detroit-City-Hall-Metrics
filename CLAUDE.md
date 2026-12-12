# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

@AGENTS.md

## Commands

There is no build step, test suite, or linter. The "test" is running an example end to end against the live APIs (needs `.env` filled in from `.env.example`):

```bash
uv sync                                                # once
uv run quickstart/claude.py "What shipped in AI this week?"   # smoke test: should print a cited answer
uv run quickstart/claude.py --compare                  # same question without web, then with Tavily
uv run quickstart/claude.py --no-web                   # Claude only (no TAVILY_API_KEY needed)
uv run langchain-deepagents/agent.py [question] [--no-web] [--provider claude|nebius] [--model ID]
uv run jupyter lab langchain-deepagents/tavily_agent.ipynb
uv run quickstart/agent.py --compare                   # Nebius only, needs NEBIUS_API_KEY
```

`pyproject.toml` sets `package = false`: scripts are run directly, not installed or imported as a package. `langchain-anthropic` is pulled in transitively by `deepagents`.

## Architecture

Every example is a standalone, self-contained script demonstrating the same idea: one agent run **without** web tools vs. **with** Tavily search + extract. The scripts intentionally duplicate small helpers (`check_env`, `_truncate`, `_print_tool_result`, `ask`) rather than share a module, so each file can be copied out on its own. Keep that property when editing; a fix to a shared helper usually belongs in all three scripts.

Common shape across scripts:
- `load_dotenv(find_dotenv())` → `check_env(...)` prints a setup panel and exits if a required key is missing (Tavily key is only required when web is on).
- System prompt injects today's date and requires a source URL for every looked-up fact.
- Tool calls stream to the console as `→ tool {args}` / `← tool {truncated result}` via `rich`, ending in a Markdown panel with tool-call count and elapsed time.

Per-script differences:
- `quickstart/claude.py` — hand-written Anthropic tool loop. Tools are declared as JSON schemas in `TOOLS` and dispatched in `run_tool` to `TavilyClient.search` (always `search_depth="advanced"`, `max_results=5`) / `.extract`. On the final turn (`max_turns - 1`) tools are withheld to force an answer. `explain()` maps known auth / credit / unknown-model errors to one-line messages; extend it rather than adding try/except elsewhere.
- `quickstart/agent.py` — same loop on the `openai` SDK pointed at Nebius Token Factory (tool args arrive as JSON strings).
- `langchain-deepagents/agent.py` — `build_agent()` wraps `create_deep_agent` with `langchain_tavily` `TavilySearch`/`TavilyExtract`; web on/off is just the `tools` list. Provider/model defaults live in the `PROVIDERS` dict. `ask()` streams with `subgraphs=True`, indenting sub-agent tool calls, and takes the final answer only from top-level (empty namespace) AI messages. `tavily_agent.ipynb` builds its own agent inline rather than importing from `agent.py`.

Coding-agent tooling shipped in the repo: `.mcp.json` (hosted Tavily MCP server at `https://mcp.tavily.com/mcp`) and `.agents/skills/` (Tavily skills, pinned in `skills-lock.json`).
