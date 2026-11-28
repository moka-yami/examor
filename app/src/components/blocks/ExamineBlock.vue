<template>
  <section class="mt-8">
    <v-tabs v-model="currentTab" density="compact">
      <v-tab value="answer"> {{ $t('label.answer') }}</v-tab>
      <v-tab
        value="lastAnswer"
        :loading="getLALoading"
        @click="loadHistory()"
      >
        <v-icon icon="mdi-clipboard-text-clock" class="mr-2" />
        {{ $t('label.lastRecord') }}
      </v-tab>
      <v-tab value="document" :loading="getDocumentLoading">
        <v-icon icon="mdi-notebook-heart" class="mr-2" />
        {{ $t('label.document') }}
      </v-tab>
    </v-tabs>

    <!-- Answer tab connent -->
    <section v-show="currentTab === 'answer'">
      <!-- Short answer input -->
      <v-textarea
        v-if="props.questionType === 'short' || props.questionType === ''"
        v-model="currentData.answer"
        variant="solo"
        auto-grow
        :autofocus="true"
        :bg-color="defaultBgColor"
        :flat="true"
        :rows="4"
        :disabled="isShowExamine"
        :placeholder="$t('placeholder.answer')"
        @keydown="handleKeydown"
        @keyup="handleKeyup"
      />

      <!-- Single choice -->
      <v-card
        v-if="props.questionType === 'choice'"
        class="pt-5 pb-0 px-4 mb-5"
        :elevation="0"
        :color="defaultBgColor"
      >
        <v-radio-group v-model="currentData.answer" :disabled="isShowExamine">
          <v-radio
            v-for="item in options"
            :key="item"
            :label="item"
            :value="item"
          />
        </v-radio-group>
      </v-card>

      <v-text-field
        v-if="props.questionType === 'blank'"
        v-model="currentData.answer"
        variant="solo"
        :autofocus="true"
        :elevation="0"
        :bg-color="defaultBgColor"
        :flat="true"
        :disabled="isShowExamine"
        :placeholder="$t('placeholder.answer')"
        @keydown="handleKeydown"
        @keyup="handleKeyup"
      />

      <!-- Examine block -->
      <v-alert v-if="errorMessage && !isShowExamine" type="error" class="mb-3">
        {{ errorMessage }}
        <v-btn variant="text" size="small" @click="checkLastAnswer">
          {{ $t('label.lastRecord') }}
        </v-btn>
      </v-alert>
      <Transition name="scroll-x-reverse-transition">
        <v-card
          v-if="isShowExamine"
          variant="tonal"
          class="mb-3"
          :border="true"
          :elevation="0"
          :color="'primary'"
          :loading="isExaming"
        >
          <h3 class="mx-6 my-3" :style="fontColor">
            {{ $t('label.examine') }}
          </h3>
          <v-divider></v-divider>
          <div
            v-html="toMarkdown(errorMessage || (isExaming ? streamingFeedback : currentData.examine))"
            class="show-markdown-box"
            :style="fontColor"
          />
        </v-card>
      </Transition>

      <v-btn
        v-if="!isShowExamine"
        :elevation="0"
        :block="true"
        :border="true"
        :loading="checkKeyLoading"
        :disabled="!currentData.answer"
        @click="handleSubmit"
      >
        {{ $t('button.submit') }}
      </v-btn>
    </section>

    <!-- Last answer tab connent -->
    <section v-show="currentTab === 'lastAnswer'">
      <v-alert v-if="historyError" type="error" class="mb-3">
        {{ $t('message.historyLoadFailed') }}
        <v-btn variant="text" size="small" @click="loadHistory()">{{ $t('label.retry') }}</v-btn>
      </v-alert>
      <v-card
        v-for="(record, index) in history"
        :key="record.id ?? `legacy-${index}`"
        class="pa-5 mb-3"
        :elevation="0"
        :color="defaultBgColor"
      >
        <div class="text-medium-emphasis mb-2">
          <span v-if="record.answered_at">{{ record.answered_at.replace('T', ' ') }}</span>
          <span v-else>{{ $t('label.legacyRecord') }}</span>
          <span v-if="record.score !== null"> · {{ $t('label.recordScore', { score: record.score }) }}</span>
        </div>
        <h4>{{ $t('title.lastAnswer') }}</h4>
        <div v-html="toMarkdown(record.answer || '')" class="show-markdown-box" />
        <v-divider class="mb-5"></v-divider>
        <h4>{{ $t('title.lastExamine') }}</h4>
        <div v-html="toMarkdown(record.feedback || '')" class="show-markdown-box" />
      </v-card>
      <v-btn v-if="historyHasMore" :loading="getLALoading" @click="loadHistory(true)">{{ $t('label.loadMore') }}</v-btn>
      <div v-if="!history.length && !historyError && !getLALoading" class="text-disabled" style="user-select: none">
        <h4 class="mt-10 ml-6">{{ $t('hint.lastRecord') }}</h4>
      </div>
    </section>

    <!-- Document refrence tab connent -->
    <section v-show="currentTab === 'document'">
      <v-btn-toggle v-if="source.hasPdf" v-model="documentMode" mandatory class="mb-3">
        <v-btn value="text">{{ $t('label.sourceText') }}</v-btn>
        <v-btn value="pdf">{{ $t('label.sourcePdf') }}</v-btn>
      </v-btn-toggle>
      <p v-if="source.hasPdf && documentMode === 'pdf'" class="mb-2">
        {{ $t('hint.sourcePages', { start: source.pageStart, end: source.pageEnd }) }}
      </p>
      <iframe
        v-if="source.hasPdf && documentMode === 'pdf'"
        :src="`/api/question/${props.id}/source.pdf#page=${source.pageStart || 1}`"
        :title="$t('label.sourcePdf')"
        style="width: 100%; height: 70vh; border: 0"
      />
      <p v-if="source.sourceType === 'pdf' && !source.hasPdf" class="mb-2 text-disabled">
        {{ $t('hint.pdfUnavailable') }}
      </p>
      <v-card v-if="documentMode === 'text' || !source.hasPdf" :elevation="0" :color="defaultBgColor">
        <div v-html="toMarkdown(document_content)" class="show-markdown-box" />
      </v-card>
    </section>
  </section>
