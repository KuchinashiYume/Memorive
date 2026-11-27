"""Checking the sentences of an answer against the excerpts (research/workspace/answer_evidence.py).

The model's supported verdict is checked against its source quotes. For Chinese pairs and pairs in two
languages the mechanical comparison checks numbers and units. Other same-language pairs also compare
words. All papers here are made up.
"""
from __future__ import annotations

import hashlib
import json
import re

import pytest

from memorive.documents.card_review.claim_evidence import validate_claim_evidence_review
from memorive.platform.language import freeze
from memorive.platform.language.evidence import generated
from memorive.research.workspace.answer_evidence import AnswerEvidence
from memorive.research.workspace.search_words import same_language
from memorive.research.workspace.service import ResearchWorkspace

NUMBERS = "模型判为有支持，但这一句的数字或单位没有在所引的原文里全部对上，请对照原文核对。"
WORDS = "模型判为有支持，但这一句的用词和所引的原文对不上，请对照原文核对。"
CODE = re.compile(r"[A-Z]{3,}_[A-Z_]{3,}")


def judged(sentence, *sources, language="zh-CN", quote=None):
    """What becomes of a sentence that a model calls supported by these excerpts."""
    check = {"claims": [{"id": "c1", "review_text": sentence}],
             "retained_evidence": [{"id": f"ev_{n}", "text": text} for n, text in enumerate(sources)]}
    evidence = [dict({"id": f"ev_{n}"}, **({} if quote is None else {"quote": quote})) for n in range(len(sources))]
    rows = {"reviews": [{"claim_id": "c1", "status": "SUPPORTED", "reason": "原文写了。", "conditions": "",
                         "role": "文献报告", "evidence": evidence}]}
    row, = AnswerEvidence(None)._validated_reviews(rows, check, ["c1"], freeze(explicit_locale=language))
    assert len(row["evidence"]) == len(sources)
    return row["status"], row["mechanical_issues"]


# The paper and the answer of the guide's walk: 7 of 7 sentences were "to be checked again" before.
TASKS = ("Adults aged 18 to 79 took part. Working memory was measured with digit span and a two-back task. All sessions "
         "took place between nine and noon.")
YOUNGER = "Scores fell with shorter sleep in the younger groups. Analyses were planned before the data were seen."
AGE = ("The link between short sleep and working-memory scores held for adults under 60; above 60 the difference was not "
       "significant (p = 0.21).")
LIMITS = "The oldest group was small, and sleep was self-reported."


@pytest.mark.parametrize("sentence,sources", [
    ("根据提供的文献《Short sleep and working memory by age group》，睡眠不足与工作记忆的关系在 60 岁以上人群中并不显著，"
     "这与 60 岁以下人群存在显著关联的结果不同。", [AGE]),
    ("具体而言，该研究纳入了 18 至 79 岁的成年人，使用数字广度（digit span）和双背任务（two-back task）来测量工作记忆。", [TASKS]),
    ("结果显示，在较年轻的组别中，睡眠越短，工作记忆得分越低。", [YOUNGER]),
    ("然而，在 60 岁以下的成年人中，短睡眠与工作记忆得分之间的关联是成立的；而在 60 岁以上的人群中，这种差异并不显著（p = 0.21）。",
     [YOUNGER, AGE]),
    ("需要注意的是，这一结论存在局限性。", [LIMITS]),
    ("作者指出，最年长组的样本量较小，且睡眠数据是通过自我报告获得的，这可能引入测量误差或偏差。", [LIMITS]),
    ("因此，虽然数据显示 60 岁以上人群未观察到显著的短睡眠与工作记忆关联，但受限于样本量和测量方法，这一结果的解释需谨慎。",
     [AGE, LIMITS]),
])
def test_chinese_sentences_about_an_english_paper_can_be_supported(sentence, sources):
    assert judged(sentence, *sources) == ("SUPPORTED", [])


