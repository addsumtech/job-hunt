// Execute the shipped patch code with synthetic payloads, without a browser or
// npm installation. The upstream fixture retains the Apache-2.0 license in
// references/opencli-patches/LICENSE and is checked against the manifest hash.
const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const { createHash } = require('node:crypto');
const manifest = JSON.parse(fs.readFileSync(path.join(__dirname, '../../references/opencli-patches/1.8.7.json'), 'utf8'));
const entry = name => manifest.files.find(item => item.path === name);
const digest = value => createHash('sha256').update(value).digest('hex');
const changed = (name, anchor) => entry(name).replacements.find(item => item.old.includes(anchor)).new;

function patched(name, source) {
    const patch = entry(name);
    assert.equal(digest(source), patch.base_sha256);
    for (const { old, new: replacement } of patch.replacements) {
        assert.equal(source.split(old).length - 1, 1);
        source = source.replace(old, replacement);
    }
    assert.equal(digest(source), patch.patched_sha256);
    return source;
}

function loadAdapter(source, extra = {}) {
    let config;
    const context = {
        cli(value) { config = value; }, Strategy: { COOKIE: 'cookie', PUBLIC: 'public' },
        URL, URLSearchParams, ArgumentError: Error, CommandExecutionError: Error,
        normalizeWhitespace: value => String(value || '').replace(/\s+/g, ' ').trim(),
        normalizeHttpUrl: value => value || '',
        assertSafeLinkedinUrl: value => value,
        unwrapEvaluateResult: value => value,
        assertLinkedInAuthenticated: async () => {}, ...extra,
    };
    source = source.replace(/^import[\s\S]*?from ['"][^'"]+['"];\s*/gm, '').replace('export const __test__', 'const __test__');
    const tests = vm.runInNewContext(source + '\n;typeof __test__ === "undefined" ? {} : __test__', context);
    return { config, tests };
}

const linkedinSource = patched('linkedin/job-detail.js', fs.readFileSync(path.join(__dirname, 'fixtures/opencli-1.8.7-linkedin-job-detail.js.txt'), 'utf8'));
const linkedin = extra => loadAdapter(linkedinSource, extra);
const detailSource = patched('nowcoder/detail.js', entry('nowcoder/detail.js').replacements[0].old);
const nowcoder = loadAdapter(detailSource).config;
const numericId = '935872347918069760';
const job51Utils = patched('51job/utils.js', fs.readFileSync(path.join(__dirname, 'fixtures/opencli-1.8.7-51job-utils.js.txt'), 'utf8'));
const job51Search = patched('51job/search.js', fs.readFileSync(path.join(__dirname, 'fixtures/opencli-1.8.7-51job-search.js.txt'), 'utf8'));
class CliError extends Error { constructor(code, message) { super(message); this.code = code; } }
const job51 = vm.runInNewContext(job51Utils.replace(/^import.*;$/gm, '').replace(/^export /gm, '') +
    ';({ SALARY_CODES, WORKYEAR_CODES, DEGREE_CODES, COMPANY_TYPE_CODES, COMPANY_SIZE_CODES, SORT_CODES, resolveCode, resolveCity, buildSearchUrl, mapJobItem, requirePage, WE_ORIGIN, SEARCH_COLUMNS })', {CliError, URL, URLSearchParams});

test('51job filters match the dictionaries bound to the actual search UI', () => {
    const captured = JSON.parse(fs.readFileSync(path.join(__dirname, 'fixtures/51job-search-enums-20261011.json'), 'utf8'));
    const tables = {d_search_cottype:'COMPANY_TYPE_CODES', d_search_companysize:'COMPANY_SIZE_CODES',
        d_search_degreefrom:'DEGREE_CODES', d_search_workyear:'WORKYEAR_CODES', d_search_providesalary:'SALARY_CODES'};
    for (const [name, table] of Object.entries(tables)) {
        for (const {code, value} of captured.dictionaries[name]) {
            assert.equal(job51.resolveCode(value, job51[table]), code, value);
            assert.equal(job51.resolveCode(code, job51[table]), code, value);
        }
    }
    assert.equal(job51.resolveCode('国企', job51.COMPANY_TYPE_CODES), '04');
    assert.equal(job51.resolveCode('合资', job51.COMPANY_TYPE_CODES), '03');
    for (const [value, table] of [['外资', 'COMPANY_TYPE_CODES'], ['1年以下', 'WORKYEAR_CODES'],
        ['5-7年', 'WORKYEAR_CODES'], ['3-5万', 'SALARY_CODES'], ['2-3千', 'SALARY_CODES'], ['未知', 'DEGREE_CODES']]) {
        assert.throws(() => job51.resolveCode(value, job51[table]), /Unknown or ambiguous/);
    }
    assert.equal(job51.resolveCode('', job51.COMPANY_TYPE_CODES), '');
});

