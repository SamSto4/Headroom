// Analytics component: Model usage. Which models did the work, and their share of the tokens
// (cached and new together), sub-agents included. Data: GET /api/analytics/model-usage
// (headroom/analytics/usage.py over turns.model and agent_turns.model). Drawn with window.Headroom.
// No metric in the chart (its number is a model's name); one card: by model, as tokens, replies or
// the sub-agents' share.
{
const H = window.Headroom;
const { esc, fmt } = H;
const models = (d) => d.models || [];
const COLOURS = ["var(--data-1)", "var(--data-2)", "var(--data-3)", "var(--data-4)", "var(--data-5)", "var(--data-6)"];

window.Headroom.components["model-usage"] = {
  cards: [
    {
      heading: "By model",
      views: [
        {
          view: "Tokens",
          render(el, d) {
            if (!models(d).length) { el.innerHTML = H.none("No replies in this timeframe."); return; }
            const top = d.models[0];
            el.innerHTML = H.list(models(d).map((m) => ({ name: m.model, value: m.tokens, shown: `${fmt(m.tokens)} · ${m.share}%` })))
              + `<p class="an-note">${esc(top.model)} did ${top.share}% of the work. A big model on small tasks uses up the limit faster.</p>`;
          },
        },
        {
          view: "Replies",
          render(el, d) {
            if (!models(d).length) { el.innerHTML = H.none(); return; }
            el.innerHTML = H.list(models(d).map((m) => ({ name: m.model, value: m.replies, shown: m.replies.toLocaleString("en-GB") })));
          },
        },
        {
          view: "Sub-agent share",
          render(el, d) {
            if (!models(d).length) { el.innerHTML = H.none(); return; }
            el.innerHTML = H.bars(models(d).map((m, i) => ({ name: m.model, shown: `${m.helper_share}%`, parts: [{ value: m.helper_share, color: COLOURS[i % COLOURS.length] }] })), 100)
              + `<p class="an-note">The share of each model's tokens spent by sub-agents.</p>`;
          },
        },
      ],
    },
  ],
};
}
