"""Normalized conversation graph validation need only read each node's parent once."""
import copy
import json

import pytest

from memorive.sessions.refinement import graph
from memorive.sessions.refinement.provider_adapter import build_synthetic_snapshot
from tests.modules.knowledge_feedback.test_export_snapshot_contract import NOW, make_envelope, make_export, message


class CountedNodes(dict):
    def __init__(self, nodes):
        super().__init__(nodes)
        self.reads = 0

    def __getitem__(self, key):
        self.reads += 1
        return super().__getitem__(key)


@pytest.mark.parametrize("case", ["empty", "orphans", "branched", "two cycles", "long", "malformed"])
def test_cycle_members_and_traversal_cost(case, record_property):
    parents = {
        "empty": {},
        "orphans": {"a": "outside", "b": None, "c": "a"},
        "branched": {"a": None, "b": "a", "c": "a", "d": "c"},
        "two cycles": {"tail": "a", "a": "b", "b": "c", "c": "a", "d": "d", "extra": "tail"},
        "long": {str(i): str(i - 1) if i else None for i in range(750)},
        "malformed": {"a": "b", "b": None},
    }[case]
    nodes = CountedNodes({k: {"parent_id": v} for k, v in parents.items()})
    if case == "malformed":
        nodes["b"].clear()
    original = copy.deepcopy(dict(nodes))
    if case == "malformed":
        with pytest.raises(KeyError) as caught:
            graph._cycle_nodes(nodes)
        observation = [type(caught.value).__name__, str(caught.value)]
    else:
        cycle = graph._cycle_nodes(nodes)
        observation = sorted(cycle)
        assert cycle == ({"a", "b", "c", "d"} if case == "two cycles" else set())
    record_property("observation", json.dumps(observation))
    record_property("parent_reads", nodes.reads)
    assert nodes == original
    if case == "long":
        assert nodes.reads <= len(nodes)


@pytest.mark.parametrize("cycle", [False, True])
def test_normalized_graph_result_hash_order_and_errors(cycle, record_property):
    parents = [("z", "a"), ("b", "missing"), ("a", "z" if cycle else None), ("c", "a")]
    export = make_export([{"conversation_id": "study", "title": "Synthetic", "messages":
                           [message(k, f"Text {k}", parent_id=parent) for k, parent in parents], "attachments": []}])
    snapshot = build_synthetic_snapshot(snapshot_id="snap", envelope=make_envelope(), export=export, captured_at=NOW)
    original = copy.deepcopy((export, snapshot))
    if cycle:
        with pytest.raises(graph.ConversationContractError, match="^GRAPH_CYCLE$") as caught:
            graph.build_normalized_graph(graph_id="graph", snapshot=snapshot, export=export)
        observation = [type(caught.value).__name__, str(caught.value)]
    else:
        observation = graph.build_normalized_graph(graph_id="graph", snapshot=snapshot, export=export)
        assert observation == graph.validate_normalized_graph(observation)
        assert [n["message_id"] for n in observation["nodes"]] == ["a", "b", "c", "z"]
        assert observation["orphan_message_ids"] == ["b"]
    assert (export, snapshot) == original
    record_property("observation", json.dumps(observation, sort_keys=True, ensure_ascii=True))
