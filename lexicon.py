#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
lexicon.py
==========

找出一篇文章里值得学的单词、短语和句型，并给它们分类（决定颜色）。

单词级别与中文释义来自内置词典 data/ecdict_lite.tsv.gz（ECDICT 精简版），
完全离线。生成方法见 tools/build_dictionary.py。
"""

import functools
import gzip
import os
import re
import sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor

DICT_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "ecdict_lite.tsv.gz")
SYNONYM_API = "https://api.dictionaryapi.dev/api/v2/entries/en/"

# --------------------------------------------------------------------------- #
# 颜色分类。网页和 Word 都从这里取色，保证两边一致。
# 深色文字压在浅色底上（像荧光笔），黑白打印时也看得清。
# --------------------------------------------------------------------------- #
CATEGORIES = [
    {"key": "cet4",    "zh": "四级",      "en": "CET-4",       "color": "#B5EBBD"},
    {"key": "cet6",    "zh": "六级/考研", "en": "CET-6",       "color": "#AEDCFF"},
    {"key": "ielts",   "zh": "雅思/托福", "en": "IELTS/TOEFL", "color": "#D9C8FF"},
    {"key": "gre",     "zh": "GRE",       "en": "GRE",         "color": "#FFBFD3"},
    {"key": "ext",     "zh": "拓展",      "en": "Beyond",      "color": "#D5DCE5"},
    {"key": "phrase",  "zh": "短语",      "en": "Phrases",     "color": "#FFE866"},
    {"key": "pattern", "zh": "句型",      "en": "Patterns",    "color": "#FFCF9E"},
]
WORD_LEVELS = ["cet4", "cet6", "ielts", "gre", "ext"]
_TAG_TO_LEVEL = [("zk", "basic"), ("gk", "basic"), ("cet4", "cet4"), ("cet6", "cet6"), ("ky", "cet6"),
                 ("ielts", "ielts"), ("toefl", "ielts"), ("gre", "gre")]

MAX_KEYWORDS_PER_PARA = 6
MAX_TOTAL_KEYWORDS = 240
MAX_PHRASES_PER_PARA = 3
MAX_TOTAL_PHRASES = 120
MAX_PATTERN_EXAMPLES = 3

WORD_RE = re.compile(r"[A-Za-z]+(?:['’-][A-Za-z]+)*")

# 词典里有、但在口语里太常见或释义会误导的组合
_PHRASE_SKIP = set("""in english|in chinese|on tv|at school|at home|at night|in bed|in town|in hand
in life|in love|on it|for once|get to know|be going to|have got|in the world|in the morning
in the evening|in the afternoon|in the house|in the room|in the street|in the city|in the garden|in the car
in the same|in the past|in the future|in the dark|in the wall|on the wall|on the table|on the door
at the door|at the table|at the top|at the bottom|at the end|by the door|for a year|for a week|for a day
to the left|to the right|on the left|on the right|with one|by one's|to one's|of one's|in one's
have a look at|have a good time|take a look|do one's|on this|on the other|for example|of all
to the point of|in this way|in a way|from that|in what|on what|for what|by what|at this|at that
all one's|with one's|on one's|for one's|from one's|at one's|say no|in case the|as you like
in the air|in the sun|in the open|in the book|in the act|in school|in class|on top|in new
the other day of|for all that|in the family|in the country|from the beginning|in the middle
to go|to come|for me|by this|after that|of the time|at the time|happen in|feel for|in deep|over here|go into
come back|go back|go back to|go out|go down|sit down|come under|get back to|to do so|to the end|for the rest
of a sort|seem to|choose to|kind of|sort of|on the floor|on the ground|on the pavement|from the floor
in the cold|out of the hole|over the edge|up the stairs|all over the world|on the other side|in the front
at what time|at other times|for a little|in this case|on the matter|to the last|in the way of|get up to
go up to|come down on|with the result that|in the direction|for some time|in that way|in this fashion
by the book|to fall asleep|read over|fill with|attach to|go away|come in|go in|on this side|in front
for a minute|to me|at a time|in the case of|look at|look for|as well|of course|at first|all over|all ready
at least|have a look|belong to|for a long time|on paper|in the light|in the end of|of one's own""".replace("\n", "|").split("|"))

