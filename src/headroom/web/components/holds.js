// Analytics component: Holds. What people did after the mod held a prompt: edited and improved it,
// sent it as it was, or left it. Data: GET /api/analytics/holds
// (headroom/analytics/holds.py over the mod's own logs). Drawn with window.Headroom. Metric in the
// chart: holds per day, with its change. One card: what happened after a hold (and the tips given
// instead), the points missing at hold, and how edited prompts did.
{
const H = window.Headroom;
const { pct } = H;
const none = (el) => { el.innerHTML = H.none("The mod holds a complex task that meets fewer than 3 of the 7 points. None was held in this timeframe."); };

window.Headroom.components["holds"] = {
  metrics(d) {
    const s = d.series || {};
    return [{ key: "holds", label: "Holds", value: String(d.holds || 0), change: s.change_pct, series: d.series, unit: "count", format: (v) => H.plural(v, "hold") }];
  },
  cards: [
    {
      heading: "Holds",
      views: [
        {
          view: "What you did next",
          render(el, d) {
            if (!d.holds) { none(el); return; }
            const after = [
              ["Edited, then sent", d.edited, "var(--data-1)"],
              ["Sent as it was", d.sent_unchanged, "var(--data-2)"],
              ["Dismissed", d.dismissed, "var(--data-3)"],
              ["No answer yet", d.unanswered, "var(--data-4)"],
            ];
            el.innerHTML = `<p class="an-note">${H.plural(d.holds, "hold")} in ${H.plural(d.chats, "chat")}.</p>`
              + H.bars(after.map(([name, n, color]) => ({ name, shown: `${n} · ${pct(n, d.holds)}`, parts: [{ value: n, color }] })), d.holds)
              + (d.tips ? `<p class="an-note">The coach also gave ${H.plural(d.tips, "tip")} instead of holding a prompt.</p>` : "");
          },
        },
        {
          view: "Points missing",
          render(el, d) {
            const rows = d.missing_at_hold || [];
            if (!rows.length) { el.innerHTML = H.none(); return; }
            el.innerHTML = H.bars(rows.map(([point, n]) => ({ name: point, shown: String(n), parts: [{ value: n, color: "var(--data-1)" }] })))
              + `<p class="an-note">Add the top one before you press Enter.</p>`;
          },
        },
        {
          view: "After editing",
          render(el, d) {
            if (!d.edited) { el.innerHTML = H.none("No held prompt was edited in this timeframe."); return; }
            const gain = d.average_gain == null ? "" : ` On average an edited prompt gained ${d.average_gain} points out of 10.`;
            el.innerHTML = H.figure(`${d.improved} of ${d.edited}`, `edited prompts scored higher than when held.${gain}`);
          },
        },
      ],
    },
  ],
};
}