test('51job sends corrected filter codes and rejects mislabeled state-owned results', async () => {
    let requested;
    const adapter = type => loadAdapter(job51Search, {...job51, CliError,
        pageFetchJson: async (page, url) => { requested = new URL(url); return {status:1, resultbody:{job:{items:[
            {jobId:'172537456', jobName:'行政文秘', companyTypeString:type}]}}}; }}).config;
    const page = {evaluate: async () => 'https://we.51job.com/pc/search'};
    const args = {keyword:'行政', area:'成都', companyType:'国企', experience:'3-5年', salary:'5万以上', limit:3};
    const rows = await adapter('国企').func(page, args);
    assert.equal(requested.searchParams.get('companyType'), '04');
    assert.equal(requested.searchParams.get('workYear'), '03');
    assert.equal(requested.searchParams.get('salary'), '12');
    assert.equal(rows[0].companyType, '国企');
    await assert.rejects(adapter('合资').func(page, args), /non-state-owned/);
    await assert.rejects(adapter('').func(page, args), /unlabeled/);
});
const uuid = '2bee096697104f1abc77998822334455';
const article = { title: 'A complete free article', content: '<p>' + 'Long paragraph. '.repeat(60) + '</p><p>THE END.</p>', createTime: 1791001355000, hasLook: true, showMessage: { showContent: true } };

async function readNowcoder(id, responses, calls = []) {
    const expression = nowcoder.pipeline.find(step => step.evaluate).evaluate.replace('${{ args.id | json }}', JSON.stringify(id));
    return vm.runInNewContext(expression, {
        URL,
        fetch: async url => {
            calls.push(url);
            const next = responses[calls.length - 1];
            assert.ok(next, 'Unexpected extra request');
            return { ok: next.status === undefined || next.status === 200, status: next.status || 200,
                statusText: 'test status', json: async () => {
                    if (next.nonJson) throw new SyntaxError('HTML response');
                    return next.body;
                } };
        },
    });
}

test('LinkedIn search encodes country commas and punctuation only inside values', () => {
    const source = changed('linkedin/search.js', 'function buildVoyagerSearchQuery');
    const { buildVoyagerUrl } = vm.runInNewContext(source + ';({buildVoyagerUrl})', { URLSearchParams });
    const url = buildVoyagerUrl({ keywords: 'C++ (R&D), team!', location: 'Shanghai, China',
        companyIds: ['1', '2'], experienceLevels: ['4'], jobTypes: ['F'], datePostedValues: ['r604800'], remoteTypes: ['3'] }, 10, 2);
    assert.match(url, /keywords:C%2B%2B%20%28R%26D%29%2C%20team%21/);
    assert.match(url, /location:Shanghai%2C%20China/);
    assert.match(url, /company:List\(1,2\),experience:List\(4\),jobType:List\(F\)/);
    assert.match(url, /JobSearchCardsCollection-221/);
    assert.match(url, /&start=10$/);
});

function extractInline(payloads) {
    const codes = payloads.map(included => ({ textContent: JSON.stringify({ included }) }));
    return vm.runInNewContext(linkedin().tests.buildExtractionScript(), {
        URL, location: new URL('https://www.linkedin.com/jobs/search/?currentJobId=123'),
        document: { body: { innerText: 'Search Jobs' }, querySelector: () => null,
            querySelectorAll: selector => selector === 'code[id^="bpr-guid-"]' ? codes : [] },
    });
}

test('LinkedIn joins the requested description across separate inline payloads', () => {
    const row = extractInline([
        [{ entityUrn: 'urn:li:fsd_jobPosting:999', description: { text: 'WRONG JOB' } },
            { jobPostingTitle: 'Other role', '*jobPosting': 'urn:li:fsd_jobPosting:999' }],
        [{ entityUrn: 'urn:li:fsd_jobPosting:123', description: { text: 'Responsibilities\n\nBuild systems.' } }],
        [{ jobPostingTitle: 'Requested role', '*jobPosting': 'urn:li:fsd_jobPosting:123', primaryDescription: { text: 'Example' } }],
    ]);
    assert.equal(row.title, 'Requested role');
    assert.equal(row.description, 'Responsibilities\n\nBuild systems.');
    assert.equal(linkedin().tests.normalizeDetail(row).description, row.description);
});