# 高频短语的释义：ECDICT 里这些条目偏旧或偏僻（如 turn out =「打扫」），用更贴近日常用法的说法覆盖
_PHRASE_ZH = dict(line.split("=") for line in """turn out=结果是，原来是
come up with=想出，提出（主意、办法）
end up=最终落得，以……收场
show up=出现，露面
figure out=弄明白，想出
work out=想出，解决；进展顺利；锻炼
take for granted=认为理所当然
out of the question=不可能的
as far as=就……而言；远到
by the way=顺便说一下
tend to=往往会，倾向于
go through=经历；仔细查看
turn into=变成
turn up=出现，露面；调大
turn down=拒绝；调小
wake up=醒来；叫醒
grow up=长大，成长
carry on=继续
carry out=执行，完成
give up=放弃
give in=屈服，让步
go on=继续；发生
go off=（闹钟）响；爆炸；离开
go over=复习，仔细检查
hold on=等一下；坚持住
hold up=举起；耽搁；支撑
hold back=忍住；阻碍
pick up=捡起；接（人）；学会
put off=推迟；使反感
put on=穿上；上演
put up with=忍受
run into=偶然遇到；撞上
run out of=用完，耗尽
set up=建立，安排
set off=出发；引发
set out=出发；着手
stand out=突出，显眼
take off=起飞；脱下；突然走红
take on=承担；呈现
take over=接管
take up=开始从事；占用
take in=吸收，理解；收留
bring up=提起（话题）；抚养
bring about=引起，导致
break down=出故障；崩溃；分解
break up=分手；解散
break out=爆发；逃脱
call off=取消
catch up=赶上，补上
catch up with=赶上，追上
come across=偶然发现；给人……印象
come along=出现；一起来
come out=出版；显露；出来
cut down on=减少（用量）
deal with=处理，应对
drop out=退学，退出
fall apart=散架，崩溃
fall behind=落后
find out=查明，发现
focus on=专注于
get along with=与……相处
get away with=做了坏事却没受罚
get into=进入；对……着迷
get out of=离开；逃避
get over=克服；从……中恢复
get rid of=摆脱，除掉
get through=熬过，完成；打通（电话）
get used to=逐渐习惯
happen to=碰巧；发生在……身上
hang out=闲逛，一起玩
have no memory of=完全不记得
keep up with=跟上
lead to=导致
let go of=放开，放下
look after=照顾
look down on=俯视；看不起
look forward to=期待，盼望
look into=调查
look up=查阅；抬头看；好转
look up to=敬仰，钦佩
make out=看清，听清，辨认出
make sense=有道理，说得通
make up=编造；组成；和好
make up for=弥补
manage to=设法做到
on earth=究竟（加强语气）；在世上
pay off=得到回报；还清
point out=指出
put one's finger on=准确指出（问题所在）
rather than=而不是
rely on=依靠
result in=导致
sort out=整理；解决
stick to=坚持
take place=发生，举行
take the wheel=掌控，接手驾驶
think over=仔细考虑
kill time=打发时间
as well as=以及，也
even though=即使，尽管
for the sake of=为了……的利益
in the first place=起初；首先
in terms of=在……方面，就……而言
on the verge of=濒临，即将
of all people=偏偏是（某人）
so far=到目前为止
other than=除了
in the way=挡道，碍事
in time=及时；迟早
on time=准时
be about to=正要，即将
be supposed to=应该，本应
be used to=习惯于
after all=毕竟，终究
all along=一直，自始至终
at times=有时
at all=（否定句）根本，丝毫
by far=……得多，显然（最）
in charge of=负责，掌管
in fact=事实上
in the end=最终
in the long run=从长远来看
for good=永远
have no choice but to=别无选择，只能
no matter=无论
no wonder=难怪
once in a while=偶尔
out of the blue=突然，出乎意料
over and over=一再，反复
up to date=最新的
apply for=申请
bear in mind=记住
keep in mind=记住
let down=使失望
let alone=更不用说
slow down=慢下来
calm down=冷静下来
pull out=拿出，掏出；撤出""".split("\n"))