@pytest.mark.parametrize("sentence,source", [
    ("COD 去除率达到 95%。", "The removal of chemical oxygen demand reached 95% on day 40."),
    ("去除率为95%，温度在35℃左右。", "The removal reached 95% at 35 °C."),                    # no space before the numbers
    ("共调查了 1200 名成年人。", "A sample of n = 1,200 adults was surveyed."),
    ("温度保持在 10～20 ℃，受试者 18 至 79 岁。", "Kept at 10–20 °C; the participants were aged 18-79."),
    ("储存温度为-20 ℃。", "Samples were stored at −20 °C."),
    ("反应器的工作容积为2.5升。", "The reactor held 2.5 L of mixed liquor."),
    ("采用 2.5 升反应器，每次取10毫升样品。", "A 2.5-L reactor was used; samples of 10 ml were taken."),      # Han letters after the unit
    ("采用 2.5 升高压反应釜。", "A high-pressure vessel of 2.5 litres was used."),
    ("The reactor held 2.5 L of liquor.", "反应器中装有2.5升混合液。"),
    ("温度由5升高到10℃，再由 10 升至 20 ℃，又从20升到30℃。", "It rose from 5 to 10, 20 and 30 °C."),      # 升 is a verb
    ("进水流量为5升/天。", "The inflow was 5 L/d."),
    ("毎日2.5リットルを加えた。", "Each day 2.5 L of the medium was added."),
    ("菌数为2.5×10⁵ CFU/mL，温度为３５℃。", "The count was 2.5×10^5 CFU/mL at 35 °C."),
    ("浓度为 10⁻³ mol/L。", "The concentration was 10⁻³ mol/L."),
    ("菌数为 10⁵～10⁶ CFU/mL，另一组为 10^{7}。", "It was 10<sup>5</sup>–10^6 CFU/mL and 10⁷ in the other group."),
    ("菌数为 2.5×10⁵ CFU/mL。", "The count was 2.5E+05 CFU/mL."),
    ("速率为 0.35 h^-1，R^2 为 0.95。", "The rate was 0.35 h⁻¹ (R² = 0.95)."),
    ("每天给药 5 毫克，共5公斤，每次取5微克。", "The dose was 5 mg per day, 5 kg in all; each time 5 μg was taken."),
    ("COD 从 120 mg/L 降至 15 mg/L。", "COD fell from 120 to 15 mg/L."),                           # the unit once
    ("剂量为 5 毫克、10 毫克和 20 毫克。", "Doses of 5, 10 and 20 mg were given."),
    ("COD 为 120 毫克/升。", "COD (mg/L) TN (mg/L) 120 15"),                                      # in the head of a table
    ("以 12000 g 离心 10 min。", "Centrifuged at 12,000 × g for 10 min."),
    ("浓度为 5 毫克/升。", "The concentration was 5 mg/L."),                                        # a concentration, however written
    ("浓度为5毫克每升，另一组 8 mg/L。", "The concentration was 5 mg L⁻¹ and 8 mg·L<sup>-1</sup> in the other group."),
    ("浓度为 5 毫克/升，另一组 8 毫克/毫升。", "It was 5 mg per liter and, in the other group, 8 mg mL-1."),
    ("浓度为 5 毫摩尔/升，另一组 8 微摩/升。", "It was 5 mM and 8 μmol L⁻¹."),
    ("储备液 5 mg/mL，终浓度 5 mg/L。", "A stock of 5 mg/mL was diluted to 5 mg/L."),
    ("COD 从 120 毫克/升到 150 毫克/升，再升至160毫克/升。", "COD rose from 120 mg/L to 150 and 160 mg/L."),
    ("每天给药 5 毫克/公斤。", "Doses of 5 mg were given."),                                         # not said per what
    ("去除率从 15% 增至 20%。", "Removal (%) before 15 after 20"),                                  # percentages
    ("去除率从 15% 增至 20%，另一组为百分之 8.5。", "Removal rose from 15 to 20 percent and to 8.5 per cent in the other group."),
    ("去除率为15%-20%，提高了 5 个百分点。", "Removal was 15–20%, 5% more."),
    ("共 95 名，占 95%。", "A total of 95, which is 95%."),
    ("共 95 名。", "A total of 95 people. The 95% interval was wide."),
    ("除去率は15パーセントだった。", "Removal was 15%."),
    ("去除率达 95％。", "Removal reached 95%."),
    ("给药 5 毫克/天，补液 8 毫升每小时。", "The dose was 5 mg per day, with 8 mL h⁻¹ of fluid."),              # per a time
    ("流速 5 mL/min，每周 7 毫克/周，每年 9 克/年。", "The flow was 5 mL min-1; 7 mg/week and 9 g per year were given."),
    ("给药 5 毫克/公斤/天，另一组 8 毫克/（公斤·天）。", "The dose was 5 mg/(kg·d) and 8 mg kg⁻¹ d⁻¹ in the other group."),
    ("每天给药 5 毫克/公斤。", "The dose was 5 mg/kg per day."),                                    # a part of it said before
    ("每天加入 5 毫升营养液。", "Each flask was given 5 mL per day."),
    ("浓度为 5 毫克/立方米。", "The concentration was 5 mg/m³."),                                   # per what is not known
    ("剂量为 5 毫克／升。", "The dose was 5 mg/L."),
    ("系数为 0.5，另一个为.8。", "The factors were .5 and 0.8."),
    ("菌数为 2.5x10^5 CFU/mL。", "The count was 2.5×10⁵ CFU/mL."),
    ("5 天后，86 名志愿者，35 ℃。", "After 5 days, 86 volunteers, 35 °C."),
    ("共 10⁵ 个。", "A total of 1e5 cells."),
    ("① 浓度为 0.5 g·L⁻¹，去除率分别为95，120天后为 90%。", "It was 95 at 0.5 g/L, and 90% after 120 days."),
    ("睡眠不足6時間の人は得点が12%低かった。", "Those who slept under 6 hours scored 12% lower."),       # Japanese, English
    ("睡眠不足六时的人得分低 12%。", "睡眠が6時間未満の人では、得点が12%低かったと報告されている。"),         # Chinese, Japanese
    ("Removal reached 95% at 35 degrees.", "温度为35℃时，去除率达到95%，出水稳定。"),                 # English, Chinese
])
def test_in_two_languages_the_numbers_decide(sentence, source):
    assert not same_language(sentence, source)
    assert judged(sentence, source) == ("SUPPORTED", [])


