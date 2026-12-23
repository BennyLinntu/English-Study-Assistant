#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 ECDICT 的 ecdict.csv 精简成项目内置的 data/ecdict_lite.tsv.gz。

平时不需要运行；只有想更新词典时才用：
    python tools/build_dictionary.py path/to/ecdict.csv

保留三类词条：
    1. 带考试标签的单词（中考/高考/四级/六级/考研/雅思/托福/GRE）
    2. 词频前 40000 的单词（没有考试标签的归为“拓展”）
    3. 常用短语：动词短语、介词短语、习语
ECDICT: https://github.com/skywind3000/ECDICT （MIT，见 data/ECDICT-LICENSE.txt）
"""

import csv
import gzip
import os
import re
import sys

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                   "data", "ecdict_lite.tsv.gz")
MAX_RANK = 40000

PARTICLES = set("""up down out off on in over away back through along around across by for with
into to about after at from of forward together apart aside ahead behind against upon under
without onto towards toward round""".split())
PREPOSITIONS = set("""in on at by for with without from to under over out of off as beyond within
against after before behind between through throughout up all""".split())
# 只由虚词组成、或太基础而不值得讲解的组合
TRIVIAL = set("""in the|of the|to the|on the|at the|for the|to be|as a|in a|for a|of a|as the|by the
have to|go to|go in|go on to|come to|come from|come in|come here|get to|get in|be in|be on|be at|be of
be to|be for|be about|be with|be from|do in|do with|do to|do for|do it|say to|say in|see in|look at|look in
go for|go with|go at|go by|go from|have on|have in|have a|want in|want to|want for|want out|use of|use to
used to|up to|in it|on it|at it|of it|for it|to it|with it|by it|in that|for that|by that|in this|with this
as is|as it is|as for|as to|as if|as well|all in|all the|all of|all but|out of|up in|up and|up on|up for
from the|with the|with a|in one|in all|in two|at one|for one|on one|by one|to one|to do|to do with
in on|in for|on to|on for|out in|out for|out to|on in|in at|by and|by and by|for all|for and|to and fro
like to|like for|make for|make in|make to|take to|take in|take on|take for|take from|put in|put to
give to|give in to|tell on|tell of|think of|think about|think in|know about|know of|talk to|talk with|talk about
listen to|speak to|speak with|speak of|speak in|live in|live at|live on|live by|work in|work at|work for
play with|play in|play on|play at|sit on|sit in|sit at|stand in|stand on|write to|write in|write about
hear of|hear from|hear about|ask for|ask about|ask to|ask in|start to|start with|start from|start in
stop in|stop by|stop at|stop to|stop for|move to|move in|move on|move from|need to|need for|try to|try on
try for|help in|help with|help to|help out|do up|do by|at that|in time to|right to|right in|right on
right of|right for|right up|first of|first in|well in|well on|like in|time in|time for|time of|time to
call in|call for|call on|call to|open to|open on|open in|close to|close in|close by|close on|end in|end on
end to|end for|part of|part with|part in|part from|set to|set in|set on|set for|set of|set with|set by
let in|let on|let out|let off|let to|run in|run to|run on|run for|run by|run with|lead in|lead on|lead to
place in|place on|place of|change to|change in|change of|change for|change into|change from|point in|point of
point to|point at|show in|show up in|name of|name for|name in|name after|state of|state in|name to|state to
be in the|by the way of|all at|all for|all on|all to|all up|all by|all over the|all day|all right|all this
all that|all one|all night|all year|all you|all time|with that|with it all|for you|to you|with you|in you
on my|in my|of my|for my|in there|in here|over there|out there|up there|from there|from here|to here
down in|down to|down on|down for|off to|off in|over in|over to|over on|over the|under the|through the|after the
before the|behind the|between the|at work in|for good or|be able|be it|be up|be out|be off|be over|be down
be back|be away|be through|be after|be along|be around|be by|be into|be under|be round|be behind|be against
get at|get on|get off|get by|get for|get from|get with|get of|get about|see to|see about|see of|see for
see from|see with|see at|see by|say for|say on|say about|say with|say of|look to|look on|look for|look from
look with|look of|have at|have for|have with|have of|have about|have from|have by|have up|have out|have off""".replace("\n", "|").split("|"))

# 高频但确实值得讲的短语，不受上面规则影响
ALWAYS = set("""look forward to|get rid of|take for granted|make sense|make sure|by the way|as well as
no longer|no matter|no wonder|so far|sooner or later|once upon a time|other than|rather than|more or less
every now and then|now and then|let alone|at least|at all|in fact|of course|used to doing|as soon as
as long as|as far as|even though|even if|instead of|because of|due to|according to|such as|a bit of
a great deal|a great deal of|a number of|plenty of|a couple of|the other day|first of all|all of a sudden
all along|all over|all the same|in order to|in case|in case of|on purpose|on the other hand|not at all
nothing but|anything but|next to|thanks to|had better|would rather|by all means|be used to|be about to
be supposed to|be fond of|be aware of|be capable of|be likely to|be bound to|be up to|be made of
be responsible for|be familiar with|be worth|get used to|get away with|get along with|get over|get through
look after|look for|look into|look up|look up to|look down on|look out|carry on|carry out|go on|go off
go over|go through|go ahead|give in|give up|give away|give off|give out|come across|come up with|come up
come true|come out|come along|come over|come about|take off|take over|take up|take after|take place
take part in|take care of|take advantage of|take into account|take it easy|take on|take in|put off|put on
put out|put up|put up with|put away|put down|set up|set off|set out|set aside|set about|turn up|turn down
turn out|turn into|turn on|turn off|turn over|turn to|bring up|bring about|bring out|break down|break up
break out|break into|break in|break through|call off|call up|call for|call on|let down|let go|let go of
run out of|run into|run away|run out|run over|hold on|hold up|hold back|hang on|hang out|hang up|show up
show off|end up|figure out|find out|point out|work out|make out|make up|make up for|make fun of
make use of|make a difference|make a living|pick up|pick out|drop off|drop out|drop by|cut off|cut down on
keep up with|keep on|keep an eye on|keep in mind|keep track of|bear in mind|think over|catch up with
catch up|fall apart|fall behind|fall in love|fall asleep|fed up|fed up with|get up|get back|get out|get into
get together|get on with|stand out|stand for|stand by|stick to|rely on|depend on|deal with|consist of
result in|lead to|contribute to|refer to|apply for|insist on|concentrate on|focus on|belong to
suffer from|prevent from|account for|pay attention to|pay off|sort out|settle down|slow down|calm down
cheer up|grow up|wake up|give birth to|lose weight|lose touch with|in terms of|in spite of|in addition to
in charge of|in favor of|in favour of|in front of|in the end|in the first place|in the long run|in advance
in common|in detail|in general|in particular|in person|in public|in return|in vain|in turn|in time
on time|on average|on behalf of|on board|on duty|on earth|on fire|on foot|on the contrary|on the spot
on the verge of|on the way|on top of|at first|at last|at once|at times|at random|at risk|at ease
at the same time|at the moment|at the expense of|at the mercy of|by accident|by chance|by far|by heart
by mistake|by no means|by means of|for good|for instance|for the sake of|for the time being|from time to time
from now on|out of date|out of order|out of the blue|out of the question|over and over|under control
up to date|with regard to|without doubt|as a matter of fact|as a result|as a result of|as a rule
as a whole|as if|as though|as usual|as well|as for|break the ice|piece of cake|a piece of cake
under the weather|hit the road|once in a while|spill the beans|kill time|or so|sort of|kind of""".replace("\n", "|").split("|"))

FIELD_LABEL = re.compile(r"^\s*\[(?!俚|口|美|英|古)[^\]]{1,6}\]")


def rank_of(row):
    vals = [int(row[k]) for k in ("frq", "bnc") if (row[k] or "0").isdigit() and int(row[k]) > 0]
    return min(vals) if vals else 0


def clean_zh(text, max_lines=3):
    """去掉 [网络]/[医]/[计] 等专业或网络释义，除非只剩它们。"""
    lines = [ln.strip() for ln in text.replace("\\n", "\n").split("\n") if ln.strip()]
    good = [ln for ln in lines if not FIELD_LABEL.match(ln)]
    lines = good or [FIELD_LABEL.sub("", ln).strip() for ln in lines]
    out = []
    for ln in lines[:max_lines]:
        ln = re.sub(r"\s+", " ", ln)
        parts = re.split(r"[,，;；]\s*", ln)
        out.append("，".join(p.strip() for p in parts[:4] if p.strip()))
    return "；".join(o for o in out if o)


def clean_en(text):
    first = text.replace("\\n", "\n").split("\n")[0].strip()
    first = re.sub(r"^([a-z]{1,4})\.?\s+", lambda m: {
        "s": "adj. ", "a": "adj. ", "r": "adv. ", "n": "n. ", "v": "v. "}.get(m.group(1), m.group(0)), first)
    return first[:160]


def tidy(s):
    return re.sub(r"[\t\r\n]+", " ", s or "").strip()


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    with open(sys.argv[1], encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))

    words, by_word = [], {}
    for r in rows:
        w = r["word"]
        by_word[w] = r
        if not re.fullmatch(r"[a-z]+(?:[-'][a-z]+)*", w) or not r["translation"].strip():
            continue
        rank = rank_of(r)
        if r["tag"].strip() or 0 < rank <= MAX_RANK:
            words.append((w, r, rank))
    single = {w: (r, rank) for w, r, rank in words}

    def common_verb(w):
        hit = single.get(w)
        return bool(hit and 0 < hit[1] <= 6000 and re.search(r"\b(v|vt|vi|aux)\.", hit[0]["translation"]))

    def known(w):
        return w in PARTICLES or w in PREPOSITIONS or w in ("a", "an", "the", "one's", "and", "or", "no", "it") \
            or (w in single and 0 < single[w][1] <= 8000)

    phrases = []
    for r in rows:
        w = r["word"]
        if w in ALWAYS:
            phrases.append((w, r))
            continue
        if " " not in w or w in TRIVIAL or not re.fullmatch(r"[a-z]+(?: (?:[a-z]+|one's)){1,4}", w):
            continue
        parts = w.split()
        raw = r["translation"].strip()
        if not raw or not all(known(p) for p in parts):
            continue
        lines = [ln for ln in raw.replace("\\n", "\n").split("\n") if ln.strip()]
        if all(FIELD_LABEL.match(ln) for ln in lines):
            continue            # 只有网络/专业释义：多半是普通词组，不是习语
        if all(p in PARTICLES or p in PREPOSITIONS for p in parts):
            continue
        verb_phrase = common_verb(parts[0]) and (
            (len(parts) <= 3 and all(p in PARTICLES for p in parts[1:]))
            or (len(parts) >= 3 and (parts[1] in ("a", "an", "the", "one's", "no") or "one's" in parts)))
        prep_phrase = parts[0] in PREPOSITIONS and (
            len(parts) >= 3 or (len(parts) == 2 and parts[1] not in ("a", "an", "the", "it")))
        if verb_phrase or prep_phrase:
            phrases.append((w, r))

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    count = 0
    # mtime=0：同样的输入得到完全相同的文件，避免无意义的 git diff
    with open(OUT, "wb") as raw_fh, gzip.GzipFile(fileobj=raw_fh, mode="wb", mtime=0) as gz:
        def emit(kind, w, r, rank):
            row = [kind, w, tidy(r["phonetic"]), clean_zh(r["translation"]), tidy(clean_en(r["definition"])),
                   r["tag"].strip(), str(rank), r["exchange"].strip()]
            gz.write(("\t".join(tidy(c) for c in row) + "\n").encode("utf-8"))

        for w, r, rank in sorted(words):
            emit("w", w, r, rank)
            count += 1
        for w, r in sorted(phrases):
            emit("p", w, r, 0)
            count += 1
    missing = sorted(p for p in ALWAYS if p not in by_word)
    print(f"单词 {len(words)}，短语 {len(phrases)}，共 {count} 条 → {OUT}"
          f"（{os.path.getsize(OUT) / 1e6:.1f} MB）")
    if missing:
        print("ECDICT 中没有的短语：", ", ".join(missing))


if __name__ == "__main__":
    main()
