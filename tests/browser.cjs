// Run after make web with playwright-core and its Chromium installed.
const { chromium } = require('playwright-core')
const { pathToFileURL } = require('node:url')
const { readFileSync, writeFileSync, mkdtempSync, rmSync } = require('node:fs')
const { execFileSync } = require('node:child_process')
const { tmpdir } = require('node:os')
const path = require('node:path')
const assert = require('node:assert/strict')

async function check(browser) {
  const page = await browser.newPage({viewport:{width:1440,height:945},offline:true})
  page.setDefaultTimeout(5000)
  const errors = []
  page.on('pageerror', e => errors.push(e.message))
  page.on('requestfailed', r => errors.push(r.url()))
  const open = name => page.goto(pathToFileURL('weave/' + name + '.html').href)
  await open('index')
  const urls = await page.locator('a.chapter').evaluateAll(as => as.map(a => a.href))
  assert(urls.length > 0)
  urls.push(...await page.locator('.inventory a[href^="catalog."]').evaluateAll(as => as.map(a => a.href)))
  await page.click('#compact')
  assert.equal(await page.locator('.chapter:visible').count(),0)
  await page.click('#compact')
  await page.click('#theme')
  await page.click('#start')
  await page.waitForSelector('.meta')
  assert.equal(await page.locator('html').getAttribute('data-theme'),'dark')
  await page.click('#theme')
  await page.keyboard.press('Control+k')
  await page.fill('dialog input','fragment::rule')
  await page.keyboard.press('Enter')
  await page.waitForURL(/fragment\.html#c-/)
  await page.click('figure:target .tree')
  await page.waitForSelector('.board .inputs a')
  await page.click('.inputs a')
  await page.waitForSelector('.outputs a')
  await page.click('nav [data-tab=source]')
  await page.fill('aside input','fragment')
  await page.click('aside a:visible')
  await page.waitForSelector('h1:has-text("fragment.c")')
  const expected = readFileSync('tangle/examples/fragment.c','utf8')
  assert.equal((await page.locator('.row code').allTextContents()).join('\n') + '\n', expected)
  await page.evaluate(() => Object.defineProperty(navigator,'clipboard',{
    value:{writeText: async text => window.copied = text}}))
  await page.click('.sourceTop button')
  assert.equal(await page.evaluate(() => window.copied), expected)
  const rules = page.locator('.row').filter({hasText:'print_rule();'})
  assert.equal(await rules.count(),2)
  await rules.last().locator('.num').click()
  await page.waitForSelector('.row.lit')
  await page.click('.lit .origin')
  await page.waitForSelector('.traced')
  assert.match(await page.textContent('.trace'),/fragment\.nw · 第 \d+ 行/)
  assert.equal(await page.locator('.traced code').textContent(),'print_rule();\n')
  assert.match(await page.locator('.traced').evaluate(p => getComputedStyle(p).backgroundImage), /gradient/)
  await open('tree')
  await page.fill('.treeTools input','fragment::rule')
  assert.equal(await page.locator('li[id^=q-]:visible').count(),1)
  await page.fill('.treeTools input','')
  await page.click('.treeTools button:last-child')
  assert.equal(await page.locator('details[open]').count(),0)
  await page.click('.treeTools button:first-of-type')
  await page.click('[data-path="examples/fragment.c"] + a')
  await page.waitForSelector('h1:has-text("fragment.c")')
  await open('3-parse')
  const more = page.locator('.more').first()
  const figure = more.locator('..')
  await figure.locator('figcaption button').last().click()
  assert(await more.isHidden())
  await figure.locator('figcaption button').last().click()
  const initial = await page.locator('.more').count()
  await more.click()
  assert.equal(await page.locator('.more').count(),initial-1)
  await page.setViewportSize({width:390,height:844})
  await page.click('.drawer')
  await page.waitForSelector('aside.open')
  await page.keyboard.press('Escape')
  for (const name of ['index','source','tree','graph']) urls.push(pathToFileURL('weave/' + name + '.html').href)
  for (const url of urls) {
    await page.goto(url)
    const issues = await page.evaluate(() => {
      const problems = []
      if (document.body.scrollWidth > innerWidth) problems.push('horizontal overflow')
      for (const fig of document.querySelectorAll('figure.chunk')) {
        const chunk = library.chunks[fig.dataset.chunk]
        if (fig.querySelector('pre code').textContent !== chunk[5]) problems.push(chunk[0])
      }
      return problems
    })
    if (issues.length) errors.push({url,issues})
  }
  assert.deepEqual(errors,[])
  const staticPage = await browser.newPage({javaScriptEnabled:false,offline:true})
  await staticPage.goto(urls[0])
  assert(await staticPage.locator('main h1').isVisible())
  assert(await staticPage.locator('.pager a').count())
  console.log('Offline navigation and mobile layout passed on',urls.length,'pages')
}

async function checkKnowledge(browser) {
  const tmp = mkdtempSync(path.join(tmpdir(), 'nw-browser-'))
  try {
    const nw = path.resolve('tangle/build/nw')
    writeFileSync(path.join(tmp, 'story.nw'), [
      '# 故事', '',
      'book kn @', ' essay story.nw;', ' essay words.nw;', '~@', '',
      'dir top @', ' file<c> visit;', '~@', '',
      'file<c> visit @', ' << 问候 >>', '~@', '',
      '见 [[问候]]，再提一次 *[[问候]]，也点 [[默认收起定理]] 与 [[words#^th1|定理块]]。', '',
    ].join('\n'))
    writeFileSync(path.join(tmp, 'words.nw'), [
      '# 解释与工单', '',
      'vocabulary 词 @', 'theorem 定理;', '~@',
      'view 精简定理 @', 'theorem fold;', '~@', '',
      'field status 进度;', 'relation checks 核验;',
      'view 对读 @', 'theorem show;', 'chunk fold;', 'prose summary;', 'task index;', '~@', '',
      '拾取这一段可靠的线索。', '',
      '[[ 问候 ]] @', '问候的完整解释在这里。', '~@', '',
      '<< 问候 >>= @', '    puts("hello");', '~@', '',
      '[[ 问候 ]] -> << 问候 >>;', '',
      '> [!theorem]- 默认收起定理', '> 默认收起定理的正文。', '^th1', '',
      '[[问候]] checks [[#^th1]];', '',
      '> [!task] 补边界用例', '> status open;', '> - [ ] 写边界断言', '> - [x] 想好用例名', '',
      '> [!task] 已完成工单', '> status done;', '> - [x] 写好实现', '^task-done', '',
    ].join('\n'))
    execFileSync(nw, ['weave', '-o', 'site', 'story.nw', 'words.nw'], {cwd: tmp, stdio: 'pipe'})
    const url = name => pathToFileURL(path.join(tmp, 'site', name + '.html')).href

    const page = await browser.newPage({viewport: {width: 1280, height: 820}, offline: true})
    page.setDefaultTimeout(5000)
    const errors = []
    page.on('pageerror', e => errors.push(e.message))
    page.on('requestfailed', r => errors.push(r.url()))

    await page.goto(url('story'))
    assert(await page.locator('a.kref-hard').count() >= 1)
    assert(await page.locator('a.kref-soft').count() >= 1)

    // 就地查看 -> 回到原段 -> Escape 键盘关闭，全程不发请求。
    const first = page.locator('a.kref-note').first()
    await first.click()
    await page.waitForSelector('#peek')
    assert((await page.textContent('#peek .peek-body')).includes('问候的完整解释在这里'))
    await page.click('#peek .peek-back')
    assert.equal(await page.locator('#peek').count(), 0)
    assert(await first.evaluate(el => document.activeElement === el || el.classList.contains('ref-flash')))

    await first.click()
    await page.waitForSelector('#peek')
    await page.keyboard.press('Escape')
    assert.equal(await page.locator('#peek').count(), 0)
    assert(await first.evaluate(el => document.activeElement === el))

    // 跨页「打开完整位置」跳到 note 锚点（n-…），而不是 chunk 锚点（c-…）。
    await first.click()
    await page.waitForSelector('#peek .peek-open')
    await page.click('#peek .peek-open')
    await page.waitForURL(/words\.html#n-\d+$/)
    assert(await page.locator('article.note:target').isVisible())

    // 视图偏好折叠 theorem 并可恢复完整原稿。
    await page.selectOption('.view-select', '0')
    assert(await page.locator('article.note[data-note-type="theorem"]').first().evaluate(el => el.classList.contains('view-fold')))
    await page.selectOption('.view-select', '')
    assert.equal(await page.locator('.note.view-fold').count(), 0)

    await page.selectOption('.view-select', '1')
    assert(await page.locator('details.note-fold').evaluate(el => el.open))
    assert(await page.locator('.chunk pre').isHidden())
    assert(await page.locator('.reading-summary:visible').filter({hasText:'可靠的线索'}).count())
    await page.click('.preferences summary')
    await page.selectOption('.preferences [data-type="chunk"]', 'show')
    await page.reload()
    assert(await page.locator('.chunk pre').isVisible())
    assert.equal(await page.inputValue('.view-select'), '1')
    await page.keyboard.press('Control+k')
    await page.fill('dialog input','拾取这一段')
    await page.keyboard.press('Enter')
    await page.waitForURL(/#p-\d+$/)
    await page.waitForSelector('.passage:target + p:visible')
    assert.match(await page.textContent('.passage:target + p'),/拾取这一段/)
    await page.click('.reset-view')
    assert.equal(await page.inputValue('.view-select'), '')
    assert(!(await page.locator('details.note-fold').evaluate(el => el.open)))

    // 搜索命中默认收起的 note：自动展开 details 并定位到 :target。
    await page.goto(url('story'))
    await page.keyboard.press('Control+k')
    await page.fill('dialog input', '默认收起定理')
    await page.keyboard.press('Enter')
    await page.waitForURL(/#n-\d+$/)
    await page.waitForFunction(() => document.querySelector('article.note:target details.note-fold')?.open === true)
    assert(await page.locator('article.note:target').isVisible())

    // 从 note 反查回到 story.html 的原句引用位置（#ref-…）。
    const backLink = page.locator('article.note .backlinks a[href^="story.html#ref-"]').first()
    const href = await backLink.getAttribute('href')
    await backLink.click()
    await page.waitForURL(u => u.pathname.endsWith('/story.html') && u.hash === '#' + href.split('#')[1])
    assert.equal(await page.evaluate(() => document.querySelector(':target')?.id), href.split('#')[1])

    // 只读工单列表：筛选只改可见性，不改勾选文本。
    await page.goto(url('index'))
    await page.waitForSelector('.task-filter:visible')
    assert.equal(await page.locator('.task-item:visible').count(), 2)
    await page.click('.task-filter')
    assert.equal(await page.locator('.task-item:visible').count(), 1)
    assert.equal(await page.locator('.task-item:visible').getAttribute('data-task-done'), '0')
    await page.click('.task-filter')
    assert.equal(await page.locator('.task-item:visible').count(), 2)

    await page.click('.inventory a[href="catalog.task.html"]')
    await page.selectOption('select[aria-label="进度"]','done')
    assert.equal(await page.locator('.task-item:visible').count(),1)
    assert.match(await page.textContent('.task-item:visible'),/已完成工单/)
    await page.goto(url('words') + '#block-th1')
    await page.waitForFunction(() => document.querySelector('details.note-fold')?.open)
    await page.click('.note[data-note-id="th1"] .note-graph')
    await page.click('.inputs a:has-text("核验")')
    await page.waitForSelector('.outputs a:has-text("核验")')
    assert(await page.locator('.inputs a:has-text("提及")').count())

    // 窄屏无横向溢出。
    await page.setViewportSize({width: 390, height: 844})
    for (const name of ['story', 'words', 'index']) {
      await page.goto(url(name))
      assert.equal(await page.evaluate(() => document.body.scrollWidth > innerWidth), false, name + ' overflow')
    }
    assert.deepEqual(errors, [])

    // 无脚本：note 卡可见、普通链接跨页抵达目标。
    const nojs = await browser.newPage({javaScriptEnabled: false, offline: true})
    await nojs.goto(url('words'))
    assert(await nojs.locator('article.note').first().isVisible())
    await nojs.goto(url('story'))
    await nojs.locator('a.kref-note[href^="words.html#n-"]').first().click()
    await nojs.waitForURL(/words\.html#n-\d+$/)
    assert(await nojs.locator('article.note:target').isVisible())
    await nojs.goto(url('catalog.task'))
    assert.equal(await nojs.locator('.task-item:visible').count(),2)

    // 没有程序块、清单或视图定义的手稿也可以来回走知识图。
    writeFileSync(path.join(tmp, 'tiny.nw'), [
      '# 小书', 'book tiny @', 'essay tiny.nw;', '~@', '',
      '[[甲]]<term> @', '见 [[乙]]。', '~@', '', '[[乙]] @', '另一条。', '~@'
    ].join('\n'))
    execFileSync(nw, ['weave','-o','site','tiny.nw'],{cwd:tmp,stdio:'pipe'})
    await page.goto(url('tiny'))
    await page.locator('.note-toggle').first().click()
    assert.equal(await page.locator('.note.view-fold').count(),1)
    await page.locator('.note-graph').first().click()
    await page.click('.outputs a:has-text("乙")')
    await page.waitForSelector('.inputs a:has-text("甲")')
    assert.deepEqual(errors, [])
    await nojs.close()
    await page.close()
    console.log('Knowledge offline reading checks passed')
  } finally {
    rmSync(tmp, {recursive: true, force: true})
  }
}
;(async () => {
  const browser = await chromium.launch()
  try { await check(browser); await checkKnowledge(browser) } finally { await browser.close() }
})().catch(e => {console.error(e);process.exitCode=1})
