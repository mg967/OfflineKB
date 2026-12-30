#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
OfflineKB · 本地离线知识库（纯 stdlib，无第三方依赖）

用法：
  python3 kb.py build                          # 从 data/*.jsonl 建库（kb.sqlite3）
  python3 kb.py search 关键词 [--domain cli] [--lang zh] [-n 10] [--json]
  python3 kb.py get <id>
  python3 kb.py cmd "adb install"              # 命令速查（按平台给变体）
  python3 kb.py bin <文件>                     # 按魔数识别文件类型 + 说明
  python3 kb.py translate in.json out.json [--from en --to zh | --from zh --to en] [--stats]
  python3 kb.py stats

设计原则：
  - 纯离线：不联网、不依赖 pip，手机上用 Termux 的 python 直接跑
  - 单文件引擎 + 纯文本数据（jsonl），数据可读可改可 PR
  - 搜索优先用 SQLite FTS5，环境不支持时自动退回 LIKE 扫描
"""
import argparse
import json
import os
import re
import sqlite3
import sys
import unicodedata

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(ROOT, "data")
DB = os.path.join(ROOT, "kb.sqlite3")

SCHEMA = """
CREATE TABLE IF NOT EXISTS entries(
  id TEXT PRIMARY KEY,
  domain TEXT,        -- lang / code / cli / bin / dev / err / glossary / phrase
  lang TEXT,          -- 该条目描述的对象语言（程序语言码 / 人类语言码）或输出语种
  key TEXT,           -- 检索主键，比如命令名、文件魔数、术语原文
  title TEXT,
  body TEXT,
  tags TEXT,
  aliases TEXT,
  source TEXT
);
CREATE INDEX IF NOT EXISTS idx_domain ON entries(domain);
CREATE INDEX IF NOT EXISTS idx_lang ON entries(lang);
CREATE INDEX IF NOT EXISTS idx_key ON entries(key);
"""

FTS_SCHEMA = """
CREATE VIRTUAL TABLE IF NOT EXISTS entries_fts USING fts5(
  key, title, body, tags, aliases, content='entries', content_rowid='rowid', tokenize='unicode61'
);
"""


def die(msg):
    sys.stderr.write(msg.rstrip() + "\n")
    sys.exit(1)


def load_jsonl(path):
    out = []
    with open(path, encoding="utf-8") as f:
        for ln, line in enumerate(f, 1):
            line = line.strip()
            if not line or line.startswith("//"):
                continue
            try:
                out.append(json.loads(line))
            except Exception as e:
                die("%s:%d 不是合法 JSON：%s" % (path, ln, e))
    return out


def norm_list(v):
    """tags/aliases 允许写字符串或列表；字符串按空白切成多个记号"""
    if v is None:
        return []
    if isinstance(v, str):
        return v.split()
    out = []
    for x in v:
        out.extend(str(x).split())
    return out


def iter_data():
    if not os.path.isdir(DATA):
        die("找不到 data/ 目录")
    for name in sorted(os.listdir(DATA)):
        if name.endswith(".jsonl"):
            for e in load_jsonl(os.path.join(DATA, name)):
                yield e


def cmd_build(args):
    entries = []
    seen = set()
    for e in iter_data():
        eid = e.get("id")
        if not eid:
            die("有条目没有 id：%r" % (e,))
        if eid in seen:
            die("id 重复：%s" % eid)
        seen.add(eid)
        entries.append({
            "id": eid,
            "domain": e.get("domain", ""),
            "lang": e.get("lang", ""),
            "key": e.get("key", ""),
            "title": e.get("title", ""),
            "body": e.get("body", ""),
            "tags": " ".join(norm_list(e.get("tags"))),
            "aliases": " ".join(norm_list(e.get("aliases"))),
            "source": e.get("source", "builtin"),
        })

    if os.path.exists(DB):
        os.remove(DB)
    con = sqlite3.connect(DB)
    con.executescript(SCHEMA)
    fts = True
    try:
        con.executescript(FTS_SCHEMA)
    except sqlite3.OperationalError:
        fts = False
    con.executemany(
        "INSERT INTO entries(id,domain,lang,key,title,body,tags,aliases,source)"
        " VALUES(:id,:domain,:lang,:key,:title,:body,:tags,:aliases,:source)", entries)
    if fts:
        con.execute("INSERT INTO entries_fts(entries_fts) VALUES('rebuild')")
    con.commit()

    doms = {}
    for e in entries:
        doms[e["domain"]] = doms.get(e["domain"], 0) + 1
    con.close()
    print("已建库 %s" % DB)
    print("条目 %d 条，FTS5 %s" % (len(entries), "可用" if fts else "不可用（退回 LIKE 搜索）"))
    for k in sorted(doms):
        print("  %-10s %d" % (k, doms[k]))


def open_db():
    if not os.path.exists(DB):
        die("还没建库，先跑：python3 kb.py build")
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    return con


def has_fts(con):
    try:
        con.execute("SELECT 1 FROM entries_fts LIMIT 1")
        return True
    except sqlite3.OperationalError:
        return False


def cmd_search(args):
    con = open_db()
    q = args.query.strip()
    if not q:
        die("要给个关键词")
    where = []
    params = {}
    if args.domain:
        where.append("e.domain = :domain")
        params["domain"] = args.domain
    if args.lang:
        where.append("e.lang = :lang")
        params["lang"] = args.lang
    cond = (" AND " + " AND ".join(where)) if where else ""
    rows = []
    if has_fts(con):
        # FTS 语法里的特殊字符要清掉，避免用户输入把查询搞崩
        safe = re.sub(r'["\*\^\-:()]', " ", q)
        terms = [t for t in re.split(r"\s+", safe) if t]
        fq = " OR ".join('"%s"' % t.replace('"', "") for t in terms)
        sql = ("SELECT e.*, bm25(entries_fts) AS score FROM entries_fts"
               " JOIN entries e ON e.rowid = entries_fts.rowid"
               " WHERE entries_fts MATCH :fq" + cond.replace("e.", "e.") +
               " ORDER BY score LIMIT :lim")
        params["fq"] = fq
        params["lim"] = args.limit
        try:
            rows = con.execute(sql, params).fetchall()
        except sqlite3.OperationalError:
            rows = []
    if not rows:
        like = "%" + q + "%"
        params2 = dict(params)
        params2["like"] = like
        sql = ("SELECT e.* FROM entries e WHERE (e.key LIKE :like OR e.title LIKE :like"
               " OR e.body LIKE :like OR e.aliases LIKE :like)" + cond +
               " ORDER BY length(e.body) LIMIT :lim")
        params2["lim"] = args.limit
        rows = con.execute(sql, params2).fetchall()

    if not rows:
        print("没有命中：%s" % q)
        print("提示：换个更短的关键词，或 --domain cli/code/bin/lang/dev/err/glossary/phrase")
        return
    if args.json:
        print(json.dumps([dict(r) for r in rows], ensure_ascii=False, indent=2))
        return
    for r in rows:
        print("─" * 46)
        if r["domain"] in ("phrase", "glossary"):
            # 短语/术语：key 是原文，body 是译文，title 只是目标语种
            print("[%s/%s→%s] %s → %s" % (r["domain"], r["lang"], r["title"], r["key"], r["body"]))
        else:
            print("[%s/%s] %s  (%s)" % (r["domain"], r["lang"] or "-", r["title"] or r["key"], r["id"]))
            if r["body"]:
                print(r["body"].rstrip())


def cmd_get(args):
    con = open_db()
    r = con.execute("SELECT * FROM entries WHERE id = ?", (args.id,)).fetchone()
    if not r:
        die("没有这个 id：%s" % args.id)
    print(json.dumps(dict(r), ensure_ascii=False, indent=2))


def cmd_cmd(args):
    con = open_db()
    q = args.query.strip()
    first = q.split()[0] if q.split() else q
    cand = con.execute(
        "SELECT * FROM entries WHERE domain='cli' AND (key LIKE ? OR title LIKE ? OR aliases LIKE ?)",
        ("%" + first + "%", "%" + q + "%", "%" + q + "%")).fetchall()

    def rank(r):
        k = (r["key"] or "").lower()
        ql = q.lower()
        if k == ql:
            g = 0
        elif ql.startswith(k):
            g = 1                      # "adb install" 以 "adb install" 开头
        elif k.startswith(ql):
            g = 2
        elif ql.split()[0] in k:
            g = 3
        else:
            g = 4
        return (g, len(k))

    rows = sorted(cand, key=rank)[:args.limit]
    if not rows:
        rows = con.execute(
            "SELECT * FROM entries WHERE domain='cli' AND body LIKE ? LIMIT ?",
            ("%" + q + "%", args.limit)).fetchall()
    if not rows:
        print("没找到命令：%s" % q)
        return
    for r in rows:
        print("─" * 46)
        print(r["title"] or r["key"])
        print(r["body"].rstrip())


def cmd_bin(args):
    path = args.file
    if not os.path.exists(path):
        die("文件不存在：%s" % path)
    with open(path, "rb") as f:
        head = f.read(1024)
    con = open_db()
    rows = con.execute("SELECT * FROM entries WHERE domain='bin'").fetchall()
    best = None
    best_len = 0
    filled = [0] * (len(head) + 1)
    for r in rows:
        for sig in (r["aliases"] or "").split():
            off = 0
            m = re.match(r"@([0-9]+):(.+)$", sig)
            if m:
                off = int(m.group(1))
                sig = m.group(2)
            if sig.startswith("0x"):
                sig = sig[2:]
            if not re.fullmatch(r"[0-9A-Fa-f]{2,}", sig):
                continue
            try:
                raw = bytes.fromhex(sig)
            except ValueError:
                continue
            if off + len(raw) > len(head):
                continue
            if head[off:off + len(raw)] == raw and len(raw) >= best_len:
                best, best_len = r, len(raw)
    if not best:
        print("没识别出类型（前 16 字节：%s）" % head[:16].hex())
        return
    print("识别：%s  [%s]" % (best["title"], best["id"]))
    print(best["body"].rstrip())
    # ZIP 家族细分：里面有什么就说什么
    if best["id"] == "bin_zip":
        with open(path, "rb") as f:
            blob = f.read(2 * 1024 * 1024)
        marks = []
        if b"AndroidManifest.xml" in blob:
            marks.append("APK")
        if b"classes.dex" in blob or b"classes2.dex" in blob:
            marks.append("含 classes.dex")
        if b"META-INF/MANIFEST.MF" in blob:
            marks.append("JAR")
        if b"\x00word/document.xml" in blob or b"word/document.xml" in blob:
            marks.append("DOCX")
        if marks:
            print("细分：%s" % " · ".join(marks))
    if best["tags"]:
        print("标签：%s" % best["tags"])


# ---------------------------------------------------------------- 离线翻译
KEEP_AS_IS = re.compile(r"^(?:[\s\W]*$)")
PLACEHOLDER = re.compile(r"(\{[^{}]*\}|%[sd]|%[0-9]+\$[sd]|\\n|\\t|§.)")


def split_keep(text):
    parts = []
    idx = 0
    for m in PLACEHOLDER.finditer(text):
        if m.start():
            parts.append((text[idx:m.start()], False))
        parts.append((m.group(0), True))
        idx = m.end()
    if idx < len(text):
        parts.append((text[idx:], False))
    return parts


LANGS = ("en", "zh")


def load_table(con, from_lang, to_lang):
    """中英对照表：短语 + 术语，key 原文 -> 译文；zh->en 方向由反向索引生成"""
    src_lang, src_title = ("en", "zh") if (from_lang, to_lang) == ("zh", "en") else (from_lang, to_lang)
    pairs = []
    for domain in ("phrase", "glossary"):
        for r in con.execute(
                "SELECT key, body FROM entries WHERE domain=? AND lang=? AND title=?",
                (domain, src_lang, src_title)):
            k, v = r["key"].strip(), r["body"]
            if k and v:
                pairs.append((k, v))
    if from_lang == "zh" and to_lang == "en":
        # 中文没有空格分词，只能整句/术语命中：反向索引，丢弃一对多
        rev, dup = {}, set()
        for k, v in pairs:
            z = v.strip()
            if z in rev:
                dup.add(z)
            else:
                rev[z] = k
        return {k: v for k, v in rev.items() if k not in dup}
    table = {}
    for k, v in pairs:
        table.setdefault(k.lower(), v)
    return table


def translate_text(text, table, cache, stats):
    if text is None:
        return None
    raw = text.strip()
    if not raw or KEEP_AS_IS.match(text):
        return text
    low = raw.lower()
    if low in cache:
        stats["cache"] += 1
        return cache[low]
    if low in table:
        stats["hit"] += 1
        cache[low] = table[low]
        return table[low]

    # 带占位符的句子：只替换占位符以外的片段，保持顺序与空格
    parts = split_keep(text)
    if any(keep for _, keep in parts):
        out = []
        changed = False
        for seg, is_ph in parts:
            if is_ph:
                out.append(seg)
                continue
            head = seg[:len(seg) - len(seg.lstrip())]
            tail = seg[len(seg.rstrip()):]
            core = seg.strip()
            cand = [core, core.rstrip(":：.。…!！?？,，")]
            hit = None
            for c in cand:
                if c and c.lower() in table:
                    hit = table[c.lower()]
                    break
            if hit is not None:
                out.append(head + hit + tail)
                changed = True
            else:
                out.append(seg)
        stats["partial" if changed else "miss"] += 1
        res = "".join(out)
        cache[low] = res
        return res

    # 词级：贪心多词匹配（"Fire Resistance" 这种词组整体命中），再退回单词
    tokens = re.split(r"(\s+|[\.,;:!?/\\|()\[\]{}<>\"'`]+)", text)
    # 只保留非分隔符的"词"，同时记住前后分隔符，便于还原
    pieces = []
    for t in tokens:
        if not t:
            continue
        if re.fullmatch(r"(?:\s+|[\.,;:!?/\\|()\[\]{}<>\"'`]+)", t):
            pieces.append((t, True))
        else:
            pieces.append((t, False))
    out = []
    changed = False
    i = 0
    while i < len(pieces):
        tok, is_sep = pieces[i]
        if is_sep:
            out.append(tok)
            i += 1
            continue
        # 向后连接 1~4 个词（中间跳过一个空格）做最长匹配
        matched_len = 0
        matched_val = None
        for take in range(4, 0, -1):
            words = []
            j = i
            ok = True
            while len(words) < take:
                if j >= len(pieces):
                    ok = False
                    break
                w, sep = pieces[j]
                if sep:
                    if w.isspace():
                        j += 1
                        continue
                    ok = False
                    break
                words.append(w)
                j += 1
            if not ok or len(words) != take:
                continue
            phrase = " ".join(words).lower()
            if phrase in table:
                matched_len = j
                matched_val = table[phrase]
                break
        if matched_val is not None:
            out.append(matched_val)
            i = matched_len
            changed = True
        else:
            out.append(tok)
            i += 1
    if changed:
        stats["word"] += 1
        res = "".join(out).replace("： ", "：").replace(": ", ":")
    else:
        stats["miss"] += 1
        res = text
    cache[low] = res
    return res


def walk(obj, table, cache, stats, keep_untranslated):
    if isinstance(obj, dict):
        return {k: walk(v, table, cache, stats, keep_untranslated) for k, v in obj.items()}
    if isinstance(obj, list):
        return [walk(v, table, cache, stats, keep_untranslated) for v in obj]
    if isinstance(obj, str):
        res = translate_text(obj, table, cache, stats)
        if res == obj and not keep_untranslated:
            stats["untranslated"] += 1
        return res
    return obj


def cmd_translate(args):
    con = open_db()
    if not os.path.exists(args.input):
        die("找不到输入文件：%s" % args.input)
    with open(args.input, encoding="utf-8") as f:
        data = json.load(f)
    cache = {}
    if args.cache and os.path.exists(args.cache):
        try:
            with open(args.cache, encoding="utf-8") as f:
                cache = json.load(f)
        except Exception:
            cache = {}
    if args.from_lang not in LANGS or args.to_lang not in LANGS:
        die("本库只保留中英对照：--from / --to 只能是 en 或 zh（你给的是 %s→%s）"
            % (args.from_lang, args.to_lang))
    table = load_table(con, args.from_lang, args.to_lang)
    if not table:
        die("库里没有 %s→%s 的对照表，检查 data/phrase.jsonl 与 data/glossary_en_zh.jsonl"
            % (args.from_lang, args.to_lang))
    stats = {"hit": 0, "partial": 0, "word": 0, "miss": 0, "cache": 0, "untranslated": 0}
    out = walk(data, table, cache, stats, args.keep_untranslated)
    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    if args.cache:
        with open(args.cache, "w", encoding="utf-8") as f:
            json.dump(cache, f, ensure_ascii=False)
    total = sum(stats[k] for k in ("hit", "partial", "word", "miss", "cache"))
    good = stats["hit"] + stats["partial"] + stats["word"] + stats["cache"]
    print("已写出 %s" % args.output)
    print("术语条目 %d 条" % len(table))
    print("字符串 %d 个：整句命中 %d，部分替换 %d，逐词替换 %d，未命中 %d，缓存 %d"
          % (total, stats["hit"], stats["partial"], stats["word"], stats["miss"], stats["cache"]))
    if total:
        print("覆盖率 %.1f%%（未命中的保留原文）" % (100.0 * good / total))


def cmd_stats(args):
    con = open_db()
    print("库文件：%s（%.1f KB）" % (DB, os.path.getsize(DB) / 1024.0))
    print("%-10s %6s" % ("domain", "count"))
    for r in con.execute("SELECT domain, COUNT(*) c FROM entries GROUP BY domain ORDER BY c DESC"):
        print("%-10s %6d" % (r["domain"], r["c"]))
    print("%-10s %6s" % ("lang", "count"))
    for r in con.execute("SELECT lang, COUNT(*) c FROM entries WHERE lang<>'' GROUP BY lang ORDER BY c DESC LIMIT 15"):
        print("%-10s %6d" % (r["lang"], r["c"]))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="kb", description="OfflineKB 本地离线知识库")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("build", help="从 data/*.jsonl 建库")

    p = sub.add_parser("search", help="搜索条目")
    p.add_argument("query")
    p.add_argument("--domain")
    p.add_argument("--lang")
    p.add_argument("-n", "--limit", type=int, default=8)
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("get", help="按 id 取整条")
    p.add_argument("id")

    p = sub.add_parser("cmd", help="命令速查")
    p.add_argument("query")
    p.add_argument("-n", "--limit", type=int, default=2)

    p = sub.add_parser("bin", help="按魔数识别文件")
    p.add_argument("file")

    p = sub.add_parser("translate", help="离线翻译 JSON（保留结构与占位符）")
    p.add_argument("input")
    p.add_argument("output")
    p.add_argument("--from", dest="from_lang", default="en")
    p.add_argument("--to", dest="to_lang", default="zh", help="只能是 en 或 zh（本库只保留中英对照）")
    p.add_argument("--cache")
    p.add_argument("--keep-untranslated", action="store_true", default=True)
    p.add_argument("--stats", action="store_true")

    sub.add_parser("stats", help="统计")

    args = ap.parse_args(argv)
    fn = {
        "build": cmd_build, "search": cmd_search, "get": cmd_get, "cmd": cmd_cmd,
        "bin": cmd_bin, "translate": cmd_translate, "stats": cmd_stats,
    }[args.cmd]
    fn(args)


if __name__ == "__main__":
    main()
