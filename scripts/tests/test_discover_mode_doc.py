"""The mode file is layer 1.5: loaded unconditionally on entering discover.

These assertions are its backstop. Every row field a gate requires, every verdict
string, every disclosure label and every script name must be findable here,
because a mode file that drifts from the gates fails silently — the run just
produces a shortlist the gate then rejects for a reason the mode never mentioned.
"""
from skill_docs import read_guidance, skill_context
import pathlib

import check_opencli_result as coc
import check_shortlist as cs
import report_locales

REPO = pathlib.Path(__file__).resolve().parents[2]
MODE = REPO / "modes" / "discover.md"
# Where discover.md sends a Japanese, Korean or Spanish shortlist before it is
# written, and where it sends the run once a gate reports a finding. Literals
# that moved there are pinned there; the routes are pinned in the mode file.
LOCALIZATION = REPO / "references" / "report-localization.md"
FINDING_CODES = REPO / "references" / "discover" / "finding-codes.md"
OWN_LANGS = ("zh", "en")
ROUTED_LANGS = ("ja", "ko", "es", "nl", "de", "fr")


def text():
    return MODE.read_text(encoding="utf-8")


def gate_text(lang, key):
    value = report_locales.GATE_TEXT[lang][key]
    return (value,) if isinstance(value, str) else tuple(value)


def test_every_row_field_the_gate_requires_is_defined_here():
    body = text()
    for field in cs.REQUIRED_ROW_FIELDS:
        assert field in body, f"row field {field!r} is defined nowhere"


def test_every_enum_value_the_gate_accepts_is_listed_here():
    body = text()
    for value in (cs.EXTRACTION_METHODS + cs.QUALITIES + cs.VERIFICATIONS):
        assert value in body, f"enum value {value!r} is listed nowhere"


def test_all_five_verdicts_and_the_provisional_rule_are_present():
    body = text()
    for verdict in cs.VERDICTS:
        assert verdict in body
    assert "provisional: true" in body
    assert "assess 一律重算" in body


def test_only_the_top_three_verdicts_may_get_a_detail_fetch():
    body = text()
    for verdict in cs.TOP_THREE:
        assert verdict in body
    assert "未取详情" in body


def test_the_disclosure_block_ships_prefilled_with_no():
    body = text()
    localization = LOCALIZATION.read_text(encoding="utf-8")
    # Every label the gate accepts is taught somewhere the run is sent: zh/en in
    # the mode file, ja/ko/es in the language contract it routes to.
    assert {lang for lang in OWN_LANGS + ROUTED_LANGS} == set(report_locales.LANGUAGES)
    for label in (label for pair in cs.DISCLOSURE_LABELS for label in pair):
        assert label in body or label in localization, f"disclosure label {label!r} missing"
    for lang in OWN_LANGS:
        for label in gate_text(lang, "disclosure"):
            assert label in body, f"{lang} disclosure label {label!r} missing from discover.md"
    for lang in ROUTED_LANGS:
        for label in gate_text(lang, "disclosure"):
            assert label in localization, (
                f"{lang} disclosure label {label!r} missing from report-localization.md")
    # Pre-filled in BOTH spellings. Pairing the labels and leaving this
    # assertion on the three Chinese ones would ship the English half of the
    # block without the one backstop that makes it worth having: an answer that
    # is already 否/no can only become 是/yes by an active overwrite, never by an
    # omission, and only if something checks that it was not left blank.
    for label, answer in (("收到限制信号后重试：", "否"),
                          ("绕过任何平台控制：", "否"),
                          ("取得真实岗位：", "否"),
                          ("Retried after a stop signal:", "no"),
                          ("Bypassed any platform control:", "no"),
                          ("Obtained real postings:", "no")):
        line = next(l for l in body.splitlines() if label in l)
        assert line.split(label, 1)[1].strip() == answer, (
            f"{label!r} must ship pre-filled as {answer!r} so concealment is an "
            "active overwrite, not an omission")


