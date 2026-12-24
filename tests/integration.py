"""Exercise the public CLI and the programs readers actually get."""
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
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

    def test_init(self):
        self.cmd(NW, "init")
        self.assertIn("hello, neoweb", self.cmd("make", f"NW={NW}", "check", "all", "web"))
        self.assertIn("hello.c", self.read("weave/library.js"))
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
        self.assertIn('href="words.html#c-2"', self.read("site/story.html"))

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
        a, b = [self.read(f"site/{p}.html") for p in "ab"]
        self.assertIn("<p>这一行是正文。</p>", a)
        self.assertIn('href="#c-1"', a.split("</figure>")[0])
        self.assertIn('href="#c-2"', b.split("</figure>")[0])
        self.assertNotIn("int a;", b)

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
        for mode in [[], ["-m"]]:
            self.cmd(NW, "weave", "-o", "site", *mode, *reversed(paths))
            page = self.read("site/index." + ("md" if mode else "html"))
            offsets = [page.index(t) for t in ["First", "Second", "Third", "Last"]]
            self.assertEqual(offsets, sorted(offsets))
        self.assertEqual(len(list((self.root / "site").glob("*.html"))), 8)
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


if __name__ == "__main__":
    unittest.main()