# 有考试标签但对学习没有意义的词
_WORD_SKIP = {"okay", "best", "blah", "yeah", "gonna", "wanna", "vocab", "hello", "hence", "stuff", "damn"}

_POS_NAMES = {"a": "adj", "ad": "adv", "na": "", "s": "adj", "r": "adv"}


def _tidy_zh(zh):
    """a. → adj.、ad. → adv.，省略号统一成中文。"""
    zh = re.sub(r"(^|；)\s*([a-z]{1,4})\.\s*",
                lambda m: m[1] + (lambda p: f"{p}. " if p else "")(_POS_NAMES.get(m[2], m[2])), zh)
    return zh.replace("...", "……").replace("<口>", "")

_POSSESSIVES = {"my", "your", "his", "her", "its", "our", "their", "one's"}


def _dbg(*args):
    if os.environ.get("STUDY_DEBUG"):
        print("[debug]", *args, file=sys.stderr)


# --------------------------------------------------------------------------- #
# 词典
# --------------------------------------------------------------------------- #
def _ipa(raw):
    """ECDICT 的旧式音标 → 常见 IPA 写法。"""
    raw = re.split(r"[;；]|,\s", raw or "")[0].strip(" /[]")      # 词中的逗号是次重音，不能拆
    if not raw:
        return ""
    for a, b in (("ɒ:", "ɔ:"), ("ә", "ə"), ("'", "ˈ"), (",", "ˌ"), (".", "ˌ"), (":", "ː"), ("g", "ɡ")):
        raw = raw.replace(a, b)
    return f"/{raw}/"