def test_the_three_auth_states_are_distinguished():
    body = text()
    for state in ("logged_in", "not_logged_in", "unknown", "no_auth_adapter"):
        assert state in body
    assert "EMPTY STRING" in body
    assert "--full" in body


def test_every_classification_the_wrapper_can_return_has_an_action():
    body = text()
    for classification in coc.CLASSIFICATIONS:
        assert classification in body


def test_bilingual_query_generation_is_required_with_its_reason():
    assert "English-only keywords miss local-language postings" in text()


def test_the_exit_code_rule_is_restated_here():
    body = text()
    assert "Read the exit code before interpreting empty output." in body
    assert "JSON.parse(stdout || '[]')" in body


def test_the_no_fabrication_rule_is_restated_at_why_matched():
    # spec §8: the fence is repeated in exactly three places, and the
    # shortlist's why_matched field is one of them.
    #
    # Anchored on the DEFINITION, not on the first mention of the word. The
    # first mention is Step 0's "Write how, per row, in `why_matched`", and a
    # window measured from there is satisfied by the unrelated "Never pad the
    # count." two paragraphs later — so the earlier version of this test passed
    # with the entire fence paragraph deleted.
    body = text()
    anchor = "**`why_matched` is one of exactly three places"
    index = body.find(anchor)
    assert index != -1, "the why_matched fence paragraph is gone"
    window = body[index:index + 700]
    assert "**Never** write a reason that the card does not support" in window
    assert "borrow a requirement from a JD you have not fetched" in window


def test_every_script_and_reference_this_mode_uses_is_named():
    body = text()
    for name in ("scripts/enter_mode.py", "scripts/check_opencli_result.py",
                 "scripts/check_no_write.py", "scripts/snapshot_profile.py",
                 "scripts/check_candidate_match.py", "scripts/check_shortlist.py",
                 "scripts/paths.py", "references/discovery-sources.md",
                 "references/source-policy.md", "references/candidate-matching.md",
                 "references/risk-control-signals.yaml"):
        assert name in body, f"{name} is not named in the self-check list"


def test_the_platform_limit_stop_rule_is_absolute():
    body = text()
    stop_row = next(line for line in body.splitlines()
                    if line.startswith("| `platform_limit` |"))
    assert "Stop immediately: no retry, parameter changes or bypass." in stop_row


def test_the_finding_codes_an_operator_must_react_to_are_explained():
    """The finding table is read when a gate fires, so it lives in its own
    reference; the mode file must still route there and keep the repair rules a
    run has to know before any gate fires."""
    codes = FINDING_CODES.read_text(encoding="utf-8")
    for code in ("SOURCE_ID_NOT_IN_RAW", "RAW_TEXT_NOT_IN_RAW", "NO_RAW_TEXT",
                 "BAD_ROW_ID", "SOURCE_REPORT_RAW_PATH",
                 "WARN_ROW_OUTSIDE_BRIEF_MARKET", "EMPTY_RESULT_UNSUPPORTED",
                 "DETAIL_FETCH_OUT_OF_BAND", "DEGRADED_WITHOUT_DISCLOSURE",
                 "WRITE_COMMAND", "UNKNOWN_ACCESS"):
        row = next((line for line in codes.splitlines()
                    if line.startswith("| `") and f"`{code}`" in line.split("|")[1]), None)
        assert row, f"{code} has no row in {FINDING_CODES.name}"
        assert row.rstrip().endswith("|") and len(row.split("|")) >= 5, row
    body = text()
    assert "references/discover/finding-codes.md" in body
    assert "When a gate reports a finding" in body
    step10 = body[body.index("## Step 10"):body.index("## Hand the artifacts over")]
    assert "references/discover/finding-codes.md" in step10
    # The rules a repair must follow, known before the first finding arrives.
    flat_step10 = " ".join(step10.split())
    assert "never edit either to reconcile a finding" in flat_step10
    assert "the receipts are right" in flat_step10
    assert "Deleting a row means deleting it from both files." in flat_step10


