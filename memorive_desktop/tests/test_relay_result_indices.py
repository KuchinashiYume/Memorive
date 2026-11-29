"""Returned embedding and rerank indices must be integer positions."""
import json

import pytest

from memorive.models.gateway.model_api_relay import RelayContractError, RelayProtocolRegistry


def parse(protocol, indices):
    embedding = protocol == "OPENAI_EMBEDDINGS"
    field = "data" if embedding else "results"
    payload = {field: [
        {"index": index, **({"embedding": [i + 1]} if embedding else {"score": i / 2})}
        for i, index in enumerate(indices)
    ]}
    return RelayProtocolRegistry().parse_response(
        protocol, {"protocol_family": protocol}, 200, "application/json",
        json.dumps(payload).encode(), expected_count=len(indices))


@pytest.mark.parametrize("protocol", ["OPENAI_EMBEDDINGS", "PROVIDER_RERANK"])
@pytest.mark.parametrize("indices", [[False, True], [0.0, 1]])
def test_non_integer_indices(protocol, indices):
    with pytest.raises(RelayContractError, match="ORDER_INVALID"):
        parse(protocol, indices)


def test_mixed_rerank_indices():
    with pytest.raises(RelayContractError, match="RERANK_ORDER_INVALID"):
        parse("PROVIDER_RERANK", [0, "1"])


def test_order_and_binding():
    assert parse("OPENAI_EMBEDDINGS", [0, 1])["embeddings"] == [[1], [2]]
    assert parse("PROVIDER_RERANK", [1, 0])["results"] == [
        {"index": 0, "score": 0.5}, {"index": 1, "score": 0}]
    with pytest.raises(RelayContractError, match="EMBEDDING_ORDER_INVALID"):
        parse("OPENAI_EMBEDDINGS", [1, 0])
    with pytest.raises(RelayContractError, match="RERANK_ORDER_INVALID"):
        parse("PROVIDER_RERANK", [1, 1])
