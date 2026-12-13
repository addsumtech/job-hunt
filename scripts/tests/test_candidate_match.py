"""Evidence-backed default recommendations in discover mode."""
import copy
import json

import pytest
import yaml

import candidate_match as matching
import check_candidate_match as gate
import discover_fixtures as fx
import lint_no_prediction as prediction
import snapshot_profile as snapshot


def load_match(workspace):
    return yaml.safe_load((workspace / gate.MATCH_FILE).read_text(encoding="utf-8"))


def save_match(workspace, document):
    (workspace / gate.MATCH_FILE).write_text(
        yaml.safe_dump(document, allow_unicode=True, sort_keys=False), encoding="utf-8")


def run(workspace, capsys, *extra):
    code = gate.main(["--workspace", str(workspace), *extra])
    return code, capsys.readouterr()


def test_valid_detail_recommendation_and_card_lead_are_quiet(tmp_path, capsys):
    workspace = fx.build_workspace(tmp_path / "job-quote")
    code, captured = run(workspace, capsys)
    assert code == 0
    assert captured.out == ""

    code, captured = run(workspace, capsys, "--render", "--lang", "zh")
    assert code == 0
    assert fx.ZH_DETAIL_MATCH_SUMMARY in captured.out
    assert fx.ZH_CARD_MATCH_SUMMARY in captured.out


@pytest.mark.parametrize("lang", ("en", "ja", "ko", "es"))
def test_native_match_summaries_are_localized_and_lint_clean(tmp_path, capsys, lang):
    workspace = fx.build_english_workspace(tmp_path)
    code, captured = run(workspace, capsys, "--render", "--lang", lang)
    assert code == 0
    lines = captured.out.strip()
    assert lines
    assert prediction.scan_text(lines, "shortlist.md") == []


def test_a_summary_in_the_wrong_report_language_is_refused(tmp_path, capsys):
    workspace = fx.build_english_workspace(tmp_path)
    document = load_match(workspace)
    english = matching.render_summary(document["rows"][0], "en")
    chinese = matching.render_summary(document["rows"][0], "zh")
    markdown = (workspace / "shortlist.md").read_text(encoding="utf-8")
    (workspace / "shortlist.md").write_text(markdown.replace(english, chinese), encoding="utf-8")
    code, captured = run(workspace, capsys)
    assert code == 1
    assert "MD_MATCH_SUMMARY_WRONG_LANGUAGE" in captured.out


@pytest.mark.parametrize("orphaned_match", (False, True))
def test_empty_shortlist_needs_no_match_language_stamp_but_rejects_orphaned_matches(
        tmp_path, capsys, orphaned_match):
    workspace = fx.build_workspace(tmp_path)
    shortlist = fx.load_shortlist(workspace)
    shortlist["rows"] = []
    fx.save_shortlist(workspace, shortlist)
    if not orphaned_match:
        document = load_match(workspace)
        document["rows"] = []
        save_match(workspace, document)
    (workspace / "shortlist.md").write_text(
        "## §0 来源\n未取得岗位。\n## §1 检索方向\n先整理工业视觉检索词。\n",
        encoding="utf-8")
    code, captured = run(workspace, capsys)
    if orphaned_match:
        assert code == 1
        assert "MATCH_ROW_ORPHANED" in captured.out
    else:
        assert code == 0, captured.out


def test_nonempty_shortlist_still_requires_a_native_match_language_stamp(tmp_path, capsys):
    workspace = fx.build_workspace(tmp_path)
    path = workspace / "shortlist.md"
    text = path.read_text(encoding="utf-8")
    stamp = gate.locales.GATE_TEXT["zh"]["detail_provisional"]
    assert stamp in text
    path.write_text(text.replace(stamp, ""), encoding="utf-8")
    code, captured = run(workspace, capsys)
    assert code == 1
    assert "MD_MATCH_LANGUAGE_UNCLEAR" in captured.out


def test_card_cannot_be_promoted_to_a_default_recommendation(tmp_path, capsys):
    workspace = fx.build_workspace(tmp_path / "cv-pointer")
    document = load_match(workspace)
    document["rows"][1]["recommendation"] = "recommend"
    save_match(workspace, document)
    code, captured = run(workspace, capsys)
    assert code == 1
    assert "CARD_CANNOT_RECOMMEND" in captured.out
    assert "RECOMMENDATION_NOT_READY" in captured.out


