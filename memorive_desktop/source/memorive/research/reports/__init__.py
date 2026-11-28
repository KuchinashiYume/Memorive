"""Research reports: daily, weekly and monthly digests of changes in the library and research. The
research runtime renders them on schedule (digest.py, renderer.py, policy.py, api_briefing.py,
periodic.py, schedule.py, identity.py, models.py, digest_builder.py, library_projection.py). cli.py
(python -m memorive.research.reports, also called by the test console) builds one by hand.
"""

from memorive.research.reports.digest import GENERATOR_VERSION, build_digest

__all__ = ["GENERATOR_VERSION", "build_digest"]

# COMPATIBILITY (兼容): names this package offered before, kept for code that imports them here.
from memorive.research.reports.source import load_source_snapshot
__all__ = [*__all__, 'load_source_snapshot']