class Lexicon:
    def __init__(self, path=DICT_PATH):
        self.words = {}            # word -> (phonetic, zh, en, level, rank)
        self.lemma = {}            # 变形 -> 原形
        self.derived = set()       # 有独立词条，但应按原形理解的变形
        self.phrases = defaultdict(list)   # 首词 -> [tokens, ...]，长的在前
        self.phrase_zh = {}
        own_lemma, claims = {}, defaultdict(set)
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            for line in fh:
                kind, w, ph, zh, en, tags, rank, exchange = line.rstrip("\n").split("\t")
                if w in ("lve", "rve"):        # 词典里的杂质，会冒充 live、rive 的原形
                    continue
                if kind == "p":
                    if w not in _PHRASE_SKIP:
                        self.phrase_zh[w] = _tidy_zh(zh)
                    continue
                tagset = tags.split()
                level = next((lv for tag, lv in _TAG_TO_LEVEL if tag in tagset), None)
                rank = int(rank)
                if level is None:      # 没有考试标签：高频的算基础词，其余算拓展
                    level = "basic" if 0 < rank <= 6000 else "ext"
                if level == "cet4" and 0 < rank <= 2000:
                    level = "basic"    # finally、recently 这类天天见的四级词
                self.words[w] = (ph, _tidy_zh(zh), en, level, rank)
                for item in exchange.split("/"):
                    code, _, form = item.partition(":")
                    if code == "0" and form and form != w:
                        own_lemma[w] = form
                    elif code in "pdi3rts" and code and form:
                        claims[form].add(w)
        # 同一个变形常有几个词来认领，其中不少是词典里的杂质：scrolling 有 scroll 和 scrol，
        # panicked 有 panic 和 panick。选最常用的；本身就是别人变形的（ground ← grind）不算数
        for form in claims.keys() | own_lemma.keys():
            bases = [b for b in claims[form] | {own_lemma.get(form)}
                     if b in self.words and b != form and re.search("[aeiouy]", b)]
            if bases:
                self.lemma[form] = min(bases, key=lambda b: (
                    b in own_lemma, form not in (b + "s", b + "es"), self.words[b][3] == "ext",
                    self.words[b][4] or 10 ** 9, b))
        # “dove” 既是鸽子也是 dive 的过去式：原形更常用时，按原形处理
        for w in own_lemma:
            base = self.lemma.get(w)
            mine, other = self.words[w], self.words.get(base)
            if other and ((mine[3] == "ext" and other[3] != "ext") or 0 < other[4] < (mine[4] or 10 ** 9)):
                self.derived.add(w)
        self.phrase_zh.update(_PHRASE_ZH)
        for w in self.phrase_zh:
            self.phrases[w.split()[0]].append(tuple(w.split()))
        for lst in self.phrases.values():
            lst.sort(key=len, reverse=True)

    def lookup(self, token):
        """返回 (原形, 词条) 或 (None, None)。"""
        w = token.lower().replace("’", "'")
        if w.endswith("'s"):
            w = w[:-2]
        base = self.lemma.get(w)
        # "left"、"found" 这类既是变形又是独立单词的，按更常见的独立词条处理
        if w in self.words and w not in self.derived and (base is None or self.words[w][3] == "basic"):
            return w, self.words[w]
        if base in self.words:
            return base, self.words[base]
        return (w, self.words[w]) if w in self.words else (None, None)

    def base_of(self, token):
        w = token.lower().replace("’", "'")
        return self.lemma.get(w, w)


@functools.lru_cache(maxsize=1)
def get_lexicon():
    return Lexicon()


