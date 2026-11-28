const { spawn } = require('node:child_process')
const fs = require('node:fs')
const os = require('node:os')
const path = require('node:path')
const assert = require('node:assert/strict')

const chrome = process.env.CHROME_PATH || path.join(process.env.ProgramFiles, 'Google/Chrome/Application/chrome.exe')
const profile = fs.mkdtempSync(path.join(os.tmpdir(), 'examor-feature-browser-'))
const fixtures = fs.mkdtempSync(path.join(os.tmpdir(), 'examor-feature-files-'))
const delay = ms => new Promise(resolve => setTimeout(resolve, ms))
let child, socket, id = 0
const pending = new Map()

async function waitFor(fn, description, timeout = 30000) {
  const end = Date.now() + timeout
  while (Date.now() < end) {
    try { if (await fn()) return } catch {}
    await delay(250)
  }
  throw new Error(`Timed out: ${description}`)
}
function send(method, params = {}) {
  return new Promise((resolve, reject) => {
    const requestId = ++id
    pending.set(requestId, { resolve, reject })
    socket.send(JSON.stringify({ id: requestId, method, params }))
  })
}
async function evaluate(expression) {
  const result = await send('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true })
  if (result.exceptionDetails) throw new Error(`Browser script failed: ${result.exceptionDetails.text}`)
  return result.result.value
}
async function clickText(text) {
  return evaluate(`Array.from(document.querySelectorAll('button')).find(e => e.innerText.trim() === ${JSON.stringify(text)})?.click()`)
}
async function uploadFiles() {
  const document = await send('DOM.getDocument', { depth: -1 })
  const input = await send('DOM.querySelector', { nodeId: document.root.nodeId, selector: 'input[type=file]' })
  assert.ok(input.nodeId, 'file input missing')
  await send('DOM.setFileInputFiles', { nodeId: input.nodeId, files: [path.join(fixtures, 'a.md'), path.join(fixtures, 'b.md')] })
  await waitFor(() => evaluate("document.querySelectorAll('input[type=number]').length === 2"), 'per-file count fields')
  await evaluate("Array.from(document.querySelectorAll('input[type=number]')).forEach((el, i) => { Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(el, i === 0 ? '3' : '5'); el.dispatchEvent(new Event('input', { bubbles: true })) })")
  await clickText('제출')
  await waitFor(() => evaluate("document.body.innerText.includes('요청 5개 중 1개')"), 'partial generation notice')
}
async function main() {
  fs.writeFileSync(path.join(fixtures, 'a.md'), '# 합성 A')
  fs.writeFileSync(path.join(fixtures, 'b.md'), '# 합성 B')
  child = spawn(chrome, ['--headless=new', '--disable-gpu', '--no-first-run', '--disable-background-networking', '--remote-debugging-address=127.0.0.1', '--remote-debugging-port=0', `--user-data-dir=${profile}`, 'about:blank'], { stdio: 'ignore' })
  const portFile = path.join(profile, 'DevToolsActivePort')
  await waitFor(() => fs.existsSync(portFile), 'Chrome startup')
  const port = fs.readFileSync(portFile, 'utf8').split('\n')[0]
  const target = await (await fetch(`http://127.0.0.1:${port}/json/new?about:blank`, { method: 'PUT' })).json()
  socket = new WebSocket(target.webSocketDebuggerUrl)
  await new Promise((resolve, reject) => { socket.onopen = resolve; socket.onerror = reject })
  socket.onmessage = ({ data }) => {
    const response = JSON.parse(data)
    if (!response.id || !pending.has(response.id)) return
    const task = pending.get(response.id); pending.delete(response.id)
    response.error ? task.reject(new Error(response.error.message)) : task.resolve(response.result)
  }
  await send('Page.enable'); await send('Runtime.enable'); await send('DOM.enable')
  await send('Page.addScriptToEvaluateOnNewDocument', { source: "if (location.origin === 'http://127.0.0.1:51828') { localStorage.setItem('local-lang', 'ko-KR'); localStorage.setItem('isWelcome', 'true') }" })
  await send('Page.navigate', { url: 'http://127.0.0.1:51828/notes' })
  await waitFor(() => evaluate("document.body.innerText.includes('합성 노트') && document.body.innerText.includes('파일 추가')"), 'mock note')
  assert.equal(await evaluate("document.body.innerText.includes('문제은행')"), false)
  await clickText('파일 추가')
  await waitFor(() => evaluate("!!document.querySelector('input[type=file]')"), 'file dialog')
  await uploadFiles()
  const uploads = (await (await fetch('http://127.0.0.1:51828/api/mock/uploads')).json()).data
  assert.deepEqual(uploads[0], { path: '/note/1/file', counts: [3, 5], names: ['a.md', 'b.md'] })
  console.log('PASS existing note: per-file counts and shortfall notice')
  await send('Page.navigate', { url: 'http://127.0.0.1:51828/note/1' })
  await waitFor(() => evaluate("document.body.innerText.includes('합성 문제입니다')"), 'synthetic question')
  await clickText('GO')
  await waitFor(() => evaluate("Array.from(document.querySelectorAll('button')).some(e => e.innerText.trim() === '풀이 기록')"), 'record tab')
  await clickText('풀이 기록')
  await waitFor(() => evaluate("document.body.innerText.includes('최근 답안') && document.body.innerText.includes('이전 답안') && document.body.innerText.includes('점수: 8/10')"), 'record content')
  console.log('PASS previous answer before evaluation')
  await clickText('노트 내용')
  await waitFor(() => evaluate("document.body.innerText.includes('합성 자료 내용')"), 'source text')
  await clickText('PDF 원본')
  await waitFor(() => evaluate("document.querySelector('iframe[title=\"PDF 원본\"]')?.src.includes('#page=15')"), 'PDF page reference')
  assert.equal(await evaluate("document.body.innerText.includes('15–15')"), true)
  console.log('PASS source PDF page link and text toggle')
  await waitFor(async () => {
    const tree = await send('Page.getFrameTree')
    return (tree.frameTree.childFrames || []).some(frame => frame.frame.mimeType === 'application/pdf' && frame.frame.urlFragment === '#page=15')
  }, 'PDF response frame')
  console.log('PASS PDF response frame')
  await evaluate("document.querySelector('.mdi-arrow-left').closest('button').click()")
  await waitFor(() => evaluate("document.body.innerText.includes('두 번째 합성 문제입니다')"), 'second question list')
  await evaluate("Array.from(document.querySelectorAll('tr')).find(e => e.innerText.includes('두 번째 합성 문제입니다')).querySelector('button').click()")
  await waitFor(() => evaluate("Array.from(document.querySelectorAll('button')).some(e => e.innerText.trim() === '풀이 기록')"), 'second record tab')
  await clickText('풀이 기록')
  await waitFor(() => evaluate("document.body.innerText.includes('아직 기록이 없습니다')"), 'empty record')
  assert.equal(await evaluate("document.body.innerText.includes('이전 답안')"), false)
  await clickText('노트 내용')
  await waitFor(() => evaluate("document.body.innerText.includes('원본이 보관되지 않아')"), 'legacy PDF fallback')
  console.log('PASS question switching and legacy PDF fallback')
}
main().catch(error => { console.error(error.stack || error.message); process.exitCode = 1 }).finally(async () => {
  if (socket) socket.close()
  if (child) { child.kill(); await Promise.race([new Promise(resolve => child.once('exit', resolve)), delay(3000)]) }
  for (const dir of [profile, fixtures]) { try { fs.rmSync(dir, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 }) } catch { process.exitCode = 1 } }
})