def test_core_gap_blocks_a_default_but_optional_gap_does_not(tmp_path, capsys):
    workspace = fx.build_workspace(tmp_path / "missing-summary")
    document = load_match(workspace)
    detail = document["rows"][0]
    optional = {
        "id": "N1", "text": "有半导体设备经验优先", "kind": "must_have",
        "screening": "nice_to_have", "match": "no_evidence", "recency": "undated",
        "effort": "multi_day",
        "job_evidence": [{"file": "raw/51job-detail-173199597.json",
                          "quote": "有半导体设备经验优先"}],
        "cv_evidence": [],
    }
    detail["requirements"].append(optional)
    save_match(workspace, document)
    code, captured = run(workspace, capsys)
    assert code == 0, captured.out

    detail["requirements"][0]["match"] = "no_evidence"
    detail["requirements"][0]["cv_evidence"] = []
    save_match(workspace, document)
    code, captured = run(workspace, capsys)
    assert code == 1
    assert "core_gap" in captured.out


def test_dated_strong_evidence_is_not_used_as_current_core_strength(tmp_path, capsys):
    workspace = fx.build_workspace(tmp_path / "over-cap")
    document = load_match(workspace)
    document["rows"][0]["requirements"][0]["recency"] = "dated"
    save_match(workspace, document)
    code, captured = run(workspace, capsys)
    assert code == 1
    assert "strong_requires_core_strength" in captured.out


def test_job_and_cv_evidence_must_be_real_and_addressable(tmp_path, capsys):
    workspace = fx.build_workspace(tmp_path / "job-quote")
    document = load_match(workspace)
    requirement = document["rows"][0]["requirements"][0]
    requirement["job_evidence"][0]["quote"] = "this phrase is not in the detail"
    save_match(workspace, document)
    code, captured = run(workspace, capsys)
    assert code == 1
    assert "JOB_EVIDENCE_QUOTE_MISSING" in captured.out

    workspace = fx.build_workspace(tmp_path / "cv-pointer")
    document = load_match(workspace)
    document["rows"][0]["requirements"][0]["cv_evidence"][0]["path"] = "/skills/不存在/0"
    save_match(workspace, document)
    code, captured = run(workspace, capsys)
    assert code == 1
    assert "CV_EVIDENCE_PATH_INVALID" in captured.out


def test_job_evidence_must_come_from_a_successful_detail_capture(tmp_path, capsys):
    workspace = fx.build_workspace(tmp_path)
    document = load_match(workspace)
    requirement = document["rows"][0]["requirements"][0]
    requirement.update(
        text="173199597",
        job_evidence=[{"file": "raw/51job-1.json", "quote": "173199597"}],
    )
    save_match(workspace, document)
    code, captured = run(workspace, capsys)
    assert code == 1
    assert "JOB_EVIDENCE_NOT_DETAIL" in captured.out


def test_indeed_job_command_is_accepted_as_detail_evidence():
    capture = "raw/indeed-detail-job1234.json"
    call = {"action": "adapter_call", "site": "indeed", "command": "job",
            "classification": "ok", "exit_code": 0, "stdout_file": capture}
    assert gate._detail_files([call]) == {capture: [call]}
    # Search cards and unrelated commands must not acquire detail status.
    assert gate._detail_files([{**call, "command": "search"}]) == {}
    assert gate._detail_files([{**call, "site": "unrelated"}]) == {}
    assert gate._detail_files([{**call, "classification": "platform_limit",
                               "exit_code": 1}]) == {}