# --------------------------------------------------------------------------- #
# 句型：触发词用括号括起来，只给触发词上色
# --------------------------------------------------------------------------- #
_PP = r"(?:\w+ed|been|done|gone|seen|made|had|known|taken|given|come|become|written|thought|told|said|found|left|lost|met|put|read|heard|kept|felt|brought|bought|built|caught|chosen|eaten|fallen|got|gotten|grown|held|spoken|spent|stood|understood|worn|won)"
PATTERNS = [
    ("not only … but also", "不仅……而且……", r"\b(not only)\b[^.?!]{3,90}?\b(but(?: also)?)\b"),
    ("so … that", "如此……以至于……：so 后接形容词或副词", r"\b(so) (\w+)(?: \w+)? (that) (?=\w)"),
    ("too … to do", "太……而不能……：形式肯定，意思否定", r"\b(too) \w+ (?:for \w+ )?(to) (?!the\b|my\b|his\b|her\b|a\b)\w+"),
    ("the more …, the more …", "越……，就越……", r"\b(the (?:more|less|\w{2,}er))\b[^.?!,]{2,60}, (the (?:more|less|\w{2,}er))\b"),
    ("either … or", "要么……要么……", r"\b(either)\b[^.?!]{2,70}?\b(or)\b"),
    ("neither … nor", "既不……也不……", r"\b(neither)\b[^.?!]{2,70}?\b(nor)\b"),
    ("whether … or", "是……还是……；不管……还是……", r"\b(whether)\b[^.?!]{2,80}?\b(or)\b"),
    ("not … until", "直到……才……", r"\b(not|\w+n['’]t)\b[^.?!,]{2,45}?\b(until)\b"),
    ("would have done", "虚拟语气：本来会做（其实没做）", rf"\b((?:would|could|might)(?:n['’]t| not)? have) (?:\w+ly )?{_PP}\b"),
    ("should have done", "本应该做（却没做），常带责备或后悔", rf"\b(should(?:n['’]t| not)? have) (?:\w+ly )?{_PP}\b"),
    ("must have done", "对过去的肯定推测：一定是……了", rf"\b(must have) (?:\w+ly )?{_PP}\b"),
    ("if I were / as if … were", "与现在事实相反的假设，be 动词一律用 were", r"\b((?:if|as if|as though) (?:I|he|she|it) were)\b"),
    ("wish + 过去式", "但愿……（与事实相反）", r"\b(wish(?:es|ed)?) (?:I|you|he|she|it|we|they) (?:could|would|had|were|was|did|knew)\b"),
    ("used to do", "过去常常……（现在不了）", r"(?<!be )(?<!am )(?<!is )(?<!are )(?<!was )(?<!were )(?<!get )(?<!got )(?<!['’]m )(?<!['’]re )\b(used to) (?!me\b|him\b|us\b|them\b|you\b|the\b|it\b|this\b|that\b|my\b|being\b|\w+ing\b)\w+"),
    ("be / get used to doing", "习惯于……：to 是介词，后接名词或 doing", r"\b((?:am|is|are|was|were|be|been|get|gets|got|getting|['’]m|['’]re) used to) (?:the|it|this|that|my|being|\w+ing)\b"),
    ("as … as", "和……一样……", r"\b(as) (?!well\b|soon\b|long\b|far\b|if\b|a\b|the\b)\w+ (as) \w+"),
    ("It is … that", "强调句：把强调的部分放在 is 和 that 之间", r"\b((?:[Ii]t is|[Ii]t was|[Ii]t['’]s) (?:only|because|precisely|not until)\b)[^.?!]{3,70}?\b(that)\b"),
    ("It takes … to do", "做某事需要花……时间/精力", r"\b(it (?:takes?|took|will take)) [^.?!]{2,40}? (to) \w+"),
    ("no matter + 疑问词", "无论……", r"\b(no matter (?:what|how|who|where|when|which))\b"),
    ("the moment / the first time …", "一……就……；第一次……的时候：名词短语直接引导时间从句", r"\b(the (?:moment|minute|instant|first time|last time)) (?:I|you|he|she|it|we|they)\b"),
    ("倒装：Never / Rarely / Hardly …", "否定词放句首时，助动词提到主语前", r"(?:^|[.;!?] )((?:Never|Rarely|Seldom|Hardly|Little|Not until|Only then|No sooner) (?:have|has|had|do|does|did|was|were|is|are|can|could|will|would)) \w+"),
    ("What … is", "主语从句：what 引导的句子整体作主语", r"(?:^|, |and |but )([Ww]hat) (?:I|you|he|she|we|they|it) [^.?!,]{2,50}? (is|was) (?!that\?)\w+"),
    ("had better do", "最好……：后接动词原形", r"\b((?:had|['’]d) better(?: not)?) (?!than\b)\w+"),
    ("would rather … than", "宁愿……也不……", r"\b((?:would|['’]d) rather)\b"),
    ("prevent / stop … from doing", "阻止……做某事", r"\b((?:prevent|stop|keep|kept|stopped|prevented)s?) \w+(?: \w+){0,2} (from) \w+ing\b"),
]
_NOT_AFTER_SO = set("""the a an this that these those it he she we they you i my your his her its our their
all any some much many far if as what when now then there maybe even just only not no one""".split())
_COMPILED = [(name, zh, re.compile(rx)) for name, zh, rx in PATTERNS]


# --------------------------------------------------------------------------- #
# 分析
# --------------------------------------------------------------------------- #
def _entry(key, kind, **extra):
    return {"key": key, "category": kind, "phonetic": "", "zh": "", "en": "", "synonyms": [],
            "count": 0, "forms": [], "example": None, **extra}


