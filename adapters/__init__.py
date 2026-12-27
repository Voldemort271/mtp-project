"""Benchmark/language adapters for the corpus builder.

A language adapter owns everything specific to a target language and
benchmark (checkouts, test selection, fault lines, mutation, execution and
coverage), while :mod:`adapters.builder` owns the generic orchestration
(parallelism, checkpoints, pair-schema rows and CSV writing). This lets a new
language/benchmark (e.g. Java/Defects4J) plug into the same pipeline without
forking the builder.
"""

from .base import BenchmarkAdapter, VersionContext

__all__ = ["BenchmarkAdapter", "VersionContext"]
