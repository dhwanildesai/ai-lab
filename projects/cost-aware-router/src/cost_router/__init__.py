"""Learn from eval results when a small model is good enough, and report $/task vs. quality."""

from .data import Outcome, Record, load_jsonl, simulate
from .router import BucketRouter

__all__ = ["BucketRouter", "Outcome", "Record", "load_jsonl", "simulate"]