test('an unrelated inline job description cannot fill the requested empty detail', () => {
    const row = extractInline([
        [{ entityUrn: 'urn:li:fsd_jobPosting:999', description: { text: 'WRONG JOB' } }],
        [{ jobPostingTitle: 'Requested role', '*jobPosting': 'urn:li:fsd_jobPosting:123' }],
    ]);
    assert.equal(row.description, '');
    assert.throws(() => linkedin().tests.normalizeDetail(row), /description is empty/);
});

test('LinkedIn awaits delayed descriptions within a bounded attempt count', async () => {
    let reads = 0;
    const waits = [];
    const result = await linkedin().config.func({ goto: async () => {}, wait: async value => waits.push(value),
        evaluate: async () => ({ title: 'Engineer', description: ++reads === 3 ? 'Complete JD' : '' }) }, { 'job-url': 'https://www.linkedin.com/jobs/view/123/' });
    assert.equal(reads, 3);
    assert.equal(result[0].description, 'Complete JD');
    assert.deepEqual(waits, [4, 2, 2]);
});

test('LinkedIn rejects a persistently blank detail and stops immediately on an auth wall', async () => {
    let reads = 0;
    const page = { goto: async () => {}, wait: async () => {}, evaluate: async () => { reads++; return { title: 'Engineer', description: '' }; } };
    await assert.rejects(linkedin().config.func(page, { 'job-url': 'https://www.linkedin.com/jobs/view/123/' }), /description is empty/);
    assert.equal(reads, 6);
    reads = 0;
    await assert.rejects(linkedin({ assertLinkedInAuthenticated: async () => { throw new Error('login required'); } }).config.func(page,
        { 'job-url': 'https://www.linkedin.com/jobs/view/123/' }), /login required/);
    assert.equal(reads, 0);
});

test('Nowcoder reads numeric IDs and URLs without truncating body or losing createTime', async () => {
    for (const id of [numericId, 'https://www.nowcoder.com/discuss/' + numericId]) {
        const calls = [];
        const [row] = await readNowcoder(id, [{ body: { success: true, data: article } }], calls);
        assert.equal(calls.length, 1);
        assert.match(calls[0], /content-data\/detail\/935872347918069760$/);
        assert.ok(row.content.length > 500);
        assert.match(row.content, /\nTHE END\.$/);
        assert.equal(row.time, '2026-10-03T04:22:35');
        assert.equal(row.content_complete, true);
        assert.equal(row.content_access, 'full');
        assert.equal(row.url, 'https://www.nowcoder.com/discuss/' + numericId);
    }
});

test('Nowcoder keeps restricted previews explicitly incomplete', async () => {
    for (const access of [{ hasLook: false, blogZhuanlan: { id: 'column' } }, { showMessage: { showContent: false } }]) {
        const [row] = await readNowcoder(numericId, [{ body: { success: true, data: { ...article, ...access } } }]);
        assert.equal(row.content_complete, false);
        assert.equal(row.content_access, access.blogZhuanlan ? 'paid_preview' : 'restricted');
    }
});

test('Nowcoder uses moment UUIDs and only falls back after an explicit numeric not-found response', async () => {
    const calls = [];
    await readNowcoder(uuid, [{ body: { success: true, data: article } }], calls);
    assert.match(calls[0], new RegExp('moment-data/detail/' + uuid + '$'));
    const fallback = [];
    await readNowcoder(numericId, [{ body: { success: false, msg: '内容不存在' } }, { body: { success: true, data: article } }], fallback);
    assert.equal(fallback.length, 2);
    assert.match(fallback[1], /moment-data\/detail/);
});

test('Nowcoder preserves HTTP and API refusals without trying another endpoint', async () => {
    for (const response of [{ status: 401, body: { msg: 'Login required' } }, { status: 429, body: { msg: 'Rate limited' } }, { body: { success: false, msg: '请完成验证' } }]) {
        const calls = [];
        await assert.rejects(readNowcoder(numericId, [response], calls), /Login required|Rate limited|请完成验证/);
        assert.equal(calls.length, 1);
    }
    await assert.rejects(readNowcoder('https://example.com/discuss/' + numericId, []), /nowcoder.com post URL/);
    for (const status of [401, 429]) {
        const calls = [];
        await assert.rejects(readNowcoder(numericId, [{ status, nonJson: true }], calls), new RegExp('HTTP ' + status));
        assert.equal(calls.length, 1);
    }
});

