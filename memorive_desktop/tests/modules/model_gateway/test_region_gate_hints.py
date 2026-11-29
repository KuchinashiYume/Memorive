"""Doing what the region check's message says lets the call through.

The region check (models/gateway/region_gate.py) lets an overseas API through only when an allowed
geo source is chosen with an environment variable and the geo source and the provider go through the
same explicit proxy (the system proxy or HTTPS_PROXY), with an exit outside mainland China. A direct
or TUN route is blocked. The message for an unknown exit used to ask for "a trusted HTTPS geo source"
without naming the setting, and the message for a mainland exit told the user to turn on TUN, which
is blocked too. Here the user starts from a direct connection, reads the message, applies the setting
it names and a proxy, and the check passes. The proxy and the geo lookup are stand-ins; the check is
the real one.
"""
from __future__ import annotations

import os
import re
from unittest.mock import patch

from memorive.models.gateway.config import SlotConfig
from memorive.models.gateway.region_gate import _route_binding, _route_context, preflight_for_slot

PROXIES = "memorive.models.gateway.region_gate.urllib.request.getproxies"
BYPASS = "memorive.models.gateway.region_gate.urllib.request.proxy_bypass"


def slot():
    return SlotConfig(task_type="analysis", enabled=True, provider="openai", model_id="gpt-x",
                      endpoint="https://api.example/v1")


def lookup(country):
    """The geo lookup as the default one answers it through the current proxy."""
    def probe(the_slot):
        context = _route_context(the_slot)
        return {"country_code": country if context["valid"] else None, "geo_provider": context["geo_provider"],
                "geo_source_id": context["geo_source_id"], "transport": "https",
                "egress_route_id": context["egress_route_id"], "route_binding": _route_binding(the_slot)}
    return probe


def test_the_setting_the_unknown_exit_message_names_lets_the_call_through():
    environment = {name: value for name, value in os.environ.items()
                   if name != "MEMORIVE_MODEL_GATEWAY_GEO_URL" and "PROXY" not in name.upper()}
    with patch.dict(os.environ, environment, clear=True), patch(BYPASS, return_value=False):
        with patch(PROXIES, return_value={}):  # a direct connection (or TUN), no geo source chosen
            blocked = preflight_for_slot(slot(), probe=lookup("JP"))
        assert blocked["reason"] == "region_unknown" and blocked["gated"]
        named = re.findall(r"([A-Z][A-Z0-9_]+)，值填 (https://[^\s（），；]+)", blocked["message"])
        assert named, blocked["message"]
        os.environ.update(dict(named))
        assert "HTTPS_PROXY" in blocked["message"]
        with patch(PROXIES, return_value={"https": "http://127.0.0.1:7890"}):
            passed = preflight_for_slot(slot(), probe=lookup("JP"))
            mainland = preflight_for_slot(slot(), probe=lookup("CN"))
    assert passed["ok"] and not passed["gated"] and passed["region"] == "JP"
    # With the same proxy and a mainland exit, the message asks for another exit of that proxy, not TUN.
    assert mainland["reason"] == "region_cn_blocked"
    assert "HTTPS_PROXY" in mainland["message"]
