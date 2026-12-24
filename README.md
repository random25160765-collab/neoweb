# neoweb

Literate programming rebuilt for the age of AI: one `.nw` source, `tangle` for compilable code, `weave` for the page you are reading.

The book *is* the tool. Its source lives in `book/`, and the programs in its pages build `nw`. [Chapter 1](book/Chapter%201/1-history.nw) explores why writing and reviewing a program should happen in the same file. The [early discussions](trace/) are preserved alongside it.

**中文版：[README-zh.md](README-zh.md)**

![Neoweb reader and table of contents](assets/reader.png)

## Requirements

Ubuntu / Debian:

```sh
sudo apt-get install build-essential pkg-config \
  libcmark-gfm-dev libcmark-gfm-extensions-dev \
  libsource-highlight-dev python3
```

macOS:

```sh
brew install pkg-config cmark-gfm source-highlight
```

`libcmark-gfm` is required — without it there is no prose. `source-highlight` is optional: pages still render, code just loses its colours. `graphviz` and KaTeX (fetched by `make deps`) are optional too: without them `dot` fences and `$…$` math stay on the page as source text, and nothing else breaks.

## Quick start

```sh
git clone https://github.com/random25160765-collab/neoweb.git
cd neoweb
make              # expand tangle/, build tangle/build/nw
make web          # render the whole book into weave/
make serve        # preview at http://127.0.0.1:8080
```

`make` on a fresh clone is all you need. The hand-written `Makefile` at the repo root does exactly three things: find the sources, bootstrap `tangle/Makefile` with the Python port on first run, and forward every target. The real rules live in `tangle/Makefile`, which is itself a product of the book.

Open `weave/index.html` directly. Copy the entire `weave/` directory to share the book. Search, source navigation and references work offline. The text, contents and structure trees remain readable with JavaScript disabled.

Try [the example with two horizontal rules](book/Appendix%20B/fragment.nw). Press Ctrl K or ⌘ K, search for `fragment::rule`, then follow the link to `examples/fragment.c`. The two calls to `print_rule();` have different output line numbers. Follow either origin link to reach the same line in the manuscript.

To write your own program, try [the two-essay tutorial](book/Chapter%202/2-tutorial.nw) or start a project with the writing guide included.

```sh
export PATH="$PWD/tangle/build:$PATH"
nw init hello
cd hello
make check
make
make web
```

## Commands

| Command | What it does |
|---|---|
| `make` | tangle the book, then compile `tangle/build/nw` |
| `make install` | copy the binary into `~/.local/bin` (override with `PREFIX=/usr/local`) |
| `make check` | source checks only: duplicate definitions, unresolvable references, mount conflicts, unreachable chunks |
| `make test` | run 51 bootstrap cases and 8 integration tests, including project creation, the tutorial and C examples |
| `make web` | render one HTML page per chapter, ordered by the `book` structure in the source |
| `make md` | export the same source as Markdown, mirroring the book's directory layout |
| `make serve` | serve on the loopback address. If the port is in use, try `make serve PORT=8081` |
| `make crosscheck` | compare independent Python and C++ outputs byte for byte in fresh directories |
| `make grammar` | generate the TextMate grammar for the editor |
| `make deps` | install the editor plugin's three Node packages and fetch KaTeX into `tangle/vendor/` |
| `make ext` | symlink the plugin into your extensions directory (dev install) |
| `make vsix` | package the plugin as `tangle/nw-<version>.vsix` |
| `make clean` | remove all build products (`tangle/`, `weave/`, `weave-md/`) |

Behind a mainland-China mirror, point npm somewhere reachable:

```sh
make deps NPMFLAGS=--registry=https://registry.npmmirror.com
```

## What is in the repo

```
book/            manuscript, grammar, implementation, reader and examples
bootstrap.py     the bootstrap port: first run and crosscheck reference
Makefile         hand-written meta layer: find sources, bootstrap once, forward
tangle/          products: sources, Makefile, examples/, editor/, build/nw
weave/           one page per essay plus contents, structure, source and references
weave-md/        products: Markdown, mirroring the book's directory layout
trace/           early discussions and drafts, outside the build
tests/           CLI, site and browser tests
```

Make changes in `book/`. The build regenerates `tangle/`, `weave/` and `weave-md/` from those sources.

[Appendix B](book/Appendix%20B/) contains the seven original examples. [Appendix E](book/Appendix%20E/) adds three runnable companions. The ioctl simulation runs in Linux userspace. GEMM needs CUDA and CUTLASS. Attention needs CUDA-enabled PyTorch and Triton.

## Reader

Chapter 5 covers [interactions](book/Chapter%205/reader.nw) and [styling](book/Chapter%205/appearance.nw). The [design file](assets/Neoweb.fig) contains five desktop frames and three mobile frames exported from rendered pages with OpenPencil. Text and navigation are editable. Illustrations, code listings and some controls use image layers.

Run `make web md && node tests/verify.cjs` to check anchors, Markdown navigation, source text and line origins. With `playwright-core` and the corresponding Chromium installed, run `node tests/browser.cjs` to check offline interactions, mobile layout and reading with JavaScript disabled.

## Editor plugin

```sh
make vsix                                                        # build the package
make ext                                                         # or: symlink it straight in
make ext VSCODE=$HOME/.vscode-server/extensions                  # remote/server install
```

The plugin only colours and completes; tangling and navigation belong to `tangle/build/nw` itself.

## License

GPL-3.0-or-later, see `LICENSE`.
