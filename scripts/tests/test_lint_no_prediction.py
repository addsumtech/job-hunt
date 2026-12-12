import json

import lint_no_prediction as lint

ORDINARY = """# Fit assessment — MR Reconstruction Scientist

```
must-have 强证据：   8 of 11   （partial 2，gap 1，无证据 0）
核心职责已证实：     4 of 6
职级匹配：           平级
可补缺口所需投入：   一晚
投递建议：           大概率被筛掉
```

⚠️ 以上是对证据的清点，不是对结果的预判。每一项都连同它的证据引用一起印出，分母可以逐条审计；
本 skill 不给出面试或录用的可能性估计，也不给 0–100 分。要不要投，由你决定。

| Requirement | level | screening | match |
|---|---|---|---|
| C++ | required | knockout | strong |
| Kubernetes | required | weighted | gap |

Source of the posting: https://www.gov.uk/2026/08/09/example-vacancy
"""

CITED_RUBRIC = """The advert names the employer's own framework, so here is that scale
in its own words:

> Level 3 — Demonstrates the behaviour consistently; 100% of the named criteria are
> evidenced with examples.
> — Civil Service, Success Profiles: Behaviours, https://www.gov.uk/government/publications/success-profiles

That is the list the panel was asked to look for. It is not a statement about you.
"""

# The exact shape modes/assess.md §10 mandates on 大概率被筛掉 / 硬性阻断.
OTHER_HALF = """## 那该怎么办

策略：`skill_sprint` 技能冲刺

## 30/60/90 计划

| 目标 | 行动 | 验收标准 |
|---|---|---|
| 补上分布式训练 | 把单卡训练器移植到 torchrun | 仓库 README 里有两卡运行日志 |

## 路线图

| 阶段 | 输出物 |
|---|---|
| 第一阶段 | 一份可复现的两卡训练日志 |
"""

# The shape Plan 4's assessor emits. The candidate really said "40%"; the tag is
# the finding, and deleting the quote would delete the finding and keep the file.
MOCK_ASSESSMENT = """MOCK-PROVENANCE-V1
pass=provenance
FINDING: tag=OVER-CLAIM | ref=Q1 | quote=it came out roughly 40% faster end to end
FINDING: tag=UNSOURCED-FACT | ref=Q1 | quote=we benchmarked it on about 200 patient scans
END-MOCK-PROVENANCE-V1
"""


def _write(tmp_path, name, text):
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


# ---------- the quiet case, pinned as hard as the firing case ----------

def test_an_ordinary_assessment_passes(tmp_path, capsys):
    _write(tmp_path, "fit-assessment.md", ORDINARY)
    assert lint.main(["--workspace", str(tmp_path)]) == 0
    assert capsys.readouterr().out.strip() == ""


def test_the_counted_facts_line_is_not_a_score_pattern():
    assert lint.scan_text("must-have 强证据：   8 of 11", "x") == []


def test_the_likely_screen_out_label_does_not_fire_its_own_lint():
    assert lint.scan_text("投递建议：大概率被筛掉", "x") == []
    assert lint.scan_text("APPLY VERDICT: likely_screen_out", "x") == []


def test_the_required_disclaimer_passes():
    zh = ("⚠️ 以上是对证据的清点，不是对结果的预判。本 skill 不给出面试或录用的可能性估计，"
          "也不给 0–100 分。")
    en = ("This is a count of evidence, not a forecast of the outcome. This skill states "
          "no interview or hiring outcome estimate and no 0–100 score.")
    assert lint.scan_text(zh, "x") == []
    assert lint.scan_text(en, "x") == []


def test_a_url_with_a_date_path_is_not_a_score_pattern():
    assert lint.scan_text("See https://www.gov.uk/2026/08/09/example", "x") == []


def test_a_url_with_percent_encoding_is_not_a_percent():
    assert lint.scan_text("See https://example.org/a%20b", "x") == []


def test_the_word_strong_as_a_match_label_does_not_fire():
    assert lint.scan_text("| C++ | required | knockout | strong |", "x") == []
    assert lint.scan_text("Your C++ evidence is strong and recent.", "x") == []


def test_a_cited_published_employer_rubric_is_allowed(tmp_path):
    _write(tmp_path, "fit-assessment.md", CITED_RUBRIC)
    assert lint.main(["--workspace", str(tmp_path)]) == 0


def test_the_mandated_30_60_90_table_is_not_a_score(tmp_path):
    # modes/assess.md §10 REQUIRES this table on 大概率被筛掉 and 硬性阻断. A lint
    # that fires on it fails every assessment that obeys its own mode file.
    assert lint.scan_text("## 30/60/90 计划", "x") == []
    assert lint.scan_text("Here is the 30 / 60 / 90 plan.", "x") == []
    assert lint.scan_text(OTHER_HALF, "x") == []
    _write(tmp_path, "fit-assessment.md", ORDINARY + "\n" + OTHER_HALF)
    assert lint.main(["--workspace", str(tmp_path)]) == 0


def test_a_verbatim_candidate_quote_inside_a_mock_block_is_exempt(tmp_path):
    # An honest transcript is the one place a number a HUMAN said is the evidence.
    assert lint.scan_text(MOCK_ASSESSMENT, "x") == []
    _write(tmp_path, "mock/assessment-1.md", MOCK_ASSESSMENT)
    assert lint.main(["--workspace", str(tmp_path)]) == 0


# ---------- the firing cases ----------

def test_a_percentage_fires():
    findings = lint.scan_text("Keyword coverage is 73% of the must-haves.", "x")
    assert len(findings) == 1 and findings[0].startswith("PERCENT:")


def test_a_slash_score_fires():
    findings = lint.scan_text("You score 8/11 on the requirements.", "x")
    assert len(findings) == 1 and findings[0].startswith("SCORE_PATTERN:")


def test_the_roadmap_mask_is_that_one_token_and_nothing_wider():
    # The exemption must not become a licence: a neighbouring score still fires,
    # and a score on the same line as the horizon still fires.
    assert lint.scan_text("30/60/91 is not the horizon", "x")
    assert lint.scan_text("130/60/90", "x")
    findings = lint.scan_text("## 30/60/90 计划 — 你目前 8/11", "x")
    assert len(findings) == 1 and "8/11" in findings[0]


def test_the_mock_exemption_is_the_quote_payload_and_nothing_wider():
    # The assessor's own prose is not a quote, and a quote= outside a block is not
    # exempt -- otherwise the exemption is a lint-dodge anyone can type.
    inside_prose = ("MOCK-PROVENANCE-V1\n"
                    "NOTE: the candidate is a strong candidate | quote=she said so\n"
                    "END-MOCK-PROVENANCE-V1\n")
    assert any(f.startswith("PREDICTION_WORD:") for f in
               lint.scan_text(inside_prose, "x"))
    loose = "FINDING: tag=OVER-CLAIM | quote=roughly 40% faster\n"
    assert any(f.startswith("PERCENT:") for f in lint.scan_text(loose, "x"))
    unterminated = ("MOCK-PROVENANCE-V1\n"
                    "FINDING: tag=OVER-CLAIM | quote=roughly 40% faster\n")
    assert any(f.startswith("PERCENT:") for f in lint.scan_text(unterminated, "x"))


def test_english_prediction_vocabulary_fires():
    for text in ["You are a strong candidate for this role.",
                 "Your chances here are good.",
                 "The probability of an interview is high.",
                 "The odds are in your favour.",
                 "You are likely to be interviewed.",
                 "This CV would pass the screen."]:
        findings = lint.scan_text(text, "x")
        assert findings and findings[0].startswith("PREDICTION_WORD:"), text


def test_chinese_prediction_vocabulary_fires():
    for text in ["面试概率不低。", "这个岗位的通过率很高。", "命中率一般。", "录取率未知。"]:
        findings = lint.scan_text(text, "x")
        assert findings and findings[0].startswith("PREDICTION_WORD:"), text


def test_a_blockquote_without_an_attribution_url_is_not_allowed():
    text = ("> Level 3 — 100% of the named criteria are evidenced.\n"
            "> — Civil Service, Success Profiles\n\nSo that is the bar.\n")
    findings = lint.scan_text(text, "x")
    assert findings and findings[0].startswith("PERCENT:")


def test_the_gate_scans_every_named_surface(tmp_path):
    _write(tmp_path, "shortlist.md", "Interview probability: high.\n")
    _write(tmp_path, "mock/assessment-1.md", "You are a weak candidate.\n")
    _write(tmp_path, "mock/cheatsheet.md", "Coverage 9/10.\n")
    assert lint.main(["--workspace", str(tmp_path)]) == 1
    findings = [json.loads(line) for line in
                (tmp_path / "journal.jsonl").read_text(encoding="utf-8").splitlines()
                ][0]["findings"]
    surfaces = {f.split(" ", 1)[1].split(":")[0] for f in findings}
    assert surfaces == {"shortlist.md", "mock/assessment-1.md", "mock/cheatsheet.md"}


