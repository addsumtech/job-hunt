"""How a default report page looks, as far as a PDF can be asked.

The report used to be navy on a pale blue band, a link inside a sentence was
printed a second time on a line of its own, and every table row carried a rule
(user report, 2026-11-20: ugly, and the point of a page is hard to find). Two
redraws were rejected the same day: one with a rule under every heading and
bold labels everywhere, one with bold headings and a grey conclusion box that
"looked AI-made". These tests hold what was accepted: a plain document in
black ink and one weight, with few lines and no boxes.
"""
import pathlib
import sys

import pymupdf
import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import deliver

INK = 0x1A1A1C


def render(tmp_path, markdown):
    md, pdf = tmp_path / 'report.md', tmp_path / 'report.pdf'
    md.write_text(markdown, encoding='utf-8')
    assert deliver.render_pdf(md, pdf, None) == (True, '')
    return pymupdf.open(pdf)


def spans(page):
    return [span for block in page.get_text('dict')['blocks']
            for line in block.get('lines', []) for span in line['spans'] if span['text'].strip()]


def rules(page):
    """Horizontal strokes in the body, the footer rule left out."""
    return [d for d in page.get_drawings() if d['type'] == 's' and d['rect'].height < 1
            and d['rect'].width > 100 and d['rect'].y0 < 780]


REPORT = ('# 求职建议\n\n林知远｜产品经理｜北京\n\n## 结论\n\n> **先投北京的评测岗位。**\n'
          '> 下一步：核实薪资。\n\n正文说明真实经历。\n\n## 岗位\n\n'
          '| 岗位 | 判断 |\n|---|---|\n| 评测产品 | 可以投 |\n| 平台产品 | 需补经历 |\n| 增长产品 | 暂缓 |\n')


def test_the_page_is_black_ink_with_no_blue(tmp_path):
    with render(tmp_path, REPORT) as doc:
        page = doc[0]
        colors = {span['color'] for span in spans(page)}
        assert INK in colors
        for color in colors:
            red, green, blue = color >> 16, color >> 8 & 255, color & 255
            assert max(red, green, blue) - min(red, green, blue) <= 6, hex(color)
        for drawing in page.get_drawings():
            for tone in (drawing.get('fill'), drawing.get('color')):
                if tone:
                    assert max(tone) - min(tone) < 0.03, tone


def test_the_whole_page_is_one_weight_and_headings_differ_by_size(tmp_path):
    with render(tmp_path, REPORT) as doc:
        page = doc[0]
        # No stroked (faux bold) text and a single face.
        assert b'\n2 Tr' not in page.read_contents()
        assert len({span['font'] for span in spans(page)}) == 1
        size = {span['text']: span['size'] for span in spans(page)}
        assert size['求职建议'] > size['结论'] > size['正文说明真实经历。']
        # Emphasis marks are dropped, never printed.
        assert '**' not in page.get_text() and '先投北京的评测岗位。' in page.get_text()


def test_a_quoted_block_is_plain_indented_text_with_no_box(tmp_path):
    with render(tmp_path, REPORT) as doc:
        page = doc[0]
        assert not [d for d in page.get_drawings() if d.get('fill')]
        quoted = next(span for span in spans(page) if span['text'] == '先投北京的评测岗位。')
        plain = next(span for span in spans(page) if span['text'] == '正文说明真实经历。')
        assert quoted['bbox'][0] > plain['bbox'][0]
        assert (quoted['size'], quoted['color']) == (plain['size'], plain['color'])
        assert '>' not in page.get_text()


def test_a_table_has_one_light_rule_and_headings_have_none(tmp_path):
    with render(tmp_path, REPORT) as doc:
        page = doc[0]
        lines = rules(page)
        assert len(lines) == 1
        header = next(span for span in spans(page) if span['text'] == '岗位' and span['size'] == pytest.approx(11.5))
        first_row = next(span for span in spans(page) if span['text'] == '评测产品')
        assert header['bbox'][3] < lines[0]['rect'].y0 < first_row['bbox'][1]
        # Column labels recede: grey, not ink.
        assert header['color'] != INK and first_row['color'] == INK


def test_one_link_in_a_sentence_is_clickable_in_place_and_printed_once(tmp_path):
    url = 'https://example.com/jobs/1'
    with render(tmp_path, f'# 报告\n\n投递前先读[职位原文]({url})，再决定。\n') as doc:
        page = doc[0]
        assert '投递前先读职位原文，再决定。' in page.get_text().splitlines()
        assert page.get_text().count('职位原文') == 1
        links = [link for link in page.get_links() if link['kind'] == pymupdf.LINK_URI]
        assert [link['uri'] for link in links] == [url]
        label = page.search_for('职位原文')[0]
        assert links[0]['from'].intersects(label) and links[0]['from'].width < label.width + 4