@pytest.mark.parametrize("path_kind", ("inside", "outside", "symlink_escape"))
def test_absolute_journal_capture_paths_stay_within_workspace(tmp_path, capsys, path_kind):
    workspace = fx.build_workspace(tmp_path / "round")
    log = workspace / "journal.jsonl"
    records = [json.loads(line) for line in log.read_text().splitlines()]
    for record in records:
        if record.get("action") != "adapter_call" or record.get("command") != "detail":
            continue
        capture = workspace / record["stdout_file"]
        if path_kind != "inside":
            outside = tmp_path / capture.name
            outside.write_bytes(capture.read_bytes())
            if path_kind == "symlink_escape":
                link = workspace / "raw" / "external-detail.json"
                link.symlink_to(outside)
                capture = link
            else:
                capture = outside
        record["stdout_file"] = str(capture.absolute())
    log.write_text("".join(json.dumps(record) + "\n" for record in records))
    code, captured = run(workspace, capsys)
    if path_kind == "inside":
        assert code == 0, captured.out
    else:
        assert code == 1
        assert "JOB_EVIDENCE_NOT_DETAIL" in captured.out


def test_rendered_summary_order_and_review_cap_are_checked(tmp_path, capsys):
    workspace = fx.build_workspace(tmp_path / "missing-summary")
    markdown = (workspace / "shortlist.md").read_text(encoding="utf-8")
    (workspace / "shortlist.md").write_text(
        markdown.replace(fx.ZH_DETAIL_MATCH_SUMMARY, "summary removed"), encoding="utf-8")
    code, captured = run(workspace, capsys)
    assert code == 1
    assert "MD_MATCH_SUMMARY_MISSING" in captured.out

    workspace = fx.build_workspace(tmp_path / "over-cap")
    document = load_match(workspace)
    document["rows"][1]["basis"] = "detail"
    save_match(workspace, document)
    brief = fx.load_brief(workspace)
    brief["max_match_reviews"] = 1
    fx.save_brief(workspace, brief)
    code, captured = run(workspace, capsys)
    assert code == 1
    assert "MATCH_REVIEWS_ABOVE_CAP" in captured.out


def test_ordering_prefers_verified_recommendations_before_card_leads(tmp_path, capsys):
    workspace = fx.build_workspace(tmp_path)
    shortlist = fx.load_shortlist(workspace)
    shortlist["rows"] = list(reversed(shortlist["rows"]))
    fx.save_shortlist(workspace, shortlist)
    code, captured = run(workspace, capsys)
    assert code == 1
    assert "MATCH_ORDER" in captured.out


def test_snapshot_is_frozen_without_touching_the_master(tmp_path, capsys):
    workspace = tmp_path / "round"
    workspace.mkdir()
    master = tmp_path / "master.yaml"
    master.write_text("meta:\n  name: Candidate\n", encoding="utf-8")

    assert snapshot.main(["--workspace", str(workspace), "--profile", str(master)]) == 0
    capsys.readouterr()
    frozen = (workspace / snapshot.DESTINATION).read_bytes()
    assert frozen == master.read_bytes()

    master.write_text("meta:\n  name: Changed candidate\n", encoding="utf-8")
    assert snapshot.main(["--workspace", str(workspace), "--profile", str(master)]) == 2
    captured = capsys.readouterr()
    assert "PROFILE_SNAPSHOT_EXISTS" in captured.err
    assert (workspace / snapshot.DESTINATION).read_bytes() == frozen


def test_snapshot_refuses_a_workspace_symlink(tmp_path, capsys):
    workspace = tmp_path / "round"
    workspace.mkdir()
    master = tmp_path / "master.yaml"
    outside = tmp_path / "outside.yaml"
    master.write_text("meta:\n  name: Candidate\n", encoding="utf-8")
    (workspace / snapshot.DESTINATION).symlink_to(outside)

    assert snapshot.main(["--workspace", str(workspace), "--profile", str(master)]) == 2
    captured = capsys.readouterr()
    assert "PROFILE_SNAPSHOT_PATH_UNSAFE" in captured.err
    assert not outside.exists()


def test_recommendation_failure_uses_the_same_recency_interpretation_as_counts():
    row = {"verdict": "strong_apply"}
    match = copy.deepcopy(fx.CANDIDATE_MATCH["rows"][0])
    match["requirements"][0]["recency"] = "dated"
    assert "strong_requires_core_strength" in matching.recommendation_failures(row, match)


