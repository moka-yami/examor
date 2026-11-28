const { spawn } = require('node:child_process')
const fs = require('node:fs')
const os = require('node:os')
const path = require('node:path')
const assert = require('node:assert/strict')

const chrome = process.env.CHROME_PATH || path.join(process.env.ProgramFiles, 'Google/Chrome/Application/chrome.exe')
const profile = fs.mkdtempSync(path.join(os.tmpdir(), 'examor-browser-check-'))
const delay = (ms) => new Promise((resolve) => setTimeout(resolve, ms))
let child
let socket
let id = 0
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
  if (result.exceptionDetails) throw new Error('Browser script failed')
  return result.result.value
}

async function main() {
  child = spawn(chrome, [
    '--headless=new', '--disable-gpu', '--no-first-run', '--no-default-browser-check',
    '--disable-background-networking', '--remote-debugging-address=127.0.0.1', '--remote-debugging-port=0',
    `--user-data-dir=${profile}`, 'about:blank',
  ], { stdio: 'ignore' })
  const portFile = path.join(profile, 'DevToolsActivePort')
  await waitFor(() => fs.existsSync(portFile), 'Chrome startup')
  const port = fs.readFileSync(portFile, 'utf8').split('\n')[0]
  const target = await (await fetch(`http://127.0.0.1:${port}/json/new?about:blank`, { method: 'PUT' })).json()
  socket = new WebSocket(target.webSocketDebuggerUrl)
  await new Promise((resolve, reject) => { socket.onopen = resolve; socket.onerror = reject })
  socket.onmessage = ({ data }) => {
    const response = JSON.parse(data)
    if (!response.id || !pending.has(response.id)) return
    const task = pending.get(response.id)
    pending.delete(response.id)
    response.error ? task.reject(new Error(response.error.message)) : task.resolve(response.result)
  }
  await send('Page.enable')
  await send('Runtime.enable')
  await send('Page.addScriptToEvaluateOnNewDocument', {
    source: "if (location.origin === 'http://127.0.0.1:51818' && !localStorage.getItem('local-lang')) localStorage.setItem('local-lang', 'ko-KR')",
  })
  await send('Page.navigate', { url: 'http://127.0.0.1:51818/welcome' })
  await waitFor(() => evaluate("document.body.innerText.includes('환영합니다')"), 'Korean welcome')
  assert.equal(await evaluate("document.body.innerText.includes('이 앱이 도움이 되길 바랍니다.')"), true)
  console.log('PASS Korean welcome')
  await evaluate("document.querySelector('.mdi-translate').closest('button').click()")
  await waitFor(() => evaluate("Array.from(document.querySelectorAll('.v-list-item-title')).some(e => e.textContent.trim() === 'English')"), 'language menu')
  await evaluate("Array.from(document.querySelectorAll('.v-list-item-title')).find(e => e.textContent.trim() === 'English').click()")
  await waitFor(() => evaluate("document.body.innerText.includes('Welcome')"), 'English language switch')
  await evaluate("document.querySelector('.mdi-translate').closest('button').click()")
  await waitFor(() => evaluate("Array.from(document.querySelectorAll('.v-list-item-title')).some(e => e.textContent.trim() === '한국어')"), 'Korean option')
  await evaluate("Array.from(document.querySelectorAll('.v-list-item-title')).find(e => e.textContent.trim() === '한국어').click()")
  await waitFor(() => evaluate("document.body.innerText.includes('환영합니다')"), 'Korean language switch')
  assert.equal(await evaluate("localStorage.getItem('local-lang')"), 'ko-KR')
  console.log('PASS language switching and persistence')
  await send('Page.navigate', { url: 'http://127.0.0.1:51818/profile' })
  await waitFor(() => evaluate("document.body.innerText.includes('설정') && document.body.innerText.includes('API 키')"), 'Korean profile')
  assert.equal(await evaluate("document.body.innerText.includes('모델')"), true)
  console.log('PASS Korean profile')
  await send('Page.navigate', { url: 'http://127.0.0.1:51818/addNote' })
  await waitFor(() => evaluate("document.body.innerText.includes('노트 추가') && document.body.innerText.includes('OCR')"), 'Korean upload')
  console.log('PASS Korean upload disclosure')
}

main().catch((error) => { console.error(error.message); process.exitCode = 1 }).finally(async () => {
  if (socket) socket.close()
  if (child) {
    child.kill()
    await Promise.race([new Promise((resolve) => child.once('exit', resolve)), delay(3000)])
  }
  try { fs.rmSync(profile, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 }) } catch { console.error('Temporary browser profile could not be removed'); process.exitCode = 1 }
})
