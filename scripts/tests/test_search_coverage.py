"""Completion is coverage of planned work, never the number of selected rows."""
import copy
import json
import shlex

import pytest
import yaml

import check_search_coverage as gate
import deliver
import journal


def save(ws, data):
    (ws / gate.FILE).write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")


def seed_coverage(ws, rounds=None):
    """Add a BEFORE-retrieval registration to a historical test fixture only."""
    roots = rounds or [ws]
    plan = {"sources": [{"id": "jobs", "site": "51job", "label": "51job", "method": "catalog"}],
            "directions": [{"id": "engineering", "label": "Engineering"}]}
    if rounds:
        plan["rounds"] = [str(r) for r in roots]
    name = "raw/51job-1.json"
    ref = {"workspace": str(roots[0]), "file": name,
           "sha256": journal.sha256_file(roots[0] / name), "quote": "博士"}
    data = {"plan": plan, "checks": [{"source": "jobs", "direction": "engineering",
        "status": "done", "reason": "Reviewed both returned engineering positions.", "evidence": ref}],
        "leads": [{"site": "51job", "source_id": "173198362", "status": "excluded",
                   "reason_code": "eligibility", "reason": "Requires a doctorate.", "evidence": ref}]}
    save(ws, data)
    old = (ws / "journal.jsonl").read_text() if (ws / "journal.jsonl").exists() else ""
    rec = journal.sign_receipt({"action": gate.ACTION, "ts": "2026-08-09T14:01:30Z", "plan": plan})
    (ws / "journal.jsonl").write_text(json.dumps(rec) + "\n" + old)


def build(tmp_path):
    ws = tmp_path / "search"
    (ws / "raw").mkdir(parents=True)
    (ws / "brief.yaml").write_text("target_count: 18\n")
    (ws / "shortlist.yaml").write_text("rows: []\n")
    (ws / "report.md").write_text("Search report\n")
    data = {"plan": {"sources": [{"id": "a", "site": "employer", "label": "Employer", "method": "search"}],
                     "directions": [{"id": "ib", "label": "Investment banking", "query": "IB Analyst"}]},
            "checks": [], "leads": []}
    save(ws, data)
    assert gate.main(["--workspace", str(ws), "--record-plan"]) == 0
    return ws, data


def capture(ws, rows, site="employer", classification="ok", command="search", query="IB Analyst"):
    name = f"raw/{site}-{len(journal._records(ws))}.json"
    value = rows if classification == "ok" else {"error": "Access denied by employer"}
    (ws / name).write_text(json.dumps(value), encoding="utf-8")
    journal.append(ws, {"action": "adapter_call", "site": site, "command": command,
        "ts": "2099-01-01T00:00:00Z", "classification": classification,
        "query": query, "exit_code": 0 if classification == "ok" else 1, "stdout_file": name})
    quote = "No matching jobs" if not rows else str(rows[0].get("title", "Analyst"))
    if not rows and classification == "ok":
        (ws / name).write_text(json.dumps({"message": "No matching jobs", "rows": []}))
    if classification != "ok":
        quote = "Access denied by employer"
    return {"file": name, "sha256": journal.sha256_file(ws / name), "quote": quote}


def close(ws, data, ref, status="done"):
    data["checks"] = [{"source": "a", "direction": "ib", "status": status,
                       "reason": "Reviewed current IB Analyst results.", "evidence": ref}]
    save(ws, data)


def test_complete_empty_search_and_receipt_recheck(tmp_path):
    ws, data = build(tmp_path)
    close(ws, data, capture(ws, []))
    assert gate.inspect(ws) == []
    assert gate.main(["--workspace", str(ws)]) == 0
    data["checks"][0]["status"] = "pending"
    save(ws, data)
    assert "pending" in gate.inspect(ws)[0]


def test_linked_wechat_article_neither_requires_nor_replaces_a_source_search(tmp_path):
    from search_capture import preflight
    ws, data = build(tmp_path)
    article = {"id": "articles", "site": "weixin", "label": "Linked articles", "method": "article"}
    data["plan"]["sources"].append(article)
    save(ws, data)
    gate.record_plan(ws)
    with pytest.raises(ValueError, match="weixin download"):
        preflight(ws, "weixin", command="search")
    preflight(ws, "weixin", command="download")
    ref = capture(ws, [{"title": "招聘"}], site="weixin", command="download")
    close(ws, data, ref)
    assert gate.inspect(ws)
    close(ws, data, capture(ws, []))
    assert gate.inspect(ws) == []
    with pytest.raises(ValueError, match="separate search"):
        gate._plan(dict(data["plan"], sources=[article]))
    capture(ws, [], site="weixin", command="search")
    assert "article downloads" in gate.inspect(ws)[0]


def test_wechat_fallback_only_for_gap_keeps_existing_coverage(tmp_path):
    from search_capture import preflight
    ws, data = build(tmp_path)
    data["plan"]["sources"].append(
        {"id": "wx", "site": "weixin", "label": "WeChat", "method": "article"})
    data["plan"]["directions"].append({"id": "pm", "label": "Product", "query": "PM"})
    save(ws, data)
    gate.record_plan(ws)
    original = capture(ws, [])
    capture(ws, [{"title": "Found through employer"}], site="weixin", command="download")
    data["checks"] = [
        {"source": "a", "direction": key, "status": "done", "reason": "Reviewed", "evidence": ref}
        for key, ref in [("ib", original), ("pm", capture(ws, [], query="PM"))]]
    save(ws, data)
    assert gate.inspect(ws) == []
    query = "北京 产品 招聘"
    with pytest.raises(ValueError, match="weixin download"):
        preflight(ws, "weixin", command="search", query=query)
    data["plan"]["directions"][1]["query_by_source"] = {"wx": query}
    save(ws, data)
    gate.record_plan(ws)
    assert "coverage result" in gate.inspect(ws)[0]
    preflight(ws, "weixin", command="search", query=query)
    with pytest.raises(ValueError, match="weixin download"):
        preflight(ws, "weixin", command="search", query="IB Analyst")
    ref = capture(ws, [], site="weixin", query=query)
    # The real OpenCLI wrapper journals a shell-quoted command, not a query field.
    records = journal._records(ws)
    records[-1].pop("query")
    records[-1]["command_line"] = shlex.join(["opencli", "weixin", "search", query, "-f", "json"])
    (ws / "journal.jsonl").write_text("".join(json.dumps(row) + "\n" for row in records))
    data["checks"].append({"source": "wx", "direction": "pm", "status": "done",
                           "reason": "Checked missing employer announcement", "evidence": ref})
    save(ws, data)
    assert gate.inspect(ws) == []
    del data["plan"]["directions"][1]["query_by_source"]
    save(ws, data)
    with pytest.raises(ValueError, match="shrink or change"):
        gate.record_plan(ws)


@pytest.mark.parametrize("command", ["search", "download"])
def test_wechat_site_stop_blocks_other_registered_gaps_but_never_completes_them(tmp_path, command):
    from search_capture import preflight
    ws, data = build(tmp_path)
    data["plan"]["sources"].append(
        {"id": "wx", "site": "weixin", "label": "WeChat", "method": "article"})
    data["plan"]["directions"].append({"id": "pm", "label": "Product", "query": "PM"})
    for direction in data["plan"]["directions"]:
        direction["query_by_source"] = {"wx": direction["query"] + " 招聘"}
    save(ws, data)
    gate.record_plan(ws)
    for direction in data["plan"]["directions"]:
        ref = capture(ws, [], query=direction["query"])
        data["checks"].append({"source": "a", "direction": direction["id"], "status": "done",
                               "reason": "Reviewed", "evidence": ref})
    stop = capture(ws, [], site="weixin", command=command, classification="platform_limit",
                   query="IB Analyst 招聘" if command == "search" else "")
    with pytest.raises(ValueError, match="READ_AFTER_STOP"):
        preflight(ws, "weixin", command="search", query="PM 招聘")
    reason = "WeChat requires verification. Both searches are incomplete."
    for name in ("ib", "pm"):
        data["checks"].append({"source": "wx", "direction": name, "status": "blocked",
                               "reason": reason, "evidence": stop})
    save(ws, data)
    (ws / "report.md").write_text(f"<!-- {reason} -->")
    assert "visible" in gate.inspect(ws)[0]
    (ws / "report.md").write_text(reason)
    assert gate.inspect(ws) == []
    data["checks"][-1]["status"] = "done"
    save(ws, data)
    assert gate.inspect(ws)
    data["checks"][-1]["status"] = "blocked"
    save(ws, data)
    rewrite_last_record(ws, classification="transport")
    assert gate.inspect(ws)


