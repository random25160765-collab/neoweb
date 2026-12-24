# neoweb

AI 时代重做文学编程：一份 `.nw` 源，`tangle` 出可编译的源码，`weave` 出你正在读的页面。

这本书本身就是这个工具。书稿在 `book/`，其中的程序展开后就能编译出 `nw`。从[第一章](book/Chapter%201/1-history.nw)读起，看看为什么要让创作和审查发生在同一份文件里。早期讨论保存在 [trace/](trace/)。

**维护状态**　v4 完成后，Neoweb 暂停维护，保留为可独立使用的文学编程工具。后续的人机协作环境将在 QF Code 中继续开发。缘由见第一章补记[《v4　可理解的历史》](book/Chapter%201/7-v4.nw)。

**English: [README.md](README.md)**

![Neoweb 阅读器的卷首和目录](assets/reader.png)

## 依赖

Ubuntu / Debian：

```sh
sudo apt-get install build-essential pkg-config \
  libcmark-gfm-dev libcmark-gfm-extensions-dev \
  libsource-highlight-dev python3
```

macOS：

```sh
brew install pkg-config cmark-gfm source-highlight
```

`libcmark-gfm` 是硬依赖：没有它就没有散文。`source-highlight` 是软依赖：缺了它页面照出，只是代码块不着色。`graphviz` 与 KaTeX（`make deps` 取的）也是软依赖：缺了它们，`dot` 围栏与 `$…$` 公式原样留在页面上，不影响其它内容。

## 快速开始

```sh
git clone https://github.com/random25160765-collab/neoweb.git
cd neoweb
make              # 铺出 tangle/，编译出 tangle/build/nw
make web          # 渲染整站到 weave/
make serve        # 一条命令：整站渲染并起到 http://localhost:8080/，改 .nw 自动重渲染
```

克隆下来直接 `make` 就行。仓库根那份手写 `Makefile` 只做三件事：找源、第一次用破点铺出 `tangle/Makefile`、把目标转发过去；真正的规则在 `tangle/Makefile` 里。

生成后直接打开 `weave/index.html`。分享时带走整个 `weave/`，搜索、源码和引用关系都能离线使用。关掉 JavaScript 仍能读正文、翻目录和查看结构树。

试试[这一篇里的两条横线](book/Appendix%20B/fragment.nw)。按 Ctrl K 或 ⌘ K 搜索 `fragment::rule`，从块名旁边进入 `examples/fragment.c`。两处 `print_rule();` 各有自己的行号，点它们旁边的出处，会回到原稿的同一行。「引用」可以查是谁用了这个块。

想自己写一篇，可以照着[两张纸，一个程序](book/Chapter%202/2-tutorial.nw)试一遍，也可以创建一个带写作指南的项目。

```sh
export PATH="$PWD/tangle/build:$PATH"
nw init hello
cd hello
make check
make
make web
```

## 命令

| 命令 | 做什么 |
|---|---|
| `make` | tangle 全书 → 编译 `tangle/build/nw` |
| `make install` | 把二进制装进 `~/.local/bin`（换位置：`make install PREFIX=/usr/local`） |
| `make check` | 只查源：重复实现、未实现的引用、挂载冲突、不可达的块 |
| `make test` | 运行自举和集成测试，覆盖初始化、教程、C 示例、知识引用与结构差异等 |
| `make web` | 把每一篇渲成一页 HTML，按源里的 `book` 结构排目录与上下章 |
| `make md` | 同一份源出 Markdown 版（镜像书的目录），给离线评审与归档 |
| `make serve` | 一条命令预览：`nw watch` 先渲染整站、起到 `http://localhost:8080/`（带 `Cache-Control: no-store`），源 `.nw` 一改就自动重渲染。端口已占用时可用 `make serve PORT=8081`；已有 HTML 目录只想直接映射端口用 `nw serve [目录]` |
| `make crosscheck` | 用破点和自举程序各从空目录展开一次，逐字节比对 |
| `make grammar` | 生成编辑器的 TextMate 语法文件 |
| `make deps` | 装插件的三个 Node 包，并把 KaTeX 取到 `tangle/vendor/` |
| `make ext` | 把插件软链进扩展目录（开发时装法） |
| `make vsix` | 打插件安装包 `tangle/nw-<版本>.vsix` |
| `make clean` | 删掉全部产物（`tangle/`、`weave/`、`weave-md/`） |