test('Nowcoder post search reads flat and nested records and skips unrelated cards', async () => {
    const source = patched('nowcoder/search.js', fs.readFileSync(
        path.join(__dirname, 'fixtures/opencli-1.8.7-nowcoder-search.js.txt'), 'utf8'));
    const expression = loadAdapter(source).config.pipeline.find(step => step.evaluate).evaluate
        .replace('${{ args.query | json }}', '"产品经理"').replace('${{ args.type | json }}', '"post"')
        .replace('${{ args.limit }}', '5');
    const records = [
        { momentData: { uuid, title: '产品面经', content: '<em>面试</em>问题' } },
        { data: { contentData: { id: numericId, title: '长文' } } },
        { userBrief: { nickname: 'An unrelated card' } },
    ];
    const rows = await vm.runInNewContext(expression, {
        fetch: async () => ({ json: async () => ({ success: true, data: { records } }) }),
    });
    assert.deepEqual(Array.from(rows, row => row.id), [uuid, numericId]);
    assert.equal(rows[0].content, '面试问题');
});

test('recommendation, experience and search preserve the correct post identity', () => {
    const contentData = { id: numericId, uuid, title: 'Long article' };
    const recommendation = changed('nowcoder/recommend.js', 'item.momentData');
    const experience = changed('nowcoder/experience.js', 'item.contentData');
    assert.equal(vm.runInNewContext(recommendation, { item: { contentData } }), numericId);
    assert.equal(vm.runInNewContext(recommendation, { item: { longContentData: contentData } }), numericId);
    assert.equal(vm.runInNewContext(recommendation, { item: { momentData: { uuid } } }), uuid);
    assert.equal(vm.runInNewContext(experience, { item: { contentData } }), numericId);
    const search = changed('nowcoder/search.js', 'const uuid');
    assert.equal(vm.runInNewContext(search + ';uuid || id', { moment: {}, contentData, data: {} }), numericId);
    assert.equal(vm.runInNewContext(search + ';uuid || id', { moment: { uuid }, contentData: {}, data: {} }), uuid);
});

// A page whose "About the job" pane holds OTHER text than the requested job's.
// The search layout keeps one detail pane and swaps its contents, so a pane that
// has not caught up still answers readRenderedDescription().
function extractWithPane(payloads, { paneText = '', href = 'https://www.linkedin.com/jobs/search/?currentJobId=123',
    requestedId = '123' } = {}) {
    const codes = payloads.map(included => ({ textContent: JSON.stringify({ included }) }));
    const heading = { innerText: 'About the job', closest: () => ({ innerText: 'About the job ' + paneText }) };
    return vm.runInNewContext(linkedin().tests.buildExtractionScript(requestedId), {
        URL, location: new URL(href),
        document: {
            body: { innerText: 'Search Jobs' }, querySelector: () => null,
            querySelectorAll: selector => selector === 'code[id^="bpr-guid-"]' ? codes
                : selector === 'h1,h2,h3,h4' ? (paneText ? [heading] : []) : [],
        },
    });
}

test('LinkedIn uses the full job id at the end of a view URL, including a title slug', () => {
    const { normalizeJobUrl } = linkedin().tests;
    const base = 'https://www.linkedin.com/jobs/';
    const target = base + 'search/?currentJobId=123';
    assert.equal(normalizeJobUrl(base + 'view/lead-engineer-123/?currentJobId=999'), target);
    assert.equal(normalizeJobUrl(base + 'view/2026-graduate-123'), target);
    for (const suffix of ['view/123oops', 'search/?currentJobId=123oops', 'view/123/456']) {
        assert.throws(() => normalizeJobUrl(base + suffix), /job-url/);
    }
    const rows = [[{ jobPostingTitle: 'Engineer', '*jobPosting': 'urn:li:fsd_jobPosting:123' },
        { entityUrn: 'urn:li:fsd_jobPosting:123', description: { text: 'Full posting' } }]];
    const read = id => extractWithPane(rows, { href: base + 'view/lead-engineer-' + id + '/?currentJobId=123' });
    assert.equal(read('123').description, 'Full posting');
    assert.equal(read('999').landed_on, '999');
});

