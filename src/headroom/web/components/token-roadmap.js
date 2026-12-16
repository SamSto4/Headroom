// Analytics component: Token roadmap. Where the timeframe's tokens went, cached and new kept apart.
// Data: GET /api/analytics/token-roadmap (headroom/analytics/roadmap.py). Drawn with the page's
// helpers (window.Headroom, analytics.html). Metrics in the chart: Tokens, Cached, New and
// Sub-agents, each per day (per hour on Day) with its change. Under the chart: the one thing to
// change, then where the data starts (when the timeframe reaches back to it); cards: by project,
// regular agents and sub-agents, cached against new (with how Headroom counts against /stats).
{
const H = window.Headroom;
const { esc, fmt, pct } = H;
const CACHED = "var(--data-4)", NEW = "var(--data-1)";  // design system: cached Sky, new Blue
const tokens = (v) => `${v.toLocaleString("en-GB")} tokens`;
const part = (d, k) => (d.parts || {})[k] || d.series;
const sum = (s) => ((s && s.points) || []).reduce((a, p) => a + (p.value || 0), 0);

function lever(d) {
  const l = d.lever;
  if (!l) return `<p class="an-try">Nothing stands out in this timeframe. Keep doing what you're doing.</p>`;
  return `<div class="an-try"><p><b>One thing to change: ${esc(l.title)}.</b> ${esc(l.why)}</p>
    <p><b>Try:</b> ${esc(l.action)} Saves ${esc(fmt(l.saving))} ${esc(l.saving_of)} a week (estimate).</p></div>`;
}

// What the timeframe is missing. Claude Code clears old chat logs and Headroom cannot count what is
// gone. With Claude Code's own list of days (its stats cache) the note names the days it recorded
// activity on that have no chat left, as runs of days, the first few and then a count; the full
// list is the note's tooltip. Without that list, or with no such day, it names the earliest reply
// Headroom has and says cleared chats are not counted. Neither says the days around it are
// complete: a chat from the first day can outlive the ones next to it. The data sends the first
// day only when the timeframe reaches back to it.
const noon = (iso) => new Date(iso + "T12:00:00Z");
const dayOf = (iso, year) => noon(iso).toLocaleDateString("en-GB", { day: "numeric", month: "short", ...(year ? { year: "numeric" } : {}), timeZone: "UTC" });

// "2026-03-05", "2026-03-06", "2026-03-09" -> [["2026-03-05", "2026-03-06"], ["2026-03-09"]]
function runs(days) {
  const out = [];
  for (const d of days) {
    const last = out[out.length - 1];
    if (last && noon(d) - noon(last[last.length - 1]) === 86400000) last.push(d);
    else out.push([d]);
  }
  return out;
}

function span(run, year) {
  const [a, b] = [run[0], run[run.length - 1]];
  if (a === b) return dayOf(a, year);
  const [x, y] = [noon(a), noon(b)];
  const sameMonth = x.getUTCMonth() === y.getUTCMonth() && x.getUTCFullYear() === y.getUTCFullYear();
  return `${sameMonth ? x.getUTCDate() : dayOf(a, year)} to ${dayOf(b, year)}`;
}

function gone(days) {
  const n = days.length, many = n !== 1;
  const year = new Set(days.map((d) => d.slice(0, 4))).size > 1;
  const r = runs(days).map((run) => ({ run, text: span(run, year) }));
  let list;
  if (r.length <= 4) list = r.length > 1 ? `${r.slice(0, -1).map((x) => x.text).join(", ")} and ${r[r.length - 1].text}` : r[0].text;
  else {
    const rest = n - r.slice(0, 3).reduce((a, x) => a + x.run.length, 0);
    list = `${r.slice(0, 3).map((x) => x.text).join(", ")} and ${rest} more days`;
  }
  const all = days.map((d) => dayOf(d, true)).join(", ");
  return `<p class="an-note" title="${esc(all)}">${n} ${many ? "days" : "day"} in this timeframe ${many ? "have" : "has"} no chats left to count, though Claude Code recorded activity on ${many ? "them" : "it"}: ${esc(list)}.</p>`;
}

function coverage(d) {
  const c = d.coverage;
  if (!c) return "";
  if (Array.isArray(c.missing) && c.missing.length) return gone(c.missing);
  if (!c.since) return "";
  return `<p class="an-note">Counting the chats Claude Code still keeps, from ${esc(dayOf(c.since, true))}. Chats it has cleared aren't counted.</p>`;
}

// The projects that used the most: their tokens, cached or new, as list rows.
const projects = (d, k) => (d.projects || []).map((p) => ({
  name: p.name,
  value: p[k],
  shown: fmt(p[k]),
  note: k === "total" ? `${pct(p.cached, p.total)} cached${p.helper_share >= 0.2 ? ` · ${Math.round(100 * p.helper_share)}% by sub-agents` : ""}` : "",
}));

// Regular agents and sub-agents: each one's tokens, cached or new.
function agents(d, k) {
  const t = d.total, sub = d.helpers;
  if (!t || !t.total || !sub) return null;
  return [
    { name: "Regular agents", value: t[k] - sub[k] },
    { name: "Sub-agents", value: sub[k] },
  ];
}

window.Headroom.components["token-roadmap"] = {
  metrics(d) {
    const t = d.total || { total: 0, cached: 0, new: 0 }, sub = d.helpers || { total: 0 };
    const change = (s) => (s && s.change_pct != null ? s.change_pct : null);
    return [
      { key: "tokens", label: "Tokens", value: fmt(t.total), change: change(d.series), series: d.series, unit: "tokens", format: tokens },
      { key: "cached", label: "Cached", value: fmt(t.cached), change: change(part(d, "cached")), series: part(d, "cached"), unit: "tokens", format: tokens },
      { key: "new", label: "New", value: fmt(t.new), change: change(part(d, "new")), series: part(d, "new"), unit: "tokens", format: tokens },
      { key: "sub", label: "Sub-agents", value: fmt(sub.total || sum(part(d, "sub_agents"))), change: change(part(d, "sub_agents")), series: part(d, "sub_agents"), unit: "tokens", format: tokens },
    ];
  },
  note: (d) => (d.empty || !d.total ? "" : lever(d) + coverage(d)),
  cards: [
    {
      heading: "By project",
      views: [
        { view: "Tokens", render(el, d) { el.innerHTML = (d.projects || []).length ? H.list(projects(d, "total")) : H.none(); } },
        { view: "Cached", render(el, d) { el.innerHTML = (d.projects || []).length ? H.list(projects(d, "cached")) : H.none(); } },
        { view: "New", render(el, d) { el.innerHTML = (d.projects || []).length ? H.list(projects(d, "new")) : H.none(); } },
      ],
    },
    {
      heading: "Regular agents and sub-agents",
      views: [
        { view: "Tokens", render(el, d) { const r = agents(d, "total"); el.innerHTML = r ? H.list(r.map((x) => ({ ...x, shown: fmt(x.value) }))) : H.none(); } },
        { view: "Cached", render(el, d) { const r = agents(d, "cached"); el.innerHTML = r ? H.list(r.map((x) => ({ ...x, shown: fmt(x.value) }))) : H.none(); } },
        { view: "New", render(el, d) { const r = agents(d, "new"); el.innerHTML = r ? H.list(r.map((x) => ({ ...x, shown: fmt(x.value) }))) : H.none(); } },
      ],
    },
    {
      heading: "Cached against new",
      views: [
        {
          view: "Tokens",
          render(el, d) {
            const t = d.total;
            if (!t || !t.total) { el.innerHTML = H.none(); return; }
            el.innerHTML = H.split([
              { name: "Cached", value: t.cached, color: CACHED, shown: `${fmt(t.cached)} · ${pct(t.cached, t.total)}` },
              { name: "New", value: t.new, color: NEW, shown: `${fmt(t.new)} · ${pct(t.new, t.total)}` },
            ]) + `<p class="an-note">Cached: Claude re-reading the chat it already saw. New: read for the first time, or written by Claude. ${esc(fmt(t.output))} of the new tokens were written by Claude.</p>
              <p class="an-note">Headroom counts each reply once. Claude's /stats adds up every log line, and a reply takes one line per block (thinking, text, tool call), so its totals are higher.</p>`;
          },
        },
      ],
    },
  ],
};
}
