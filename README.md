# neoweb

Literate programming rebuilt for the age of AI: one `.nw` source, `tangle` for compilable code, `weave` for the page you are reading.

The book *is* the tool. Its source lives in `book/`, and the programs in its pages build `nw`. [Chapter 1](book/Chapter%201/1-history.nw) explores why writing and reviewing a program should happen in the same file. The [early discussions](trace/) are preserved alongside it.

**Maintenance is paused after v4.** Neoweb remains available as a standalone literate programming tool. Work on the environment for writing code with agents will continue in QF Code. The [closing essay of Chapter 1](book/Chapter%201/7-v4.nw) explains why.

**中文版：[README-zh.md](README-zh.md)**

![Neoweb reader and table of contents](assets/reader.png)

## Requirements

Ubuntu / Debian:

```sh
sudo apt-get install build-essential python3 git
```

macOS:

```sh
brew install python git
```

The `nw` binary uses only the C++17 standard library and POSIX sockets: no `libcmark-gfm`, `source-highlight`, or `graphviz` CLI is needed. Markdown (`markdown-it`), syntax colours (`highlight.js`), math (KaTeX) and DOT layout (inlined Graphviz WASM) all render in the browser.

The reader frontend is bundled offline with the vendored esbuild binary (`vendor/web/esbuild`, Linux x64) and sha512-verified npm tarballs under `vendor/web/` — no `npm install` or network access is required. On macOS or other architectures, point `ESBUILD` at your esbuild binary (e.g. `npm install -g esbuild` then `make ESBUILD=$(command -v esbuild)`).

## Quick start

```sh
git clone https://github.com/random25160765-collab/neoweb.git
cd neoweb
make              # expand tangle/, build tangle/build/nw
make web          # build the single-file reader weave/index.html
make serve        # serve http://localhost:8080/ and hot-update without reload on edits
```

`make` on a fresh clone is all you need. The hand-written `Makefile` at the repo root does exactly three things: find the sources, bootstrap `tangle/Makefile` with the Python port on first run, and forward every target. The real rules live in `tangle/Makefile`, which is itself a product of the book.

Open `weave/index.html` directly (about 10 MB with embedded Latin and Chinese fonts, self-contained). Share just this one HTML file. It opens straight into the Reader (book outline tree in the left sidebar). Alongside it are Docs (project knowledge indexes such as decisions and checklists, plus your bookmarks), Source (file tree and line provenance), and Structure (relation map with namespace tree sidebar). Full-text search (`Ctrl K`) and view presets all work offline.

The reader is a React app with client-side rendering, so **JavaScript must be enabled**. For plain-text review or archiving, `make md` writes the `weave-md/` mirror.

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
| `make test` | run bootstrap and integration tests covering project creation, the tutorial, C examples, knowledge references and structural diffs |
| `make web` | export structured book JSON and bundle it with the React reader into one `weave/index.html` |
| `make md` | export the same source as Markdown, mirroring the book's directory layout |
| `make serve` | one-command preview: `nw watch` writes `weave/index.html`, serves `http://localhost:8080/` (`Cache-Control: no-store`), and re-weaves on source edits; the app polls `/__version` and swaps data in place without reloading or losing position. Port in use: `make serve PORT=8081`; static mapping via `nw serve [dir]` |
| `make crosscheck` | compare independent Python and C++ outputs byte for byte in fresh directories |
| `make grammar` | generate the TextMate grammar for the editor |
| `make deps` | install the editor plugin's three Node packages only (reader frontend deps are vendored in `vendor/web/`) |
| `make ext` | symlink the plugin into your extensions directory (dev install) |
| `make vsix` | package the plugin as `tangle/nw-<version>.vsix` |
| `make clean` | remove all build products (`tangle/`, `weave/`, `weave-md/`) |

Behind a mainland-China mirror, point npm somewhere reachable:

```sh
make deps NPMFLAGS=--registry=https://registry.npmmirror.com
```

## Try v4 in this book

Run `make serve` or open `weave/index.html` after `make web`. In the 设计取舍 index, open 剥缩进. Follow the counterexample, the implementation and the link to the regression tests in Appendix A. The reader is read-only and stores viewing preferences locally.

The [book menu](book/menu.nw) declares the vocabulary, fields, relations and views. The [parser chapter](book/Chapter%203/3-parse.nw) uses the following form in the build. Notes and code can share a name.

```text
[[ Dedentation ]]<decision> @
area parsing;
Explain the choice in Markdown.
~@ -> << Dedentation >>= @
    // Implementation goes here.
~@
```

- `nw diff --text HEAD` compares the working tree with the last commit. Two directories or Git revisions also work. Omit `--text` for JSON.
- `nw tangle --check` checks direct instance counts with `uses` and the absence of directed paths with `independent`. Supply the book's source files as arguments. A knowledge-only manuscript can use `nw parse --ast` and `nw weave`.
- `nw weave --results runs.tsv --revision r42 -o site story.nw words.nw` imports existing test records. Each row contains revision, result, environment, target and an optional description, separated by tabs. See the [syntax chapter](book/Chapter%202/1-syntax.nw) for examples.

## What is in the repo

```
book/            manuscript, grammar, implementation, reader and examples
bootstrap.py     the bootstrap port: first run and crosscheck reference
Makefile         hand-written meta layer: find sources, bootstrap once, forward
vendor/web/      offline frontend build inputs: esbuild binary, sha512-locked tarballs, fonts, graphviz module
tangle/          products: sources, app/ (JSX/CSS), Makefile, examples/, editor/, build/nw
weave/           single-file reader index.html (styles, script and book data inlined)
weave-md/        products: Markdown, mirroring the book's directory layout
trace/           early discussions and drafts, outside the build
tests/           CLI, site and browser tests
```

Make changes in `book/`. The build regenerates `tangle/`, `weave/` and `weave-md/` from those sources.

[Appendix B](book/Appendix%20B/) contains the seven original examples. [Appendix E](book/Appendix%20E/) adds three runnable companions. The ioctl simulation runs in Linux userspace. GEMM needs CUDA and CUTLASS. Attention needs CUDA-enabled PyTorch and Triton.

## Reader

Chapter 5 covers [interactions](book/Chapter%205/reader.nw) and [styling](book/Chapter%205/appearance.nw). The [design file](assets/Neoweb.fig) contains five desktop frames and three mobile frames exported from rendered pages with OpenPencil. Text and navigation are editable. Illustrations, code listings and some controls use image layers.

Run `make web md && node tests/verify.cjs` to check payload line origins against `tangle/` and Markdown mirror links. With `playwright-core` and its Chromium installed, run `NODE_PATH=<dir-with-playwright-core> node tests/browser.cjs` to check offline interactions, view presets, math and DOT rendering, peek popovers, test-record escaping, mobile layout and `watch` live reload.

## Editor plugin

```sh
make vsix                                                        # build the package
make ext                                                         # or: symlink it straight in
make ext VSCODE=$HOME/.vscode-server/extensions                  # remote/server install
```

The plugin only colours and completes; tangling and navigation belong to `tangle/build/nw` itself.

## License

GPL-3.0-or-later, see `LICENSE`.
