// Analytics component: Moments where you could have done better. Two kinds, newest or costliest first:
// a prompt the mod held that was sent unchanged (with links to the Plan and write step of each point it
// was missing), and a new task started in a chat already full of earlier work (what /clear could have
// saved, if the task was unrelated). No prompt text: scores, point names, times and token counts only.
// Data: GET /api/analytics/moments (headroom/analytics/moments.py). Drawn with window.Headroom.
// Metric in the chart: moments per day. One card: held prompts sent unchanged, new tasks in a full
// chat, their possible saving.
{
const H = window.Headroom;
const { esc, fmt } = H;

const when = (t) => {
  const d = new Date(t);
  return isNaN(d) ? "" : d.toLocaleString("en-GB", { weekday: "short", month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
};
const where = (p) => (p ? ` · ${esc(p)}` : "");
const more = (n) => (n ? `<p class="an-note">And ${n} more.</p>` : "");
// Only the app's own step links: a point name from the log never makes its own URL.
const step = (m) => (/^\/plan#step-[a-z]+$/.test(m.step) ? `<a href="${m.step}">${esc(m.title)}</a>` : esc(m.title));

window.Headroom.components["moments"] = {
  metrics(d) {
    const n = ((d.held || {}).count || 0) + ((d.carried || {}).count || 0);
    return [{ key: "moments", label: "Moments", value: String(n), change: null, series: d.series, unit: "count", format: (v) => H.plural(v, "moment") }];
  },
  cards: [
    {
      heading: "Moments",
      views: [
        {
          view: "Held prompts",
          render(el, d) {
            const held = d.held;
            if (!held || !held.count) { el.innerHTML = H.none("No held prompt was sent unchanged."); return; }
            el.innerHTML = `<ol class="an-rows">${held.rows.map((r) => `<li>
              <div class="an-row-top"><b>Sent a held prompt unchanged</b><span class="an-note">${esc(when(r.t))}${where(r.project)}</span></div>
              <p class="an-note">${r.score10 == null ? "" : `It scored ${esc(r.score10)}/10. `}${r.missing.length ? `Missing: ${r.missing.map(step).join(", ")}.` : ""}</p>
            </li>`).join("")}</ol>${more(held.left_off)}
            <p class="an-note">Each link opens the step it was missing on Plan and write.</p>`;
          },
        },
        {
          view: "Full chats",
          render(el, d) {
            const full = d.carried;
            if (!full || !full.count) { el.innerHTML = H.none("No new task started in a chat full of earlier work."); return; }
            el.innerHTML = `<ol class="an-rows">${full.rows.map((r) => `<li>
              <div class="an-row-top"><b>${esc(fmt(r.carried))} tokens carried</b><span class="an-note">${esc(when(r.t))}${where(r.project)}</span></div>
              <p class="an-note">Re-read by ${H.plural(r.replies, "reply", "replies")}.</p></li>`).join("")}</ol>${more(full.left_off)}`;
          },
        },
        {
          view: "Saving",
          render(el, d) {
            const full = d.carried;
            if (!full || !full.count) { el.innerHTML = H.none(); return; }
            el.innerHTML = H.figure(fmt(full.saving), `tokens /clear could have saved across ${H.plural(full.count, "task")}, if each was unrelated to the work before it. Headroom can't tell a new topic apart yet.`);
          },
        },
      ],
    },
  ],
};
}
