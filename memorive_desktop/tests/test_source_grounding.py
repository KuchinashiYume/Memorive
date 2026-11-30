"""Counterexamples for attaching original evidence and respecting the reader's requested scope."""
from memorive.research.workspace.answering import AnswerJob
from memorive.research.workspace.context_selection import compose
from memorive.research.workspace.desktop import ANSWER_SCHEMA
from memorive.research.workspace.response_contract import bind_evidence
from memorive.research.workspace.store import packed


def source(identity, text, start, end, page=2):
    return dict(id=identity, artifact_id="original", document_id="paper", title="Calibration",
                material_layer="original", text=text, page=page, line_start=start, line_end=end)


def saved_answer(question, evidence, text, citations):
    job = AnswerJob.__new__(AnswerJob)
    job.received, job.job = None, {}
    job.context = dict(question=question, evidence=evidence)
    job.response_schema = bind_evidence(ANSWER_SCHEMA, [r["id"] for r in evidence])
    job.value = dict(answer=text, citations=citations)
    job.check_answer()
    return job.text, job.citations


def test_same_number_on_same_page_does_not_cite_a_different_measurement():
    refs = [source("ev_left", "The blue sensor output was compared with the reference", 10, 11),
            source("ev_right", "instrument. The blue sensor has a mass of 12 grams.", 12, 13)]
    question = "On page 2 what voltage did the blue sensor produce?"
    ids = ["ev_left"]
    claim = "The blue sensor produced 12 volts [1]."
    assert saved_answer(question, refs, claim, ids) == (claim, ids)
    quote = '“The blue sensor has a mass of 12 grams.”'
    quoted = claim + "\n\nThe page also says " + quote
    assert saved_answer(question, refs, quoted, ids) == (quoted + "[2]", [*ids, "ev_right"])
    for literal in ("> " + quote, "~~~text\n" + quote + "\n~~~"):
        answer = claim + "\n\n" + literal
        assert saved_answer(question, refs, answer, ids) == (answer, ids)


def test_a_table_mentioned_to_exclude_it_cannot_displace_the_requested_page():
    page = source("ev_body", "The measured voltage was 6 V. " + "Calibration was performed under load. " * 7, 1, 1)
    data = "Table 1. Weight readings\n| Specimen | Grams |\n" + "".join(
        f"| mass{i:02d} | {i} |\n" for i in range(195))
    table = source("ev_table", data, 1, data.count("\n") + 1, page=7)

    def cost(ref, text):
        return len(packed(AnswerJob.evidence_entry(ref, text))) + 1

    room = cost(table, data) + 3
    for question in ("根据第2页的正文，电压是多少？请忽略表1。", "On page 2 what voltage was measured? Ignore Table 1."):
        for budget in (room, room * 2):
            selection = compose([page], [table], question, (), budget, cost)
            assert [ref["id"] for ref, _ in selection] == ["ev_body"]
    mixed = dict(table, text=table["text"] + "\nThe calibration described in the prose also applies here.")
    included = compose([page, mixed], [], question, (), room * 2, cost)
    assert any("calibration described" in text for _, text in included)
    selection = compose([page], [table], "What does Table 1 report?", (), room, cost)
    assert selection[0][0]["id"] == "ev_table"


def test_a_second_tables_excerpt_count_keeps_its_own_subject():
    refs = [source("ev_a", "Table 1. Voltage readings\n| Sensor | Volts |\n| a | 3 |", 1, 3),
            source("ev_b", "| b | 6 |", 4, 4), source("ev_c", "| c | 9 |", 5, 5),
            source("ev_d", "Table 2. Mass readings\n| Sensor | Grams |\n| a | 10 |", 6, 8),
            source("ev_e", "| b | 12 |", 9, 9)]
    question = "表1分成几段摘录？也说明文中对照表的分段。"
    body = "表1有三段摘录。[1]\n\n作为对照的表2如下。[2]\n表格被拆成两段摘录。"
    assert saved_answer(question, refs, body, ["ev_a", "ev_d"]) == (body, ["ev_a", "ev_d"])
    single = "表1如下。[1]\n表格被拆成两段摘录。"
    corrected, ids = saved_answer("表1分成几段摘录？", refs, single, ["ev_a"])
    assert "至少有 3 段" in corrected and ids == ["ev_a"]
