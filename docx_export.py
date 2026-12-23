#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
docx_export.py
==============

把学习资料（core.process_video 生成的 study）排版成 Word：

    标题与颜色说明 → 逐段双语（关键词上色 + 讲解） → 词汇总表
    → 学习笔记（自动整理） → 我的笔记 → 英文大标题
"""

import re

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.opc.constants import RELATIONSHIP_TYPE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

from textproc import fmt_timestamp

INK = RGBColor(0x1B, 0x24, 0x38)
SOFT = RGBColor(0x5B, 0x66, 0x7A)
BLUE = RGBColor(0x27, 0x43, 0xA6)
LATIN, CJK = "Cambria", "Microsoft YaHei"
EMPTY_NOTE_LINES = 14


# --------------------------------------------------------------------------- #
# 小工具
# --------------------------------------------------------------------------- #
def _clean(text):
    """去掉 XML 不允许的控制字符，否则 python-docx 会报错。"""
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]", "", text or "")


def _shade(run, hex_color):
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_color.lstrip("#"))
    run._r.get_or_add_rPr().append(shd)
    return run


def _run(par, text, *, size=None, color=None, bold=None, italic=None, fill=None):
    r = par.add_run(_clean(text))
    if size:
        r.font.size = Pt(size)
    if color is not None:
        r.font.color.rgb = color
    if bold:
        r.bold = True
    if italic:
        r.italic = True
    if fill:
        _shade(r, fill)
    return r


def _par(doc, before=0, after=4, align=None, indent=None, spacing=None, keep_next=False):
    p = doc.add_paragraph()
    f = p.paragraph_format
    f.space_before, f.space_after = Pt(before), Pt(after)
    if indent:
        f.left_indent = Cm(indent)
    if spacing:
        f.line_spacing = spacing
    if keep_next:
        f.keep_with_next = True
    if align:
        p.alignment = align
    return p


def _link(par, text, url, size=9):
    rel = par.part.relate_to(url, RELATIONSHIP_TYPE.HYPERLINK, is_external=True)
    link = OxmlElement("w:hyperlink")
    link.set(qn("r:id"), rel)
    r = _run(par, text, size=size, color=BLUE)
    link.append(r._r)
    par._p.append(link)


def _bottom_line(par, color="B9C6DC"):
    borders = OxmlElement("w:pBdr")
    line = OxmlElement("w:bottom")
    for k, v in (("val", "single"), ("sz", "4"), ("space", "1"), ("color", color)):
        line.set(qn(f"w:{k}"), v)
    borders.append(line)
    # OOXML 规定了 pPr 子元素的顺序：边框必须排在间距、缩进、对齐之前
    par._p.get_or_add_pPr().insert_element_before(borders, "w:shd", "w:tabs", "w:spacing", "w:ind", "w:jc", "w:rPr")


def _setup(doc):
    for name in ("Normal", "Heading 1", "Heading 2", "Heading 3"):
        style = doc.styles[name]
        style.font.name = LATIN
        style.font.color.rgb = INK
        fonts = style.element.get_or_add_rPr().get_or_add_rFonts()
        for attr in ("asciiTheme", "hAnsiTheme", "eastAsiaTheme", "cstheme"):
            fonts.attrib.pop(qn(f"w:{attr}"), None)
        fonts.set(qn("w:ascii"), LATIN)
        fonts.set(qn("w:hAnsi"), LATIN)
        fonts.set(qn("w:eastAsia"), CJK)
    doc.styles["Normal"].font.size = Pt(11)
    for name, size in (("Heading 1", 20), ("Heading 2", 14), ("Heading 3", 11)):
        doc.styles[name].font.size = Pt(size)
    for section in doc.sections:
        section.left_margin = section.right_margin = Cm(2.2)
        section.top_margin = section.bottom_margin = Cm(2.0)


def time_url(study, seconds):
    """跳到原视频对应时间的链接；平台不支持时返回原链接。"""
    url, t = study["source_url"], int(seconds or 0)
    if study["platform"] in ("youtube", "bilibili"):
        return f"{url}{'&' if '?' in url else '?'}t={t}"
    return url


# --------------------------------------------------------------------------- #
# 各部分
# --------------------------------------------------------------------------- #
def _marked_text(par, sentence, entries, colors, size):
    """英文句子，关键词按类别加底色。"""
    text, at = sentence["en"], 0
    for a, b, key in sentence["marks"]:
        _run(par, text[at:a], size=size)
        _run(par, text[a:b], size=size, fill=colors[entries[key]["category"]])
        at = b
    _run(par, text[at:], size=size)


def _translation(par, sentence, size, color=SOFT):
    if sentence.get("zh"):
        _run(par, sentence["zh"], size=size, color=color)
    else:
        _run(par, "［这句还没有译文］", size=size, color=RGBColor(0xB4, 0x23, 0x18))


def _entry_line(doc, e, colors, indent=0.6):
    p = _par(doc, after=1, indent=indent)
    _run(p, f" {e['key']} ", size=10.5, bold=True, fill=colors[e["category"]])
    if e["phonetic"]:
        _run(p, f"  {e['phonetic']}", size=9.5, color=SOFT)
    _run(p, f"  {e['zh']}", size=10)
    if e["synonyms"]:
        _run(p, f"   近义 {', '.join(e['synonyms'])}", size=9, color=SOFT)


def _write_header(doc, study, colors):
    p = _par(doc, after=4)
    _run(p, study["title"], size=22, bold=True)
    p = _par(doc, after=2)
    _link(p, study["source_url"], study["source_url"])
    facts = [study["platform_name"], fmt_timestamp(study["duration"]), f"{study['stats']['words']} 词"]
    if study["translated_by"]:
        facts.append("译文：" + "、".join(study["translated_by"]))
    if study.get("audio_file"):
        facts.append(f"朗读音频：{study['audio_file']}")
    _run(_par(doc, after=6), "    ".join(facts), size=9, color=SOFT)
    missing = sum(1 for p in study["paragraphs"] for s in p["sentences"] if not s.get("zh"))
    notices = [f"有 {missing} 句还没有译文。在笔记网页上补全后重新下载 Word 即可。"] if missing else []
    for text in notices + study["notices"]:
        _run(_par(doc, after=2), f"注意：{text}", size=9, color=SOFT)

    present = {e["category"] for e in study["entries"].values()}
    if present:
        p = _par(doc, before=4, after=10)
        _run(p, "颜色说明  ", size=9.5, color=SOFT)
        for c in study["categories"]:
            if c["key"] in present:
                _run(p, f" {c['zh']} ", size=9.5, fill=colors[c["key"]])
                _run(p, "  ", size=9.5)


def _write_paragraphs(doc, study, notes, colors):
    entries = study["entries"]
    for i, para in enumerate(study["paragraphs"]):
        head = doc.add_heading(level=3)
        head.paragraph_format.space_before, head.paragraph_format.space_after = Pt(14), Pt(3)
        _run(head, f"第 {i + 1} 段  ", color=INK)
        _link(head, fmt_timestamp(para["start"]), time_url(study, para["start"]), size=10)

        p = _par(doc, after=3, spacing=1.35)
        for j, s in enumerate(para["sentences"]):
            if j:
                _run(p, " ", size=12)
            _marked_text(p, s, entries, colors, 12)
        p = _par(doc, after=5, spacing=1.3)
        if any(s.get("zh") for s in para["sentences"]):
            for s in para["sentences"]:
                _translation(p, s, 10.5)
        else:
            _run(p, "［这一段还没有译文］", size=10.5, color=RGBColor(0xB4, 0x23, 0x18))

        for key in para["keywords"]:
            _entry_line(doc, entries[key], colors)
        mine = (notes["paragraphs"].get(str(i)) or "").strip()
        if mine:
            p = _par(doc, before=3, after=2, indent=0.6)
            _run(p, "我的笔记  ", size=10, bold=True, color=BLUE)
            _run(p, mine, size=10, color=BLUE)


def _write_vocabulary(doc, study, colors):
    entries = study["entries"].values()
    if not any(e["category"] != "pattern" for e in entries):
        return
    doc.add_page_break()
    doc.add_heading("词汇总表", level=1)
    for c in study["categories"]:
        rows = sorted((e for e in entries if e["category"] == c["key"]), key=lambda e: e["key"])
        if not rows or c["key"] == "pattern":
            continue
        h = doc.add_heading(level=2)
        _shade(h.add_run(f" {c['zh']} "), c["color"])
        _run(h, f"  {len(rows)} 个", size=10, color=SOFT)
        with_ipa = c["key"] != "phrase"
        table = doc.add_table(rows=0, cols=3 if with_ipa else 2)
        table.style = "Table Grid"
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        table.autofit = False
        widths = (Cm(4.2), Cm(4.0), Cm(8.4)) if with_ipa else (Cm(5.6), Cm(11.0))
        for e in rows:
            cells = table.add_row().cells
            for cell, w in zip(cells, widths):
                cell.width = w
            _run(cells[0].paragraphs[0], e["key"], size=10.5, bold=True)
            if with_ipa:
                _run(cells[1].paragraphs[0], e["phonetic"], size=9.5, color=SOFT)
            _run(cells[-1].paragraphs[0], e["zh"], size=10)


def _write_study_notes(doc, study, colors):
    paras, entries, stats = study["paragraphs"], study["entries"], study["stats"]
    doc.add_page_break()
    doc.add_heading("学习笔记", level=1)

    doc.add_heading("难度", level=2)
    names = {c["key"]: c["zh"] for c in study["categories"]}
    cover = "；".join(f"掌握{names[c['level']]}词汇，能认识全文 {c['percent']}% 的词" for c in stats["coverage"])
    _run(_par(doc), cover + "。", size=10.5)

    if study["outline"]:
        doc.add_heading("内容脉络", level=2)
        _run(_par(doc, after=6), "自动从全文各部分摘出的代表性原句，读一遍就能回忆起大意。", size=9.5, color=SOFT)
        for pi, si in study["outline"]:
            s = paras[pi]["sentences"][si]
            p = _par(doc, after=0, indent=0.4, keep_next=True)
            _link(p, fmt_timestamp(s["start"]), time_url(study, s["start"]))
            _run(p, "  ", size=11)
            _marked_text(p, s, entries, colors, 11)
            _translation(_par(doc, after=6, indent=0.4), s, 10)

    for kind, title in (("pattern", "句型"), ("phrase", "短语用法")):
        rows = [e for e in entries.values() if e["category"] == kind and e["example"]]
        if not rows:
            continue
        doc.add_heading(title, level=2)
        for e in rows:
            p = _par(doc, before=4, after=1, keep_next=True)
            _run(p, f" {e['key']} ", size=10.5, bold=True, fill=colors[kind])
            _run(p, f"  {e['zh']}", size=10.5)
            examples = e.get("examples") or [e["example"]]
            for pi, si in examples[:2]:
                s = paras[pi]["sentences"][si]
                p = _par(doc, after=0, indent=0.6)
                _run(p, s["en"], size=10.5)
                _translation(_par(doc, after=3, indent=0.6), s, 9.5)


def _write_my_notes(doc, notes):
    doc.add_page_break()
    doc.add_heading("我的笔记", level=1)
    mine = notes["overall"].strip()
    for line in mine.split("\n") if mine else []:
        _run(_par(doc, after=4, spacing=1.4), line, size=11, color=BLUE)
    if not mine:
        _run(_par(doc, after=8), "学到了什么，还有哪里没懂，想把哪句话用起来，都写在这里。", size=9.5, color=SOFT)
    for _ in range(4 if mine else EMPTY_NOTE_LINES):       # 打印后可以手写
        p = _par(doc, before=16, after=0)
        _bottom_line(p)


def build_document(study, out, notes=None):
    """out 可以是文件路径，也可以是 BytesIO。notes = {"overall": str, "paragraphs": {序号: str}}。"""
    notes = {"overall": "", "paragraphs": {}, **(notes or {})}
    colors = {c["key"]: c["color"] for c in study["categories"]}
    doc = Document()
    _setup(doc)
    doc.core_properties.title = _clean(study["title"])[:255]
    doc.core_properties.author = ""

    _write_header(doc, study, colors)
    _write_paragraphs(doc, study, notes, colors)
    _write_vocabulary(doc, study, colors)
    _write_study_notes(doc, study, colors)
    _write_my_notes(doc, notes)

    # 最底部：大大的英文标题
    p = _par(doc, before=36, align=WD_ALIGN_PARAGRAPH.CENTER)
    _run(p, study["title"], size=30, bold=True)
    doc.save(out)