@pytest.mark.parametrize("sentence,source", [
    ("COD 去除率达到 87%。", "The removal of chemical oxygen demand reached 95% on day 40."),
    ("去除率为87%。", "The removal reached 95% at 35 °C."),
    ("去除率由60%升到95%。", "The removal reached 95% at 35 °C."),
    ("共调查了 1300 名成年人。", "A sample of n = 1,200 adults was surveyed."),
    ("储存温度为 20 ℃。", "Samples were stored at −20 °C."),
    ("反应器的工作容积为2.5毫升。", "The reactor held 2.5 L of mixed liquor."),
    ("采用 2.5 毫升反应器。", "The reactor held 2.5 L of mixed liquor."),
    ("每天加入2.5升营养液。", "Each day 2.5 mL of the medium was added."),
    ("每天加入2.5L营养液。", "Each day 2.5 mL of the medium was added."),
    ("The reactor held 2.5 mL of liquor.", "反应器中装有2.5升混合液。"),
    ("毎日2.5ミリリットルを加えた。", "Each day 2.5 L of the medium was added."),
    ("菌数为2.5×10⁵ CFU/mL。", "The count was 2.5×10⁶ CFU/mL."),
    ("浓度为 10⁻³ mol/L。", "The concentration was 10³ mol/L."),
    ("浓度为 10⁻³ mol/L。", "The concentration was 10⁻⁵ mol/L."),
    ("采用 2.5 升高压反应釜。", "A high-pressure vessel of 2.5 mL was used."),
    ("共有９５人。", "87 people took part."),
    ("菌数为 10⁵ CFU/mL。", "The count was 105 CFU/mL."),                                        # an exponent is not a digit
    ("菌数为 10^5 CFU/mL。", "The count was 105 CFU/mL."),
    ("共有 105 人。", "The count was 10⁵ per mL."),
    ("共有 105 人。", "The count was 10<sup>5</sup> per mL."),
    ("菌数为 2.5E5 CFU/mL。", "The count was 2.5E6 CFU/mL."),
    ("每天给药 5 毫克。", "The dose was 5 g per day."),
    ("每天给药5 mg。", "The dose was 5 g per day."),
    ("浓度为 5 毫克/升。", "The concentration was 5 g/L."),
    ("进水流量为 5 升/天。", "The inflow was 5 mL/d."),
    ("The dose was 5 mg per day.", "每天给药5克，连续给药两周。"),
    ("毎日5ミリグラムを与えた。", "The dose was 5 g per day."),
    ("浓度为 5 毫克/升。", "The concentration was 5 mg/mL."),                                       # a concentration per something else
    ("浓度为5毫克每升。", "The concentration was 5 mg·mL<sup>-1</sup>."),
    ("浓度为 5 毫克/升。", "The concentration was 5 mg per millilitre."),
    ("剂量为 5 毫克/公斤。", "The dose was 5 mg g-1."),
    ("浓度为 5 毫摩尔/升。", "The concentration was 5 μM."),
    ("COD 从 120 毫克/升到 15 毫克/升。", "COD fell from 120 mg/mL to 15 mg/mL."),
    ("The concentration was 5 mg/mL.", "浓度为5毫克/升，持续两周。"),
    ("血糖为 5 毫克/分升。", "The glucose was 5 mg/L."),
    ("去除率从 15% 增至 20%。", "The count rose from 15 to 20."),
    ("去除率为百分之 15。", "The count was 15."),
    ("计数从 15 增至 20。", "The removal rose from 15% to 20%."),
    ("Counts rose from 15 to 20.", "去除率从15％增至20％，较稳定。"),
    ("计数为 15。", "The removal was 15 percent."),
    ("计数为 1。", "Removal rose from 1% to 15%."),
    ("工作容积为 2.5 升。", "The ratio was 2.5 and the reactor was large."),
    ("给药 5 毫克/天。", "The dose was 5 mg/h."),
    ("给药 5 毫克每天。", "The dose was 5 mg h⁻¹."),
    ("流速 5 mL/min。", "The flow was 5 mL/h."),
    ("流速为5毫升/分钟。", "The flow was 5 mL per second."),
    ("给药 5 毫克/公斤/天。", "The dose was 5 mg/(kg·h)."),
    ("浓度为 5 毫克/升。", "The concentration was 5 mg/m³."),
    ("浓度为 5 毫克/立方米。", "The concentration was 5 mg/L."),
    ("The dose was 5 mg/d.", "每次给药5毫克/小时，连续给药两周。"),
    ("系数为 .5。", "The factor was .8."),
    ("菌数为 2.5x10^5 CFU/mL。", "The count was 2.5x10^6 CFU/mL."),
    ("得点は15%低かったです。", "Those who slept under 6 hours scored 12% lower."),
    ("Removal reached 87% at 35 degrees.", "温度为35℃时，去除率达到95%，出水稳定。"),
])
def test_in_two_languages_another_number_or_unit_is_still_to_be_checked_again(sentence, source):
    assert judged(sentence, source) == ("NEEDS_REVIEW", [NUMBERS])


