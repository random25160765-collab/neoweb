#!/usr/bin/env python3
"""neoweb v3 的破点：parse → AST（chunk 树 + 代码树 + 书）→ check → tangle。

对着 docs/granmmerv3.nw 实现。这是验证语法的原型，不是 C++ 实现。
它的两个岗位：第一次铺 tangle/（那时二进制还不存在），以及 crosscheck 的对照物。

用法：
    python3 bootstrap.py check  源.nw
    python3 bootstrap.py tangle -o 输出目录 源.nw
    python3 bootstrap.py parse  [--ast] 源.nw
    python3 bootstrap.py ast    源.nw          # 等价于 parse --ast
"""

import json
import re
import sys
from dataclasses import dataclass, field

# ---------------------------------------------------------------- 类型 → 后缀

TYPE_SUFFIX = {
    # C/C++ 与近亲
    "c": ".c", "h": ".h", "cc": ".cc", "cpp": ".cpp", "cxx": ".cxx",
    "hpp": ".hpp", "hxx": ".hxx", "cu": ".cu", "cuh": ".cuh", "ptx": ".ptx",
    "m": ".m", "mm": ".mm", "s": ".s", "asm": ".asm",
    # 别的语言
    "rs": ".rs", "go": ".go", "java": ".java", "kt": ".kt", "kts": ".kts",
    "cs": ".cs", "swift": ".swift", "rb": ".rb", "py": ".py", "pyi": ".pyi",
    "php": ".php", "pl": ".pl", "lua": ".lua", "dart": ".dart",
    "zig": ".zig", "nim": ".nim", "jl": ".jl",
    "ex": ".ex", "exs": ".exs", "erl": ".erl", "hs": ".hs",
    "ml": ".ml", "mli": ".mli", "scala": ".scala",
    "clj": ".clj", "cljs": ".cljs",
    # 前端
    "js": ".js", "mjs": ".mjs", "cjs": ".cjs", "jsx": ".jsx",
    "ts": ".ts", "tsx": ".tsx", "vue": ".vue", "svelte": ".svelte",
    "html": ".html", "htm": ".htm", "css": ".css",
    "scss": ".scss", "sass": ".sass", "less": ".less",
    # 数据与配置
    "json": ".json", "jsonl": ".jsonl", "yaml": ".yaml", "yml": ".yml",
    "toml": ".toml", "ini": ".ini", "cfg": ".cfg", "conf": ".conf",
    "env": ".env", "properties": ".properties", "xml": ".xml",
    "csv": ".csv", "tsv": ".tsv", "sql": ".sql", "proto": ".proto",
    "graphql": ".graphql", "gql": ".gql",
    # 文档与图形
    "md": ".md", "markdown": ".markdown", "rst": ".rst", "tex": ".tex",
    "txt": ".txt", "org": ".org", "adoc": ".adoc", "nw": ".nw",
    "svg": ".svg", "dot": ".dot", "mmd": ".mmd",
    # 脚本与构建
    "sh": ".sh", "fish": ".fish", "bat": ".bat", "ps1": ".ps1",
    "cmake": ".cmake", "mk": ".mk", "gradle": ".gradle",
    "tf": ".tf", "hcl": ".hcl",
    # 没有后缀：靠文件名本身认
    "makefile": "", "license": "", "gitignore": "",
    "dockerfile": "", "containerfile": "",
}

# ---------------------------------------------------------------- AST 节点


@dataclass
class Inst:
    """一次 chunk 实例化。"""
    name: str        # 写在 << >> 里的名字（可能是短名，靠 ns 解析）
    ns: tuple        # 实例所在行的命名空间（段元组）
    no: int          # 源行号
    fname: str = ""  # 它写在哪一篇里（ast 的出处，不是合并后的主篇）


@dataclass
class Line:
    """chunk 体里的一行。"""
    kind: str        # code | lit | inst
    text: str        # code/lit 的文本；inst 时空
    no: int
    names: list = field(default_factory=list)   # inst：一行可有多实例
    ns: tuple = ()                              # inst：解析所在 ns
    indent: str = ""                            # inst：行缩进


@dataclass
class Chunk:
    name: str       # 全名（ns 段 + 短名，:: 连接）
    lines: list
    no: int
    source: str = ""
    end_no: int = 0
    mounted: int = 0     # 被实例化次数（check 用）
    todo: bool = False   # 体首行 @todo：还没写完，展开成空


@dataclass
class Mount:
    kind: str       # dir | file
    name: str
    type: str       # file 的类型；dir 为 None
    no: int


@dataclass
class DirNode:
    name: str
    mounts: list = field(default_factory=list)   # Mount，保持文档顺序
    declared: bool = False   # 有过 dir X @：只能一次
    touched: bool = False    # 有过 @ 或 +=：决定是否落盘
    mounted: int = 0
    no: int = 0


@dataclass
class FileNode:
    name: str
    type: str
    body: list = field(default_factory=list)     # Inst，保持文档顺序
    declared: bool = False
    touched: bool = False
    mounted: int = 0
    no: int = 0


@dataclass
class Kid:
    """清单里的一项：一个子部，或一篇散篇。"""
    is_part: bool
    key: str
    no: int = 0
    fname: str = ""


@dataclass
class PartDef:
    name: str
    title: str = ""
    declared: bool = False
    touched: bool = False
    kids: list = field(default_factory=list)
    no: int = 0
    end_no: int = 0


@dataclass
class BookDef:
    name: str = ""
    title: str = ""
    declared: bool = False
    touched: bool = False
    kids: list = field(default_factory=list)
    no: int = 0
    end_no: int = 0


@dataclass
class Note:
    name: str = ""        # 全名；匿名 Callout 为空
    title: str = ""
    type: str = "note"
    id: str = ""          # Callout ^id（不带 ^）
    fold: str = ""        # + 或 -
    syntax: str = "native"  # native | callout
    source: str = ""
    no: int = 0
    end_no: int = 0
    body_begin: int = 0
    body_end: int = 0
    idx: int = -1         # 在 Document.notes 里的下标（内部用）
    fields: dict = field(default_factory=dict)


@dataclass
class Cite:
    token: str
    target: str
    alias: str
    target_kind: str
    kind: str
    ns: tuple
    no: int
    col: int              # 1 基字节列（与 C++ 一致）
    fname: str = ""
    from_note: int = -1


@dataclass
class Relation:
    src: str
    dst: str
    src_ns: tuple
    dst_ns: tuple
    src_note: bool
    dst_note: bool
    rel: str = "->"
    fname: str = ""
    no: int = 0


@dataclass
class ViewDef:
    name: str
    rules: list
    fname: str = ""
    no: int = 0
    end_no: int = 0


@dataclass
class Assertion:
    src: str
    dst: str
    src_ns: tuple
    dst_ns: tuple
    count: int = -1
    op: str = "uses"
    fname: str = ""
    no: int = 0


class NWError(Exception):
    def __init__(self, no, msg):
        super().__init__(msg)
        self.no = no
        self.msg = msg


# ---------------------------------------------------------------- 正则

RE_DIR_DEF    = re.compile(r"^dir\s+([\w.-]+)\s*@\s*$")
RE_DIR_ADD    = re.compile(r"^dir\s+([\w.-]+)\s*\+=\s*@\s*$")
RE_DIR_MOUNT  = re.compile(r"^dir\s+([\w.-]+)\s*;\s*$")
RE_FILE_DEF   = re.compile(r"^file(?:<([\w-]+)>)?\s+([\w.-]+)\s*@\s*$")
RE_FILE_ADD   = re.compile(r"^file(?:<([\w-]+)>)?\s+([\w.-]+)\s*\+=\s*@\s*$")
RE_FILE_MOUNT = re.compile(r"^file(?:<([\w-]+)>)?\s+([\w.-]+)\s*;\s*$")
RE_BOOK_DEF   = re.compile(r"^book\s+([\w.-]+)\s*@\s*$")
RE_BOOK_ADD   = re.compile(r"^book\s+([\w.-]+)\s*\+=\s*@\s*$")
RE_PART_DEF   = re.compile(r"^part\s+([\w.-]+)\s*@\s*$")
RE_PART_ADD   = re.compile(r"^part\s+([\w.-]+)\s*\+=\s*@\s*$")

# 糖：+= 只接一个目标，父恒为左侧对象。file 例外：右边可以是一行实例（`<< a >> | << b >>`）。
RE_DIR_SUGAR  = re.compile(r"^dir\s+([\w.-]+)\s*\+=\s*(dir\s+[\w.-]+|file(?:<[\w-]+>)?\s+[\w.-]+)\s*;\s*$")
RE_FILE_SUGAR = re.compile(r"^file(?:<([\w-]+)>)?\s+([\w.-]+)\s*\+=\s*(<<[^<>]*>>(?:\s*\|\s*<<[^<>]*>>)*)\s*;\s*$")
RE_BOOK_SUGAR = re.compile(r"^book\s+([\w.-]+)\s*\+=\s*(part|essay)\s+(.+?)\s*;\s*$")
RE_PART_SUGAR = re.compile(r"^part\s+([\w.-]+)\s*\+=\s*(part|essay)\s+(.+?)\s*;\s*$")

# 清单体里的一行：part / essay / name
RE_KID        = re.compile(r"^(part|essay|name)\s+(.+?)\s*;\s*$")