def test_default_recommendation_needs_direct_evidence_for_half_of_core_requirements():
    row = {"verdict": "worth_applying"}
    match = {
        "basis": "detail",
        "alignment": {"domain_fit": "same_domain", "level_direction": "lateral"},
        "requirements": [
            {"kind": "must_have", "screening": "weighted", "match": "strong",
             "recency": "current", "effort": "quick"},
            {"kind": "responsibility", "screening": "weighted", "match": "strong",
             "recency": "recent", "effort": "quick"},
            {"kind": "must_have", "screening": "weighted", "match": "partial",
             "recency": "current", "effort": "quick"},
            {"kind": "responsibility", "screening": "weighted", "match": "partial",
             "recency": "current", "effort": "evening"},
        ],
    }
    # Two strong rows and two small, closable partial rows are deliberately
    # sufficient. The default is strict about core evidence, not an all-or-
    # nothing demand that rejects every candidate who lacks a minor detail.
    assert matching.recommendation_failures(row, match) == []
    match["requirements"].append(
        {"kind": "must_have", "screening": "weighted", "match": "partial",
         "recency": "current", "effort": "quick"})
    assert "insufficient_strong_core_evidence" in matching.recommendation_failures(row, match)


def test_partial_knockout_cannot_be_treated_as_a_small_core_gap():
    row = {"verdict": "worth_applying"}
    match = copy.deepcopy(fx.CANDIDATE_MATCH["rows"][0])
    match["requirements"][0].update(
        screening="knockout", match="partial", recency="current", effort="quick")
    assert "knockout_not_strong" in matching.recommendation_failures(row, match)


def test_full_description_without_cv_mapping_has_its_own_verified_state(tmp_path, capsys):
    workspace = fx.build_workspace(tmp_path)
    document = load_match(workspace)
    entry = document["rows"][0]
    evidence = entry["requirements"][0]["job_evidence"]
    entry.update(basis="detail_unmapped", recommendation="review", requirements=[], job_evidence=evidence)
    entry.pop("alignment")
    save_match(workspace, document)
    shortlist = yaml.safe_load((workspace / "shortlist.yaml").read_text())
    shortlist["rows"][0]["verdict"] = "stretch"
    (workspace / "shortlist.yaml").write_text(yaml.safe_dump(shortlist, allow_unicode=True))
    brief = yaml.safe_load((workspace / "brief.yaml").read_text())
    brief["max_match_reviews"] = 1
    (workspace / "brief.yaml").write_text(yaml.safe_dump(brief))
    code, captured = run(workspace, capsys, "--render", "--lang", "en")
    assert code == 0, captured.out
    assert matching.render_summary(entry, "en") in captured.out
    assert "Full job description reviewed" in captured.out
    for lang in ("zh", "en", "ja", "ko", "es"):
        assert prediction.scan_text(matching.render_summary(entry, lang), "shortlist.md") == []

    entry["job_evidence"] = [{"file": "raw/51job-1.json", "quote": "高级算法工程师"}]
    save_match(workspace, document)
    code, captured = run(workspace, capsys, "--render")
    assert code == 1 and "JOB_EVIDENCE_NOT_DETAIL" in captured.out


def test_unmapped_detail_cannot_claim_a_recommendation_or_cv_alignment(tmp_path, capsys):
    workspace = fx.build_workspace(tmp_path)
    document = load_match(workspace)
    document["rows"][0]["basis"] = "detail_unmapped"
    document["rows"][0]["job_evidence"] = document["rows"][0]["requirements"][0]["job_evidence"]
    save_match(workspace, document)
    code, captured = run(workspace, capsys, "--render")
    assert code == 1
    assert "UNMAPPED_DETAIL_HAS_MATCH" in captured.out
    assert "RECOMMENDATION_NOT_READY" in captured.out


def test_read_descriptions_do_not_consume_the_cv_mapping_cap(tmp_path):
    workspace = fx.build_workspace(tmp_path)
    document = load_match(workspace)
    shortlist = yaml.safe_load((workspace / "shortlist.yaml").read_text())
    profile = yaml.safe_load((workspace / "candidate-profile.yaml").read_text())
    brief = yaml.safe_load((workspace / "brief.yaml").read_text())
    brief["max_match_reviews"] = 1
    row = shortlist["rows"][0]
    entry = document["rows"][0]
    # Six separate retained records, each quoting the same fixture role's full
    # retrieval. This isolates the mapping budget from network/site row budgets.
    shortlist["rows"] = []
    document["rows"] = []
    for index in range(6):
        r, m = copy.deepcopy(row), copy.deepcopy(entry)
        r.update(id=f"51job-copy{index}", verdict="stretch")
        m.update(id=r["id"], basis="detail_unmapped", recommendation="review", requirements=[],
                 job_evidence=entry["requirements"][0]["job_evidence"])
        m.pop("alignment")
        shortlist["rows"].append(r)
        document["rows"].append(m)
    findings, _ = gate.check(workspace, document, profile, shortlist, brief, verify_rendered=False)
    assert findings == []


