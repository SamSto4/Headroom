// Analytics component: Nudges that helped. For each nudge, how often people did what it suggested
// when they saw it, against the small share it was held back from, and tokens per prompt before and
// after it. Data: GET /api/analytics/nudges-helped (headroom/analytics/nudges.py).
// Drawn with window.Headroom. Metric in the chart: nudges shown per day, with its change. One card:
// take-up when shown against held back per nudge, the verdict per nudge, tokens before and after.
{
const H = window.Headroom;
const { esc } = H;
const SHOWN = "var(--data-1)", HELD_BACK = "var(--data-2)";
const rate = (r) => (r == null ? "no data yet" : `${Math.round(100 * r)}%`);
const verdicts = { helped: "Helped", no_clear_effect: "No clear effect", too_early: "Too early to tell" };
const tag = (n) => `<span class="an-tag${n.verdict === "helped" ? " good" : ""}">${esc(verdicts[n.verdict] || n.verdict)}</span>`;
const change = (c) => (c == null ? "no data yet" : `${c > 0 ? "+" : c < 0 ? "−" : ""}${Math.round(100 * Math.abs(c))}%`);

window.Headroom.components["nudges-helped"] = {
  metrics(d) {
    const s = d.series || {}, shown = (d.nudges || []).reduce((a, n) => a + n.shown, 0);
    return [{ key: "nudges", label: "Nudges shown", value: String(shown), change: s.change_pct, series: d.series, unit: "count", format: (v) => `${H.plural(v, "nudge")} shown` }];
  },
  cards: [
    {
      heading: "Nudges",
      views: [
        {
          view: "Take-up",
          render(el, d) {
            if (d.empty || !(d.nudges || []).length) { el.innerHTML = H.none("No nudges yet. Install the skills (headroom skills install), restart Claude Code and keep working."); return; }
            const shown = d.nudges.reduce((a, n) => a + n.shown, 0), taken = d.nudges.reduce((a, n) => a + n.accepted_shown, 0);
            el.innerHTML = `<p class="an-note">${taken} of ${H.plural(shown, "nudge")} shown ${taken === 1 ? "was" : "were"} taken.</p>`
              + H.key([{ name: "After seeing it", color: SHOWN }, { name: "Nudge held back", color: HELD_BACK }])
              + `<ul class="an-rows">${d.nudges.map((n) => `<li>
                <div class="an-row-top"><b>${esc(n.id)}</b><span class="an-note">Suggests /${esc(n.skill)} · fired ${H.plural(n.shown + n.held_back, "time")}</span></div>
                ${H.bars([
                  { name: "After seeing it", shown: `${rate(n.shown_rate)} · ${n.accepted_shown} of ${n.shown}`, parts: [{ value: 100 * (n.shown_rate || 0), color: SHOWN }] },
                  { name: "Held back", shown: `${rate(n.held_back_rate)} · ${n.accepted_held_back} of ${n.held_back}`, parts: [{ value: 100 * (n.held_back_rate || 0), color: HELD_BACK }] },
                ], 100)}</li>`).join("")}</ul>
              <p class="an-note">Each nudge is held back at random 1 time in 10, as a baseline. Only the suggested command counts (or /clear for a handoff).</p>`;
          },
        },
        {
          view: "Verdict",
          render(el, d) {
            if (!(d.nudges || []).length) { el.innerHTML = H.none(); return; }
            el.innerHTML = `<ul class="an-rows">${d.nudges.map((n) => {
              const why = n.verdict === "too_early"
                ? `Needs ${d.min_group} shown and ${d.min_group} held back (${n.shown} and ${n.held_back} so far).`
                : n.lift == null ? "" : `${H.plural(n.lift_points, "point")} ${n.lift >= 0 ? "more" : "fewer"} people did it after seeing it.`;
              return `<li><div class="an-row-top"><b>${esc(n.id)}</b>${tag(n)}</div>${why ? `<p class="an-note">${esc(why)}</p>` : ""}</li>`;
            }).join("")}</ul>`;
          },
        },
        {
          view: "Tokens",
          render(el, d) {
            if (!(d.nudges || []).length) { el.innerHTML = H.none(); return; }
            const line = (g, what) => `<p class="an-note">${what}: <b>${esc(change(g.change))}</b>${g.n ? ` (${g.before.toLocaleString("en-GB")} → ${g.after.toLocaleString("en-GB")} per prompt, middle of ${H.plural(g.n, "chat")})` : ""}</p>`;
            el.innerHTML = `<ul class="an-rows">${d.nudges.map((n) => `<li><div class="an-row-top"><b>${esc(n.id)}</b></div>${
              n.tokens_note === "new_chat" ? `<p class="an-note">Not compared: taking it means /clear, which starts a new chat.</p>`
              : n.tokens ? line(n.tokens.shown, "After the nudge") + line(n.tokens.held_back, "Nudge held back") : H.none()
            }</li>`).join("")}</ul><p class="an-note">The ${d.token_window} prompts after the nudge against the ${d.token_window} before it, in the same chat.</p>`;
          },
        },
      ],
    },
  ],
};
}
