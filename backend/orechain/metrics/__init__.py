"""Metrics layer: prices, ratios, margins, balance, freshness, overview.

Computed per request from the fact tables with pandas, cached in-process for a few
minutes (``common.CACHE``); call ``invalidate_cache()`` after any write.
"""
from orechain.metrics.common import CACHE, invalidate_cache

__all__ = ["CACHE", "invalidate_cache"]