@pytest.mark.parametrize('verification', ['stale_possible', 'collected_unverified'])
def test_even_a_well_matched_job_needs_fresh_verification(tmp_path, capsys, verification):
    workspace = fx.build_workspace(tmp_path)
    shortlist = fx.load_shortlist(workspace)
    shortlist["rows"][0]["verification"] = verification
    fx.save_shortlist(workspace, shortlist)
    code, captured = run(workspace, capsys)
    assert code == 1 and "fresh_verification_required" in captured.out


@pytest.mark.parametrize("change,code", [
    ({"description_suffix": "该职位已停止招聘。"}, "POSTING_CLOSED"),
    ({"description_suffix": "No longer accepting applications."}, "POSTING_CLOSED"),
    ({"validThrough": "2026-08-08"}, "POSTING_CLOSED"),
    ({"datePosted": "2026-05-01"}, "POSTING_TOO_OLD"),
    ({"listed": "Posted 4 months ago"}, "POSTING_TOO_OLD"),
    ({"description_suffix": "\n42 天前发布"}, "POSTING_TOO_OLD"),
    ({"description_suffix": "\n发布于 6 周前"}, "POSTING_TOO_OLD"),
    ({"description_suffix": "\n30+ days ago"}, "POSTING_TOO_OLD"),
    ({"description_suffix": "\nReposted 30 days ago"}, None),
    ({"description_suffix": "\nWe started expanding our team 2 years ago."}, None),
    ({"description_suffix": "\n报名截止时间为 2026 年 8 月 5 日。"}, "POSTING_CLOSED"),
    ({"description_suffix": "\n简历投递截止：2026/08/09 23:59"}, None),
    ({"description_suffix": "\nApplication deadline: 2026-08-08"}, "POSTING_CLOSED"),
    ({"description_suffix": "\nWe are no longer accepting applications for this position."},
     "POSTING_CLOSED"),
    ({"status": "该职位已招满"}, "POSTING_CLOSED"),
    ({"text": "本岗位已停止接收简历。"}, "POSTING_CLOSED"),
    ({"text": "此职位已不再接受申请。"}, "POSTING_CLOSED"),
    ({"status": "This job is no longer available."}, "POSTING_CLOSED"),
    ({"text": "不再接受申请"}, "POSTING_CLOSED"),
    ({"text": "该职位已招满后才会关闭系统。"}, None),
    ({"text": "Applications closed last year for a separate programme."}, None),
    ({"text": "Applications closed for this position."}, "POSTING_CLOSED"),
    ({"text": "Applications closed last week."}, "POSTING_CLOSED"),
    ({"text": "This job is no longer available to applicants outside the UK."}, None),
    ({"description_suffix": "\n通过面试后须缴纳培训费500元，缴清后方可入职。"}, "UPFRONT_PAYMENT"),
    ({"description_suffix": "\n报名需交 200 元资料费，录取后退还。"}, "UPFRONT_PAYMENT"),
    ({"description_suffix": "\n须先缴纳服装押金，方可上岗。"}, "UPFRONT_PAYMENT"),
    ({"description_suffix": "\nA refundable deposit of $100 is required before onboarding."},
     "UPFRONT_PAYMENT"),
    ({"description_suffix": "\nYou must pay a $150 training fee before starting."}, "UPFRONT_PAYMENT"),
    ({"description_suffix": "\n请警惕“入职前先交押金”的骗局，切勿转账。"}, None),
    ({"description_suffix": "\n防骗提醒：入职前请先缴纳押金属于诈骗，切勿转账。"}, None),
    ({"description_suffix": "\n招聘说明：入职前需交押金，试用后退回。"}, "UPFRONT_PAYMENT"),
    ({"description_suffix": "\n面试通过后需先支付 100 元工装费。"}, "UPFRONT_PAYMENT"),
    ({"description_suffix": "\n先交押金再安排上岗。"}, "UPFRONT_PAYMENT"),
    ({"description_suffix": "\n候选人须先付培训费 500 元才能入职。"}, "UPFRONT_PAYMENT"),
    ({"description_suffix": "\n求职者无需先付培训费。"}, None),
    ({"description_suffix": "\n发布于 2026 年 6 月 21 日"}, "POSTING_TOO_OLD"),
    ({"description_suffix": "\n职位有效期至 2026-08-08"}, "POSTING_CLOSED"),
    ({"description_suffix": "\n通过面试后无需缴纳培训费。培训由公司承担。"}, None),
    ({"description_suffix": "\nYou will never be required to pay a training fee."}, None),
    ({"description_suffix": "\n培训费由公司支付，五险一金按时缴纳。"}, None),
    ({"description_suffix": "\n上次活动报名截止日期为 2025 年 12 月 1 日。"}, None),
    ({"text": "Accepting applications\nSimilar jobs\nAnother role\nApplications closed."}, None),
    ({"text": "本职位开放申请。\n猜你喜欢\n其他岗位\n该岗位已停止招聘。"}, None),
    ({"description_suffix": "入职前需先缴纳500元保证金。"}, "UPFRONT_PAYMENT"),
    ({"description_suffix": "Applicants must pay a training fee before starting."}, "UPFRONT_PAYMENT"),
    ({"description_suffix": "本岗位不收取费用。请警惕要求预付押金的骗局。"}, None),
    ({"description_suffix": "Applicants never pay a fee. Experience with deposit accounts."}, None),
    ({"validThrough": "2026-08-09", "datePosted": "2026-07-10"}, None),
    ({"relatedJobs": [{"status": "closed", "description": "入职前需先缴纳500元保证金。"}]}, None),
])
def test_posting_checks_use_the_actual_detail_even_when_not_quoted(tmp_path, capsys, change, code):
    workspace = fx.build_workspace(tmp_path)
    path = workspace / "raw/51job-detail-173199597.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    if "description_suffix" in change:
        data[0]["description"] += change["description_suffix"]
    else:
        data[0].update(change)
    path.write_text(json.dumps(data, ensure_ascii=True), encoding="utf-8")
    result, captured = run(workspace, capsys)
    if code:
        assert result == 1 and captured.out.count(code) == 1, captured.out
    else:
        assert result == 0, captured.out


