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
        from memorive.documents.card_review.comparison_checks import check_tables
        from types import SimpleNamespace
        entry = dict(groups=["X"], condition="10-crop testing", applicability="top-5 error 4.49%")
        tables = [("t1", "| model | top-5 error |\n|---|---|\n| X | 5.71 |"), ("cap1", "Table 1. 10-crop (%)"),
                  ("t2", "| model | top-5 error |\n|---|---|\n| X | 4.49 |"), ("cap2", "Table 2. single model (%)")]

        def found(entry, tables=tables):
            rows = [dict(chunk_id=cid, text=text, section_path="s", block_type="table" if cid[0] == "t" else "paragraph")
                    for cid, text in tables]
            subject = SimpleNamespace(location="comparison_context[0]", chunk_ids=[cid for cid, _text in tables])
            return [json.loads(problem.quote) for problem in check_tables(entry, subject, rows)]

        [mark] = found(entry)
        self.assertIn("5.71%", mark["checked"])
        self.assertEqual(mark["chunk_ids"], ["t1", "cap1", "t2", "cap2"])
        self.assertEqual(found(entry, tables[2:]), [])
        self.assertEqual(found(dict(entry, condition="0-crop testing")), [])
        self.assertEqual(found(dict(entry, applicability="top-50 error 4.49%")), [])
        self.assertEqual(found(dict(entry, applicability="top-5 error 5.71%")), [])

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

    def test_a_number_from_the_table_of_another_condition_is_marked_and_kept(self) -> None:
        fm = _frontmatter(self.card)
        comparison = {
            "object": "River A and River B", "condition": "pH 7", "groups": ["River A", "River B"], "scale": "DOC (mg/L)",
            "applicability": "River A holds 3.87 mg/L DOC.", "anchors": [{"chunk_id": "Paper#c2", "quote": "River A"}]}
        fm["comparison_context"] = [comparison]
        write_card(self.card, fm, overwrite=True)
        self._rewrite_chunks([dict(row, chunk_id=f"Paper#c{n + 2}") for n, row in enumerate(_passages(*DOC_AT_PH))])
        for number, credibility in (("2.45", "verified"), ("3.87", "flagged")):
            comparison["applicability"] = f"River A holds {number} mg/L DOC."
            write_card(self.card, fm, overwrite=True)
            repairs: list[str] = []
            result = repair_and_admit(self.card, call_verify=self._reviewer([]), call_distill=self._repairer(repairs))
            # The review model saw nothing wrong in either. The comparison keeps its words.
            self.assertEqual((result.outcome, repairs), ("active", []))
            [kept] = _frontmatter(self.card)["comparison_context"]
            self.assertEqual({key: kept[key] for key in comparison}, comparison)
            self.assertEqual(kept["credibility"], credibility)
        for said in ("pH 7", "2.45", "Table 2", "3.87", "Table 3"):
            self.assertIn(said, kept["credibility_note"])
        traces = (self.root / "ops" / "evidence_review-repairs").glob("*.json")
        [check] = [check for trace in traces for check in json.loads(trace.read_bytes())["comparison_checks"]]
        self.assertNotIn("prompt_sha256", check)                            # the tables are read without a model


def _passages(*blocks):
    """A synthetic paper's passages in order, a table being the text that begins with a bar."""
    return [{"chunk_id": f"P#c{n}", "text": text, "section_path": "3 Results",
             "block_type": "table" if text.startswith("|") else "paragraph"} for n, text in enumerate(blocks)]


def _grid(*lines):
    head, *rows = [[cell.strip() for cell in line.split("|")] for line in lines]
    return "\n".join("| " + " | ".join(row) + " |" for row in [head, ["---"] * len(head), *rows])


