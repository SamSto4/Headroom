// Analytics component: Tokens per task by score. Complex tasks grouped by how many of the 7 points
// their prompt met, with the median tokens each band's tasks used. A band needs a few tasks before it
// shows a number. Not a controlled test: harder tasks may get both better prompts and more tokens.
// Data: GET /api/analytics/tokens-by-score (headroom/analytics/cost.py). Drawn with window.Headroom.
// No metric in the chart (its number compares two bands' medians, and a band needs 3 tasks to show
// one); one card: median tokens, tasks, redo share and follow-ups per band.
{
const H = window.Headroom;
const { esc, fmt } = H;
const SERIES = ["var(--data-1)", "var(--data-2)", "var(--data-3)", "var(--data-4)", "var(--data-5)", "var(--data-6)"];
const bands = (d) => (d.bands || []).map((b, i) => ({ ...b, color: SERIES[i % SERIES.length] }));
const coach = { held: "held by the coach", tip: "a tip", silent: "no note" };

window.Headroom.components["tokens-by-score"] = {
  cards: [
    {
      heading: "Tokens per task by score",
      views: [
        {
          view: "Median tokens",
          render(el, d) {
            if (d.empty) { el.innerHTML = H.none("No scored tasks in this timeframe. Bigger tasks get a score; pick a longer timeframe or keep using Claude Code."); return; }
            const head = d.weak != null && d.strong != null
              ? `A 0-2 point task used <b>${esc(fmt(d.weak))}</b> tokens; a 5-7 point one used <b>${esc(fmt(d.strong))}</b>.`
              : "Too few scored tasks in a band to compare yet.";
            el.innerHTML = `<p class="an-lead">${head} Median tokens per task, ${H.plural(d.tasks, "bigger task")}; a band shows a number from ${d.min_tasks} tasks.</p>`
              + H.bars(bands(d).map((b) => ({
                name: b.label,
                shown: b.median == null ? "too few" : `${fmt(b.median)} tokens`,
                parts: [{ value: b.median || 0, color: b.color }],
                note: coach[b.coach] || "",
              })))
              + `<p class="an-note">Not a controlled test: harder tasks can get both better prompts and more tokens.</p>`;
          },
        },
        {
          view: "Tasks",
          render(el, d) {
            if (d.empty || !(d.bands || []).length) { el.innerHTML = H.none(); return; }
            el.innerHTML = H.bars(bands(d).map((b) => ({ name: b.label, shown: String(b.tasks), parts: [{ value: b.tasks, color: b.color }] })));
          },
        },
        {
          view: "Redo share",
          render(el, d) {
            const known = bands(d).filter((b) => b.redo_share != null);
            if (!known.length) { el.innerHTML = H.none(); return; }
            el.innerHTML = H.bars(known.map((b) => ({ name: b.label, shown: `${b.redo_share}%`, parts: [{ value: b.redo_share, color: b.color }] })), 100)
              + `<p class="an-note">Tasks that needed a redo.</p>`;
          },
        },
        {
          view: "Follow-ups",
          render(el, d) {
            const known = bands(d).filter((b) => b.follow_ups != null);
            if (!known.length) { el.innerHTML = H.none(); return; }
            el.innerHTML = H.bars(known.map((b) => ({ name: b.label, shown: String(b.follow_ups), parts: [{ value: b.follow_ups, color: b.color }] })))
              + `<p class="an-note">Median follow-up prompts per task.</p>`;
          },
        },
      ],
    },
  ],
};
}