def test_wechat_challenge_stops_round_and_resume_preserves_original_search(tmp_path):
    from search_capture import preflight
    owner, data = build(tmp_path)
    data["plan"]["sources"].append(
        {"id": "wx", "site": "weixin", "label": "WeChat", "method": "article"})
    save(owner, data)
    gate.record_plan(owner)
    close(owner, data, capture(owner, []))
    query = "投资银行 校招"
    data["plan"]["directions"][0]["query_by_source"] = {"wx": query}
    save(owner, data)
    gate.record_plan(owner)
    capture(owner, [], site="weixin", classification="platform_limit", query=query)
    for command in ("search", "download"):
        with pytest.raises(ValueError, match="READ_AFTER_STOP"):
            preflight(owner, "weixin", command=command, query=query)
    resume = tmp_path / "resume"
    (resume / "raw").mkdir(parents=True)
    (resume / "shortlist.yaml").write_text("rows: []\n")
    (owner / "collection.yaml").write_text(yaml.safe_dump({"rounds": [{"workspace": "../resume"}]}))
    data["plan"]["rounds"] = ["../resume"]
    save(owner, data)
    gate.record_plan(owner)
    save(resume, {"plan": {k: v for k, v in data["plan"].items() if k != "rounds"}})
    gate.record_plan(resume)
    preflight(resume, "weixin", command="search", query=query)
    ref = capture(resume, [], site="weixin", query=query)
    preflight(resume, "weixin", command="download")
    data["checks"].append({"source": "wx", "direction": "ib", "status": "done",
                           "reason": "Resumed", "evidence": {**ref, "workspace": "../resume"}})
    save(owner, data)
    assert gate.inspect(owner) == []


def source_query_plan():
    return {"sources": [
        {"id": "jobs", "site": "51job", "label": "Jobs", "method": "search"},
        {"id": "articles", "site": "weixin", "label": "WeChat", "method": "search"}],
        "directions": [{"id": "frontend", "label": "Frontend", "query": "前端工程师",
                        "query_by_source": {"articles": "上海 React 前端工程师 招聘 2026"}}]}


@pytest.mark.parametrize("article_query,expected", [
    ("上海 React 前端工程师 招聘 2026", []),
    ("前端工程师", ["SEARCH_COVERAGE: coverage search does not match planned direction query"]),
    ("上海 React 前端工程师 招聘 2026 实习", ["SEARCH_COVERAGE: coverage search does not match planned direction query"]),
])
@pytest.mark.parametrize("query_in_command_line", [False, True])
def test_source_specific_queries_keep_targeted_wechat_and_exact_matching(tmp_path, article_query, expected, query_in_command_line):
    ws = tmp_path / "search"
    (ws / "raw").mkdir(parents=True)
    (ws / "brief.yaml").write_text("target_count: 1\n")
    (ws / "shortlist.yaml").write_text("rows: []\n")
    (ws / "report.md").write_text("Search report\n")
    data = {"plan": source_query_plan(), "checks": [], "leads": []}
    save(ws, data)
    gate.record_plan(ws)
    for source, site, query in [("jobs", "51job", "前端工程师"),
                                ("articles", "weixin", article_query)]:
        ref = capture(ws, [], site=site, query=query)
        data["checks"].append({"source": source, "direction": "frontend", "status": "done",
                               "reason": "Reviewed the actual returned results.", "evidence": ref})
    if query_in_command_line:
        records = journal._records(ws)
        for record in records:
            if record.get("action") == "adapter_call":
                record["command_line"] = shlex.join(["opencli", record["site"], "search", record.pop("query")])
        (ws / "journal.jsonl").write_text("\n".join(json.dumps(r) for r in records) + "\n")
    save(ws, data)
    assert gate.inspect(ws) == expected
    data["plan"]["directions"][0]["query_by_source"]["articles"] = "改写已登记的查询"
    save(ws, data)
    with pytest.raises(ValueError, match="shrink or change"):
        gate.record_plan(ws)


@pytest.mark.parametrize("override", [None, [], {"articles": ""}, {"articles": 3}, {"unknown": "招聘"}])
def test_source_specific_query_rejects_malformed_or_unknown_source(override):
    plan = source_query_plan()
    plan["directions"][0]["query_by_source"] = override
    with pytest.raises(ValueError, match="query_by_source"):
        gate._plan(plan)


def test_source_specific_query_rejects_catalog_override():
    plan = source_query_plan()
    plan["sources"][1]["method"] = "catalog"
    with pytest.raises(ValueError, match="query_by_source"):
        gate._plan(plan)


def test_catalog_link_never_substitutes_for_its_other_listing_ids(tmp_path):
    ws, data = build(tmp_path)
    url = "https://www.linkedin.com/jobs/search-results/?currentJobId=4495115921"
    cards = [{"title": title, "source_id": title + "\nBeijing",
              "raw_text": title + "\nBeijing", "url": url} for title in ("PM Tools", "PM Trade")]
    ref = capture(ws, cards)
    close(ws, data, ref)
    capture(ws, [{"title": "PM Tools", "source_id": "4495115921", "url": url}], command="detail")
    (ws / "shortlist.yaml").write_text(yaml.safe_dump({"rows": [
        {"source_site": "employer", "source_id": "4495115921", "id": "job1", "title": "PM Tools"}]}))
    data["leads"] = [{"site": "employer", "source_id": sid, "status": "retained", "row_id": "job1"}
                     for sid in (cards[0]["source_id"], "4495115921")]
    save(ws, data)
    assert "unprocessed discovered leads" in gate.inspect(ws)[0]
    data["leads"].append({"site": "employer", "source_id": cards[1]["source_id"],
                          "status": "excluded", "reason_code": "wrong_role",
                          "reason": "Trade is outside the chosen field.",
                          "evidence": {**ref, "quote": "PM Trade"}})
    save(ws, data)
    assert gate.inspect(ws) == []


def test_linkless_cards_with_the_same_title_stay_with_their_own_employers(tmp_path):
    ws, data = build(tmp_path)
    url = "https://www.linkedin.com/jobs/search-results/?currentJobId=4495115921"
    cards = [{"title": "Product Manager", "source_id": text, "raw_text": text, "url": url}
             for text in ("Product Manager\nAcme\nLondon", "Product Manager\nContoso\nLondon")]
    ref = capture(ws, cards)
    close(ws, data, ref)
    data["leads"] = [{"site": "employer", "source_id": row["source_id"], "status": "excluded",
                      "reason_code": "not_selected", "reason": "Outside the requested first three.",
                      "evidence": {**ref, "quote": row["raw_text"].splitlines()[1]}} for row in cards]
    save(ws, data)
    report = ws / "report.md"
    report.write_text("Acme | Product Manager\nContoso | Designer\n")
    assert "not_selected lead must stay visible" in gate.inspect(ws)[0]
    report.write_text("Acme | Product Manager\nContoso | Product Manager\n")
    assert gate.inspect(ws) == []
    (ws / "shortlist.yaml").write_text(yaml.safe_dump({"rows": [
        {"source_site": "employer", "source_id": "1234567", "id": "job1",
         "title": "Product Manager", "company": "Acme"}]}))
    data["leads"][1] = {"site": "employer", "source_id": cards[1]["source_id"],
                        "status": "retained", "row_id": "job1"}
    save(ws, data)
    assert "retained catalog lead does not match" in gate.inspect(ws)[0]