RE_CHUNK_DEF  = re.compile(r"^<<\s*(.+?)\s*>>=\s*@\s*$")
RE_CLOSE      = re.compile(r"^~@\s*$")
RE_NS_DECL    = re.compile(r"^!!\s*((?:[\w.-]+::)+)\s*$")
RE_NS_POP     = re.compile(r"^((?:~::)+)\s*$")
# 行首使用处引入：ident:: 重复若干次，后面可以跟别的东西
RE_NS_USE     = re.compile(r"^((?:[\w.-]+::)+)(.*)$")
# 整行全是实例（可 | 连接）
RE_INSTS      = re.compile(r"^(<<[^>]*>>)(?:\s*\|\s*<<[^>]*>>)*\s*$")
RE_ONE_INST   = re.compile(r"<<\s*([^<>]+?)\s*>>")
RE_FENCE      = re.compile(r"^(`{3,})")

# 知识与关系语句（ASCII 字符集与 C++ isalnum 的 C locale 保持一致）
RE_IDENT_KEY  = re.compile(r"^[A-Za-z_][A-Za-z0-9_-]*$")
RE_VOCAB_OPEN = re.compile(r"^vocabulary[ \t]+(\S.*)@\s*$")
RE_VIEW_OPEN  = re.compile(r"^view[ \t]+(\S.*)@\s*$")


def callout_head_py(raw):
    k = 0
    while k < len(raw) and raw[k] == " ": k += 1
    if k > 3 or k >= len(raw) or raw[k] != ">": return None
    j = k + 1
    while j < len(raw) and raw[j] == " ": j += 1
    if j + 1 >= len(raw) or raw[j] != "[" or raw[j + 1] != "!": return None
    j += 2
    a = j
    while j < len(raw) and (raw[j].isascii() and raw[j].isalnum() or raw[j] in "_-"):
        j += 1
    if j == a or j >= len(raw) or raw[j] != "]": return None
    typ = raw[a:j]
    j += 1
    fold = ""
    if j < len(raw) and raw[j] in "+-":
        fold = raw[j]
        j += 1
    return typ, fold, raw[j:].strip()


def note_head_py(t):
    end = t.find("]]", 2)
    if not t.startswith("[[") or end == -1 or not t.endswith("@"):
        return None
    tail = t[end + 2:-1].strip()
    if not tail:
        return ("note", t[2:end].strip())
    if tail.startswith("<") and tail.endswith(">") and RE_IDENT_KEY.fullmatch(tail[1:-1].strip()):
        return (tail[1:-1].strip(), t[2:end].strip())


def id_char_py(c):
    o = ord(c)
    return ("A" <= c <= "Z") or ("a" <= c <= "z") or ("0" <= c <= "9") or c in "-_" or o >= 0x80


def block_id_py(t):
    if len(t) < 2 or not t.startswith("^"): return None
    return t[1:] if all(id_char_py(c) for c in t[1:]) else None


def quote_line_py(raw):
    n = len(raw) - len(raw.lstrip(" "))
    return n <= 3 and n < len(raw) and raw[n] == ">"


def quote_body_py(raw):
    n = 0
    while n < len(raw) and raw[n] == " ": n += 1
    if n >= len(raw) or raw[n] != ">": return raw
    n += 1
    if n < len(raw) and raw[n] == " ": n += 1
    return raw[n:]


def bracket_end_py(s):
    if s.startswith("[["): is_note, close = True, "]]"
    elif s.startswith("<<"): is_note, close = False, ">>"
    else: return None
    e = s.find(close, 2)
    if e == -1: return None
    name = s[2:e].strip()
    rest = s[e + 2:].strip()
    if not name or "[" in name or "<" in name: return None
    return name, is_note, rest


def full_in_ns(name, ns):
    return ns_join(ns, name) if "::" not in name else name


def ns_join(segs, short=""):
    parts = list(segs) + ([short] if short else [])
    return "::".join(parts)


def strip_comment(ln, no):
    """块外注释：成对 %% 之间删掉；反引号里是字面。"""
    out = []
    i = 0
    while i < len(ln):
        if ln[i] == "`":
            e = ln.find("`", i + 1)
            if e == -1:
                out.append(ln[i])
                i += 1
                continue
            out.append(ln[i:e + 1])
            i = e + 1
            continue
        if ln[i:i + 2] == "%%":
            e = ln.find("%%", i + 2)
            if e == -1:
                raise NWError(no, "注释没有闭合：%%")
            i = e + 2
            continue
        out.append(ln[i])
        i += 1
    return "".join(out)


def leading_ws(s):
    n = 0
    for ch in s:
        if ch in " \t":
            n += 1
        else:
            break
    return n


# ---------------------------------------------------------------- 解析器


