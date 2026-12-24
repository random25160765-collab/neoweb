# neoweb

AI 时代重做文学编程：一份 `.nw` 源，`tangle` 出可编译的源码，`weave` 出你正在读的页面。

这本书本身就是这个工具。书稿在 `book/`，其中的程序展开后就能编译出 `nw`。从[第一章](book/Chapter%201/1-history.nw)读起，看看为什么要让创作和审查发生在同一份文件里。早期讨论保存在 [trace/](trace/)。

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
make serve        # 本地预览，默认 http://127.0.0.1:8080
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
| `make test` | 51 个破点用例，另有 8 项集成测试，覆盖初始化、教程和 C 示例等 |
| `make web` | 把每一篇渲成一页 HTML，按源里的 `book` 结构排目录与上下章 |
| `make md` | 同一份源出 Markdown 版（镜像书的目录），给离线评审与归档 |
| `make serve` | 在回环地址预览。端口已占用时可用 `make serve PORT=8081` |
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
