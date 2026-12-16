"""Headroom's model router: an advisory hint naming the tier of agent that fits a task.

`engine.decide(prompt, ...)` is the one interface (`route(task_features) -> suggestion`):
our rules ship now, and other software can sit behind the same call later.
The router never switches a model. See `hook.py` for how the hint reaches Claude.
"""