def test_relative_age_in_the_actual_card_never_promotes_a_stale_role():
    row = {"id": "sample", "retrieved_at": "2026-12-12T08:39:48Z",
           "raw_text": "DiDi\nProduct Specialist\nBeijing, China\n·\n4 months ago\n·\nOver 100 applicants"}
    brief = {"max_age_days": 30}
    assert gate._posting_findings(row, [], brief, True)[0].startswith("POSTING_TOO_OLD")
    assert gate._posting_findings(row, [], brief, False) == []
    row["raw_text"] = "Posted 30 days ago"
    assert gate._posting_findings(row, [], brief, True) == []
    row["raw_text"] = "Posted 31 days ago"
    assert gate._posting_findings(row, [], brief, True)


def test_future_deadline_and_related_job_must_not_change_primary_listing():
    row = {"id": "sample", "retrieved_at": "2026-12-12T08:39:48Z",
           "raw_text": "报名截止日期为2026年12月13日。\n相关推荐\n入职前请先交培训费。"}
    assert gate._posting_findings(row, [], {}, True) == []
    row["raw_text"] = "报名截止日期为2026年12月11日。\n相关推荐\n入职前请先交培训费。"
    assert [s.partition(":")[0] for s in gate._posting_findings(row, [], {}, False)] == ["POSTING_CLOSED"]


