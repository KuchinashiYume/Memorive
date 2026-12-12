from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import yaml


REPO_ROOT = (Path(__file__).resolve().parents[3] / "source")
sys.path.insert(0, str(REPO_ROOT))

from memorive.documents.card_distillation.card import CONTENT_FIELDS, build_card, write_card
from memorive.documents.card_distillation.config import CARD_SCHEMA_VERSION
import memorive.documents.card_review as card_review
from memorive.documents.card_review import repair_flow
from memorive.documents.card_review.repair_flow import repair_and_admit
from memorive.documents.card_review.report import read_report
from memorive.models.gateway.errors import DependencyError


def _frontmatter(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8").split("---", 2)[1])


def _batch_response(
    checked_items: dict[str, list[int]],
    violations: list[dict] | None = None,
) -> str:
    violations = violations or []
    violating = {
        (row["location"], row["item_index"])
        for row in violations
    }
    locations = list(checked_items)
    return json.dumps(
        {
            "checked_locations": locations,
            "checked_items": [
                {"location": location, "item_indexes": indexes}
                for location, indexes in checked_items.items()
            ],
            "item_reviews": [
                {
                    "location": location,
                    "item_index": item_index,
                    "status": "violation" if (location, item_index) in violating else "supported",
                }
                for location, indexes in checked_items.items()
                for item_index in indexes
            ],
            "violations": violations,
        },
        ensure_ascii=False,
    )


class RepairFlowTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="m6_repair_flow_")
        self.root = Path(self.temp.name)
        self.env_before = {
            name: os.environ.get(name)
            for name in (
                "MEMORIVE_EVIDENCE_REVIEW_REPORT_DIR",
                "MEMORIVE_EVIDENCE_REVIEW_REPAIR_DIR",
                "MEMORIVE_KNOWLEDGE_ADMISSION_LOG_DIR",
                "MEMORIVE_RUNTIME_LOG_LOG_DIR",
            )
        }
        os.environ["MEMORIVE_EVIDENCE_REVIEW_REPORT_DIR"] = str(self.root / "ops" / "evidence_review-reports")
        os.environ["MEMORIVE_EVIDENCE_REVIEW_REPAIR_DIR"] = str(self.root / "ops" / "evidence_review-repairs")
        os.environ["MEMORIVE_KNOWLEDGE_ADMISSION_LOG_DIR"] = str(self.root / "ops" / "knowledge_admission")
        os.environ["MEMORIVE_RUNTIME_LOG_LOG_DIR"] = str(self.root / "ops" / "runtime_log")
        self.card, self.initial_items = self._write_fixture()

    def tearDown(self) -> None:
        for name, value in self.env_before.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        self.temp.cleanup()

    def _write_fixture(self) -> tuple[Path, dict[str, list[int]]]:
        folder = self.root / "library" / "[Paper] Fixture"
        folder.mkdir(parents=True)
        fields = {
            "research_question": "Which treatment works?",
            "research_object": ["dye wastewater"],
            "method": ["Five reactors", "PANDAseq processed reads"],
            "key_results": "Removal was 77%.",
            "author_conclusion": "The treatment was effective.",
            "boundary_conditions": ["Mesophilic operation"],
        }
        by_field = {
            field: [
                {
                    "chunk_id": "Paper#c1",
                    "quote": None,
                    "section_page": "p1",
                }
            ]
            for field in CONTENT_FIELDS
        }
        fm = build_card(
            paper_id="Paper",
            title="Fixture",
            data_ownership="self",
            fields=fields,
            by_field=by_field,
            distill_model="deepseek-v4-pro",
            distilled_at="2026-07-13T12:00+08:00",
            schema_version=CARD_SCHEMA_VERSION,
            key_data=[
                {
                    "value": "11",
                    "unit": "%",
                    "metric": "verified metric",
                    "sample": "sample/control: test | phase/time: end | subprocess: whole | comparator: control",
                    "stat": "stat_type: point | n: Not given | significance: Not given",
                    "quote": "The verified metric was 11%.",
                    "chunk_id": "Paper#c1",
                    "needs_review": True,
                }
            ],
        )
        card = folder / "[Card][Paper] Fixture.md"
        write_card(card, fm)
        chunks = folder / "[Chunks][Paper] Fixture.jsonl"
        chunks.write_text(
            "\n".join(
                json.dumps(row, ensure_ascii=False)
                for row in (
                    {
                        "paper_id": "Paper",
                        "chunk_id": "Paper#c1",
                        "text": "The methods used eight reactors under mesophilic operation. The verified metric was 11%.",
                    },
                    {
                        "paper_id": "Paper",
                        "chunk_id": "Paper#c2",
                        "text": "PANDAseq was used to assemble paired-end reads.",
                    },
                )
            )
            + "\n",
            encoding="utf-8",
        )
        checked_items = {
            "by_field.research_question": [0],
            "by_field.research_object": [0],
            "by_field.method": [0, 1],
            "by_field.key_results": [0],
            "by_field.author_conclusion": [0],
            "by_field.boundary_conditions": [0],
            "key_data[0]": [0],
        }
        return card, checked_items

    @staticmethod
    def _initial_violations() -> list[dict]:
        return [
            {
                "location": "by_field.method",
                "item_index": 0,
                "rule": "R4",
                "card_quote": "Five reactors",
                "source_quote": "eight reactors",
                "evidence_relation": "direct_conflict",
            },
            {
                "location": "by_field.method",
                "item_index": 1,
                "rule": "R8",
                "card_quote": "PANDAseq",
                "source_quote": None,
                "evidence_relation": "missing_from_given_chunks",
            },
        ]

    def test_repair_cannot_change_the_requested_measure(self):
        original = _frontmatter(self.card)["key_data"][0]
        proposal = dict(original, metric="another metric")
        repair = {"location": "key_data[0]", "item_index": 0, "action": "replace",
                  "replacement": proposal, "reason": "different column",
                  "anchors": [{"chunk_id": original["chunk_id"], "quote": original["quote"], "section_page": "p1"}]}
        missing = {"location": "key_data[0]", "item_index": 0, "rule": "R8", "card_quote": "11",
                   "source_quote": None, "evidence_relation": "missing_from_given_chunks"}
        result = repair_and_admit(self.card, call_verify=self._reviewer([missing]),
                                  call_distill=lambda *a, **k: json.dumps({"repairs": [repair]}))
        saved = _frontmatter(self.card)["key_data"][0]
        self.assertEqual(result.outcome, "active")
        self.assertEqual(saved["metric"], original["metric"])
        self.assertIn("another metric", saved["credibility_note"])
        self.assertEqual(saved["credibility"], "flagged")
        self.assertEqual(result.verify_calls, 2)

    def test_recomputing_an_explicit_delta_respects_precision_and_baseline(self):
        from memorive.documents.card_review.comparison_checks import _delta
        rows = [["Group", "Error", "compared to base"], ["A", "10.07%", "base"], ["B", "6.67%", "-3.45%"]]
        group = ["B 6.67% (-3.45%)"]
        self.assertEqual(_delta(rows, group), ("-3.45%", "6.67% − 10.07% = -3.40 pp"))
        self.assertIsNone(_delta(rows, ["A 10.07%"]))
        rows[-1][-1] = "-3.41%"
        self.assertIsNone(_delta(rows, ["B 6.67% (-3.41%)"]))
        rows[0][-1] = "relative change"
        self.assertIsNone(_delta(rows, group))

    def test_condition_belongs_to_the_table_with_the_number(self):
        from memorive.documents.card_review.comparison_checks import _mixed
        entry = dict(groups=["X"], condition="10-crop testing", applicability="top-5 error 4.49%")
        header = ["model", "top-5 error"]
        tables = [("s", "t1", "cap1", "Table 1. 10-crop (%)", [header, ["X", "5.71"]]),
                  ("s", "t2", "cap2", "Table 2. single model (%)", [header, ["X", "4.49"]])]
        self.assertIn("5.71%", _mixed(entry, tables)[1])
        self.assertIsNone(_mixed(entry, tables[1:]))
        self.assertIsNone(_mixed(dict(entry, condition="0-crop testing"), tables))
        self.assertIsNone(_mixed(dict(entry, applicability="top-50 error 4.49%"), tables))
        self.assertIsNone(_mixed(dict(entry, applicability="top-5 error 5.71%"), tables))

    def test_extra_evidence_must_match_the_missing_condition_in_the_same_section(self):
        from memorive.documents.card_review.comparison_checks import definition
        from types import SimpleNamespace
        comparison = dict(condition="200 classes with 50% overlap")
        subject = SimpleNamespace(chunk_ids=["t"])
        rows = [dict(section_path="a", chunk_id="d", text="For 200 classes require 50% overlap.", block_type="paragraph"),
                dict(section_path="a", chunk_id="t", text="| result |", block_type="table")]
        self.assertEqual(definition(comparison, subject, rows)["chunk_id"], "d")
        rows[0]["section_path"] = "b"
        self.assertIsNone(definition(comparison, subject, rows))
        rows[0].update(section_path="a", text="For 200 classes require 40% overlap.")
        self.assertIsNone(definition(comparison, subject, rows))

    def test_public_grade_and_admit_is_the_repair_flow(self) -> None:
        self.assertIs(card_review.grade_and_admit, repair_and_admit)
        self.assertIsNot(card_review.legacy_grade_and_admit, repair_and_admit)

    @staticmethod
    def _repair_payload() -> dict:
        return {
            "repairs": [
                {
                    "location": "by_field.method",
                    "item_index": 0,
                    "action": "drop",
                    "replacement": None,
                    "anchors": [],
                    "disposition": "source_conflict",
                    "reason": "The source contains an unresolved reactor-count conflict.",
                },
                {
                    "location": "by_field.method",
                    "item_index": 1,
                    "action": "reanchor",
                    "replacement": None,
                    "anchors": [
                        {
                            "chunk_id": "Paper#c2",
                            "quote": "PANDAseq was used to assemble paired-end reads.",
                            "section_page": "p2",
                        }
                    ],
                    "disposition": None,
                    "reason": "The claim is supported in another same-paper chunk.",
                },
            ]
        }

    @staticmethod
    def _reviewer(violations, *, targeted_violations=(), prompts=None):
        """A review model that answers exactly the items a prompt asks about (its "subjects" block);
        the targeted review of repaired items gets targeted_violations instead."""
        def call(prompt: str) -> str:
            if prompts is not None:
                prompts.append(prompt)
            start = prompt.index('{\n  "subjects": [')
            subjects = json.JSONDecoder().raw_decode(prompt[start:])[0]["subjects"]
            asked = {s["location"]: [item["item_index"] for item in s["card_items"]] for s in subjects}
            rows = targeted_violations if "EVIDENCE_REVIEW_REPAIR_TARGETED_FINAL" in prompt else violations
            return _batch_response(asked, [v for v in rows if v["item_index"] in asked.get(v["location"], [])])
        return call

    def _repairer(self, calls):
        def call(prompt: str, bypass_cache: bool = False) -> str:
            calls.append(prompt)
            return json.dumps(self._repair_payload())
        return call

    def test_a_card_the_review_supports_is_admitted_unchanged(self) -> None:
        repairs: list[str] = []
        result = repair_and_admit(self.card, call_verify=self._reviewer([]), call_distill=self._repairer(repairs))
        self.assertEqual((result.outcome, result.completion_status), ("active", "complete"))
        self.assertEqual((result.verify_calls, result.distill_repair_calls, repairs), (2, 0, []))  # two batches
        self.assertEqual(_frontmatter(self.card)["method"], ["Five reactors", "PANDAseq processed reads"])

    def test_gateway_receives_only_this_batch_on_retry_and_targeted_review(self) -> None:
        reviewer = self._reviewer(self._initial_violations())
        requests = []

        def gateway(task, payload, *, bypass_cache):
            self.assertEqual(task, "verify")
            answer = json.loads(reviewer(payload["messages"][0]["content"]))
            self.assertEqual(payload["review_locations"], answer["checked_locations"])
            requests.append((payload["review_locations"], bypass_cache))
            if len(requests) == 1:
                # Other arrays are intact. A misspelled location must still force a retry.
                answer["checked_locations"][0] = "by_field_wrong"
            return {"text": json.dumps(answer)}

        with patch("memorive.models.gateway.call", side_effect=gateway):
            result = repair_and_admit(self.card, region_check=lambda: None, call_distill=self._repairer([]))
        self.assertEqual(result.verify_calls, 4)
        self.assertEqual([bypass for _, bypass in requests], [False, True, False, False])
        self.assertEqual(requests[0][0], requests[1][0])
        self.assertNotEqual(requests[0][0], requests[2][0])
        self.assertEqual(requests[3][0], ["by_field.method"])
        self.assertEqual(result.completion_status, "passed_with_omissions")

    def test_flagged_items_are_repaired_and_only_they_are_reviewed_again(self) -> None:
        prompts: list[str] = []
        repairs: list[str] = []
        result = repair_and_admit(self.card, call_verify=self._reviewer(self._initial_violations(), prompts=prompts),
                                  call_distill=self._repairer(repairs))
        self.assertEqual((result.outcome, result.completion_status), ("active", "passed_with_omissions"))
        self.assertEqual((len(repairs), result.verify_calls), (1, 3))         # two initial batches, one targeted
        self.assertEqual(["EVIDENCE_REVIEW_REPAIR_TARGETED_FINAL" in p for p in prompts], [False, False, True])
        targeted = json.JSONDecoder().raw_decode(prompts[2][prompts[2].index('{\n  "subjects": ['):])[0]
        self.assertEqual([s["location"] for s in targeted["subjects"]], ["by_field.method"])
        card = _frontmatter(self.card)
        self.assertEqual(card["method"], ["PANDAseq processed reads"])       # the conflicting item is dropped
        self.assertEqual([o["location"] for o in result.omissions], ["by_field.method"])
        trace = json.loads(Path(result.repair_trace_path).read_text(encoding="utf-8"))
        self.assertEqual(trace["completion_status"], "passed_with_omissions")
        self.assertTrue(Path(trace["pre_repair_card"]).is_file())

    def test_a_repaired_item_the_targeted_review_flags_is_dropped(self) -> None:
        flagged = self._initial_violations()[1]                  # the reanchored item keeps its index 1
        result = repair_and_admit(
            self.card, call_verify=self._reviewer(self._initial_violations(), targeted_violations=[flagged]),
            call_distill=self._repairer([]))
        self.assertEqual(result.outcome, "active")
        self.assertIsNotNone(result.final_report_id)
        self.assertEqual([(o["location"], o["report_item_index"]) for o in result.omissions],
                         [("by_field.method", 0), ("by_field.method", 1)])
        self.assertIsNone(_frontmatter(self.card)["method"])

    def test_a_flagged_comparison_is_left_for_a_person_and_missing_quotes_are_listed(self) -> None:
        fm = _frontmatter(self.card)
        fm["comparison_context"] = [{
            "object": "test versus control", "condition": "five reactors", "groups": ["test", "control"],
            "scale": "Not given",
            "anchors": [{"chunk_id": "Paper#c1", "quote": "The methods used eight reactors under mesophilic operation."}],
        }]
        write_card(self.card, fm, overwrite=True)
        conflict = {"location": "comparison_context[0]", "item_index": 0, "rule": "R5", "card_quote": "five reactors",
                    "source_quote": "eight reactors", "evidence_relation": "direct_conflict"}
        repairs: list[str] = []
        result = repair_and_admit(self.card, call_verify=self._reviewer([conflict]), call_distill=self._repairer(repairs))
        # Nothing is repaired: the comparison keeps what the review found, with its words as the card wrote them.
        self.assertEqual((result.outcome, result.completion_status, repairs), ("active", "complete", []))
        comparison = _frontmatter(self.card)["comparison_context"][0]
        self.assertEqual((comparison["condition"], comparison["credibility"]), ("five reactors", "flagged"))
        # In the card's and the paper's words only: an English card gains no Chinese from the review.
        self.assertEqual(comparison["credibility_note"], "[R5] «five reactors» ≠ «eight reactors»")
        self.assertIn("«five reactors»", comparison["danger"])
        # Every anchor of the fixture has no quote: each is a warning, which leaves the verdict to the rules.
        report = read_report(result.initial_report_id)
        gaps = [(p["location"], p["severity"]) for p in report["problems"] if p["kind"] == "quote_gap"]
        self.assertEqual(gaps, [(f"by_field.{f}.anchors[0]", "warn") for f in CONTENT_FIELDS])
        self.assertEqual(report["verdict"], "FAIL")                         # for the R5 of the comparison

    def _rewrite_chunks(self, rows) -> None:
        first = {"chunk_id": "Paper#c1",
                 "text": "The methods used eight reactors under mesophilic operation. The verified metric was 11%."}
        (self.card.parent / "[Chunks][Paper] Fixture.jsonl").write_text("".join(
            json.dumps({"paper_id": "Paper", **row}, ensure_ascii=False) + "\n" for row in [first, *rows]), encoding="utf-8")

    def test_a_key_number_the_tables_contradict_is_marked_and_not_repaired(self) -> None:
        fm = _frontmatter(self.card)
        fm["key_data"][0].update(value="2.2", metric="lead over [3]", quote="Ours beats the best result of [3] by 2.2%.",
                                 sample="sample/control: Ours | comparator: Bo et al. [3]", chunk_id="Paper#c3")
        write_card(self.card, fm, overwrite=True)
        self._rewrite_chunks([
            {"chunk_id": "Paper#c3", "text": "Ours beats the best result of [3] by 2.2%.", "section_path": "3 Results",
             "block_type": "paragraph"},
            {"chunk_id": "Paper#c4", "text": "| Bo et al. [3] | 81.4 |\n| Yang et al. [17] | 84.3 |\n| Ours | 86.5 |",
             "section_path": "3 Results", "block_type": "table"}])
        repairs: list[str] = []
        result = repair_and_admit(self.card, call_verify=self._reviewer([]), call_distill=self._repairer(repairs))
        # The text says 2.2 over [3], the table gives 2.2 over [17]; the card copied the text, which is kept and marked.
        self.assertEqual((result.outcome, repairs, result.omissions), ("active", [], []))
        [number] = _frontmatter(self.card)["key_data"]
        self.assertEqual((number["value"], number["credibility"]), ("2.2", "flagged"))
        self.assertEqual(number["credibility_note"],
                         "[R4] «comparator: Bo et al. [3]» ≠ «| Bo et al. [3] | 81.4 | | Yang et al. [17] | 84.3 | | Ours | 86.5 |»")
        self.assertNotRegex(number["danger"], r"[㐀-鿿]")          # an English card gains no Chinese
        [found] = [p for p in read_report(result.initial_report_id)["problems"] if p["kind"] == "R4"]
        self.assertIn("差 2.2 的是 [17]（86.5 − 84.3）", found["detail"])

    def test_a_key_number_only_some_shards_cannot_find_is_not_missing(self) -> None:
        # Over a batch's 48,000 characters the key number is checked in two shards, each with its own chunk c1.
        self._rewrite_chunks([{"chunk_id": f"Paper#f{i:02d}", "text": f"Filler paragraph {i}. ".ljust(2000, "x")}
                              for i in range(30)])
        missing = {"location": "key_data[0]", "item_index": 0, "rule": "R8", "card_quote": "11",
                   "source_quote": None, "evidence_relation": "missing_from_given_chunks"}
        fm = _frontmatter(self.card)
        texts = repair_flow._tx._load_chunk_texts(self.card)

        def review(said_by):
            """The rows and R8 problems when the shards in said_by (first, second) find the number missing."""
            def call(prompt):
                start = prompt.index('{\n  "subjects": [')
                subjects = json.JSONDecoder().raw_decode(prompt[start:])[0]["subjects"]
                asked = {s["location"]: [item["item_index"] for item in s["card_items"]] for s in subjects}
                shard = "second" if "Paper#f29" in prompt else "first"
                return _batch_response(asked, [missing] if "key_data[0]" in asked and shard in said_by else [])
            for checkpoint in self.card.parent.glob(".evidence_review_node04_batches/*.json"):
                checkpoint.unlink()
            rows, problems, *_ = repair_flow._initial_review(self.card, fm, texts, call_verify=call, bypass_cache=False,
                                                             counts={"verify": 0, "initial_verify": 0})
            return [(r["location"], r["rule"]) for r in rows], {(p.location, p.kind) for p in problems if p.kind == "R8"}

        self.assertEqual(review({"second"}), ([], set()))
        self.assertEqual(review({"first", "second"}), ([("key_data[0]", "R8")], {("key_data[0]", "R8")}))

    def test_an_unusable_initial_review_escalates_and_leaves_the_card(self) -> None:
        before = self.card.read_bytes()
        result = repair_and_admit(self.card, call_verify=lambda prompt: "not a review",
                                  call_distill=self._repairer([]))
        self.assertEqual(result.outcome, "escalated")
        self.assertIsNone(result.initial_report_id)
        self.assertEqual(self.card.read_bytes(), before)


if __name__ == "__main__":
    unittest.main(verbosity=2)
