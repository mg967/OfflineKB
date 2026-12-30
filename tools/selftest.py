#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""自检脚本：不联网，验证建库、搜索、命令速查、魔数识别、离线翻译是否都能跑通。

用法：python3 tools/selftest.py
"""
import json
import os
import struct
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KB = os.path.join(ROOT, "kb.py")
PY = sys.executable or "python3"

FAIL = []


def run(*args, expect=0):
    p = subprocess.run([PY, KB] + list(args), cwd=ROOT, capture_output=True, text=True)
    if p.returncode != expect:
        FAIL.append("%s 退出码 %d（期望 %d）\n%s" % (" ".join(args), p.returncode, expect, p.stderr[-400:]))
    return p


def check(name, cond, detail=""):
    if cond:
        print("  ok  %s" % name)
    else:
        print("  FAIL %s %s" % (name, detail))
        FAIL.append(name)


def main():
    print("== build")
    p = run("build")
    check("建库成功", "已建库" in p.stdout, p.stdout[-200:])
    check("FTS5 可用", "FTS5 可用" in p.stdout, p.stdout[-200:])

    print("== stats")
    p = run("stats")
    total = 0
    for line in p.stdout.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1].isdigit() and parts[0] in (
                "cli", "code", "bin", "dev", "err", "glossary", "lang", "phrase"):
            total += int(parts[1])
    check("条目数 >= 1000（实 %d）" % total, total >= 1000)

    print("== search")
    p = run("search", "UnsatisfiedLinkError", "--domain", "err", "-n", "3")
    check("错误搜索", "UnsatisfiedLinkError" in p.stdout or "so" in p.stdout)
    p = run("search", "悬浮窗", "-n", "3")
    check("中文搜索", "悬浮" in p.stdout)

    print("== cmd")
    p = run("cmd", "adb install")
    check("命令速查", "adb install" in p.stdout)

    print("== bin")
    with tempfile.NamedTemporaryFile(delete=False, suffix=".bin") as f:
        f.write(b"\x7fELF\x02\x01\x01\x00" + b"\x00" * 56)
        elf_path = f.name
    p = run("bin", elf_path)
    check("识别 ELF", "ELF" in p.stdout, p.stdout[:200])
    with tempfile.NamedTemporaryFile(delete=False, suffix=".dex") as f:
        f.write(b"dex\n035\x00" + b"\x00" * 64)
        dex_path = f.name
    p = run("bin", dex_path)
    check("识别 DEX", "DEX" in p.stdout, p.stdout[:200])
    os.unlink(elf_path)
    os.unlink(dex_path)

    print("== translate")
    sample = {
        "gui.done": "Done",
        "menu.settings": "Settings",
        "menu.singleplayer": "Singleplayer",
        "death.attack.creeper": "%1$s was blown up by %2$s",
        "options.renderDistance": "Render distance: %s",
    }
    d = tempfile.mkdtemp()
    src = os.path.join(d, "en.json")
    out = os.path.join(d, "zh.json")
    with open(src, "w", encoding="utf-8") as f:
        json.dump(sample, f, ensure_ascii=False)
    p = run("translate", src, out, "--from", "en", "--to", "zh")
    zh = json.load(open(out, encoding="utf-8")) if os.path.exists(out) else {}
    check("翻译 完成→完成", zh.get("gui.done") == "完成", str(zh.get("gui.done")))
    check("翻译 占位符保留", "%1$s" in zh.get("death.attack.creeper", "") and "%2$s" in zh.get("death.attack.creeper", ""),
          str(zh.get("death.attack.creeper")))
    check("翻译 %s 保留", "%s" in zh.get("options.renderDistance", ""), str(zh.get("options.renderDistance")))
    check("翻译 覆盖率 100%", "100.0%" in p.stdout, p.stdout[-200:])

    print("== 多语种短语表")
    p = run("search", "Thank you", "--lang", "en", "--domain", "phrase", "-n", "5")
    check("中英短语表可用", "谢谢" in p.stdout)
    check("短语可查", "Thank you" in p.stdout)
    p = run("translate", "/tmp/__kb_zh.json", "/tmp/__kb_en.json", "--from", "zh", "--to", "en")
    check("zh->en 反向表可用", os.path.exists("/tmp/__kb_en.json"))
    p = run("translate", "/tmp/__kb_zh.json", "/tmp/__kb_ja.json", "--to", "ja", expect=1)
    check("非中英语言被拒绝", "只保留中英对照" in (p.stdout + p.stderr))

    print()
    if FAIL:
        print("自检失败 %d 项：" % len(FAIL))
        for f in FAIL:
            print(" -", f)
        return 1
    print("全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