def analyse(paragraphs, min_level="cet4", max_per_para=MAX_KEYWORDS_PER_PARA, find_words=True):
    """给每个句子写入 marks，给每个段落写入 keywords，返回 (entries, stats)。

    marks: [[起, 止, 词条 key], ...]，按位置排序且互不重叠。
    keywords: 在该段首次讲解的词条 key。
    """
    lex = get_lexicon()
    sents = [(pi, si, s) for pi, p in enumerate(paragraphs) for si, s in enumerate(p["sentences"])]
    tokens = [[(m.start(), m.end(), m.group(0)) for m in WORD_RE.finditer(s["en"])] for _, _, s in sents]
    entries, stats = {}, _coverage(lex, tokens)
    for p in paragraphs:
        p["keywords"] = []
    for _, _, s in sents:
        s["marks"] = []
    if not find_words:
        return entries, stats

    taken = [[] for _ in sents]        # 每句已被占用的区间

    def free(n, a, b):
        return all(b <= x or a >= y for x, y in taken[n])

    def mark(n, a, b, key):
        taken[n].append((a, b))
        sents[n][2]["marks"].append([a, b, key])

    # 1. 短语（优先级最高，避免 “turn down” 里的词被单独拆出来）
    hits = defaultdict(list)
    for n, toks in enumerate(tokens):
        for a, b, name in _match_phrases(lex, sents[n][2]["en"], toks):
            hits[name].append((n, a, b))
    per_para = Counter()
    ranked = sorted(hits, key=lambda k: (k not in _PHRASE_ZH, -len(k.split()), -len(hits[k]), k))
    for name in ranked:
        first_para = sents[hits[name][0][0]][0]
        if per_para[first_para] >= MAX_PHRASES_PER_PARA or sum(per_para.values()) >= MAX_TOTAL_PHRASES:
            continue
        spots = [(n, a, b) for n, a, b in hits[name] if free(n, a, b)]
        if not spots:
            continue
        per_para[first_para] += 1
        e = entries[name] = _entry(name, "phrase", zh=lex.phrase_zh[name], count=len(spots))
        for n, a, b in spots:
            mark(n, a, b, name)
        _set_example(e, sents, spots[0], paragraphs)

    # 2. 句型
    for name, zh, rx in _COMPILED:
        key, found = f"pattern:{name}", 0
        for n, (_, _, s) in enumerate(sents):
            m = rx.search(s["en"])
            if m and name == "so … that":           # so 后面必须真的是形容词/副词，排除 “so the fact that”
                info = lex.lookup(m.group(2))[1]
                if not info or m.group(2).lower() in _NOT_AFTER_SO or not re.search(r"\bad[jv]\.", info[1]):
                    m = None
            groups = [g for g in range(1, rx.groups + 1) if m.group(g)] if m else []
            if name == "so … that" and groups:
                groups = [1, 3]
            spans = [m.span(g) for g in groups]
            if not spans or not all(free(n, a, b) for a, b in spans):
                continue
            found += 1
            e = entries.setdefault(key, _entry(name, "pattern", zh=zh, examples=[]))
            for a, b in spans:
                mark(n, a, b, key)
            if not e["example"]:
                _set_example(e, sents, (n, *spans[0]), paragraphs, key=key)
            if len(e["examples"]) < MAX_PATTERN_EXAMPLES:
                e["examples"].append([sents[n][0], sents[n][1]])
        if found:
            entries[key]["count"] = found

    # 3. 单词
    wanted = WORD_LEVELS[WORD_LEVELS.index(min_level):] if min_level in WORD_LEVELS else WORD_LEVELS
    occur, lower, inner_cap = defaultdict(list), Counter(), Counter()
    for n, toks in enumerate(tokens):
        for j, (a, b, w) in enumerate(toks):
            base, info = lex.lookup(w)
            if not base or info[3] not in wanted or len(base) < 4 or base in _WORD_SKIP:
                continue
            if re.search(r"人名|男子名|女子名|姓氏|地名|\(=", info[1]):
                continue
            occur[base].append((n, a, b, w))
            if w[0].islower():
                lower[base] += 1
            elif j > 0:
                inner_cap[base] += 1
    pools = defaultdict(list)
    for base, spots in occur.items():
        if not lower[base] and inner_cap[base]:
            continue                    # 从不小写：专有名词
        spots = [x for x in spots if free(x[0], x[1], x[2])]
        if not spots:
            continue
        rank = lex.words[base][4]
        # 反复出现的先学；太常见（多半已认识）和太生僻（很少用到）的都往后放
        useful = min(rank, 12000) / 4000 if 0 < rank <= 25000 else 1.0
        score = min(len(spots), 4) + useful
        pools[sents[spots[0][0]][0]].append((score, base, spots))
    chosen = []
    for pool in pools.values():
        pool.sort(key=lambda x: (-x[0], x[1]))
        chosen += pool[:max_per_para]
    chosen.sort(key=lambda x: (-x[0], x[1]))
    for _, base, spots in chosen[:MAX_TOTAL_KEYWORDS]:
        ph, zh, en, level, _ = lex.words[base]
        e = entries[base] = _entry(base, level, phonetic=_ipa(ph), zh=zh, en=en, count=len(spots),
                                   forms=sorted({x[3].lower() for x in spots} - {base}))
        for n, a, b, _ in spots:
            mark(n, a, b, base)
        _set_example(e, sents, spots[0][:3], paragraphs)

    for _, _, s in sents:
        s["marks"].sort()
    for p in paragraphs:
        order = {m[2]: i for i, m in reversed(list(enumerate(m for s in p["sentences"] for m in s["marks"])))}
        p["keywords"].sort(key=lambda k: order.get(k, 0))
    return entries, stats