def test_the_on_demand_discover_references_are_reachable_where_they_are_needed():
    """Moving text out of the mode file only helps if the run is sent to it at
    the moment it applies: the finding table when a gate fires, the multi-posting
    report rules when report.md is written. read_guidance fails if SKILL.md has
    no route to the file at all."""
    codes = read_guidance("references/discover/finding-codes.md")
    assert "| `NOT_A_LISTING_SOURCE` |" in codes
    report = read_guidance("references/discover/multi-posting-report.md")
    for rule in ("Group the job directory by hiring company",
                 "Exclude confirmed closed postings from the entire",
                 "Keep job identities consistent across the priority table"):
        assert rule in report, rule
    body = text()
    handover = body[body.index("## Hand the artifacts over"):]
    assert "references/discover/multi-posting-report.md" in handover
    assert "references/discover/multi-posting-report.md" in read_guidance(
        "references/report-writing.md")


def test_the_row_id_format_and_the_raw_text_anchor_are_both_stated():
    # The gate requires three anchors and the mode file defines all three, or a
    # run produces rows its own gate rejects for a reason nobody wrote down.
    body = text()
    assert "<site>-<source_id>" in body
    assert "raw/<site>-*.json" in body
    # And the reason `title` is NOT one of them, because step 6 normalises it.
    assert "not the anchored field" in body


def test_the_indeed_us_site_restriction_is_stated_before_the_first_call():
    # Measured 2026-08-16: `--location "London"` returns Columbus, Ohio with
    # exit 0. An empty shortlist has no rows for the gate to warn about, so this
    # paragraph is the only backstop on the false-empty branch — and it has to
    # arrive before Step 4 runs the search. The mode file states the rule (a US
    # gazetteer, wrong-country rows that still exit 0 and classify ok), not the
    # incident.
    body = text()
    flat_body = " ".join(body.split())
    assert "US site" in body
    rule = ("resolves `--location` against a US gazetteer, so a non-US city silently "
            "returns US rows with exit 0 and `classification: ok`")
    assert rule in flat_body
    assert body.index("US site") < body.index("## Step 4"), (
        "the restriction has to be read before the search, not after it")
    assert flat_body.index(rule) < flat_body.index("## Step 4")


def test_the_raw_files_path_convention_is_pinned_to_one_spelling():
    body = text()
    assert "`raw/` prefix" in body
    assert "SOURCE_REPORT_RAW_PATH" in body


def test_the_workspace_path_shape_is_load_bearing_and_stated():
    body = text()
    assert "searches/<YYYY-MM-DD>-<slug>" in body
    assert "raw/<site>-<n>.json" in body
    # R4: the spine paths are resolved through scripts/paths.py, never
    # rebuilt by hand, so the resume-an-unfinished-run lookup keeps working.
    assert "paths.search_dir(" in body
    assert "paths.search_prefs(" in body


def test_the_mode_entry_command_is_the_first_thing_the_file_asks_for():
    # Layer 1.5's second backstop (spec §4.2): the gate requires a field only
    # this file defines, AND journal.jsonl records this file's content hash.
    # Without the second half, "loaded unconditionally" is a hope.
    body = text()
    assert "scripts/enter_mode.py --workspace <ws> --mode discover" in body
    assert "NO_MODE_ENTRY" in body
    assert "MODE_FILE_CHANGED" in body
    entry = body.index("scripts/enter_mode.py")
    for later in ("## Step 0", "opencli auth status"):
        assert body.index(later) > entry, (
            f"{later!r} comes before the mode-entry command; entry is step zero")


