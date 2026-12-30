# OfflineKB · 本地离线知识库

一个**完全离线**、拿来就用的知识库 + 命令行工具。不需要网络、不需要 pip 装依赖（纯 Python 标准库），在手机 Termux 上也能跑。

目标很具体：**让 AI（或你自己）在断网状态下也能查命令、认文件、翻术语、写代码模板。**

```bash
python3 kb.py search "UnsatisfiedLinkError"        # 查报错
python3 kb.py cmd "adb install"                    # 命令速查（含平台差异）
python3 kb.py bin app.apk                          # 按魔数认文件
python3 kb.py translate en_us.json zh_cn.json      # 离线翻译 JSON（保留结构与占位符）
```

## 里面有什么

| 数据域 | 条目 | 内容 |
|---|---|---|
| `cli` | 68 | 命令速查：adb / Termux / Linux / git / ffmpeg / sqlite3 / 反编译工具链，每条都写清 Android 与桌面的差异和坑 |
| `code` | 26 | 编程语言速查：Kotlin、Java、Python、C/C++、Rust、Go、JS/TS、Bash、PowerShell、C#、PHP、Ruby、Swift、Dart、Lua、SQL、HTML/CSS、JSON/YAML/XML、Smali、ARM64/x86 汇编 |
| `bin` | 61 | 文件魔数与结构：ELF/DEX/APK/ZIP/各类压缩包/图片音视频/PE/Mach-O/moc3/GLB/NBT/Android boot/sparse/ext4/VDEX/OAT… 连 ZIP 家族都会再细分出 APK / JAR / DOCX |
| `dev` | 25 | 平台知识：存储路径、分区存储、运行时权限、悬浮窗、无障碍、MediaProjection、前台服务、JNI/ABI、签名方案、AXML、DEX 结构、NBT 与基岩版指令、Termux 互通、WebGL 纹理上限、Live2D 结构 |
| `err` | 41 | 报错速查：从 `INSTALL_FAILED_UPDATE_INCOMPATIBLE` 到 Gradle OOM、`UnsatisfiedLinkError`、WebView 白屏、Live2D 全透明 |
| `glossary` | 830 | **英中**术语表：通用 UI、Android、构建、网络、Minecraft（含死亡消息等整句模板） |
| `phrase` | 20 | 中英核心短语对照（问候、谢谢、打开/关闭/保存/取消、错误/成功、加载中…） |
| `lang` | 2 | 语言元信息：en / zh 的书写系统、量词、术语约定与翻译注意点 |

合计 **1073 条**，数据库 388 KB，纯文本数据 300 KB。

### 只做中英双语（en ↔ zh）

v1.1 起**移除了其他 28 种语言的短语表**，语言库只保留中文与英文：翻成日/韩/俄等会直接被拒绝，并提示「本库只保留中英对照」。原因很实在——每种语言只有 20 条短语的「多语种」是假能力，覆盖率和没有差不多，还让人误以为能翻任何语种。

现在支持的两种方向：

- **en → zh**：832 条术语 + 43 条整句模板 + 20 条短语，Minecraft `en_us.json` 实测覆盖率 100%；
- **zh → en**：由上表自动反向生成（775 条，一对多的歧义条目会被丢弃），只能整句/术语命中，适合把已翻好的中文 lang 文件还原成英文草稿。

想要更多语种，就往 `data/glossary_en_zh*.jsonl` 加 `{"lang":"en","title":"ja",…}` 的行并把 `kb.py` 里的 `LANGS` 放开——但请先接受「术语级」这个定位，不要指望它做自由翻译。

## 安装

### Termux / Android

```bash
pkg install python        # 已装可跳过
git clone https://github.com/mg967/OfflineKB.git
cd OfflineKB
python kb.py build
python kb.py cmd "termux-setup-storage"
```

想全局用 `kb`：`cp tools/kb /data/data/com.termux/files/usr/bin/ && chmod +x .../kb`，之后直接 `kb search ...`。

### 桌面（Windows / macOS / Linux）