@pytest.mark.parametrize("status", ["retained", "not_selected"])
@pytest.mark.parametrize("second", ["Product Specialist", "Product Manager"])
def test_directory_checks_each_link_against_its_own_company_and_job(tmp_path, status, second):
    ws, data = build(tmp_path)
    rows = [{"company": company, "title": title, "url": f"https://example.com/jobs/{job}",
             "source_site": "employer", "source_id": job, "id": job}
            for company, title, job in [("Acme", "Product Manager", "job-1001"),
                                        ("Contoso", second, "job-1002")]]
    ref = capture(ws, rows)
    close(ws, data, ref)
    if status == "retained":
        (ws / "shortlist.yaml").write_text(yaml.safe_dump({"rows": rows}))
    else:
        data["leads"] = [{"site": "employer", "source_id": row["source_id"], "status": "excluded",
                          "reason_code": status, "reason": "Only the first posting was requested.",
                          "evidence": {**ref, "quote": row["company"]}} for row in rows]
        save(ws, data)
    report = ws / "report.md"
    good = ("| 公司 | 职位 | 地点 | 原文 |\n|---|---|---|---|\n"
            "| Acme | Product Manager | 北京 | [查看](https://example.com/jobs/job-1001) |\n"
            f"| Contoso | {second} | 北京 | [查看](https://example.com/jobs/job-1002) |\n")
    report.write_text(good, encoding="utf-8")
    assert gate.inspect(ws) == []
    for bad in (good.replace("1002", "1001"),
                good.replace("[查看](https://example.com/jobs/job-1002)", "待确认"),
                good.replace("1001", "TEMP").replace("1002", "1001").replace("TEMP", "1002"),
                good.replace("Acme", "Other Ltd"), good.replace("Product Manager", "Engineer", 1)):
        # Both destination URLs can still occur somewhere in the document.
        report.write_text(bad + "\n[Other](https://example.com/jobs/job-1002)\n", encoding="utf-8")
        assert "posting link" in " ".join(gate.inspect(ws))


@pytest.mark.parametrize("employer,posting", [
    ("公司", "职位原文"), ("Company", "Job posting"), ("会社", "求人原文"),
    ("회사", "채용 공고 원문"), ("Empresa", "Oferta original"),
    ("Werkgever", "Originele vacature"), ("Arbeitgeber", "Originalanzeige"),
    ("Entreprise", "Offre originale"),
])
def test_opening_comparison_links_the_job_it_names_even_with_a_correct_directory(employer, posting):
    # One employer, two openings. A correct URL list below cannot rescue a
    # wrong (or inert) first click in the comparison at the top.
    one, two = "https://example.com/jobs/1001", "https://example.com/jobs/1002"
    roles = [("Acme", "Analyst", one), ("Acme", "Intern", two)]
    directory = ("\n| Company | Role | Link |\n|---|---|---|\n"
                 f"| Acme | Analyst | [View]({one}) |\n| Acme | Intern | [View]({two}) |\n")
    opening = (f"| {employer} | {posting} | Next step |\n|---|---|---|\n"
               f"| Acme | [Analyst]({one}) | Ask about shifts |\n"
               f"| Acme | [Intern]({two}) | Skip |\n")
    gate._check_directory(opening + directory, roles)
    for broken in (opening.replace(one, two),
                   opening.replace(f"[Analyst]({one})", "Analyst"),
                   opening.replace(f"[Analyst]({one})", f"Ana[lyst]({one})"),
                   opening.replace(f"[Analyst]({one}) | Ask", f"Analyst | [Ask]({one})")):
        with pytest.raises(ValueError, match="posting link"):
            gate._check_directory(broken + directory, roles)


def test_comparison_preserves_a_separate_link_column_and_linkless_leads():
    url = "https://example.com/jobs/1001"
    report = ("| Company | Job posting | Link |\n|---|---|---|\n"
              f"| Acme | Analyst | [View]({url}) |\n"
              "| Contoso | Intern | Individual link unavailable |\n")
    gate._check_directory(report, [("Acme", "Analyst", url), ("Contoso", "Intern", None)])
    linkless = ("| Company | Job posting | Note |\n|---|---|---|\n"
                "| Contoso | Intern | Individual link unavailable |\n")
    gate._check_directory(linkless, [("Contoso", "Intern", None)])


def test_translated_company_still_needs_its_link_in_the_opening():
    url = "https://example.com/jobs/1001"
    roles = [("Acme", "Analyst", url)]
    report = ("| 公司 | 职位原文 | 建议与理由 |\n|---|---|---|\n"
              f"| 艾克米（Acme） | [Analyst]({url}) | 先问出勤 |\n\n[原文]({url})")
    gate._check_directory(report, roles)
    with pytest.raises(ValueError, match="missing posting link"):
        gate._check_directory(report.replace(f"[Analyst]({url})", "Analyst"), roles)


def test_company_homepage_and_bilingual_name_do_not_replace_or_override_the_job_link():
    url = "https://example.com/jobs/1001"
    other = "https://example.net/jobs/2002"
    roles = [("字节跳动", "Analyst", url), ("Acme", "Analyst", other)]
    report = ("| 公司 | 职位原文 | 建议与理由 |\n|---|---|---|\n"
              f"| [字节跳动 (ByteDance)](https://example.com/) | [Analyst]({url}) | 先问出勤 |")
    gate._check_directory(report, roles)
    for bad in (report.replace(f"[Analyst]({url})", "Analyst"), report.replace(url, other),
                report.replace("字节跳动 (ByteDance)", "字节跳动子公司 (ByteDance)"),
                report.replace("https://example.com/)", f"{other})")):
        with pytest.raises(ValueError, match="posting link"):
            gate._check_directory(bad, roles)


@pytest.mark.parametrize("headings", [
    "Arbeitgeber | Stelle | Link", "Entreprise | Poste | Lien", "公司 | 职位 | 职位原文",
])
def test_directory_separate_link_columns_are_checked_in_each_language(headings):
    url = "https://example.com/jobs/1001"
    roles = [("Acme", "Analyst", url)]
    report = f"| {headings} |\n|---|---|---|\n| Acme | Analyst | [View]({url}) |"
    gate._check_directory(report, roles)
    for bad in (report.replace("1001", "1002"), report.replace(f"[View]({url})", "—")):
        with pytest.raises(ValueError, match="posting link"):
            gate._check_directory(bad, roles)


def test_separate_job_link_can_precede_the_title():
    url = "https://example.com/jobs/1001"
    roles = [("Acme", "Analyst", url)]
    report = f"| 公司 | 职位原文 | 职位 |\n|---|---|---|\n| Acme | [查看]({url}) | Analyst |"
    gate._check_directory(report, roles)
    with pytest.raises(ValueError, match="posting link"):
        gate._check_directory(report.replace("Analyst", "Intern"), roles)


def test_unattributed_card_still_needs_its_link_in_the_named_column():
    url = "https://example.com/jobs/1001"
    roles = [("", "Analyst", url), ("Contoso", "Analyst", None),
             ("Fabrikam", "Analyst", "https://example.com/jobs/2002")]
    report = ("| Company | Role | Link | Notes |\n|---|---|---|---|\n"
              f"| Acme | Analyst | [View]({url}) | Ask about shifts |\n"
              "| Contoso | Analyst | Link unavailable | Summary only |")
    gate._check_directory(report, roles)
    with pytest.raises(ValueError, match="missing posting link"):
        gate._check_directory(report.replace(f"[View]({url}) | Ask", f"— | [Ask]({url})"), roles)
    for bad in (report.replace("Link unavailable", f"[View]({url})"),
                report.replace("Acme", "Fabrikam")):
        with pytest.raises(ValueError, match="posting link"):
            gate._check_directory(bad, roles)