# Every number is made up. Two tables hold the same rows and columns under two conditions.
DOC_AT_PH = (_grid("Sample | DOC (mg/L) | TN (mg/L)", "River A | 2.45 | 0.39", "River B | 1.92 | 0.31"),
             "Table 2. DOC and TN of the river samples at pH 7.",
             _grid("Sample | DOC (mg/L) | TN (mg/L)", "River A | 3.87 | 0.45", "River B | 2.76 | 0.36"),
             "Table 3. DOC and TN of the river samples at pH 4.")
REMOVAL_AT_PH = (_grid("Sample | Removal (%)", "River A | 44.2", "River B | 38.0"), "Table 4. DOC removal by ozone at pH 7.",
                 _grid("Sample | Removal (%)", "River A | 61.5", "River B | 52.3"), "Table 5. DOC removal by ozone at pH 4.")
FORMULAS = (_grid("Sample | CHO (%) | CHON (%)", "SRNOM | 71.3 | 12.8", "PLFA | 40.2 | 33.5"),
            "Table 1. Share of molecular formulas in ESI negative mode.",
            _grid("Sample | CHO (%) | CHON (%)", "SRNOM | 44.7 | 39.1", "PLFA | 22.6 | 58.4"),
            "Table 2. Share of molecular formulas in ESI positive mode.")