</template>

<script setup lang="ts">
import { ref, onUnmounted, watch } from 'vue'
import { useLocalStorage, useNow, useDateFormat } from '@vueuse/core'
import { useI18n } from 'vue-i18n'
import {
  defaultBgColor,
  fontColor,
  toMarkdown,
  scrollToPageBottom,
} from '@/utils'
import { useFetch, useListState } from '@/hooks'
import { QUESTION_API, PROFILE_API } from '@/apis'
import { useProfileStore } from '@/store'

const { locale, t } = useI18n()
const props = defineProps<{
  id: string
  questionContent: string
  questionType: 'short' | 'choice' | 'blank' | ''
}>()

const PROFILE_STORE = useProfileStore()
const currentTab = ref<'answer' | 'lastAnswer' | 'document'>('answer')

// Get data cache
const today = useDateFormat(useNow(), 'YYYY-MM-DD')
const currentData = useLocalStorage(`${today.value}:${props.id}:answer-data`, {
  answer: '',
  examine: '',
  lastRecord: '',
})
const [pendingList, finishedList] = useListState()
const clearEmptyCache = () => {
  if (!currentData.value.answer && !currentData.value.examine)
    localStorage.removeItem(`${today.value}:${props.id}:answer-data`)
}

// Handle key press events, does press `Crtl + Enter`
const ctrlTrigger = ref(false)
const handleKeydown = (e: KeyboardEvent) => {
  if (e.code === 'ControlLeft') ctrlTrigger.value = true
  if (ctrlTrigger.value && e.code === 'Enter') handleSubmit()
}
const handleKeyup = () => {
  if (ctrlTrigger.value) ctrlTrigger.value = false
}

// Handle submit answer event
// fetchExaming() is a SSE connect to fetch streaming response
const isShowExamine = ref(false) // flag to show examing block
const isExaming = ref(false) // flag to gpt examing state
const isFinishExaming = ref(false) // flag to is gpt finish examine
const errorMessage = ref('')
const streamingFeedback = ref('')
const [checkLlmApiState, checkKeyLoading] = useFetch(
  PROFILE_API.checkLlmApiState
)
const handleSubmit = async () => {
  if (!PROFILE_STORE.checkHasSettedModel()) return
  const res = await checkLlmApiState()

  if (res.code !== 0) return
  if (!currentData.value.answer.trim()) return

  isShowExamine.value = true
  try {
    await fetchExaming()
  } catch {
    currentData.value.examine = ''
    errorMessage.value = t('message.evaluationFailed')
    isShowExamine.value = false
    return
  }
  isFinishExaming.value = true
  await loadHistory()

  finishedList.value.add(props.id)
  pendingList.value.delete(props.id)
}
const fetchExaming = async () => {
  isExaming.value = true
  errorMessage.value = ''
  currentData.value.examine = ''
  streamingFeedback.value = ''
  try {
    const response = await QUESTION_API.examingAnswer({
      id: props.id,
      language: locale.value,
      answer: currentData.value.answer,
    })
    if (!response.ok || !response.body) throw new Error('Answer evaluation failed')
    const reader = response.body.getReader()
    const decoder = new TextDecoder()
    let buffer = ''
    let complete = false
    const processLine = (line: string) => {
      if (!line || complete) throw new Error('Invalid evaluation stream')
      const event = JSON.parse(line)
      if (event.type === 'text' && typeof event.text === 'string') {
        streamingFeedback.value += event.text
        scrollToPageBottom()
      } else if (event.type === 'complete') {
        complete = true
      } else {
        throw new Error('Evaluation could not be saved; please retry')
      }
    }
    while (true) {
      const { value, done } = await reader.read()
      buffer += decoder.decode(value, { stream: !done })
      let newline = buffer.indexOf('\n')
      while (newline !== -1) {
        processLine(buffer.slice(0, newline))
        buffer = buffer.slice(newline + 1)
        newline = buffer.indexOf('\n')
      }
      if (done) break
    }
    if (buffer || !complete) throw new Error('Evaluation stream ended before confirmation')
    currentData.value.examine = streamingFeedback.value
  } finally {
    isExaming.value = false
    streamingFeedback.value = ''
  }
}

