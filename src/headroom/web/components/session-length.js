// Analytics component: Session length. How long chats run, counting only active time (a break of
// more than 30 minutes between replies is left out), and how much of the tokens went to long
// chats. Data: GET /api/analytics/session-length (headroom/analytics/usage.py). Drawn with
// window.Headroom. Metric in the chart: the median length of the chats begun each day (minutes,
// its own scale). One card: tokens and chats per chat length, long chats' share.
{
const H = window.Headroom;
const { fmt } = H;
const SERIES = ["var(--data-1)", "var(--data-2)", "var(--data-3)", "var(--data-4)", "var(--data-5)", "var(--data-6)"];
const buckets = (d) => (d.buckets || []).map((b, i) => ({ ...b, color: SERIES[i % SERIES.length] }));
const none = (el) => { el.innerHTML = H.none("No chats in this timeframe."); };

window.Headroom.components["session-length"] = {
  metrics(d) {
    return [{
      key: "minutes", label: "Typical chat", value: d.median_minutes == null ? "–" : `${d.median_minutes} min`,
      change: null, series: d.series, unit: "minutes", gap: null, format: (v) => `${v} min`,
    }];
  },
  cards: [
    {
      heading: "Chat length",
      views: [
        {
          view: "Tokens",
          render(el, d) {
            if (d.empty) { none(el); return; }
            const head = d.long_chats
              ? `${d.long_share}% of tokens went to ${H.plural(d.long_chats, "chat")} over ${d.long_hours} hours.`
              : `No chat ran over ${d.long_hours} hours.`;
            el.innerHTML = `<p class="an-note">${head} Tokens per chat length, active time only (breaks over 30 minutes are left out):</p>`
              + H.bars(buckets(d).map((b) => ({ name: b.label, shown: `${fmt(b.tokens)} · ${b.share}%`, parts: [{ value: b.tokens, color: b.color }] })))
              + (d.long_chats ? `<p class="an-try"><b>Try:</b> in a long chat, ask for a handoff note, then /clear and paste it. Each reply in a long chat re-reads everything before it.</p>` : "");
          },
        },
        {
          view: "Chats",
          render(el, d) {
            if (d.empty || !(d.buckets || []).length) { none(el); return; }
            el.innerHTML = H.bars(buckets(d).map((b) => ({ name: b.label, shown: String(b.chats), parts: [{ value: b.chats, color: b.color }] })));
          },
        },
        {
          view: "Long chats",
          render(el, d) {
            if (d.long_share == null) { none(el); return; }
            el.innerHTML = H.split([
              { name: `Chats over ${d.long_hours} hours`, value: d.long_share, color: "var(--data-1)", shown: `${d.long_share}%` },
              { name: "Shorter chats", value: 100 - d.long_share, color: "var(--data-4)", shown: `${100 - d.long_share}%` },
            ]) + `<p class="an-note">Share of all tokens.</p>`;
          },
        },
      ],
    },
  ],
};
}