for (const [label, button, path, layout] of [
    ['About the job', '… more', '/jobs/view/123/', 'search-results/'],
    ['职位简介', '… 查看更多', '/jobs/view/ai-product-manager-123/', 'search-results'],
    ['Over de vacature', 'Meer weergeven', '/jobs/view/product-123', 'search-results/'],
    ['职位描述', '展开', '/jobs/view/123/', 'search/'],
]) {
    test('LinkedIn expands only the matching results pane: ' + label, () => {
        const link = { pathname: path, innerText: 'AI Product Manager' };
        const links = [link];
        const pane = {
            querySelectorAll: selector => selector === 'a[href*="/jobs/view/"]' ? links : [],
            querySelector: () => ({ innerText: 'Acme', href: 'https://www.linkedin.com/company/acme/' }),
            innerText: 'Acme\nAI Product Manager\nBeijing, China · 2 days ago',
        };
        let clicks = 0;
        const more = { innerText: button, click: () => clicks++ };
        const section = {
            parentElement: pane, innerText: label + '\nFirst line … ' + button.replace(/^… /, ''),
            querySelectorAll: selector => selector.includes('button') && !clicks ? [more] : [],
        };
        const heading = { innerText: label, parentElement: { parentElement: section } };
        const partial = { textContent: JSON.stringify({ included: [
            { jobPostingTitle: 'AI Product Manager', '*jobPosting': 'urn:li:fsd_jobPosting:123' },
        ] }) };
        const read = () => vm.runInNewContext(linkedin().tests.buildExtractionScript('123'), {
            URL, location: new URL('https://www.linkedin.com/jobs/' + layout + '?currentJobId=123'),
            document: { body: {}, querySelector: () => null,
                querySelectorAll: selector => selector === 'h2' ? [heading]
                    : label.startsWith('职位') && selector === 'code[id^="bpr-guid-"]' ? [partial] : [] },
        });
        links.push({ pathname: '/jobs/view/ai-product-manager-1230/' });
        assert.equal(read(), null);
        links.shift();
        assert.equal(read(), null);
        assert.equal(clicks, 0);
        links[0] = link;
        assert.equal(read().description, '');
        assert.equal(clicks, 1);
        assert.equal(read().description, '');
        section.innerText = label + '\nFirst line\nBonus qualifications';
        const row = read();
        assert.equal(row.title, link.innerText);
        assert.equal(row.company, 'Acme');
        assert.equal(row.location, 'Beijing, China');
        assert.equal(row.description, 'First line\nBonus qualifications');
    });
}

test('an unverified classic search pane cannot fill a top card without a posting record', () => {
    const topCard = { jobPostingTitle: 'Requested role', '*jobPosting': 'urn:li:fsd_jobPosting:123' };
    for (const payload of [[], [[topCard]]]) {
        const row = extractWithPane(payload, { paneText: 'DESCRIPTION OF A DIFFERENT JOB' });
        assert.ok(!row?.description);
        assert.throws(() => linkedin().tests.normalizeDetail(row));
    }
});

test('a stale detail pane cannot supply the requested job description', () => {
    // The requested job's top card is present but its description has not loaded.
    // The pane still shows the previously opened job. Measured 2026-10-08: the
    // old code returned that pane text as this job's description, and every
    // downstream provenance check passed it, because the quote really is in the
    // capture and the command line really names the requested id.
    const row = extractWithPane([
        [{ jobPostingTitle: 'Requested role', '*jobPosting': 'urn:li:fsd_jobPosting:123' }],
        [{ entityUrn: 'urn:li:fsd_jobPosting:123' }],
    ], { paneText: 'DESCRIPTION OF A DIFFERENT JOB' });
    assert.ok(!String(row?.description || '').includes('DIFFERENT JOB'),
        'the pane belongs to no verified job; it must not become this job description');
    assert.throws(() => linkedin().tests.normalizeDetail(row), /empty or still loading/);
});