class ConditionOfAnotherTableTest(unittest.TestCase):
    """A comparison that states one table's condition with the number another table holds in the same row and column."""

    def found(self, paper, **entry):
        from memorive.documents.card_review.comparison_checks import check_tables
        from types import SimpleNamespace
        rows = _passages(*paper)
        before = json.dumps(entry, ensure_ascii=False)
        problems = list(check_tables(entry, SimpleNamespace(location="comparison_context[0]",
                                                            chunk_ids=[row["chunk_id"] for row in rows]), rows))
        self.assertEqual(json.dumps(entry, ensure_ascii=False), before)
        return [json.loads(problem.quote) for problem in problems]

    def marked(self, paper, under, taken, labels, **entry):
        """One mark, with the number under the stated condition, the number the comparison has, and both tables."""
        marks = self.found(paper, **entry)
        self.assertEqual(len(marks), 1, (entry, marks))
        for said in (under, taken, *labels):
            self.assertIn(said, marks[0]["checked"])
        self.assertIn(taken, marks[0]["stated"])
        self.assertEqual(len(marks[0]["chunk_ids"]), len(set(marks[0]["chunk_ids"])))

    def test_any_condition_the_captions_tell_apart(self):
        self.marked(DOC_AT_PH, "2.45", "3.87", ("Table 2", "Table 3"), condition="pH 7", groups=["River A", "River B"],
                    applicability="River A holds 3.87 mg/L DOC.")
        self.marked(REMOVAL_AT_PH, "44.2", "61.5", ("Table 4", "Table 5"), condition="ozonation at pH 7", groups=["River A"],
                    applicability="Removal reaches 61.5% in River A.")
        self.marked(FORMULAS, "71.3", "44.7", ("Table 1", "Table 2"), condition="ESI negative mode", groups=["SRNOM", "PLFA"],
                    applicability="CHO formulas make up 44.7% of SRNOM.")
        # A season, a year, a temperature and a charge written as a sign.
        for one, other, stated in (("in winter", "in summer", "winter sampling"), ("at 25 °C", "at 35 °C", "25°C"),
                                   ("in 2019", "in 2021", "the campaign of 2019"),
                                   ("by ESI(−)", "by ESI(+)", "ESI(−) Orbitrap MS")):
            paper = (DOC_AT_PH[0], f"Table 2. DOC of the rivers {one}", DOC_AT_PH[2], f"Table 3. DOC of the rivers {other}")
            self.marked(paper, "2.45", "3.87", ("Table 2", "Table 3"), condition=stated, groups=["River A"],
                        applicability="River A: 3.87 mg/L DOC")

    def test_numbers_as_papers_and_cards_write_them(self):
        head = "Sample | DOC (mg/L) | SUVA"
        paper = (_grid(head, "River A | 2.45 ± 0.10 | 3.21", "River B | 1.92 ± 0.08 | 2.90"), DOC_AT_PH[1],
                 _grid(head, "River A | 3.87 ± 0.12a | 4.05", "River B | 2.76 ± 0.09b | 3.44"), DOC_AT_PH[3])
        entry = dict(condition="pH 7.0", groups=["River A"])
        for said in ("3.87 ± 0.12 mg/L", "3.87±0.12mg/L", "3.9 mg/L", "3.870 mg/L"):
            marks = self.found(paper, **entry, applicability=f"The DOC of River A is {said}.")
            self.assertEqual(len(marks), 1, said)
            self.assertIn("2.45", marks[0]["checked"])
        [mark] = self.found(paper, **entry, applicability="The SUVA of River A is 4.05.")       # a number without a unit
        self.assertIn("3.21", mark["checked"])
        self.assertEqual(self.found(paper, **entry, applicability="The DOC of River A is 2.45 ± 0.12 mg/L."), [])
        self.assertEqual(self.found(paper, **entry, applicability="The DOC of River A falls by 3.87%."), [])
        self.assertEqual(self.found(paper, **entry, applicability="River A is 3.87 °C warmer."), [])
        self.assertEqual(len(self.found(paper, **entry, applicability="River A holds 3.87 mg L−1 DOC.")), 1)

    def test_where_the_condition_stands(self):
        above = (DOC_AT_PH[1], DOC_AT_PH[0], DOC_AT_PH[3], DOC_AT_PH[2])
        wrong = dict(groups=["River A"], applicability="River A holds 3.87 mg/L DOC.")
        self.marked(above, "2.45", "3.87", ("Table 2", "Table 3"), condition="pH 7", **wrong)
        # Papers converted before have the label in a passage of its own, and a dash read as a letter.
        apart = ("Table 2", "DOC of the river samples at pH 7", DOC_AT_PH[0], "Table 3 e DOC of the river samples at pH 4", DOC_AT_PH[2])
        self.marked(apart, "2.45", "3.87", ("Table 2", "Table 3"), condition="pH 7", **wrong)
        # The table with the number says nothing of the condition (as with 10-crop testing).
        silent = (DOC_AT_PH[0], "Table 2. DOC and TN of the filtered river samples", DOC_AT_PH[2],
                  "Table 3. DOC and TN of the river samples")
        self.marked(silent, "2.45", "3.87", ("Table 2", "Table 3"), condition="filtered samples", **wrong)
        # The captions are the same; the column heads differ.
        heads = (_grid("Sample | DOC, pH 7 (mg/L)", "River A | 2.45"), "Table 2. DOC of the rivers",
                 _grid("Sample | DOC, pH 4 (mg/L)", "River A | 3.87"), "Table 3. DOC of the rivers")
        self.marked(heads, "2.45", "3.87", ("Table 2", "Table 3"), condition="pH 7", **wrong)
        # The compared things are the columns.
        turned = (_grid("Parameter | River A | River B", "DOC (mg/L) | 2.45 | 1.92", "TN (mg/L) | 0.39 | 0.31"), DOC_AT_PH[1],
                  _grid("Parameter | River A | River B", "DOC (mg/L) | 3.87 | 2.76", "TN (mg/L) | 0.45 | 0.36"), DOC_AT_PH[3])
        self.marked(turned, "2.45", "3.87", ("Table 2", "Table 3"), condition="pH 7", **wrong)
        # The rows have numbers for names, read with the head above them.
        periods = (_grid("Period | Flux (LMH)", "1 | 4.30", "3 | 8.60"), "Table 2. Flux of the anaerobic reactor",
                   _grid("Period | Flux (LMH)", "1 | 12.70", "3 | 21.30"), "Table 3. Flux of the aerobic reactor")
        self.marked(periods, "8.60", "21.30", ("Table 2", "Table 3"), condition="anaerobic reactor", groups=["period 3"],
                    applicability="The flux was 21.30 LMH in period 3.")
        # A bracket can spell a name out, which is no unit the number would have to be in.
        sludge = (_grid("Parameter | Value", "SCOD (soluble COD) | 634"), "Table 2. Characteristics of the raw sludge",
                  _grid("Parameter | Value", "SCOD (soluble COD) | 4336"), "Table 3. Characteristics of the pretreated sludge")
        self.marked(sludge, "634", "4336", ("Table 2", "Table 3"), condition="raw sludge", groups=["SCOD"],
                    applicability="SCOD was 4336 mg/L.")

    def test_chinese_and_japanese_captions(self):
        tables = (_grid("采样点 | DOC (mg/L)", "点位一 | 2.45"), _grid("采样点 | DOC (mg/L)", "点位一 | 3.87"))
        for one, other, stated in (("表 2 冬季各采样点的DOC浓度", "表 3 夏季各采样点的DOC浓度", "冬季采样"),
                                   ("表2　pH为7时各采样点的DOC", "表3　pH为4时各采样点的DOC", "pH 7"),
                                   ("表2 処理前の試料のDOC濃度", "表3 処理後の試料のDOC濃度", "処理前")):
            paper = (tables[0], one, tables[1], other)
            entry = dict(condition=stated, groups=["点位一"])
            self.marked(paper, "2.45", "3.87", (one[:3].strip(), other[:3].strip()), **entry,
                        applicability="点位一的DOC为3.87 mg/L。")
            self.assertEqual(self.found(paper, **entry, applicability="点位一的DOC为2.45 mg/L。"), [])

    def test_a_comparison_of_two_conditions(self):
        both = dict(object="DOC of River A", condition="pH 4 and pH 7", scale="DOC (mg/L)")
        self.assertEqual(self.found(DOC_AT_PH, **both, groups=["River A, pH 7: 2.45 mg/L", "River A, pH 4: 3.87 mg/L"],
                                    applicability="DOC falls from 3.87 mg/L at pH 4 to 2.45 mg/L at pH 7."), [])
        self.assertEqual(self.found(DOC_AT_PH, **both, groups=["pH 7", "pH 4"], applicability="DOC is up to 3.87 mg/L."), [])
        # Each group states its own condition: one that has the other's number is marked.
        marks = self.found(DOC_AT_PH, **both, groups=["River A, pH 7: 3.87 mg/L", "River A, pH 4: 2.45 mg/L"])
        self.assertEqual(len(marks), 2)
        # The other condition goes by words no caption has: beside the right number, or as a group of its own.
        self.assertEqual(self.found(DOC_AT_PH, condition="pH 7", groups=["River A"],
                                    applicability="River A holds 2.45 mg/L DOC, and 3.87 mg/L once acidified."), [])
        self.assertEqual(self.found(DOC_AT_PH, object="DOC of River A", groups=["River A at pH 7", "River A, acidified"],
                                    applicability="Acidified River A holds 3.87 mg/L."), [])

    def test_numbers_that_stand_where_the_comparison_says(self):
        entry = dict(condition="pH 7", groups=["River A", "River B"])
        self.assertEqual(self.found(DOC_AT_PH, **entry, applicability="River A holds 2.45 mg/L DOC."), [])
        # The same cell has one number under both conditions.
        same = (*DOC_AT_PH[:2], DOC_AT_PH[2].replace("3.87", "2.45"), DOC_AT_PH[3])
        self.assertEqual(self.found(same, **entry, applicability="River A holds 2.45 mg/L DOC."), [])
        # The end of one part and the begin of the next are no condition.
        self.assertEqual(self.found(DOC_AT_PH, object="Effect of pH", condition="7 days of storage", groups=["River A"],
                                    applicability="River A holds 3.87 mg/L DOC."), [])
        # Both captions state the condition, or neither does.
        for one, other in (("DOC at pH 7, first run", "DOC at pH 7, second run"), ("DOC of the rivers", "DOC of the rivers")):
            paper = (DOC_AT_PH[0], f"Table 2. {one}", DOC_AT_PH[2], f"Table 3. {other}")
            self.assertEqual(self.found(paper, **entry, applicability="River A holds 3.87 mg/L DOC."), [])
        # The other table gives the condition a column of its own.
        columns = (*DOC_AT_PH[:2], _grid("Sample | DOC (mg/L) | DOC at pH 7 (mg/L)", "River A | 3.87 | 2.45"),
                   "Table 3. DOC of the river samples by pH")
        self.assertEqual(self.found(columns, **entry, applicability="River A holds 3.87 mg/L DOC."), [])
        # The text gives the number under that condition.
        said = (*DOC_AT_PH, "After storage at pH 7 the DOC of River A was 3.87 mg/L.")
        self.assertEqual(self.found(said, **entry, applicability="River A holds 3.87 mg/L DOC."), [])
        # A sentence that lists the numbers of both conditions does not.
        listed = (*DOC_AT_PH, "River A had 3.87 mg/L DOC in the acid sample and 2.45 mg/L at pH 7.")
        self.assertEqual(len(self.found(listed, **entry, applicability="River A holds 3.87 mg/L DOC.")), 1)
        # A table without a caption has it too: whose condition the number has is not known.
        loose = (*DOC_AT_PH, "Further samples.", DOC_AT_PH[2], "End.")
        self.assertEqual(self.found(loose, **entry, applicability="River A holds 3.87 mg/L DOC."), [])

    def test_one_name_for_two_things(self):
        entry = dict(condition="digester at pH 7", groups=["COD"], applicability="The influent has a COD of 1025 mg/L.")
        sludge = _grid("Parameter | Mean", "COD | 35.2", "TN | 4.1")
        influent = _grid("Parameter | Mean", "COD | 1025", "TN | 88")
        self.assertEqual(self.found((sludge, "Table 2. Characteristics of the sludge at pH 7", influent,
                                     "Table 3. Characteristics of the influent"), **entry), [])
        # One column is a concentration, the other a share of the same name.
        share = (_grid("Sample | DOC (mg/L)", "River A | 2.45"), DOC_AT_PH[1],
                 _grid("Sample | DOC (%)", "River A | 61.5"), DOC_AT_PH[3])
        self.assertEqual(self.found(share, condition="pH 7", groups=["River A"], applicability="River A: DOC 61.5"), [])
        # Two rows of one name in a table: which of them is meant is not known.
        twice = (_grid("Reactor | COD (mg/L)", "R1 | 98", "R1 | 135"), "Table 2. Effluent COD at pH 7",
                 _grid("Reactor | COD (mg/L)", "R1 | 206", "R1 | 90"), "Table 3. Effluent COD at pH 4")
        self.assertEqual(self.found(twice, condition="pH 7", groups=["R1"], applicability="R1 has 206 mg/L COD."), [])

    def test_the_right_number_set_against_the_other_condition(self):
        for one, other, condition, against in (("at pH 7", "at pH 4", "pH 7", "less than at pH 4"),
                                               ("in winter", "in summer", "winter", "lower than in summer"),
                                               ("冬季河水", "夏季河水", "冬季", "低于夏季")):
            label = "表" if "季" in one else "Table "
            paper = (DOC_AT_PH[0], f"{label}2. DOC {one}", DOC_AT_PH[2], f"{label}3. DOC {other}")
            entry = dict(condition=condition, groups=["River A"])
            self.assertEqual(self.found(paper, **entry, applicability=f"River A holds 2.45 mg/L DOC, {against}."), [])
            self.assertEqual(len(self.found(paper, **entry, applicability="River A holds 3.87 mg/L DOC.")), 1)

    def test_a_condition_and_its_absence(self):
        paper = (REMOVAL_AT_PH[0], "Table 4. DOC removal without PAC", REMOVAL_AT_PH[2], "Table 5. DOC removal with PAC")
        both = dict(condition="with and without PAC", groups=["River A"])
        self.assertEqual(self.found(paper, condition="with and without PAC",
                                    groups=["River A without PAC: 44.2%", "River A with PAC: 61.5%"]), [])
        # One number alone, and a condition that is the absence of something else.
        self.assertEqual(self.found(paper, **both, applicability="With PAC the removal in River A reaches 61.5%."), [])
        self.assertEqual(self.found(paper, condition="without pH adjustment", groups=["River A"],
                                    applicability="With PAC the removal in River A reaches 61.5%."), [])
        for condition, said, marked in (("without PAC", "61.5", 1), ("no PAC", "61.5", 1), ("without PAC", "44.2", 0),
                                        ("in the absence of PAC", "44.2", 0), ("without adding PAC", "44.2", 0)):
            marks = self.found(paper, condition=condition, groups=["River A"], applicability=f"Removal in River A is {said}%.")
            self.assertEqual(len(marks), marked, condition)
        filtration = (DOC_AT_PH[0], "Table 2. DOC of filtered river water", DOC_AT_PH[2], "Table 3. DOC of unfiltered river water")
        for condition, said, marked in (("filtered", "2.45", 0), ("filtered", "3.87", 1), ("unfiltered", "2.45", 1), ("unfiltered", "3.87", 0)):
            marks = self.found(filtration, condition=condition, groups=["River A"], applicability=f"River A holds {said} mg/L DOC.")
            self.assertEqual(len(marks), marked, (condition, said))
        chinese = (REMOVAL_AT_PH[0], "表4 未投加PAC时的DOC去除率", REMOVAL_AT_PH[2], "表5 投加PAC时的DOC去除率")
        self.assertEqual(self.found(chinese, condition="投加与未投加PAC", groups=["River A"],
                                    applicability="投加PAC后 River A 的 Removal 为61.5%。"), [])
        self.assertEqual(len(self.found(chinese, condition="未投加PAC", groups=["River A"],
                                        applicability="River A 的 Removal 为61.5%。")), 1)
        # Nitrate, nitric oxide and the number of a reactor deny nothing.
        for one, other in (("with 5 mM NO3−", "with 5 mM SO4 2−"), ("after NO3 dosing", "after NH4 dosing"), ("without NO3", "with NO3"),
                           ("under NO exposure", "under O3 exposure"), ("of reactor No 1", "of reactor No 2")):
            paper = (DOC_AT_PH[0], f"Table 2. DOC {one}", DOC_AT_PH[2], f"Table 3. DOC {other}")
            for said, marked in (("2.45", 0), ("3.87", 1)):
                marks = self.found(paper, condition=one, groups=["River A"], applicability=f"River A holds {said} mg/L DOC.")
                self.assertEqual(len(marks), marked, (one, said))
        # An amount after "without" is denied with what it is of.
        dosed = (REMOVAL_AT_PH[0], "Table 4. DOC removal without 10 mg/L PAC", REMOVAL_AT_PH[2], "Table 5. DOC removal with 10 mg/L PAC")
        self.assertEqual(self.found(dosed, condition="with and without 10 mg/L PAC", groups=["River A"],
                                    applicability="With 10 mg/L PAC the removal in River A reaches 61.5%."), [])
        # Only one caption says it.
        silent = (DOC_AT_PH[0], "Table 2. DOC of the filtered river samples", DOC_AT_PH[2], "Table 3. DOC of the river samples")
        entry = dict(condition="filtered and unfiltered samples", groups=["River A"])
        self.assertEqual(self.found(silent, **entry, applicability="Unfiltered River A holds 3.87 mg/L DOC."), [])
        # Both numbers are given, the other condition by a word no caption has.
        self.assertEqual(self.found(DOC_AT_PH, condition="pH 7", groups=["River A"],
                                    applicability="River A holds 2.45 mg/L DOC. Once acidified River A holds 3.87 mg/L."), [])

    def test_a_range_of_conditions_holds_what_lies_between(self):
        middle = _grid("Sample | DOC (mg/L)", "River A | 3.10", "River B | 2.30")
        ends = (_grid("Sample | DOC (mg/L)", "River A | 2.45", "River B | 1.92"), _grid("Sample | DOC (mg/L)", "River A | 3.87", "River B | 2.76"))
        for one, between, other, stated in (("at pH 4", "at pH 7", "at pH 10", "pH 4-10"), ("in 2018", "in 2020", "in 2021", "2018-2021"),
                                            ("at 15 °C", "at 25 °C", "at 35 °C", "15–35 °C")):
            paper = (ends[0], f"Table 2. DOC {one}", middle, f"Table 3. DOC {between}", ends[1], f"Table 4. DOC {other}")
            entry = dict(groups=["River A"], applicability="River A holds 3.10 mg/L DOC.")
            self.assertEqual(self.found(paper, **entry, condition=stated), [])
            self.assertEqual(len(self.found(paper, **entry, condition=one.removeprefix("at ").removeprefix("in "))), 1)

    def test_one_word_of_the_other_caption_speaks_of_its_table(self):
        paper = (_grid("Parameter | Mean", "COD | 35.2", "TN | 4.1"), "Table 2. Characteristics of the raw sludge",
                 _grid("Parameter | Mean", "COD | 1025", "TN | 88"), "Table 3. Performance of the reactor")
        entry = dict(object="digestion of raw sludge", groups=["COD"])
        self.assertEqual(self.found(paper, **entry, applicability="The reactor had a COD of 1025 mg/L."), [])
        self.assertEqual(len(self.found(paper, **entry, applicability="The COD was 1025 mg/L.")), 1)

    def test_a_percentage_in_a_caption_is_not_the_unit_of_its_cells(self):
        tables = _grid("Sample | SUVA", "River A | 2.45"), _grid("Sample | SUVA", "River A | 3.87")
        paper = (tables[0], "Table 2. SUVA at pH 7 and 2% salinity", tables[1], "Table 3. SUVA at pH 4 and 2% salinity")
        for said in ("3.87", "3.87 L/mg/m"):
            [mark] = self.found(paper, condition="pH 7", groups=["River A"], applicability=f"River A has a SUVA of {said}.")
            self.assertNotIn("%", mark["stated"] + mark["checked"])

    def test_a_number_written_to_its_unit_or_with_a_power_of_ten(self):
        entry = dict(condition="pH 7", groups=["River A"])
        self.assertEqual(len(self.found(DOC_AT_PH, **entry, applicability="River A holds 3.87mg/L DOC.")), 1)
        counts = (_grid("Sample | Cells (1/mL)", "River A | 2.4 × 10^5"), "Table 2. Cells at pH 7",
                  _grid("Sample | Cells (1/mL)", "River A | 1.2 × 10^6"), "Table 3. Cells at pH 4")
        self.assertEqual(len(self.found(counts, **entry, applicability="River A holds 1.2 × 10^6 cells.")), 1)
        self.assertEqual(self.found(counts, **entry, applicability="River A holds 1.2 × 10^5 cells."), [])

    def test_the_year_of_a_citation_is_no_condition(self):
        paper = (DOC_AT_PH[0], "Table 2. DOC in 2019", DOC_AT_PH[2], "Table 3. DOC in 2021")
        entry = dict(groups=["River A"], applicability="River A holds 3.87 mg/L DOC.")
        for cited in ("DOC, after Li et al. (2019)", "DOC (Li et al., 2019)", "DOC (Li and Wang, 2019; Zhao, 2020)"):
            self.assertEqual(self.found(paper, **entry, object=cited), [], cited)
        self.assertEqual(len(self.found(paper, **entry, object="DOC in 2019 (Li et al., 2021)")), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
