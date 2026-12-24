// End-to-end checks for the single-file React reader app (offline file://, hash routes, watch live reload).
// Run after `make web`: NODE_PATH=<dir-with-playwright-core> node tests/browser.cjs
const { chromium } = require('playwright-core')
const { pathToFileURL } = require('node:url')
const { readFileSync, writeFileSync, mkdtempSync, rmSync, mkdirSync } = require('node:fs')
const { execFileSync, spawn } = require('node:child_process')
const { tmpdir } = require('node:os')
const path = require('node:path')
const assert = require('node:assert/strict')

const NW = path.resolve('tangle/build/nw')
const APP_URL = pathToFileURL(path.resolve('weave/index.html')).href

function watchErrors(page) {
  const errors = []
  const external = []
  page.on('pageerror', e => errors.push('pageerror: ' + e.message))
  page.on('console', m => { if (m.type() === 'error') errors.push('console: ' + m.text()) })
  page.on('request', r => {
    const u = r.url()
    if ((u.startsWith('http://') || u.startsWith('https://')) &&
        !u.startsWith('http://localhost:') && !u.startsWith('http://127.0.0.1:')) external.push(u)
  })
  return { errors, external }
}

async function checkBook(browser) {
  const page = await browser.newPage({ viewport: { width: 1440, height: 945 }, offline: true })
  page.setDefaultTimeout(10000)
  const { errors, external } = watchErrors(page)

  await page.goto(APP_URL)
  await page.waitForSelector('.reader-main .essay-title')
  assert.deepEqual(await page.locator('nav.tabs [data-tab]').allTextContents().then(a => a.map(s => s.trim())), ['阅读', '文档', '源码', '结构'])
  assert.equal(await page.locator('nav.tabs [data-tab="library"]').count(), 0)
  assert.equal(await page.locator('.reader-main h1').count(), 1, 'default page is reader with single h1')

  // Reader TOC tree collapse / expand.
  assert((await page.locator('.toc-side .ft-leaf:visible').count()) > 5)
  const firstBranch = page.locator('.toc-side .ft-branch').first()
  await firstBranch.click()
  assert.equal(await firstBranch.getAttribute('aria-expanded'), 'false')
  await firstBranch.click()
  assert.equal(await firstBranch.getAttribute('aria-expanded'), 'true')

  // Theme persists across reload.
  await page.click('.theme-btn')
  assert.equal(await page.locator('html').getAttribute('data-theme'), 'dark')
  await page.reload()
  assert.equal(await page.locator('html').getAttribute('data-theme'), 'dark')
  await page.click('.theme-btn')
  assert.equal(await page.locator('html').getAttribute('data-theme'), 'light')

  // Topbar tab switch to Docs stays SPA (no reload).
  await page.evaluate(() => { window.__stay = 77 })
  await page.click('nav.tabs [data-tab="docs"]')
  await page.waitForSelector('.docs-layout')
  assert.equal(await page.evaluate(() => window.__stay), 77, 'SPA navigation must not reload page')

  // Views on a rich essay: presets, per-type override, persistence and reset.
  await page.evaluate(() => { location.hash = '#/read/3-parse' })
  await page.waitForSelector('.view-bar')
  assert.equal(await page.locator('.view-select').inputValue(), '')
  await page.selectOption('.view-select', '0')
  assert((await page.locator('.chunk-card .fold-btn[aria-expanded="false"]').count()) > 0, 'preset folds chunks')
  await page.click('.preferences summary')
  await page.selectOption('.preferences select[data-type="chunk"]', 'show')
  assert.equal(await page.locator('.chunk-card .fold-btn[aria-expanded="false"]').count(), 0)
  await page.reload()
  await page.waitForSelector('.view-bar')
  assert.equal(await page.inputValue('.view-select'), '0')
  assert.equal(await page.locator('.chunk-card .fold-btn[aria-expanded="false"]').count(), 0)
  await page.click('.reset-view')
  assert.equal(await page.inputValue('.view-select'), '')

  // Bookmarks live in Docs sidebar; Docs category, legacy #/index and #/library aliases work.
  await page.locator('.chunk-card .bookmark-btn').first().click()
  await page.click('nav.tabs [data-tab="docs"]')
  await page.waitForSelector('.docs-side .doc-bm')
  assert((await page.locator('.docs-side .doc-bm').count()) >= 1)
  assert((await page.locator('.docs-side .doc-cat').count()) >= 1)
  const firstType = await page.locator('.docs-side .doc-cat').first().getAttribute('data-index-type')
  assert.equal(await page.locator('.task-panel[data-index-type="' + firstType + '"]').count(), 1)
  await page.evaluate(t => { location.hash = '#/index/' + encodeURIComponent(t) }, firstType)
  await page.waitForFunction(t => document.querySelector('.task-panel')?.getAttribute('data-index-type') === t, firstType)
  assert.equal(await page.getAttribute('nav.tabs [data-tab="docs"]', 'aria-current'), 'page')
  await page.evaluate(() => { location.hash = '#/library' })
  await page.waitForSelector('.reader-main .essay-title')
  assert.equal(await page.getAttribute('nav.tabs [data-tab="read"]', 'aria-current'), 'page')

  // Search Ctrl+K -> Enter navigates and highlights a passage anchor.
  await page.keyboard.press('Control+k')
  await page.waitForSelector('.search-modal[open]')
  await page.fill('.search-form input', '剥缩进')
  await page.keyboard.press('Enter')
  await page.waitForURL(u => u.hash.startsWith('#/read/') && u.hash.includes('at='))
  await page.waitForFunction(() => document.querySelectorAll('.flash').length >= 1)

  // Prose citation links jump across essays to note/chunk targets.
  await page.evaluate(() => { location.hash = '#/read/7-v4' })
  await page.waitForSelector('.prose-piece a.kref')
  const krefCount = await page.locator('.reader-main a.kref').count()
  assert(krefCount >= 1, 'prose has wiki citations rendered as links')
  assert.match(await page.locator('.prose-piece a.kref').first().getAttribute('href'), /^#\/read\//)

  // Reader sidebar TOC is a collapsible tree.
  await page.evaluate(() => { location.hash = '#/read/3-parse' })
  await page.waitForSelector('.toc-side .ft-branch')
  const tocBranch = page.locator('.toc-side .ft-branch').first()
  assert.equal(await tocBranch.getAttribute('aria-expanded'), 'true')
  await tocBranch.click()
  assert.equal(await tocBranch.getAttribute('aria-expanded'), 'false')
  await tocBranch.click()
  assert.equal(await tocBranch.getAttribute('aria-expanded'), 'true')

  // Source scene: directory tree, exact file text, copy, line selection and trace back.
  await page.click('nav.tabs [data-tab="source"]')
  await page.waitForSelector('.src-pane')
  assert((await page.locator('.src-side .ft-branch').count()) >= 2, 'file sidebar is a directory tree')
  const exDir = page.locator('.src-side button.ft-branch:has(.ft-label:text-is("examples"))')
  await exDir.click()
  assert.equal(await exDir.getAttribute('aria-expanded'), 'false')
  assert.equal(await page.locator('.src-link[data-file="examples/fragment.c"]').count(), 0)
  await exDir.click()
  assert.equal(await exDir.getAttribute('aria-expanded'), 'true')
  await page.fill('.src-filter input', 'examples/fragment.c')
  assert.equal(await page.locator('.src-link:visible').count(), 1)
  await page.click('.src-link[data-file="examples/fragment.c"]')
  await page.waitForSelector('.src-pane h1:text-is("examples/fragment.c")')
  const expected = readFileSync('tangle/examples/fragment.c', 'utf8')
  assert.equal((await page.locator('.src-row code').allTextContents()).join('\n') + '\n', expected)
  await page.evaluate(() => Object.defineProperty(navigator, 'clipboard', {
    value: { writeText: async text => { window.copied = text } },
  }))
  await page.click('.copy-btn')
  assert.equal(await page.evaluate(() => window.copied), expected)
  const rules = page.locator('.src-row').filter({ hasText: 'print_rule();' })
  assert((await rules.count()) >= 2)
  await rules.last().locator('.num').click()
  await page.waitForSelector('.src-row.lit')
  assert((await page.locator('.src-trace-bar').count()) === 1)
  await page.locator('.src-row.lit .origin').first().click()
  await page.waitForURL(u => u.hash.startsWith('#/read/') && u.hash.includes('line='))
  await page.waitForSelector('.code-row.traced')
  assert.match(await page.textContent('.code-body .trace'), /fragment\.nw · 第 \d+ 行/)

  // Structure merged into Graph: 4 tabs, namespace sidebar mode, #/structure alias.
  assert.equal(await page.locator('nav.tabs [data-tab]').count(), 4)
  assert.equal(await page.locator('nav.tabs [data-tab="structure"]').count(), 0)
  await page.evaluate(() => { location.hash = '#/structure' })
  await page.waitForSelector('.map-board')
  await page.waitForSelector('.graph-side .ns-tree')
  assert.equal(await page.getAttribute('nav.tabs [data-tab="graph"]', 'aria-current'), 'page')
  await page.fill('.graph-side input[aria-label="筛选命名空间或块"]', '剥缩进')
  assert((await page.locator('.ns-leaf:visible').count()) >= 1)
  await page.locator('.ns-leaf .ft-leaf').first().click()
  await page.waitForURL(u => u.hash.startsWith('#/graph?node='))
  assert(await page.locator('.graph-side .ns-tree').isVisible())
  await page.fill('.graph-side input[aria-label="筛选命名空间或块"]', '')
  await page.click('.graph-side button[aria-label="全部收起"]')
  assert((await page.locator('.ns-tree .ft-branch[aria-expanded="false"]').count()) > 0)
  await page.click('.graph-side button[aria-label="全部展开"]')
  assert.equal(await page.locator('.ns-tree .ft-branch[aria-expanded="false"]').count(), 0)

  // Graph scene: three columns, bezier paths, node switch and filters.
  await page.waitForSelector('.map-board')
  await page.waitForFunction(() => document.querySelectorAll('.map-edge').length >= 1)
  const beforeKey = await page.locator('.map-center').getAttribute('data-node-key')
  const neighbor = page.locator('.map-col.inputs .map-node, .map-col.outputs .map-node').first()
  if (await neighbor.count()) {
    await neighbor.click()
    await page.waitForFunction(k => document.querySelector('.map-center')?.getAttribute('data-node-key') !== k, beforeKey)
  }
  await page.selectOption('.graph-filter', 'knowledge')
  await page.selectOption('.graph-filter', 'code')
  await page.selectOption('.graph-filter', 'all')
  assert.equal(await page.locator('.graph-detail .note-card, .graph-detail .chunk-card').count(), 1)

  // Mobile 390px: no horizontal overflow on any scene, drawer opens.
  await page.setViewportSize({ width: 390, height: 844 })
  for (const h of ['#/docs', '#/read/3-parse', '#/source', '#/structure', '#/graph']) {
    await page.evaluate(hash => { location.hash = hash }, h)
    await page.waitForTimeout(250)
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1)
    assert.equal(overflow, false, 'mobile overflow at ' + h)
  }
  await page.evaluate(() => { location.hash = '#/read/3-parse' })
  await page.waitForSelector('.drawer-btn')
  await page.click('.drawer-btn')
  assert(await page.locator('.toc-side.open').isVisible())

  assert.deepEqual(external, [], 'offline app made external requests')
  assert.deepEqual(errors, [], 'console/page errors in book app')
  await page.close()
  console.log('Book app offline scenes, search, views, source trace, mobile layout passed')
}

