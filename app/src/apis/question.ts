import _axios from '@/plugins/axios'
import type { ResponseBody } from '@/plugins/axios'

export const QUESTION_API = {
  getAnswerHistory(data: { id: string; offset: number }) {
    return _axios<any, ResponseBody>({ method: 'GET', url: `/api/question/${data.id}/history`, params: { offset: data.offset } })
  },

  getLatestRecord(id: string) {
    return _axios({ method: 'GET', url: `/api/question/${id}/last-record` })
  },

  getSource(id: string) {
    return _axios({ method: 'GET', url: `/api/question/${id}/source` })
  },

  getLastAnswer(id: number) {
    return _axios({
      method: 'GET',
      url: `/api/question/${id}/lastAnswer`,
    })
  },

  getDocument(id: number) {
    return _axios({
      method: 'GET',
      url: `/api/question/${id}/document`,
    })
  },

  getRandomQuestion() {
    return _axios({
      method: 'GET',
      url: '/api/question/random',
    })
  },

  examingAnswer(data: any) {
    return fetch('/api/question/examine/events', {
      method: 'POST',
      headers: {
        Accept: 'application/x-ndjson',
        'Content-Type': 'application/json',
      },
      body: JSON.stringify(data),
    })
  },
}