test('a navigation that landed on another job is refused, not described', () => {
    // goto(123) can end on 999 after a redirect. The id was read from
    // location.href AFTER navigation, so every urn then matched 999 and the
    // wrong posting came back as a complete, valid detail.
    const row = extractWithPane([
        [{ entityUrn: 'urn:li:fsd_jobPosting:999', description: { text: 'JD OF JOB 999' } },
            { jobPostingTitle: 'Other role', '*jobPosting': 'urn:li:fsd_jobPosting:999' }],
    ], { href: 'https://www.linkedin.com/jobs/search/?currentJobId=999', requestedId: '123' });
    assert.ok(!String(row?.description || '').includes('JOB 999'),
        'a detail for another posting must never be returned for the requested id');
    assert.throws(() => linkedin().tests.normalizeDetail(row), /another job|empty or still loading/);
});

test('a page carrying no job id at all is refused, not described', () => {
    // normalizeJobUrl always navigates to /jobs/search/?currentJobId=<id>, so a
    // page with neither that parameter nor /jobs/view/<id> is not the posting
    // we asked for — a list page or an interstitial. Without this, its h1 and
    // pane text came back as a complete detail for the requested id.
    const row = extractWithPane([], { href: 'https://www.linkedin.com/jobs/',
        requestedId: '123', paneText: 'TEXT FROM SOME OTHER PAGE' });
    assert.ok(!String(row?.description || '').includes('OTHER PAGE'));
    assert.throws(() => linkedin().tests.normalizeDetail(row), /no job id|another job/);
});

const weixinSource = fs.readFileSync(path.join(__dirname, '../../assets/opencli-cdp/search.js'), 'utf8');
class WeixinEmpty extends Error {}
const weixin = loadAdapter(weixinSource, { EmptyResultError: WeixinEmpty }).config;
const blankSearch = { type: 'text/plain', status: 200, size: 0, text: '' };

function sogouPage(...pages) {
    const visits = [];
    return {
        visits,
        async goto(url) { visits.push(url); },
        async wait() {},
        async evaluate(expression) {
            const sample = pages[visits.length - 1];
            assert.ok(sample, 'unexpected navigation');
            const location = new URL(sample.url || visits.at(-1));
            const performance = { getEntriesByType: () => [{
                responseStatus: sample.status, decodedBodySize: sample.size,
            }] };
            const document = {
                contentType: sample.type, readyState: 'complete', body: { innerText: sample.text },
                querySelector: () => null,
                querySelectorAll: selector => selector === '.news-list li' ? sample.cards || []
                    : selector === 'article a.text-yb-h2[href]' ? sample.articles || [] : sample.headings || [],
            };
            return vm.runInNewContext(expression, { URL, document, window: { location, performance } });
        },
    };
}

test('Sogou article cards in a background tab supply links only, never bodies or challenge results', async () => {
    const article = Object.assign(new URL('https://mp.weixin.qq.com/s?mid=123&idx=2'), {
        textContent: ' 北京社招 数据产品经理 ', getClientRects: () => [],
        parentElement: { innerText: 'Not a verified description' },
    });
    const sample = { text: '以下内容来自 微信公众号 已经到底啦',
        articles: [article, article, Object.assign(new URL('https://example.com/s/abc'), {textContent: '外站'})] };
    const rows = await weixin.func(sogouPage(blankSearch, sample), { query: '北京 招聘' });
    assert.deepEqual(JSON.parse(JSON.stringify(rows)), [{rank: 1, page: 1, title: '北京社招 数据产品经理',
        url: article.href, summary: '', publish_time: ''}]);
    await assert.rejects(weixin.func(sogouPage(blankSearch, { ...sample, text: '需要您协助验证' }),
        { query: '北京 招聘' }), /blocked/);
    await assert.rejects(weixin.func(sogouPage(blankSearch, { ...sample,
        url: 'https://www.sogou.com/iweixin?tab=weixin_vertical&query=old' }),
        { query: '北京 招聘' }), /did not expose/);
});

test('verified Sogou redirect reads only original WeChat titles in the article vertical', async () => {
    const article = Object.assign(new URL('https://mp.weixin.qq.com/s?item=1'), {
        innerText: '数据产品经理面试', parentElement: { innerText: '作者\n2026-12-12\n数据产品经理面试\n第一轮' },
        getClientRects: () => [{}],
    });
    const sample = { url: 'https://so.qq.com/isearch?tab=weixin_vertical&query=面试',
        headings: [article, article, { ...article, href: 'hidden', getClientRects: () => [] },
            { ...article, href: 'https://example.org/s/abc', hostname: 'example.org' }] };
    const rows = await weixin.func(sogouPage(blankSearch, sample), { query: '面试' });
    assert.equal(rows.length, 1);
    assert.equal(rows[0].url, article.href);
    assert.equal(rows[0].publish_time, '2026-12-12');
    assert.equal(rows[0].summary, '第一轮');
    await assert.rejects(weixin.func(sogouPage({ ...sample, url: 'https://so.qq.com/isearch?tab=web' }),
        { query: '面试' }), /did not expose/);
});