async function checkKnowledgeApp(browser) {
  const tmp = mkdtempSync(path.join(tmpdir(), 'nw-browser-'))
  try {
    writeFileSync(path.join(tmp, 'story.nw'), [
      '# 故事', '',
      'book kn @', ' essay story.nw;', ' essay words.nw;', '~@', '',
      'dir top @', ' file<c> visit;', '~@', '',
      'file<c> visit @', ' << 问候 >>', '~@', '',
      '见 [[问候]]，再提一次 *[[问候]]，也点 [[默认收起定理]]。能量 $E=mc^2$。', '',
      '```dot', 'digraph G { alpha -> beta; }', '```', '',
    ].join('\n'))
    writeFileSync(path.join(tmp, 'words.nw'), [
      '# 解释与工单', '',
      'vocabulary 词 @', 'theorem 定理;', '~@',
      'field status 进度;', 'relation checks 核验;', 'relation verifies 验证;',
      'view 精简定理 @', 'theorem fold;', 'task index;', '~@',
      'view 对读 @', 'theorem show;', 'chunk fold;', 'prose summary;', '~@', '',
      '拾取这一段可靠的线索。', '',
      '[[ 问候 ]] @', '问候的完整解释在这里。', '~@', '',
      '<< 问候 >>= @', '    puts("hello");', '~@', '',
      '[[ 问候 ]] -> << 问候 >>;', '',
      '> [!theorem]- 默认收起定理', '> 默认收起定理的正文。', '^th1', '',
      '[[问候]] checks [[#^th1]];', '',
      '> [!task] 补边界用例', '> status open;', '> - [ ] 写边界断言', '> - [x] 想好用例名', '',
      '> [!task] 已完成工单', '> status done;', '> - [x] 写好实现', '^task-done', '',
      '> [!task] 无清单说明', '> status open;', '> 只是设计说明，没有任务勾选。', '',
    ].join('\n'))
    writeFileSync(path.join(tmp, 'run.tsv'), [
      'r1\tpass\tlinux\t[[问候]]\t旧版记录',
      'r2\tpass\tmac\t<< 问候 >>\tprior',
      'r2\tfail\tmac\t<<问候>>\t</script><script>window.__xss=1</script>',
      'r2\tskip\twin\t<<问候>>',
      '',
    ].join('\n'))
    execFileSync(NW, ['weave', '-o', 'site', 'story.nw', 'words.nw', '--results', 'run.tsv', '--revision', 'r2'],
      { cwd: tmp, stdio: 'pipe' })
    const url = pathToFileURL(path.join(tmp, 'site/index.html')).href
    const page = await browser.newPage({ viewport: { width: 1360, height: 900 }, offline: true })
    page.setDefaultTimeout(10000)
    const { errors, external } = watchErrors(page)

    await page.goto(url)
    await page.waitForSelector('.reader-main .essay-title')
    // Docs tab manages project indexes; task catalog filters work.
    await page.click('nav.tabs [data-tab="docs"]')
    await page.waitForSelector('.docs-layout')
    await page.click('.doc-cat[data-index-type="task"]')
    await page.waitForSelector('.task-panel[data-index-type="task"]')
    assert.equal(await page.locator('.task-item:visible').count(), 3)
    assert((await page.locator('.task-item[data-task-done="unknown"]').count()) === 1)
    await page.click('.task-filter')
    assert.equal(await page.locator('.task-item:visible').count(), 1)
    assert.equal(await page.locator('.task-item:visible').getAttribute('data-task-done'), '0')
    await page.click('.task-filter')
    await page.selectOption('select[aria-label="进度"]', 'done')
    assert.equal(await page.locator('.task-item:visible').count(), 1)
    assert.match(await page.textContent('.task-item:visible'), /已完成工单/)
    await page.selectOption('select[aria-label="进度"]', '')

    // Story page: citations not eaten by emphasis, KaTeX, Graphviz dot SVG.
    await page.evaluate(() => {
      const d = JSON.parse(document.getElementById('nw-data').textContent)
      const s = d.essays.find(e => e.path === 'story.nw').slug
      location.hash = '#/read/' + s
    })
    await page.waitForSelector('a.kref-hard')
    assert((await page.locator('a.kref-soft').count()) >= 1)
    assert.equal(await page.locator('.prose-piece em').filter({ hasText: '问候' }).count(), 0, '*[[ ]] not eaten by emphasis')
    assert((await page.locator('.katex').count()) >= 1, 'KaTeX rendered math')
    await page.waitForSelector('.diagram svg', { timeout: 15000 })
    assert.equal(await page.locator('.prose-piece em', { hasText: '问候' }).count(), 0)

    // Test records rendered from JSON data as plain text: XSS detail never creates script elements.
    await page.evaluate(() => {
      const d = JSON.parse(document.getElementById('nw-data').textContent)
      const s = d.essays.find(e => e.path === 'words.nw').slug
      location.hash = '#/read/' + s
    })
    await page.waitForSelector('.note-card')
    await page.waitForSelector('.test-record[data-state="fail"]')
    assert((await page.locator('.test-record[data-state="skip"]').count()) >= 1)
    const recText = (await page.locator('.test-record').allTextContents()).join('\n')
    assert(recText.includes('<script>window.__xss=1</script>'), 'XSS payload shown as literal text')
    assert.equal(await page.evaluate(() => window.__xss), undefined)
    assert.equal(await page.locator('script').count(), 2, 'only inline data script and bundle script exist')
    assert(recText.includes('本版'))

    // Peek popup: open -> 回到原段 -> Escape -> 打开完整位置.
    const firstCite = page.locator('.note-card a.kref-note').first()
    // Use a prose-level or note-level link to 问候 from story page for clean target.
    await page.evaluate(() => {
      const d = JSON.parse(document.getElementById('nw-data').textContent)
      const s = d.essays.find(e => e.path === 'story.nw').slug
      location.hash = '#/read/' + s
    })
    await page.waitForSelector('.prose-piece a.kref-note')
    const anchor = page.locator('.prose-piece a.kref-note').first()
    await anchor.click()
    await page.waitForSelector('#peek')
    assert((await page.textContent('#peek .peek-body')).includes('问候的完整解释在这里'))
    await page.click('#peek .peek-back')
    assert.equal(await page.locator('#peek').count(), 0)
    assert(await anchor.evaluate(el => document.activeElement === el || el.classList.contains('ref-flash')))

    await anchor.click()
    await page.waitForSelector('#peek')
    await page.keyboard.press('Escape')
    assert.equal(await page.locator('#peek').count(), 0)

    await anchor.click()
    await page.waitForSelector('#peek')
    await page.click('#peek .peek-open')
    await page.waitForURL(u => u.hash.startsWith('#/read/') && u.hash.includes('at=n-'))
    assert.equal(await page.locator('#peek').count(), 0)
    await page.waitForTimeout(200)

    // Preset 对读: chunk fold + prose summary, then override chunk show and persist, then reset.
    await page.selectOption('.view-select', { label: '对读' })
    assert((await page.locator('.chunk-card .fold-btn[aria-expanded="false"]').count()) > 0)
    assert((await page.locator('.reading-summary:visible').filter({ hasText: '可靠的线索' }).count()) >= 1)
    await page.click('.preferences summary')
    await page.selectOption('.preferences select[data-type="chunk"]', 'show')
    assert((await page.locator('.chunk-card .code-body').count()) > 0)
    await page.reload()
    await page.waitForSelector('.view-bar')
    assert.equal(await page.inputValue('.preferences select[data-type="chunk"]'), 'show')
    assert((await page.locator('.chunk-card .code-body').count()) > 0)
    await page.click('.reset-view')
    assert.equal(await page.inputValue('.view-select'), '')

    // Deep link to folded Callout anchor expands it.
    await page.evaluate(() => {
      const d = JSON.parse(document.getElementById('nw-data').textContent)
      const s = d.essays.find(e => e.path === 'words.nw').slug
      location.hash = '#/read/' + s + '?at=block-th1'
    })
    await page.waitForFunction(() =>
      document.querySelector('[data-note-id="th1"] .note-toggle')?.getAttribute('aria-expanded') === 'true')

    // Knowledge graph via card button: note & chunk linked by relations.
    await page.locator('[data-note-id="th1"] .note-graph').click()
    await page.waitForURL(u => u.hash.startsWith('#/graph'))
    await page.waitForSelector('.map-board .map-node')
    await page.selectOption('.graph-filter', 'all')

    // Mobile layout on fixture too.
    await page.setViewportSize({ width: 390, height: 844 })
    await page.evaluate(() => { location.hash = '#/docs' })
    await page.waitForSelector('.docs-layout .task-panel')
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1), false)
    assert.deepEqual(external, [])
    assert.deepEqual(errors, [])
    await page.close()

    // Pure knowledge mini book without view rules: view bar must be absent, note graph works.
    const dir2 = mkdtempSync(path.join(tmpdir(), 'nw-tiny-'))
    try {
      writeFileSync(path.join(dir2, 'tiny.nw'),
        ['# 小书', 'book tiny @', 'essay tiny.nw;', '~@', '', '[[甲]]<term> @', '见 [[乙]]。', '~@', '', '[[乙]] @', '另一条。', '~@', ''].join('\n'))
      execFileSync(NW, ['weave', '-o', 'out', 'tiny.nw'], { cwd: dir2, stdio: 'pipe' })
      const p2 = await browser.newPage({ viewport: { width: 1200, height: 800 }, offline: true })
      p2.setDefaultTimeout(8000)
      const tErr = []
      p2.on('pageerror', e => tErr.push(e.message))
      await p2.goto(pathToFileURL(path.join(dir2, 'out/index.html')).href)
      await p2.evaluate(() => { location.hash = '#/read/tiny' })
      await p2.waitForSelector('.note-card')
      assert.equal(await p2.locator('.view-bar').count(), 0, 'no view-bar when book declares no views')
      await p2.locator('.note-toggle').first().click()
      assert.equal(await p2.locator('.note-toggle[aria-expanded="false"]').count(), 1)
      await p2.locator('.note-graph').first().click()
      await p2.waitForSelector('.map-center')
      const outLink = p2.locator('.map-col.outputs .map-node').filter({ hasText: '乙' }).first()
      assert(await outLink.count() >= 1)
      await outLink.click()
      await p2.waitForFunction(() => document.querySelector('.map-center')?.textContent.includes('乙'))
      assert.deepEqual(tErr, [])
      await p2.close()
    } finally {
      rmSync(dir2, { recursive: true, force: true })
    }

    console.log('Knowledge app cites, math, dot SVG, records/XSS, peek, views, index filters, graph checks passed')
  } finally {
    rmSync(tmp, { recursive: true, force: true })
  }
}