def test_linkless_card_cannot_borrow_a_different_employers_link(tmp_path):
    ws, data = build(tmp_path)
    url = "https://www.linkedin.com/jobs/search-results/?currentJobId=1234567"
    text = "Product Manager\nContoso\nLondon"
    ref = capture(ws, [{"title": "Product Manager", "source_id": text, "raw_text": text, "url": url}])
    close(ws, data, ref)
    data["leads"] = [{"site": "employer", "source_id": text, "status": "excluded",
                      "reason_code": "not_selected", "reason": "Outside initial scope.", "evidence": ref}]
    save(ws, data)
    report = ws / "report.md"
    table = ("| Company | Role | Link |\n|---|---|---|\n"
             "| Contoso | Product Manager | No individual link |\n")
    report.write_text(table)
    assert gate.inspect(ws) == []
    report.write_text(table.replace("No individual link", f"[View]({url})"))
    assert "posting link" in gate.inspect(ws)[0]


def test_shared_linkedin_path_is_not_a_posting_id(tmp_path):
    ws, data = build(tmp_path)
    url = "https://www.linkedin.com/jobs/search-results/?currentJobId="
    jobs = [{"company": "Acme", "title": "PM", "url": url + job} for job in ("123456", "123457")]
    ref = capture(ws, jobs)
    close(ws, data, ref)
    data["leads"] = [{"site": "employer", "source_id": job, "status": "excluded",
                      "reason_code": "not_selected", "reason": "Outside requested first page.",
                      "evidence": {**ref, "quote": "Acme"}} for job in ("123456", "123457")]
    save(ws, data)
    report = ws / "report.md"
    report.write_text(f"Other roles [View]({url}123456)")
    assert "not_selected" in gate.inspect(ws)[0]
    report.write_text("| Company | Job title | Link |\n|---|---|---|\n"
                      f"| Acme | PM | [London]({url}123456) [Leeds](https://www.linkedin.com/jobs/view/123457/) |\n")
    assert gate.inspect(ws) == []


def test_multiline_source_identity_can_be_excluded_with_its_own_capture(tmp_path):
    ws, data = build(tmp_path)
    source_id = "机构业务经理助理（1人） \n 国新证券"
    ref = capture(ws, [{"source_id": source_id, "title": "Asset management sales"}])
    close(ws, data, ref)
    data['leads'] = [{"site": "employer", "source_id": source_id, "status": "excluded",
                      "reason_code": "wrong_role", "reason": "Asset management sales, not IB.",
                      "evidence": ref}]
    save(ws, data)
    assert gate.inspect(ws) == []
    # A sibling capture with the same quote cannot vouch for this identity.
    other = capture(ws, [{"source_id": "other-posting", "title": "Asset management sales"}])
    data['leads'][0]['evidence'] = other
    save(ws, data)
    assert "capture must identify this lead" in gate.inspect(ws)[0]


def test_target_count_does_not_close_remaining_leads(tmp_path):
    ws, data = build(tmp_path)
    rows = [{"id": str(i), "title": "IB Analyst"} for i in range(19)]
    close(ws, data, capture(ws, rows))
    (ws / "shortlist.yaml").write_text(yaml.safe_dump({"rows": [
        {"source_site": "employer", "source_id": str(i), "id": str(i)} for i in range(18)]}))
    assert "employer/18" in gate.inspect(ws)[0]
    ref = copy.deepcopy(data["checks"][0]["evidence"])
    data["leads"] = [{"site": "employer", "source_id": "18", "status": "excluded",
                      "reason_code": "enough_jobs", "reason": "Target already reached", "evidence": ref}]
    save(ws, data)
    assert "exclusion reason" in gate.inspect(ws)[0]


@pytest.mark.parametrize("mutation,expected", [
    ("missing_check", "every planned"), ("pending", "pending"),
    ("hash", "hash"), ("quote", "quote"), ("query", "query"), ("query_substring", "query"),
    ("detail", "search/catalog"), ("fake_block", "access failure"),
    ("outside", "outside declared"), ("unknown_source", "unplanned source")])
def test_invalid_completion(tmp_path, mutation, expected):
    ws, data = build(tmp_path)
    ref = capture(ws, [], site="other" if mutation == "unknown_source" else "employer",
                  command="detail" if mutation == "detail" else "search")
    close(ws, data, ref)
    item = data["checks"][0]
    if mutation == "missing_check":
        data["checks"] = []
    elif mutation == "pending":
        item["status"] = "pending"
    elif mutation == "hash":
        item["evidence"]["sha256"] = "wrong"
    elif mutation == "quote":
        item["evidence"]["quote"] = "fabricated quote"
    elif mutation in {"query", "query_substring"}:
        records = journal._records(ws)
        records[-1]["query"] = "Other job" if mutation == "query" else "Senior IB Analyst"
        (ws / "journal.jsonl").write_text("\n".join(json.dumps(r) for r in records) + "\n")
    elif mutation == "fake_block":
        item["status"] = "blocked"
        (ws / "report.md").write_text(item["reason"])
    elif mutation == "outside":
        item["evidence"]["workspace"] = "../unlisted"
    save(ws, data)
    assert expected in gate.inspect(ws)[0]


def test_access_block_requires_visible_reason_and_other_directions_done(tmp_path):
    ws, data = build(tmp_path)
    data["plan"]["directions"].append({"id": "markets", "label": "Markets", "query": "Markets Analyst"})
    save(ws, data)
    gate.record_plan(ws)
    ref = capture(ws, [], classification="not_logged_in")
    close(ws, data, ref, "blocked")
    assert "every planned" in gate.inspect(ws)[0]
    second = copy.deepcopy(data["checks"][0])
    second["direction"] = "markets"
    data["checks"].append(second)
    save(ws, data)
    assert "visible" in gate.inspect(ws)[0]
    (ws / "report.md").write_text(second["reason"])
    assert gate.inspect(ws) == []


def test_scope_cannot_be_registered_late_or_reduced(tmp_path):
    ws, data = build(tmp_path)
    capture(ws, [])
    data["plan"]["sources"].append({"id": "b", "site": "second", "label": "Second", "method": "catalog"})
    save(ws, data)
    gate.record_plan(ws)
    data["plan"]["sources"].pop()
    save(ws, data)
    with pytest.raises(ValueError, match="shrink"):
        gate.record_plan(ws)
    (ws / "journal.jsonl").write_text(json.dumps({"action": "adapter_call"}) + "\n")
    assert gate.main(["--workspace", str(ws), "--record-plan"]) == 2


def test_mode_switch_and_direct_delivery_cannot_bypass(tmp_path):
    from test_deliver import discovery_delivery
    ws, _ = discovery_delivery(tmp_path, detail_only=True)
    (ws / gate.FILE).unlink()
    journal.append(ws, {"action": "mode_entry", "mode": "assess"})
    assert "preregistered" in deliver._discover_handoff_problem(ws)
    dest = tmp_path / "out"
    written, findings = deliver.deliver(ws, dest, "test", make_pdf=False)
    assert written == [] and "preregistered" in findings[0]
    assert not dest.exists()


def test_catalog_exclusion_quote_is_for_the_same_lead(tmp_path):
    ws, data = build(tmp_path)
    rows = [{"id": "job1", "title": "IB Analyst", "degree": "Masters"},
            {"id": "job2", "title": "IB Analyst", "degree": "Doctorate"}]
    ref = capture(ws, rows)
    close(ws, data, ref)
    (ws / "shortlist.yaml").write_text(yaml.safe_dump({"rows": [
        {"source_site": "employer", "source_id": "job2", "id": "retained"}]}))
    ref["quote"] = "Doctorate"
    data["leads"] = [{"site": "employer", "source_id": "job1", "status": "excluded",
                      "reason_code": "eligibility", "reason": "Requires doctorate", "evidence": ref}]
    save(ws, data)
    assert "this observed lead" in gate.inspect(ws)[0]
    ref["quote"] = "Masters"
    save(ws, data)
    assert gate.inspect(ws) == []


