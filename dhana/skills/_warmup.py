"""Loaded once at start-up so the first real skill call is fast."""
import dhana.speak  # noqa: F401


def run(ctx):
    return {}
