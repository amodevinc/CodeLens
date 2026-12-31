"""Temporary cross-file review fixture. Do not merge."""

from app.changes import normalize


def clean_text(text):
    return normalize(text, False)