有 Python 3.8+ 就行：`python3 kb.py build`。

## 命令速查

```bash
# 搜索（默认 8 条，支持 --domain cli/code/bin/dev/err/glossary/phrase/lang，--lang 过滤）
python3 kb.py search "签名" --domain err
python3 kb.py search "overlay" --domain dev --json

# 取整条
python3 kb.py get bin_moc3

# 命令速查（按平台给变体与坑）
python3 kb.py cmd "pm grant"
python3 kb.py cmd "ffmpeg"

# 认文件（读魔数；ZIP 会再细分 APK/JAR/DOCX）
python3 kb.py bin libxxx.so

# 离线翻译
python3 kb.py translate in.json out.json --from en --to ja --stats
```

## 离线翻译能做到什么、做不到什么

**能：** 术语级 + 模板级替换，结构（嵌套/数组/键）完全保留，占位符 `%s`、`%1$s`、`{0}`、`\n`、`§c` 一个字节不动；同一句话走缓存，重复翻译不重复计算。

**不能：** 这不是神经机器翻译。它不做语序重排、不做语法变形，长句靠「术语表 + 整句模板」命中，命中不了就保留原文（并统计覆盖率）。

实测（`tools/selftest.py` 里的样本）：

```
字符串 14 个：整句命中 13，部分替换 0，逐词替换 1，未命中 0
覆盖率 100.0%
%1$s was blown up by %2$s  →  %1$s 被 %2$s 炸死
Render distance: %s        →  渲染距离：%s
```

对 Minecraft 的 `en_us.json` 这类「短句 + 固定术语 + 占位符」的语言文件，效果最接近可用；对整段说明书式英文，只能给你一份「中文骨架 + 保留英文」的草稿。

想提高覆盖率很简单：往 `data/glossary_en_zh*.jsonl` 里加条目，一条一行 JSON。

## 给 AI 用（Agent 接入）

`docs/agent-integration.md` 里有一份可直接粘进系统提示的工具说明，以及 4 个工具的 JSON Schema（`kb_search` / `kb_cmd` / `kb_bin` / `kb_translate`）。要点：

- 命令的输出是**给人看的多行文本**，让模型直接读，不要再做二次格式化；
- `kb_translate` 会返回覆盖率，模型据此判断哪些字符串还需要人工补；
- 全部工具都只在本地跑，不发任何网络请求。

## 数据格式

`data/*.jsonl`，一行一条 JSON：

```json
{"id":"cli_adb_install","domain":"cli","lang":"","key":"adb install","title":"安装 APK 到手机",
 "body":"adb install app.apk  覆盖安装…","tags":["android","adb"],"aliases":["adb install"]}
```

- `domain`：`cli` / `code` / `bin` / `dev` / `err` / `glossary` / `phrase` / `lang`
- `key`：检索主键（命令、魔数说明、术语原文、语言代码）
- `body`：正文（术语/短语的 `body` 就是译文）
- `aliases`：空格分隔的额外检索词；`bin` 里是十六进制魔数，支持 `@偏移:hex`（如 `@4:66747970`）
- `phrase` 用 `lang` 表示**源语种**、`title` 表示**目标语种**（当前只保留 en→zh）：`{"lang":"en","title":"zh","key":"Thank you","body":"谢谢"}`

改完 `python3 kb.py build` 重建，`python3 tools/selftest.py` 自检。

## 已知限制

- 翻译是术语/模板级，不重排语序；中文量词、日语敬体这类需要语感的地方会显得生硬。
- `moc3`、`NBT`、`AXML` 只给了结构和工具指引，没有随库附解码器（体积与许可证原因）。
- 魔数识别只看文件头（最多 2 MB 内的特征串），不解析完整容器。
- 命令库以 Android / Linux 为主，Windows 只有 PowerShell 与个别条目。

## 许可

代码 MIT，数据 CC BY 4.0。引用请保留仓库地址。

---

维护：mg967 · 数据可读可改，欢迎 PR 补术语与魔数。
