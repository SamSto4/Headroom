// Analytics component: Context tax. When a new task starts in an old chat, everything from the tasks
// before it is re-read on each of its replies. Counts what the later tasks carried, past the chat's
// own startup. Data: GET /api/analytics/context-tax (headroom/analytics/cost.py). Drawn with
// window.Headroom. No metric in the chart (its number is a share); one card: re-read tokens per
// project, what a later task carried, and the share of all tokens.
{
const H = window.Headroom;
const { esc, fmt } = H;
const empty = (el) => { el.innerHTML = H.none("No task in this timeframe followed earlier work in the same chat."); };

window.Headroom.components["context-tax"] = {
  cards: [
    {
      heading: "Context tax",
      views: [
        {
          view: "By project",
          render(el, d) {
            if (d.empty) { empty(el); return; }
            const rows = d.projects || [];
            el.innerHTML = `<p class="an-lead">${H.plural(d.tasks, "task")} started in a chat that already had work in it. Their replies re-read <b>${esc(fmt(d.tax || 0))}</b> tokens of earlier tasks.</p>`
              + (rows.length ? H.bars(rows.map((p) => ({ name: p.project, shown: `${fmt(p.tax)} tokens`, parts: [{ value: p.tax, color: "var(--data-1)" }] }))) : "")
              + `<p class="an-try"><b>Try:</b> when you switch to a new task, /clear first. If you need the old work, ask for a short handoff note and paste it after.</p>`;
          },
        },
        {
          view: "Carried",
          render(el, d) {
            if (d.empty || d.median_carried == null) { empty(el); return; }
            el.innerHTML = H.figure(fmt(d.median_carried), "tokens of earlier work a typical later task began with.")
              + `<p class="an-note">${d.big} of ${H.plural(d.tasks, "task")} carried over ${esc(fmt(d.big_at).replace(".0", ""))} tokens of earlier work.</p>`;
          },
        },
        {
          view: "Share of tokens",
          render(el, d) {
            if (d.share == null) { empty(el); return; }
            el.innerHTML = H.split([
              { name: "Re-reading earlier tasks", value: d.share, color: "var(--data-1)", shown: `${d.share}%` },
              { name: "Everything else", value: 100 - d.share, color: "var(--data-4)", shown: `${100 - d.share}%` },
            ]);
          },
        },
      ],
    },
  ],
};
}
