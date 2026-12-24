// Offline consistency check for the book built by "make web md".
const fs = require('node:fs')
const assert = require('node:assert/strict')
const vm = require('node:vm')
const path = require('node:path')
const read = p => fs.readFileSync(p, 'utf8')
const {pages, files, chunks} = vm.runInNewContext(read('weave/library.js') + '\nlibrary')
const html = new Map()
for (const name of ['index.html','graph.html','source.html','tree.html', ...pages.map(p => p[1])]) {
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