def test_the_numbers_of_one_sentence_are_looked_for_in_one_excerpt():
    sources = ["The 86 volunteers made 21% more errors.", "The others scored 12% lower."]
    assert judged("86 人的错误多了 21%，另一组得分低 12%。", *sources) == ("NEEDS_REVIEW", [NUMBERS])


@pytest.mark.parametrize("sentence,source,expected", [
    ("Habitual sleep under 6 hours went with scores 12% lower.", "Those with habitual sleep under 6 hours had scores 12% lower.", ("SUPPORTED", [])),
    ("Habitual sleep under 6 hours went with scores 15% lower.", "Those with habitual sleep under 6 hours had scores 12% lower.", ("NEEDS_REVIEW", [NUMBERS])),
    ("Reaction time rose by 12%.", "Those with habitual sleep under 6 hours had scores 12% lower.", ("NEEDS_REVIEW", [WORDS])),
    ("反応時間は12%長くなった。", "睡眠が6時間未満の参加者では、作業記憶の得点が12%低かった。", ("NEEDS_REVIEW", [WORDS])),
    ("COD removal reached 95% per cycle.", "Removal of COD reached 95% per cycle.", ("SUPPORTED", [])),
    ("COD removal reached 95% per cycle.", "De Man, A. et al. 95 (2019).", ("NEEDS_REVIEW", [WORDS])),       # a list of references
])
def test_in_one_language_the_words_count_as_before(sentence, source, expected):
    assert same_language(sentence, source)
    assert judged(sentence, source) == expected


