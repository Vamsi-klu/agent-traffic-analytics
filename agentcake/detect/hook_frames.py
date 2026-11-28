"""Whose code a watched DOM lookup's stack trace shows: a frame of code Puppeteer evaluated (its pptr: source URL, or
__puppeteer_evaluation_script__ in older versions) or of code Playwright evaluated (UtilityScript's evaluate of code
that has no address), as against the same words inside a page's own script address or function name. env_signals
keeps the answers beside each lookup's flags (which only say that the words appear somewhere in the stack), and the
environment rules that name a tool read them. The patterns are the rule table's signals.hook_frames.

    frames(stack, patterns=None) -> {name: bool} per pattern; {} when the page kept no stack text, or an empty one
                                     (unknown)
"""
import re
from functools import lru_cache

from agentcake.detect.env_rules import load_rules


@lru_cache(maxsize=None)
def _compiled(items):
    return tuple((name, re.compile(pattern)) for name, pattern in items)


def frames(stack, patterns=None):
    """Whether the kept stack text shows each tool's own frame."""
    if not isinstance(stack, str) or not stack.strip():
        return {}
    table = patterns if patterns is not None else load_rules().signals["hook_frames"]
    return {name: bool(pattern.search(stack)) for name, pattern in _compiled(tuple(sorted(table.items())))}