class Parser:
    def __init__(self, src, fname):
        self.fname = fname
        self.raw = src.split("\n")
        self.chunks = {}          # 全名 → Chunk
        self.dirs = {}            # name → DirNode
        self.files = {}           # (name, type) → FileNode
        self.parts = {}           # name → PartDef
        self.book = BookDef()
        self.ns_decls = set()     # 声明过的 ns 全名
        self.errors = []
        self.warnings = []
        self.prose = []           # (行号, 文本)，给 weave 留的
        self.block = []           # (kind, node, opening line)，同一对象可多次追加
        self.ns = []              # 当前命名空间段栈
        self.fence = ""           # 非空 = 围栏内
        self.cur_lines = None     # 正在收的 chunk 体
        self.skip_to = 0          # 已整段消费到第几行（1 基，供 Callout/vocab/view 跳过）
        self.notes = []
        self.note_index = {}
        self.cites = []
        self.relations = []
        self.vocab = {}           # key → (label, no, fname)
        self.field_types, self.review = {}, set()
        self.relation_types = {}  # key → (label, no, fname)
        self.views = []
        self.asserts = []
        self.scope_spans = []

    def err(self, no, msg):
        self.errors.append(f"{self.fname}:{no}: {msg}")

    def warn(self, no, msg):
        self.warnings.append(f"{self.fname}:{no}: {msg}")

    # ------------------------------------------------ 解析一行

    def feed(self, no, raw):
        # 围栏内：原样。块外结构层与 chunk 体统一处理。
        if self.fence:
            # 关栏那一行本身不落盘：它只是给解析器看的，不是内容。
            if raw.strip().startswith(self.fence):
                self.fence = ""
                return
            if self._in_chunk():
                self.cur_lines.append(Line("lit", raw, no))
            # else: 结构层围栏里的行忽略（weave 用）
            return
        m = RE_FENCE.match(raw.strip())
        if m and not self._in_file():
            # file 体内不允许围栏
            self.fence = m.group(1)
            return

        if self._in_chunk():
            self._chunk_line(no, raw)
        elif self._in_note():
            self._note_line(no, raw)
        elif self._in_file():
            self._file_line(no, raw)
        elif self._in_list():
            self._list_line(no, raw)
        else:
            self._struct_line(no, raw)

    def _in_chunk(self):
        return bool(self.block) and self.block[-1][0] == "chunk"

    def _in_note(self):
        return bool(self.block) and self.block[-1][0] == "note"

    def _in_file(self):
        return bool(self.block) and self.block[-1][0] == "file"

    def _in_dir(self):
        return bool(self.block) and self.block[-1][0] == "dir"

    def _in_list(self):
        return bool(self.block) and self.block[-1][0] in ("book", "part")

    def _strip(self, no, raw):
        try:
            return strip_comment(raw, no).strip()
        except NWError as e:
            self.err(no, e.msg)
            return raw.strip()

    # ------------------------------------------------ 结构层（文档态 / dir 体）

    def _struct_line(self, no, raw):
        t = self._strip(no, raw)
        if not t:
            return

        if RE_CLOSE.match(t):
            self._close_block(no)
            return
        m = RE_NS_POP.match(t)
        if m:
            self.scope_spans.append((no, no))
            n = m.group(1).count("~::")
            if n > len(self.ns):
                self.err(no, "~:: 没有对应的开层")
            else:
                del self.ns[len(self.ns) - n:]
            return
        m = RE_NS_DECL.match(t)
        if m:
            self.scope_spans.append((no, no))
            if self._in_file():
                self.err(no, "file 体内不能声明命名空间（!! 只在块外）")
                return
            for seg in m.group(1).split("::"):
                if not seg:
                    continue
                self.ns.append(seg)
                self.ns_decls.add(ns_join(self.ns))
            return
        m = RE_NS_USE.match(t)
        if m and m.group(1) and not self._in_file():
            # 结构层出现使用处引入：要么是散文碰巧以 xxx:: 开头，要么是错写
            self.err(no, f"命名空间引入 {m.group(1)!r} 只能写在 file 体或 chunk 体内")
            return

        # ---- 定义与追加（带体）----
        m = RE_DIR_DEF.match(t) or RE_DIR_ADD.match(t)
        if m:
            if self._in_file():
                self.err(no, "file 体内不能定义 dir")
                return
            self._open_dir(no, m.group(1), "+=" in t)
            return
        m = RE_FILE_DEF.match(t) or RE_FILE_ADD.match(t)
        if m:
            if self._in_file():
                self.err(no, "file 体内不能定义 file")
                return
            typ, name = m.group(1), m.group(2)
            if typ and typ not in TYPE_SUFFIX:
                self.err(no, f"未知文件类型 <{typ}>")
                return
            self._open_file(no, name, typ, "+=" in t)
            return
        m = RE_BOOK_DEF.match(t) or RE_BOOK_ADD.match(t)
        if m:
            self._open_book(no, m.group(1), "+=" in t)
            return
        m = RE_PART_DEF.match(t) or RE_PART_ADD.match(t)
        if m:
            self._open_part(no, m.group(1), "+=" in t)
            return

        # ---- 追加的糖：一行一个目标 ----
        m = RE_DIR_SUGAR.match(t)
        if m:
            self._append_dir(no, m.group(1), m.group(2))
            return
        m = RE_FILE_SUGAR.match(t)
        if m:
            typ, name, stmt = m.group(1), m.group(2), m.group(3)
            if typ and typ not in TYPE_SUFFIX:
                self.err(no, f"未知文件类型 <{typ}>")
                return
            self._append_file(no, name, typ, stmt)
            return
        m = RE_BOOK_SUGAR.match(t)
        if m:
            self._append_book(no, m.group(1), m.group(2), m.group(3))
            return
        m = RE_PART_SUGAR.match(t)
        if m:
            self._append_part(no, m.group(1), m.group(2), m.group(3))
            return

        # ---- 挂载 ----
        m = RE_DIR_MOUNT.match(t)
        if m:
            self._mount(no, "dir", m.group(1), None)
            return
        m = RE_FILE_MOUNT.match(t)
        if m:
            self._mount(no, "file", m.group(2), m.group(1))
            return

        # ---- chunk 定义 ----
        m = RE_CHUNK_DEF.match(t)
        if m:
            self._open_chunk_def(no, m.group(1))
            return

        # ---- 知识块 / Callout / 词汇 / 视图 / 关系 / 断言（文档层）----
        if not self.block:
            if self._try_callout(no, raw):
                return
            nt = note_head_py(t)
            if nt:
                self._open_note(no, nt[1], nt[0], "native")
                return
            m = RE_VOCAB_OPEN.match(t)
            if m and t.endswith("@"):
                vname = m.group(1).strip()
                if not vname or vname.endswith("="):
                    self.err(no, "vocabulary 写法不对")
                    return
                j = self._index + 1
                while j < len(self.raw) and strip_comment(self.raw[j], j + 1).strip() != "~@":
                    j += 1
                if j >= len(self.raw):
                    self.err(no, "vocabulary 没有闭合（缺 ~@）")
                    return
                bad = False
                for k in range(self._index + 1, j):
                    s = strip_comment(self.raw[k], k + 1).strip()
                    if not s:
                        continue
                    if not s.endswith(";"):
                        self.err(k + 1, f"词汇项以分号结尾：{s}")
                        bad = True
                        continue
                    body = s[:-1].strip()
                    parts = body.split(None, 1)
                    key = parts[0] if parts else ""
                    label = parts[1].strip() if len(parts) > 1 else ""
                    if not RE_IDENT_KEY.match(key):
                        self.err(k + 1, f"知识类型标识符写法不对：{key}")
                    elif key in self.vocab:
                        prev = self.vocab[key]
                        self.err(k + 1, f"知识类型重复声明：{key}（先见于 {prev[2]}:{prev[1]}）")
                    else:
                        self.vocab[key] = (label or key, k + 1, self.fname)
                self.scope_spans.append((no, j + 1))
                self.skip_to = j + 1
                return
            m = RE_VIEW_OPEN.match(t)
            if m and t.endswith("@"):
                vname = m.group(1).strip()
                j = self._index + 1
                while j < len(self.raw) and strip_comment(self.raw[j], j + 1).strip() != "~@":
                    j += 1
                if j >= len(self.raw):
                    self.err(no, "view 没有闭合（缺 ~@）")
                    return
                rules = []
                seen = set()
                for k in range(self._index + 1, j):
                    s = strip_comment(self.raw[k], k + 1).strip()
                    if not s:
                        continue
                    if not s.endswith(";"):
                        self.err(k + 1, f"视图项以分号结尾：{s}")
                        continue
                    parts = s[:-1].strip().split()
                    if len(parts) != 2 or not RE_IDENT_KEY.match(parts[0]) or parts[1] not in ("show", "fold", "summary", "index"):
                        self.err(k + 1, f"视图项应为 <类型> show、fold、summary 或 index：{s}")
                        continue
                    rule = (parts[0], parts[1] == "index")
                    if rule in seen:
                        self.err(k + 1, f"视图里重复出现：{parts[0]}")
                        continue
                    seen.add(rule)
                    rules.append((parts[0], parts[1]))
                self.views.append(ViewDef(vname, rules, self.fname, no, j + 1))
                self.scope_spans.append((no, j + 1))
                self.skip_to = j + 1
                return
            if t.startswith("relation ") and t.endswith(";"):
                body = t[len("relation"):].strip()[:-1].strip()
                parts = body.split(None, 1)
                key = parts[0] if parts else ""
                label = parts[1].strip() if len(parts) > 1 else ""
                if not RE_IDENT_KEY.match(key):
                    self.err(no, f"关系标识符写法不对：{key}")
                elif key in self.relation_types:
                    prev = self.relation_types[key]
                    self.err(no, f"关系重复声明：{key}（先见于 {prev[2]}:{prev[1]}）")
                else:
                    self.relation_types[key] = (label or key, no, self.fname)
                self.scope_spans.append((no, no))
                return
            if t.startswith("review ") and t.endswith(";"):
                key = t[7:-1].strip()
                if key != "->" and not RE_IDENT_KEY.fullmatch(key):
                    self.err(no, "review 需要一个关系名")
                self.review.add(key)
                self.scope_spans.append((no, no))
                return
            if t.startswith("field ") and t.endswith(";"):
                body = t[len("field"):].strip()[:-1].strip()
                parts = body.split(None, 1)
                key = parts[0] if parts else ""
                label = parts[1].strip() if len(parts) > 1 else ""
                if not RE_IDENT_KEY.match(key):
                    self.err(no, f"字段标识符写法不对：{key}")
                elif key in self.field_types:
                    prev = self.field_types[key]
                    self.err(no, f"字段重复声明：{key}（先见于 {prev[2]}:{prev[1]}）")
                else:
                    self.field_types[key] = (label or key, no, self.fname)
                self.scope_spans.append((no, no))
                return
            if t.startswith("assert ") and t.endswith(";"):
                self._parse_assert(no, t)
                return
            if (t.startswith("[[") or t.startswith("<<")) and t.endswith(";"):
                self._parse_relation(no, t)
                return

        # 其余是散文
        if not self.block:
            self._scan_cites(no, raw, -1)
        self.prose.append((no, raw))

    # ------------------------------------------------ 知识块与关系

    def _open_chunk_def(self, no, name):
        if self._in_file():
            self.err(no, "file 体内不能定义 chunk（file 体只能实例化）")
            return
        full = self._chunk_fullname(name, no)
        if full is None:
            return
        if full in self.chunks:
            self.err(no, f"chunk {full} 重复实现")
            return
        ch = Chunk(full, [], no)
        ch.source = self.fname
        self.chunks[full] = ch
        self.block.append(("chunk", ch, no))
        self.cur_lines = ch.lines

    def _open_note(self, no, name, typ, syntax):
        full = full_in_ns(name, self.ns) if name else ""
        if full and full in self.note_index:
            prev = self.notes[self.note_index[full]]
            self.err(no, f"note 重名：{full}（先定义于 {prev.source}:{prev.no}）")
            return
        short = typ if not name else (name.rsplit("::", 1)[1] if "::" in name else name)
        n = Note(name=full, title=short, type=typ, syntax=syntax, source=self.fname,
                 no=no, body_begin=no + 1, idx=len(self.notes))
        self.notes.append(n)
        if full:
            self.note_index[full] = n.idx
        self.block.append(("note", n, no))

    def _note_line(self, no, raw):
        t = raw.strip()
        if t.startswith("~@") and "->" in t:
            tail = t[t.find("->") + 2:].strip()
            ok = tail.startswith("<<")
            cname, after = "", ""
            if ok:
                e = tail.find(">>", 2)
                if e == -1:
                    ok = False
                else:
                    after = tail[e + 2:].strip()
                    if after.startswith("="):
                        after = after[1:].strip()
                    cname = tail[2:e].strip()
                    if after != "@" or not cname:
                        ok = False
            if not ok:
                self.err(no, "连写应为 ~@ -> << 名字 >>= @")
                return
            n = self.block[-1][1]
            self._close_block(no)
            self.relations.append(Relation(n.name, cname, (), tuple(self.ns), True, False,
                                          "->", self.fname, no))
            self._open_chunk_def(no, cname)
            return
        if t == "~@":
            self._close_block(no)
            return
        if note_head_py(t) or RE_CHUNK_DEF.match(t):
            self.err(no, "note 体内不能再定义块（请用 ~@ 收尾后再写）")
            return
        self._scan_cites(no, raw, self.block[-1][1].idx)

    def _try_callout(self, no, raw):
        h = callout_head_py(raw)
        if not h:
            return False
        typ, fold, title = h
        k = self._index + 1
        while k < len(self.raw) and quote_line_py(self.raw[k]):
            k += 1
        bid = ""
        end_no = k
        if k < len(self.raw):
            b = block_id_py(self.raw[k].strip())
            if b is not None:
                bid = b
                end_no = k + 1
        n = Note(name="", title=title or typ, type=typ, id=bid, fold=fold, syntax="callout",
                 source=self.fname, no=no, end_no=end_no, body_begin=no + 1, body_end=k,
                 idx=len(self.notes))
        self.notes.append(n)
        fence = ""
        for m in range(self._index + 1, k):
            line = quote_body_py(self.raw[m]).strip()
            if fence:
                if line.startswith(fence):
                    fence = ""
            elif (opening := RE_FENCE.match(line)):
                fence = opening.group(1)
            else:
                self._scan_cites(m + 1, self.raw[m], n.idx)
        self.skip_to = end_no
        return True

    def _scan_cites(self, no, raw, from_note):
        p, n = 0, len(raw)
        while p < n:
            if raw[p] == "`":
                run = 1
                while p + run < n and raw[p + run] == "`":
                    run += 1
                q = p + run
                while q < n:
                    if raw[q] == "`":
                        r2 = 1
                        while q + r2 < n and raw[q + r2] == "`":
                            r2 += 1
                        q += r2
                        if r2 == run:
                            break
                    else:
                        q += 1
                p = q
                continue
            if raw[p:p + 2] == "%%":
                e = raw.find("%%", p + 2)
                p = n if e == -1 else e + 2
                continue
            soft = raw[p] == "*" and p + 2 < n and raw[p + 1:p + 3] in ("[[", "<<")
            b0 = p + 1 if soft else p
            if b0 + 1 < n and raw[b0:b0 + 2] in ("[[", "<<"):
                is_note = raw[b0] == "["
                close = "]]" if is_note else ">>"
                e = raw.find(close, b0 + 2)
                if e != -1:
                    inner = raw[b0 + 2:e]
                    tname = inner.strip()
                    bad = (not tname or any(ch in tname for ch in "[]<>"))
                    if not bad:
                        if "|" in inner:
                            t0, a0 = inner.split("|", 1)
                            target, alias = t0.strip(), a0.strip()
                        else:
                            target, alias = tname, ""
                        if target:
                            col = len(raw[:p].encode("utf-8")) + 1
                            kind = "block" if (is_note and "#^" in target) else ("soft" if soft else "hard")
                            self.cites.append(Cite(
                                raw[p:e + 2], target, alias,
                                "note" if is_note else "chunk", kind, tuple(self.ns),
                                no, col, self.fname, from_note))
                            p = e + 2
                            continue
            p += 1

    def _parse_relation(self, no, t):
        s = t[:-1].strip()
        left = bracket_end_py(s)
        if not left:
            self.err(no, f"关系左端点写法不对：{t}")
            return
        src, src_note, r = left
        if r.startswith("->"):
            rel = "->"
            r = r[2:].strip()
        else:
            parts = r.split(None, 1)
            if len(parts) < 2:
                self.err(no, f"关系缺少关系名或目标：{t}")
                return
            rel, r = parts[0], parts[1].strip()
        right = bracket_end_py(r)
        if not right or right[2] != "":
            self.err(no, f"关系右端点写法不对：{t}")
            return
        dst, dst_note, _ = right
        self.relations.append(Relation(src, dst, tuple(self.ns), tuple(self.ns),
                                       src_note, dst_note, rel, self.fname, no))
        self.scope_spans.append((no, no))

    def _parse_assert(self, no, t):
        s = t[6:-1].strip()
        if not s.startswith("<<"):
            self.err(no, f"assert 写法：assert <<A>> uses <<B>> [exactly N];")
            return
        e1 = s.find(">>", 2)
        if e1 == -1:
            self.err(no, f"assert 写法不对：{t}")
            return
        src = s[2:e1].strip()
        r = s[e1 + 2:].strip()
        op, _, r = r.replace("\t", " ").partition(" ")
        if op not in ("uses", "independent"):
            self.err(no, f"assert 支持 uses 和 independent：{t}")
            return
        r = r.strip()
        if not r.startswith("<<"):
            self.err(no, f"assert 右端要写 <<B>>：{t}")
            return
        e2 = r.find(">>", 2)
        if e2 == -1:
            self.err(no, f"assert 写法不对：{t}")
            return
        dst = r[2:e2].strip()
        rem = r[e2 + 2:].strip()
        count = -1
        if rem:
            if not (rem.startswith("exactly") and len(rem) > 7 and rem[7] in " \t"):
                self.err(no, f"assert 只认 exactly N 计数：{t}")
                return
            num = rem[7:].strip()
            if not num or not all("0" <= c <= "9" for c in num):
                self.err(no, f"exactly 后要给非负整数：{t}")
                return
            count = min(int(num), 100000000)
        if not src or not dst:
            self.err(no, f"assert 端点为空：{t}")
            return
        if op == "independent" and count >= 0:
            self.err(no, "independent 不接受 exactly")
            return
        self.asserts.append(Assertion(src, dst, tuple(self.ns), tuple(self.ns),
                                      count, op, self.fname, no))
        self.scope_spans.append((no, no))

    # ------------------------------------------------ 开块

    def _dir_node(self, name, no):
        d = self.dirs.get(name)
        if d is None:
            d = DirNode(name=name, no=no)
            self.dirs[name] = d
        return d

    def _file_node(self, name, typ, no):
        key = (name, typ)
        f = self.files.get(key)
        if f is None:
            f = FileNode(name, typ, no=no)
            self.files[key] = f
        return f

    def _part_node(self, name, no):
        p = self.parts.get(name)
        if p is None:
            p = PartDef(name=name, no=no)
            self.parts[name] = p
        return p

    def _open_dir(self, no, name, append):
        d = self._dir_node(name, no)
        if not append:
            if d.declared:
                self.err(no, f"dir {name} 重复定义")
                return
            d.declared = True
        d.touched = True
        self.block.append(("dir", d, no))

    def _open_file(self, no, name, typ, append):
        f = self._file_node(name, typ, no)
        if not append:
            if f.declared:
                self.err(no, f"file {name}<{typ or ''}> 重复定义")
                return
            f.declared = True
        f.touched = True
        self.block.append(("file", f, no))

    def _open_book(self, no, name, append):
        b = self.book
        if b.name and b.name != name:
            self.err(no, f"一本书只能有一个 book 定义：{b.name} 与 {name}")
            return
        if not append:
            if b.declared:
                self.err(no, f"book 重复定义：{name}")
                return
            b.declared = True
        if not b.name:
            b.name = name
            b.no = no
        b.touched = True
        self.block.append(("book", b, no))

    def _open_part(self, no, name, append):
        p = self._part_node(name, no)
        if not append:
            if p.declared:
                self.err(no, f"part {name} 重复定义")
                return
            p.declared = True
        p.touched = True
        self.block.append(("part", p, no))

    # ------------------------------------------------ 追加的糖

    def _append_dir(self, no, parent, stmt):
        self.scope_spans.append((no, no))
        d = self._dir_node(parent, no)
        d.touched = True
        m = re.match(r"^dir\s+([\w.-]+)$", stmt)
        if m:
            d.mounts.append(Mount("dir", m.group(1), None, no))
            return
        m = re.match(r"^file(?:<([\w-]+)>)?\s+([\w.-]+)$", stmt)
        if m:
            typ, name = m.group(1), m.group(2)
            if typ and typ not in TYPE_SUFFIX:
                self.err(no, f"未知文件类型 <{typ}>")
                return
            d.mounts.append(Mount("file", name, typ, no))
            return
        self.err(no, f"dir 只能追加 dir 或 file：{stmt}")

    def _append_file(self, no, name, typ, stmt):
        self.scope_spans.append((no, no))
        f = self._file_node(name, typ, no)
        f.touched = True
        names = RE_ONE_INST.findall(stmt)
        if not RE_INSTS.match(stmt) or not names:
            self.err(no, f"file 的 += 要接 chunk 实例：{stmt}")
            return
        for nm in names:
            f.body.append(Inst(nm, tuple(self.ns), no, self.fname))

    def _append_book(self, no, name, kw, key):
        self.scope_spans.append((no, no))
        if self.book.name != name:
            self.err(no, f"+= 到不存在的 book：{name}")
            return
        self._append_kid(self.book.kids, no, kw, key)

    def _append_part(self, no, name, kw, key):
        self.scope_spans.append((no, no))
        p = self._part_node(name, no)
        p.touched = True
        self._append_kid(p.kids, no, kw, key)

    def _append_kid(self, kids, no, kw, key):
        key = key.strip()
        if kw not in ("part", "essay") or not key:
            self.err(no, f"只能追加 part 或 essay：{kw} {key}")
            return
        kids.append(Kid(kw == "part", key, no, self.fname))

    # ------------------------------------------------ 清单体

    def _list_line(self, no, raw):
        t = self._strip(no, raw)
        if not t:
            return
        if RE_CLOSE.match(t):
            self._close_block(no)
            return
        kind, node, _ = self.block[-1]
        m = RE_KID.match(t)
        if not m:
            self.err(no, f"清单里只能写 part / essay / name：{t}")
            return
        kw, val = m.group(1), m.group(2).strip()
        if kw == "name":
            node.title = val
            return
        node.kids.append(Kid(kw == "part", val, no, self.fname))

    # ------------------------------------------------ 挂载

    def _mount(self, no, kind, name, typ):
        # 挂载必须发生在某个 dir 体内（top 或下层）
        if not self._in_dir():
            self.err(no, f"{'dir' if kind == 'dir' else 'file'} {name} 的挂载必须写在某个 dir 体内")
            return
        if kind == "file":
            if typ and typ not in TYPE_SUFFIX:
                self.err(no, f"未知文件类型 <{typ}>")
                return
        self.block[-1][1].mounts.append(Mount(kind, name, typ, no))

    def _close_block(self, no):
        if not self.block:
            self.err(no, "~@ 没有对应的开层")
            return
        kind, node, start = self.block.pop()
        self.scope_spans.append((start, no))
        if kind == "chunk":
            node.end_no = no
            self._dedent(node)
            self.cur_lines = None
            return
        if kind == "note":
            node.end_no = no
            node.body_begin = node.no + 1
            node.body_end = no - 1
            return
        if kind in ("book", "part"):
            node.end_no = no

    def _chunk_fullname(self, name, no):
        segs = name.split("::")
        for s in segs:
            if not s.strip():
                self.err(no, f"chunk 名 {name!r} 有空段")
                return None
            if any(c in s for c in "<>:"):
                self.err(no, f"chunk 名 {name!r} 含非法字符（<>:）")
                return None
        return ns_join(self.ns, name) if "::" not in name else name

    # ------------------------------------------------ file 体

    @staticmethod
    def _ns_intro(t):
        """判断一行是不是"使用处命名空间引入"。
        必须满足：ns 前缀之后是空、实例串、或实例串+行尾 ~:: 串。
        否则视为普通内容（chunk 体里的 std::cout 这类代码不能被误吞）。"""
        m = RE_NS_USE.match(t)
        if not m or not m.group(1):
            return None
        rest = m.group(2).strip()
        tail = re.search(r"((?:~::)+)\s*$", rest) if rest else None
        core = rest[:tail.start()].strip() if tail else rest
        if core == "" or RE_INSTS.match(core):
            return m.group(1), rest
        return None

    def _file_line(self, no, raw):
        t = self._strip(no, raw)
        if RE_CLOSE.match(t):
            self._close_block(no)
            return
        pushed = 0
        popped = 0
        intro = self._ns_intro(t)
        if intro:
            for seg in intro[0].split("::"):
                if seg:
                    self.ns.append(seg)
                    pushed += 1
            t = intro[1].strip()
        elif RE_NS_POP.match(t):
            popped = t.count("~::")
            t = ""
        if t:
            # 行尾 ~:: 串（紧凑写法：x:: <<a>> ~::）
            tail = re.search(r"((?:~::)+)\s*$", t)
            if tail:
                popped += tail.group(1).count("~::")
                t = t[:tail.start()].strip()
        if t:
            if not RE_INSTS.match(t):
                self.err(no, f"file 体内只能是 chunk 实例，出现：{t!r}")
            else:
                node = self.block[-1][1]
                for nm in RE_ONE_INST.findall(t):
                    node.body.append(Inst(nm, tuple(self.ns), no, self.fname))
        if popped:
            if popped > len(self.ns):
                self.err(no, "~:: 没有对应的开层")
                popped = len(self.ns)
            del self.ns[len(self.ns) - popped:]

    # ------------------------------------------------ chunk 体（不剥注释）

    def _chunk_line(self, no, raw):
        t = raw.strip()
        if RE_CLOSE.match(t):
            self._close_block(no)
            return
        pushed = 0
        popped = 0
        intro = self._ns_intro(t)
        if intro:
            for seg in intro[0].split("::"):
                if seg:
                    self.ns.append(seg)
                    pushed += 1
            t = intro[1].strip()
        if t:
            tail = re.search(r"((?:~::)+)\s*$", t)
            if tail:
                popped += tail.group(1).count("~::")
                t = t[:tail.start()].strip()
        if t:
            if RE_INSTS.match(t):
                self.cur_lines.append(Line(
                    "inst", "", no,
                    names=RE_ONE_INST.findall(t),
                    ns=tuple(self.ns),
                    indent=raw[:leading_ws(raw)],
                ))
            elif RE_CHUNK_DEF.match(t):
                self.err(no, "chunk 体内不能再定义 chunk")
            else:
                self.cur_lines.append(Line("code", raw.rstrip(), no))
        elif pushed or popped:
            pass  # 只有 ns 开关的行
        else:
            self.cur_lines.append(Line("code", "", no))
        if popped:
            if popped > len(self.ns):
                self.err(no, "~:: 没有对应的开层")
                popped = len(self.ns)
            del self.ns[len(self.ns) - popped:]

    # ------------------------------------------------ chunk 体 dedent

    def _dedent(self, ch):
        lines = ch.lines
        # 体首行 @todo（也认 @todo:）：这块还没写完
        if lines and lines[0].kind == "code" and lines[0].text.strip() in ("@todo", "@todo:"):
            ch.todo = True
            lines.pop(0)
        # 剥首尾空行
        while lines and lines[0].kind == "code" and not lines[0].text.strip():
            lines.pop(0)
        while lines and lines[-1].kind == "code" and not lines[-1].text.strip():
            lines.pop()
        # 剥的是**公共前缀**，不是"最短缩进"：两行在同一位置一个是 tab 一个是空格时，
        # 按最短长度剥会把其中一行切进空白中间（切完"看着一样深、实际不一样宽"）。
        # 取公共前缀则要么整段剥掉、要么一格不剥。见 book/Chapter 3/3-parse.nw。
        def lead(ln):
            if ln.kind == "inst":
                return ln.indent
            if not ln.text.strip():
                return ""
            return ln.text[: leading_ws(ln.text)]

        common = None
        for ln in lines:
            if ln.kind != "inst" and not ln.text.strip():
                continue
            w = lead(ln)
            if common is None:
                common = w
                continue
            n = 0
            while n < len(common) and n < len(w) and common[n] == w[n]:
                n += 1
            common = common[:n]
        if not common:
            for ln in lines:
                if ln.kind in ("code", "lit"):
                    ln.text = ln.text.rstrip()
            return
        m = len(common)
        for ln in lines:
            if ln.kind == "inst":
                ln.indent = ln.indent[m:] if len(ln.indent) >= m else ""
            elif len(ln.text) >= m:
                ln.text = ln.text[m:].rstrip()
            else:
                ln.text = ""

    # ------------------------------------------------ 入口

    def run(self):
        self._index = 0
        while self._index < len(self.raw):
            i = self._index
            self.feed(i + 1, self.raw[i])
            nxt = i + 1
            if self.skip_to > nxt:
                nxt = self.skip_to
            self.skip_to = 0
            self._index = nxt
        if self.block:
            for kind, node, start in self.block:
                self.err(start, f"{kind} {getattr(node, 'name', '?')} 没有闭合")
        if self.ns:
            self.err(0, f"命名空间 {ns_join(self.ns)} 没有闭合")
        return self


