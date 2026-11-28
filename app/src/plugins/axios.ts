import axios from 'axios'
import { MessagePlugin } from 'tdesign-vue-next'
import i18n from './i18n'

const _axios = axios.create()

export type ResponseBody = {
  code: number
  message: string
  data: Record<any, any>
}

_axios.interceptors.request.use(
  (config) => {
    return config
  },
  (error) => {
    return Promise.reject(error)
  }
)

_axios.interceptors.response.use(
  (response) => {
    const { headers } = response
    const { code, message } = response.data

    if (code !== 0 && headers['content-type'] === 'application/json') {
      const notice = message?.startsWith('Error: \n')
        ? i18n.global.t('message.uploadFailed')
        : i18n.global.t('message.serverError')
      MessagePlugin.error({
        content: message ? `${notice}\n${message}` : notice,
        duration: 8000,
      })
    }

    return response.data
  },
  (error) => {
    MessagePlugin.error({
      content: `${i18n.global.t('message.networkError')}\n${error.message}`,
      duration: 8000,
    })
    return Promise.reject(error)
  }
)

export default _axios