def test_short_job_directory_is_readable_and_clickable_as_one_table(tmp_path):
    urls = [f"https://example.com/jobs/{n}" for n in range(3)]
    rows = [f"| 公司{n} | 语音输入产品经理与用户体验设计 | 北京 | [查看职位]({url}) |"
            for n, url in enumerate(urls)]
    table = "## 职位原页\n\n| 公司 | 职位 | 地点 | 原文 |\n|---|---|---|---|\n" + "\n".join(rows)
    with render(tmp_path, "# 三个选择\n\n" + "先向对方确认具体职责。\n\n" * 22 + table) as doc:
        directory = next(page for page in doc if "职位原页" in page.get_text())
        assert all(f"公司{n}" in directory.get_text() for n in range(3))
        assert directory.get_text().splitlines().count("查看职位") == 3
        assert [link["uri"] for link in directory.get_links()
                if link["kind"] == pymupdf.LINK_URI] == urls


def test_a_link_whose_label_wraps_keeps_a_line_of_its_own(tmp_path):
    url = 'https://example.com/jobs/2'
    label = '这是一个很长很长的职位标题用来跨过行尾' * 3
    with render(tmp_path, f'# 报告\n\n请读[{label}]({url})。\n') as doc:
        links = [link for link in doc[0].get_links() if link['kind'] == pymupdf.LINK_URI]
        assert [link['uri'] for link in links] == [url]
        assert any(line.startswith('链接：') for line in doc[0].get_text().splitlines())


def test_a_dateline_under_the_title_is_grey_and_a_sentence_is_not(tmp_path):
    with render(tmp_path, REPORT) as doc:
        meta = next(span for span in spans(doc[0]) if '林知远' in span['text'])
        assert meta['color'] != INK and meta['size'] < 12
    (tmp_path / 'b').mkdir()
    with render(tmp_path / 'b', '# 报告\n\n已完整阅读这个岗位｜结论是可以投。\n') as doc:
        sentence = next(span for span in spans(doc[0]) if '已完整阅读' in span['text'])
        assert sentence['color'] == INK and sentence['size'] == pytest.approx(12)


def test_short_district_frees_space_for_the_clickable_job_and_employer(tmp_path):
    title = '数据分析实习生-业务中台'
    url = 'https://example.org/job/123'
    comparison = (
        '# 数据分析实习岗位对比\n\n| 公司 | 职位原文 | 区域 | 建议与理由 |\n|---|---|---|---|\n'
        f'| 示例公司 | [{title}]({url}) | 徐汇区 | 你是在读本科生，能实习四个月，超过三个月的最低要求。'
        '岗位还要求熟悉聚类等算法，简历里缺少实例。 |\n'
        '| 示例社（上海）有限公司 | [数据分析实习生 Data Analysis Intern](https://example.org/job/456) '
        '| 闵行区 | 需要在读硕士。 |\n')
    with render(tmp_path, comparison) as doc:
        page = doc[0]
        lines = [s['text'].strip() for s in spans(page)]
        assert not {'台', '司'}.intersection(lines)
        assert '示例社（上海）' in lines and '有限公司' in lines
        link, = [item for item in page.get_links() if item.get('uri') == url]
        assert page.get_textbox(link['from'] + (-1, -2, 1, 1)).strip() == title
        assert '徐汇区' in lines and '闵行区' in lines


def test_a_list_item_hangs_from_its_mark(tmp_path):
    item = '准备一个做过的工作流项目，' * 8
    with render(tmp_path, f'# 报告\n\n- {item}\n') as doc:
        lines = [span for span in spans(doc[0]) if '准备一个' in span['text'] or '工作流项目' in span['text']]
        assert len({round(span['bbox'][0]) for span in lines}) == 1
        mark = next(span for span in spans(doc[0]) if span['text'].strip() == '•')
        assert mark['bbox'][0] < lines[0]['bbox'][0]


def test_a_role_bookmark_lands_on_its_heading(tmp_path):
    with render(tmp_path, '# Options\n\n## Roles\n\nIntro.\n\n### Analyst\n\nFirst task.') as doc:
        toc = doc.get_toc(simple=False)
        assert [entry[:3] for entry in toc] == [[1, 'Roles', 1], [2, 'Analyst', 1]]
        assert abs(toc[1][3]['to'].y - doc[0].search_for('Analyst')[0].y0) < 12


def test_short_role_and_list_marker_survive_page_breaks(tmp_path):
    entry = ('## Roles\n\n### Project Manager\n\n'
             + 'Fit: We can discuss how you collected requirements from users. ' * 4
             + '\n\nFirst action: clarify the location.')
    for count in range(19, 29):
        opening = '# Finding a role\n\n' + 'Prior block.\n\n' * count
        for suffix, tokens in ((entry, ['Roles', 'Project Manager', 'Fit:', 'First action']),
                               ('- ' + 'Delivery plan and next action. ' * 10, ['•', 'Delivery'])):
            with render(tmp_path, opening + suffix) as doc:
                pages = [page.get_text() for page in doc]
                assert any(all(token in text for token in tokens) for text in pages), (count, tokens)
                assert sum(text.count(tokens[0]) for text in pages) == 1


def test_short_chinese_ending_does_not_sit_alone(tmp_path):
    paragraph = '请先问清两件事' * 5 + '再决定要不要投。'
    with render(tmp_path, '# 求职建议\n\n' + paragraph) as doc:
        text = [s['text'] for s in spans(doc[0]) if s['size'] == pytest.approx(12)]
        assert ''.join(text) == paragraph
        assert len(text) == 2 and len(text[-1]) >= 5