# ---------------------------------------------------------------- 解析 + 检查


class ProseItemPy:
    def __init__(self, file, line, end, level, text):
        self.file, self.line, self.end, self.level, self.text = file, line, end, level, text


def prose_items_py(doc, root):
    """原稿散文里的标题与段落坐标（level=0 段落，1~6 标题）。"""
    import os
    ranges = {}
    def add_rng(f, a, b):
        ranges.setdefault(f, []).append((a, b))
    for ch in doc.chunks.values():
        if ch.source:
            add_rng(ch.source, ch.no, max(ch.no, ch.end_no))
    for n in doc.notes:
        add_rng(n.source, n.no, max(n.no, n.end_no))
    scope_by_file = getattr(doc, "scope_by_file", None)
    if scope_by_file is None and doc.p is not None:
        scope_by_file = {doc.fname: doc.p.scope_spans}
    for f, spans in (scope_by_file or {}).items():
        for a, b in spans:
            add_rng(f, a, b)
    files = sorted(set(doc.order) | set(ranges.keys()))
    out = []
    for src in files:
        path = os.path.join(root, src) if root else src
        if not os.path.exists(path):
            continue
        with open(path, encoding="utf-8") as fh:
            lines = fh.read().split("\n")
        cov = [False] * (len(lines) + 2)
        for a, b in ranges.get(src, []):
            for no in range(max(1, a), min(len(lines), b) + 1):
                cov[no] = True
        fence = ""
        para, pfirst = [], 0

        def flush():
            nonlocal para, pfirst
            if para:
                out.append(ProseItemPy(src, pfirst, pfirst + len(para) - 1, 0, "\n".join(para)))
                para, pfirst = [], 0

        for idx, ln in enumerate(lines):
            no = idx + 1
            if no < len(cov) and cov[no]:
                flush()
                continue
            if fence:
                if ln.strip().startswith(fence):
                    fence = ""
                flush()
                continue
            m = RE_FENCE.match(ln.strip())
            if m:
                fence = m.group(1)
                flush()
                continue
            t = ln.strip()
            if not t:
                flush()
                continue
            h = len(t) - len(t.lstrip("#"))
            if 1 <= h <= 6 and (h == len(t) or t[h] == " "):
                flush()
                out.append(ProseItemPy(src, no, no, h, t[h:].strip()))
                continue
            if not para:
                pfirst = no
            para.append(ln)
        flush()
    out.sort(key=lambda it: (it.file, it.line))
    return out