@pytest.mark.parametrize("sentence,source,expected", [
    pytest.param("结果显示，COD 去除率达到 95%，出水水质稳定。",
                 "本研究中，反应器运行 40 天后 COD 去除率达到 95%，出水水质保持稳定。",
                 ("SUPPORTED", []), id="chinese-cod"),
    pytest.param("睡眠不足 6 小时的人工作记忆得分低 12%。",
                 "睡眠不足 6 小时的受试者在工作记忆任务上的得分低 12%。",
                 ("SUPPORTED", []), id="chinese-short-sleep"),
    pytest.param("最年长组的样本量较小。",
                 "最年长组的样本量较小，且睡眠时长为自我报告。",
                 ("SUPPORTED", []), id="chinese-shortened"),
    pytest.param("该研究的局限在于样本量较小。",
                 "本研究存在局限：最年长组的样本量较小，且睡眠时长为自我报告。",
                 ("SUPPORTED", []), id="chinese-limitations"),
    pytest.param("最年长组的样本量较小，且睡眠时长为自我报告。",
                 "最年长组的样本量较小，且睡眠时长为自我报告。",
                 ("SUPPORTED", []), id="chinese-exact"),
    pytest.param("睡眠が6時間未満の人は得点が12%低かった。",
                 "睡眠が6時間未満の参加者では、作業記憶の得点が12%低かった。",
                 ("SUPPORTED", []), id="japanese-short-sleep"),
    pytest.param("最高齢群の標本は小さい。",
                 "最高齢群は標本が小さく、睡眠は自己報告であった。",
                 ("SUPPORTED", []), id="japanese-limitations"),
    pytest.param("Those who slept under six hours scored 12% lower.",
                 "Adults who slept under six hours scored 12% lower on the working-memory task.",
                 ("SUPPORTED", []), id="english-short-sleep"),
])
def test_same_language_paraphrase(sentence, source, expected):
    assert same_language(sentence, source)
    assert judged(sentence, source) == expected


@pytest.mark.parametrize("sentence,source", [
    ("睡眠不足6小时的人工作记忆得分低15%。", "睡眠不足6小时的受试者在工作记忆任务上的得分低12%。"),
    ("反应器装了 2.5 毫升混合液。", "实验采用的反应器内装有 2.5 升混合液。"),
], ids=["wrong-number", "wrong-unit"])
def test_chinese_paraphrase_with_a_wrong_number_or_unit_needs_review(sentence, source):
    assert same_language(sentence, source)
    assert judged(sentence, source) == ("NEEDS_REVIEW", [NUMBERS])


def test_chinese_paraphrase_requires_a_source_quote_with_the_claimed_number():
    sentence = "工作记忆得分低了 12%。"
    source = "受试者在工作记忆任务上的得分低 12%。睡眠时长为自我报告。"
    with pytest.raises(ValueError, match="REVIEW_QUOTE_NOT_IN_SOURCE"):
        judged(sentence, source, quote=sentence)
    assert judged(sentence, source, quote="睡眠时长为自我报告。") == ("NEEDS_REVIEW", [NUMBERS])


def test_a_quote_that_is_not_in_the_source_stops_the_check():
    with pytest.raises(ValueError, match="REVIEW_QUOTE_NOT_IN_SOURCE"):
        judged("去除率为95%。", "The removal reached 95% at 35 °C.", quote="The removal reached 96% at 35 °C.")
    assert judged("去除率为95%。", "The removal reached 95% at 35 °C. It fell later.", quote="The removal reached 95% at 35 °C.") == ("SUPPORTED", [])
    # A number of the excerpt that is not in the part the model quotes does not count.
    assert judged("去除率为95%。", "The removal reached 95%. It fell later.", quote="It fell later.") == ("NEEDS_REVIEW", [NUMBERS])


@pytest.mark.parametrize("language", ["zh-CN", "en-US", "ja-JP"])
def test_the_note_is_a_sentence_in_the_users_language(language):
    for note, sentence, source in ((NUMBERS, "去除率为87%。", "The removal reached 95%."), (WORDS, "Reaction time rose.", "Scores fell with shorter sleep.")):
        status, (said,) = judged(sentence, source, language=language)
        assert status == "NEEDS_REVIEW" and not CODE.search(said)
        assert said == generated(note, freeze(explicit_locale=language)) and (said == note) == (language == "zh-CN")


