// Analytics component: Startup weight. What each chat reads before you type (CLAUDE.md, tools,
// skills, memory), taken from the first reply's input, and what re-reading it on every reply cost.
// Data: GET /api/analytics/startup-weight (headroom/analytics/cost.py). Drawn with window.Headroom.
// No metric in the chart (its number is a median, no count over time); one card: by project,
// chats started against continued, and its share of all tokens.
{
const H = window.Headroom;
const { esc, fmt } = H;
const lead = (d) => `<p class="an-lead">A typical chat loads <b>${esc(fmt(d.median))}</b> tokens before you type (${H.plural(d.chats, "chat")}). Every reply re-reads them.</p>`;
const none = (el, d) => {
  const left = d.continued ? ` ${H.plural(d.continued, "chat")} continued an earlier one, so ${d.continued === 1 ? "it isn't" : "they aren't"} counted.` : "";
  el.innerHTML = H.none(`No chats started in this timeframe.${left}`);
};

window.Headroom.components["startup-weight"] = {
  cards: [
    {
      heading: "Startup weight",
      views: [
        {
          view: "By project",
          render(el, d) {
            if (d.empty) { none(el, d); return; }
            const rows = d.projects || [];
            el.innerHTML = lead(d)
              + (rows.length ? H.bars(rows.map((p) => ({ name: p.project, shown: `${fmt(p.median)} tokens`, parts: [{ value: p.median, color: "var(--data-1)" }], note: H.plural(p.chats, "chat") }))) : "")
              + (d.largest == null ? "" : `<p class="an-note">The heaviest chat read ${esc(fmt(d.largest))} tokens before the first prompt.</p>`)
              + `<p class="an-try"><b>Try:</b> keep CLAUDE.md short and turn off tools and skills a project doesn't use. Everything loaded at the start is paid for on every reply.</p>`;
          },
        },
        {
          view: "Started or continued",
          render(el, d) {
            const started = d.chats || 0, continued = d.continued || 0;
            if (!started && !continued) { el.innerHTML = H.none(); return; }
            el.innerHTML = H.split([
              { name: "Started fresh", value: started, color: "var(--data-1)", shown: String(started) },
              { name: "Continued (forked or resumed)", value: continued, color: "var(--data-2)", shown: String(continued) },
            ]) + `<p class="an-note">Continued chats are left out of the startup numbers.</p>`;
          },
        },
        {
          view: "Share of tokens",
          render(el, d) {
            if (d.share == null) { el.innerHTML = H.none(); return; }
            el.innerHTML = H.split([
              { name: "Re-reading the start", value: d.share, color: "var(--data-1)", shown: `${d.share}%` },
              { name: "Everything else", value: 100 - d.share, color: "var(--data-4)", shown: `${100 - d.share}%` },
            ]);
          },
        },
      ],
    },
  ],
};
}