class Document:
    def __init__(self, src, fname):
        self.p = Parser(src, fname).run()
        self.fname = fname
        self.chunks = self.p.chunks
        self.dirs = self.p.dirs
        self.files = self.p.files
        self.parts = self.p.parts
        self.book = self.p.book
        self.notes = self.p.notes
        self.note_index = dict(self.p.note_index)
        self.cites = self.p.cites
        self.relations = self.p.relations
        self.vocab = dict(self.p.vocab)
        self.field_types, self.review = self.p.field_types, self.p.review
        self.relation_types = dict(self.p.relation_types)
        self.views = self.p.views
        self.asserts = self.p.asserts
        self.order = []
        self.errors = list(self.p.errors)
        self.warnings = list(self.p.warnings)
        self.scope_by_file = {fname: list(self.p.scope_spans)}

    @classmethod
    def from_files(cls, paths):
        """两遍：每篇独立 parse，再按书的先序并成一份文档。"""
        docs = []
        for path in paths:
            with open(path, encoding="utf-8") as fh:
                docs.append(cls(fh.read(), path))
        d = cls.__new__(cls)
        d.fname = docs[0].fname if docs else ""
        d.p = docs[0].p if docs else None
        d.chunks, d.dirs, d.files = {}, {}, {}
        d.parts = {}
        d.book = BookDef()
        d.notes, d.note_index, d.cites, d.relations = [], {}, [], []
        d.field_types, d.review = {}, set()
        d.vocab, d.relation_types, d.views, d.asserts = {}, {}, [], []
        d.order = []
        d.scope_by_file = {}
        d.errors, d.warnings = [], []
        # 一、清单先合：书只能一本，部按名字合并，kids 按篇序接在后面。
        for sub in docs:
            d.errors += sub.errors
            d.warnings += sub.warnings
            b = sub.book
            if b.name:
                if not d.book.name:
                    d.book = b
                elif d.book.name != b.name:
                    d.errors.append(
                        f"{sub.fname}:{b.no}: 一本书只能有一个 book 定义：{d.book.name} 与 {b.name}")
                elif d.book.declared and b.declared:
                    d.errors.append(f"{sub.fname}:{b.no}: book 重复定义：{b.name}")
                else:
                    d.book.declared = d.book.declared or b.declared
                    d.book.touched = True
                    d.book.kids += b.kids
                    if not d.book.title:
                        d.book.title = b.title
                    if not d.book.end_no:
                        d.book.end_no = b.end_no
            for name, p in sub.parts.items():
                slot = d.parts.get(name)
                if slot is None:
                    d.parts[name] = p
                    continue
                if slot.declared and p.declared:
                    d.errors.append(f"{sub.fname}:{p.no}: part 重复定义：{name}")
                slot.declared = slot.declared or p.declared
                slot.touched = True
                if not slot.title:
                    slot.title = p.title
                slot.kids += p.kids
                if p.end_no:
                    slot.end_no = p.end_no
        if not d.book.name:
            d.errors.append(f"{d.fname}:0: 没有 book 定义：一本书从 book 开始")
            return d
        # 二、先序展开成唯一的 order。
        d.order = d._expand_book()
        # 三、按篇序并物理树。没被书收的篇不进 AST：它不属于这本书。
        by_file = {sub.fname: sub for sub in docs}
        seen = set()
        for src in d.order:
            if src in seen:
                d.errors.append(f"{d.book.no}: 同一篇被收了两次：{src}")
                continue
            seen.add(src)
            sub = by_file.get(src)
            if sub is None:
                d.errors.append(f"{d.book.no}: book 收了这一篇，但输入里没有：{src}")
                continue
            d._merge_one(sub)
        for n in d.notes:
            raw = by_file[n.source].p.raw
            while n.body_begin <= n.body_end:
                line = raw[n.body_begin - 1]
                line = (quote_body_py(line) if n.syntax == "callout" else line).strip()
                parts = line[:-1].split(None, 1)
                if not line.endswith(";") or not parts or parts[0] not in d.field_types or not re.search(r"[ \t]", line):
                    break
                key = parts[0]
                if len(parts) < 2 or key in n.fields:
                    d.errors.append(f"{n.source}:{n.body_begin}: 字段为空或重复：{key}")
                    break
                n.fields[key] = parts[1].strip()
                n.body_begin += 1
        d.cites = [c for c in d.cites if c.from_note < 0 or c.no >= d.notes[c.from_note].body_begin]
        return d

    def _expand_book(self):
        order = []
        open_names = set()

        def walk(kids):
            for k in kids:
                if not k.is_part:
                    order.append(k.key)
                    continue
                p = self.parts.get(k.key)
                if p is None:
                    self.errors.append(f"{k.fname or self.fname}:{k.no}: 引用了没有定义的 part：{k.key}")
                    continue
                if k.key in open_names:
                    self.errors.append(f"{k.fname or self.fname}:{k.no}: part 成环：{k.key}")
                    continue
                open_names.add(k.key)
                walk(p.kids)
                open_names.discard(k.key)

        walk(self.book.kids)
        return order

    def _merge_one(self, sub):
        self.scope_by_file[sub.fname] = list(sub.p.scope_spans)
        for k, v in sub.chunks.items():
            if k in self.chunks:
                self.errors.append(
                    f"{sub.fname}:{v.no}: chunk {k} 在两篇里都实现了")
            else:
                v.source = sub.fname
                self.chunks[k] = v
        nmap = {}
        for n in sub.notes:
            if n.name and n.name in self.note_index:
                prev = self.notes[self.note_index[n.name]]
                self.errors.append(
                    f"{n.source or sub.fname}:{n.no}: note 在两篇里都定义了：{n.name}（先见于 {prev.source}:{prev.no}）")
                nmap[n.idx] = -1
                continue
            n2 = Note(n.name, n.title, n.type, n.id, n.fold, n.syntax, n.source or sub.fname,
                      n.no, n.end_no, n.body_begin, n.body_end, len(self.notes))
            nmap[n.idx] = n2.idx
            self.notes.append(n2)
            if n2.name:
                self.note_index[n2.name] = n2.idx
        for c in sub.cites:
            fn = nmap.get(c.from_note, -1) if c.from_note >= 0 else -1
            self.cites.append(Cite(c.token, c.target, c.alias, c.target_kind, c.kind, c.ns,
                                   c.no, c.col, c.fname or sub.fname, fn))
        self.relations += sub.relations
        self.asserts += sub.asserts
        self.views += sub.views
        for k, v in sub.vocab.items():
            if k in self.vocab:
                prev = self.vocab[k]
                self.errors.append(f"{v[2]}:{v[1]}: 知识类型重复声明：{k}（先见于 {prev[2]}:{prev[1]}）")
            else:
                self.vocab[k] = v
        for k, v in sub.relation_types.items():
            if k in self.relation_types:
                prev = self.relation_types[k]
                self.errors.append(f"{v[2]}:{v[1]}: 关系重复声明：{k}（先见于 {prev[2]}:{prev[1]}）")
            else:
                self.relation_types[k] = v
        self.review.update(sub.review)
        for k, v in sub.field_types.items():
            if k in self.field_types:
                prev = self.field_types[k]
                self.errors.append(f"{v[2]}:{v[1]}: 字段重复声明：{k}（先见于 {prev[2]}:{prev[1]}）")
            else:
                self.field_types[k] = v
        for k, v in sub.dirs.items():
            slot = self.dirs.get(k)
            if slot is None:
                self.dirs[k] = v
                continue
            if slot.declared and v.declared:
                self.errors.append(f"{sub.fname}:{v.no}: dir {k} 在两篇里都定义了")
            slot.declared = slot.declared or v.declared
            slot.touched = True
            slot.mounts += v.mounts
        for k, v in sub.files.items():
            slot = self.files.get(k)
            if slot is None:
                self.files[k] = v
                continue
            if slot.declared and v.declared:
                self.errors.append(f"{sub.fname}:{v.no}: file {k[0]}<{k[1] or ''}> 在两篇里都定义了")
            slot.declared = slot.declared or v.declared
            slot.touched = True
            slot.body += v.body
        if self.p is not None and sub.p is not None:
            self.p.ns_decls |= sub.p.ns_decls

    def resolve(self, name, ns):
        """名字解析：显式全名直接查；短名拼当前 ns。不回退。"""
        if "::" in name:
            full = name
        else:
            full = ns_join(ns, name)
        if full not in self.chunks:
            raise KeyError(full)
        return self.chunks[full]

    def find_note(self, target, ns, src_file):
        target = target.strip()
        if "#^" in target:
            page, bid = target.split("#^", 1)
            page, bid = page.strip(), bid.strip()
            hit = -1
            for i, n in enumerate(self.notes):
                if not n.id or n.id != bid:
                    continue
                if not page:
                    if n.source != src_file:
                        continue
                else:
                    def match(s):
                        no_ext = s[:-3] if s.endswith(".nw") else s
                        base = s.replace("\\", "/").rsplit("/", 1)[-1]
                        bstem = base[:-3] if base.endswith(".nw") else base
                        return s == page or no_ext == page or bstem == page
                    ok = match(n.source)
                    if not ok:
                        ok = any(src == n.source and match(src) for src in self.order)
                    if not ok:
                        continue
                if hit != -1:
                    return -1
                hit = i
            return hit
        full = full_in_ns(target, ns)
        if full in self.note_index:
            return self.note_index[full]
        hit = -1
        for i, n in enumerate(self.notes):
            if n.syntax != "callout" or n.title != target:
                continue
            if hit != -1:
                return -1
            hit = i
        return hit

    def relation_end(self, name, ns, is_note, src_file):
        if is_note:
            return self.find_note(name, ns, src_file)
        full = full_in_ns(name, ns)
        if full not in self.chunks:
            return -1
        return self._chunk_order_index(full)

    def _chunk_order_index(self, full):
        return list(self.chunks.keys()).index(full)

    def cite_target(self, c):
        if c.target_kind == "chunk":
            full = full_in_ns(c.target, c.ns)
            if full not in self.chunks:
                return -1
            return self._chunk_order_index(full)
        return self.find_note(c.target, c.ns, c.fname)

    # ------------------------------------------------ 检查

    def check(self):
        # 1. 挂载解析：未定义的挂载创建空节点（骨架先行的写法）
        for d in list(self.dirs.values()):
            for mt in d.mounts:
                if mt.kind == "dir":
                    if mt.name not in self.dirs:
                        self.dirs[mt.name] = DirNode(mt.name)
                else:
                    key = (mt.name, mt.type)
                    if key not in self.files:
                        self.files[key] = FileNode(mt.name, mt.type, [])
        # 2. top 必须存在，而且必须由 @ 建立
        top = self.dirs.get("top")
        if top is None:
            self.errors.append(f"{self.fname}:0: 缺少 dir top @（tangle 的根只能由 @ 建立）")
        elif not top.declared:
            self.errors.append(
                f"{self.fname}:0: top 必须先 dir top @（tangle 的根只能由 @ 建立）")

        # 3. 挂载唯一性：每个 dir/file 至多挂一次
        for d in self.dirs.values():
            for mt in d.mounts:
                if mt.kind == "dir":
                    if mt.name in self.dirs:
                        self.dirs[mt.name].mounted += 1
                elif (mt.name, mt.type) in self.files:
                    self.files[(mt.name, mt.type)].mounted += 1
        for name, d in self.dirs.items():
            if name == "top":
                continue
            if d.mounted == 0 and d.touched:
                self.warnings.append(f"{self.fname}:0: dir {name} 已定义但未挂载")
            elif d.mounted > 1:
                self.errors.append(
                    f"{self.fname}:0: dir {name} 挂载了 {d.mounted} 次（声明位置唯一）")
        for (name, typ), f in self.files.items():
            if f.mounted == 0 and f.touched:
                self.warnings.append(
                    f"{self.fname}:0: file {name}<{typ or '无类型'}> 已定义但未挂载")
            elif f.mounted > 1:
                self.errors.append(
                    f"{self.fname}:0: file {name}<{typ or '无类型'}> 挂载了 {f.mounted} 次")

        # 4. 实例计数：每个实例点只解析一次
        #    这一步与图长什么样无关——diamond 不会在这里被放大。
        self._scan_instances()

        # 5. 环检测：显式栈 + 记忆化，整体 O(顶点 + 边)
        self._check_cycles()

        # 6. 不可达 chunk（没有任何实例点引用它）
        for name, ch in self.chunks.items():
            if ch.mounted == 0:
                self.warnings.append(
                    f"{self.fname}:{ch.no}: chunk {name} 不可达（实现了但没有实例化）")

        # 7. ns 名与 chunk 名冲突（同一全名即同一父作用域下的同名）
        for full in self.p.ns_decls:
            if full in self.chunks:
                self.errors.append(
                    f"{self.fname}:0: 命名空间 {full} 与同名 chunk 冲突")

        # 8. 物理路径唯一
        seen = {}
        self._walk_paths("", self.dirs.get("top"), seen, {"top"})

        # 9. 知识显式关系、结构断言与 Obsidian 块引用
        for key in self.review:
            if key != "->" and key not in self.relation_types:
                self.errors.append(f"review 未声明的关系：{key}")
        for r in self.relations:
            loc = f"{r.fname}:{r.no}: "
            if r.rel != "->" and r.rel not in self.relation_types:
                self.errors.append(f"{loc}未声明的关系：{r.rel}（请先用 relation {r.rel} 标签; 声明）")
            if self.relation_end(r.src, r.src_ns, r.src_note, r.fname) == -1:
                self.errors.append(
                    f"{loc}关系左端点找不到（{'note' if r.src_note else 'chunk'}）：{r.src}")
            if self.relation_end(r.dst, r.dst_ns, r.dst_note, r.fname) == -1:
                self.errors.append(
                    f"{loc}关系右端点找不到（{'note' if r.dst_note else 'chunk'}）：{r.dst}")

        chunk_names = list(self.chunks)
        for a in self.asserts:
            loc = f"{a.fname}:{a.no}: "
            sf = full_in_ns(a.src, a.src_ns)
            df = full_in_ns(a.dst, a.dst_ns)
            if sf not in self.chunks or df not in self.chunks:
                if sf not in self.chunks:
                    self.errors.append(f"{loc}断言里的 chunk 未定义：{sf}")
                if df not in self.chunks:
                    self.errors.append(f"{loc}断言里的 chunk 未定义：{df}")
                continue
            src_ch, dst_ch = self.chunks[sf], self.chunks[df]
            if a.op == "independent":
                todo, seen, found = [src_ch], set(), False
                while todo and not found:
                    chunk = todo.pop()
                    if id(chunk) in seen:
                        continue
                    seen.add(id(chunk))
                    for ln in chunk.lines:
                        if ln.kind == "inst":
                            for name in ln.names:
                                try:
                                    child = self.resolve(name, ln.ns)
                                except KeyError:
                                    continue
                                if child is dst_ch:
                                    found = True
                                todo.append(child)
                if found:
                    self.errors.append(f"{loc}结构断言失败：<< {sf} >> independent << {df} >>（存在实例化路径）")
                continue
            cnt = 0
            for ln in src_ch.lines:
                if ln.kind != "inst":
                    continue
                for nm in ln.names:
                    try:
                        if self.resolve(nm, ln.ns) is dst_ch:
                            cnt += 1
                    except KeyError:
                        pass
            bad = cnt != a.count if a.count >= 0 else cnt < 1
            if bad:
                extra = f"，要求 {a.count}" if a.count >= 0 else ""
                self.errors.append(
                    f"{loc}结构断言失败：<< {sf} >> uses << {df} >>（直接实例化次数 {cnt}{extra}）")

        for c in self.cites:
            if c.kind == "block" and self.cite_target(c) == -1:
                self.warnings.append(f"{c.fname}:{c.no}: 找不到知识块的块引用目标：{c.target}")
        return self.errors, self.warnings

    def _scan_instances(self):
        """每个实例点解析一次：未定义就报错，定义了就给它的引用计数加一。

        旧写法是"每个 chunk 当一次根，把自己的下游重走一遍"，成本是
        O(顶点 × 平均路径长度)；diamond 上更是 O(路径数)。计数不需要走图——
        把"数点"与"找环"拆开，这一步就只跟实例点个数有关。
        """
        for f in self.files.values():
            for inst in f.body:
                self._resolve_site(inst.name, inst.ns, inst.no)
        for ch in self.chunks.values():
            for ln in ch.lines:
                if ln.kind != "inst":
                    continue
                for nm in ln.names:
                    self._resolve_site(nm, ln.ns, ln.no)

    def _resolve_site(self, name, ns, no):
        try:
            ch = self.resolve(name, ns)
        except KeyError:
            full = name if "::" in name else ns_join(ns, name)
            msg = f"{self.fname}:{no}: 未定义的 chunk：{full}"
            if msg not in self.errors:
                self.errors.append(msg)
            return None
        ch.mounted += 1          # 按实例点计：同一点只加一次
        return ch

    def _check_cycles(self):
        """显式栈 DFS：active 是祖先链，done 是记忆化。

        每个块完整走一次就进 done，所以整体是 O(顶点 + 边)；
        递归版在 diamond 上会把同一个块按路径重走，路径数是指数的。
        栈深也不再受 Python 递归上限约束——2000 层链照走。
        """
        done = set()
        for root in self.chunks.values():
            if root.name in done:
                continue
            # 帧：[块, 下一行下标, 下一名字下标]
            stack = [[root, 0, 0]]
            active = {root.name}
            while stack:
                frame = stack[-1]
                ch = frame[0]
                if frame[1] >= len(ch.lines):
                    active.discard(ch.name)
                    done.add(ch.name)
                    stack.pop()
                    continue
                ln = ch.lines[frame[1]]
                if ln.kind != "inst":
                    frame[1] += 1
                    continue
                if frame[2] >= len(ln.names):
                    frame[1] += 1
                    frame[2] = 0
                    continue
                nm = ln.names[frame[2]]
                frame[2] += 1
                try:
                    target = self.resolve(nm, ln.ns)
                except KeyError:
                    continue         # 未定义已由 _scan_instances 报过
                if target.name in active:
                    path = [fr[0].name for fr in stack] + [target.name]
                    self.errors.append(
                        f"{self.fname}:{ln.no}: chunk 循环实例化：{' → '.join(path)}")
                    continue
                if target.todo or target.name in done:
                    continue         # 待办块没有下游；走过的块不必再走
                active.add(target.name)
                stack.append([target, 0, 0])

    def _walk_paths(self, prefix, node, seen, visited):
        if node is None:
            return
        for mt in node.mounts:
            if mt.kind == "dir":
                if mt.name == "top":
                    self.errors.append(f"{self.fname}:{mt.no}: top 不能挂到目录下")
                    continue
                path = f"{prefix}{mt.name}"
                if path in seen:
                    self.errors.append(
                        f"{self.fname}:{mt.no}: 物理路径冲突：{path}")
                seen[path] = True
                if mt.name in self.dirs:
                    if mt.name in visited:
                        self.errors.append(f"{self.fname}:{mt.no}: dir {mt.name} 重复挂载或循环挂载")
                        continue
                    visited.add(mt.name)
                    self._walk_paths(path + "/", self.dirs[mt.name], seen, visited)
            else:
                base = mt.name + (TYPE_SUFFIX.get(mt.type, "") if mt.type else "")
                path = f"{prefix}{base}"
                if path in seen:
                    self.errors.append(
                        f"{self.fname}:{mt.no}: 物理路径冲突：{path}")
                seen[path] = True

    # ------------------------------------------------ 展开（tangle）

    def expand(self, ch, out, indent=""):
        """把一块展开出的行直接追加进 out（显式栈，不递归）。

        为什么不用递归：深度由源决定，不由代码决定。一条两千层的链会让递归版
        撞上 Python 的栈上限——那是"源合法、工具崩"，而 setrecursionlimit 只是
        把崩点推后。为什么不让每一层返回列表：返回再拼接要拷贝整棵子树，
        链式展开就是 O(n²)；这里每条输出行只追加一次，整体 O(输出行数)。

        工作项三态：("line", 文本) 直接产出；("enter", 块, 缩进) 进一块；
        ("leave", 名字) 出一块，把它从祖先链上摘掉。
        """
        active = set()               # 祖先链：正在谁里面。不用"访问过的集合"——
        stack = [("enter", ch, indent)]   # 同一块被两处引用是合法复用
        while stack:
            item = stack.pop()
            kind = item[0]
            if kind == "blank":
                # 前一行非空才补；下一行以 } 收尾时不补，免得 }; 和它护着的那段分家。
                nxt = stack[-1] if stack else None
                if nxt and nxt[0] == "line" and nxt[1].lstrip().startswith("}"):
                    continue
                if out and out[-1] != "":
                    out.append("")
                continue
            if kind == "line":
                out.append(item[1])
                continue
            if kind == "leave":
                active.discard(item[1])
                stack.append(("blank",))   # 子块退出：下一行之前补空行
                continue
            _, cur, ind = item
            if cur.name in active:
                raise NWError(cur.no, f"chunk 循环实例化：{cur.name}")
            if cur.todo:
                continue             # 还没写完：展开成空，不把半截代码贴进产物
            active.add(cur.name)
            stack.append(("leave", cur.name))
            # 逆序压：弹出顺序才是文本顺序。一行多实例时名字也要逆序，
            # 否则 | 接线的先后会反过来。
            for ln in reversed(cur.lines):
                if ln.kind != "inst":
                    stack.append(("line", ind + ln.text if ln.text else ""))
                    continue
                for nm in reversed(ln.names):
                    stack.append(("enter", self._resolve_required(nm, ln.ns, ln.no),
                                  ind + ln.indent))
                    stack.append(("blank",))   # 实例前空一行
        return out

    def _resolve_required(self, name, ns, no):
        """展开阶段的名字解析：未定义也走 NWError，不让 KeyError 冒成 Traceback。"""
        try:
            return self.resolve(name, ns)
        except KeyError:
            full = name if "::" in name else ns_join(ns, name)
            raise NWError(no, f"未定义的 chunk：{full}") from None

    def file_text(self, f):
        out = []
        for inst in f.body:
            ch = self._resolve_required(inst.name, inst.ns, inst.no)
            part = []
            self.expand(ch, part)
            while part and part[-1] == "":
                part.pop()               # 块尾的空行不落盘：实例之间的分隔统一在下面给
            if not part:
                continue                 # 待办块、空块：不产出，也不留一个孤零零的空行
            if out and out[-1] != "":
                out.append("")           # 实例之间空一行
            out.extend(part)
        return "\n".join(out) + ("\n" if out else "")

    # ------------------------------------------------ tangle 写盘

    def tangle(self, outdir):
        import os
        top = self.dirs.get("top")
        if top is None or not top.declared:
            raise NWError(0, "缺少 dir top @（tangle 的根只能由 @ 建立）")
        written = []
        self._tangle_dir(outdir, top, written)
        return written

    def _tangle_dir(self, path, node, written):
        import os
        os.makedirs(path, exist_ok=True)
        for mt in node.mounts:
            if mt.kind == "dir":
                if mt.name in self.dirs:
                    self._tangle_dir(os.path.join(path, mt.name),
                                     self.dirs[mt.name], written)
                continue
            f = self.files.get((mt.name, mt.type))
            if f is None or not f.touched:
                continue                 # 没写内容：不落盘
            base = mt.name + (TYPE_SUFFIX.get(mt.type, "") if mt.type else "")
            full = os.path.join(path, base)
            text = self.file_text(f)
            with open(full, "w", encoding="utf-8") as fh:
                fh.write(text)
            written.append(full)

    # ------------------------------------------------ ast（给 weave / IDE）

    def ast(self):
        chunks = {}
        for name, ch in self.chunks.items():
            chunks[name] = {
                "line": ch.no,
                "end": ch.end_no,
                "file": ch.source or self.fname,
                "insts": [nm for ln in ch.lines if ln.kind == "inst" for nm in ln.names],
            }

        def dir_json(node):
            return {
                "name": node.name,
                "mounts": [
                    {"kind": mt.kind, "name": mt.name, "type": mt.type or "", "line": mt.no}
                    for mt in node.mounts
                ],
            }

        files = {
            (f"{name}<{typ}>" if typ else name): {"line": f.no, "insts": [i.name for i in f.body]}
            for (name, typ), f in self.files.items()
        }
        parts = {
            name: {
                "title": p.title,
                "kids": [
                    {"kind": "part" if k.is_part else "essay", "name": k.key}
                    for k in p.kids
                ],
            }
            for name, p in self.parts.items()
        }
        instances = []
        for (name, typ), f in sorted(self.files.items(), key=lambda kv: kv[0][0] + "\x1f" + (kv[0][1] or "")):
            label = name + (f"<{typ}>" if typ else "")
            nth = {}
            for inst in f.body:
                k = nth.get(inst.no, 0)
                nth[inst.no] = k + 1
                instances.append({
                    "id": f"{label}#{inst.no}.{k}",
                    "name": inst.name,
                    "file": inst.fname or self.fname,
                    "line": inst.no,
                })
        notes_json = []
        for n in self.notes:
            notes_json.append({
                "name": n.name, "title": n.title, "type": n.type, "id": n.id, "fold": n.fold,
                "syntax": n.syntax, "file": n.source or self.fname, "line": n.no, "end": n.end_no,
                "fields": n.fields, "body_begin": n.body_begin, "body_end": n.body_end,
            })
        cites_json = []
        for c in self.cites:
            cites_json.append({
                "token": c.token, "target": c.target, "alias": c.alias, "target_kind": c.target_kind,
                "kind": c.kind, "file": c.fname, "line": c.no, "end": c.no, "col": c.col,
                "col_end": c.col + len(c.token.encode("utf-8")) - 1,
                "from_note": c.from_note, "resolved": self.cite_target(c),
            })
        rels_json = []
        for r in self.relations:
            s = self.relation_end(r.src, r.src_ns, r.src_note, r.fname)
            d = self.relation_end(r.dst, r.dst_ns, r.dst_note, r.fname)
            rels_json.append({
                "src": r.src, "dst": r.dst, "src_kind": "note" if r.src_note else "chunk",
                "dst_kind": "note" if r.dst_note else "chunk", "rel": r.rel,
                "file": r.fname, "line": r.no, "src_id": s, "dst_id": d,
            })
        views_json = [{
            "name": v.name, "file": v.fname, "line": v.no, "end": v.end_no,
            "rules": [{"key": k, "mode": m} for k, m in v.rules],
        } for v in self.views]
        asserts_json = [{
            "src": a.src, "dst": a.dst, "op": a.op, "count": a.count, "file": a.fname, "line": a.no,
        } for a in self.asserts]
        return {
            "book": {
                "name": self.book.name,
                "title": self.book.title or self.book.name,
                "order": self.order,
            },
            "parts": parts,
            "chunks": chunks,
            "namespaces": sorted(self.p.ns_decls),
            "dirs": {n: dir_json(d) for n, d in self.dirs.items()},
            "files": files,
            "notes": notes_json,
            "cites": cites_json,
            "relations": rels_json,
            "vocabulary": {k: {"label": v[0], "file": v[2], "line": v[1]} for k, v in self.vocab.items()},
            "relation_types": {k: {"label": v[0], "file": v[2], "line": v[1]} for k, v in self.relation_types.items()},
            "review": sorted(self.review),
            "field_types": {k: {"label": v[0], "file": v[2], "line": v[1]} for k, v in self.field_types.items()},
            "views": views_json,
            "asserts": asserts_json,
            "headings": [{"file": h.file, "line": h.line, "end": h.end, "level": h.level, "text": h.text}
                         for h in prose_items_py(self, "") if h.level > 0],
            "prose": [{"file": h.file, "line": h.line, "end": h.end, "level": h.level, "text": h.text}
                      for h in prose_items_py(self, "") if h.level == 0],
            "instances": instances,
        }


