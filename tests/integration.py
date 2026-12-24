"""Exercise the public CLI and the programs readers actually get."""
import http.client
import json
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
NW = ROOT / "tangle/build/nw"
BOOT = [sys.executable, ROOT / "bootstrap.py"]


class Project(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def put(self, name, data):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(data, encoding="utf8")

    def read(self, name):
        return (self.root / name).read_text(encoding="utf8")

    def cmd(self, *args, fail=False):
        result = subprocess.run(args, cwd=self.root, capture_output=True,
                                text=True, timeout=30)
        self.assertEqual(result.returncode == 0, not fail,
                         f"{args}\n{result.stdout}\n{result.stderr}")
        return (result.stdout + result.stderr) if fail else result.stdout

    def compile_run(self, source):
        self.cmd("cc", "-std=c11", "-Wall", "-Wextra", "-Werror", source, "-o", "demo")
        return self.cmd("./demo")

    def payload(self, outdir="site"):
        html = self.read(f"{outdir}/index.html")
        self.assertIn("<style>", html)
        self.assertIn('id="root"', html)
        m = re.search(r'<script id="nw-data" type="application/json">(.*?)</script>', html, re.S)
        self.assertIsNotNone(m, "缺少内嵌 #nw-data 载荷")
        data = json.loads(m.group(1))
        # JSON 中的 < 被编码成 \u003c：HTML 源码里不能出现来自数据的可执行标签。
        self.assertNotIn("<script>alert", html)
        return data

    def test_init(self):
        self.cmd(NW, "init")
        self.assertIn("hello, neoweb", self.cmd("make", f"NW={NW}", "check", "all", "web"))
        d = self.payload("weave")
        self.assertTrue(any("hello.c" in f["name"] for f in d["files"]))
        self.put("book/main.nw", "keep this")
        self.cmd(NW, "init", fail=True)
        self.assertEqual(self.read("book/main.nw"), "keep this")

    def test_tutorial(self):
        text = (ROOT / "book/Chapter 2/2-tutorial.nw").read_text()
        story, words, tail, extra, *_ = re.findall(r"```text\n(.*?)```", text, re.S)
        self.put("story.nw", story)
        self.put("words.nw", "")
        files = ["words.nw", "story.nw"]
        self.cmd(NW, "tangle", "--check", *files, fail=True)
        self.put("words.nw", words + tail + extra)
        self.cmd(NW, "tangle", "-o", "out", *files)
        self.assertEqual(self.compile_run("out/visit.c"), "hello\n")
        self.assertEqual(self.compile_run("out/tests/smoke.c"), "hello\n")
        self.assertTrue(self.read("out/visit.c").endswith("/* goodbye */\n"))
        self.cmd(NW, "tangle", "--debug", "-o", "debug", *files)
        self.assertIn('#line 8 "words.nw"', self.read("debug/visit.c"))
        self.cmd(NW, "weave", "-o", "site", *files)
        d = self.payload("site")
        words_chunk_ids = {c["id"] for c in d["chunks"] if c["file"] == "words.nw"}
        self.assertTrue(words_chunk_ids)
        linked = [ln for c in d["chunks"] for ln in c["lines"]
                  if ln["kind"] == "inst" and ln.get("target") in words_chunk_ids]
        self.assertTrue(linked, "story 中的实例行应指向 words 中的目标块")

    def test_spans(self):
        self.put("a.nw", """# A
file<c> main += << 甲 >>;
这一行是正文。
<< 甲 >>= @
    int a;
~@
book demo @
 essay a.nw;
 essay b.nw;
~@
dir top @
 file<c> main;
~@
""")
        self.put("b.nw", """# B
file<c> main += @
    << 乙 >> | << 丙 >>
~@
<< 乙 >>= @
    int b;
~@
<< 丙 >>= @
    int c;
~@
""")
        files = ["b.nw", "a.nw"]
        for tool in ([NW], BOOT):
            ast = json.loads(self.cmd(*tool, "parse", "--ast", *files))
            self.assertEqual(ast["chunks"]["乙"], dict(file="b.nw", line=5, end=7, insts=[]))
            self.assertEqual(ast["chunks"]["甲"]["file"], "a.nw")
            self.cmd(*tool, "tangle", "-o", "out", *files)
            self.assertEqual(self.read("out/main.c"), "int a;\n\nint b;\n\nint c;\n")
        self.cmd(NW, "weave", "-o", "site", *files)
        d = self.payload("site")
        pa = next(pg for pg in d["pages"] if pg["path"] == "a.nw")["pieces"]
        pb = next(pg for pg in d["pages"] if pg["path"] == "b.nw")["pieces"]
        self.assertTrue(any(x["kind"] == "prose" and "这一行是正文。" in "\n".join(x["lines"]) for x in pa))
        wa = next(x for x in pa if x["kind"] == "wire" and x["insts"])
        wb = next(x for x in pb if x["kind"] == "wire" and x["insts"])
        name_of = lambda idx: d["chunks"][idx]["name"]
        self.assertEqual(name_of(wa["insts"][0]["target"]), "甲")
        self.assertEqual([name_of(i["target"]) for i in wb["insts"][:2]], ["乙", "丙"])
        b_chunks = [d["chunks"][x["id"]]["name"] for x in pb if x["kind"] == "chunk"]
        self.assertNotIn("甲", b_chunks)

    def test_order(self):
        paths = ["index.nw", "one/same.nw", "two/same.nw", "章 节.nw"]
        self.put(paths[0], """# First
book demo @
 part outer;
~@
part outer @
 essay index.nw;
 part inner;
 essay 章 节.nw;
~@
part inner @
 essay one/same.nw;
 essay two/same.nw;
~@
dir top @
~@
""")
        for path, title in zip(paths[1:], ["Second", "Third", "Last"]):
            self.put(path, "# " + title)
        self.cmd(NW, "weave", "-o", "site", *reversed(paths))
        d = self.payload("site")
        self.assertEqual([e["title"] for e in d["essays"]], ["First", "Second", "Third", "Last"])
        self.assertEqual(len({e["slug"] for e in d["essays"]}), 4)
        self.assertEqual(len(list((self.root / "site").glob("*.html"))), 1)
        self.cmd(NW, "weave", "-m", "-o", "site", *reversed(paths))
        page = self.read("site/index.md")
        offsets = [page.index(t) for t in ["First", "Second", "Third", "Last"]]
        self.assertEqual(offsets, sorted(offsets))
        for page in (self.root / "site").rglob("*.md"):
            for link in re.findall(r"\]\(<([^>]+)>\)", page.read_text()):
                self.assertTrue((page.parent / link).exists(), link)

    def test_diamond(self):
        self.put("x.nw", """book demo @
 essay x.nw;
~@
dir top @
 file<c> x;
~@
file<c> x += << 中::左 >> | << 中::右 >>;
!! 中::
<< 左 >>= @
    << 叶 >>
~@
<< 右 >>= @
    << 叶 >>
~@
<< 叶 >>= @
\t\tfirst
\t    second
~@
~::
""")
        for tool in ([NW], BOOT):
            self.cmd(*tool, "tangle", "-o", "out", "x.nw")
            body = "\tfirst\n    second\n"
            self.assertEqual(self.read("out/x.c"), body + "\n" + body)

    def test_root(self):
        self.put("x.nw", "book demo @\n essay x.nw;\n~@\ndir top @\n dir top;\n~@\n")
        for cmd in ([NW, "tangle", "--check"], [*BOOT, "check"]):
            self.assertIn("top", self.cmd(*cmd, "x.nw", fail=True))

    def test_directory_loop(self):
        self.put("x.nw", """book test @
 essay x.nw;
~@
dir top @
 dir src;
~@
dir src @
 dir src;
~@
""")
        for cmd in ([NW, "tangle", "--check"], [NW, "weave"], [*BOOT, "check"]):
            self.assertIn("循环挂载", self.cmd(*cmd, "x.nw", fail=True))

    def test_examples(self):
        examples = dict(hello="hello, weave\n", fragment="---\n- alpha\n- beta\n---\n",
                        pair="3 + 4 = 7\n", sort="".join(
                            f"{algorithm:11}: 0 5 6 7 11 12 12 13 \n"
                            for algorithm in ("merge_sort", "quick_sort", "heap_sort")))
        if sys.platform.startswith("linux"):
            examples["ioctl_demo"] = "device=42\n"
        for name, expected in examples.items():
            with self.subTest(name=name):
                output = self.compile_run(ROOT / f"tangle/examples/{name}.c")
                if name == "ioctl_demo":
                    self.assertTrue(output.endswith(expected), output)
                else:
                    self.assertEqual(output, expected)

    # ---------------------------------------------------------- 12-24 知识、关系、断言与差异

    def raw(self, *args):
        return subprocess.run(args, cwd=self.root, capture_output=True, text=True, timeout=30)

    def check_cmd(self, tool, *files):
        return [str(NW), "tangle", "--check", *files] if tool == "nw" else [*BOOT, "check", *files]

    def test_knowledge_minimal_slice(self):
        text = (ROOT / "book/Chapter 2/2-tutorial.nw").read_text()
        story, words = re.findall(r"```text\n(.*?)```", text, re.S)[:2]
        self.put("story.nw", story)
        self.put("words.nw", words)
        files = ["words.nw", "story.nw"]
        self.cmd(NW, "tangle", "-o", "base", *files)
        base_c = (self.root / "base/visit.c").read_bytes()
        self.assertEqual(self.compile_run("base/visit.c"), "hello\n")

        body_phrase = "程序只向标准输出写一行，末尾换行由 puts 补上。"
        note_block = ("[[ 问候 ]] @\n" + body_phrase + "\n~@\n\n"
                      "<< 问候 >>= @\n    puts(\"hello\");\n~@\n\n"
                      "[[ 问候 ]] -> << 问候 >>;\n")
        sep_words = words.replace('<< 问候 >>= @\n    puts("hello");\n~@', note_block)
        self.assertNotEqual(sep_words, words)
        story2 = story.rstrip("\n") + "\n\n为什么只说一句？见 [[问候]]。\n"
        self.put("story.nw", story2)
        self.put("words.nw", sep_words)

        a_nw = json.loads(self.cmd(NW, "parse", "--ast", *files))
        a_py = json.loads(self.cmd(*BOOT, "parse", "--ast", *files))
        for key in ("notes", "cites", "relations"):
            self.assertEqual(a_nw[key], a_py[key], key)
        self.assertEqual(len(a_nw["notes"]), 1)
        self.assertEqual(a_nw["notes"][0]["name"], "问候")
        self.assertIn("问候", a_nw["chunks"])
        self.assertEqual(len(a_nw["relations"]), 1)
        rel = a_nw["relations"][0]
        self.assertEqual((rel["src_kind"], rel["dst_kind"], rel["rel"]),
                         ("note", "chunk", "->"))
        ncites = [c for c in a_nw["cites"] if c["target_kind"] == "note"]
        self.assertEqual(len(ncites), 1)
        self.assertEqual(ncites[0]["file"], "story.nw")
        self.assertEqual(ncites[0]["line"], len(story2.splitlines()))
        self.assertGreaterEqual(ncites[0]["resolved"], 0)
        self.assertGreater(ncites[0]["col_end"], ncites[0]["col"])

        self.cmd(NW, "tangle", "-o", "out", *files)
        self.assertEqual((self.root / "out/visit.c").read_bytes(), base_c)
        self.assertEqual(self.compile_run("out/visit.c"), "hello\n")
        self.cmd(NW, "tangle", "--debug", "-o", "debug", *files)
        puts_line = next(i for i, l in enumerate(sep_words.splitlines(), 1) if "puts(" in l)
        self.assertIn(f'#line {puts_line} "words.nw"', self.read("debug/visit.c"))

        self.cmd(NW, "weave", "-o", "site", *files)
        d = self.payload("site")
        note = next(n for n in d["notes"] if n["name"] == "问候")
        chunk = next(c for c in d["chunks"] if c["name"] == "问候")
        self.assertNotEqual("n-" + str(note["idx"]), "c-" + str(chunk["id"]))
        story_cites = [c for c in d["cites"] if c["file"] == "story.nw" and c["targetKind"] == "note"]
        self.assertTrue(story_cites and story_cites[0]["resolved"] == note["idx"])
        self.assertTrue(story_cites[0]["essaySlug"])
        story_chunk_links = [ln for c in d["chunks"] if c["file"] == "story.nw"
                             for ln in c["lines"] if ln["kind"] == "inst" and ln.get("target") == chunk["id"]]
        self.assertTrue(story_chunk_links)
        self.assertEqual(sum("\n".join(n["body"]).count(body_phrase) for n in d["notes"]), 1)
        story_prose = "\n".join("\n".join(x["lines"]) for pg in d["pages"] if pg["path"] == "story.nw"
                                for x in pg["pieces"] if x["kind"] == "prose")
        self.assertNotIn(body_phrase, story_prose)
        self.assertTrue(any(r["src"] == note["idx"] and r["dst"] == chunk["id"] and r["srcNote"] and not r["dstNote"]
                            for r in d["relations"]))

        # 删掉显式关联：note 与 chunk 各自的正文引用与实例跳转仍在，显式关联消失。
        self.put("words.nw", sep_words.replace("\n[[ 问候 ]] -> << 问候 >>;\n", "\n"))
        a_norel = json.loads(self.cmd(NW, "parse", "--ast", *files))
        self.assertEqual(a_norel["relations"], [])
        self.cmd(NW, "weave", "-o", "site_norel", *files)
        d_nr = self.payload("site_norel")
        self.assertEqual(d_nr["relations"], [])
        self.assertEqual([(c["target"], c["resolved"]) for c in d_nr["cites"]],
                         [(c["target"], c["resolved"]) for c in d["cites"]])
        self.assertEqual(sum("\n".join(n["body"]).count(body_phrase) for n in d_nr["notes"]), 1)

        # 连写糖：与分开写产物逐字节一致，同一行共享关层与开层坐标。
        sugar_note = ("[[ 问候 ]] @\n" + body_phrase + "\n~@ -> << 问候 >>= @\n"
                      "    puts(\"hello\");\n~@\n")
        sugar_words = words.replace('<< 问候 >>= @\n    puts("hello");\n~@', sugar_note)
        self.put("words.nw", sugar_words)
        a_sugar = json.loads(self.cmd(NW, "parse", "--ast", *files))
        self.assertEqual(len(a_sugar["relations"]), 1)
        sugar_line = next(i for i, l in enumerate(sugar_words.splitlines(), 1) if l.startswith("~@ ->"))
        self.assertEqual(a_sugar["notes"][0]["end"], sugar_line)
        self.assertEqual(a_sugar["chunks"]["问候"]["line"], sugar_line)
        self.cmd(NW, "tangle", "-o", "sugar_out", *files)
        self.assertEqual((self.root / "sugar_out/visit.c").read_bytes(), base_c)

        # Markdown 导出与网页同序：note 正文一次，导出的链接指向存在的文件。
        self.put("words.nw", sep_words)
        self.cmd(NW, "weave", "-m", "-o", "md", *files)
        words_md = self.read("md/words.md")
        self.assertEqual(words_md.count(body_phrase), 1)
        self.assertEqual(self.read("md/story.md").count(body_phrase), 0)
        self.assertIn("正文引用", words_md)
        for page in (self.root / "md").rglob("*.md"):
            for link in re.findall(r"\]\(<([^>]+)>\)", page.read_text()):
                self.assertTrue((page.parent / link).exists(), f"{page} -> {link}")

    def test_knowledge_namespaces_callout_and_diagnostics(self):
        a_src = """# A篇

见 [[后篇]]、[[问候]]、[[外部Wiki页面]]、[[未收录]] 与 [[words#^t1|显示名]]，再看 [[同名标题]]。

[[ 问候 ]] @
A 的问候解释，提及 *[[后篇]]。
~@

<< 问候 >>= @
int a_greet;
~@

散文里的程序链接 << 纯片段 >> 不算实例。

dir top @
~@
"""
        b_src = """# B篇

[[ 后篇 ]] @
后篇解释。
~@

<< 纯片段 >>= @
int pure_only_v;
~@
"""
        words_src = """# Callout篇

本篇 [[#^t1]]，再点一次 [[#^t1]]。

> [!theorem]+ 定理甲
> 定理正文第一句。
^t1

> [!lemma] 无号引理
> 无号正文。

> [!note] 同名标题
> 甲内容

> [!note] 同名标题
> 乙内容

> [!theorem] 同名标题
> 丙内容
"""
        ns_src = """# 命名空间

!! math::
[[ 项 ]] @
数学项。
~@
[[ 用项 ]] @
这里 [[项]] 指本层的项。
~@
~::

!! phy::
[[ 项 ]] @
物理项。
~@
~::
"""
        traps_src = """# 陷阱

散文 `[[行内假]]` 与 %% [[注释假]] %% 不算，[[后篇]] 算。

```c
[[nodiscard]] int f(void) { const char* s = "[[串假]]"; return 1 << 2; }
```
"""
        book_src = """book k @
 essay a.nw;
 essay b.nw;
 essay words.nw;
 essay ns.nw;
 essay traps.nw;
~@
"""
        self.put("book.nw", book_src)
        for name, src in [("a.nw", a_src), ("b.nw", b_src), ("words.nw", words_src),
                          ("ns.nw", ns_src), ("traps.nw", traps_src)]:
            self.put(name, src)
        self.put("unlisted.nw", "[[ 未收录 ]] @\n不应被收进来。\n~@\n")
        cli = ["words.nw", "ns.nw", "traps.nw", "b.nw", "a.nw", "unlisted.nw", "book.nw"]
        ast = json.loads(self.cmd(NW, "parse", "--ast", *cli))
        self.assertEqual(ast["book"]["order"],
                         ["a.nw", "b.nw", "words.nw", "ns.nw", "traps.nw"])
        self.assertFalse(any(n["name"] == "未收录" for n in ast["notes"]))
        cites = ast["cites"]

        def find_cite(tok_part):
            found = [c for c in cites if tok_part in c["token"]]
            self.assertTrue(found, f"missing cite {tok_part}")
            return found

        self.assertEqual(find_cite("[[后篇]]")[0]["target_kind"], "note")
        self.assertTrue(all(c["resolved"] >= 0 for c in find_cite("[[words#^t1")))
        self.assertTrue(any(c.get("alias") == "显示名" for c in cites))
        self.assertTrue(all(c["resolved"] >= 0 for c in find_cite("[[#^t1]]")))
        self.assertEqual(find_cite("[[外部Wiki页面]]")[0]["resolved"], -1)
        self.assertEqual(find_cite("[[未收录]]")[0]["resolved"], -1)
        self.assertEqual(find_cite("[[同名标题]]")[0]["resolved"], -1)

        # 同一命名空间里的短名 [[项]] 解析到 math::项，不串到 phy::项。
        math_idx = next(i for i, n in enumerate(ast["notes"]) if n["name"] == "math::项")
        local_cite = [c for c in cites if c["target"] == "项" and c.get("from_note", -1) != -1]
        self.assertTrue(local_cite and local_cite[0]["resolved"] == math_idx, local_cite)

        # Callout 字段齐全，同名标题保留多条。
        t1 = [n for n in ast["notes"] if n["id"] == "t1"][0]
        self.assertEqual((t1["type"], t1["fold"], t1["title"], t1["syntax"]),
                         ("theorem", "+", "定理甲", "callout"))
        self.assertTrue(any(n["id"] == "" and n["title"] == "无号引理" for n in ast["notes"]))
        self.assertEqual(sum(n["title"] == "同名标题" for n in ast["notes"]), 3)
        for n in ast["notes"]:
            self.assertTrue(n["file"] and n["line"] > 0 and n["end"] >= n["line"])
            self.assertGreaterEqual(n["body_begin"], n["line"])
            self.assertLessEqual(n["body_end"], n["end"])

        # 语法陷阱只产一条 [[后篇]]。
        trap_cites = [c for c in cites if c["file"] == "traps.nw"]
        self.assertEqual([c["token"] for c in trap_cites], ["[[后篇]]"])

        # 普通外部 Wiki 链接不警告；块引用找不到才警告；散文程序引用不消掉不可达警告。
        r_nw = self.raw(NW, "tangle", "--check", *cli)
        self.assertEqual(r_nw.returncode, 0, r_nw.stdout + r_nw.stderr)
        self.assertIn("纯片段", r_nw.stderr)
        self.assertNotIn("外部Wiki页面", r_nw.stderr + r_nw.stdout)
        self.put("words.nw", words_src + "\n缺块 [[#^nope]]。\n")
        r_miss = self.raw(NW, "tangle", "--check", *cli)
        self.assertEqual(r_miss.returncode, 0)
        self.assertIn("找不到知识块的块引用目标", r_miss.stderr)

        # 散文引用程序块既不增加实例也不把代码带进产物。
        self.cmd(NW, "tangle", "-o", "out", *cli)
        for c_file in (self.root / "out").rglob("*.c"):
            self.assertNotIn("pure_only_v", c_file.read_text())

        # 跨篇 note 重名：双端都指出新位置与先见位置。
        self.put("dup.nw", "[[ 后篇 ]] @\n重复。\n~@\n")
        self.put("book.nw", book_src.replace(" essay traps.nw;\n", " essay traps.nw;\n essay dup.nw;\n"))
        for cmd in (self.check_cmd("nw"), self.check_cmd("py")):
            out = self.cmd(*cmd, *cli, "dup.nw", fail=True)
            self.assertIn("dup.nw", out)
            self.assertIn("b.nw", out)
            self.assertIn("先", out)

    def test_vocabulary_views_relations_and_cycles(self):
        for label_set in (("theorem", "定理", "lemma", "引理"),
                          ("decision", "决策", "task", "任务")):
            t, tl, l, ll = label_set
            src = f"""book v @
 essay v.nw;
~@
dir top @
~@
vocabulary 词表 @
{t} {tl};
{l} {ll};
~@
view 精简阅读 @
{t} fold;
~@
[[ 具名块 ]]<{t}> @
具名正文。
~@
[[ ]]<{t}> @
无名块正文甲。
~@
[[ ]]<{t}> @
无名块正文乙。
~@
[[ {ll}例子 ]]<{l}> @
第二条说明。
~@
"""
            self.put("v.nw", src)
            for tool in ("nw", "py"):
                r = self.raw(*self.check_cmd(tool, "v.nw"))
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            ast = json.loads(self.cmd(NW, "parse", "--ast", "v.nw"))
            self.assertEqual(ast["vocabulary"][t]["label"], tl)
            self.assertEqual(ast["vocabulary"][l]["label"], ll)
            self.assertEqual(len([n for n in ast["notes"] if n["type"] == t]), 3)
            self.cmd(NW, "weave", "-o", "site", "v.nw")
            d = self.payload("site")
            self.assertEqual(d["vocab"][t], tl)
            self.assertEqual(d["vocab"][l], ll)
            self.assertEqual(d["views"], [{"name": "精简阅读", "rules": [{"key": t, "mode": "fold"}]}])
            ns_of_t = [n for n in d["notes"] if n["type"] == t]
            self.assertEqual(len(ns_of_t), 3)
            self.assertTrue(all(n["typeLabel"] == tl for n in ns_of_t))
            bodies = "".join("\n".join(n["body"]) for n in d["notes"])
            self.assertIn("无名块正文甲。", bodies)
            self.assertIn("无名块正文乙。", bodies)
            self.assertIn(t, [n["title"] for n in ns_of_t])
            # 标签来自词汇表数据，前端无需改代码即随词表换名；DOM 徽标在 browser.cjs 核对。

    def test_supersedes_semantics_and_knowledge_cycles(self):
        base = """book s @
 essay s.nw;
~@
dir top @
~@
正文提及 [[最短缩进规则]]。

[[ 公共前缀规则 ]] @
新规则正文。
~@
[[ 最短缩进规则 ]] @
旧规则正文 [[公共前缀规则]]。
~@
"""
        rels = ("relation supersedes 取代;\nrelation relates 关联;\n"
                "[[公共前缀规则]] supersedes [[最短缩进规则]];\n"
                "[[公共前缀规则]] relates [[最短缩进规则]];\n"
                "[[最短缩进规则]] relates [[公共前缀规则]];\n")
        self.put("s.nw", base + rels)
        for tool in ("nw", "py"):
            r = self.raw(*self.check_cmd(tool, "s.nw"))
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        ast = json.loads(self.cmd(NW, "parse", "--ast", "s.nw"))
        self.assertEqual(len(ast["relations"]), 3)
        # 关系端点不增生正文引用：正文里各一次提及，共两条 note 引用（含旧规则正文里那一次互引）。
        rule_cites = [c for c in ast["cites"] if c["target"] == "最短缩进规则"]
        self.assertEqual(len(rule_cites), 1)
        self.cmd(NW, "weave", "-o", "site_rel", "s.nw")
        d_rel = self.payload("site_rel")
        self.assertIn("取代", [r["label"] for r in d_rel["relations"]])
        self.assertEqual(d_rel["relationTypes"].get("supersedes"), "取代")

        self.put("s.nw", base)
        ast2 = json.loads(self.cmd(NW, "parse", "--ast", "s.nw"))
        self.assertEqual(ast2["relations"], [])
        self.cmd(NW, "weave", "-o", "site_norel", "s.nw")
        d_norel = self.payload("site_norel")
        self.assertEqual(d_norel["relations"], [])
        self.assertNotIn("取代", d_norel["relationTypes"].values())
        # 删掉判断后，正文提及仍是可跳转的活引用（resolved 非负），但不再带「取代」关系。
        mention = [c for c in d_norel["cites"] if c["target"] == "最短缩进规则" and c["fromNote"] == -1]
        self.assertEqual(len(mention), 1)
        self.assertGreaterEqual(mention[0]["resolved"], 0)
        self.assertTrue(mention[0]["essaySlug"])

        # 知识互引环不死循环、载荷里每张知识卡正文各存一份不重复；程序 chunk 查环仍然生效。
        bodies_all = "\n".join("\n".join(n["body"]) for n in d_rel["notes"])
        self.assertEqual(bodies_all.count("新规则正文。"), 1)
        self.assertEqual(bodies_all.count("旧规则正文"), 1)
        self.put("loop.nw", """book l @
 essay loop.nw;
~@
dir top @
 file<c> x;
~@
file<c> x @
 << p >>
~@
<< p >>= @
 << q >>
~@
<< q >>= @
 << p >>
~@
""")
        out = self.cmd(NW, "tangle", "--check", "loop.nw", fail=True)
        self.assertIn("循环", out)

    def test_structural_asserts_and_file_append_verifies(self):
        sort_src = (ROOT / "book/Appendix B/sort.nw").read_text()
        self.put("sort.nw", sort_src)
        wrap_base = ("book s @\n essay sort.nw;\n essay wrap.nw;\n~@\n"
                     "dir top @\n file<c> sort;\n~@\n")
        self.put("wrap.nw", wrap_base +
                 "assert <<sort::main>> uses <<sort::print_result>> exactly 3;\n")
        for tool in ("nw", "py"):
            r = self.raw(*self.check_cmd(tool, "wrap.nw", "sort.nw"))
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

        bad_assert = wrap_base + "\nassert <<sort::merge_sort>> uses <<sort::merge>>;\n"
        self.put("wrap.nw", bad_assert)
        assert_line = next(i for i, l in enumerate(bad_assert.splitlines(), 1) if l.startswith("assert"))
        for tool in ("nw", "py"):
            out = self.cmd(*self.check_cmd(tool, "wrap.nw", "sort.nw"), fail=True)
            self.assertIn(f"wrap.nw:{assert_line}:", out)
            self.assertIn("直接实例化次数 0", out)
        self.cmd(NW, "tangle", "-o", "must_not_write", "wrap.nw", "sort.nw", fail=True)
        self.assertFalse((self.root / "must_not_write/sort.c").exists())

        # file += 接入测试与 verifies 关系：测试能综合运行，但关系本身不报告「已验证」。
        self.put("app.nw", """book app @
 essay app.nw;
~@
dir top @
 dir tests;
 file<c> app;
~@
dir tests @
 file<c> smoke;
~@
file<c> app @
 << 加 >>
 << 主 >>
~@
file<c> smoke @
 << 加 >>
~@
file<c> smoke += @
 << 测体 >>
~@
relation verifies 验证;
[[ 加法规则 ]] @
两个整数按标准加法相加。
~@
[[ 加法规则 ]] verifies << 测体 >>;
<< 加 >>= @
int add(int a, int b) { return a + b; }
~@
<< 主 >>= @
int main(void) { return add(2, 3) == 5 ? 0 : 1; }
~@
<< 测体 >>= @
#include <stdio.h>
int main(void) { printf("%d\\n", add(2, 3)); return 0; }
~@
<< 待写 >>= @
@todo 稍后补实现
~@
""")
        self.cmd(NW, "tangle", "-o", "tout", "app.nw")
        smoke = self.read("tout/tests/smoke.c")
        app_c = self.read("tout/app.c")
        self.assertIn("int add(", smoke)
        self.assertIn("printf(", smoke)
        self.assertNotIn("verifies", smoke + app_c)
        self.assertNotIn("验证", smoke + app_c)
        self.assertNotIn("@todo", app_c)
        self.assertNotIn("稍后补实现", app_c)
        self.assertEqual(self.compile_run("tout/tests/smoke.c"), "5\n")
        self.assertEqual(self.compile_run("tout/app.c"), "")
        self.cmd(NW, "weave", "-o", "tsite", "app.nw")
        d = self.payload("tsite")
        ver_rels = [r for r in d["relations"] if r["rel"] == "verifies"]
        self.assertTrue(ver_rels and all(r["label"] == "验证" for r in ver_rels))
        self.assertTrue(any(r["srcNote"] and not r["dstNote"] for r in ver_rels))
        self.assertNotIn("已验证", [r["label"] for r in d["relations"]])

    def test_book_ast_parity(self):
        # 文件、实例、源坐标和知识图都要一致。只比 tangle 的字节会漏掉阅读器的输入。
        files = sorted(p.relative_to(ROOT) for p in (ROOT / "book").rglob("*.nw"))
        def read_ast(tool):
            return json.loads(subprocess.check_output(
                [*tool, "parse", "--ast", *files], cwd=ROOT, timeout=30))
        native, python = read_ast([NW]), read_ast(BOOT)
        self.assertEqual(native.keys(), python.keys())
        for key in native:
            self.assertEqual(native[key], python[key], key)
        self.assertTrue(native["notes"] and native["relations"] and native["asserts"])

    def test_prose_between_appends(self):
        self.put("x.nw", "book v @\nessay x.nw;\n~@\ndir top @\n~@\n"
                 "dir top += file<c> x;\n保留这一段。\ndir top += @\nfile<c> y;\n~@\n")
        for tool in ([NW], BOOT):
            ast = json.loads(self.cmd(*tool, "parse", "--ast", "x.nw"))
            self.assertEqual([p["text"] for p in ast["prose"]], ["保留这一段。"])

    def test_v4_vocabulary(self):
        # 字段声明在最后一篇，正文中的同形文本、围栏里的引用须保留。
        self.put("book.nw", "book v @\nessay book.nw;\nessay defs.nw;\n~@\ndir top @\n~@\n"
                 "[[ 甲 ]]<fix> @\nstatus 等待 复核;\npriority high;\n正文。\nstatus literal;\n~@\n"
                 "> [!fix]- 乙\n> status done;\n> `[[甲]]`\n> ```\n> [[甲]]\n> ```\n"
                 "> 见 [[甲]] 和 *[[甲]]。\n^abc\n[[甲]] checks [[#^abc]];\n")
        defs = ("field status 进度;\nfield priority 优先级;\nrelation checks 核对;\nreview checks;\n"
                "vocabulary v @\nfix 工作;\n~@\nview 进展 @\nfix index;\nfix summary;\n~@\n")
        self.put("defs.nw", defs)
        files = ("book.nw", "defs.nw")
        asts = [json.loads(self.cmd(*tool, "parse", "--ast", *files)) for tool in ([NW], BOOT)]
        for k in ("notes", "field_types", "views", "review", "cites"):
            self.assertEqual(asts[0][k], asts[1][k], k)
        self.assertEqual(asts[0]["notes"][0]["fields"], {"status": "等待 复核", "priority": "high"})
        self.assertEqual(asts[0]["notes"][1]["fields"], {"status": "done"})
        self.assertEqual([c["kind"] for c in asts[0]["cites"]], ["hard", "soft"])
        self.cmd(NW, "weave", "-o", "site", *files)
        d = self.payload("site")
        n0 = next(n for n in d["notes"] if n["name"] == "甲")
        self.assertIn("status literal;", "\n".join(n0["body"]))
        self.assertEqual({f["key"]: f["value"] for f in n0["fields"]},
                         {"status": "等待 复核", "priority": "high"})
        nb = next(n for n in d["notes"] if n["id"] == "abc")
        self.assertEqual(nb["anchor"], "block-abc")
        n0_cites = [c for c in d["cites"] if c["targetKind"] == "note" and c["target"] == "甲"]
        self.assertEqual(len(n0_cites), 2)
        self.assertTrue(all(c["resolved"] == n0["idx"] and c["fromNote"] == nb["idx"] for c in n0_cites))
        self.assertFalse(d["hasRecords"])
        self.assertEqual(d["records"], [])
        self.assertTrue(any(r["key"] == "fix" and r["mode"] == "index" for v in d["views"] for r in v["rules"]))
        # 有勾选项的索引筛选和 data-task-done 由 browser.cjs 在 DOM 中核对；
        # 这两条知识里没有任务清单（无 [x]/[ ]），对应 unknown 语义。
        self.assertTrue(all("[" not in l or not l.strip().startswith("- [") for l in nb["body"]))
        self.cmd(NW, "weave", "-m", "-o", "md", *files)
        self.assertIn("等待 复核", self.read("md/book.md"))
        for broken in ("field status 重复;\n", "review missing;\n",
                       "[[ 丙 ]]<fix> @\nstatus 1;\nstatus 2;\n~@\n"):
            self.put("defs.nw", defs + broken)
            for tool in ("py", "nw"):
                self.cmd(*self.check_cmd(tool, *files), fail=True)

    def test_v4_paths(self):
        base = ("book v @\nessay x.nw;\n~@\ndir top @\n~@\n"
                "<< a >>= @\n<< b >>\n~@\n<< b >>= @\n<< c >>\n~@\n<< c >>= @\n42\n~@\n")
        for expr, fail in (("c >> independent << a", False), ("a >> independent << c", True),
                           ("a >> independent << b", True), ("a >> uses << c", True)):
            self.put("x.nw", base + f"assert << {expr} >>;\n")
            for tool in ("py", "nw"):
                out = self.cmd(*self.check_cmd(tool, "x.nw"), fail=fail)
                if fail:
                    self.assertIn("结构断言失败", out)
        self.put("x.nw", base.replace("42", "<< b >>") + "assert << b >> independent << a >>;\n")
        for tool in ("py", "nw"):
            self.cmd(*self.check_cmd(tool, "x.nw"), fail=True)
        self.put("x.nw", base + "assert << c >> independent << a >> exactly 0;\n")
        for tool in ("py", "nw"):
            self.assertIn("independent", self.cmd(*self.check_cmd(tool, "x.nw"), fail=True))

    def test_v4_records(self):
        self.put("x.nw", "book v @\nessay x.nw;\n~@\ndir top @\n~@\n"
                 "[[ A ]]<claim> @\n- [x] 写过用例\n~@\nrelation verifies 实验;\n"
                 "<< A >>= @\n42\n~@\n[[A]] verifies <<A>>;\n")
        self.put("run.tsv", "r1\tpass\tlinux\t[[A]]\told\nr2\tpass\tmac\t<< A >>\tprior\n"
                 "r2\tfail\tmac\t<<A>>\t<script>alert(1)</script>\nr2\tskip\twin\t<<A>>\n")
        weave = [NW, "weave", "-o", "out", "x.nw", "--results", "run.tsv"]
        self.cmd(*weave)
        d0 = self.payload("out")
        self.assertTrue(d0["hasRecords"])
        self.assertTrue(d0["records"])
        self.assertTrue(all(r["label"] == "版本未核对" and r["state"] == "unknown" for r in d0["records"]))
        self.cmd(*weave, "--revision", "r2")
        html = self.read("out/index.html")
        d = self.payload("out")
        self.assertEqual(d["revision"], "r2")
        self.assertTrue(any("已过期" in r["label"] and r["state"] == "unknown" for r in d["records"]))
        states = {r["state"] for r in d["records"]}
        self.assertIn("fail", states)
        self.assertIn("skip", states)
        self.assertNotIn("pass", states)
        self.assertNotIn("prior", [r["detail"] for r in d["records"]])
        self.assertIn("<script>alert(1)</script>", [r["detail"] for r in d["records"]])
        self.assertNotIn("<script>alert", html)
        for line in ("broken", "r2\tpass\tmac\t<<missing>>"):
            self.put("run.tsv", line)
            self.assertIn("run.tsv:1", self.cmd(*weave, fail=True))

    def test_v4_diff(self):
        base = ("第一段。\n\n第二段。\n\n第三段。\n\n"
                "relation checks 核对;\nreview checks;\nrelation extra 另见;\n"
                "[[ A ]] @\n论断\n~@\n[[ A ]] checks << x >>;\n[[ A ]] extra << y >>;\n"
                "<< x >>= @\n<< y >>\n~@\n<< y >>= @\n42\n~@\n")
        self.put("old/a.nw", base)
        moved = base.replace("第一段。\n\n第二段。", "第二段。\n\n第一段。")
        self.put("new/a.nw", moved.replace("42", "24"))
        data = json.loads(self.cmd(NW, "diff", "old", "new"))
        self.assertEqual(data["summary"]["prose_moved"], 1)
        self.assertEqual(data["summary"]["han_old"], 9)
        self.assertEqual(data["summary"]["prose_changed"], 0)
        self.assertFalse(data["review_hints"])
        new = moved.split("<< y >>= @")[0].replace("<< y >>\n~@", "0\n~@")
        self.put("new/a.nw", new.replace("第一段。", "一。"))
        data = json.loads(self.cmd(NW, "diff", "old", "new"))
        self.assertLess(data["summary"]["han_change_percent"], 0)
        hints = {h["type"] for h in data["review_hints"]}
        self.assertTrue({"impl-changed-note-unchanged", "reference-removed"} <= hints)
        text = self.cmd(NW, "diff", "--text", "old", "new")
        self.assertIn("复核提示", text)
        self.assertIn("a.nw:", text)
        self.put("old/a.nw", "第一段。\n\n[[ A ]] @\n原文\n~@\n<< X >>= @\n1\n~@\n")
        self.put("new/a.nw", "")
        self.put("new/b.nw", self.read("old/a.nw"))
        data = json.loads(self.cmd(NW, "diff", "old", "new"))
        for key in ("notes", "chunks", "prose"):
            self.assertEqual(data[key][0]["kind"], "moved")

    def test_v4_git_diff(self):
        import shutil
        if not shutil.which("git"):
            self.skipTest("Git unavailable")
        self.cmd("git", "init", "-q")
        self.put("my book/a b.nw", "## 旧题\n\n旧段落。\n")
        self.cmd("git", "add", "my book/a b.nw")
        self.cmd("git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                 "-c", "commit.gpgsign=false", "commit", "-qm", "one")
        self.put("my book/a b.nw", "新稿。\n")
        self.assertTrue(json.loads(self.cmd(NW, "diff", "HEAD", "HEAD"))["identical"])
        self.assertIn("旧题", self.cmd(NW, "diff", "--text", "HEAD"))
        self.assertEqual(self.read("my book/a b.nw"), "新稿。\n")
        self.cmd(NW, "diff", "HEAD; touch unexpected", fail=True)
        self.assertFalse((self.root / "unexpected").exists())

    def test_mixed_indent(self):
        self.put("case.nw", "book demo @\nessay case.nw;\n~@\n"
                 "dir top @\nfile<txt> out;\n~@\nfile<txt> out @\n<< x >>\n~@\n"
                 "<< x >>= @\n  \t甲\n   乙\n~@\n")
        for tool, dst in ((BOOT, "py"), ([NW], "native")):
            self.cmd(*tool, "tangle", "-o", dst, "case.nw")
            self.assertEqual((self.root / dst / "out.txt").read_bytes(), "\t甲\n 乙\n".encode())

    def test_diff_snapshots(self):
        base = ("# 标题\n\n## 小节一\n\n段落甲。\n\n[[ 甲 ]] @\n解释一。\n~@\n\n"
                "[[ 甲 ]] -> << x >>;\n<< x >>= @\nint x;\n~@\n\n"
                "file<c> w @\n<< x >>\n~@\n")

        def diff_with(new_text, extra_new=None):
            self.put("old/a.nw", base)
            self.put("new/a.nw", new_text)
            if extra_new:
                self.put("new/extra.nw", extra_new)
            return json.loads(self.cmd(NW, "diff", "old", "new"))

        same = diff_with("\n\n" + base)
        self.assertTrue(same["identical"])
        self.assertEqual(same["summary"]["chunks_changed"], 0)
        self.assertEqual(same["summary"]["prose_changed"], 0)
        self.assertEqual(same["summary"]["relations_added"], 0)

        del_prose = diff_with(base.replace("段落甲。\n\n", ""))
        self.assertFalse(del_prose["identical"])
        self.assertEqual(del_prose["summary"]["prose_removed"] +
                         del_prose["summary"]["prose_changed"], 1)
        self.assertEqual(del_prose["summary"]["chunks_changed"], 0)
        self.assertEqual(del_prose["summary"]["notes_changed"], 0)

        mod_code = diff_with(base.replace("int x;", "int y = 0;"))
        self.assertFalse(mod_code["identical"])
        self.assertEqual(mod_code["summary"]["chunks_changed"], 1)
        self.assertEqual(mod_code["summary"]["prose_changed"], 0)
        self.assertEqual(mod_code["summary"]["notes_changed"], 0)
        self.assertEqual(mod_code["summary"]["review_hints"], 1)
        self.assertTrue(mod_code["review_hints"])
        ch = [c for c in mod_code["chunks"] if c["kind"] == "changed"][0]
        self.assertIn("line", ch["old"])
        self.assertIn("line", ch["new"])

        del_rel = diff_with(base.replace("[[ 甲 ]] -> << x >>;\n", ""))
        self.assertFalse(del_rel["identical"])
        self.assertEqual(del_rel["summary"]["relations_removed"], 1)
        self.assertEqual(del_rel["summary"]["chunks_changed"], 0)
        self.assertEqual(del_rel["summary"]["prose_changed"], 0)
        self.assertTrue(all("old" in c for c in del_rel["relations"]))

        added = diff_with(base.replace("## 小节一", "## 小节一改"),
                          extra_new="# 新篇\n\n## 新节\n")
        self.assertEqual(added["summary"]["essays_added"], 1)
        self.assertTrue(any(h["level"] == 2 and h["kind"] == "removed" for h in added["headings"]))
        self.assertTrue(any(h["level"] == 2 and h["kind"] == "added" for h in added["headings"]))

        # 自带六篇微型「旧 47 个 / 新 15 个二级标题」小样本，不依赖本地分支。
        old_counts = [8, 8, 8, 8, 8, 7]
        new_counts = [3, 3, 3, 2, 2, 2]
        self.assertEqual(sum(old_counts), 47)
        self.assertEqual(sum(new_counts), 15)
        for i, (oc, nc) in enumerate(zip(old_counts, new_counts)):
            if i == 0:
                h2o = ["## 保留0-0"] + [f"## 篇0节{k}" for k in range(1, oc - 1)] + ["## 这套设计的失败模式"]
            else:
                h2o = [f"## 保留{i}-0"] + [f"## 篇{i}节{k}" for k in range(1, oc)]
            h2n = [f"## 保留{i}-0"] + [f"## 新{i}节{k}" for k in range(1, nc)]
            lines_o = [f"# 篇{i}"] + h2o
            lines_n = [f"# 篇{i}"] + h2n
            (self.root / f"old/m{i}.nw").write_text("\n\n".join(lines_o) + "\n")
            (self.root / f"new/m{i}.nw").write_text("\n\n".join(lines_n) + "\n")
        # 清掉前面小用例留下的 a.nw/extra.nw，只留六篇干净对照。
        (self.root / "old/a.nw").unlink()
        (self.root / "new/a.nw").unlink()
        if (self.root / "new/extra.nw").exists():
            (self.root / "new/extra.nw").unlink()
        mini = json.loads(self.cmd(NW, "diff", "old", "new"))
        self.assertEqual(mini["h2"], {"old": 47, "new": 15})
        self.assertEqual(mini["summary"]["essays_added"], 0)
        self.assertEqual(mini["summary"]["essays_removed"], 0)
        removed_texts = [h.get("text", "") for h in mini["headings"] if h["kind"] == "removed"]
        self.assertTrue(any("这套设计的失败模式" in t for t in removed_texts))

    def test_editor_sugar_semantic_tokens(self):
        if not (ROOT / "tangle/editor/node_modules/vscode-textmate").exists():
            self.skipTest("editor node_modules not installed (make deps)")
        # 语法文件与 npm 包的生成互相独立，不能假定工作区已经跑过 make grammar。
        self.cmd("node", ROOT / "tangle/editor/tools/gen-grammar.js")
        script = r"""
const { tokens } = require(process.argv[1]);
(async () => {
  const sep = 'file<c> visit @\n<< 问候 >>\n~@\n[[ 问候 ]] @\n解释。\n~@\n<< 问候 >>= @\n    puts("hi");\n~@\n';
  const sug = 'file<c> visit @\n<< 问候 >>\n~@\n[[ 问候 ]] @\n解释。\n~@ -> << 问候 >>= @\n    puts("hi");\n~@\n';
  const t1 = await tokens(sep), t2 = await tokens(sug);
  const t3 = await tokens(sug.replace(']] @', ']]<decision> @'));
  console.log(JSON.stringify({t1, t2, t3}));
})().catch(e => { console.error(e); process.exit(1); });
"""
        out = self.cmd("node", "-e", script, str(ROOT / "tangle/editor/tokenize.js"))
        data = json.loads(out)
        self.assertTrue(data["t1"] and data["t2"], "chunk body not tokenized")
        self.assertTrue(all(t["line"] == 7 for t in data["t1"]))
        self.assertTrue(all(t["line"] == 6 for t in data["t2"]))
        shape = lambda ts: [(t["start"], t["end"], t["scopes"][1:]) for t in ts]
        self.assertEqual(shape(data["t1"]), shape(data["t2"]))

        self.assertEqual(shape(data["t1"]), shape(data["t3"]))

    def test_init_knowledge_docs_complete(self):
        self.cmd(NW, "init", "proj")
        agent = self.read("proj/AGENT.md")
        skill = self.read("proj/skills/nw.md")
        for heading in ("## 五个记号", "## 顺序", "## 写完必做", "## 写作纪律",
                        "## 常见报错", "## 解释与知识链接（可选）"):
            self.assertIn(heading, agent)
        for heading in ("## 一、写作的单位不是行，是一次讲解", "## 二、先讲，再写",
                        "## 三、块名是那段话的缩略", "## 五、顺序由清单决定"):
            self.assertIn(heading, skill)
        self.assertGreater(len(skill), 1000)

    def start_server(self, *args):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        log_path = self.root / f"server-{port}.log"
        log = open(log_path, "w+")
        proc = subprocess.Popen(
            [str(NW), str(args[0]), "-p", str(port), *[str(a) for a in args[1:]]],
            cwd=self.root, stdout=log, stderr=subprocess.STDOUT)

        def stop():
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=5)
            log.close()

        self.addCleanup(stop)
        return proc, port, log_path

    def http_get(self, port, path):
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            conn.request("GET", path)
            resp = conn.getresponse()
            headers = {k.lower(): v for k, v in resp.getheaders()}
            return resp.status, headers, resp.read().decode("utf8")
        finally:
            conn.close()

    def eventually(self, fn, what, timeout=10.0):
        deadline = time.monotonic() + timeout
        last = ""
        while time.monotonic() < deadline:
            try:
                val = fn()
                if val:
                    return val
            except Exception as e:  # noqa: BLE001 - 测试等待期间连接尚未就绪属正常
                last = repr(e)
            time.sleep(0.05)
        raise AssertionError(f"超时等待：{what}\n{last}")

    def wait_http(self, proc, port, path):
        def ok():
            if proc.poll() is not None:
                raise AssertionError(f"服务进程提前退出（{proc.returncode}）")
            status, headers, body = self.http_get(port, path)
            return (status, headers, body) if status == 200 else None

        return self.eventually(ok, f"GET {path} 200")

    def test_serve_static_preview(self):
        self.put("plain/hello page.html", "<h1>静态你好</h1>")
        self.put("plain/中文.html", "<p>中文页</p>")
        proc, port, log_path = self.start_server("serve", "plain")

        status, headers, body = self.wait_http(proc, port, "/")
        self.assertEqual(headers.get("cache-control"), "no-store")
        self.assertIn('href="hello%20page.html"', body)
        self.assertIn("http://localhost:", log_path.read_text(encoding="utf8"))

        self.assertIn("<h1>静态你好</h1>", self.http_get(port, "/hello%20page.html")[2])
        self.assertIn("<p>中文页</p>", self.http_get(port, "/%E4%B8%AD%E6%96%87.html")[2])
        self.assertEqual(self.http_get(port, "/../plain/hello%20page.html")[0], 404)
        self.assertEqual(self.http_get(port, "/%2e%2e/plain/hello%20page.html")[0], 404)
        self.assertEqual(self.http_get(port, "/index.html")[0], 200)

        # 目录里没有 index.html 时兜底页生效；真放进 index.html 后它优先，/__version 探针也可读。
        self.put("plain/index.html", "<h1>自定义首页</h1>")
        self.eventually(lambda: "自定义首页" in self.http_get(port, "/")[2], "自定义首页生效")
        v1 = self.wait_http(proc, port, "/__version")[2]
        self.assertTrue(v1.strip())
        time.sleep(0.02)
        self.put("plain/index.html", "<h1>第二个首页版本</h1>")
        self.eventually(lambda: self.http_get(port, "/__version")[2] != v1, "/__version 随 index.html 更新")

        # 端口被占时给出可执行的 fuser 提示。
        r = subprocess.run([str(NW), "serve", "-p", str(port), "plain"],
                           cwd=self.root, capture_output=True, text=True, timeout=10)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn(f"fuser -k {port}/tcp", r.stderr)

    def test_watch_reweaves_and_recovers(self):
        book_src = """# 目录页
book demo @
 essay book/a.nw;
 essay book/b.nw;
~@
dir top @
 file<c> main;
~@
"""
        a_good = "# A\n初版正文。\nfile<c> main += << 甲 >>;\n<< 甲 >>= @\n    int a;\n~@\n"
        b_good = "# B\n乙篇正文。\nfile<c> main += @\n    << 乙 >>\n~@\n<< 乙 >>= @\n    int b;\n~@\n"
        self.put("book/book.nw", book_src)
        self.put("book/a.nw", a_good)
        self.put("book/b.nw", b_good)

        # 不给位置参数：默认收 book/ 下全部 .nw，先 weave 再起 localhost 服务。
        self.put("weave/personal/notes.md", "independent")
        proc, port, log_path = self.start_server("watch")
        self.eventually(lambda: (self.root / "weave/index.html").exists(), "首次 weave 落盘")
        status, headers, body = self.wait_http(proc, port, "/index.html")
        self.assertEqual(headers.get("cache-control"), "no-store")
        self.assertIn("初版正文", body)
        self.assertIn("http://localhost:", log_path.read_text(encoding="utf8"))
        v0 = self.http_get(port, "/__version")[2]

        # 改源后自动重渲染，版本探针与页面内容一起更新。
        self.put("book/a.nw", a_good.replace("初版正文", "二版正文"))
        self.eventually(lambda: "二版正文" in self.http_get(port, "/index.html")[2],
                        "改源后自动更新到二版")
        self.eventually(lambda: self.http_get(port, "/__version")[2] != v0, "版本探针更新")

        # 写坏源：报错但不退出、不清掉上一版好页面；改回正确后自动恢复。
        self.put("book/a.nw", "写坏的一行\n~@\n")
        self.eventually(lambda: "重渲染跳过" in log_path.read_text(encoding="utf8"),
                        "重渲染失败已记日志")
        self.assertIsNone(proc.poll(), "源写坏时 watch 不应退出")
        self.assertIn("二版正文", self.http_get(port, "/index.html")[2])
        self.put("book/a.nw", a_good.replace("初版正文", "三版正文"))
        self.eventually(lambda: "三版正文" in self.http_get(port, "/index.html")[2],
                        "修好源后自动恢复")

        # 删掉一篇：新载荷里不再有该篇与它的目录页，笔记文件不受影响。
        self.put("book/book.nw", book_src.replace(" essay book/b.nw;\n", ""))
        (self.root / "book/b.nw").unlink()

        def b_gone():
            m = re.search(r'<script id="nw-data" type="application/json">(.*?)</script>',
                          self.http_get(port, "/index.html")[2], re.S)
            if not m:
                return False
            d = json.loads(m.group(1))
            return all(p["path"] != "book/b.nw" for p in d["essays"]) and "乙篇正文" not in "\n".join(
                l for pg in d["pages"] for x in pg["pieces"] if x["kind"] == "prose" for l in x["lines"])

        self.eventually(b_gone, "删篇后载荷移除旧篇")
        self.assertEqual(self.read("weave/personal/notes.md"), "independent")

    def test_watch_out_dir_dot_never_wipes_sources(self):
        a_src = """# A
第一版。
book demo @
 essay a.nw;
~@
dir top @
 file<c> main;
~@
file<c> main += << 甲 >>;
<< 甲 >>= @
    int a;
~@
"""
        self.put("a.nw", a_src)
        proc, port, _ = self.start_server("watch", "-o", ".", "a.nw")
        self.wait_http(proc, port, "/index.html")
        self.assertIn("第一版", self.http_get(port, "/index.html")[2])
        self.put("a.nw", a_src.replace("第一版", "第二版"))
        self.eventually(lambda: "第二版" in self.http_get(port, "/index.html")[2],
                        "输出到当前目录时也能重渲染")
        self.assertIn("第二版", self.read("a.nw"))
        self.assertIn("book demo", self.read("a.nw"))


if __name__ == "__main__":
    unittest.main()
