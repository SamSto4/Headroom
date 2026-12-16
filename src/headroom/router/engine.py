"""`route(features, config) -> Suggestion`: which tier of agent fits this task.

Rules in code, no AI, no network. Every point of the score has a plain-English reason.
Design 8b: small = rename, typo, format, explain, read-only sweeps, one obvious file;
large = design, architecture, migration, security, concurrency, an unknown-cause bug, 3+ files
and several steps; medium = ordinary build and fix work. When unsure the answer is silence:
a wrong "use a smaller model" costs the user a retry.

The result is advice for Claude, never a switch: nothing here changes a model.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

from headroom.router import config as rconfig
from headroom.router import features as rfeatures
from headroom.router import rules

ABSTAIN_TEXT = {
    "disabled": "the router is switched off in router.json",
    "headless": "this is a headless agent run, not a person typing",
    "system_message": "the prompt has none of the user's own words (a system, agent or skill message)",
    "slash_command": "a slash command",
    "non_english": "the text is not English",
    "short_reply": "a short reply or an approval",
    "answer_to_question": "it answers Claude's last question",
    "user_named_model": "the user named a model or effort, and that always wins",
    "same_model": "the chat is already on this tier's model",
    "unknown_model": "the config names a model the router does not know",
    "low_confidence": "no clear signal, so the router stays out of the way",
}


@dataclass
class Suggestion:
    tier: str | None = None
    model: str | None = None
    effort: str | None = None
    agent: str | None = None
    skill_hint: str | None = None
    confidence: float = 0.0
    level: str | None = None  # 'delegate' | 'consider' | None (silent)
    reasons: list[str] = field(default_factory=list)
    abstain_reason: str | None = None  # a key of ABSTAIN_TEXT when silent
    steering: bool = False  # the user will probably steer: keep it inline

    def as_dict(self) -> dict:
        return asdict(self)


def _silent(code: str, **kw) -> Suggestion:
    return Suggestion(abstain_reason=code, **kw)


def _gate(f: rfeatures.Features, r: rules.Rules) -> str | None:
    """The abstain rules that need no scoring, in order."""
    t = r.thresholds
    if f.headless:
        return "headless"
    if f.is_system:
        return "system_message"
    if f.is_slash:
        return "slash_command"
    if f.non_english:
        return "non_english"
    if f.words < t["min_words"] or f.is_approval:
        return "short_reply"
    if f.prev_assistant_question and f.words <= t["answer_max_words"]:
        return "answer_to_question"
    if f.named_model:
        return "user_named_model"
    return None


def route(f: rfeatures.Features, cfg: rconfig.Config | None = None) -> Suggestion:
    cfg = cfg or rconfig.load()
    r = rules.load()
    if not cfg.enabled:
        return _silent("disabled")
    gate = _gate(f, r)
    if gate:
        return _silent(gate)

    p, t = r.points, r.thresholds
    pts = {"small": 0, "medium": 0, "large": 0}
    why: list[str] = []

    def add(tier: str, n: int, reason: str) -> None:
        pts[tier] += n
        why.append(f"{tier} +{n}: {reason}")

    text = f.text
    small_action = r.matches("small_action", text)
    sweep = r.matches("small_sweep", text)
    build = r.matches("build_verb", text)
    fix = r.matches("fix_verb", text)
    classes = [c for c in r.large_classes if any(x.search(text) for x in c.patterns)]
    action = build or fix
    pure_question = f.is_question and not action

    if pure_question and classes:
        why.append("note: it asks about a hard topic instead of asking for the work, so that does not make it large")
        classes = []

    if small_action:
        add("small", p["small_action"], "explain, rename, format, typo or docstring work")
    if sweep:
        add("small", p["small_sweep"], "a read-only sweep (find where something is used or listed)")
    if pure_question:
        add("small", p["small_question"], "it is a question to answer, not work to do")
    if (small_action or sweep) and f.n_files == 1 and not classes:
        add("small", p["small_single_file"], "one named file")

    small_wins = small_action or sweep
    if build:
        if classes or small_wins:
            add("medium", p["reduced_build_verb"], "a build verb, but it sits inside a smaller or larger kind of task")
        else:
            add("medium", p["build_verb"], "asks to add, change or write something")
    if fix:
        if classes or small_wins:
            add("medium", p["reduced_build_verb"], "a fix, but it sits inside a smaller or larger kind of task")
        else:
            add("medium", p["fix_verb"], "asks to fix or debug something")
    if action and (f.tests_named):
        add("medium", p["tests_named"], "it names tests, so the result can be checked")
    elif action and f.tests_in_repo:
        add("medium", p["tests_in_repo"], "the project has tests, so the result can be checked")
    if f.has_trace and action:
        add("medium", p["error_trace"], "an error trace was pasted to work from")
    if f.n_files == 2 and action:
        add("medium", p["two_files"], "two files: ordinary build work")

    large_total = 0
    hint = None
    for c in classes:
        n = min(c.points, r.large_class_cap - large_total)
        if n > 0:
            large_total += n
            add("large", n, c.label)
        if c.name == "unknown_cause":
            hint = r.skill_hints.get("unknown_cause")
    if f.n_files >= 3:
        add("large", p["three_plus_files"], f"{f.n_files} files named")
    several = f.n_bullets >= 3 or f.n_steps >= 2 or (f.n_steps >= 1 and f.n_files >= 3)
    if several:
        add("large", p["several_steps"], "several steps in one request")
        hint = hint or r.skill_hints.get("several_steps")

    order = ("medium", "small", "large")  # a tie goes to the ordinary tier
    ranked = sorted(order, key=lambda k: (-pts[k], order.index(k)))
    top, second = ranked[0], ranked[1]
    margin = pts[top] - pts[second]
    confidence = t["confidence_base"] + t["confidence_per_point"] * margin
    if pts[top] < t["min_top_points"]:
        confidence = min(confidence, t["confidence_base"])
    big_ctx = f.ctx_tokens is not None and f.ctx_tokens >= t["context_big_tokens"]
    if big_ctx and pts[top] >= t["min_top_points"] and top != "small":
        confidence += t["context_bonus"]
        why.append(f"note: the chat is long ({f.ctx_tokens:,} tokens), so a fresh agent starts lighter")
    confidence = round(min(confidence, 0.95), 3)

    tier = cfg.tiers[top]
    base = dict(tier=top, model=tier.model, effort=tier.effort, agent=tier.agent, confidence=confidence, reasons=why)
    if not tier.valid:
        return _silent("unknown_model", **{**base, "tier": top})
    if f.current_model and f.current_model == tier.model:
        return _silent("same_model", **base)
    if pts[top] == 0 or confidence < t["consider"]:
        return _silent("low_confidence", **base)

    level = "delegate" if confidence >= t["delegate"] else "consider"
    steering = f.visual_feedback or f.quoted_reply
    if steering:
        why.append("note: the user is giving visual feedback or replying to a quote and will likely steer, so this is only a light hint")
        if level == "delegate":
            level = "consider"
    skill = hint if top != "small" else r.skill_hints.get("small")
    return Suggestion(level=level, skill_hint=skill, steering=steering, **base)


def decide(prompt: str, transcript_path=None, cwd: str | None = None, hook_input: dict | None = None,
           config: rconfig.Config | None = None) -> Suggestion:
    """Features from a prompt (and its transcript), then the verdict."""
    return route(rfeatures.extract(prompt, transcript_path, cwd, hook_input), config)