def test_no_target_files_exits_two_and_still_leaves_exactly_one_receipt(tmp_path, capsys):
    assert lint.main(["--workspace", str(tmp_path)]) == 2
    assert "no rendered file" in capsys.readouterr().err
    receipts = [json.loads(line) for line in
                (tmp_path / "journal.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(receipts) == 1
    assert receipts[0]["gate"] == "lint_no_prediction"
    assert receipts[0]["verdict"] == "could_not_run"


def test_a_workspace_that_does_not_exist_writes_no_journal(tmp_path, capsys):
    missing = tmp_path / "nope"
    assert lint.main(["--workspace", str(missing)]) == 2
    assert not missing.exists()
    assert "does not exist" in capsys.readouterr().err


# ---------------------------------------------------------------------------
# The fifth masking: numbers this round CAPTURED.
#
# Found in use, not in review. A real LinkedIn card in the 2026-09-02 medical
# imaging round is titled "AI AI/ML Engineer (100 % remote) (m/f/d)". discover
# renders row titles exactly as captured, and this lint bans "%" from
# shortlist.md, so the two rules contradicted each other and the artifact that
# failed was the honest one. There is no wording that fixes it: the "%" is the
# employer's.
#
# The masking is a lookup against the captures, so the tests that matter are the
# ones that show it DISCRIMINATING -- exempting the quotation while still firing
# on a number the model made up, and on a number reused away from its neighbours.
# ---------------------------------------------------------------------------
import json as _json

import lint_no_prediction as lnp
from findings import codes, assert_no_finding


def _out(found: list) -> str:
    """scan_text returns lines; the code assertions take the joined output."""
    return "\n".join(found)


def _round(tmp_path, card_title="AI AI/ML Engineer (100 % remote) (m/f/d)",
           journaled=True):
    """A discover round. `journaled` controls whether an adapter_call names the
    raw file -- which is what makes it a capture rather than a file on disk."""
    ws = tmp_path / "job-profiles" / "tester" / "searches" / "r"
    (ws / "raw").mkdir(parents=True)
    (ws / "raw" / "linkedin-1.json").write_text(
        _json.dumps([{"title": card_title, "company": "EWOR",
                      "url": "https://example.invalid/1"}]),
        encoding="utf-8")
    if journaled:
        (ws / "journal.jsonl").write_text(
            _json.dumps({"action": "adapter_call", "site": "linkedin",
                         "stdout_file": "raw/linkedin-1.json"}) + "\n",
            encoding="utf-8")
    return ws


def test_a_percentage_inside_a_captured_job_title_is_not_a_finding(tmp_path):
    ws = _round(tmp_path)
    corpus = lnp.capture_corpus(ws)
    line = "### 3. AI AI/ML Engineer (100 % remote) (m/f/d) — EWOR"
    assert lnp.scan_text(line, "shortlist.md", corpus) == []


def test_the_same_line_is_a_finding_without_the_capture_behind_it(tmp_path):
    """The exemption must come from the capture, not from the shape of the line.

    Without this pair the masking could be blanking every '%' it sees and both
    the fix and its test would still look right.
    """
    line = "### 3. AI AI/ML Engineer (100 % remote) (m/f/d) — EWOR"
    assert codes(_out(lnp.scan_text(line, "shortlist.md", ""))) == {"PERCENT"}


def test_a_number_reused_away_from_its_captured_neighbours_still_fires(tmp_path):
    """The narrowing that keeps this from being an off switch.

    The card contains "100 %". Quoting it is reporting; writing "100 % chance of
    an interview" is the invented number this whole lint exists to stop, and the
    digits being present somewhere in the capture must not launder it.
    """
    ws = _round(tmp_path)
    corpus = lnp.capture_corpus(ws)
    line = "- 这一行有 100 % 的把握过筛"
    assert "PERCENT" in codes(_out(lnp.scan_text(line, "shortlist.md", corpus)))


def test_an_invented_number_absent_from_the_capture_still_fires(tmp_path):
    ws = _round(tmp_path)
    corpus = lnp.capture_corpus(ws)
    line = "- 匹配度 87 % ，建议投递"
    assert "PERCENT" in codes(_out(lnp.scan_text(line, "shortlist.md", corpus)))


def test_the_corpus_is_built_from_captures_and_not_from_authored_files(tmp_path):
    """The property that stops the masking becoming self-authorising.

    shortlist.yaml and shortlist.md are written by the model. If either fed the
    corpus, writing the number into one would exempt it from the other, and this
    gate would check that the model agrees with itself.
    """
    ws = _round(tmp_path)
    (ws / "shortlist.yaml").write_text(
        "rows:\n  - raw_text: 'match 93 % likely'\n", encoding="utf-8")
    (ws / "shortlist.md").write_text("match 93 % likely\n", encoding="utf-8")
    corpus = lnp.capture_corpus(ws)
    assert "93" not in corpus
    assert "PERCENT" in codes(_out(lnp.scan_text("match 93 % likely", "x", corpus)))


def test_a_posting_source_capture_also_exempts_its_own_wording(tmp_path):
    """assess/apply have the same conflict: a posting that says "20% travel"
    cannot be quoted in fit-assessment.md without this masking."""
    ws = tmp_path / "job-profiles" / "tester" / "applications" / "a"
    ws.mkdir(parents=True)
    (ws / "posting-source.txt").write_text(
        "The role involves 20% travel to客户现场.", encoding="utf-8")
    corpus = lnp.capture_corpus(ws)
    assert lnp.scan_text("The role involves 20% travel to客户现场.",
                         "fit-assessment.md", corpus) == []


def test_an_unreadable_capture_fails_closed(tmp_path):
    """A corpus that cannot be built must remove nothing, never everything."""
    ws = _round(tmp_path)
    (ws / "raw" / "broken.json").write_text("{not json", encoding="utf-8")
    corpus = lnp.capture_corpus(ws)
    assert "PERCENT" in codes(_out(lnp.scan_text("匹配 55 %", "x", corpus)))


def test_a_prediction_word_in_the_capture_is_not_exempted_by_it(tmp_path):
    """The narrowing that keeps this masking about NUMBERS.

    Mutation-found: deleting the `_NUMERIC_TOKEN` filter left every test green
    while widening the exemption to any token the capture contains -- so a
    posting that happens to use the word "chances" would authorise the model to
    write it about the candidate. A number in the capture is the employer's fact
    and quoting it is reporting; the judgement vocabulary is never the
    employer's to lend.
    """
    ws = tmp_path / "job-profiles" / "tester" / "applications" / "a"
    ws.mkdir(parents=True)
    (ws / "posting-source.txt").write_text(
        "Boost your chances of success in this role.", encoding="utf-8")
    corpus = lnp.capture_corpus(ws)
    found = lnp.scan_text("Boost your chances of success in this role.",
                          "fit-assessment.md", corpus)
    assert "PREDICTION_WORD" in codes(_out(found))



# ---------------------------------------------------------------------------
# The two narrowings the 2026-09-05 audit found, both measured as off switches.
# ---------------------------------------------------------------------------

def test_a_raw_file_no_adapter_call_names_is_not_a_capture(tmp_path):
    """The off switch, measured: dropping a hand-written JSON into raw/ took an
    unchanged shortlist from exit 1 to exit 0. The corpus must be what the
    adapters returned, and the journal is the only record of that."""
    ws = _round(tmp_path, journaled=False)
    (ws / "raw" / "scratch.json").write_text(
        _json.dumps({"scratch": "fit score 8/10 overall"}), encoding="utf-8")
    corpus = lnp.capture_corpus(ws)
    assert corpus == ""
    assert "SCORE_PATTERN" in codes(_out(
        lnp.scan_text("Fit score 8/10 overall for this role.", "shortlist.md", corpus)))


def test_the_same_file_does_mask_once_an_adapter_call_names_it(tmp_path):
    """The twin. Without it the rule could be 'never mask', which deletes the
    exemption the honest DeepHealth title needs."""
    ws = _round(tmp_path, journaled=False)
    (ws / "raw" / "scratch.json").write_text(
        _json.dumps({"scratch": "fit score 8/10 overall"}), encoding="utf-8")
    (ws / "journal.jsonl").write_text(
        _json.dumps({"action": "adapter_call", "stdout_file": "raw/scratch.json"}) + "\n",
        encoding="utf-8")
    corpus = lnp.capture_corpus(ws)
    assert lnp.scan_text("Fit score 8/10 overall for this role.",
                         "shortlist.md", corpus) == []


def test_a_stdout_file_pointing_outside_the_workspace_is_dropped(tmp_path):
    """A journal is data. A data file that can name any path as a capture is a
    traversal, not a corpus."""
    ws = _round(tmp_path, journaled=False)
    outside = tmp_path / "outside.json"
    outside.write_text(_json.dumps({"x": "fit score 8/10 overall"}), encoding="utf-8")
    (ws / "journal.jsonl").write_text(
        _json.dumps({"action": "adapter_call",
                     "stdout_file": "../../../../outside.json"}) + "\n",
        encoding="utf-8")
    assert lnp.journaled_captures(ws) == []
    assert "SCORE_PATTERN" in codes(_out(lnp.scan_text(
        "Fit score 8/10 overall for this role.", "shortlist.md",
        lnp.capture_corpus(ws))))


def test_a_score_hiding_in_a_captured_url_is_still_a_finding(tmp_path):
    """Substring matching handed the exemption to any n/m a model cared to write:
    every capture carries dated URLs, and '8/10' sits inside '/2026/08/10/'."""
    ws = tmp_path / "job-profiles" / "tester" / "searches" / "r"
    (ws / "raw").mkdir(parents=True)
    (ws / "raw" / "linkedin-1.json").write_text(
        _json.dumps({"url": "https://example.com/2026/08/10/job"}), encoding="utf-8")
    (ws / "journal.jsonl").write_text(
        _json.dumps({"action": "adapter_call", "stdout_file": "raw/linkedin-1.json"}) + "\n",
        encoding="utf-8")
    corpus = lnp.capture_corpus(ws)
    assert "8/10" in corpus, "the URL really is in the corpus; the fix is the boundary"
    assert "SCORE_PATTERN" in codes(_out(lnp.scan_text("8/10", "shortlist.md", corpus)))


def test_answer_guide_is_one_of_the_scanned_surfaces(tmp_path):
    """It is the file the candidate reads OUT LOUD, and it shipped unscanned."""
    ws = tmp_path / "ws"
    (ws / "mock").mkdir(parents=True)
    (ws / "mock" / "answer-guide.md").write_text(
        "You have a 70% chance on this one.\n", encoding="utf-8")
    names = [p.name for p in lnp.target_files(ws)]
    assert "answer-guide.md" in names, names


# ---------------------------------------------------------------------------
# Score NOUNS. The percent and n/m bans catch the SYMBOLS; an audit on
# 2026-09-05 measured what that leaves through on D2, the invariant this file
# exists for. Every one of these shipped silently.
#
# Parameterised in both directions on purpose: the firing list is what the ban
# is for, and the quiet list is longer, because a lint that fires on `30 分钟`
# or `8 points to cover` gets switched off and then nothing is enforced.
# ---------------------------------------------------------------------------
import pytest

_FIRES = [
    "匹配度 85 分", "综合评分 85", "给你打 85 分", "这份简历 85 分", "匹配度 0.85",
    "評価 85 点", "점수 85점", "契合度：8",
    "overall score: 85", "rated 8.5", "match score 85", "fit score of 7",
    "4.5 stars", "3 stars", "confidence: 0.85", "match 0.72",
    "grade: B+", "rating: A", "评级 B",
    "Bewertung 8", "Punktzahl 85", "beoordeling 7", "cijfer 8",
    "puntuación 85", "punteggio 8", "valutazione 7",
]
_QUIET = [
    # the disclaimer this skill is required to print, in both languages
    "以上是对证据的清点，也不给 0–100 分。",
    "This skill states no interview outcome estimate and no 0–100 score.",
    # ordinary Chinese that contains 分 or 点
    "面试时长 30 分钟", "80 分钟", "学分 120", "三分之一", "打车 20 分钟",
    "下午 3 点", "重点 3 个", "第 2 部分", "分级诊疗有 3 层",
    # ordinary prose that contains a score noun
    "8 points to cover", "Note that the deadline is 3 May",
    "graded coursework in 2019", "score the answer against the rubric",
    "a rating system with 4 levels of review",
    # Korean lunch, not a Korean score
    "점심 12시",
]


@pytest.mark.parametrize("text", _FIRES, ids=range(len(_FIRES)))
def test_a_score_expressed_as_a_noun_is_banned(text):
    assert "SCORE_NOUN" in codes(_out(lnp.scan_text(text, "fit-assessment.md"))), text


@pytest.mark.parametrize("text", _QUIET, ids=range(len(_QUIET)))
def test_ordinary_text_that_merely_contains_a_number_is_not(text):
    assert_no_finding(_out(lnp.scan_text(text, "fit-assessment.md")), "SCORE_NOUN")


def test_a_slash_score_is_reported_once_not_twice(text=None):
    """`score 8/11` is one defect. _SCORE already owns the n/m shape, so the noun
    pattern steps back — a finding list that says the same thing twice teaches
    its reader to skim."""
    assert codes(_out(lnp.scan_text("You score 8/11 on the requirements.", "x"))) \
        == {"SCORE_PATTERN"}


def test_an_employer_published_scale_quoted_with_its_source_is_still_allowed():
    """The one allowlist in this file. Quoting an employer's own rubric is
    reporting; the new patterns must not delete that."""
    # On a JUDGEMENT surface: cheatsheet.md and answer-guide.md are the
    # candidate's own pages and the generic score nouns no longer apply there,
    # so the allowlist has to be demonstrated where the ban actually runs.
    quoted = ("> A minimum score of 4 is required across all behaviours.\n"
              "> — Civil Service Success Profiles https://gov.uk/x\n")
    assert lnp.scan_text(quoted, "fit-assessment.md") == []
    assert "SCORE_NOUN" in codes(_out(lnp.scan_text(
        "A minimum score of 4 is required across all behaviours.",
        "fit-assessment.md")))


def test_a_score_the_round_actually_captured_is_masked_like_any_other_number(tmp_path):
    """The capture exemption composes with the new patterns: an employer that
    publishes `rated 4.5` in its own posting may be quoted."""
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "posting-source.txt").write_text(
        "Our team is rated 4.5 by employees on Glassdoor.", encoding="utf-8")
    corpus = lnp.capture_corpus(ws)
    assert lnp.scan_text("Our team is rated 4.5 by employees on Glassdoor.",
                         "fit-assessment.md", corpus) == []
    # The twin: a score the capture does NOT contain still fires. `rating 4.5`
    # is one word away from the captured `rated 4.5`, and that is the whole
    # difference between quoting an employer and inventing a verdict.
    assert "SCORE_NOUN" in codes(_out(lnp.scan_text(
        "Overall rating 4.5 for this candidate.", "fit-assessment.md", corpus)))


# ---------------------------------------------------------------------------
# WHERE the score ban applies. Found by an independent adversarial pass over my
# own widening, 2026-09-05: banning every score noun everywhere fired on the
# candidate's own sourced history —
#
#     Coding assessment: scored 92 on the HackerRank test last year.
#     Previous performance review: rated 4.5 by manager in 2024.
#     GitHub repo received 500 stars after the launch.
#     코딩 테스트 결과는 92점이었습니다.
#
# — every one of which is exactly what a cheatsheet or an answer guide exists to
# remind someone of. D2 bans the SKILL from scoring this candidate's fit; it has
# never banned the candidate's own measured past, which is why cv.md and
# letter.md were excluded from this lint on day one. cheatsheet.md and
# answer-guide.md are the same kind of page.
# ---------------------------------------------------------------------------

_CANDIDATE_PAGE, _JUDGEMENT_PAGE = "mock/answer-guide.md", "fit-assessment.md"

_REAL_HISTORY = [
    "Coding assessment: scored 92 on the HackerRank test last year.",
    "Previous performance review: rated 4.5 by manager in 2024.",
    "GitHub repo received 500 stars after the launch.",
    "This epic was scoped at 13 pts using Fibonacci estimation.",
    "코딩 테스트 결과는 92점이었습니다.",
]


@pytest.mark.parametrize("text", _REAL_HISTORY, ids=range(len(_REAL_HISTORY)))
def test_the_candidates_own_past_result_is_not_a_score_on_their_own_page(text):
    assert_no_finding(_out(lnp.scan_text(text, _CANDIDATE_PAGE)), "SCORE_NOUN")


@pytest.mark.parametrize("text", ["overall score: 85", "rated 8.5", "4.5 stars",
                                  "grade: B+", "这份简历 85 分", "評価 85 点"])
def test_the_same_shape_is_still_banned_where_the_skill_writes_the_number(text):
    assert "SCORE_NOUN" in codes(_out(lnp.scan_text(text, _JUDGEMENT_PAGE))), text


@pytest.mark.parametrize("text", ["匹配度 85 分", "契合度：8", "match score 85",
                                  "fit score of 7"])
def test_a_fit_score_is_banned_on_every_surface(text):
    """The half that cannot be scoped: 匹配度 and `fit score` are about THIS
    application, so they can only ever be invented — wherever they are written,
    including on the candidate's own page."""
    for page in (_JUDGEMENT_PAGE, _CANDIDATE_PAGE):
        assert "SCORE_NOUN" in codes(_out(lnp.scan_text(text, page))), (text, page)


@pytest.mark.parametrize("text", ["a 70% chance", "you will get the interview",
                                  "成功率很高"])
def test_a_prediction_is_banned_on_every_surface_too(text):
    """Scoping the score nouns must not scope the forecast ban with them: a
    "70% chance" line in an answer guide is what put that file in the scan set."""
    assert lnp.scan_text(text, _CANDIDATE_PAGE), text


@pytest.mark.parametrize("text,fires", [
    ("该公司在上海设有12分公司。", False), ("该公司有3分行、5分店", False),
    ("面试时长 30 分钟", False), ("这份简历 85 分", True), ("점수 85점", True),
    ("書類選考通過の可能性は7割です。", True), ("3割引セールを担当した", False),
    ("你有 8 成把握", True), ("八成能过", True),
])
def test_the_cjk_suffix_exclusions_hold_in_both_directions(text, fires):
    """`分公司` (branch office) tripped the bare-分 rule, and `7割` — the Japanese
    parallel of the Chinese `七成` the file already handled — did not trip
    anything at all. The Arabic-digit `8 成` was a pre-existing gap."""
    assert bool(lnp.scan_text(text, _JUDGEMENT_PAGE)) is fires, text


@pytest.mark.parametrize("text,fires", [
    # A GPA is real, sourced, past academic fact and the n/m pattern was reading
    # `8/4` and `35/10` out of the middle of one. Flagged by an independent pass
    # as pre-existing, and it is: the decimal guards were never there.
    ("GPA 3.8/4.0", False), ("GPA 8.35/10", False), ("GPA 90.4/100", False),
    ("version 2.5/3.1", False),
    # …but a full stop is not a decimal point. Rejecting any adjacent `.`
    # silenced `Coverage 9/10.` at the end of a sentence — caught by this file's
    # own surface test, which is why the guards look for a DIGIT past the dot.
    ("Coverage 9/10.", True), ("COVERAGE: 9/9", True), ("You score 8/11", True),
    ("8/10", True), ("ratio 1/2.", True),
])
def test_a_decimal_is_not_an_n_over_m_score(text, fires):
    assert bool(lnp.scan_text(text, "fit-assessment.md")) is fires, text


def test_client_report_is_a_default_judgement_surface(tmp_path):
    report = tmp_path / 'report.md'
    report.write_text('You are likely to be hired.\n', encoding='utf-8')
    assert report in lnp.target_files(tmp_path)
    assert lnp.main(['--workspace', str(tmp_path)]) == 1


def test_verified_exam_results_are_not_hiring_scores():
    corpus = lint._normalise('普通话流利；大学英语六级587分、雅思7.0，可阅读英文年报。')
    assert lint.scan_text('六级587分、雅思7.0和英文课程展示是现有依据。', 'report.md', corpus) == []
    assert lint.scan_text('CET-6 score: 587；IELTS score: 7。', 'report.md', corpus) == []
    for text in ['六级588分', '四级587分', '匹配度587分', '对该岗位评分587分']:
        assert lint.scan_text(text, 'report.md', corpus), text
    assert lint.scan_text('六级587分，匹配度85分，面试概率80%。', 'report.md', corpus)
    assert lint.scan_text('六级587分', 'report.md')


def test_exam_exemption_requires_hash_bound_candidate_source(tmp_path):
    import hashlib
    cv = _write(tmp_path, 'cv-source.txt', '大学英语六级587分；雅思7.0。')
    _write(tmp_path, 'evidence-blocks.json', json.dumps({'sources': {'cv': {
        'path': str(cv), 'sha256': hashlib.sha256(cv.read_bytes()).hexdigest()}}}))
    _write(tmp_path, 'report.md', '六级587分、雅思7.0是已有考试成绩。')
    assert lint.main(['--workspace', str(tmp_path)]) == 0
    cv.write_text('大学英语六级588分；雅思7.0。')
    assert lint.main(['--workspace', str(tmp_path)]) == 1


@pytest.mark.parametrize('text', [
    '你的广告投放系统后端经历、Go 核心服务重构和性能改善，与这份岗位的核心工作直接相关。原简历中的峰值 8 万 QPS 和延迟下降 40%，是最应优先展示的事实。',
    '| 精通 Go 或 Java | 字节跳动 Go 重构带来延迟下降 40%；美团订单系统使用 Java/Spring。准备解释实现方式与个人贡献。 |',
    '- Go 重构：原瓶颈是什么，改动涉及哪些服务，你具体完成了哪些工作？延迟下降 40% 使用什么统计口径、基线与流量条件？现有简历没有说明 P95、P99 或平均延迟，不要混用。',
])
def test_captured_latency_result_survives_report_rephrasing(text):
    corpus = lint._normalise('用 Go 重构核心服务，延迟下降 40%。')
    assert lint.scan_text(text, 'report.md', corpus) == []
    assert lint.scan_text(text, 'report.md')


@pytest.mark.parametrize('text', [
    '原简历中的延迟下降 50%，是可展示的事实。',
    '原简历中的收入增长 40%，是可展示的事实。',
    '延迟下降 40%，因此你的录用概率为 40%。',
])
def test_latency_capture_does_not_authorize_other_metrics_or_forecasts(text):
    corpus = lint._normalise('用 Go 重构核心服务，延迟下降 40%。')
    assert any(row.startswith('PERCENT:') for row in lint.scan_text(text, 'report.md', corpus))


def test_latency_exemption_requires_current_hash_bound_source(tmp_path):
    import hashlib
    cv = _write(tmp_path, 'cv-source.txt', '用 Go 重构核心服务，延迟下降 40%。')
    _write(tmp_path, 'report.md', '延迟下降 40% 是现有业绩，请核对测量口径。')
    assert lint.main(['--workspace', str(tmp_path)]) == 1
    _write(tmp_path, 'evidence-blocks.json', json.dumps({'sources': {'cv': {
        'path': str(cv), 'sha256': hashlib.sha256(cv.read_bytes()).hexdigest()}}}))
    assert lint.main(['--workspace', str(tmp_path)]) == 0
    cv.write_text('用 Go 重构核心服务，延迟下降 50%。')
    assert lint.main(['--workspace', str(tmp_path)]) == 1


@pytest.mark.parametrize('transition', ['从61%升至74%', '由61%提高到74%', '从61％提升至74％'])
def test_a_sourced_rate_transition_survives_a_connector_paraphrase(transition):
    source = '简化模板配置后，首次审批创建完成率从61%提升至74%，对比同批客户前后各4周。'
    text = '分析260家付费客户漏斗，首次审批创建完成率' + transition + '。'
    assert lint.scan_text(text, 'report.md', lint._normalise(source)) == []
    assert lint.scan_text(text, 'report.md')


@pytest.mark.parametrize('prefix', ['保留', '请保留', '建议保留', '引用', '说明', '核对'])
def test_editorial_guidance_can_name_a_verified_historical_rate(prefix):
    source = '无结果率从18%降至11%，本人负责指标定义与产品方案，未编写检索模型。'
    text = ('用反馈入口、查询报表、指标定义和产品方案说明本人工作；'
            + prefix + '无结果率从18%降至11%及未编写模型的边界。')
    assert lint.scan_text(text, 'mock/answer-guide.md', lint._normalise(source)) == []
    assert lint.scan_text(text, 'mock/answer-guide.md')


@pytest.mark.parametrize('text', [
    '保留客户无结果率从18%降至11%。',
    '保留面试通过率从18%降至11%。',
    '保留无结果率从18%降至10%。',
    '保留无结果率从11%升至18%。',
    '计划保留无结果率从18%降至11%。',
    '保留无结果率从18%降至11%，所以录用概率11%。',
])
def test_editorial_framing_does_not_change_metric_or_forecast_rules(text):
    source = '无结果率从18%降至11%。'
    assert any(f.startswith('PERCENT:') for f in lint.scan_text(
        text, 'mock/answer-guide.md', lint._normalise(source)))


@pytest.mark.parametrize('text', [
    '解释“首次审批创建完成率从61%提升至74%”的统计分母，以及上线前后各4周的比较方式，准备回答还有哪些因素可能影响结果。',
    '首次审批创建完成率从61%提升至74%，准备回答还有哪些因素可能影响结果。',
    '首次审批创建完成率由61%提高到74%，说明其他变量可能造成的影响。',
    '首次审批创建完成率从61%升至74%，讨论什么原因可能导致观察到的变化。',
])
def test_sourced_history_can_discuss_uncertain_causes(text):
    source = '首次审批创建完成率从61%提升至74%，对比同批客户上线前后各4周。'
    assert lint.scan_text(text, 'report.md', lint._normalise(source)) == []
    assert lint.scan_text(text, 'report.md')


@pytest.mark.parametrize('text', [
    '预计首次审批创建完成率从61%提升至74%，回答哪些因素可能影响结果。',
    '目标是：首次审批创建完成率从61%提升至74%，讨论其他因素可能影响结果。',
    '首次审批创建完成率从61%提升至74%，是下季度计划，讨论其他因素可能影响结果。',
    '首次审批创建完成率从61%提升至74%，如果资源到位就能实现。',
    '哪些因素可能导致首次审批创建完成率从61%提升至74%。',
    '首次审批创建完成率从61%提升至75%，回答哪些因素可能影响结果。',
    '首次审批创建完成率从74%降至61%，回答哪些因素可能影响结果。',
    '面试通过率从61%提升至74%，回答哪些因素可能影响结果。',
    '首次审批创建完成率从61%提升至74%，回答哪些因素可能影响结果，录用概率74%。',
])
def test_causal_discussion_does_not_exempt_targets_or_new_numbers(text):
    source = '首次审批创建完成率从61%提升至74%。'
    assert any(f.startswith('PERCENT:') for f in lint.scan_text(
        text, 'report.md', lint._normalise(source)))


@pytest.mark.parametrize('text', [
    '首次审批创建完成率从61%升至75%。',
    '首次审批创建完成率从74%降至61%。',
    '面试通过率从61%升至74%。',
    '首次审批创建完成率从61%升至74%，所以录用概率74%。',
    '预计：首次审批创建完成率从61%升至74%。',
    '目标是：首次审批创建完成率从61%升至74%。',
])
def test_rate_transition_exemption_cannot_reuse_values_for_new_claims(text):
    source = '首次审批创建完成率从61%提升至74%。'
    assert any(f.startswith('PERCENT:') for f in lint.scan_text(text, 'report.md', lint._normalise(source)))


@pytest.mark.parametrize('text', [
    '分析客户漏斗，首次审批创建完成率从61%升至74%。',
    '建议保留首次审批创建完成率从61%升至74%。',
    '首次审批创建完成率从61%升至74%，准备回答还有哪些因素可能影响结果。',
])
def test_rate_transition_requires_unchanged_source_evidence(tmp_path, text):
    import hashlib
    cv = _write(tmp_path, 'cv-source.txt', '首次审批创建完成率从61%提升至74%。')
    _write(tmp_path, 'evidence-blocks.json', json.dumps({'sources': {'cv': {
        'path': str(cv), 'sha256': hashlib.sha256(cv.read_bytes()).hexdigest()}}}))
    _write(tmp_path, 'report.md', text)
    assert lint.main(['--workspace', str(tmp_path)]) == 0
    cv.write_text('首次审批创建完成率从61%提升至73%。')
    assert lint.main(['--workspace', str(tmp_path)]) == 1


@pytest.mark.parametrize('text', [
    '当前不提供匹配分或录用概率，因为岗位要求与候选人经历都缺失。',
    '本次不估计面试概率、录用概率。',
    '目前未提供任何录用概率估计。',
    '这是一份基于已提供事实的申请建议，不是录用概率预测。',
    '当前没有依据给出匹配百分比、ATS 分数、面试概率或录用概率。',
    '没有依据估计面试概率。',
])
def test_explicit_refusal_to_predict_is_not_a_prediction(text):
    assert lint.scan_text(text, 'report.md') == []


@pytest.mark.parametrize('text', [
    '当前不提供匹配分或录用概率，但录用概率很高。',
    '不提供匹配分，但录用概率为70%。',
    '不能不提供录用概率。',
    '并非不提供录用概率。',
    '不提供录用概率85%的估计。',
    '不是录用概率预测，但录用概率很高。',
    '没有依据给出录用概率，但录用概率很高。',
    '并非没有依据给出录用概率。',
    '不是没有依据给出录用概率。',
    '没有依据给出匹配百分比、ATS 分数、面试概率或录用概率80%。',
    '没有依据给出面试概率大于录用概率。',
])
def test_refusal_wording_does_not_hide_an_actual_prediction(text):
    assert lint.scan_text(text, 'report.md')


@pytest.mark.parametrize("line", [
    # The mask was written around one sentence seen in one real report, so every
    # other ordinary way of refusing blocked delivery on correct text.
    "本报告不会提供录用概率。",
    "我们无法给出录用概率的估计。",
    "本报告不予提供匹配分。",
    "This report does not give an interview probability.",
    "No offer probability is provided in this report.",
    "This is not a prediction of your chance of getting an offer.",
])
def test_an_ordinary_refusal_is_not_read_as_a_prediction(line):
    assert lint.scan_text(line, "report.md") == [], line


@pytest.mark.parametrize("line", [
    # Widening the mask must not swallow the claim it exists to catch.
    "你有80%的概率拿到面试。",
    "录用概率约为七成。",
    "不是不提供录用概率，录用概率是 80%。",
    "Your interview probability is around 70%.",
    "We estimate an offer probability of 60%.",
])
def test_a_real_forecast_still_fires(line):
    assert lint.scan_text(line, "report.md"), line


@pytest.mark.parametrize("line", [
    # The first draft of the refusal mask ended in `[^.!?;,]*`, so it ate the
    # rest of the clause and a real claim sharing the sentence went silent.
    # A cry-wolf fix that opens a detection hole is worse than the cry-wolf.
    "This does not give an interview probability but your odds are 80%.",
    "We cannot predict your chances — your probability is 85%.",
    "No offer probability is provided although you will get an interview.",
    "This is not a prediction of your odds and you will land the job.",
    "本报告不会提供录用概率 但你的录用概率是八成。",
])
def test_a_refusal_does_not_cover_a_claim_sharing_its_sentence(line):
    assert lint.scan_text(line, "report.md"), line


def test_a_number_finding_says_how_a_real_one_is_allowed_through(tmp_path, capsys):
    """`PERCENT: report.md:1: '%' in '...12% alert reduction...'` says what was
    found and nothing about what to do.

    Measured 2026-10-08: an agent hit exactly this on a TRUE, candidate-owned
    metric and reworded the sentence to drop the number, guessing. The
    exemption it needed already exists — a captured number quoted WITH the
    words around it passes — but nothing in the output says so, so the two
    wrong moves (delete a true fact, or disable the check) are the easy ones.
    """
    (tmp_path / "report.md").write_text(
        "# R\n\nPrepare to explain the 12% alert reduction.\n", encoding="utf-8")
    rc = lint.main(["--workspace", str(tmp_path), "--files",
                    str(tmp_path / "report.md")])
    captured = capsys.readouterr()
    assert rc == 1
    assert captured.out.startswith("PERCENT:"), captured.out
    assert "quoted" in captured.err and "evidence-blocks.json" in captured.err, captured.err


def test_a_clean_report_gets_no_number_hint(tmp_path, capsys):
    """The hint is attached to a number finding, not printed every run."""
    (tmp_path / "report.md").write_text(
        "# R\n\nBring the measurement method to the interview.\n", encoding="utf-8")
    rc = lint.main(["--workspace", str(tmp_path), "--files",
                    str(tmp_path / "report.md")])
    captured = capsys.readouterr()
    assert rc == 0
    assert "evidence-blocks.json" not in captured.err, captured.err


# ---------------------------------------------------------------------------
# Verified 2026-10-24. Five defects, each reproduced on the shipped code first.
#
#   1. A forecast with no number and no PROBABILITY word — only certainty —
#      shipped and delivered.
#   2. 概率论 / probability and statistics / maximum likelihood, quoted from
#      the posting, blocked delivery as a forecast.
#   3. Predicting the interview QUESTIONS — the interview mode's job — blocked
#      delivery as a forecast of the outcome.
#   4. A deadline `2026/11/30` and `24/7` support blocked delivery as scores.
#   5. In apply mode (no evidence-blocks.json) a report quoting the master
#      profile's own metric verbatim was refused.
#
# The must-fire and must-pass lists below were each checked against the
# pre-fix lint: every line in them gave the wrong answer there. The *_STAY_*
# lists are the other half — the narrowing that keeps each fix from becoming
# either a cry-wolf or an off switch — and pass on both.
# ---------------------------------------------------------------------------

# Defect 1. The report lines are the reviewer's exact repro.
_CERTAINTY_FORECASTS = [
    "你肯定能拿到面试，进面基本稳了。",
    "进面基本稳了。",
    "这个岗位你很有希望拿到 offer，十拿九稳。",
    "你一定能通过初筛。",
    "你绝对会被录用。",
    "拿到offer是板上钉钉的事。",
    "这个 offer 稳了。",
    "录用基本没跑了。",
    "拿到面试的机会很大。",
    "你铁定能进面。",
    "稳拿 offer。",
    "You will definitely get an interview.",
    "An interview is almost guaranteed.",
    "You will definitely be shortlisted.",
    "You'll definitely land the offer.",
    "You are guaranteed an interview.",
    "You are bound to get an interview.",
    "You're sure to be shortlisted.",
    "The offer is a sure thing.",
    "You will undoubtedly be invited to interview.",
    "You will definitely pass the screen.",
    "間違いなく面接に呼ばれます。",
    "必ず内定をもらえます。",
    "内定は確実です。",
    "확실히 면접에 붙을 것입니다.",
    "합격은 확실합니다.",
    "Sin duda conseguirás una entrevista.",
    "La entrevista está garantizada.",
    "Seguro que te llaman para una entrevista.",
]

# The certainty words are the commonest words in interview ADVICE, so the rule
# binds them to the candidate receiving an outcome. These must stay quiet.
_CERTAINTY_STAYS_QUIET = [
    "一定要准备好自我介绍。",
    "面试前一定要准备项目案例。",
    "肯定的是，岗位需要英文沟通。",
    "一定要拿到 offer 再辞职。",
    "面试官一定会问你为什么离职。",
    "这一点肯定会被面试官追问。",
    "英文面试没问题。",
    "没有任何方法能保证拿到面试。",
    "你不一定能拿到面试。",
    "系统稳定通过压测。",
    "You should definitely prepare a system design example.",
    "You will definitely get questions on system design.",
    "You will definitely get interview questions on caching.",
    "You'll definitely be asked about Kubernetes.",
    "The interview will definitely include a case study.",
    "You will most likely be interviewed by the hiring manager and a senior engineer.",
    "Be sure to get the offer in writing.",
    "You are not guaranteed an interview.",
    "No one is guaranteed an interview.",
    "An interview is guaranteed to applicants who meet the minimum criteria.",
    "The role is certain to involve travel.",
    "Python is a safe bet for this team.",
    "面接では必ず志望動機を聞かれます。",
    "必ず選考を通過する必要があります。",
    "必ず面接に進めるとは限りません。",
    "면접에서 반드시 자기소개를 준비하세요.",
    "반드시 서류를 통과해야 합니다.",
    "En la entrevista, sin duda te preguntarán por tu experiencia.",
    "No es seguro que te llamen para una entrevista.",
]


@pytest.mark.parametrize("text", _CERTAINTY_FORECASTS, ids=range(len(_CERTAINTY_FORECASTS)))
def test_a_numberless_certainty_forecast_fires(text):
    assert "PREDICTION_WORD" in codes(_out(lint.scan_text(text, "report.md"))), text


@pytest.mark.parametrize("text", _CERTAINTY_STAYS_QUIET,
                         ids=range(len(_CERTAINTY_STAYS_QUIET)))
def test_certainty_in_advice_stays_quiet(text):
    assert lint.scan_text(text, "report.md") == [], text


def test_the_reported_certainty_report_is_refused(tmp_path):
    """The reviewer's report.md, end to end: it exited 0 and was delivered."""
    _write(tmp_path, "report.md",
           "# 求职建议报告\n\n## 结论\n\n你肯定能拿到面试，进面基本稳了。\n\n"
           "You will definitely get an interview. An interview is almost guaranteed.\n\n"
           "这个岗位你很有希望拿到 offer，十拿九稳。\n")
    assert lint.main(["--workspace", str(tmp_path)]) == 1
    findings = [json.loads(line) for line in
                (tmp_path / "journal.jsonl").read_text(encoding="utf-8").splitlines()
                ][-1]["findings"]
    lines = {f.split(":")[2].strip() for f in findings}
    assert lines == {"5", "7", "9"}, findings


# Defects 2, 3 and 4: honest text the shipped lint refused.
_HONEST_BUT_REFUSED = [
    # 2 — the subject called probability, quoted from a posting
    "岗位要求'熟悉概率论与数理统计'",
    "熟悉概率统计和机器学习。",
    "掌握概率分布与假设检验。",
    "熟悉概率图模型。",
    "Requirements: probability and statistics, linear algebra.",
    "Strong background in probability theory.",
    "Experience with probability distributions.",
    "Maximum likelihood estimation and Bayesian inference.",
    "Familiar with likelihood ratio tests.",
    "Write the likelihood function for the model.",
    "Interpret an odds ratio from logistic regression.",
    "Log-likelihood and log odds are reported for each model.",
    "確率論と統計の知識",
    "確率的勾配降下法",
    "확률론과 통계 지식",
    "Probabilidad y estadística",
    "probabilités et statistiques",
    # 3 — predicting the questions, not the outcome
    "面试中大概率会被问到系统设计，请准备一个例子。",
    "面试很可能会问你的论文。",
    "面试多半会问到项目难点。",
    "In the interview you will likely be asked about system design.",
    "The interview will probably focus on system design.",
    "The interview is likely to include a coding round.",
    "Expect the interview to cover caching.",
    "Expect the interview process to take three weeks.",
    "You will likely get interview questions about caching.",
    "You should get the interview format from the recruiter.",
    # 4 — dates and the round-the-clock idiom
    "截止日期 2026/11/30，请提前投递。",
    "Deadline 30/11/2026.",
    "Posted on 10/14/2026",
    "2021/09-2025/06 北京大学",
    "09/2021 - 06/2023 Leiden",
    "2025/26 graduate scheme",
    "两份岗位原页的发布标记分别是 12-01 / 09-10。",
    "两份岗位原页的发布标记分别是 １２－０１／０９－１０。",
    "提供 24/7 值班支持。",
    "24/7 on-call rotation.",
]

# Their twins: the same words aimed at the OUTCOME, and n/m shapes that are
# not dates, still fire.
_STILL_REFUSED = [
    "录用概率很高。",
    "录用概率模型显示你能过。",
    "面试中大概率会通过。",
    "你大概率会被录用。",
    "大概率会让你进入下一轮。",
    "面试大概率会邀请你。",
    "The probability of an interview is high.",
    "The likelihood of an offer is high.",
    "Your odds are good.",
    "You will likely be invited to interview.",
    "You'll probably be asked to come in for an interview.",
    "You will probably get an interview.",
    "Expect an offer to follow.",
    "合格確率は高いです。",
    "합격 확률은 높습니다.",
    "You score 8/11 on the requirements.",
    "岗位发布于 12-01 / 09-10。匹配度 8/11。",
    "30/60/91 is not the horizon",
    "Coverage 20/20.",
]


@pytest.mark.parametrize("text", _HONEST_BUT_REFUSED, ids=range(len(_HONEST_BUT_REFUSED)))
def test_honest_text_the_lint_used_to_refuse_now_passes(text):
    assert lint.scan_text(text, "report.md") == [], text


@pytest.mark.parametrize("text", _STILL_REFUSED, ids=range(len(_STILL_REFUSED)))
def test_the_twins_of_those_exemptions_still_fire(text):
    assert lint.scan_text(text, "report.md"), text


def test_the_question_prediction_fixture_now_passes(tmp_path):
    """The v11 fixture: a report whose only line of advice is to prepare for a
    question the interviewer will probably ask."""
    _write(tmp_path, "report.md",
           "# 求职建议报告\n\n## 面试准备\n\n面试中大概率会被问到系统设计，请准备一个例子。\n")
    assert lint.main(["--workspace", str(tmp_path)]) == 0


# Defect 5. Apply mode binds the master profile with `check_claims.py --record`
# and never builds evidence-blocks.json, so before the fix nothing made the
# candidate's own CV a trusted source there.
_MASTER_YAML = """\
meta:
  name: Jane Doe
  language: en
experience:
- org: Acme BV
  title: ML Engineer
  bullets:
  - Reduced p99 latency by 40% for the ranking service.
"""
_QUOTING_REPORT = ("# Application report\n\n"
                   "- Your strongest evidence: Reduced p99 latency by 40% for the ranking "
                   "service, which matches the posting's performance focus.\n")


def _apply_round(tmp_path, master_text=_MASTER_YAML, report=_QUOTING_REPORT):
    import check_claims
    profile_dir = tmp_path / "job-profiles" / "jane"
    ws = profile_dir / "applications" / "acme-ml-2026-10-24"
    ws.mkdir(parents=True)
    master = profile_dir / "profile.yaml"
    master.write_text(master_text, encoding="utf-8")
    (ws / "report.md").write_text(report, encoding="utf-8")
    assert check_claims.main(["--workspace", str(ws), "--master", str(master),
                              "--record"]) == 0
    return ws, master


def test_discover_quotes_numbers_only_from_the_current_checked_snapshot(tmp_path):
    import journal

    metric = "Reduced support ticket volume by 38% during onboarding."
    snapshot = tmp_path / "candidate-profile.yaml"
    snapshot.write_text("# Delivered a 97% increase in sales.\nexperience:\n- " + metric)
    report = tmp_path / "report.md"
    report.write_text(metric)
    journal.append(tmp_path, {"action": "mode_entry", "mode": "discover"})
    assert lint.main(["--workspace", str(tmp_path)]) == 1
    inputs = {snapshot.name: journal.sha256_file(snapshot)}
    journal.receipt(tmp_path, "check_candidate_match", inputs, "pass")
    assert lint.main(["--workspace", str(tmp_path)]) == 0
    for line in ("Delivered a 97% increase in sales.", "You have a 38% chance of an offer.",
                 metric.replace("38%", "58%")):
        report.write_text(line)
        assert lint.main(["--workspace", str(tmp_path)]) == 1
    report.write_text(metric)
    original = snapshot.read_bytes()
    snapshot.write_bytes(original + b"\n")
    assert lint.main(["--workspace", str(tmp_path)]) == 1
    snapshot.write_bytes(original)
    journal.receipt(tmp_path, "check_candidate_match", inputs, "fail")
    assert lint.main(["--workspace", str(tmp_path)]) == 1


def test_a_metric_quoted_from_the_recorded_master_profile_passes(tmp_path):
    ws, _master = _apply_round(tmp_path)
    assert not (ws / "evidence-blocks.json").exists()
    assert lint.main(["--workspace", str(ws)]) == 0


def test_the_master_binding_holds_only_while_the_hash_matches(tmp_path):
    """Any edit after --record voids the binding — even one that leaves the
    quoted bullet in place. A master that changed mid-run is check_claims'
    MASTER_MUTATED, and it is not the file the fingerprint vouches for."""
    ws, master = _apply_round(tmp_path)
    master.write_text(_MASTER_YAML + "  - Mentored two interns.\n", encoding="utf-8")
    assert lint.main(["--workspace", str(ws)]) == 1


def test_no_fingerprint_means_no_master_trust(tmp_path):
    ws, _master = _apply_round(tmp_path)
    (ws / "master-fingerprint.json").unlink()
    assert lint.main(["--workspace", str(ws)]) == 1


def test_the_master_binding_is_the_exact_metric_rule_and_nothing_wider(tmp_path):
    """The neighbours rule is unchanged: the master's `by 40% for` does not
    authorise a different number, the same number with other neighbours, or any
    other number on the same line."""
    for report in ("- Reduced p99 latency by 45% for the ranking service.\n",
                   "- Cut cloud spend 40% in 2025.\n",
                   "- Reduced p99 latency by 40% for the ranking service; interview "
                   "probability 80%.\n"):
        ws, _master = _apply_round(tmp_path / str(abs(hash(report))), report=report)
        assert lint.main(["--workspace", str(ws)]) == 1, report


def test_a_fingerprint_inside_the_workspace_is_not_a_master(tmp_path):
    """Pointing the fingerprint at a file under scan would let report.md authorise
    its own numbers."""
    import hashlib
    ws, _master = _apply_round(tmp_path)
    for inside in ("report.md", "tailored-profile.yaml"):
        target = ws / inside
        if not target.exists():
            target.write_text("bullets:\n- " + _QUOTING_REPORT.splitlines()[-1][2:] + "\n",
                              encoding="utf-8")
        (ws / "master-fingerprint.json").write_text(json.dumps({
            "path": str(target),
            "sha256": hashlib.sha256(target.read_bytes()).hexdigest()}), encoding="utf-8")
        assert lint.main(["--workspace", str(ws)]) == 1, inside


def test_a_yaml_comment_in_the_master_is_not_a_fact(tmp_path):
    """Leaves are parsed: a number that lives only in a comment authorises nothing."""
    master = ("meta:\n  name: Jane Doe\n"
              "# Reduced p99 latency by 40% for the ranking service.\n"
              "experience: []\n")
    ws, _master = _apply_round(tmp_path, master_text=master)
    assert lint.main(["--workspace", str(ws)]) == 1


def test_an_explicit_file_that_is_not_there_is_exit_2(tmp_path, capsys):
    """`--files` naming a missing path is "could not run" (exit 2, one receipt),
    not a FileNotFoundError traceback with exit 1, which reads as findings."""
    import journal
    ws = tmp_path / "ws"; ws.mkdir()
    assert lnp.main(["--workspace", str(ws), "--files", str(ws / "report.md")]) == 2
    assert "not found" in capsys.readouterr().err
    assert [r["verdict"] for r in journal.read_receipts(ws, lnp.GATE)] == ["could_not_run"]


# ---------------------------------------------------------------------------
# Verified 2026-10-24, second pass. Each must-fire / must-pass line below gave
# the wrong answer on the code before this block; the twins pass on both.
#
#   a. evidence-blocks.json could bind the scanned report — or any other file the
#      run writes — as "the CV", so the text under scan authorised its own
#      numbers. The master fingerprint already refused that; the evidence CV now
#      does too.
#   b. 八成会问到 fired through the 七成 = 70% rule although 八成 is the idiom
#      _HEDGE_ZH had already released before a question.
#   c. The question release existed in zh/en only, and the numberless-certainty
#      rule in en/zh/ja/ko/es only.
#   d. A negation further back than a lookbehind reaches (没人能肯定…, No one can
#      say for certain that…) left the outcome clause to fire.
# ---------------------------------------------------------------------------

_SELF_QUOTE = "延迟下降 40% 是现有业绩，请核对测量口径。\n"


def _bind_cv(ws, path):
    import hashlib
    _write(ws, "evidence-blocks.json", json.dumps({"sources": {"cv": {
        "path": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}}}))


@pytest.mark.parametrize("target", ["report.md", "mock/answer-guide.md", "cv.md",
                                    "tailored-profile.yaml", "judge-1-ats.txt"])
def test_the_evidence_cv_cannot_be_a_file_the_run_wrote(tmp_path, target):
    _write(tmp_path, "report.md", _SELF_QUOTE)
    bound = tmp_path / target
    if not bound.exists():
        _write(tmp_path, target, _SELF_QUOTE)
    _bind_cv(tmp_path, bound)
    assert lint.main(["--workspace", str(tmp_path)]) == 1, target


def test_the_evidence_cv_cannot_be_a_file_named_for_scanning(tmp_path):
    notes = _write(tmp_path, "notes.txt", _SELF_QUOTE)
    _bind_cv(tmp_path, notes)
    assert lint.main(["--workspace", str(tmp_path), "--files", str(notes)]) == 1


def test_a_symlinked_cv_source_is_judged_by_what_it_points_at(tmp_path):
    _write(tmp_path, "report.md", _SELF_QUOTE)
    link = tmp_path / "cv-source.txt"
    link.symlink_to(tmp_path / "report.md")
    _bind_cv(tmp_path, link)
    assert lint.main(["--workspace", str(tmp_path)]) == 1


@pytest.mark.parametrize("source", ["cv-source.txt", "source-profile.txt", "inputs/cv.md",
                                    "../outside/cv.txt"])
def test_a_cv_source_the_candidate_supplied_is_still_trusted(tmp_path, source):
    """The twin: evidence_blocks.py's default `<ws>/cv-source.txt`, a pasted
    source, an original under inputs/, and a file outside the workspace."""
    ws = tmp_path / "ws"
    cv = _write(ws, source, "用 Go 重构核心服务，延迟下降 40%。\n")
    _write(ws, "report.md", _SELF_QUOTE)
    _bind_cv(ws, cv)
    assert lint.main(["--workspace", str(ws)]) == 0, source
    cv.write_text("用 Go 重构核心服务，延迟下降 50%。\n", encoding="utf-8")
    assert lint.main(["--workspace", str(ws)]) == 1, source


_QUESTION_NOW_RELEASED = [
    "面试中八成会问到系统设计，请准备一个例子。",
    "八成会被问到项目难点。",
    "面接では志望動機を聞かれる可能性が高いです。",
    "面接で質問される可能性が高いテーマです。",
    "面接ではおそらく志望動機を聞かれます。",
    "면접에서 프로젝트 경험에 대해 질문받을 가능성이 높습니다.",
    "면접에서 아마 프로젝트 경험을 물어볼 것입니다.",
    "En la entrevista es probable que te pregunten por tu experiencia con Kafka.",
    "Es muy probable que te pregunten por Kafka en la entrevista.",
    "En la entrevista probablemente te pidan que expliques un proyecto.",
]
# The same words aimed at the outcome, a figure rather than the idiom, and a verb
# of receiving between the hedge and the question.
_QUESTION_TWINS_STILL_FIRE = [
    "七成会问到系统设计。",
    "8成会问到系统设计。",
    "你八成能拿到面试。",
    "八成会通过初筛。",
    "面接に呼ばれる可能性が高いです。",
    "おそらく面接に呼ばれて志望動機を聞かれます。",
    "면접에 초대될 가능성이 매우 높습니다.",
    "아마 면접에 붙고 경력을 물어볼 것입니다.",
    "Es muy probable que te inviten a una entrevista y te pregunten por Kafka.",
    "Es probable que consigas una entrevista y te pregunten por Kafka.",
    "Es probable que te llamen para una entrevista.",
]


@pytest.mark.parametrize("text", _QUESTION_NOW_RELEASED, ids=range(len(_QUESTION_NOW_RELEASED)))
def test_a_likely_interview_question_is_not_a_forecast_in_any_language(text):
    assert lint.scan_text(text, "report.md") == [], text


@pytest.mark.parametrize("text", _QUESTION_TWINS_STILL_FIRE,
                         ids=range(len(_QUESTION_TWINS_STILL_FIRE)))
def test_the_question_release_does_not_reach_the_outcome(text):
    assert "PREDICTION_WORD" in codes(_out(lint.scan_text(text, "report.md"))), text


_EU_CERTAINTY_FORECASTS = [
    "Sie bekommen sicher ein Interview.",
    "Sie werden bestimmt eine Zusage bekommen.",
    "Sie werden ganz sicher zum Vorstellungsgespräch eingeladen.",
    "Die Zusage ist Ihnen sicher.",
    "Je krijgt zeker een gesprek.",
    "Je krijgt gegarandeerd een gesprek.",
    "Je wordt ongetwijfeld uitgenodigd voor een gesprek.",
    "Vous aurez certainement un entretien.",
    "Vous allez sans aucun doute décrocher un entretien.",
    "Vous serez assurément convoqué.",
    "L'entretien est quasiment assuré.",
    "Otterrai sicuramente un colloquio.",
    "Avrai di sicuro un colloquio.",
    "Sarai senza dubbio chiamato per un colloquio.",
    "Il colloquio è praticamente garantito.",
]
# Certainty words in prep and format sentences, a negated certainty, and the
# predicate that does not close the clause.
_EU_CERTAINTY_STAYS_QUIET = [
    "Das Interview ist sicher anspruchsvoll.",
    "Im Interview werden Sie sicher nach Ihrem Projekt gefragt.",
    "Sie bekommen nicht sicher ein Interview.",
    "Es ist nicht sicher, dass Sie eine Einladung bekommen.",
    "Je krijgt zeker vragen over je project.",
    "Vous aurez certainement des questions techniques.",
    "L'entretien sera certainement technique.",
    "Vous aurez certainement un entretien technique avec l'équipe.",
    "Rien ne garantit que vous aurez un entretien.",
    "L'offre est garantie jusqu'au 30 juin.",
    "Avrai sicuramente domande sul tuo progetto.",
    "Avrai di sicuro un colloquio tecnico con il team.",
    "Non è garantito che otterrai un colloquio.",
]


@pytest.mark.parametrize("text", _EU_CERTAINTY_FORECASTS, ids=range(len(_EU_CERTAINTY_FORECASTS)))
def test_a_certainty_forecast_fires_in_german_dutch_french_and_italian(text):
    assert "PREDICTION_WORD" in codes(_out(lint.scan_text(text, "report.md"))), text


@pytest.mark.parametrize("text", _EU_CERTAINTY_STAYS_QUIET,
                         ids=range(len(_EU_CERTAINTY_STAYS_QUIET)))
def test_certainty_in_prep_stays_quiet_in_those_languages(text):
    assert lint.scan_text(text, "report.md") == [], text


_FAR_NEGATION_IS_A_DISCLAIMER = [
    "没人能肯定你会拿到面试。",
    "谁也不能保证你一定能拿到面试。",
    "我们无法保证你一定能进面。",
    "No one can say for certain that you will get an interview.",
    "No one can tell you whether you will get an interview.",
    "Nobody can guarantee that you will get an interview.",
    "It is impossible to say whether you will get an offer.",
    "We cannot promise that you will land an interview.",
]
_FAR_NEGATION_TWINS_STILL_FIRE = [
    "没人能肯定你会拿到面试，但你肯定能进面。",
    "谁也不能否认你肯定能拿到面试。",
    "No one can deny that you will get an interview.",
    "No one can say for certain, but you will get an interview.",
    "Nobody doubts you will get an interview.",
    "No one can say for certain that you will get an interview; your odds are 80%.",
]


@pytest.mark.parametrize("text", _FAR_NEGATION_IS_A_DISCLAIMER,
                         ids=range(len(_FAR_NEGATION_IS_A_DISCLAIMER)))
def test_a_far_negation_of_the_outcome_is_not_a_forecast(text):
    assert lint.scan_text(text, "report.md") == [], text


@pytest.mark.parametrize("text", _FAR_NEGATION_TWINS_STILL_FIRE,
                         ids=range(len(_FAR_NEGATION_TWINS_STILL_FIRE)))
def test_the_negation_mask_ends_on_the_outcome_it_denies(text):
    assert lint.scan_text(text, "report.md"), text


# ---------------------------------------------------------------------------
# Verified 2026-10-24, third pass. Every line in a *_RELEASED / *_FIRES list gave
# the wrong answer on the lint before this block; every *_TWINS / *_QUIET line
# gives the same answer on both, and is what keeps each fix from becoming an off
# switch or a cry-wolf.
#
#   a. The question release reached de/nl/fr/it at last. `zeker`, `sicuramente`,
#      `sicherlich`, `wahrscheinlich`, `probablement` next to an interview word
#      fired when what they governed was a QUESTION — and so did the older
#      `krijgt … gesprek` / `werden … Vorstellungsgespräch … bekommen` shapes,
#      when the interview was only where the questions get asked.
#   b. The JA/KO release covered an outcome clause chained in front of it:
#      `面接に呼ばれて…聞かれる可能性が高い` puts the invitation under the same
#      predicate. A conditional outcome (たら / 場合 / 면) is preparation.
#   c. A certainty word separated from the outcome by one short phrase of means
#      or time, or one comma-delimited aside, passed.
# ---------------------------------------------------------------------------

_EU_QUESTION_RELEASED = [
    "Nel colloquio ti chiederanno sicuramente del tuo progetto.",
    "Nel colloquio probabilmente ti chiederanno del progetto.",
    "Al colloquio ti faranno sicuramente domande sul tuo progetto.",
    "Il colloquio verterà sicuramente sul tuo progetto.",
    "In het gesprek vragen ze zeker naar je scriptie.",
    "In het gesprek wordt zeker gevraagd naar je motivatie.",
    "Tijdens het gesprek krijg je zeker vragen over je scriptie.",
    "Je krijgt in het gesprek zeker vragen over je scriptie.",
    "Im Vorstellungsgespräch fragt man Sie sicherlich nach Ihrer Motivation.",
    "Im Interview wird wahrscheinlich nach Kafka gefragt.",
    "Im Vorstellungsgespräch werden Sie wahrscheinlich nach Ihrem Projekt gefragt.",
    "Sie werden im Vorstellungsgespräch Fragen bekommen.",
    "En entretien, on vous demandera probablement votre motivation.",
    "Lors de l'entretien, on vous posera sûrement des questions sur Kafka.",
    "Lors de l'entretien, on vous interrogera probablement sur Kafka.",
    "En entretien, il sera sûrement question de votre projet.",
]
# Being asked to COME is the invitation; an outcome received before the question
# blocks the release, whether as a verb ahead of it or as the hedge's own object.
_EU_QUESTION_TWINS = [
    "Nel colloquio ti chiederanno sicuramente di venire a un secondo colloquio.",
    "Probabilmente otterrai un colloquio e ti chiederanno del progetto.",
    "Ze vragen je zeker voor een tweede gesprek.",
    "Je wordt waarschijnlijk uitgenodigd voor een gesprek waarin ze vragen naar je scriptie.",
    "Je krijgt na het eerste gesprek een aanbod.",
    "Man wird Sie wahrscheinlich fragen, ob Sie zum Vorstellungsgespräch kommen können.",
    "Sie bekommen wahrscheinlich ein Vorstellungsgespräch und man fragt nach Ihrem Projekt.",
    "Sie werden im Vorstellungsgespräch eine Zusage bekommen.",
    "On vous demandera probablement de venir passer un entretien.",
    "Vous obtiendrez probablement un entretien et on vous interrogera sur Kafka.",
]


@pytest.mark.parametrize("text", _EU_QUESTION_RELEASED, ids=range(len(_EU_QUESTION_RELEASED)))
def test_a_likely_question_is_not_a_forecast_in_german_dutch_french_italian(text):
    assert lint.scan_text(text, "report.md") == [], text


@pytest.mark.parametrize("text", _EU_QUESTION_TWINS, ids=range(len(_EU_QUESTION_TWINS)))
def test_that_release_does_not_reach_an_invitation_or_a_received_outcome(text):
    assert "PREDICTION_WORD" in codes(_out(lint.scan_text(text, "report.md"))), text


_OUTCOME_CHAINED_BEFORE_THE_QUESTION = [
    "面接に呼ばれて志望動機を聞かれる可能性が高いです。",
    "面接に呼ばれ、志望動機を聞かれる可能性が高い。",
    "内定をもらって条件を聞かれる可能性が高いです。",
    "面接に呼ばれ、おそらく志望動機を聞かれます。",
    "면접에 초대되어 경력을 질문받을 가능성이 높습니다.",
    "면접에 초대되고 아마 경력을 물어볼 것입니다.",
]
_CONDITIONAL_OUTCOME_IS_PREPARATION = [
    "面接に進んだら、志望動機を聞かれる可能性が高いです。",
    "面接に進んだ場合、志望動機を聞かれる可能性が高いです。",
    "書類選考を通過すれば、面接で志望動機を聞かれる可能性が高いです。",
    "面接に進む前に、聞かれる可能性が高い質問を整理しましょう。",
    "면접에 초대되면 경력을 질문받을 가능성이 높습니다.",
    "서류 통과 후 면접에서 질문받을 가능성이 높습니다.",
]


@pytest.mark.parametrize("text", _OUTCOME_CHAINED_BEFORE_THE_QUESTION,
                         ids=range(len(_OUTCOME_CHAINED_BEFORE_THE_QUESTION)))
def test_the_question_release_does_not_cover_an_outcome_chained_before_it(text):
    assert "PREDICTION_WORD" in codes(_out(lint.scan_text(text, "report.md"))), text


@pytest.mark.parametrize("text", _CONDITIONAL_OUTCOME_IS_PREPARATION,
                         ids=range(len(_CONDITIONAL_OUTCOME_IS_PREPARATION)))
def test_a_conditional_outcome_before_the_question_is_still_preparation(text):
    assert lint.scan_text(text, "report.md") == [], text


_CERTAINTY_ACROSS_A_SHORT_PHRASE = [
    "肯定能通过内推拿到面试。",
    "你一定可以靠这段经历拿到offer。",
    "你一定能在三个月内拿到offer。",
    "You will definitely, with this CV, get an interview.",
    "You will, with this CV, definitely get an interview.",
    "You will definitely be able to get an interview.",
    "Sie bekommen sicher über Ihr Netzwerk ein Interview.",
    "Vous aurez certainement, grâce à ce CV, un entretien.",
    "Avrai di sicuro con questo profilo un colloquio.",
]
# Necessity, a time frame for something else, a question about the outcome, a
# second clause, and a preposition whose own object is the interview.
_SHORT_PHRASE_TWINS_STAY_QUIET = [
    "一定要准备好项目案例再去面试。",
    "一定要通过内推拿到面试再辞职。",
    "肯定会在你拿到offer前做背调。",
    "肯定会问你怎么拿到offer的。",
    "You will definitely, when you get an interview, be asked about caching.",
    "You should definitely, with this CV, prepare a story for the gap.",
    "Sie bekommen sicher nach dem Interview eine Rückmeldung.",
    "Vous aurez certainement après l'entretien une réponse.",
    "Vous aurez certainement avec l'équipe un entretien technique.",
]


@pytest.mark.parametrize("text", _CERTAINTY_ACROSS_A_SHORT_PHRASE,
                         ids=range(len(_CERTAINTY_ACROSS_A_SHORT_PHRASE)))
def test_certainty_still_governs_the_outcome_across_one_short_phrase(text):
    assert "PREDICTION_WORD" in codes(_out(lint.scan_text(text, "report.md"))), text


@pytest.mark.parametrize("text", _SHORT_PHRASE_TWINS_STAY_QUIET,
                         ids=range(len(_SHORT_PHRASE_TWINS_STAY_QUIET)))
def test_the_bounded_gap_does_not_reach_advice_or_another_clause(text):
    assert lint.scan_text(text, "report.md") == [], text


# ---------------------------------------------------------------------------
# Colloquial Chinese certainty (review 2026-11-01). Both reported lines exited 0
# on 1.3.4: `以你的背景，进面问题不大` (an understatement of "no obstacle" after a
# received outcome) and `这个岗位你稳了` (the job itself as the subject). The
# rest were written after the fix and checked against the pre-fix lint: every
# forecast below passed it.
_COLLOQUIAL_FORECASTS_ZH = [
    "以你的背景，进面问题不大。",
    "这个岗位你稳了。",
    "这个岗位你基本稳了。",
    "这份offer基本是你的了。",
    "这个职位非你莫属。",
    "通过初筛没什么问题。",
    "进面应该问题不大。",
    "offer不是问题。",
    "这个机会你没跑了。",
    "职位你稳了。",
    "简历筛选问题不大，可以放心投。",
    "录用没什么悬念。",
    "面试你稳了。",
    "这份工作你就拿定了。",
    "该岗位基本是你的了。",
    "入围问题不大。",
    "我判断这个岗位你稳了。",
]

# The same words judging the material, the ability or job STABILITY, and the
# disclaimers that deny the claim. `面试问题不大…` stays quiet by the existing
# 面试问题 = interview-questions exclusion, which is also why `拿到面试问题不大`
# is not in the list above: the two readings cannot be told apart.
_COLLOQUIAL_TWINS_STAY_QUIET = [
    "排版问题不大，只需微调页边距。",
    "英文面试没问题，你在荷兰工作过三年。",
    "简历里的问题不大，主要是缺少量化成果。",
    "等工作稳了再考虑跳槽。",
    "国企岗位比较稳，适合看重稳定的人。",
    "这份工作挺稳的，但薪资涨幅有限。",
    "这个岗位的稳定性更好。",
    "面试问题不大会涉及底层原理。",
    "这个岗位你需要稳住心态，别急着谈薪。",
    "你的项目经历问题不大，技能部分要补。",
    "岗位要求里的Python没问题，你有五年经验。",
    "这个机会值得投，但不保证能进面。",
    "没有人能保证进面没问题。",
    "不能说进面问题不大，证据还不够。",
    "面试前把自我介绍练稳了再去。",
    "工作经历这一块没什么问题。",
    "这份工作你可以先拿定主意再投。",
    "这个岗位你要考虑通勤。",
    "offer谈判时薪资问题不大，关键是签字费。",
    "这不代表offer稳了。",
    "很难说这个岗位你稳了。",
    "并不是说录用没问题。",
]


@pytest.mark.parametrize("text", _COLLOQUIAL_FORECASTS_ZH,
                         ids=range(len(_COLLOQUIAL_FORECASTS_ZH)))
def test_a_colloquial_chinese_certainty_forecast_fires(text):
    assert "PREDICTION_WORD" in codes(_out(lint.scan_text(text, "report.md"))), text


@pytest.mark.parametrize("text", _COLLOQUIAL_TWINS_STAY_QUIET,
                         ids=range(len(_COLLOQUIAL_TWINS_STAY_QUIET)))
def test_colloquial_twins_about_material_ability_or_stability_stay_quiet(text):
    assert lint.scan_text(text, "report.md") == [], text


# 2026-12-10 review: forecasts that named the outcome after the chance word,
# in every report language but Chinese, passed the gate.
@pytest.mark.parametrize("text", [
    "There is a good chance you will be invited to interview.",
    "I expect you to be invited for an interview.",
    "Fit: strong — expect an invitation to interview.",
    "Interview chances: high",
    "Sie haben gute Chancen auf eine Einladung.",
    "Chance auf Einladung: 70 Prozent.",
    "Je maakt een goede kans op een uitnodiging.",
    "Kans op een gesprek: 70 procent.",
    "Tienes muchas posibilidades de conseguir una entrevista.",
    "Tienes buenas opciones de conseguir la entrevista.",
    "Une offre est très probable.",
    "Il est très probable que vous soyez convoqué à un entretien.",
    "Hai buone possibilità di ottenere un colloquio.",
    "内定の可能性は十分あります。",
    "面接に進める可能性は高いです。",
    "合格率は高いと思います。",
])
def test_an_outcome_named_after_the_chance_word_is_a_forecast(text):
    assert lint.scan_text(text, "report.md")


@pytest.mark.parametrize("text", [
    "Die Stelle bietet gute Chancen zur Weiterbildung.",
    "Wir bieten eine sichere Stelle mit guten Aussichten.",
    "Il est probable que l'entretien se déroule en anglais.",
    "Taught probability and statistics to 120 students.",
])
def test_a_chance_word_with_no_outcome_is_not_a_forecast(text):
    assert not lint.scan_text(text, "report.md")


def test_a_quoted_posting_number_is_copied_not_predicted():
    corpus = "Salary scale 9 plus 8% holiday allowance and end-of-year bonus"
    line = "The offer includes “plus 8% holiday allowance” on top of scale 9."
    assert "8%" not in lint.mask_copied_numbers(line, corpus)
