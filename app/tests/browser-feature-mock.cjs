const http = require('node:http')

let uploads = []
const question = { id: 101, content: '합성 문제입니다?', question_type: 'short', designated_role: 'examiner', progress: 0 }
const secondQuestion = { ...question, id: 102, content: '두 번째 합성 문제입니다?' }
const note = { id: 1, name: '합성 노트', icon: 'mdi-notebook', upload_date: '2026-01-01' }
function makePdf() {
  const objects = ['<</Type/Catalog/Pages 2 0 R>>', `<</Type/Pages/Kids[${Array.from({ length: 15 }, (_, i) => `${i + 3} 0 R`).join(' ')}]/Count 15>>`]
  for (let i = 0; i < 15; i++) objects.push('<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 200]>>')
  let content = '%PDF-1.4\n'
  const offsets = [0]
  objects.forEach((object, i) => { offsets.push(Buffer.byteLength(content)); content += `${i + 1} 0 obj\n${object}\nendobj\n` })
  const xref = Buffer.byteLength(content)
  content += `xref\n0 ${offsets.length}\n0000000000 65535 f \n`
  for (const offset of offsets.slice(1)) content += `${String(offset).padStart(10, '0')} 00000 n \n`
  return Buffer.from(`${content}trailer\n<</Size ${offsets.length}/Root 1 0 R>>\nstartxref\n${xref}\n%%EOF\n`)
}
const pdf = makePdf()

http.createServer((req, res) => {
  const url = new URL(req.url, 'http://localhost')
  const reply = (data) => { res.setHeader('content-type', 'application/json'); res.end(JSON.stringify({ code: 0, message: 'OK', data })) }
  if (url.pathname === '/profile') return reply({ currentModel: 'OpenAI', openaiKey: 'synthetic-key', openaiModel: 'synthetic-model' })
  if (url.pathname === '/profile/auth/llm') return reply('paid')
  if (url.pathname === '/note/notes') return reply([note])
  if (url.pathname === '/note/1') return reply(note)
  if (url.pathname === '/note/1/files') return reply([])
  if (url.pathname === '/note/1/questions') return reply({ today: [question, secondQuestion], expired: [], supplement: [] })
  if (url.pathname === '/question/101/last-record') return reply({ answer: '이전 답안', feedback: '이전 평가' })
  if (url.pathname === '/question/101/history') return reply({ records: [{ id: 2, answer: '최근 답안', feedback: '최근 평가', score: 8, answered_at: '2026-01-02T12:00:00' }, { id: 1, answer: '이전 답안', feedback: '이전 평가', score: 5, answered_at: '2026-01-01T12:00:00' }], has_more: false })
  if (url.pathname === '/question/101/source') return reply({ text: '합성 자료 내용', source_type: 'pdf', page_start: 15, page_end: 15, has_pdf: true })
  if (url.pathname === '/question/102/last-record') return reply(null)
  if (url.pathname === '/question/102/history') return reply({ records: [], has_more: false })
  if (url.pathname === '/question/102/source') return reply({ text: '과거 PDF 자료', source_type: 'pdf', page_start: 1, page_end: 1, has_pdf: false })
  if (url.pathname === '/question/101/source.pdf') {
    res.writeHead(200, { 'content-type': 'application/pdf', 'content-security-policy': "default-src 'none'; sandbox", 'cache-control': 'private, no-store' })
    return res.end(pdf)
  }
  if (url.pathname === '/mock/uploads') return reply(uploads)
  if (req.method === 'POST' && (url.pathname === '/note' || url.pathname === '/note/1/file')) {
    const chunks = []
    req.on('data', chunk => chunks.push(chunk))
    req.on('end', () => {
      const body = Buffer.concat(chunks).toString('utf8')
      const counts = [...body.matchAll(/name="questionCounts"\r\n\r\n(\d+)/g)].map(match => Number(match[1]))
      const names = [...body.matchAll(/name="files"; filename="([^"]+)"/g)].map(match => match[1])
      uploads.push({ path: url.pathname, counts, names })
      reply({ files: names.map((filename, index) => ({ filename, requested: counts[index], generated: index === 0 ? counts[index] : 1 })) })
    })
    return
  }
  res.writeHead(404, { 'content-type': 'application/json' })
  res.end(JSON.stringify({ error: 'unknown mock route', path: url.pathname }))
}).listen(51717, '0.0.0.0')
