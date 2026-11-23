"""COMPATIBILITY (兼容): the earlier import place of memorive/models/gateway/cache_session.py.

Nothing in the app imports it here any more; tests/test_shared_prompt_cache_session.py does.
"""
from memorive.models.gateway.cache_session import *  # noqa: F401,F403
