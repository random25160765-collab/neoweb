#!/usr/bin/env python3
"""破点的用例。跑法：python3 test_bootstrap.py

v3 的每份源都要有一本书：用例把 t.nw 当成那一篇，另写一份 book.nw 收它。
篇的路径与命令行给的一致（都在临时目录里用相对路径），这是 merge 对号的方式。
"""

import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BOOT = os.path.join(HERE, "bootstrap.py")

fails = []
passed = 0

# 默认的书：只收 t.nw。
BOOK = """\
book test @
	essay t.nw;
~@
"""


def _files(src, extra, book):
    # src 为 None：这一例不用默认的 t.nw（多篇的用例自己给 extra）。
    files = {"book.nw": book} if src is None else {"t.nw": src, "book.nw": book}
    if extra:
        files.update(extra)
    return files


def _write(d, files):
    for name, text in files.items():
        p = os.path.join(d, name)
        parent = os.path.dirname(p)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write(text)


def _run(args, files, timeout=60):
    """把文件写进临时目录，在那里跑一次，返回 (returncode, stdout+stderr)。

    timeout 是硬上限：规模用例（chain 2000、diamond 22）在这里判"退回平方/指数"，
    卡住比报错更该被看见——超时按失败记，不是让整个套件挂在那里。
    """
    d = tempfile.mkdtemp()
    try:
        _write(d, files)
        names = sorted(files)
        try:
            r = subprocess.run([sys.executable, BOOT] + args + names,
                               cwd=d, capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            raise AssertionError(f"超时（{timeout}s）：{' '.join(args)}") from None
        return r.returncode, r.stdout + r.stderr
    finally:
        shutil.rmtree(d)


def run(args, src, extra=None, book=BOOK, timeout=60):
    return _run(args, _files(src, extra, book), timeout)


def tangle_content(src, relpath, extra=None, book=BOOK, timeout=60):
    """跑 tangle，返回产物的内容（找不到返回 None）。"""
    d = tempfile.mkdtemp()
    try:
        files = _files(src, extra, book)
        _write(d, files)
        outdir = os.path.join(d, "out")
        try:
            r = subprocess.run([sys.executable, BOOT, "tangle", "-o", outdir] + sorted(files),
                               cwd=d, capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            raise AssertionError(f"超时（{timeout}s）：tangle {relpath}") from None
        if r.returncode:
            raise AssertionError(f"tangle 失败：{r.stdout}{r.stderr}")
        target = os.path.join(outdir, relpath)
        if not os.path.exists(target):
            return None
        with open(target, encoding="utf-8") as f:
            return f.read()
    finally:
        shutil.rmtree(d)


def eq(name, src, relpath, want, extra=None, book=BOOK, timeout=60):
    global passed
    try:
        got = tangle_content(src, relpath, extra, book, timeout)
        if got != want:
            fails.append(f"{name}\n  got : {got!r}\n  want: {want!r}")
        else:
            passed += 1
    except AssertionError as e:
        fails.append(f"{name}\n  {e}")


def _check(name, src, extra, book, timeout):
    """跑一次 check。超时就记一条失败，不中断整个套件。"""
    try:
        return run(["check"], src, extra, book, timeout)
    except AssertionError as e:
        fails.append(f"{name}\n  {e}")
        return None


def bad(name, src, needle, extra=None, book=BOOK, timeout=60):
    """check 必须失败，而且输出里有 needle。"""
    global passed
    got = _check(name, src, extra, book, timeout)
    if got is None:
        return
    rc, out = got
    if rc == 0:
        fails.append(f"{name}\n  没有报错")
    elif needle not in out:
        fails.append(f"{name}\n  got : {out.strip()}\n  want 含: {needle}")
    elif "Traceback" in out:
        fails.append(f"{name}\n  报了 Traceback，应该是 file:line: 一句话：\n{out.strip()}")
    else:
        passed += 1


def ok(name, src, needle="", extra=None, book=BOOK, timeout=60):
    """check 必须通过。"""
    global passed
    got = _check(name, src, extra, book, timeout)
    if got is None:
        return
    rc, out = got
    if rc != 0:
        fails.append(f"{name}\n  不该报错却报了：{out.strip()}")
    elif needle and needle not in out:
        fails.append(f"{name}\n  输出里没有 {needle!r}：{out.strip()}")
    else:
        passed += 1


def warn(name, src, needle, extra=None, book=BOOK, timeout=60):
    """check 通过但有警告。"""
    global passed
    got = _check(name, src, extra, book, timeout)
    if got is None:
        return
    rc, out = got
    if rc != 0:
        fails.append(f"{name}\n  报错了：{out.strip()}")
    elif needle not in out:
        fails.append(f"{name}\n  警告里没有 {needle!r}：{out.strip()}")
    else:
        passed += 1


def once(name, src, needle, extra=None, book=BOOK, timeout=60):
    """check 必须失败，而且 needle 只出现一次：环不该按路径报 N 遍。"""
    global passed
    got = _check(name, src, extra, book, timeout)
    if got is None:
        return
    rc, out = got
    n = out.count(needle)
    if rc == 0:
        fails.append(f"{name}\n  没有报错")
    elif n != 1:
        fails.append(f"{name}\n  {needle!r} 出现了 {n} 次：\n{out.strip()}")
    else:
        passed += 1


def ast_json(src, extra=None, book=BOOK):
    import json
    rc, out = run(["parse", "--ast"], src, extra, book)
    if rc != 0:
        raise AssertionError(f"parse --ast 失败：{out.strip()}")
    return json.loads(out)


def ast_case(name, src, check, extra=None, book=BOOK):
    """parse --ast 的 JSON 必须满足 check；check 返回 None 表示通过。"""
    global passed
    try:
        problem = check(ast_json(src, extra, book))
        if problem:
            fails.append(f"{name}\n  {problem}")
        else:
            passed += 1
    except Exception as e:  # noqa: BLE001 - 用例失败要汇总，不要中断
        fails.append(f"{name}\n  {e}")


# ================================================================ 骨架与 tangle

eq("骨架：草案的例子",
   """\
dir top @
	dir            .github;
	dir            book;
	file           .gitignore;
	file<py>       bootstrap;
	file<license>  LICENSE;
	file<makefile> Makefile;
	file<md>       README;
~@

<< include >>= @
	#include<stdio.h>
~@

<< printer >>= @
	printf("hello world!\\n");
~@

<< main >>= @
	int main() {
		<< printer >>
		return 0;
	}
~@

file<c> hello_world @
	<< include >>
	<< main >>
~@

dir book @
	file<c> hello_world;
~@
""",
   "book/hello_world.c",
   '#include<stdio.h>\n\nint main() {\n\n\tprintf("hello world!\\n");\n\n\treturn 0;\n}\n')

eq("围栏：块内的 << 与 ~@ 是字面，围栏行不落盘",
   """\
dir top @
	file<md> a;
~@
file<md> a @
	<< tpl >>
~@
<< tpl >>= @
	````
	line one
	<< not-a-chunk >>
	~@
	````
	last
~@
""",
   "a.md",
   "line one\n<< not-a-chunk >>\n~@\nlast\n")

# ================================================================ 命名空间

eq("!! 声明 + 全名引用",
   """\
dir top @
	file<c> a;
~@

file<c> a @
	<< x::helper >>
~@

!! x::
<< helper >>= @
	int helper;
~@
~::
""",
   "a.c", "int helper;\n")

eq("!! 嵌套糖",
   """\
dir top @
	file<c> a;
~@
file<c> a @
	<< x::y::z >>
~@
!! x::y::
<< z >>= @
	int z;
~@
~::~::
""",
   "a.c", "int z;\n")

eq("块名自带全名",
   """\
dir top @
	file<c> a;
~@
file<c> a @
	<< d::e::f::g >>
~@
<< d::e::f::g >>= @
	int g;
~@
""",
   "a.c", "int g;\n")

eq("chunk 体内短名在当前 ns 解析",
   """\
dir top @
	file<c> a;
~@
file<c> a @
	<< x::outer >>
~@
!! x::
<< outer >>= @
	<< inner >>
	<< inner >>
~@
<< inner >>= @
	int inner;
~@
~::
""",
   "a.c", "int inner;\n\nint inner;\n")

eq("使用处引入（file 体，跨行）",
   """\
dir top @
	file<c> a;
~@
file<c> a @
	x::
		<<helper>>
	~::
~@
!! x::
<< helper >>= @
	int helper;
~@
~::
""",
   "a.c", "int helper;\n")

eq("使用处引入（紧凑单行）",
   """\
dir top @
	file<c> a;
~@
file<c> a @
	x:: <<helper>> ~::
~@
!! x::
<< helper >>= @
	int helper;
~@
~::
""",
   "a.c", "int helper;\n")

eq("多层引入 + 嵌套关闭",
   """\
dir top @
	file<c> a;
~@
file<c> a @
	what::the::fuck::  <<c>> ~::~::~::
~@
!! what::
	!! the::
		!! fuck::
			<< c >>= @
				int c;
			~@
		~::
	~::
~::
""",
   "a.c", "int c;\n")

# ================================================================ | 接线

eq("| 等价换行",
   """\
dir top @
	file<c> a;
~@
file<c> a @
	<<one>> | <<two>> | <<three>>
~@
<< one >>= @
	1
~@
<< two >>= @
	2
~@
<< three >>= @
	3
~@
""",
   "a.c", "1\n\n2\n\n3\n")

eq("| 与换行混用",
   """\
dir top @
	file<c> a;
~@
file<c> a @
	<<one>> | <<two>>
	<<three>>
~@
<< one >>= @
	1
~@
<< two >>= @
	2
~@
<< three >>= @
	3
~@
""",
   "a.c", "1\n\n2\n\n3\n")

# ================================================================ 缩进

eq("chunk 体剥公共缩进",
   """\
dir top @
	file<c> a;
~@
file<c> a @
	<< x >>
~@
<< x >>= @
		if (a) {
			b();
		}
~@
""",
   "a.c", "if (a) {\n\tb();\n}\n")

eq("chunk 体内实例缩进叠加",
   """\
dir top @
	file<c> a;
~@
file<c> a @
	<< outer >>
~@
<< outer >>= @
	int outer() {
		<< inner >>
	}
~@
<< inner >>= @
	inner();
~@
""",
   "a.c", "int outer() {\n\n\tinner();\n}\n")

# ================================================================ 追加接线

eq("dir 追加的糖：dir X += dir Y;",
   """\
dir top @
	dir a;
~@
dir a @
	file<c> one;
~@
dir top += dir b;
dir b @
	file<c> two;
~@
file<c> one @
	<< p >>
~@
file<c> two @
	<< q >>
~@
<< p >>= @
	p
~@
<< q >>= @
	q
~@
""",
   "b/two.c", "q\n")

eq("dir 追加的糖：dir X += file<t> Y;",
   """\
dir top @
	dir a;
~@
dir top += file<c> extra;
file<c> extra @
	<< p >>
~@
<< p >>= @
	p
~@
""",
   "extra.c", "p\n")

eq("纯 += ：第一次出现就是创建（dir 与 file）",
   """\
dir top @
~@
dir top += @
	dir sub;
~@
dir sub @
	file<c> a;
~@
file<c> a += @
	<< p >>
~@
<< p >>= @
	p
~@
""",
   "sub/a.c", "p\n")

eq("file 追加的糖：file<t> X += << c >>;",
   """\
dir top @
	file<c> a;
~@
file<c> a @
	<< first >>
~@
file<c> a += << second >>;
<< first >>= @
	one
~@
<< second >>= @
	two
~@
""",
   "a.c", "one\n\ntwo\n")

eq("+= 与 @ 混用：同一对象的体按行号接在后面",
   """\
dir top @
	file<c> a;
~@
file<c> a += @
	<< first >>
~@
file<c> a += @
	<< second >>
~@
<< first >>= @
	one
~@
<< second >>= @
	two
~@
""",
   "a.c", "one\n\ntwo\n")

# ---- 篇序决定拼接顺序：同一批源，换书的次序，产物就跟着换 ----

ORDER_A = """\
dir top @
	file<c> x;
~@
file<c> x @
	<< one >>
~@
<< one >>= @
	A
~@
"""

ORDER_B = """\
file<c> x += @
	<< two >>
~@
<< two >>= @
	B
~@
"""

BOOK_AB = """\
book test @
	essay a.nw;
	essay b.nw;
~@
"""

BOOK_BA = """\
book test @
	essay b.nw;
	essay a.nw;
~@
"""

eq("分片按篇序拼接（a → b）",
   None, "x.c", "A\n\nB\n",
   extra={"a.nw": ORDER_A, "b.nw": ORDER_B}, book=BOOK_AB)

eq("分片按篇序拼接（b → a）",
   None, "x.c", "B\n\nA\n",
   extra={"a.nw": ORDER_A, "b.nw": ORDER_B}, book=BOOK_BA)

# ---- 书的结构 ----

NESTED_BOOK = """\
book test @
	name 测试书;
	part outer;
~@
part outer @
	name 外层;
	part inner;
	essay t.nw;
~@
part inner @
	name 内层;
~@
"""

ok("book / part 嵌套：先序展开通过检查",
   """\
dir top @
	file<c> a;
~@
file<c> a @
	<< p >>
~@
<< p >>= @
	p
~@
""",
   book=NESTED_BOOK)

bad("essay 收了输入里没有的篇",
    """\
dir top @
~@
""",
    "book 收了这一篇，但输入里没有：ghost.nw",
    book="""\
book test @
	essay t.nw;
	essay ghost.nw;
~@
""")

bad("part 引用了没有定义的部",
    """\
dir top @
~@
""",
    "引用了没有定义的 part：ghost",
    book="""\
book test @
	part ghost;
	essay t.nw;
~@
""")

bad("part 成环",
    """\
dir top @
~@
""",
    "part 成环",
    book="""\
book test @
	part a;
	essay t.nw;
~@
part a @
	part b;
~@
part b @
	part a;
~@
""")

bad("同一篇被收了两次",
    """\
dir top @
~@
""",
    "同一篇被收了两次",
    book="""\
book test @
	essay t.nw;
	essay t.nw;
~@
""")

bad("没有 book 定义",
    """\
dir top @
~@
""",
    "没有 book 定义",
    book="")

bad("book 定义两次",
    """\
dir top @
~@
""",
    "book 重复定义",
    book="""\
book test @
	essay t.nw;
~@
book test @
	essay t.nw;
~@
""")

bad("+= 到不存在的 book",
    """\
dir top @
~@
book other += essay t.nw;
""",
    "+= 到不存在的 book：other")

ast_case("未收录的 .nw 不进 AST",
         """\
dir top @
~@
""",
         lambda d: None if d["book"]["order"] == ["t.nw"] and "stray" not in d["chunks"]
         else f"未收录的篇还是进来了：{d['book']['order']} / {list(d['chunks'])}",
         extra={"stray.nw": """\
file<c> stray @
	<< s >>
~@
<< s >>= @
	stray
~@
"""})

# ================================================================ 错误

bad("!! 内引用根：不回退",
    """\
dir top @
	file<c> a;
~@
file<c> a @
	<< x::outer >>
~@
<< include >>= @
	#include<stdio.h>
~@
!! x::
<< outer >>= @
	<< include >>
~::
""",
    "未定义的 chunk：x::include")

bad("chunk 重复实现",
    """\
dir top @
	file<c> a;
~@
<< x >>= @
	1
~@
<< x >>= @
	2
~@
""",
    "chunk x 重复实现")

bad("实例化未定义的 chunk",
    """\
dir top @
	file<c> a;
~@
file<c> a @
	<< ghost >>
~@
""",
    "未定义的 chunk：ghost")

bad("循环实例化",
    """\
dir top @
	file<c> a;
~@
file<c> a @
	<< p >>
~@
<< p >>= @
	<< q >>
~@
<< q >>= @
	<< p >>
~@
""",
    "循环实例化")

bad("file 体内非实例内容",
    """\
dir top @
	file<c> a;
~@
file<c> a @
	这是散文，不该出现在 file 体里
~@
""",
    "file 体内只能是 chunk 实例")

bad("chunk 体内定义 chunk",
    """\
dir top @
	file<c> a;
~@
file<c> a @
	<< outer >>
~@
<< outer >>= @
	<< inner >>= @
		x
	~@
~@
""",
    "chunk 体内不能再定义 chunk")

bad("同一 dir 挂载两次",
    """\
dir top @
	dir sub;
~@
dir other @
	dir sub;
~@
dir sub @
~@
""",
    "挂载了 2 次")

bad("物理路径冲突（dir 与无类型 file 同名）",
    """\
dir top @
	dir x;
	file x;
~@
file<c> a @
	<< i >>
~@
<< i >>= @
	i
~@
""",
    "物理路径冲突")

ok("同名不同类型不冲突",
   """\
dir top @
	file<c> x;
	file<py> x;
~@
file<c> x @
	<< a >>
~@
file<py> x @
	<< a >>
~@
<< a >>= @
	a
~@
""")

ok("骨架先行：挂载未定义的 dir/file 是空内容",
   """\
dir top @
	dir placeholder;
	file<md> TODO;
~@
""")

bad("缺少 top",
   """\
file<c> a @
	<< x >>
~@
<< x >>= @
	x
~@
""",
   "缺少 dir top")

bad("top 只能由 @ 建立：只写 += 报错",
   """\
dir top += @
	file<c> a;
~@
file<c> a @
	<< x >>
~@
<< x >>= @
	x
~@
""",
   "top 必须先 dir top @")

bad("同一个对象两次 @",
   """\
dir top @
~@
dir top @
~@
""",
   "dir top 重复定义")

bad("命名空间与 chunk 同名",
   """\
dir top @
	file<c> a;
~@
file<c> a @
	<< x >>
~@
<< x >>= @
	body
~@
!! x::
<< y >>= @
	y
~@
~::
""",
   "命名空间 x 与同名 chunk 冲突")

bad("挂载写在 dir 外",
   """\
dir ghost;
""",
   "挂载必须写在某个 dir 体内")

# ================================================================ 警告

warn("不可达 chunk",
     """\
dir top @
	file<c> a;
~@
file<c> a @
	<< used >>
~@
<< used >>= @
	u
~@
<< unused >>= @
	n
~@
""",
     "不可达")

warn("未挂载的 file",
     """\
dir top @
	file<c> a;
~@
file<c> a @
	<< used >>
~@
<< used >>= @
	u
~@
file<md> orphan @
	<< used >>
~@
""",
     "orphan<md> 已定义但未挂载")

# ================================================================ parse --ast

ast_case("parse --ast：book 先序与 file 实例",
         """\
dir top @
	file<c> a;
~@
file<c> a @
	<< p >>
~@
<< p >>= @
	p
~@
""",
         lambda d: None if d["book"]["order"] == ["t.nw"]
         and d["files"]["a<c>"]["insts"] == ["p"]
         else f"结构不对：{d['book']} / {d['files']}")

# ================================================================ 规模：形状不该决定成本

def diamond_src(n, exits=3):
    """n 层、每层 exits 个出口：块数只有 n，路径数是 exits^(n-1)。

    这是"按路径走图"的实现最容易露馅的形状：块并不多，探的路却指数级。
    出口取三个而不是两个，是为了让判据落在算法上而不是机器速度上：
    两个出口时旧实现只要 6.9 秒，"快机器能过"会把回归放走。
    """
    s = ["dir top @", "\tfile<c> a;", "~@", "file<c> a @", "\t<< d0 >>", "~@"]
    for i in range(n):
        s.append(f"<< d{i} >>= @")
        s += [f"\t<< d{i + 1} >>"] * exits if i < n - 1 else ["\tx"]
        s.append("~@")
    return "\n".join(s) + "\n"


def chain_src(n):
    """n 层一条链：c0 → c1 → … → c(n-1)，每层一行字。

    深度由源决定：递归实现在这里撞栈；逐层返回列表的实现在这里是 O(n²) 拷贝。
    """
    s = ["dir top @", "\tfile<c> a;", "~@", "file<c> a @", "\t<< c0 >>", "~@"]
    for i in range(n):
        s.append(f"<< c{i} >>= @")
        s.append(f"\tl{i}")
        if i < n - 1:
            s.append(f"\t<< c{i + 1} >>")
        s.append("~@")
    return "\n".join(s) + "\n"


ok("diamond 22：22 层三出口，check 走块不走路径", diamond_src(22), timeout=10)

ok("chain 2000：check 不吃调用栈", chain_src(2000), timeout=20)

eq("chain 2000：tangle 直接追加，不逐层返回",
   chain_src(2000), "a.c",
   "\n\n".join(f"l{i}" for i in range(2000)) + "\n",
   timeout=20)

once("环只报一次：a → b → a 不按路径重复",
     """\
dir top @
	file<c> a;
~@
file<c> a @
	<< p >>
~@
<< p >>= @
	<< q >>
~@
<< q >>= @
	<< p >>
~@
""",
     "循环实例化")


# ================================================================ 知识与关系（12 月 24 日新增）

import json as _json


def _ast(src, extra=None, book=BOOK):
    d = tempfile.mkdtemp()
    try:
        files = _files(src, extra, book)
        _write(d, files)
        r = subprocess.run([sys.executable, BOOT, "parse", "--ast"] + sorted(files),
                           cwd=d, capture_output=True, text=True, timeout=60)
        if r.returncode != 0:
            raise AssertionError(f"parse --ast 失败：{r.stdout}\n{r.stderr}")
        return _json.loads(r.stdout)
    finally:
        shutil.rmtree(d)


def ast_test(name, fn):
    global passed
    try:
        fn()
        passed += 1
    except Exception as e:
        fails.append(f"{name}\n  {e}")


def _need(cond, msg):
    if not cond:
        raise AssertionError(msg)


# 1. 同名 note 与 chunk 分表共存，锚点身份分开
def _t_same_name():
    src = "见 [[问候]]，代码看 << 问候 >>。\n\n[[ 问候 ]] @\n解释。\n~@\n\n<< 问候 >>= @\nint a = 1;\n~@\n\n[[ 问候 ]] -> << 问候 >>;\n"
    a = _ast(src)
    _need(len(a["notes"]) == 1 and a["notes"][0]["name"] == "问候", "note 表没收到 问候")
    _need("问候" in a["chunks"], "chunk 表没收到 问候")
    ncites = [c for c in a["cites"] if c["target_kind"] == "note"]
    ccites = [c for c in a["cites"] if c["target_kind"] == "chunk"]
    _need(len(ncites) == 1 and ncites[0]["resolved"] == 0, f"note 引用没解析到 note：{ncites}")
    _need(len(ccites) == 1 and ccites[0]["target_kind"] == "chunk", f"chunk 引用没分表：{ccites}")
    _need(len(a["relations"]) == 1 and a["relations"][0]["src_kind"] == "note"
          and a["relations"][0]["dst_kind"] == "chunk", "-> 关系端点类型不对")


ast_test("同名 note 与 chunk 分表共存", _t_same_name)

# 2. 连写糖与分开写等价（tangle 产物逐字节相同，关系相同）
_SUGAR_SRC = "[[ 问候 ]] @\n说明。\n~@ -> << 问候 >>= @\nint x = 1;\n~@\n"
_SEP_SRC = "[[ 问候 ]] @\n说明。\n~@\n\n<< 问候 >>= @\nint x = 1;\n~@\n\n[[ 问候 ]] -> << 问候 >>;\n"
_SRC_W = "\nfile<c> a += @\n<< 问候 >>\n~@\n"


def _t_sugar_eq():
    d1, d2 = tempfile.mkdtemp(), tempfile.mkdtemp()
    book = "book test @\nessay t.nw;\n~@\n"
    tail = _SRC_W + "\ndir top @\nfile<c> a;\n~@\n"
    try:
        for d, s in ((d1, _SUGAR_SRC), (d2, _SEP_SRC)):
            _write(d, {"book.nw": book, "t.nw": s + tail})
            r = subprocess.run([sys.executable, BOOT, "tangle", "-o", "out", "book.nw", "t.nw"],
                               cwd=d, capture_output=True, text=True)
            _need(r.returncode == 0, f"tangle 失败：{r.stdout}{r.stderr}")
        c1 = open(os.path.join(d1, "out", "a.c")).read()
        c2 = open(os.path.join(d2, "out", "a.c")).read()
        _need(c1 == c2 and "int x = 1;" in c1, f"连写糖产物不等价：{c1!r} vs {c2!r}")
        r1 = _ast(_SUGAR_SRC + tail)["relations"]
        _need(len(r1) == 1 and r1[0]["rel"] == "->", f"连写糖关系不对：{r1}")
    finally:
        shutil.rmtree(d1)
        shutil.rmtree(d2)


ast_test("连写糖 ~@ -> << >>= @ 与分开写等价", _t_sugar_eq)

# 3. Callout、^id、同标题、跨篇块引用与歧义
def _t_callout():
    src = ("> [!theorem]+ 定理甲\n> 定理正文。\n^t1\n\n本篇 [[#^t1]]。\n\n"
           "> [!theorem] 同名标题\n> 甲\n\n> [!theorem] 同名标题\n> 乙\n")
    extra = {"u.nw": "# U\n\n跨篇 [[t#^t1|显示]] 与 [[t#^t1]]。\n"}
    book = "book test @\nessay t.nw;\nessay u.nw;\n~@\n"
    a = _ast(src, extra, book)
    ids = [(n["id"], n["fold"], n["title"], n["type"], n["syntax"]) for n in a["notes"]]
    _need(("t1", "+", "定理甲", "theorem", "callout") in ids, f"Callout 字段丢失：{ids}")
    bc = [c for c in a["cites"] if c["kind"] == "block"]
    _need(len(bc) == 3 and all(c["resolved"] == 0 for c in bc), f"块引用解析不对：{bc}")
    _need(any(c.get("alias") == "显示" for c in bc), f"块引用别名没保留：{bc}")
    titles = [n for n in a["notes"] if n["title"] == "同名标题"]
    _need(len(titles) == 2, "同名 Callout 被合并了")
    # 同标题歧义：按标题查不猜某一条
    c_amb = [c for c in a["cites"] if c["target"] == "同名标题"]
    _need(not c_amb or all(c["resolved"] == -1 for c in c_amb), "歧义标题不该悄悄命中")


ast_test("Callout 字段、^id 与跨篇块引用、歧义处理", _t_callout)

# 4. 一行两次引用分别定位，标题与段落有起止行，结构行不混进散文
def _t_positions():
    src = "# 标题甲\n\n本行 [[甲]] 再 [[甲]]。\n\n[[ 甲 ]] @\n正文。\n~@\n\nrelation r 关系;\n"
    extra = {"u.nw": "第二篇普通段落。\n<< 实 >>= @\nint v;\n~@\n[[ 乙 ]] @\n乙体。\n~@\n[[ 乙 ]] -> << 实 >>;\n"}
    a = _ast(src, extra, "book test @\nessay t.nw;\nessay u.nw;\n~@\n")
    cs = [c for c in a["cites"] if c["file"] == "t.nw"]
    _need(len(cs) == 2 and cs[0]["line"] == 3 and cs[1]["line"] == 3 and cs[0]["col"] != cs[1]["col"],
          f"一行两次引用坐标不对：{cs}")
    _need(all("end" in c and "col_end" in c for c in cs), "引用缺结束位置字段")
    _need(any(h["text"] == "标题甲" and h["line"] == 1 for h in a["headings"]), f"标题坐标缺失：{a['headings']}")
    ptexts = [p["text"] for p in a["prose"]]
    _need(any("第二篇普通段落" in t for t in ptexts), f"第二篇段落没进 prose：{ptexts}")
    _need(not any("relation r 关系" in t for t in ptexts), f"关系声明混进了散文：{ptexts}")
    _need(all(p["file"] in ("t.nw", "u.nw") for p in a["prose"]), "prose 文件归属错误")


ast_test("引用/标题/段落坐标与跨文件散文归属", _t_positions)

# 5. 语法陷阱：[[nodiscard]]、字符串、位移、行内代码与围栏不产引用
def _t_syntax_traps():
    src = """散文 `[[行内代码]]` 和 %% [[注释]] %% 不算，[[真引用]] 算。
代码 `a << b` 也不算。

```c
[[nodiscard]] int f() { const char* s = "[[字符串]]"; return 1 << 2; }
```

[[ 真引用 ]] @
块正文 [[内引]]。
~@

<< 实 >>= @
[[nodiscard]] int g() { return 1 << 2; }
~@
"""
    a = _ast(src)
    toks = sorted(c["token"] for c in a["cites"])
    _need(toks == sorted(["[[真引用]]", "[[内引]]"]), f"不该扫到的引用被扫进来了：{toks}")


ast_test("nodiscard/字符串/位移/围栏/行内代码/注释不误报引用", _t_syntax_traps)

# 6. 散文里的程序引用不增加实例、不改可达性（tangle/check 需要 top，放在 t.nw 内）
TOP = "\ndir top @\n~@\n"
ok("散文 << 纯片段 >> 不改变不可达判定", "<< 纯片段 >>= @\nint pure(void) { return 0; }\n~@\n\n见 << 纯片段 >>。\n" + TOP,
   "")
warn("散文引用程序块仍按未实例化警告", "<< 纯片段 >>= @\nint pure(void) { return 0; }\n~@\n\n见 << 纯片段 >>。\n" + TOP,
     "不可达")

# 7. 重名与错误端点、未声明关系
bad("note 同文件重名", "[[ 甲 ]] @\n一。\n~@\n[[ 甲 ]] @\n二。\n~@\n" + TOP, "重名")

def _bad_cross_note():
    global passed
    rc, out = run(["check"], "[[ 甲 ]] @\n一。\n~@\n" + TOP,
                  extra={"b.nw": "[[ 甲 ]] @\n二。\n~@\n"},
                  book="book test @\nessay t.nw;\nessay b.nw;\n~@\n")
    _need(rc != 0 and "先见" in out and "b.nw:1:" in out, f"跨篇 note 重名诊断不全：{out}")
    passed += 1


ast_test("note 跨篇重名报错含两处位置", _bad_cross_note)
bad("关系未声明", "[[ 甲 ]] @\n一。\n~@\n[[ 乙 ]] @\n二。\n~@\n[[ 甲 ]] supersedes [[乙]];\n" + TOP, "未声明的关系")
bad("关系左端点找不到（note 不能拿 chunk 顶替）",
    "[[ 甲 ]] @\n一。\n~@\n<< 实 >>= @\nint x;\n~@\n[[ 不存在 ]] -> << 实 >>;\n" + TOP, "关系左端点找不到")
bad("关系右端点找不到", "[[ 甲 ]] @\n一。\n~@\n[[ 甲 ]] -> << 不存在 >>;\n" + TOP, "关系右端点找不到")
bad("未闭合的 note 报起始行号", "\n[[ 没闭合 ]] @\n正文。\n", "t.nw:2:")

# 8. 外部 Wiki 链接 vs 块引用警告
ok("外部普通 [[页面]] 不报错不警告", "见 [[外部某个页面]]。\n" + TOP)
warn("[[#^缺]] 找不到给警告", "见 [[#^nope]]。\n" + TOP, "找不到知识块的块引用目标")

# 9. 未收录篇不提供目标
def _t_unlisted():
    src = "见 [[别的]]。\n"
    extra = {"other.nw": "[[ 别的 ]] @\n未收录。\n~@\n"}
    a = _ast(src, extra, "book test @\nessay t.nw;\n~@\n")
    _need(len(a["notes"]) == 0 and a["cites"][0]["resolved"] == -1,
          f"未收录篇偷偷提供了知识目标：{a['notes']} {a['cites']}")


ast_test("未收录篇即使传在命令行也不提供目标", _t_unlisted)

# 10. supersedes 语义题：关系不增生正文引用，删掉关系提及仍在
def _t_supersedes():
    src = "正文提及 [[最短缩进规则]]。\n\n[[ 公共前缀规则 ]] @\n新规则。\n~@\n[[ 最短缩进规则 ]] @\n旧规则。\n~@\n"
    with_rel = src + "\nrelation supersedes 取代;\n[[公共前缀规则]] supersedes [[最短缩进规则]];\n"
    a1 = _ast(with_rel)
    _need(len(a1["relations"]) == 1 and a1["relations"][0]["rel"] == "supersedes", "supersedes 关系没记上")
    _need(len(a1["cites"]) == 1 and a1["cites"][0]["target"] == "最短缩进规则",
          f"关系端点被多算了正文引用：{a1['cites']}")
    a2 = _ast(src)
    _need(len(a2["relations"]) == 0 and len(a2["cites"]) == 1, "删掉关系后正文提及应仍在、关系消失")


ast_test("supersedes 与正文提及分离且端点不重复计引用", _t_supersedes)

# 11. 结构断言 uses：直接实例数、C 函数调用不算、行号
ok("uses 恰好三次通过",
   "<< a >>= @\n<< b >>\n<< b >>\n<< b >>\n~@\n<< b >>= @\nint b1;\n~@\nassert <<a>> uses <<b>> exactly 3;\n" + TOP)
bad("uses 无 exactly 时 0 次失败", "<< a >>= @\nmerge(1, 2);\n~@\n<< merge >>= @\nint m;\n~@\nassert <<a>> uses <<merge>>;\n" + TOP,
    "t.nw:7: 结构断言失败")
bad("uses exactly 计数不符", "<< a >>= @\n<< b >>\n~@\n<< b >>= @\nint b1;\n~@\nassert <<a>> uses <<b>> exactly 2;\n" + TOP,
    "直接实例化次数 1，要求 2")
bad("assert 端点未定义", "assert <<没定义>> uses <<也没有>>;\n" + TOP, "断言里的 chunk 未定义")

# 12. verifies 与 file += 接入测试产物；关系不写进产物也不等于已验证
def _t_verifies_file_append():
    src = ("relation verifies 验证;\n[[ 规则 ]] @\n规则说明。\n~@\n[[ 规则 ]] verifies << 测体 >>;\n"
           "<< 主 >>= @\nint main(void) { return 0; }\n~@\n"
           "<< 测体 >>= @\nint test_body(void) { return 0; }\n~@\n"
           "file<c> smoke @\n<< 测体 >>\n~@\nfile<c> smoke += << 主 >>;\n"
           "dir top @\nfile<c> smoke;\n~@\n")
    got = tangle_content(src, "smoke.c")
    _need(got is not None and "test_body" in got and "int main" in got, f"file += 测试综合不对：{got}")
    _need("verifies" not in got and "验证" not in got, "作者关系不该写进 C 产物")


ast_test("verifies 关系与 file += 测试综合分离", _t_verifies_file_append)

# 13. 词汇与视图声明及错误
def _t_vocab_view():
    src = "vocabulary 数学词汇 @\ntheorem 定理;\nlemma 引理;\n~@\nview 精简 @\ntheorem fold;\n~@\n"
    a = _ast(src)
    _need(a["vocabulary"]["theorem"]["label"] == "定理", f"词汇标签不对：{a['vocabulary']}")
    _need(a["views"] and a["views"][0]["name"] == "精简" and a["views"][0]["rules"][0]["mode"] == "fold",
          f"视图规则不对：{a['views']}")


ast_test("vocabulary 与 view 进入 AST", _t_vocab_view)
bad("view 只认 show/fold", "view 坏 @\ntheorem hide;\n~@\n" + TOP, "视图项应为")
bad("知识类型重复声明指出先见", "vocabulary 甲 @\ntheorem 定理;\n~@\nvocabulary 乙 @\ntheorem 重复;\n~@\n" + TOP,
    "先见于")


def _t_unnamed_note():
    src = ("vocabulary 词 @\ndecision 决策;\n~@\n[[ ]]<decision> @\n无名一。\n~@\n"
           "[[ ]]<decision> @\n无名二。\n~@\n[[ ]] @\n无类型无名。\n~@\n正文 [[decision]]。\n")
    a = _ast(src)
    _need(len(a["notes"]) == 3, f"无名 note 没收齐：{a['notes']}")
    _need(all(n["name"] == "" for n in a["notes"]), f"无名 note 不该有全名：{a['notes']}")
    _need(a["notes"][0]["title"] == "decision" and a["notes"][2]["title"] == "note",
          f"无名 note 默认标题不对：{a['notes']}")
    # decision 有两条同标题（两个无名 decision 块），按标题引用属歧义，不猜其中一条
    c = [x for x in a["cites"] if x["target"] == "decision"][0]
    _need(c["resolved"] == -1, f"同标题歧义不该悄悄命中：{c}")


ast_test("无名类型 note 默认标题与多实例不撞名", _t_unnamed_note)

# ================================================================ 汇总

if fails:
    for f in fails:
        print("FAIL " + f)
    print(f"\n{len(fails)} 例失败，{passed} 例通过")
    sys.exit(1)
print(f"全部通过（{passed} 例）")