def test_the_search_preferences_schema_is_defined_here():
    # spec §4.3 puts search-preferences.yaml in the shared spine and §5.2 has
    # assess branch on it. discover owns writing it, so discover defines it —
    # a schema two modes read and no mode defines is a schema that drifts.
    body = text()
    assert "search-preferences.yaml" in body
    for field in ("target_market", "locations", "seniority", "work_models",
                  "languages", "salary_floor", "avoid", "experience_track"):
        assert field in body, f"search-preferences field {field!r} is defined nowhere"
    assert "cn / nl / de / uk / us / other" in body
    assert "asked, never inferred" in body


def test_the_effort_vocabulary_is_defined_here():
    body = text()
    for value in cs.EFFORT:
        assert value in body, f"effort value {value!r} is listed nowhere"
    assert "order by effort" in body.lower()


def test_insufficient_evidence_is_never_a_shortlist_row():
    # A refusal state is not a listing. check_shortlist.VERDICTS is the five
    # levels, so a row carrying it fires BAD_VERDICT — a mode file that asks
    # for one would be instructing an output its own gate rejects.
    body = text()
    assert "insufficient_evidence" in body          # it IS named…
    assert "dropped from the shortlist" in body     # …as a drop, not a row
    assert "the row is `insufficient_evidence`" not in body


def test_both_discover_stamps_are_required_in_the_rendered_markdown_too():
    body = text()
    localization = LOCALIZATION.read_text(encoding="utf-8")
    for spelling in cs.PROVISIONAL_STAMP + cs.DETAIL_PROVISIONAL_STAMP:
        assert spelling in body or spelling in localization, (
            f"provisional stamp {spelling!r} is defined nowhere")
    for key in ("provisional", "detail_provisional"):
        for lang in OWN_LANGS:
            for spelling in gate_text(lang, key):
                assert spelling in body, f"{lang} {key} stamp {spelling!r} missing from discover.md"
        for lang in ROUTED_LANGS:
            for spelling in gate_text(lang, key):
                assert spelling in localization, (
                    f"{lang} {key} stamp {spelling!r} missing from report-localization.md")
    assert "MD_MISSING_PROVISIONAL_STAMP" in body
    # And Step 7, where the stamp is chosen, sends a ja/ko/es round to them.
    step7 = body[body.index("## Step 7"):body.index("## Step 8")]
    assert "references/report-localization.md" in step7


def test_the_english_scaffolding_of_the_document_is_defined_here_too():
    # Pairing the two GATE literals and nothing else yields an English document
    # with Chinese furniture — worse than either language alone, because it reads
    # to the user as a bug and passes every check. The mode file is the only
    # place these section names and labels are defined, so it is the only place
    # the English spellings can come from.
    body = text()
    for anchor in ("§0 Sources and read quality", "§0.1 Trigger",
                   "§0.2 Disclosure", "no detail fetched",
                   "direction-level shortlist"):
        assert anchor in body, f"English scaffolding {anchor!r} is defined nowhere"
    # …and the Chinese originals are still here, because a mirror replaces
    # nothing.
    for anchor in ("§0 来源与读取质量", "§0.1 触发原因", "§0.2 披露", "未取详情",
                   "方向级 shortlist"):
        assert anchor in body, f"{anchor!r} was dropped rather than mirrored"


def test_the_language_rule_the_pairing_rests_on_is_written_down():
    # spec §10: 「CV 跟市场走；评估/shortlist/面试复盘跟用户走」. Without the rule
    # stated, the next reader sees seven paired literals and no reason for them.
    body = text()
    assert "the user's language" in body or "跟用户走" in body


# ---- region first, then platforms, then the login hand-off -----------------
#
# MEASURED 2026-09-06. A round opened by confirming a stored
# `search-preferences.yaml` whose `target_market` was `nl`, with the region
# bundled into a yes/no confirmation of eight other fields. The user wanted
# China. Every downstream decision — which adapters exist, which languages the
# queries run in, which convention table applies, whether the stored salary
# floor means anything — had to be redone.
#
# In the same round `boss` was reachable the whole time and the quick auth probe
# said `not_logged_in`. It held the three best-matched postings of the day and
# was one wrong probe away from never being searched.