def test_explicit_preliminary_is_required_even_with_zero_rows(tmp_path):
    ws, data = build(tmp_path)
    (ws / "brief.yaml").write_text("report_scope: preliminary\n")
    assert "explicit request" in gate.inspect(ws)[0]
    (ws / "brief.yaml").write_text("report_scope: preliminary\npreliminary_request: Show the initial results now\n")
    assert gate.inspect(ws) == []


def test_registered_collection_rounds_cannot_disappear(tmp_path):
    ws, data = build(tmp_path)
    (ws / "collection.yaml").write_text("rounds:\n  - workspace: .\n")
    close(ws, data, capture(ws, []))
    assert "rounds cannot disappear" in gate.inspect(ws)[0]


def test_browser_capture_is_revalidated_even_after_pass(tmp_path):
    import record_browser_capture as browser
    ws, data = build(tmp_path)
    (ws / 'brief.yaml').write_text('target_count: 18\nmax_rows_per_round: 25\nmax_pages_per_site: 2\n')
    snapshot = ws / "raw/employer-browser.json"
    rows_file = ws / "raw/employer-rows.json"
    snapshot.write_text(json.dumps({"url": "https://example.com/jobs",
        "retrieved_at": "2099-01-01T00:00:00Z", "text": "No matching jobs",
        "links": [], "catalog_rows": [], "navigation_budget": {
            "version": 1, "workspace": str(ws.resolve()), "site": "employer",
            "max_rows": 25, "max_pages": 2, "used_rows": 0, "used_pages": [],
            "stages": [{"page": 1, "max_rows": 0, "row_count": 0, "row_selector": ".job"}],
            "observed_rows": 0, "observed_pages": []}}))
    rows_file.write_text("[]")
    assert browser.main(["--workspace", str(ws), "--site", "employer",
        "--snapshot-file", str(snapshot), "--rows-file", str(rows_file),
        "--fallback-reason", "preferred_browser", "--query", "IB Analyst"]) == 0
    ref = {"file": "raw/employer-browser.json", "sha256": journal.sha256_file(snapshot),
           "quote": "No matching jobs"}
    close(ws, data, ref)
    assert gate.main(["--workspace", str(ws)]) == 0
    rows_file.write_text('[{"id": "unreviewed"}]')
    assert "invalid browser coverage evidence" in gate.inspect(ws)[0]


def test_collection_filter_cannot_hide_an_unprocessed_capture(tmp_path):
    from test_deliver import discovery_delivery
    ws, _ = discovery_delivery(tmp_path, detail_only=True)
    data = yaml.safe_load((ws / gate.FILE).read_text())
    data["leads"] = []  # The doctorate card is absent from the selected shortlist.
    save(ws, data)
    assert "173198362" in deliver._discover_handoff_problem(ws)


def test_wrong_source_capture_cannot_close_another_source(tmp_path):
    ws, data = build(tmp_path)
    data["plan"]["sources"].append({"id": "b", "site": "another", "label": "Another", "method": "catalog"})
    save(ws, data)
    gate.record_plan(ws)
    ref = capture(ws, [])
    close(ws, data, ref)
    data["checks"].append({**data["checks"][0], "source": "b"})
    save(ws, data)
    assert "same-source" in gate.inspect(ws)[0]


def test_registration_content_cannot_be_rewritten(tmp_path):
    ws, data = build(tmp_path)
    close(ws, data, capture(ws, []))
    records = journal._records(ws)
    records[0]["plan"]["directions"][0]["label"] = "Changed later"
    (ws / "journal.jsonl").write_text("\n".join(json.dumps(r) for r in records) + "\n")
    assert "registration is altered" in gate.inspect(ws)[0]


def test_adding_a_direction_cannot_reuse_an_earlier_capture(tmp_path):
    ws, data = build(tmp_path)
    ref = capture(ws, [])
    close(ws, data, ref)
    data["plan"]["directions"].append({"id": "second", "label": "Another focus", "query": "IB Analyst"})
    save(ws, data)
    gate.record_plan(ws)
    # Controlled fixture chronology: the extension follows the capture.
    records = journal._records(ws)
    records[-1] = journal.sign_receipt({**records[-1], "ts": "2099-01-02T00:00:00Z"})
    (ws / "journal.jsonl").write_text("\n".join(json.dumps(r) for r in records) + "\n")
    data["checks"].append({**data["checks"][0], "direction": "second"})
    save(ws, data)
    assert "direction was added after" in gate.inspect(ws)[0]


def test_one_failed_detail_does_not_close_the_source_search(tmp_path):
    ws, data = build(tmp_path)
    close(ws, data, capture(ws, [], classification="transport", command="detail"), "blocked")
    (ws / "report.md").write_text(data["checks"][0]["reason"])
    assert "one failed detail" in gate.inspect(ws)[0]


def test_detail_timeout_does_not_close_an_unrelated_lead(tmp_path):
    ws, data = build(tmp_path)
    close(ws, data, capture(ws, [{"id": "job1", "title": "IB Analyst"}]))
    ref = capture(ws, [], classification="transport", command="detail")
    reason = "Another detail timed out."
    data["leads"] = [{"site": "employer", "source_id": "job1", "status": "blocked",
                      "reason": reason, "evidence": ref}]
    save(ws, data)
    (ws / "report.md").write_text(reason)
    assert "does not identify this blocked lead" in gate.inspect(ws)[0]


def test_absolute_journal_capture_matches_relative_coverage_reference(tmp_path):
    ws, data = build(tmp_path)
    ref = capture(ws, [])
    path = ws / 'journal.jsonl'
    records = [json.loads(line) for line in path.read_text().splitlines()]
    records[-1]['stdout_file'] = str(ws / ref['file'])
    path.write_text(''.join(json.dumps(r) + '\n' for r in records))
    close(ws, data, ref)
    assert gate.inspect(ws) == []


def test_capture_paths_cannot_escape_raw_directory(tmp_path):
    ws, _ = build(tmp_path)
    outside = tmp_path / 'outside.json'
    outside.write_text('[]')
    alias = ws / 'raw' / 'escape.json'
    alias.symlink_to(outside)
    inside = ws / 'raw' / 'ok.json'
    inside.write_text('[]')
    assert gate._capture_path(ws, str(inside)) == inside
    assert gate._capture_path(ws, 'raw/ok.json') == inside
    for name in [str(outside), str(alias), 'raw/escape.json', str(ws / 'brief.yaml')]:
        assert gate._capture_path(ws, name) is None

# --- 2026-09-19 review: real adapter row shapes and capture path spellings ---

def build_for(tmp_path, site, **source_fields):
    ws = tmp_path / "search"
    (ws / "raw").mkdir(parents=True)
    (ws / "brief.yaml").write_text("target_count: 18\n")
    (ws / "shortlist.yaml").write_text("rows: []\n")
    (ws / "report.md").write_text("Search report\n")
    data = {"plan": {"sources": [{"id": "a", "site": site, "label": site, "method": "search", **source_fields}],
                     "directions": [{"id": "ib", "label": "Investment banking", "query": "IB Analyst"}]},
            "checks": [], "leads": []}
    save(ws, data)
    assert gate.main(["--workspace", str(ws), "--record-plan"]) == 0
    return ws, data


def rewrite_last_record(ws, **fields):
    records = journal._records(ws)
    records[-1].update(fields)
    (ws / "journal.jsonl").write_text("\n".join(json.dumps(r) for r in records) + "\n")


