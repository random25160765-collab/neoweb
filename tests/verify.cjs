// Offline consistency check for the book built by "make web md".
const fs = require('node:fs')
const os = require('node:os')
const assert = require('node:assert/strict')
const vm = require('node:vm')
const path = require('node:path')
const {execFileSync} = require('node:child_process')
const read = p => fs.readFileSync(p, 'utf8')
const lib = vm.runInNewContext(read('weave/library.js') + '\nlibrary')
const {pages, files, chunks} = lib
assert(Array.isArray(lib.notes) && Array.isArray(lib.views), 'library.notes/views must be arrays')
const html = new Map()
const catalogs = new Set(lib.views.flatMap(([,rules]) => rules
  .filter(([k,m]) => m === 'index' && lib.notes.some(n => n[2] === k))
  .map(([k]) => 'catalog.' + k + '.html')))
for (const name of ['index.html','graph.html','source.html','tree.html', ...catalogs, ...pages.map(p => p[1])]) {
  assert(!html.has(name), name)
  html.set(name,read('weave/' + name))
}
for (const [page, body] of html) {
  for (const [, url, id] of body.matchAll(/href="([^"#]*\.html|)(?:#([^"]+))?"/g)) {
    if (/^https?:/.test(url)) continue
    const target = html.get(url || page)
    assert(target, page + ' → ' + url)
    if (id) assert(target.includes('id="' + id + '"'), page + ' → ' + url + '#' + id)
  }
}
for (const [href] of lib.passages) {
  const [page,id] = href.split('#')
  assert(html.get(page).includes('id="' + id + '"'), href)
}
for (const [a,b,label,url] of lib.edges) {
  const count = lib.notes.length + chunks.length
  assert(a >= -1 && a < count && b >= 0 && b < count && label)
  if (url) {
    const [page,id] = url.split('#')
    assert(html.get(page).includes('id="' + id + '"'),url)
  }
}
for (const [i,[name,url,src,first,refs,text,todo,numbers]] of chunks.entries()) {
  const [page,id] = url.split('#')
  assert(html.get(page).includes('data-chunk="' + i + '" id="' + id + '"'),name)
  assert.equal(numbers.length, text.split('\n').length - 1,name)
  assert(read(src).split('\n')[first - 1].includes('>>='), name)
  for (const ref of refs) assert(chunks[ref], name)
}
let count = 0
for (const [name,roots,lines] of files) {
  assert(Array.isArray(lines), name)
  assert.equal(lines.map(l => l[2] + '\n').join(''),read('tangle/' + name),name)
  for (const [id,n,body] of lines) {
    if (!n) { assert.equal(body,''); continue }
    const c = chunks[id]
    const at = c[7].indexOf(n)
    assert(at >= 0, name + ' → ' + n)
    assert(body.endsWith(c[5].split('\n')[at]), name + ' → ' + c[2] + ':' + n)
    ++count
  }
}
const links = [...read('weave-md/index.md').matchAll(/\]\(<(.+?)>\)/g)]
assert.equal(links.length,pages.length)
for (const [,file] of links) {
  const page = path.join('weave-md',file)
  const footer = read(page).trimEnd().split('\n').pop()
  assert(footer.includes('[目录](<'),page)
  for (const [,url] of footer.matchAll(/\]\(<(.+?)>\)/g))
    assert(fs.existsSync(path.resolve(path.dirname(page),url)),page + ' → ' + url)
}
console.log(pages.length,'essays,', chunks.length,'chunks,',files.length,'files,',count,'traced lines')