npm 走不通时指定源：

```sh
make deps NPMFLAGS=--registry=https://registry.npmmirror.com
```

## 用本书试一遍 v4

`make serve` 后，在首页的「设计取舍」索引里打开「剥缩进」。先读「第三个字符」，再从「核对入口」跟到附录 A 的回归测试。切换「先读论述」和「对照实现」，或者展开「按类型调整」。无需服务时，`make web` 后可以直接打开 `weave/index.html`。

[目录原稿](book/menu.nw)声明了本书的词汇、字段、关系和视图。[解析器](book/Chapter%203/3-parse.nw)里有一处真正参与构建的连写。知识和代码可以同名，读者用 `[[剥缩进]]` 和 `<< 剥缩进 >>` 分别到达它们。

```text
[[ 剥缩进 ]]<decision> @
area 解析;
这里写 Markdown。
~@ -> << 剥缩进 >>= @
    // 这里写实现。
~@
```

- `nw diff --text HEAD` 查看本地改动。也可以给两个目录或两个 Git 版本。省略 `--text` 得到 JSON。
- `nw tangle --check` 检查程序接线及作者声明的 `uses`、`independent`，后接所有收录篇。`nw parse --ast` 可导出纯知识手稿。
- `nw weave --results runs.tsv --revision r42 -o site story.nw words.nw` 读入已有测试记录。TSV 列依次为版本、结果、环境、目标和可选说明。详见[语法与例子](book/Chapter%202/1-syntax.nw)。

## 仓库里有什么

```
book/            原稿，含散文、语法、实现、阅读器与示例
bootstrap.py     破点：Python 实现，负责第一次与 crosscheck 对照
Makefile         手写元层：找源、首次 bootstrap、转发
tangle/          产物：源码、Makefile、examples/、editor/、build/nw
weave/           离线网页，每篇一页，另有目录、结构、源码和引用页
weave-md/        产物：Markdown，镜像书的目录
trace/           早期讨论与设计稿，不参与构建
tests/           命令行、网页与浏览器测试
```

改实现时请改 `book/` 下的原稿。`tangle/`、`weave/` 和 `weave-md/` 都会由构建重新生成。

[附录 B](book/Appendix%20B/) 保留原书七篇示例。[附录 E](book/Appendix%20E/) 另有三个可运行的对照实验。ioctl 示例使用 Linux 用户态模拟，GEMM 需要 CUDA 和 CUTLASS，attention 需要支持 CUDA 的 PyTorch 和 Triton。

## 阅读器

[交互](book/Chapter%205/reader.nw)和[样式](book/Chapter%205/appearance.nw)都写在第五章。[设计稿](assets/Neoweb.fig)用 OpenPencil 从实际页面导出，包含五张桌面画板和三张手机画板。文字和导航可编辑，插图、代码清单和部分控件使用图像层。

`make web md && node tests/verify.cjs` 检查站内链接、Markdown 翻页、源码与行号。安装 `playwright-core` 和配套的 Chromium 后，还可以用 `node tests/browser.cjs` 检查离线交互、移动布局和关闭脚本时的阅读。

## 编辑器插件

```sh
make vsix                                           # 出安装包
make ext                                            # 或：直接软链进扩展目录
make ext VSCODE=$HOME/.vscode-server/extensions     # 远程/服务器版换个目录
```

插件提供语法着色、代码片段和块结束符补全。综合和排版交给 `nw`。

## 许可

GPL-3.0-or-later，见 `LICENSE`。