def test_an_absolute_capture_path_inside_the_workspace_counts(tmp_path):
    # check_opencli_result stores the caller's spelling; discover.md never says
    # it must be relative, and check_candidate_match already accepts this.
    ws, data = build(tmp_path)
    ref = capture(ws, [])
    rewrite_last_record(ws, stdout_file=str(ws / ref["file"]))
    close(ws, data, ref)
    assert gate.inspect(ws) == []
    data["checks"][0]["evidence"]["file"] = str(ws / ref["file"])
    save(ws, data)
    assert gate.inspect(ws) == []


def test_an_absolute_capture_path_outside_the_workspace_is_refused(tmp_path):
    ws, data = build(tmp_path)
    ref = capture(ws, [])
    elsewhere = tmp_path / "elsewhere" / "raw"
    elsewhere.mkdir(parents=True)
    (elsewhere / "copy.json").write_bytes((ws / ref["file"]).read_bytes())
    rewrite_last_record(ws, stdout_file=str(elsewhere / "copy.json"))
    close(ws, data, ref)
    assert "missing raw retrieval evidence" in gate.inspect(ws)[0]


BOSS_ROW = {"name": "MRI Research Scientist", "salary": "30-50K", "company": "Example",
            "security_id": "SMzaHPdmtJoWE-M1zr66ObwG5zSONfydn5a",
            "url": "https://www.zhipin.com/job_detail/77657ebca4c7a4c90nF73ty-GVVS.html"}


def test_boss_rows_are_leads_keyed_like_the_shortlist(tmp_path):
    ws, data = build_for(tmp_path, "boss")
    ref = capture(ws, [BOSS_ROW], site="boss")
    close(ws, data, {**ref, "quote": "MRI Research Scientist"})
    assert "boss/77657ebca4c7a4c90nF73ty-GVVS" in " ".join(gate.inspect(ws))
    (ws / "shortlist.yaml").write_text(yaml.safe_dump({"rows": [
        {"source_site": "boss", "source_id": "77657ebca4c7a4c90nF73ty-GVVS",
         "id": "boss-77657ebca4c7a4c90nF73ty-GVVS"}]}))
    assert gate.inspect(ws) == []


def test_indeed_rows_with_empty_titles_are_still_leads(tmp_path):
    ws, data = build_for(tmp_path, "indeed")
    row = {"title": "", "company": "Example", "location": "Austin, TX", "salary": "",
           "id": "7f1d2c3b4a5e6f70", "url": "https://www.indeed.com/viewjob?jk=7f1d2c3b4a5e6f70"}
    ref = capture(ws, [row], site="indeed")
    ref["quote"] = "Austin, TX"
    close(ws, data, ref)
    assert "indeed/7f1d2c3b4a5e6f70" in " ".join(gate.inspect(ws))


def test_a_linkedin_search_url_and_view_url_are_one_lead(tmp_path):
    ws, data = build_for(tmp_path, "linkedin")
    rows = [{"rank": "1", "title": "ML Engineer", "company": "Example",
             "url": "https://www.linkedin.com/jobs/view/4453121690"},
            {"title": "ML Engineer", "company": "Example",
             "url": "https://www.linkedin.com/jobs/view/ml-engineer-at-example-4453121690/"},
            {"title": "ML Engineer", "company": "Example",
             "url": "https://www.linkedin.com/jobs/search/?currentJobId=4453121690&keywords=ml"}]
    close(ws, data, capture(ws, rows, site="linkedin"))
    assert "linkedin/4453121690" in gate.inspect(ws)[0]
    (ws / "shortlist.yaml").write_text(yaml.safe_dump({"rows": [
        {"source_site": "linkedin", "source_id": "4453121690", "id": "linkedin-4453121690"}]}))
    assert gate.inspect(ws) == []


def test_a_linkedin_view_id_cannot_be_overridden_by_another_selected_job(tmp_path):
    ws, data = build_for(tmp_path, "linkedin")
    row = {"title": "ML Engineer", "company": "Example",
           "url": "https://www.linkedin.com/jobs/view/engineer-4453121690/?currentJobId=9999999999"}
    close(ws, data, capture(ws, [row], site="linkedin"))
    (ws / "shortlist.yaml").write_text(yaml.safe_dump({"rows": [
        {"source_site": "linkedin", "source_id": "9999999999", "id": "linkedin-9999999999"}]}))
    assert "linkedin/4453121690" in " ".join(gate.inspect(ws))


def test_a_disposition_may_name_the_lead_by_its_url(tmp_path):
    # Runs made while the gate keyed LinkedIn leads by full URL wrote that URL
    # as source_id; the same posting must still resolve to the same lead.
    ws, data = build_for(tmp_path, "linkedin")
    rows = [{"title": "ML Engineer", "company": "Example", "location": "Delft",
             "url": "https://www.linkedin.com/jobs/view/4453121690"}]
    ref = capture(ws, rows, site="linkedin")
    close(ws, data, ref)
    data["leads"] = [{"site": "linkedin", "source_id": rows[0]["url"], "status": "excluded",
                      "reason_code": "wrong_location", "reason": "Outside the commute radius",
                      "evidence": {**ref, "quote": "Delft"}}]
    save(ws, data)
    assert gate.inspect(ws) == []


def test_an_article_lead_can_be_excluded_as_not_a_posting(tmp_path):
    ws, data = build_for(tmp_path, "weixin")
    rows = [{"rank": "1", "page": "1", "title": "2026 投行行业展望",
             "url": "https://mp.weixin.qq.com/s/AAA111bbb222", "summary": "行业分析",
             "publish_time": "2026-09-01"}]
    ref = capture(ws, rows, site="weixin")
    close(ws, data, ref)
    data["leads"] = [{"site": "weixin", "source_id": "AAA111bbb222", "status": "excluded",
                      "reason_code": "not_a_posting", "reason": "Industry commentary, no opening",
                      "evidence": {**ref, "quote": "行业分析"}}]
    save(ws, data)
    assert gate.inspect(ws) == []


def test_empty_results_do_not_authorize_a_douyin_fallback(tmp_path):
    from search_capture import preflight
    ws, data = build(tmp_path)
    close(ws, data, capture(ws, []))
    with pytest.raises(ValueError, match="UNPLANNED_SOURCE: skip Douyin"):
        preflight(ws, "douyin", command="search")
    with pytest.raises(ValueError, match="UNPLANNED_SOURCE"):
        preflight(ws, "employer", "https://v.douyin.com/example/")
    preflight(ws, "employer", "https://jobs.example.com/douyin/product-manager")
    source = {"id": "social", "site": "douyin", "method": "search", "label": "Douyin"}
    data["plan"]["sources"].append(source)
    for fields in ({}, {"requested_by_user": False}, {"requested_by_user": "true"}):
        source.update(fields)
        save(ws, data)
        with pytest.raises(ValueError, match="requested_by_user"):
            gate.record_plan(ws)
    source["requested_by_user"] = True
    save(ws, data)
    gate.record_plan(ws)
    preflight(ws, "douyin", command="search")


def test_prior_douyin_plan_can_be_reviewed_but_cannot_start_new_reads(tmp_path):
    from search_capture import preflight
    ws, data = build(tmp_path)
    data["plan"]["sources"][0]["site"] = "douyin"
    save(ws, data)
    registration, = journal._records(ws)
    rewrite_last_record(ws, **journal.sign_receipt({**registration, "plan": data["plan"]}))
    close(ws, data, capture(ws, [], site="douyin"))
    assert gate.inspect(ws) == []
    with pytest.raises(ValueError, match="requested_by_user"):
        preflight(ws, "douyin", command="search")


def test_douyin_search_captions_do_not_require_video_reads_or_count_as_summary_jobs(tmp_path):
    ws, data = build_for(tmp_path, "douyin", requested_by_user=True)
    video = {"desc": "IB Analyst interview tips", "url": "https://www.douyin.com/video/1234567890123456789"}
    ref = {**capture(ws, [video], site="douyin"), "quote": video["desc"]}
    close(ws, data, ref)
    data["leads"] = [{"site": "douyin", "source_id": "1234567890123456789", "status": "excluded",
                      "reason_code": "not_a_posting", "reason": "Interview advice", "evidence": ref}]
    save(ws, data)
    assert gate.inspect(ws) == []
    data["leads"][0]["reason_code"] = "not_selected"
    save(ws, data)
    (ws / "report.md").write_text(f"Other roles: [IB Analyst]({video['url']})\n")
    assert "not_a_posting" in " ".join(gate.inspect(ws))