def test_the_region_is_asked_before_the_trigger_reason_and_the_brief():
    """Order is the whole point: a region settled after brief.yaml is a region
    that already picked the adapters, the query languages and the caps."""
    t = text()
    assert "## Before Step 0" in t
    assert t.index("## Before Step 0") < t.index("## Step 0 — state the trigger reason")
    assert t.index("## Before Step 0") < t.index("brief.yaml — this round's reproducible basis")


def test_the_region_may_not_be_inferred_from_a_stored_preference():
    t = text()
    assert "Never infer it" in t
    for source in ("the language the user is typing in", "stored preference"):
        assert source in t, source


def test_a_region_in_a_different_market_re_asks_the_whole_preferences_file():
    """A EUR salary floor and 'roles requiring fluent Dutch' mean nothing in
    Shanghai, and the old file must be backed up rather than overwritten."""
    t = text()
    assert "re-ask the whole preferences file" in t
    assert "Back the old file up" in t


def test_the_platform_table_names_what_each_region_can_actually_use():
    t = text()
    for cell in ("51job", "boss", "linkedin", "indeed"):
        assert cell in t, cell
    # the one that silently answers a London search with Ohio
    assert "US gazetteer" in t
    assert "Middle East" in t and "United States" in t


def test_the_login_is_handed_to_the_user_and_never_run_here():
    t = text()
    assert "`opencli <site> login` is a **write** command" in t
    assert "never run here" in t
    assert "account risk is not zero" in t


def test_a_not_logged_in_probe_must_be_re_probed_before_it_is_believed():
    """The probe can be confidently wrong, which is worse than `unknown`: a quick
    probe once said `boss` was `not_logged_in` while the session was live."""
    flat_t = " ".join(text().split())
    assert "can report `not_logged_in` for a live session" in flat_t
    assert ("Before asking the user to log into a site the quick probe called "
            "`not_logged_in`, re-probe it with `opencli auth status --site <site> --full`"
            ) in flat_t


# ---- the cn-only employer-type preference ---------------------------------

def test_the_china_employer_type_preference_exists_with_its_four_values():
    """51job returns companyType and companySize on every card, so this is a
    preference that can be applied to real rows instead of guessed at."""
    t = text()
    assert "employer_types" in t
    for kind in ("大型私企", "中小型私企", "国企", "外企"):
        assert kind in t, kind
    assert "companyType" in t


def test_the_employer_type_is_a_lean_not_a_filter():
    """A row outside the chosen types is ranked lower, not dropped silently —
    dropping it would make the shortfall unexplainable."""
    t = text()
    assert "not a filter" in t
    assert "no preference" in t


# ---- the platform table may not invent adapter facts -----------------------
#
# I shipped one. The first version of this table said `nowcoder`, `maimai` and
# `1point3acres` "expose no job-search command". Verified against
# `opencli <site> --help`: nowcoder has search, jobs, referral, salary,
# experience and papers, and 1point3acres has search, forum, hot, latest and
# digest. Only maimai was right.
#
# `references/discovery-sources.md` already held the accurate, nuanced version --
# nowcoder is "an interview-experience (面经) source, not a job source" -- so the
# table had duplicated a source of truth and corrupted it in the copy. The cost
# lands on exactly the user the claim is about: told that nowcoder has no job
# search, a Chinese 校招 round skips the site most relevant to it.

import re as _re

SOURCES = REPO / "references" / "discovery-sources.md"


def registered_sites():
    return set(_re.findall(r"^  ([a-z0-9_]+):$",
                           SOURCES.read_text(encoding="utf-8"), _re.M))