// Get last answer data
type HistoryRecord = { id: number | null; answer: string; feedback: string; score: number | null; answered_at: string | null }
const history = ref<HistoryRecord[]>([])
const historyHasMore = ref(false)
const historyError = ref(false)
const getLALoading = ref(false)
let historyRequest = 0
const checkLastAnswer = async () => {
  currentTab.value = 'lastAnswer'
  await loadHistory()
}
const loadHistory = async (append = false) => {
  const id = props.id
  const request = ++historyRequest
  const offset = append ? history.value.length : 0
  getLALoading.value = true
  historyError.value = false
  try {
    const res = await QUESTION_API.getAnswerHistory({ id, offset })
    if (id !== props.id || request !== historyRequest) return
    if (res.code !== 0 || !Array.isArray(res.data?.records)) throw new Error('History request failed')
    history.value = append ? [...history.value, ...res.data.records] : res.data.records
    historyHasMore.value = res.data.has_more
  } catch {
    if (id === props.id && request === historyRequest) historyError.value = true
  } finally {
    if (request === historyRequest) getLALoading.value = false
  }
}

// Get document content
const document_content = ref('')
const documentMode = ref('text')
const source = ref<{ hasPdf: boolean; sourceType: string | null; pageStart: number | null; pageEnd: number | null }>({ hasPdf: false, sourceType: null, pageStart: null, pageEnd: null })
const [getDocument, getDocumentLoading] = useFetch(QUESTION_API.getSource)
const handleGetDocument = async () => {
  const id = props.id
  try {
    const res = await getDocument(id)
    if (id !== props.id || res.code !== 0) return
    document_content.value = res.data.text
    source.value = { hasPdf: res.data.has_pdf, sourceType: res.data.source_type, pageStart: res.data.page_start, pageEnd: res.data.page_end }
  } catch {
    return
  }
}

const options = ref<string[]>([])
const splitQuestionToOptions = () => {
  if (props.questionType !== 'choice') return
  const questionLines = props.questionContent.trim().split('\n')

  for (let i = 1; i < questionLines.length; i++) {
    const optionLine = questionLines[i].trim()
    if (
      optionLine.startsWith('A.') ||
      optionLine.startsWith('B.') ||
      optionLine.startsWith('C.') ||
      optionLine.startsWith('D.')
    ) {
      options.value.push(optionLine)
    }
  }
}

// Watching if current question id is changed
watch(
  () => props.id,
  async () => {
    history.value = []
    historyHasMore.value = false
    historyError.value = false
    document_content.value = ''
    source.value = { hasPdf: false, sourceType: null, pageStart: null, pageEnd: null }
    documentMode.value = 'text'
    options.value = []
    isShowExamine.value = !!currentData.value.examine
    isFinishExaming.value = !!currentData.value.examine
    errorMessage.value = ''
    await Promise.all([loadHistory(), handleGetDocument()])

    if (props.questionType === 'choice') splitQuestionToOptions()

    if (currentData.value.examine) {
      isShowExamine.value = true
      isFinishExaming.value = true
    }
  },
  {
    immediate: true,
  }
)

// Watching if there is answer value changing the pending list
watch(
  () => currentData.value.answer,
  () => {
    if (currentData.value.answer) pendingList.value.add(props.id)
    else pendingList.value.delete(props.id)
  }
)

onUnmounted(() => {
  clearEmptyCache()
})
</script>