def test_a_relevant_lead_left_out_must_stay_visible_in_the_report(tmp_path):
    ws, data = build(tmp_path)
    rows = [{"id": "job-1001", "title": "IB Analyst", "url": "https://example.com/jobs/job-1001"}]
    ref = capture(ws, rows)
    close(ws, data, ref)
    data["leads"] = [{"site": "employer", "source_id": "job-1001", "status": "excluded",
                      "reason_code": "not_selected", "reason": "Lower priority than retained roles",
                      "evidence": ref}]
    save(ws, data)
    assert "not_selected" in gate.inspect(ws)[0]
    (ws / "report.md").write_text("Other relevant roles: https://example.com/jobs/job-1001\n")
    assert gate.inspect(ws) == []


# 2026-09-19 review: user-recovery.md resumes a stopped search in a new linked
# round. These pin the order that references/user-recovery.md now documents.
def resume_round(tmp_path, register_first):
    owner, data = build(tmp_path)
    capture(owner, [], classification="platform_limit")  # human verification stop
    resume = tmp_path / "search-resume-1"
    (resume / "raw").mkdir(parents=True)
    (resume / "shortlist.yaml").write_text("rows: []\n")
    rounds = [".", "../search-resume-1"]
    (owner / "collection.yaml").write_text(yaml.safe_dump(
        {"rounds": [{"workspace": r} for r in rounds]}))
    if not register_first:
        ref = capture(resume, [])
    data["plan"]["rounds"] = rounds
    save(owner, data)
    gate.record_plan(owner)
    if register_first:
        ref = capture(resume, [])
    else:  # the controlled chronology of a read made before registration
        records = journal._records(resume)
        records[-1]["ts"] = "2000-01-01T00:00:00Z"
        (resume / "journal.jsonl").write_text("\n".join(json.dumps(r) for r in records) + "\n")
    close(owner, data, {**ref, "workspace": "../search-resume-1"})
    return owner


def test_a_resume_round_registered_at_the_owner_before_reading_completes(tmp_path):
    assert gate.inspect(resume_round(tmp_path, register_first=True)) == []


def test_a_resume_round_read_before_registration_cannot_complete(tmp_path):
    assert "read before" in gate.inspect(resume_round(tmp_path, register_first=False))[0]


# 2026-09-19 adversarial pass on the fixes above.
SOGOU = "https://weixin.sogou.com/link?url=dn9a_{}&type=2&query=%E6%A0%A1%E6%8B%9B"


@pytest.mark.parametrize("template", [SOGOU, "https://mp.weixin.qq.com/s?mid={}&idx=1"])
def test_wechat_search_links_stay_distinct_leads(tmp_path, template):
    # opencli weixin search returns weixin.sogou.com/link?url=... for every
    # article; a path word such as "link" is not a posting id.
    ws, data = build_for(tmp_path, "weixin")
    rows = [{"title": t, "url": template.format(x), "summary": s}
            for t, x, s in [("行业评论", "AAA111", "行业分析"), ("2027校招公告", "BBB222", "招聘"),
                            ("校招补录", "CCC333", "补录")]]
    ref = capture(ws, rows, site="weixin")
    close(ws, data, ref)
    data["leads"] = [{"site": "weixin", "source_id": rows[0]["url"], "status": "excluded",
                      "reason_code": "not_a_posting", "reason": "Industry commentary",
                      "evidence": {**ref, "quote": "行业分析"}}]
    save(ws, data)
    pending = " ".join(gate.inspect(ws))
    assert "BBB222" in pending and "CCC333" in pending


def test_not_selected_lead_is_visible_through_its_clean_posting_link(tmp_path):
    ws, data = build_for(tmp_path, "51job")
    row = {"jobId": "171782851", "title": "算法工程师", "location": "北京",
           "url": "https://jobs.51job.com/beijing/171782851.html?s=sou_sou_soulb&t=0_0"}
    ref = capture(ws, [row], site="51job")
    close(ws, data, {**ref, "quote": "算法工程师"})
    data["leads"] = [{"site": "51job", "source_id": "171782851", "status": "excluded",
                      "reason_code": "not_selected", "reason": "Lower priority",
                      "evidence": {**ref, "quote": "北京"}}]
    save(ws, data)
    (ws / "report.md").write_text("其他相关岗位：[算法工程师](https://jobs.51job.com/beijing/171782851.html)\n")
    assert gate.inspect(ws) == []


def test_boss_security_id_is_an_identity_spelling(tmp_path):
    ws, data = build_for(tmp_path, "boss")
    no_url = {**BOSS_ROW, "url": ""}
    ref = capture(ws, [BOSS_ROW, {**no_url, "name": "Second Role", "security_id": "SECOND-security-99"}],
                  site="boss")
    close(ws, data, {**ref, "quote": "MRI Research Scientist"})
    assert "boss/SECOND-security-99" in " ".join(gate.inspect(ws))
    (ws / "shortlist.yaml").write_text(yaml.safe_dump({"rows": [
        {"source_site": "boss", "source_id": BOSS_ROW["security_id"], "id": "boss-a"},
        {"source_site": "boss", "source_id": "SECOND-security-99", "id": "boss-b"}]}))
    assert gate.inspect(ws) == []


def test_a_round_stopped_before_shortlisting_is_not_listed_on_resume(tmp_path):
    # The stopped round has no shortlist; only the new round is delivered. The
    # owner's own captures are still checked, so nothing it read can vanish.
    owner, data = build(tmp_path)
    (owner / "shortlist.yaml").unlink()
    capture(owner, [], classification="platform_limit")
    resume = tmp_path / "search-resume-1"
    (resume / "raw").mkdir(parents=True)
    (resume / "shortlist.yaml").write_text("rows: []\n")
    (owner / "collection.yaml").write_text(yaml.safe_dump({"rounds": [{"workspace": "../search-resume-1"}]}))
    data["plan"]["rounds"] = ["../search-resume-1"]
    save(owner, data)
    gate.record_plan(owner)
    ref = capture(resume, [])
    close(owner, data, {**ref, "workspace": "../search-resume-1"})
    assert gate.inspect(owner) == []


# 2026-09-19 second adversarial pass: a dated or categorised path must not
# become the posting identity, and a slug id must match what a shortlist records.
def test_dated_url_paths_do_not_merge_two_postings(tmp_path):
    ws, data = build_for(tmp_path, "employer")
    rows = [{"title": "AI Engineer", "url": "https://werk.example.nl/vacatures/2026/ai-engineer"},
            {"title": "MRI Reconstruction Engineer",
             "url": "https://werk.example.nl/vacatures/2026/mri-reconstruction-engineer"}]
    ref = capture(ws, rows)
    close(ws, data, {**ref, "quote": "AI Engineer"})
    data["leads"] = [{"site": "employer", "source_id": "ai-engineer", "status": "excluded",
                      "reason_code": "wrong_role", "reason": "Not reconstruction",
                      "evidence": {**ref, "quote": "AI Engineer"}}]
    save(ws, data)
    assert "mri-reconstruction-engineer" in " ".join(gate.inspect(ws))