// Knowledge fixture: built from the same nw binary in an isolated directory,
// checking notes/views library keys, single-body rendering and anchor round trips.
{
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'nw-verify-'))
  try {
    const nw = path.resolve('tangle/build/nw')
    const story = [
      '# 故事', '',
      'book kn @', ' essay story.nw;', ' essay words.nw;', '~@', '',
      'dir top @', ' file<c> visit;', '~@', '',
      'file<c> visit @', ' << 问候 >>', '~@', '',
      '见 [[问候]]，再提一次 *[[问候]]，块引用 [[words#^th1|定理卡]]，外部 [[外部页面]] 不动。', '',
    ].join('\n')
    const words = [
      '# 解释与词汇', '',
      'vocabulary 词 @', 'theorem 定理;', '~@',
      'view 精简 @', 'theorem fold;', '~@', '',
      '[[ 问候 ]] @', '问候的说明正文只出现一次。', '~@', '',
      '<< 问候 >>= @', '    puts("hello");', '~@', '',
      '[[ 问候 ]] -> << 问候 >>;', '',
      'relation supersedes 取代;', '',
      '[[ 新规则 ]] @', '新规则正文。', '~@',
      '[[ 旧规则 ]] @', '旧规则正文。', '~@',
      '[[ 新规则 ]] supersedes [[旧规则]];', '',
      '> [!theorem]- 折叠定理', '> 折叠定理的正文内容。', '^th1', '',
    ].join('\n')
    fs.writeFileSync(path.join(tmp, 'story.nw'), story)
    fs.writeFileSync(path.join(tmp, 'words.nw'), words)
    const run = args => execFileSync(nw, args, {cwd: tmp, encoding: 'utf8'})
    run(['tangle', '--check', 'words.nw', 'story.nw'])
    run(['tangle', '-o', 'out', 'words.nw', 'story.nw'])
    assert(fs.existsSync(path.join(tmp, 'out/visit.c')))
    run(['weave', '-o', 'site', 'words.nw', 'story.nw'])
    run(['weave', '-m', '-o', 'md', 'words.nw', 'story.nw'])

    const klib = vm.runInNewContext(fs.readFileSync(path.join(tmp, 'site/library.js'), 'utf8') + '\nlibrary')
    assert.equal(klib.notes.length, 4, 'four native notes')
    assert.equal(klib.notes[0][0], '问候')
    assert.equal(klib.notes[0][2], 'note')
    assert.equal(klib.notes[0][5], '问候的说明正文只出现一次。')
    assert.ok(klib.notes[0][4].includes('.html#n-'))
    assert.equal(klib.views.length, 1)
    assert.deepEqual(Array.from(klib.views[0][1], r => Array.from(r)), [['theorem', 'fold']])

    const pagesHtml = new Map()
    for (const f of fs.readdirSync(path.join(tmp, 'site'))) {
      if (f.endsWith('.html')) pagesHtml.set(f, fs.readFileSync(path.join(tmp, 'site', f), 'utf8'))
    }
    for (const [page, body] of pagesHtml) {
      for (const [, url, id] of body.matchAll(/href="([^"#]*\.html|)(?:#([^"]+))?"/g)) {
        if (/^https?:/.test(url)) continue
        const target = pagesHtml.get(url || page)
        assert(target, page + ' -> ' + url)
        if (id) assert(target.includes('id="' + id + '"'), page + ' -> ' + url + '#' + id)
      }
    }
    const allHtml = [...pagesHtml.values()].join('\n')
    assert.equal(allHtml.split('问候的说明正文只出现一次。').length - 1, 1, 'note body appears once')
    assert.equal(allHtml.split('折叠定理的正文内容。').length - 1, 1, 'callout body appears once')
    assert((pagesHtml.get('story.html').match(/class="kref kref-hard/g) || []).length >= 1)
    assert((pagesHtml.get('story.html').match(/class="kref kref-soft/g) || []).length >= 1)
    assert(pagesHtml.get('story.html').includes('<span class="kref-plain">外部页面</span>') ||
           !pagesHtml.get('story.html').includes('href="外部页面.html"'), 'external wiki link not hijacked')
    const wordsMd = fs.readFileSync(path.join(tmp, 'md/words.md'), 'utf8')
    assert.equal(wordsMd.split('问候的说明正文只出现一次。').length - 1, 1)
    for (const f of fs.readdirSync(path.join(tmp, 'md'))) {
      if (!f.endsWith('.md')) continue
      const text = fs.readFileSync(path.join(tmp, 'md', f), 'utf8')
      for (const [, link] of text.matchAll(/\]\(<([^>]+)>\)/g)) {
        assert(fs.existsSync(path.resolve(tmp, 'md', link)), f + ' -> ' + link)
      }
    }
  } finally {
    fs.rmSync(tmp, {recursive: true, force: true})
  }
}