@pytest.mark.parametrize("wrapped", [False, True])
def test_shared_details_keep_status_and_quotes_on_their_own_posting(tmp_path, capsys, wrapped):
    workspace = fx.build_workspace(tmp_path)
    path = workspace / "raw/51job-detail-173199597.json"
    primary = json.loads(path.read_text(encoding="utf-8"))[0]
    sibling = {"jobId": "1731995970", "title": primary["title"], "status": "closed",
               "description": "入职前请先缴纳押金。"}
    related = {"jobId": "173199598", "title": "其他岗位",
               "description": "其他岗位请查看 173199597", "issueDate": "2020-01-01"}
    rows = [sibling, primary, related]

    def check():
        path.write_text(json.dumps({"rows": rows} if wrapped else rows), encoding="utf-8")
        return run(workspace, capsys)

    code, captured = check()
    assert code == 0, captured.out
    # Moving the same requirement to another listing must break the citation.
    primary["description"] = primary["description"].replace("熟悉 Python/C++", "")
    sibling["description"] += "熟悉 Python/C++"
    code, captured = check()
    assert code == 1 and "JOB_EVIDENCE_QUOTE_MISSING" in captured.out
    assert "POSTING_CLOSED" not in captured.out
    primary["status"] = "closed"
    assert "POSTING_CLOSED" in check()[1].out


@pytest.mark.parametrize("notice,expected", [
    ("，入职前交押金500元", "UPFRONT_PAYMENT"),
    ("。该职位已停招。", "POSTING_CLOSED"),
    ("，不收取押金。", None),
])
def test_xiaohongshu_note_evidence_uses_the_saved_content_and_the_actual_request(tmp_path, notice, expected):
    name = "raw/note.json"
    (tmp_path / "raw").mkdir()
    url = "https://www.xiaohongshu.com/explore/66abc123"
    row = {"id": "one", "source_site": "xiaohongshu", "source_id": "66abc123", "url": url}
    call = {"site": "xiaohongshu", "command": "note", "classification": "ok", "exit_code": 0,
            "stdout_file": name, "command_line": f"opencli xiaohongshu note {url}?xsec_token=test"}
    # The actual adapter emits one note as seven rows. Its URL is only in the request.
    fields = {"title": "数据分析师", "author": "示例", "content": "需Python" + notice,
              "likes": "1", "collects": "0", "comments": "0", "tags": "分析"}
    data = [{"field": key, "value": value} for key, value in fields.items()]
    raw = json.dumps(data, ensure_ascii=False)
    (tmp_path / name).write_text(raw, encoding="utf-8")

    def check(record, quote="需Python"):
        context = gate.EvidenceContext(tmp_path, {}, gate._detail_files([record], tmp_path))
        return gate._check_job_evidence([{"file": name, "quote": quote}], quote, context, row, "note")

    assert check(call) == []
    assert "JOB_EVIDENCE_QUOTE_MISSING" in check(call, "数据分析师")[0]
    assert "WRONG_ROW" in check(dict(call, command_line=call["command_line"].replace("66abc123", "66abc1234")))[0]
    for other in (dict(call, command="search"), dict(call, needs_detail_recovery=True)):
        assert check(other)
    findings = gate._posting_findings(row, [raw], {}, recommend=True)
    assert [f.split(":")[0] for f in findings] == ([expected] if expected else [])
    (tmp_path / name).write_text(json.dumps(data[:2]), encoding="utf-8")
    assert check(call, "数据分析师")


@pytest.mark.parametrize("actual", [
    "https://www.linkedin.com/jobs/search-results/?currentJobId=222222",
    "https://www.linkedin.com/jobs/view/other-222222/?currentJobId=111111",
    "https://example.test/jobs?jobId=222222",
    "https://jobs.51job.com/beijing/222222.html",
])
def test_a_redirect_to_a_different_job_cannot_supply_browser_evidence(tmp_path, actual):
    name = "raw/detail.json"
    (tmp_path / "raw").mkdir()
    requested = "https://www.linkedin.com/jobs/view/111111/"
    row = {"id": "one", "source_site": "linkedin", "source_id": "111111", "url": requested}
    record = {"site": "linkedin", "command": "detail", "classification": "ok", "exit_code": 0,
              "snapshot_file": name, "url": requested}
    data = {"requested_url": requested, "url": actual, "text": "Requires Go",
            "catalog_rows": [{"title": "Other posting requires Perl"}],
            "navigation_steps": [{"source_snapshot": {"text": "Earlier posting requires Ruby"}}]}

    def check(quote):
        (tmp_path / name).write_text(json.dumps(data), encoding="utf-8")
        context = gate.EvidenceContext(tmp_path, {}, gate._detail_files([record], tmp_path))
        return gate._check_job_evidence([{"file": name, "quote": quote}], quote, context, row, "detail")

    assert "JOB_EVIDENCE_WRONG_ROW" in check("Requires Go")[0]
    data["url"] = "https://www.linkedin.com/jobs/search/?currentJobId=111111"
    assert check("Requires Go") == []
    for unrelated in ("requires Perl", "requires Ruby"):
        assert "JOB_EVIDENCE_QUOTE_MISSING" in check(unrelated)[0]
    data["url"] = "https://example.test/careers"
    assert check("Requires Go") == []
    data["requested_url"] = actual
    assert "JOB_EVIDENCE_WRONG_ROW" in check("Requires Go")[0]


