/* City Hall Decoded · Detroit — renders window.CHD (from data.js) as accountable line charts. */
(function () {
  "use strict";

  const DATA = window.CHD;
  const BRIEF = window.CHD_BRIEFINGS || null;  // optional, from briefings.py
  const briefLabel = () => `Claude briefing · ${BRIEF.generated}`;
  const SVGNS = "http://www.w3.org/2000/svg";
  const SERIES_VARS = ["var(--series-1)", "var(--series-2)"];
  const NO_ZERO = new Set(["population", "employed", "general_fund", "positions", "ems_response", "police_response"]);
  const ROLE_LABEL = { mayor: "Mayor", police_chief: "Police chief", council_president: "Council president" };
  const tooltip = document.getElementById("tooltip");
  const state = { from: 2005, shade: "mayor", tier: "all" };

  // ---------- helpers ----------
  const el = (tag, attrs = {}, text) => {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
    if (text != null) n.textContent = text;
    return n;
  };
  const svg = (tag, attrs = {}) => {
    const n = document.createElementNS(SVGNS, tag);
    for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
    return n;
  };
  const safeUrl = (u) => (typeof u === "string" && /^https?:\/\//i.test(u.trim()) ? u.trim() : null);
  const toYearFrac = (iso) => {
    const d = new Date(iso + "T00:00:00Z");
    const start = Date.UTC(d.getUTCFullYear(), 0, 1);
    return d.getUTCFullYear() + (d - start) / (365.25 * 864e5);
  };
  const lastName = (n) => n.replace(/\s*\(.*\)$/, "").replace(/ (Jr\.|Sr\.)$/, "").split(" ").pop();
  const nowYear = new Date().getFullYear();

  function fmt(v, m, compact = false) {
    if (v == null || Number.isNaN(v)) return "—";
    const d = m.decimals || 0;
    const num = (x, dd) => x.toLocaleString("en-US", { minimumFractionDigits: dd, maximumFractionDigits: dd });
    const short = (x) => {
      const a = Math.abs(x);
      if (a >= 1e9) return num(x / 1e9, a >= 1e10 ? 0 : 1) + "B";
      if (a >= 1e6) return num(x / 1e6, a >= 1e7 ? 0 : 1) + "M";
      if (a >= 1e4) return num(x / 1e3, 0) + "K";
      return num(x, compact ? 0 : d);
    };
    if (m.unit === "$") return "$" + (compact || Math.abs(v) >= 1e6 ? short(v) : num(v, 0));
    if (m.unit === "%") return num(v, compact ? 0 : d) + "%";
    if (compact) return short(v);
    if (Math.abs(v) >= 1e6) return short(v);
    return num(v, d);
  }

  function niceTicks(min, max, count = 4) {
    if (min === max) { max = min + 1; }
    const span = max - min;
    const step0 = span / count;
    const mag = Math.pow(10, Math.floor(Math.log10(step0)));
    const step = [1, 2, 2.5, 5, 10].map((s) => s * mag).find((s) => span / s <= count) || 10 * mag;
    const lo = Math.floor(min / step) * step;
    const hi = Math.ceil(max / step) * step;
    const ticks = [];
    for (let t = lo; t <= hi + step / 2; t += step) ticks.push(+t.toFixed(10));
    return ticks;
  }

  function leaderAt(role, year) {
    const mid = year + 0.5;
    const hit = (DATA.leaders[role] || []).find((p) => toYearFrac(p.start) <= mid && (p.end == null || toYearFrac(p.end) > mid));
    return hit ? hit.name : null;
  }
  function eventsAt(year) {
    return DATA.leaders.events.filter((e) => toYearFrac(e.start) < year + 1 && toYearFrac(e.end) > year).map((e) => e.label);
  }

  function seriesEntries(s, from) {
    return Object.entries(s.values).map(([y, v]) => [+y, v]).filter(([y]) => y >= from).sort((a, b) => a[0] - b[0]);
  }

  // ---------- "who's accountable now" ----------
  function renderNow() {
    const box = document.getElementById("now");
    for (const role of ["mayor", "police_chief", "council_president"]) {
      const cur = DATA.leaders[role].find((p) => p.end == null);
      if (!cur) continue;
      const card = el("div", { class: "now-card" });
      card.append(el("div", { class: "role" }, ROLE_LABEL[role]), el("div", { class: "name" }, cur.name));
      const since = new Date(cur.start + "T00:00:00Z").toLocaleDateString("en-US", { month: "long", year: "numeric", timeZone: "UTC" });
      card.append(el("div", { class: "since" }, "In office since " + since));
      box.append(card);
    }
  }

  // ---------- report card ----------
  function valueNear(m, year, lo, hi) {
    // Detroit value closest to `year` within [lo, hi].
    const entries = seriesEntries(m.series[0], 0).filter(([y]) => y >= lo && y <= hi);
    if (!entries.length) return null;
    entries.sort((a, b) => Math.abs(a[0] - year) - Math.abs(b[0] - year));
    return entries[0];
  }

  function change(m, a, b) {
    const diff = b[1] - a[1];
    const pts = m.unit === "%";
    const pct = a[1] ? (diff / Math.abs(a[1])) * 100 : 0;
    const size = pts ? Math.abs(diff) : Math.abs(pct);
    const flat = size < (pts ? 0.5 : 2);
    const text = pts ? `${diff >= 0 ? "+" : "−"}${Math.abs(diff).toFixed(1)} pts` : `${pct >= 0 ? "+" : "−"}${Math.abs(pct).toFixed(0)}%`;
    let verdict = "flat";
    if (!flat && m.better) verdict = (diff > 0) === (m.better === "up") ? "good" : "bad";
    if (!m.better) verdict = "neutral";
    return { text, verdict };
  }

  function renderScorecard() {
    const table = document.getElementById("scorecard");
    table.replaceChildren();
    const lastDataYear = Math.max(...DATA.metrics.flatMap((m) => Object.keys(m.series[0].values).map(Number)));
    const mayors = DATA.leaders.mayor
      .map((p) => {
        const s = toYearFrac(p.start), e = p.end ? toYearFrac(p.end) : nowYear + 1;
        return { ...p, s, e, years: e - s };
      })
      .filter((p) => p.e > DATA.firstYear);

    const thead = el("thead"), hr = el("tr");
    hr.append(el("th", { scope: "col" }, "Metric (Detroit)"));
    for (const p of mayors) {
      const th = el("th", { scope: "col" }, p.name);
      const endY = p.end ? new Date(p.end).getUTCFullYear() : "now";
      th.append(el("span", { class: "yrs" }, `${new Date(p.start).getUTCFullYear()}–${endY}`));
      hr.append(th);
    }
    thead.append(hr);
    table.append(thead);

    const tbody = el("tbody");
    const tally = mayors.map(() => ({ good: 0, total: 0 }));
    for (const m of DATA.metrics.filter((x) => x.better)) {
      const tr = el("tr");
      tr.append(el("td", {}, m.title));
      mayors.forEach((p, i) => {
        const td = el("td");
        const startYear = Math.floor(p.s), endYear = p.end ? Math.floor(p.e - 0.5) : lastDataYear;
        if (p.years < 1) { td.className = "na"; td.textContent = "< 1 yr"; tr.append(td); return; }
        if (!p.end && endYear <= startYear) { td.className = "na"; td.textContent = "Too early"; tr.append(td); return; }
        // Baseline: the year before taking office; if the data starts later, the first year in office.
        const partial = startYear - 1 < DATA.firstYear;
        const a = partial
          ? valueNear(m, DATA.firstYear, DATA.firstYear, endYear - 1)
          : valueNear(m, startYear - 1, Math.max(DATA.firstYear, startYear - 3), startYear);
        const b = a && valueNear(m, endYear, a[0] + 1, endYear);
        if (!a || !b) { td.className = "na"; td.textContent = "—"; tr.append(td); return; }
        const c = change(m, a, b);
        const icon = c.verdict === "good" ? "▲ " : c.verdict === "bad" ? "▼ " : "";
        const span = el("span", { class: `delta ${c.verdict}` }, icon + c.text);
        td.append(span);
        if (partial) td.append(el("sup", {}, "*"));
        td.title = `${a[0]}: ${fmt(a[1], m)} → ${b[0]}: ${fmt(b[1], m)}`;
        tally[i].total += 1;
        if (c.verdict === "good") tally[i].good += 1;
        tr.append(td);
      });
      tbody.append(tr);
    }
    const tr = el("tr", { class: "tally" });
    tr.append(el("td", {}, "Metrics that got better"));
    tally.forEach((t) => tr.append(el("td", {}, t.total ? `${t.good} of ${t.total}` : "—")));
    tbody.append(tr);
    table.append(tbody);
    if (mayors.some((p) => Math.floor(p.s) - 1 < DATA.firstYear)) {
      const cap = el("caption", { class: "sub", style: "caption-side: bottom; text-align: left; padding: 8px 12px; margin: 0" },
        `* Term began before ${DATA.firstYear}, when this data starts; change measured from the first year available.`);
      table.append(cap);
    }
  }

  // ---------- charts ----------
  function drawChart(box, m) {
    box.replaceChildren();
    const W = Math.max(280, box.clientWidth), H = 230;
    const mg = { t: 20, r: 62, b: 24, l: 50 };
    const iw = W - mg.l - mg.r, ih = H - mg.t - mg.b;
    const series = m.series.map((s) => ({ name: s.name, points: s.points, pts: seriesEntries(s, state.from) })).filter((s) => s.pts.length);
    if (!series.length) { box.append(el("p", { class: "sub" }, "No data in this range.")); return; }

    const allYears = [...new Set(series.flatMap((s) => s.pts.map((p) => p[0])))].sort((a, b) => a - b);
    const x0 = Math.min(state.from, allYears[0]), x1 = Math.max(allYears[allYears.length - 1] + 1, x0 + 2);
    const vals = series.flatMap((s) => s.pts.map((p) => p[1]));
    let lo = Math.min(...vals), hi = Math.max(...vals);
    if (!NO_ZERO.has(m.id)) lo = Math.min(0, lo);
    else { const pad = (hi - lo) * 0.15 || hi * 0.1; lo -= pad; hi += pad; }
    const ticks = niceTicks(lo, hi);
    const yMin = ticks[0], yMax = ticks[ticks.length - 1];
    const X = (yr) => mg.l + ((yr - x0) / (x1 - x0)) * iw;
    const Y = (v) => mg.t + ih - ((v - yMin) / (yMax - yMin)) * ih;

    const root = svg("svg", { viewBox: `0 0 ${W} ${H}`, height: H, role: "img", tabindex: "0",
      "aria-label": `${m.title}, ${allYears[0]} to ${allYears[allYears.length - 1]}. Use left and right arrow keys to read values.` });

    // Term bands for the chosen role.
    const bands = svg("g");
    (DATA.leaders[state.shade] || []).forEach((p, i) => {
      const s = Math.max(toYearFrac(p.start), x0), e = Math.min(p.end ? toYearFrac(p.end) : x1, x1);
      if (e <= s) return;
      if (i % 2 === 0) bands.append(svg("rect", { x: X(s), y: mg.t, width: X(e) - X(s), height: ih, style: "fill: var(--band)" }));
      if (i > 0 && s > x0) bands.append(svg("line", { x1: X(s), x2: X(s), y1: mg.t - 14, y2: mg.t + ih, style: "stroke: var(--axis); stroke-width: 1" }));
      const label = lastName(p.name);
      if (X(e) - X(s) > label.length * 6.2 + 8) {
        const t = svg("text", { x: X(s) + 4, y: mg.t - 5, class: "band-label" });
        t.textContent = label;
        bands.append(t);
      }
    });
    root.append(bands);

    // Grid + y axis.
    const grid = svg("g");
    for (const t of ticks) {
      grid.append(svg("line", { x1: mg.l, x2: mg.l + iw, y1: Y(t), y2: Y(t), style: `stroke: var(${t === yMin ? "--axis" : "--grid"}); stroke-width: 1` }));
      const label = svg("text", { x: mg.l - 8, y: Y(t) + 4, "text-anchor": "end", class: "tick" });
      label.textContent = fmt(t, m, true);
      grid.append(label);
    }
    // x ticks: every 2-5 years depending on width.
    const span = x1 - x0, every = span <= 8 ? 1 : iw / span < 30 ? 5 : 2;
    for (let yr = Math.ceil(x0); yr < x1; yr++) {
      if ((yr - 2005) % every !== 0 && span > 8) continue;
      const t = svg("text", { x: X(yr + 0.5), y: H - 6, "text-anchor": "middle", class: "tick" });
      t.textContent = String(yr);
      grid.append(t);
    }
    root.append(grid);

    // Lines (break on gaps longer than 3 years) + markers.
    const lines = svg("g");
    const endLabels = [];
    series.forEach((s, si) => {
      const color = SERIES_VARS[si];
      let seg = [];
      const flush = () => {
        if (seg.length > 1) {
          const d = seg.map(([y, v], k) => `${k ? "L" : "M"}${X(y + 0.5).toFixed(1)},${Y(v).toFixed(1)}`).join("");
          lines.append(svg("path", { d, style: `fill: none; stroke: ${color}; stroke-width: 2; stroke-linejoin: round; stroke-linecap: round` }));
        }
        seg = [];
      };
      s.pts.forEach((p, k) => {
        if (k && p[0] - s.pts[k - 1][0] > 3) flush();
        seg.push(p);
      });
      flush();
      const showDots = s.pts.length <= 12 || s.points;
      s.pts.forEach((p, k) => {
        if (!showDots && k !== s.pts.length - 1) return;
        lines.append(svg("circle", { cx: X(p[0] + 0.5), cy: Y(p[1]), r: 4, style: `fill: ${color}; stroke: var(--surface-1); stroke-width: 2` }));
      });
      const last = s.pts[s.pts.length - 1];
      endLabels.push({ y: Y(last[1]), x: X(last[0] + 0.5), text: fmt(last[1], m, Math.abs(last[1]) >= 1e5) });
    });
    root.append(lines);
    // Direct end labels; if two would collide, keep Detroit's and let the legend + tooltip carry the other.
    endLabels.forEach((l, i) => {
      if (i > 0 && Math.abs(l.y - endLabels[0].y) < 14) return;
      const t = svg("text", { x: l.x + 8, y: l.y + 4, class: "end-label" });
      t.textContent = l.text;
      root.append(t);
    });

    // Hover / keyboard layer.
    const cross = svg("line", { y1: mg.t, y2: mg.t + ih, style: "stroke: var(--text-secondary); stroke-width: 1; opacity: 0" });
    const hoverDots = series.map((_, si) => svg("circle", { r: 5, style: `fill: ${SERIES_VARS[si]}; stroke: var(--surface-1); stroke-width: 2; opacity: 0` }));
    root.append(cross, ...hoverDots);
    const hit = svg("rect", { x: mg.l, y: 0, width: iw, height: H, style: "fill: transparent; cursor: crosshair" });
    root.append(hit);

    let current = null;
    const show = (yr, clientX, clientY) => {
      current = yr;
      cross.setAttribute("x1", X(yr + 0.5)); cross.setAttribute("x2", X(yr + 0.5)); cross.style.opacity = 0.6;
      tooltip.replaceChildren(el("div", { class: "yr" }, String(yr)));
      series.forEach((s, si) => {
        const hitPt = s.pts.find((p) => p[0] === yr);
        const dot = hoverDots[si];
        if (hitPt) { dot.setAttribute("cx", X(yr + 0.5)); dot.setAttribute("cy", Y(hitPt[1])); dot.style.opacity = 1; }
        else dot.style.opacity = 0;
        const row = el("div", { class: "row" });
        const nm = el("span", { class: "nm" });
        const key = el("span", { class: "key" }); key.style.background = SERIES_VARS[si];
        nm.append(key, document.createTextNode(s.name));
        row.append(el("b", {}, hitPt ? fmt(hitPt[1], m) : "no data"), nm);
        tooltip.append(row);
      });
      const who = el("div", { class: "who" });
      for (const role of ["mayor", "police_chief"]) {
        const n = leaderAt(role, yr);
        if (n) who.append(el("div", {}, `${ROLE_LABEL[role]}: ${n}`));
      }
      for (const e of eventsAt(yr)) who.append(el("div", {}, e));
      tooltip.append(who);
      tooltip.hidden = false;
      const r = tooltip.getBoundingClientRect();
      let left = clientX + 14, top = clientY + 14;
      if (left + r.width > innerWidth - 8) left = clientX - r.width - 14;
      if (top + r.height > innerHeight - 8) top = clientY - r.height - 14;
      tooltip.style.left = left + "px"; tooltip.style.top = top + "px";
    };
    const hide = () => { current = null; cross.style.opacity = 0; hoverDots.forEach((d) => (d.style.opacity = 0)); tooltip.hidden = true; };
    const nearestYear = (px) => {
      const yr = x0 + ((px - mg.l) / iw) * (x1 - x0) - 0.5;
      return allYears.reduce((best, y) => (Math.abs(y - yr) < Math.abs(best - yr) ? y : best), allYears[0]);
    };
    hit.addEventListener("pointermove", (ev) => {
      const pt = root.getBoundingClientRect();
      const px = ((ev.clientX - pt.left) / pt.width) * W;
      show(nearestYear(px), ev.clientX, ev.clientY);
    });
    hit.addEventListener("pointerleave", hide);
    root.addEventListener("blur", hide);
    root.addEventListener("keydown", (ev) => {
      if (ev.key !== "ArrowLeft" && ev.key !== "ArrowRight") return;
      ev.preventDefault();
      let i = current == null ? allYears.length - 1 : allYears.indexOf(current) + (ev.key === "ArrowRight" ? 1 : -1);
      i = Math.max(0, Math.min(allYears.length - 1, i));
      const b = root.getBoundingClientRect();
      show(allYears[i], b.left + (X(allYears[i] + 0.5) / W) * b.width, b.top + 20);
    });
    box.append(root);
  }

  function dataTable(m) {
    const series = m.series.map((s) => ({ ...s, map: Object.fromEntries(seriesEntries(s, state.from)) }));
    const years = [...new Set(series.flatMap((s) => Object.keys(s.map).map(Number)))].sort((a, b) => a - b);
    const t = el("table", { class: "data" });
    const hr = el("tr");
    hr.append(el("th", { scope: "col" }, "Year"));
    series.forEach((s) => hr.append(el("th", { scope: "col" }, s.name)));
    if (series[0].points) hr.append(el("th", { scope: "col" }, "Source"));
    t.append(el("thead")); t.tHead.append(hr);
    const tb = el("tbody");
    for (const y of years) {
      const tr = el("tr");
      tr.append(el("td", {}, String(y)));
      series.forEach((s) => tr.append(el("td", {}, fmt(s.map[y], m))));
      if (series[0].points) {
        const td = el("td");
        const src = (series[0].points.find((p) => p.year === y) || {}).source;
        const url = safeUrl(src);
        if (url) { const a = el("a", { href: url, target: "_blank", rel: "noopener noreferrer" }, new URL(url).hostname.replace(/^www\./, "")); td.append(a); }
        tr.append(td);
      }
      tb.append(tr);
    }
    t.append(tb);
    return t;
  }

  function statRow(m) {
    const row = el("div", { class: "stat-row" });
    const det = seriesEntries(m.series[0], state.from);
    if (!det.length) return row;
    const last = det[det.length - 1], first = det[0];
    const wrap = el("div");
    wrap.append(el("div", { class: "stat-value" }, fmt(last[1], m)), el("div", { class: "stat-label" }, `Detroit, ${last[0]}`));
    row.append(wrap);
    if (m.series[1]) {
      const us = seriesEntries(m.series[1], state.from).find((p) => p[0] === last[0]);
      if (us) {
        const w = el("div");
        w.append(el("div", { class: "stat-label" }, `U.S. ${last[0]}: ${fmt(us[1], m)}`));
        row.append(w);
      }
    }
    if (first[0] !== last[0]) {
      const c = change(m, first, last);
      const word = c.verdict === "good" ? "▲ better" : c.verdict === "bad" ? "▼ worse" : c.verdict === "flat" ? "about the same" : "";
      row.append(el("div", { class: `delta ${c.verdict}` }, `${c.text} since ${first[0]} ${word ? "· " + word : ""}`.trim()));
    }
    return row;
  }

  function card(m) {
    const c = el("article", { class: "card", id: "m-" + m.id });
    c.append(el("div", { class: "tier" }, m.tier === "primary" ? "Primary metric" : "Secondary metric"));
    c.append(el("h3", {}, m.title));
    c.append(el("p", { class: "why" }, `${m.why} ${m.unit && !["$", "%"].includes(m.unit) ? "(" + m.unit + ")" : ""}`.trim()));
    c.append(statRow(m));
    const b = BRIEF && BRIEF.metrics[m.id];
    if (b) {
      const box = el("div", { class: "brief" });
      box.append(el("div", { class: "brief-label" }, briefLabel()), el("p", { class: "headline" }, b.headline), el("p", {}, b.briefing));
      c.append(box);
    }
    if (m.series.length > 1) {
      const lg = el("div", { class: "legend" });
      m.series.forEach((s, si) => {
        const item = el("span");
        const key = el("span", { class: "key" }); key.style.background = SERIES_VARS[si];
        item.append(key, document.createTextNode(s.name));
        lg.append(item);
      });
      c.append(lg);
    }
    const chart = el("div", { class: "chart" });
    c.append(chart);
    const foot = el("div", { class: "card-foot" });
    const src = el("div", { class: "src" });
    const url = safeUrl(m.source.url);
    src.append(document.createTextNode("Source: "));
    src.append(url ? el("a", { href: url, target: "_blank", rel: "noopener noreferrer" }, m.source.label) : document.createTextNode(m.source.label));
    if (m.note) src.append(el("p", { class: "note" }, m.note));
    const btn = el("button", { class: "ghost-btn", type: "button", "aria-expanded": "false" }, "Table");
    let tableEl = null;
    btn.addEventListener("click", () => {
      if (tableEl) { tableEl.remove(); tableEl = null; btn.setAttribute("aria-expanded", "false"); return; }
      tableEl = dataTable(m); c.append(tableEl); btn.setAttribute("aria-expanded", "true");
    });
    foot.append(src, btn);
    c.append(foot);
    return { node: c, chart, m };
  }

  let rendered = [];
  function renderCharts() {
    const root = document.getElementById("sections");
    root.replaceChildren();
    rendered = [];
    const order = [];
    for (const m of DATA.metrics) if (!order.includes(m.section)) order.push(m.section);
    for (const section of order) {
      const ms = DATA.metrics.filter((m) => m.section === section && (state.tier === "all" || m.tier === state.tier));
      if (!ms.length) continue;
      const sec = el("section", { class: "section" });
      sec.append(el("h2", {}, section));
      const grid = el("div", { class: "grid" });
      for (const m of ms) { const c = card(m); grid.append(c.node); rendered.push(c); }
      sec.append(grid);
      root.append(sec);
    }
    rendered.forEach((c) => drawChart(c.chart, c.m));
  }

  function renderBriefings() {
    if (!BRIEF) return;
    const ov = document.getElementById("overview");
    ov.append(el("div", { class: "brief-label" }, briefLabel() + " · written from the data below; check the charts"), el("p", {}, BRIEF.overview));
    ov.hidden = false;
    const grid = document.getElementById("mayor-briefs");
    for (const p of DATA.leaders.mayor) {
      const text = BRIEF.mayors[p.name];
      if (!text) continue;
      const box = el("div", { class: "brief" });
      const endY = p.end ? new Date(p.end).getUTCFullYear() : "now";
      box.append(el("h3", {}, `${p.name} (${new Date(p.start).getUTCFullYear()}–${endY})`), el("div", { class: "brief-label" }, briefLabel()), el("p", {}, text));
      grid.append(box);
    }
    grid.hidden = !grid.children.length;
  }

  function init() {
    renderNow();
    renderScorecard();
    renderBriefings();
    if (DATA.pending && DATA.pending.length) {
      const p = document.getElementById("pending");
      p.textContent = "Data still to load: " + DATA.pending.join("; ") + ". Add the API keys to .env and re-run the fetch.";
      p.hidden = false;
    }
    for (const [id, key, cast] of [["range", "from", Number], ["shade", "shade", String], ["tier", "tier", String]]) {
      document.getElementById(id).addEventListener("change", (e) => { state[key] = cast(e.target.value); renderCharts(); });
    }
    const toggle = document.getElementById("theme-toggle");
    const syncLabel = () => {
      const dark = document.documentElement.dataset.theme === "dark" ||
        (!document.documentElement.dataset.theme && matchMedia("(prefers-color-scheme: dark)").matches);
      toggle.textContent = dark ? "Light mode" : "Dark mode";
    };
    toggle.addEventListener("click", () => {
      const dark = toggle.textContent === "Dark mode";
      document.documentElement.dataset.theme = dark ? "dark" : "light";
      syncLabel();
    });
    syncLabel();
    renderCharts();
    let t;
    addEventListener("resize", () => { clearTimeout(t); t = setTimeout(() => rendered.forEach((c) => drawChart(c.chart, c.m)), 150); });
  }

  init();
})();
