"""A paper whose language is mixed or undetermined gets the English notices in its review package and
context-pack summary, as its labels and analysis already fall back to English; before, the notices were
looked up by the language code alone and such a paper stopped at node 09 (or when its context pack was cut).
"""
from __future__ import annotations

import pickle
from types import SimpleNamespace

import pytest

from memorive.documents.workflow.executor import CorePipelineExecutor, render_human_review
from memorive.platform.language.source import describe
from memorive.research.analysis.types import AnalysisResult
from memorive.research.retrieval.types import ContextPack

# A Chinese abstract with its English technical terms: more Latin letters than Han, few English function
# words, so the source language is "mul". A caption alone is too short to tell: "und".
MIXED = (
    "本研究使用 Orbitrap high resolution mass spectrometry 分析 dissolved organic matter 的分子组成，"
    "并比较 Suwannee River fulvic acid 标准品。"
)
SHORT = "Table 1"


def _language(text):
    language = describe(text)["language"]
    assert language in {"mul", "und"}
    return language


def _analysis():
    return AnalysisResult(
        question="Summarize the paper.",
        literature_support=(),
        ai_general_knowledge=(),
        risks_and_uncertainties=(),
        recheck_locations=(),
        flagged_unsourced=(),
        disclaimer="",
        analysis_model="model-a",
        analyzed_at="2026-11-29 12:00",
    )


JUDGMENTS = {
    "cross-check skipped": {"execution_status": "SKIPPED", "trace_total": 0, "trace_resolved": 0, "rulings": [],
                            "deferred": [{"reason": "NODE_DISABLED_HUMAN_REVIEW_REQUIRED"}]},
    "same vendor": {"independence": "SAME_VENDOR", "trace_total": 1, "trace_resolved": 1, "rulings": []},
    "dispute": {"trace_total": 1, "trace_resolved": 1,
                "rulings": [{"i": 0, "agrees": False, "conclusion": "c", "disputes": [{"detail": "d"}]}]},
}


@pytest.mark.parametrize("text", [MIXED, SHORT])
@pytest.mark.parametrize("case", sorted(JUDGMENTS))
def test_review_package_of_a_mixed_or_undetermined_source(text, case):
    def render(language):
        return render_human_review(
            title="paper", paper_id="P1", source_sha256="0" * 64, question="Summarize the paper.",
            analysis=_analysis(), judgment=JUDGMENTS[case], source_language=language, synthetic=False,
        )

    def notices(language):
        # After the boundary heading, its blank line and the boundary sentence (the label set of a mixed or
        # undetermined source has its own shorter English sentence).
        lines = render(language).splitlines()
        return lines[lines.index("## Boundary") + 3:]

    assert any(line.strip() for line in notices("en"))
    assert notices(_language(text)) == notices("en")


@pytest.mark.parametrize("text", [MIXED, SHORT])
def test_cut_context_pack_of_a_mixed_or_undetermined_source(tmp_path, text):
    pack = ContextPack(
        blocks=(), estimated_tokens=10, token_hard_limit=10, counterexample_slots={"target": 0, "filled": 0},
        truncated=True, raw_recall_count=3, filtered_non_active_count=0, final_active_count=3,
    )
    pack_pickle = tmp_path / "06_context_pack.pkl"
    pack_pickle.write_bytes(pickle.dumps(pack))

    def summary(language):
        run = SimpleNamespace(pack_pickle=pack_pickle, pack_json=tmp_path / "06_context_pack.json",
                              retrieval=None, source_language=language,
                              plan={"version": 1, "kind": "card_with_analysis"})
        CorePipelineExecutor._load_context_pack(object.__new__(CorePipelineExecutor), run)
        assert run.context_pack_summary["retrieval"] is None  # no mode recorded on a legacy pack
        return run.context_pack_summary

    assert summary(_language(text)) == summary("en")