def test_the_check_of_cards_compares_words_in_two_languages_as_before():
    claim = {"claim_id": "c", "original_text": "去除率为 95%。", "mapping_status": "resolved",
             "atoms": [{"atom_id": "a", "required": True, "allowed_link_ids": ["l"]}]}
    view = {"paper_id": "", "claims": [claim], "claim_evidence_links": [{"link_id": "l", "claim_id": "c", "evidence_id": "e", "mapping_status": "exact"}],
            "evidence_records": [{"evidence_id": "e", "chunk_id": "k", "quote": "The removal reached 95%.", "anchor_quality": "exact_quote"}]}
    payload = {"claim_reviews": [{"claim_id": "c", "atom_reviews": [{"atom_id": "a", "status": "SUPPORTED", "evidence_link_ids": ["l"]}]}]}
    checked = validate_claim_evidence_review(payload, view, [{"chunk_id": "k", "text": "The removal reached 95%."}])
    assert checked["errors"] == ["EVIDENCE_SCOPE_MISMATCH"]


# The same in the chat: one model answers, another checks the answer

WRITER, CHECKER = ({"profile_ref": f"local:{name}", "eligible": True, "profile_kind": "LOCAL", "binding_hash": name, "model_name": name}
                   for name in ("qwen3.8:27b", "gemma4:26b"))


def test_the_reply_of_a_check_in_the_chat(tmp_path):
    def model(*, profile_ref, prompt, job_id, response_schema):
        fields = response_schema["properties"]
        if "words" in fields:
            response = {"words": ["sleep", "working memory"]}
        elif "reviews" in fields:
            payload = json.loads(prompt[prompt.index("Use the JSON schema.\n") + len("Use the JSON schema.\n"):])
            response = {"reviews": [{"claim_id": c["id"], "status": "SUPPORTED", "reason": payload["evidence"][0]["id"] + " 写了。", "conditions": "", "role": "文献报告",
                                     "evidence": [{"id": r["id"]} for r in payload["evidence"]]} for c in payload["claims"]]}
        else:
            response = {"answer": "60 岁以上的差别不显著（p = 0.21）[1]。得分低了 40% [1]。", "needs_agent": False,
                        "citations": list(dict.fromkeys(re.findall(r"ev_[0-9a-f]{32}", prompt)))[:1]}
        return {"response": response, "model_name": profile_ref.split(":", 1)[1],
                "execution_receipt": {"status": "PASS", "token_usage": {"input_tokens": 3}, "behavior_sha256": "b"}}

    def ask(question, request_id, profile):
        thread = workspace.thread_get(thread_id)
        workspace.attachments.configure(thread_id, thread["revision"], {"artifact_ids": [paper["id"]], "profile_ref": profile["profile_ref"]})
        job = workspace.ask(thread_id, question, request_id, artifact_ids=[paper["id"]])
        for future in list(workspace.futures.values()):
            future.result(timeout=120)
        job = workspace.job_status(job["id"])
        assert job["status"] == "COMPLETE", job.get("error")
        return [m for m in workspace.thread_get(thread_id)["messages"] if m["role"] == "assistant"][-1]["text"]

    library = tmp_path / "library"
    library.mkdir()
    path = library / "b.md"
    path.write_text("# Short sleep\n\n" + AGE + "\n\n" + LIMITS + "\n", encoding="utf-8")
    workspace = ResearchWorkspace(tmp_path / "workspace", catalog=lambda: [dict(WRITER), dict(CHECKER)], model=model)
    try:
        thread = workspace.thread_create()
        thread_id = thread["id"]
        paper = workspace.index.add_library_file(thread["project"], path=path, root=library, external_id="b",
                                                 expected_hash=hashlib.sha256(path.read_bytes()).hexdigest(), title="B", material_layer="cleaned")
        ask("60 岁以上也一样吗？", "question-0001", WRITER)
        first, second = ask("核对上一条回答", "question-0002", CHECKER).split("\n\n")
        assert "有支持：[1] 写了。" in first and "需复核" not in first and "ev_" not in first + second
        assert "需复核：" in second and NUMBERS in second
        assert not CODE.search(first + second)
    finally:
        workspace.close()