async function checkWatchLiveReload(browser) {
  const tmp = mkdtempSync(path.join(tmpdir(), 'nw-watch-app-'))
  let proc = null
  try {
    mkdirSync(path.join(tmp, 'book'))
    writeFileSync(path.join(tmp, 'book/book.nw'), 'book demo @\n essay book/a.nw;\n~@\n')
    writeFileSync(path.join(tmp, 'book/a.nw'), '# A篇\n初版正文段落。\n')
    const freePort = await new Promise(resolve => {
      const net = require('node:net')
      const srv = net.createServer()
      srv.listen(0, '127.0.0.1', () => { const p = srv.address().port; srv.close(() => resolve(p)) })
    })
    proc = spawn(NW, ['watch', '-p', String(freePort)], { cwd: tmp, stdio: ['ignore', 'pipe', 'pipe'] })
    let log = ''
    proc.stdout.on('data', d => { log += d.toString() })
    proc.stderr.on('data', d => { log += d.toString() })
    const deadline = Date.now() + 10000
    while (!log.includes('http://localhost:') && Date.now() < deadline)
      await new Promise(r => setTimeout(r, 50))
    assert(log.includes('http://localhost:'), 'watch did not start: ' + log)

    const page = await browser.newPage({ viewport: { width: 1280, height: 820 } })
    page.setDefaultTimeout(12000)
    const errs = []
    page.on('pageerror', e => errs.push(e.message))
    await page.goto(`http://localhost:${freePort}/`)
    await page.evaluate(() => { location.hash = '#/read/a' })
    await page.waitForSelector('.essay-title:text-is("A篇")')
    assert((await page.textContent('.reader-main')).includes('初版正文段落'))
    await page.evaluate(() => { window.__hotMark = 42 })

    writeFileSync(path.join(tmp, 'book/a.nw'), '# A篇\n热更新后的二版正文。\n')
    await page.waitForFunction(() => document.querySelector('.reader-main')?.textContent.includes('热更新后的二版正文'),
      null, { timeout: 12000 })
    assert.equal(await page.evaluate(() => location.hash), '#/read/a', 'hash preserved across live reload')
    assert.equal(await page.evaluate(() => window.__hotMark), 42, 'window state preserved (no full reload)')
    assert.deepEqual(errs, [])
    await page.close()
    console.log('watch HTTP live reload updated data in place without page reload')
  } finally {
    if (proc && proc.exitCode === null) {
      proc.kill('SIGTERM')
      await new Promise(r => { proc.on('exit', r); setTimeout(r, 2000) })
    }
    rmSync(tmp, { recursive: true, force: true })
  }
}

;(async () => {
  const browser = await chromium.launch()
  try {
    await checkBook(browser)
    await checkKnowledgeApp(browser)
    await checkWatchLiveReload(browser)
  } finally {
    await browser.close()
  }
})().catch(e => { console.error(e); process.exitCode = 1 })