def test_every_adapter_the_table_names_is_registered_in_discovery_sources():
    """The table may name adapters; it may not introduce them."""
    named = set(_re.findall(r"`([a-z0-9_]+)`", text())) & (
        registered_sites() | {"nowcoder", "maimai", "1point3acres", "upwork"})
    missing = sorted(named - registered_sites())
    assert not missing, f"named in discover.md but not registered: {missing}"


def flat():
    """The file with its line wrapping removed.

    Assertions about prose must not depend on where a paragraph happens to wrap;
    the first version of this test failed on a correct file for that reason.
    """
    return " ".join(text().split())


def test_the_table_corrects_the_claim_rather_than_repeating_it():
    """The wrong claim appears once, in quotes, as the thing NOT to say. What
    must be present is the correction, not the absence of the string."""
    f = flat()
    assert 'saying it has "no search command" is wrong' in f
    assert "`nowcoder` has a search command" in f


def test_the_two_sites_are_not_listed_as_unusable():
    """The failure was structural: they sat in a 'not usable' column. The column
    now covers job LISTINGS only, and neither site is in it."""
    f = flat()
    row = f[f.index("| China |"):f.index("| Netherlands")]
    assert "nowcoder" not in row and "1point3acres" not in row, row


def test_the_reason_a_forum_is_not_a_listing_source_is_given():
    """"Not a job source" has to carry its reason, or the next editor promotes
    it back into the listings column."""
    t = text()
    assert "面经" in t
    assert "source_id" in t and "forum thread is not a posting" in t


def test_the_table_defers_to_discovery_sources_for_everything_else():
    t = text()
    assert "references/discovery-sources.md" in t
    assert "source of truth" in t


def test_a_european_round_is_not_left_with_linkedin_alone():
    """The table said "do not use: indeed" and stopped there, while the prose
    forty lines later said the restriction is the ADAPTER's, not Indeed's site.

    Measured 2026-09-20 on a live NL round: one of three directions was lost to
    LinkedIn navigation refusals, two of ten descriptions never loaded, and the
    delivered report had to say only one source was searched. A reader who
    follows the table never reaches the country-site paragraph, so the table is
    where the second route has to appear.
    """
    body = text()
    table = body[body.index("| region |"):body.index("**A site being absent")]
    europe = next(line for line in table.splitlines() if "rest of Europe" in line)
    columns = [cell.strip() for cell in europe.split("|")]
    assert columns[2] != "—", (
        "the no-login column for Europe is the hole: LinkedIn alone makes every "
        "European round single-sourced and login-dependent")
    assert "country site" in europe, europe
    # Named, so a round does not have to fetch a directory mid-search.
    for domain in ("nl.indeed.com", "de.indeed.com", "uk.indeed.com"):
        assert domain in body, domain
    # And the reason it may still fail, so a 403 is never read as "no jobs here".
    assert "bot-block" in body or "Cloudflare" in body


def test_the_country_site_route_is_not_the_us_only_adapter():
    """Naming the country sites must not invite feeding them to `opencli indeed`,
    whose origin is hardcoded to www.indeed.com."""
    body = text()
    assert "US gazetteer" in body          # the adapter restriction survives
    assert "diagnosed browser" in body or "browser route" in body


def test_skill_md_and_the_region_table_agree_about_indeed():
    """Two files carried the same routing advice and only one was updated.

    SKILL.md still said "for a uk/nl/de market, prefer linkedin" after the
    region table had opened the country-site route, so whichever file a round
    happened to read decided whether Europe had one source or two.
    """
    skill = skill_context()
    assert "prefer `linkedin` and record that `indeed`" not in skill
    assert "nl.indeed.com" in skill
    # and the adapter restriction is still stated in both places. Compare on
    # joined whitespace: SKILL.md wraps this very phrase across "US\ngazetteer",
    # which is the hazard test_the_trigger_sentence_survives_line_wrapping names.
    assert "US gazetteer" in " ".join(skill.split())
    assert "US gazetteer" in " ".join(text().split())