@pytest.mark.parametrize("url,source_id", [
    ("https://www.shixiseng.com/intern/inn_xkbzvqfrmlaw", "inn_xkbzvqfrmlaw"),
    ("https://acme.wd3.myworkdayjobs.com/en-US/careers/job/Amsterdam/AI-Engineer_R12345", "R12345"),
    ("https://boards.greenhouse.io/acme/jobs/4567890", "4567890"),
])
def test_a_slug_or_suffix_id_retains_its_shortlist_row(tmp_path, url, source_id):
    ws, data = build_for(tmp_path, "employer")
    ref = capture(ws, [{"title": "Engineer", "url": url}])
    close(ws, data, {**ref, "quote": "Engineer"})
    (ws / "shortlist.yaml").write_text(yaml.safe_dump({"rows": [
        {"source_site": "employer", "source_id": source_id, "id": f"employer-{source_id}"}]}))
    assert gate.inspect(ws) == []


def test_not_selected_visibility_ignores_a_tracking_query(tmp_path):
    ws, data = build_for(tmp_path, "employer")
    row = {"title": "MRI Engineer", "location": "Best",
           "url": "https://www.philips.com/careers/job/mri-engineer?src=linkedin"}
    ref = capture(ws, [row])
    close(ws, data, {**ref, "quote": "MRI Engineer"})
    data["leads"] = [{"site": "employer", "source_id": "mri-engineer", "status": "excluded",
                      "reason_code": "not_selected", "reason": "Lower priority",
                      "evidence": {**ref, "quote": "Best"}}]
    save(ws, data)
    (ws / "report.md").write_text("Other roles: https://www.philips.com/careers/job/mri-engineer\n")
    assert gate.inspect(ws) == []


@pytest.mark.parametrize('same_lead', [True, False])
def test_failed_redirected_detail_is_bound_to_its_requested_lead(tmp_path, same_lead):
    import record_browser_capture as browser
    ws, data = build(tmp_path)
    requested = 'https://search.example/link?url=article123'
    ref = capture(ws, [{'id': requested, 'title': 'IB Analyst openings', 'url': requested}])
    close(ws, data, ref)
    snapshot = ws / 'raw/employer-detail.json'
    rows_file = ws / 'raw/employer-detail-rows.json'
    reason = 'Publisher account removed; article unavailable.'
    snapshot.write_text(json.dumps({
        'requested_url': requested if same_lead else 'https://search.example/link?url=other',
        'url': 'https://publisher.example/s?signature=actual-redirect',
        'retrieved_at': '2099-01-01T00:00:00Z', 'text': reason,
        'links': [], 'http_status': 200, 'load_timed_out': True,
    }))
    rows_file.write_text('[]')
    assert browser.main(['--workspace', str(ws), '--site', 'employer',
        '--snapshot-file', str(snapshot), '--rows-file', str(rows_file),
        '--fallback-reason', 'unsupported_extraction', '--command', 'detail']) == 0
    data['leads'] = [{'site': 'employer', 'source_id': requested, 'status': 'blocked',
        'reason': reason, 'evidence': {'file': snapshot.relative_to(ws).as_posix(),
            'sha256': journal.sha256_file(snapshot), 'quote': reason}}]
    save(ws, data)
    (ws / 'report.md').write_text(reason)
    findings = gate.inspect(ws)
    assert findings == [] if same_lead else 'does not identify this blocked lead' in ' '.join(findings)


@pytest.mark.parametrize("reason,notice", [
    ("closed", "No longer accepting applications"),
    ("upfront_payment", "Applicants must pay a training fee before starting."),
])
def test_unusable_posting_stays_in_research_only(tmp_path, reason, notice):
    ws, data = build(tmp_path)
    url = "https://example.test/jobs/analyst-1001"
    ref = capture(ws, [{"title": "IB Analyst", "description": notice, "url": url + "?utm_source=jobs"}])
    close(ws, data, ref)
    data["leads"] = [{"site": "employer", "source_id": "analyst-1001", "status": "excluded",
                      "reason_code": reason, "reason": notice, "evidence": {**ref, "quote": notice}}]
    save(ws, data)
    (ws / "report.md").write_text("[Other employer](https://other.test/jobs/analyst-1001)")
    assert gate.inspect(ws) == []
    (ws / "report.md").write_text(f"[Apply here]({url})")
    assert "excluded posting" in gate.inspect(ws)[0]


@pytest.mark.parametrize("site,job,captured,alternate", [
    ("linkedin", "4495115921",
     "https://www.linkedin.com/jobs/search-results/?currentJobId=4495115921&keywords=PM",
     "https://www.linkedin.com/jobs/view/4495115921/"),
    ("51job", "171782851", "https://jobs.51job.com/beijing/171782851.html?s=sou_sou_soulb&t=0_0",
     "https://jobs.51job.com/beijing/171782851.html"),
])
def test_summary_and_exclusions_recognise_the_same_posting(tmp_path, site, job, captured, alternate):
    ws, data = build_for(tmp_path, site)
    ref = capture(ws, [{"title": "Analyst", "company": "Acme", "url": captured}], site=site)
    close(ws, data, ref)
    lead = {"site": site, "source_id": job, "status": "excluded", "reason_code": "not_selected",
            "reason": "Outside the comparison", "evidence": ref}
    data["leads"] = [lead]
    save(ws, data)
    report = ws / "report.md"
    report.write_text(f"[Analyst]({alternate})")
    assert gate.inspect(ws) == []
    for hidden in (f"<!-- [Analyst]({alternate}) -->", f"[{alternate}](https://other.test/jobs/{job})",
                   f"[Another board](https://other.test/jobs/{job})"):
        report.write_text(hidden)
        assert "not_selected" in " ".join(gate.inspect(ws))
    for reason in ("closed", "upfront_payment"):
        lead["reason_code"] = reason
        save(ws, data)
        report.write_text(f"[Analyst]({alternate})")
        assert "excluded posting" in " ".join(gate.inspect(ws))
        report.write_text(f"[Unrelated](https://other.test/jobs/{job})")
        assert gate.inspect(ws) == []


@pytest.mark.parametrize("excluded", ["closed", "upfront_payment"])
@pytest.mark.parametrize("url,shared", [
    ("https://mp.weixin.qq.com/s/campus2026", True),
    ("https://www.linkedin.com/jobs/view/123456", False),
])
def test_shared_notice_can_link_to_an_open_summary_but_not_the_excluded_role(tmp_path, excluded, url, shared):
    ws, data = build(tmp_path)
    positions = [{"company": "Acme", "title": title, "source_id": source_id, "url": url}
                 for title, source_id in [("Analyst", "open1"), ("Product Manager", "closed2")]]
    ref = capture(ws, positions)
    close(ws, data, ref)
    data["leads"] = [{"site": "employer", "source_id": row["source_id"], "status": "excluded",
                      "reason_code": reason, "reason": "Reviewed the campus notice.",
                      "evidence": {**ref, "quote": row["title"]}}
                     for row, reason in zip(positions, ["not_selected", excluded])]
    report = ws / "report.md"
    for order in (data["leads"], data["leads"][::-1]):
        data["leads"] = order
        save(ws, data)
        report.write_text(f"| Company | Job posting |\n|---|---|\n| Acme | [Analyst]({url}) |")
        findings = gate.inspect(ws)
        assert findings == [] if shared else "excluded posting" in " ".join(findings)
        report.write_text(report.read_text().replace("Analyst", "Product Manager"))
        assert gate.inspect(ws)
        report.write_text(f"[Campus jobs]({url})")
        assert "excluded posting" in " ".join(gate.inspect(ws))


def test_same_year_or_shared_path_does_not_show_another_summary(tmp_path):
    ws, data = build(tmp_path)
    url = "https://jobs.example.org/2026/analyst"
    ref = capture(ws, [{"title": "Analyst", "url": url}])
    close(ws, data, ref)
    data["leads"] = [{"site": "employer", "source_id": "analyst", "status": "excluded",
                      "reason_code": "not_selected", "reason": "Lower priority", "evidence": ref}]
    save(ws, data)
    (ws / "report.md").write_text("[Designer](https://jobs.example.org/2026/designer)")
    assert "not_selected" in " ".join(gate.inspect(ws))