def _set_example(entry, sents, spot, paragraphs, key=None):
    pi, si, _ = sents[spot[0]]
    entry["example"] = [pi, si]
    paragraphs[pi]["keywords"].append(key or entry["key"])


_DETERMINERS = set("the a an my your his its our their".split())
_PARTICLES = set("up out off down away along on in over back through around about for into with at to".split())


def _match_phrases(lex, text, toks):
    out, i = [], 0
    low = [t[2].lower().replace("’", "'") for t in toks]
    while i < len(toks):
        found = None
        for cand in lex.phrases.get(low[i], []) + (
                lex.phrases.get(lex.base_of(low[i]), []) if lex.base_of(low[i]) != low[i] else []):
            end = i + len(cand)
            if end > len(toks):
                continue
            if not all(p == w or (p == "one's" and w in _POSSESSIVES)
                       for p, w in zip(cand[1:], low[i + 1:end])):
                continue
            # “spread the work out” 里 work 是名词，不是短语动词 work out
            if i and low[i - 1] in _DETERMINERS and cand[-1] in _PARTICLES:
                continue
            a, b = toks[i][0], toks[end - 1][1]
            if re.search(r"[,.;:!?\"“”—]", text[a:b]):
                continue
            # “look for” 后面紧跟 “ward” 之类不会发生；但 “get up to” 应优先于 “get up”，靠长度排序保证
            found = (a, b, " ".join(cand), len(cand))
            break
        if found:
            out.append(found[:3])
            i += found[3]
        else:
            i += 1
    return out


def _coverage(lex, tokens):
    """统计词数，以及「掌握到某级别时能看懂多少比例的词」。"""
    counts, unique = Counter(), defaultdict(set)
    total = 0
    for toks in tokens:
        for _, _, w in toks:
            total += 1
            base, info = lex.lookup(w)
            level = info[3] if info else "basic"      # 专名、缩写等不算生词
            counts[level] += 1
            if info:
                unique[level].add(base)
    known, coverage = counts["basic"], []
    for level in ("cet4", "cet6", "ielts"):
        known += counts[level]
        coverage.append({"level": level, "percent": round(100 * known / total, 1) if total else 100})
    return {"words": total, "coverage": coverage,
            "unique": {lv: len(unique[lv]) for lv in WORD_LEVELS}}