test('weixin keeps legacy articles, page ranking and limit without another navigation', async () => {
    const card = { querySelector: selector => ({
        'h3 a[href]': { textContent: '上海 招聘', getAttribute: () => '/link?url=abc' },
        'p.txt-info': { textContent: '前端工程师' }, '.s-p .s2': { textContent: '2小时前' },
    })[selector] };
    const page = sogouPage({ cards: [card, card], text: '上海 招聘' });
    const rows = await weixin.func(page, { query: 'React', page: 2, limit: 1 });
    assert.deepEqual(page.visits, ['https://weixin.sogou.com/weixin?query=React&type=2&page=2&ie=utf8']);
    assert.deepEqual(JSON.parse(JSON.stringify(rows)), [{ rank: 11, page: 2, title: '上海 招聘',
        url: 'https://weixin.sogou.com/link?url=abc', summary: '前端工程师', publish_time: '2小时前' }]);
});

test('weixin replays a zero-byte 200 via the homepage GET form once and keeps only distinct article leads', async () => {
    const heading = href => ({ textContent: '招聘', closest: selector => selector === 'a[href]' ? new URL(href) : null });
    const links = ['https://mp.weixin.qq.com/s/abc', 'https://weixin.sogou.com/link?url=xyz'];
    const page = sogouPage(blankSearch, { headings: [...links, links[0], 'https://example.com/s/abc',
        'https://mp.weixin.qq.com/mp/wappoc_appmsgcaptcha'].map(heading), text: '招聘' });
    const rows = await weixin.func(page, { query: '上海 C++ & React' });
    assert.equal(page.visits.length, 2);
    assert.equal(page.visits[1], 'https://www.sogou.com/iweixin?tab=weixin_vertical&query=%E4%B8%8A%E6%B5%B7+C%2B%2B+%26+React&s_from=result_up');
    assert.deepEqual(Array.from(rows, row => row.url), links);
});

test('weixin stops at verification, denials and explicit no-results, without mistaking errors for zero matches', async () => {
    for (const status of [401, 403, 429, 500, undefined]) {
        const page = sogouPage({ ...blankSearch, status });
        await assert.rejects(weixin.func(page, { query: '招聘' }),
            [401, 403, 429].includes(status) ? /captcha/ : /did not expose/);
        assert.equal(page.visits.length, 1);
    }
    for (const [sample, error] of [
        [{ text: '没有找到相关的微信文章' }, WeixinEmpty],
        [{ text: '请先登录' }, /captcha/],
        [{ ...blankSearch, type: 'text/html' }, /did not expose/],
        [{ ...blankSearch, size: 5 }, /did not expose/],
        [{ ...blankSearch, url: 'https://www.sogou.com/captcha/' }, /captcha/],
        [{ cards: [{ querySelector: () => null }] }, /without required title/],
    ]) {
        const page = sogouPage(sample);
        await assert.rejects(weixin.func(page, { query: '招聘' }), error);
        assert.equal(page.visits.length, 1);
    }
    const later = sogouPage(blankSearch);
    await assert.rejects(weixin.func(later, { query: '招聘', page: 2 }), /blank response/);
    assert.equal(later.visits.length, 1);
    for (const [sample, error] of [[blankSearch, /did not expose/],
        [{ url: 'https://www.sogou.com/captcha/', text: '此验证码用于确认这些请求是您的正常行为' }, /captcha/]]) {
        const page = sogouPage(blankSearch, sample);
        await assert.rejects(weixin.func(page, { query: '招聘' }), error);
        assert.equal(page.visits.length, 2);
    }
});

