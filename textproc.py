#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
textproc.py
===========

把零碎的字幕行整理成「段落 → 句子」，并把平台自带的中文字幕对齐到英文句子。

对外：
    build_paragraphs(segments)              -> [{start, end, sentences: [{start, end, en}]}]
    align_native(paragraphs, native_cues)   -> 就地写入 sentence["zh"]，返回覆盖率
"""

import html
import re

PARAGRAPH_MIN_WORDS = 45        # 达到后，遇到停顿就分段
PARAGRAPH_MAX_WORDS = 85        # 达到后，句子一结束就分段
PARAGRAPH_GAP_SECONDS = 1.5
SENTENCE_MAX_WORDS = 45         # 更长的句子按逗号或字幕换行切开
CHUNK_WORDS = 16                # 完全没有标点的字幕，按这个长度切

_ABBREVIATIONS = set("""mr mrs ms dr prof st sr jr vs etc e.g i.e no vol fig al inc ltd co gen col
capt lt sgt rev hon mt ft approx dept est u.s u.k u.n a.m p.m ph.d""".split())
# 不适合作为一块结尾的词：断在它们后面会把短语拆散
_DANGLING = set("""a an the of to in on at for with from by as and or but so that this these those my your his
her its our their i you he she it we they is are was were be been am has have had do does did will would can
could should may might must not very one some any no than if when who which what how it's i'm he's that's
there's you're we're they're mr mrs dr miss sir""".split())
_SENTENCE_END = re.compile(r"[.!?…][\"'”’)\]]*$")
_SOFT_BREAK = re.compile(r"[,;:—–][\"'”’)\]]*$")


def normalize_text(text):
    text = html.unescape(text or "")
    text = re.sub(r"\[[^\]]*\]|♪|♫|>>+", " ", text)          # [Music]、音符、说话人标记
    text = re.sub(r"\((?:[^()\s]+\s?){1,3}\)", " ", text)     # (Laughter) 这类舞台提示
    return re.sub(r"\s+", " ", text.replace("\u00a0", " ")).strip()


def _timed_words(segments):
    """[(word, 时间, 是否为一行字幕的开头, 与上一行的间隔)]"""
    words, prev_end = [], None
    cleaned = [(normalize_text(s["text"]), s) for s in segments]
    cleaned = [(t, s) for t, s in cleaned if t]
    for i, (text, seg) in enumerate(cleaned):
        start = float(seg["start"] or 0)
        end = start + float(seg.get("duration") or 0)
        if i + 1 < len(cleaned):                               # 自动字幕会互相重叠
            end = min(end, max(start, float(cleaned[i + 1][1]["start"] or 0))) or end
        gap = max(0.0, start - prev_end) if prev_end is not None else 0.0
        parts = text.split()
        step = (end - start) / len(parts)
        for j, w in enumerate(parts):
            words.append((w, start + j * step, j == 0, gap if j == 0 else 0.0))
        prev_end = end
    return words, prev_end or 0.0


def _ends_sentence(word, following):
    if not _SENTENCE_END.search(word):
        return False
    if word.rstrip("\"'”’)]").endswith(("!", "?", "…")):
        return True
    core = word.strip("\"'“”‘’()[]").rstrip(".").lower()
    if core in _ABBREVIATIONS or re.fullmatch(r"[a-z]", core) and core != "i":
        return False
    return not following or not following[0].islower()


def _split_long(words):
    """把过长的句子切成几块，优先断在停顿、逗号、换行处。"""
    pieces = []
    while len(words) > SENTENCE_MAX_WORDS:
        best, best_score = CHUNK_WORDS, -1.0
        for i in range(8, min(SENTENCE_MAX_WORDS - 10, len(words) - 6)):
            w, _, line_start, gap = words[i]
            score = 0.0
            if _SOFT_BREAK.search(words[i - 1][0]):
                score += 3
            if gap >= 0.4:
                score += 2 + min(gap, 2)
            if line_start:
                score += 0.4
            if words[i - 1][0].lower() in _DANGLING:
                score -= 3
            if w.lower() in ("and", "but", "so", "because", "which", "when", "then", "if", "or",
                             "i", "he", "she", "we", "they", "there", "this", "now", "well"):
                score += 1.2
            score -= abs(i - CHUNK_WORDS) * 0.08
            if score > best_score:
                best, best_score = i, score
        pieces.append(words[:best])
        words = words[best:]
    pieces.append(words)
    return pieces


def build_paragraphs(segments):
    words, last_end = _timed_words(segments)
    sentences, cur = [], []
    for i, item in enumerate(words):
        cur.append(item)
        following = words[i + 1][0] if i + 1 < len(words) else ""
        if _ends_sentence(item[0], following) or not following:
            sentences.extend(_split_long(cur))
            cur = []

    paras, group, count = [], [], 0
    for i, sent in enumerate(sentences):
        gap = sent[0][3]
        if group and (count >= PARAGRAPH_MAX_WORDS
                      or (count >= PARAGRAPH_MIN_WORDS and gap >= PARAGRAPH_GAP_SECONDS)):
            paras.append(group)
            group, count = [], 0
        end = sentences[i + 1][0][1] if i + 1 < len(sentences) else last_end
        group.append({"start": round(sent[0][1], 2), "end": round(max(end, sent[0][1]), 2),
                      "en": " ".join(w for w, *_ in sent)})
        count += len(sent)
    if group:
        if paras and count < 12:
            paras[-1].extend(group)
        else:
            paras.append(group)
    return [{"start": g[0]["start"], "end": g[-1]["end"], "sentences": g} for g in paras]


def punctuation_is_sparse(segments):
    """平均 60 个词还没有一个句号：多半是老式自动字幕。"""
    text = " ".join(normalize_text(s["text"]) for s in segments)
    n_words = len(text.split())
    return n_words > 120 and len(re.findall(r"[.!?]", text)) < n_words / 60


_CREDITS = re.compile(r"^(翻译|譯者|译者|校对|審譯|审校|字幕|时间轴|听译)[^，。]{0,6}[:：]")


def align_native(paragraphs, cues):
    """按时间把中文字幕分配给英文句子；返回有译文的句子比例。"""
    sentences = [s for p in paragraphs for s in p["sentences"]]
    buckets = [[] for _ in sentences]
    i = 0
    for cue in cues:
        text = re.sub(r"\s+", " ", re.sub(r"[（(][^）)]{1,6}[）)]|\[[^\]]*\]|♪", " ",
                                          html.unescape(cue["text"]))).strip()
        if not text or _CREDITS.match(text):
            continue
        mid = cue["start"] + cue["duration"] / 2
        while i + 1 < len(sentences) and sentences[i]["end"] <= mid:
            i += 1
        if sentences[i]["start"] - 2 <= mid <= sentences[i]["end"] + 2:
            buckets[i].append(text)
    filled = 0
    for sent, parts in zip(sentences, buckets):
        if parts:
            sent["zh"] = re.sub(r"([，。！？；：、）”…])\s+", r"\1", _join_zh(parts))
            filled += 1
    return filled / len(sentences) if sentences else 0.0


def _join_zh(parts):
    out = parts[0]
    for p in parts[1:]:
        both_ascii = out[-1].isascii() and p[0].isascii()
        if both_ascii or not re.search(r"[，。！？；：、,.!?;:…—”]$", out):
            out += " "
        out += p
    return out


def fmt_timestamp(seconds):
    seconds = int(seconds or 0)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h:d}:{m:02d}:{s:02d}" if h else f"{m:d}:{s:02d}"
