import { MessagePlugin, type UploadFile } from 'tdesign-vue-next'
import i18n from '@/plugins/i18n'

const MIME = {
  MARKDOWN: 'text/markdown',
  X_MARKDOWN: 'text/x-markdown',
  TEXT_PLAIN: 'text/plain',
  OCTET_STREAM: 'application/octet-stream',
}

/**
 * Checks if a given file has a valid type for uploading.
 *
 * @param file - The file object to be checked.
 * @returns Returns true if the file type is valid, otherwise returns false.
 */
export const detectLegalFile = (file: UploadFile): boolean => {
  if (!isValidDocumentFile(file)) {
    MessagePlugin.warning(i18n.global.t('message.uploadMarkdownOnly'))
    return false
  } else return true
}

/**
 * Checks if a given file is a valid Markdown file based on its name and MIME type.
 *
 * @param file - The file to check.
 * @returns Returns true if the file is a valid Markdown file, otherwise false.
 */
const isValidDocumentFile = (file: UploadFile): boolean => {
  const { name } = file
  return typeof name === 'string' && /\.(md|pdf)$/i.test(name)

  // dont delete ---
  // if (
  //   type === MIME.MARKDOWN ||
  //   type === MIME.X_MARKDOWN ||
  //   type === MIME.TEXT_PLAIN ||
  //   type === MIME.OCTET_STREAM
  // ) {
  //   return true
  // } else return false
}
