// Offline consistency check for the single-file reader and markdown mirror built by "make web md".
const fs = require('node:fs')
const os = require('node:os')
const assert = require('node:assert/strict')
const path = require('node:path')
const { execFileSync } = require('node:child_process')
const read = p => fs.readFileSync(p, 'utf8')

function extractPayload(html, label) {
  assert(html.includes('<style>'), label + ': missing inline style')
  assert(html.includes('id="root"'), label + ': missing root')
  assert(!/<script[^>]\ssrc=/.test(html), label + ': script must be inlined')
  assert(!/<link[^>]+rel="stylesheet"/.test(html), label + ': stylesheet must be inlined')
  const m = /<script id="nw-data" type="application\/json">([\s\S]*?)<\/script>/.exec(html)
  assert(m, label + ': missing #nw-data payload')
  return JSON.parse(m[1])
}

const html = read('weave/index.html')
const data = extractPayload(html, 'book')
const { pages, files, chunks, notes, cites } = data
assert(pages.length === data.essays.length && pages.length > 0)
assert.equal(new Set(pages.map(p => p.slug)).size, pages.length, 'essay slugs unique')
assert(Array.isArray(notes) && Array.isArray(data.views))

for (const [i, c] of chunks.entries()) {
  assert.equal(c.id, i, 'chunk id matches index')
  const srcLines = read(c.file).split('\n')
  assert(srcLines[c.line - 1].includes('>>='), c.name + ' header line matches source')
  for (const l of c.lines) {
    if (l.kind === 'inst') assert(l.target >= -1 && l.target < chunks.length, c.name + ' inst target bounds')
  }
}
for (const [i, ct] of cites.entries()) {
  assert.equal(ct.id, i, 'cite id matches index')
  if (ct.resolved >= 0) {
    const bound = ct.targetKind === 'note' ? notes.length : chunks.length
    assert(ct.resolved < bound, 'cite resolved target bounds')
  }
}

let traced = 0
for (const f of files) {
  assert(Array.isArray(f.lines) && !f.error, f.name)
  assert.equal(f.lines.map(l => l[2] + '\n').join(''), read('tangle/' + f.name), f.name + ' disk content matches')
  for (const [cid, n, body] of f.lines) {
    if (!n) { assert.equal(body, ''); continue }
    const c = chunks[cid]
    assert(c, f.name + ' chunk exists')
    const line = c.lines.find(l => l.no === n)
    assert(line, f.name + ' → ' + c.name + ':' + n)
    assert(body.endsWith(line.text), f.name + ' → ' + c.name + ':' + n)
    traced++
  }
}

const indexMd = read('weave-md/index.md')
const links = [...indexMd.matchAll(/\]\(<(.+?)>\)/g)]
assert.equal(links.length, pages.length)
for (const [, file] of links) {
  const page = path.join('weave-md', file)
  const footer = read(page).trimEnd().split('\n').pop()
  assert(footer.includes('[目录](<'), page)
  for (const [, url] of footer.matchAll(/\]\(<(.+?)>\)/g))
    assert(fs.existsSync(path.resolve(path.dirname(page), url)), page + ' → ' + url)
}
console.log(pages.length, 'essays,', chunks.length, 'chunks,', files.length, 'files,', traced, 'traced lines in single-file reader')

// Knowledge fixture: verify payload data & markdown mirror from an isolated nw weave.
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
    const run = args => execFileSync(nw, args, { cwd: tmp, encoding: 'utf8' })
    run(['tangle', '--check', 'words.nw', 'story.nw'])
    run(['weave', '-o', 'site', 'words.nw', 'story.nw'])
    run(['weave', '-m', '-o', 'md', 'words.nw', 'story.nw'])

    const siteHtml = fs.readFileSync(path.join(tmp, 'site/index.html'), 'utf8')
    const k = extractPayload(siteHtml, 'knowledge fixture')
    assert.equal(k.notes.length, 4)
    assert.equal(k.notes[0].name, '问候')
    assert.equal(k.notes[0].type, 'note')
    assert.equal(k.notes[0].text, '问候的说明正文只出现一次。')
    assert(k.notes[0].anchor && k.notes[0].essaySlug)
    assert.equal(k.views.length, 1)
    assert.deepEqual(k.views[0].rules, [{ key: 'theorem', mode: 'fold' }])
    assert.equal(k.notes.filter(n => n.text.includes('问候的说明正文只出现一次。')).length, 1)
    assert.equal(k.notes.filter(n => n.text.includes('折叠定理的正文内容。')).length, 1)
    const storyCites = k.cites.filter(c => c.file === 'story.nw')
    assert(storyCites.some(c => c.kind === 'hard' && c.resolved >= 0))
    assert(storyCites.some(c => c.kind === 'soft' && c.resolved >= 0))
    assert(storyCites.find(c => c.target === '外部页面').resolved === -1)

    const wordsMd = read(path.join(tmp, 'md/words.md'))
    assert.equal(wordsMd.split('问候的说明正文只出现一次。').length - 1, 1)
    for (const f of fs.readdirSync(path.join(tmp, 'md'))) {
      if (!f.endsWith('.md')) continue
      const text = read(path.join(tmp, 'md', f))
      for (const [, link] of text.matchAll(/\]\(<([^>]+)>\)/g)) {
        assert(fs.existsSync(path.resolve(tmp, 'md', link)), f + ' -> ' + link)
      }
    }
  } finally {
    fs.rmSync(tmp, { recursive: true, force: true })
  }
}
