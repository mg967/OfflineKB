# 把 OfflineKB 接给 AI（Agent 接入说明）

这套东西的设计目标是「模型的离线外挂记忆」：断网时也能查命令、认文件、翻术语，不用把大量说明塞进提示词，按需检索即可。

## 1. 系统提示里加这一段

```text
你有一个本地离线知识库（OfflineKB），运行在用户的设备上，不联网。
需要查命令、认文件类型、解释报错、翻译术语时，先查库，不要凭记忆猜：

- kb_search(query, domain?, lang?, limit=5)   检索条目
- kb_cmd(query)                               命令速查（按平台给变体）
- kb_bin(path)                                按文件魔数识别类型
- kb_translate(in_path, out_path, from="en", to="zh")  离线翻译 JSON

规则：
1) 先用 kb_search 拿到条目的正文，再按正文里的命令/路径执行，不要自行改写参数；
2) kb_translate 返回的覆盖率低于 100% 时，未命中的字符串会保留原文，你要主动告诉用户；
3) 库里没有的东西就直说没有，别编造条目 id。
```

## 2. 工具 JSON Schema

```json
[
  {
    "name": "kb_search",
    "description": "在本地离线知识库中检索条目（命令/代码/文件魔数/平台知识/报错/术语/语言）。返回多行纯文本。",
    "parameters": {
      "type": "object",
      "properties": {
        "query":  {"type": "string", "description": "关键词，越短越准；支持中文"},
        "domain": {"type": "string", "enum": ["cli", "code", "bin", "dev", "err", "glossary", "phrase", "lang"]},
        "lang":   {"type": "string", "description": "只查某个语种/程序语言，如 ja、kotlin"},
        "limit":  {"type": "integer", "default": 5}
      },
      "required": ["query"]
    }
  },
  {
    "name": "kb_cmd",
    "description": "命令速查：adb / Termux / Linux / git / ffmpeg 等，含 Android 与桌面差异和常见坑。",
    "parameters": {
      "type": "object",
      "properties": {"query": {"type": "string"}, "limit": {"type": "integer", "default": 2}},
      "required": ["query"]
    }
  },
  {
    "name": "kb_bin",
    "description": "读文件头魔数识别文件类型（APK/DEX/ELF/moc3/图片/压缩包…），并给出结构说明与可用工具。",
    "parameters": {
      "type": "object",
      "properties": {"path": {"type": "string"}},
      "required": ["path"]
    }
  },
  {
    "name": "kb_translate",
    "description": "离线翻译 JSON（保留嵌套结构与 %s / %1$s / {0} / \\n / §c 占位符），返回覆盖率统计。术语级，不重排语序。",
    "parameters": {
      "type": "object",
      "properties": {
        "in_path":  {"type": "string"},
        "out_path": {"type": "string"},
        "from": {"type": "string", "default": "en"},
        "to":   {"type": "string", "default": "zh",
                 "description": "zh zh-TW ja ko ru uk fr de es pt it nl pl cs ro hu el tr ar fa he hi th vi id ms fil sw sv fi"}
      },
      "required": ["in_path", "out_path"]
    }
  }
]
```

## 3. 在应用里怎么落地（Android）

两种接法，任选：

**A. 直接调 Python（推荐，零改造）**
Termux 里跑：
```bash
kb search "UnsatisfiedLinkError" --json
```
应用用 `Runtime.exec` 或 Termux 的 `RUN_COMMAND` intent 调用，读 stdout 即可。命令输出是给人看的多行文本，直接塞进上下文。

**B. 打包进 APK（适合纯离线分发）**
1. 把 `kb.sqlite3` 放进 `assets/`；
2. 首次启动复制到 `filesDir`；
3. 用 Chaquopy / 自带的 python 运行时执行 `kb.py`，或直接用 Java 的 SQLiteDatabase 打开库、跑同样的 SQL（`SELECT ... FROM entries WHERE key LIKE ?`）。

库结构就一张表 `entries(id, domain, lang, key, title, body, tags, aliases, source)`，外加 FTS5 虚表 `entries_fts`，不依赖任何扩展。

## 4. 效果预期

- 查命令、认文件、解释常见报错：近乎确定性的答案，比模型自由发挥可靠；
- 翻译：短句 + 固定术语（如 Minecraft `en_us.json`）可用；长段落只能给草稿，务必把覆盖率告诉用户；
- 全部离线，无网络请求，无第三方依赖，数据可读可改。
