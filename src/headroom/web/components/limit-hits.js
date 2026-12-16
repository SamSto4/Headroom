// Analytics component: Limit hits. How often Claude Code said a usage limit was reached, counted
// as hits, not records. Data: GET /api/analytics/limit-hits
// (headroom/analytics/limits.py over the store's limit_hits table). Drawn with window.Headroom.
// Metric in the chart: hits per day (per hour on Day), with its change. One card: hits per limit,
// the latest hits.
{
const H = window.Headroom;
const { esc } = H;
const names = { five_hour: "5-hour limit", seven_day: "7-day limit", unknown: "A limit (not named)" };
const limitName = (n) => names[n] || String(n).replace(/_/g, " ");
const at = (t) => {
  const d = new Date(t);
  return isNaN(d) ? "" : d.toLocaleString("en-GB", { weekday: "short", month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
};
const none = (el) => { el.innerHTML = H.none("Claude Code did not report reaching a usage limit in this timeframe."); };

window.Headroom.components["limit-hits"] = {
  metrics(d) {
    const s = d.series || {};
    return [{ key: "hits", label: "Limit hits", value: String(d.hits || 0), change: s.change_pct, series: d.series, unit: "count", format: (v) => H.plural(v, "hit") }];
  },
  cards: [
    {
      heading: "Limit hits",
      views: [
        {
          view: "By limit",
          render(el, d) {
            const rows = Object.entries(d.by_limit || {});
            if (!rows.length) { none(el); return; }
            el.innerHTML = H.bars(rows.map(([name, n], i) => ({ name: limitName(name), shown: String(n), parts: [{ value: n, color: `var(--data-${(i % 6) + 1})` }] })))
              + `<p class="an-note">${H.plural(d.hits, "limit hit")}, from ${H.plural(d.records, "Claude Code record")}. ${esc(d.rule || "")}</p>
              <p class="an-try"><b>Try:</b> split big tasks, start fresh chats, or try <code>/caveman</code> for shorter replies.</p>`;
          },
        },
        {
          view: "Latest",
          render(el, d) {
            const rows = (d.list || []).slice(-5).reverse();
            if (!rows.length) { none(el); return; }
            el.innerHTML = `<ol class="an-rows">${rows.map((h) => `<li><div class="an-row-top"><b>${esc(limitName(h.limit))}</b><span class="an-note">${esc(at(h.first_ts))}</span></div>
              <p class="an-note">${H.plural(h.records, "record")} in ${H.plural(h.chats, "chat")}${h.resets_at ? ` · reset ${esc(at(h.resets_at))}` : ""}</p></li>`).join("")}</ol>`;
          },
        },
      ],
    },
  ],
};
}