# --------------------------------------------------------------------------- #
# 近义词（联网，可有可无）
# --------------------------------------------------------------------------- #
def add_synonyms(entries, progress=None):
    """从免费词典 API 补充近义词；失败就留空，不影响其他内容。"""
    import requests

    lex = get_lexicon()
    todo = [e for e in entries.values() if e["category"] in WORD_LEVELS]
    session = requests.Session()
    state = {"down": False, "fails": 0}

    def fetch(entry):
        if state["down"]:
            return
        try:
            resp = session.get(SYNONYM_API + entry["key"], timeout=8)
            if resp.status_code == 429:
                state["down"] = True
                return
            data = resp.json() if resp.ok else []
        except Exception as exc:  # noqa: BLE001
            _dbg("synonyms failed:", entry["key"], exc)
            state["fails"] += 1
            state["down"] = state["fails"] >= 6      # 网络连不上就别让用户干等
            return
        syn = []
        for item in data if isinstance(data, list) else []:
            for meaning in item.get("meanings", []):
                syn += meaning.get("synonyms", [])
                for d in meaning.get("definitions", []):
                    syn += d.get("synonyms", [])
        # 只留常用词：词典里混有大量古语、冷僻词，学了也用不上
        entry["synonyms"] = [x for x in dict.fromkeys(syn)
                             if x != entry["key"] and 0 < lex.words.get(x, (0,) * 5)[4] <= 15000][:4]

    with ThreadPoolExecutor(max_workers=6) as pool:
        for i, _ in enumerate(pool.map(fetch, todo), 1):
            if progress:
                progress(i, len(todo))


# --------------------------------------------------------------------------- #
# 自动学习笔记
# --------------------------------------------------------------------------- #
def build_outline(paragraphs, sections=6):
    """内容脉络：把全文按时间等分，每部分摘一句最有代表性的原句。返回 [[段, 句], ...]。"""
    lex = get_lexicon()
    freq = Counter()
    rows = []
    for pi, p in enumerate(paragraphs):
        for si, s in enumerate(p["sentences"]):
            bases = [lex.base_of(w) for w in WORD_RE.findall(s["en"])]
            content = [b for b in bases if len(b) > 3 and b not in _COMMON]
            freq.update(set(content))
            rows.append((pi, si, s, bases, set(content)))
    if len(rows) < 4:
        return []
    n = min(sections, max(2, len(rows) // 5))
    size = len(rows) / n
    picked = []
    for k in range(n):
        part = rows[int(k * size):int((k + 1) * size)]
        best, best_score = None, -1.0
        for pi, si, s, bases, content in part:
            if not 7 <= len(bases) <= 32 or s["en"].rstrip("\"'”’").endswith("?"):
                continue
            score = sum(min(freq[b], 12) for b in content) / (len(bases) ** 0.6)
            if re.match(r"(Uh|Um|Yeah|Okay|So,? yeah|And|But|Or|Which|It|He|She|They|This|That)\b", s["en"]):
                score *= 0.75           # 离开上文就看不懂的句子
            if re.search(r"\b(?:um|uh|you know)\b", s["en"], re.I) or s["en"][0].islower():
                score *= 0.6
            if s["en"].rstrip()[-1:] in ",;:":
                score *= 0.6            # 只是长句的一截
            if score > best_score:
                best, best_score = [pi, si], score
        if best:
            picked.append(best)
    return picked


_COMMON = set("""that this with have from they them then than were what when where which while will would
could should about there their your just like really going want know think thing things some more most much
many very also because been being before after into over only other such make made said says tell told come
came goes gone here okay yeah well right back down good time people something anything everything nothing
someone take took look looked looking even still actually kind sort little these those does doing done didn't
don't can't it's i'm that's you're they're we're there's he's she's what's let's gonna wanna""".split())
