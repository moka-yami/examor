const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const test = require('node:test')
const ts = require('typescript')
const { createI18n } = require('vue-i18n')

function loadLocale(file, name) {
  const source = fs.readFileSync(path.join(__dirname, '../src/plugins/i18n', file), 'utf8')
  const js = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS } }).outputText
  const module = { exports: {} }
  new Function('module', 'exports', js)(module, module.exports)
  return module.exports[name]
}

const messages = {
  en: loadLocale('en.ts', 'en'),
  'ko-KR': loadLocale('ko-KR.ts', 'koKR'),
  'zh-CN': loadLocale('zh-CN.ts', 'zhCN'),
}
const i18n = createI18n({ legacy: false, locale: 'ko-KR', fallbackLocale: 'en', messages })
const keys = [
  'welcome.title', 'welcome.greeting', 'welcome.enjoy', 'welcome.star',
  'label.modelName', 'label.apiKey', 'label.organization', 'label.apiBase',
  'label.proxy', 'label.apiVersion', 'label.deploymentName',
  'message.bankImported', 'message.fileUploaded', 'message.serverError',
  'message.uploadFailed', 'message.networkError', 'message.uploadMarkdownOnly',
]

test('all supported locales define the new visible messages', () => {
  for (const [locale, data] of Object.entries(messages)) {
    for (const key of keys) {
      const value = key.split('.').reduce((entry, part) => entry?.[part], data)
      assert.equal(typeof value, 'string', `${locale}: ${key}`)
      assert.ok(value.length, `${locale}: ${key}`)
    }
  }
})

test('interpolates file and question bank names in every locale', () => {
  for (const locale of Object.keys(messages)) {
    i18n.global.locale.value = locale
    const upload = i18n.global.t('message.fileUploaded', { name: 'notes.pdf', count: 7 })
    const bank = i18n.global.t('message.bankImported', { name: 'Sample Bank' })
    assert.ok(upload.includes('notes.pdf') && upload.includes('7'), locale)
    assert.ok(bank.includes('Sample Bank'), locale)
  }
})