@pytest.mark.parametrize("old_link", [False, True])
def test_detail_id_takes_precedence_over_requested_filename(tmp_path, capsys, old_link):
    workspace = fx.build_workspace(tmp_path)
    path = workspace / "raw/51job-detail-173199597.json"
    rows = json.loads(path.read_text(encoding="utf-8"))
    rows[0]["jobId"] = "1731995970"
    if not old_link:
        rows[0]["url"] = "https://jobs.51job.com/haining/1731995970.html"
    path.write_text(json.dumps(rows), encoding="utf-8")
    code, captured = run(workspace, capsys)
    assert code == 1 and "JOB_EVIDENCE_WRONG_ROW" in captured.out


@pytest.mark.parametrize("kind", ["relatedJobs", "browser_text", "plain_text"])
def test_detail_quote_cannot_come_from_related_jobs(tmp_path, capsys, kind):
    workspace = fx.build_workspace(tmp_path)
    path = workspace / "raw/51job-detail-173199597.json"
    rows = json.loads(path.read_text(encoding="utf-8"))
    description = rows[0].pop("description")
    text = rows[0]["title"] + "\n本职位不要求编程经验。\n相似职位\n" + description
    if kind == "relatedJobs":
        rows[0]["relatedJobs"] = [{"jobId": "173199598", "description": description}]
    else:
        rows[0]["text"] = text
    path.write_text(text if kind == "plain_text" else json.dumps(rows), encoding="utf-8")
    code, captured = run(workspace, capsys)
    assert code == 1 and "JOB_EVIDENCE_QUOTE_MISSING" in captured.out
    assert "熟悉 Python/C++" in captured.out


def test_unstructured_detail_requires_a_complete_posting_identifier():
    row = {"source_id": "173199597", "url": "https://example.org/jobs/173199597"}
    call = {"stdout_file": "raw/detail-1731995970.txt"}
    assert not gate._record_mentions_row(call, row, "https://example.org/jobs/1731995970")
    assert gate._record_mentions_row(call, row, "https://example.org/jobs/173199597?from=search")


@pytest.mark.parametrize("filename,field,value,expected", [
    ("51job-1.json", "issueDate", "2026-06-18 11:48:21", "POSTING_TOO_OLD"),
    ("51job-1.json", "issueDate", "2026-08-01 10:00:00", None),
    ("linkedin-1.json", "listed", "Reposted 2 months ago", "POSTING_TOO_OLD"),
    ("linkedin-1.json", "status", "closed", "POSTING_CLOSED"),
])
def test_search_card_owns_dates_missing_from_detail(tmp_path, capsys, filename, field, value, expected):
    build = fx.build_english_workspace if filename.startswith("linkedin") else fx.build_workspace
    ws = build(tmp_path)
    path = ws / "raw" / filename
    rows = json.loads(path.read_text(encoding="utf-8"))
    # Both sources list a separate card first. Neither shared text nor a
    # substring of another ID can transfer its date to the recommended role.
    rows[0].update(issueDate="2020-01-01", listed="Posted 2 years ago")
    rows[1][field] = value
    rows.append({"title": rows[1]["title"], "jobId": "1731995970",
                 "description": "See 173199597 and 3912345678", "status": "closed"})
    path.write_text(json.dumps(rows), encoding="utf-8")
    result, captured = run(ws, capsys)
    if expected:
        assert result == 1 and captured.out.count(expected) == 1, captured.out
    else:
        assert result == 0, captured.out