# ---------------------------------------------------------------- CLI


def main(argv):
    if len(argv) < 3 or argv[1] not in ("check", "tangle", "parse", "ast"):
        print(__doc__)
        return 2
    cmd = argv[1]
    rest = argv[2:]
    outdir = None
    if "-o" in rest:
        i = rest.index("-o")
        if i + 1 >= len(rest):
            print("-o 后面要跟一个目录")
            return 2
        outdir = rest[i + 1]
        rest = rest[:i] + rest[i + 2:]
    ast = cmd == "ast"
    if "--ast" in rest:
        ast = True
        rest = [a for a in rest if a != "--ast"]
    paths = rest
    if cmd == "tangle" and not outdir:
        print("tangle 需要 -o 输出目录")
        return 2
    if not paths:
        print("缺少源文件")
        return 2

    doc = Document.from_files(paths)
    # parse 与 nw 的 cmd_parse 一样只读源并表，不做接线检查（不要求 dir top）。
    if cmd == "parse" or cmd == "ast":
        if doc.errors:
            for e in doc.errors:
                print("error:", e)
            return 1
        for w in doc.warnings:
            print("warn:", w, file=sys.stderr)
        if ast:
            print(json.dumps(doc.ast(), ensure_ascii=False, indent=2))
        else:
            title = doc.book.title or doc.book.name
            print(f"书：{title}，收录 {len(doc.order)} 篇（输入 {len(paths)} 篇）")
        return 0
    errors, warnings = doc.check()
    for w in warnings:
        print("warn:", w, file=sys.stderr)
    for e in errors:
        print("error:", e)
    if errors:
        return 1

    if cmd == "check":
        n_f = len(doc.files)
        n_c = len(doc.chunks)
        print(f"ok：chunk {n_c} 个，file {n_f} 个，警告 {len(warnings)} 条")
        return 0
    if cmd == "parse" or cmd == "ast":
        if ast:
            print(json.dumps(doc.ast(), ensure_ascii=False, indent=2))
        else:
            title = doc.book.title or doc.book.name
            print(f"书：{title}，收录 {len(doc.order)} 篇（输入 {len(paths)} 篇）")
        return 0
    try:
        written = doc.tangle(outdir)
    except NWError as e:
        # 与 check 同一个格式：源写错了就该看到 file:line: 一句话，不是 Traceback。
        print(f"error: {doc.fname}:{e.no}: {e.msg}")
        return 1
    for w in written:
        print("写出", w)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