test('LinkedIn reads complete first-page job cards only and respects advanced filters', async () => {
    const source = changed('linkedin/search.js', 'async function fetchJobCards(page, input)');
    const readCards = source.slice(0, source.indexOf('async function fetchJobCards'));
    const card = (key, ...values) => ({
        getAttribute: name => name === 'componentkey' ? key : '',
        querySelectorAll: () => values.map(innerText => ({ innerText })),
    });
    const item = card('job-card-component-ref-12345', 'Product manager', 'Org', 'Beijing', 'Posted 3 days ago\n3 days ago');
    const document = {querySelectorAll: () => [item, item, card('job-card-component-ref-12', 'No company'),
        card('other-222', 'Feedback', 'Org', 'Beijing'), card('job-card-component-ref-23456', 'Analyst', 'Group', 'London')]};
    const search = changed('linkedin/search.js', 'const data = await fetchJobCards');
    const fetchJobCards = async () => ['original'];
    const page = {evaluate: async code => vm.runInNewContext(code, {document})};
    const run = (overrides = {}, start = 0) => vm.runInNewContext(readCards +
        '\n(async()=>{' + search + '\nreturn data;})()', {page, start, limit: 1, companyIds: [], fetchJobCards,
            input: {experienceLevels: [], jobTypes: [], datePostedValues: [], remoteTypes: [], ...overrides}});
    const result = await run();
    assert.equal(result.length, 1);
    assert.equal(result[0].listed, 'Posted 3 days ago');
    assert.equal(result[0].url, 'https://www.linkedin.com/jobs/view/12345/');
    assert.equal(result[0].title, 'Product manager');
    assert.deepEqual(await run({ remoteTypes: ['remote'] }), ['original']);
    assert.deepEqual(await run({}, 20), ['original']);
    document.querySelectorAll = () => [];
    assert.deepEqual(await run(), ['original']);
});

test('Upwork uses a visible job tile only for a real Upwork detail ID', () => {
    const source = changed('upwork/search.js', 'cli({');
    const read = source.slice(0, source.indexOf('cli({'));
    const tile = (pathname, title = 'Marketing analyst', hostname = 'www.upwork.com') => ({
        querySelector: selector => selector.startsWith('h2') ? {hostname, pathname, innerText: title}
            : selector.includes('job-type') ? {innerText: 'Hourly'} : null,
        querySelectorAll: () => [{innerText: 'SQL'}],
    });
    const path = '/jobs/Marketing_~021234567890123456789/';
    const document = {querySelectorAll: () => [tile(path), tile(path), tile(path, 'Fake', 'wrong.example'),
        tile('/jobs/no-id/'), tile('/jobs/~0223456/', '  '), tile('/search/~0212345/')]};
    const jobs = vm.runInNewContext(read + ';readUpworkTiles()', {document});
    assert.equal(jobs.length, 1);
    assert.equal(jobs[0].ciphertext, '~021234567890123456789');
    assert.equal(jobs[0].type, 2);
    assert.equal(jobs[0].attrs[0].prettyName, 'SQL');
    const useTiles = vm.runInNewContext(read + ';`' + changed('upwork/search.js', 'const state = window.') + '`');
    const fallback = state => vm.runInNewContext('(() => {' + useTiles + '\n})()',
        {document, window: {__NUXT__: {state: {jobsSearch: state.jobs}}}, onLogin: state.login, challenge: state.challenge});
    assert.equal(fallback({}).jobs.length, 1);
    assert.equal(fallback({login: true}), undefined);
    assert.equal(fallback({challenge: true}), undefined);
    assert.equal(fallback({jobs: {jobs: [{title: 'Full listing'}]}}), undefined);
});

test('Nowcoder interview center keeps only article and feed links, with their own titles', () => {
    const patch = changed('nowcoder/experience.js', 'const limit');
    const read = patch.slice(patch.indexOf('  if (page === 1)'));
    const link = (pathname, title = 'AI interview', hostname = 'www.nowcoder.com') => ({
        hostname, pathname, origin: 'https://' + hostname,
        parentElement: {previousElementSibling: {innerText: title}},
    });
    const document = {querySelectorAll: () => [link('/discuss/1234'), link('/discuss/1234'),
        link('/discuss/5678', ''), link('/discuss/9999', 'Other', 'other.example'),
        link('/unrelated/1234'), link('/feed/main/detail/' + uuid, 'Product interview')]};
    const run = (page, limit) => vm.runInNewContext('(() => {' + read + '})()', {document, page, limit});
    const rows = run(1, 4);
    assert.equal(rows.length, 2);
    assert.equal(rows[0].id, '1234');
    assert.equal(rows[1].id, uuid);
    assert.equal(rows[1].title, 'Product interview');
    assert.equal(run(1, 1).length, 1);
    assert.equal(run(2, 4), undefined);
});
