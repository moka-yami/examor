<template>
  <form>
    <!-- Choose question type radio -->
    <t-radio-group
      v-model="formData.questionType"
      variant="default-filled"
      class="mb-5 mt-0"
    >
      <t-radio-button value="short">
        📝 {{ $t('button.short') }}
      </t-radio-button>
      <t-radio-button value="choice">
        🔠 {{ $t('button.choice') }}
      </t-radio-button>
      <t-radio-button value="blank">
        ⬜ {{ $t('button.blank') }}
      </t-radio-button>
    </t-radio-group>

    <v-divider class="mb-6 mt-1"></v-divider>

    <v-select
      v-model="formData.uploadType"
      class="mt-4"
      variant="outlined"
      density="compact"
      item-title="label"
      item-value="value"
      :label="$t('label.selectNoteType')"
      :items="noteTypeOptions"
    />
    <v-text-field
      v-for="(file, index) in formData.files"
      :key="`${file.name}-${index}`"
      v-model.number="questionCounts[index]"
      type="number"
      min="1"
      max="30"
      step="1"
      :label="$t('label.fileQuestionCount', { name: file.name })"
      :disabled="submitLoading"
      variant="outlined"
      density="compact"
    />

    <!-- File upload component -->
    <v-file-input
      v-show="formData.uploadType === 'files'"
      v-model="formData.files"
      class="mt-1 mb-7"
      :label="$t('placeholder.inputFile')"
      accept=".md,.pdf"
      multiple
      show-size
      :hint="$t('message.uploadFileHint')"
      persistent-hint
      variant="outlined"
      density="compact"
      :disabled="submitLoading"
    />

    <!-- NotionDB input field -->
    <v-text-field
      v-show="formData.uploadType === 'notion'"
      v-model="formData.notion"
      class="mt-4"
      variant="outlined"
      density="compact"
      :label="$t('label.notionDataBaseID')"
      :disabled="!PROFILE_STORE.profile.notionKey.value"
    />

    <!-- Submit button -->
    <div class="mt-4 d-flex justify-end">
      <v-btn
        color="primary"
        elevation="0"
        :block="true"
        :disabled="disabled || checkKeyLoading || submitLoading"
        :loading="checkKeyLoading || submitLoading"
        @click="handleConfirm"
      >
        {{ $t('button.submit') }}
      </v-btn>
    </div>
  </form>
</template>

<script setup lang="ts">
import { reactive, computed, ref, watch } from 'vue'
import { MessagePlugin } from 'tdesign-vue-next'
import { useI18n } from 'vue-i18n'
import { PROFILE_API } from '@/apis'
import { useFetch } from '@/hooks'
import { useNoteStore, useProfileStore } from '@/store'

type FormData = {
  uploadType: 'files' | 'notion' | null
  questionType: 'short' | 'choice' | 'blank'
  files: File[]
  notion: string
}

const { t, locale } = useI18n()
const PROFILE_STORE = useProfileStore()
const NOTE_STORE = useNoteStore()

const props = defineProps(['APIFun', 'noteName', 'noteId'])
const emits = defineEmits(['success'])

const formData = reactive<FormData>({
  uploadType: 'files',
  questionType: 'short',
  files: [],
  notion: '',
})
const questionCounts = ref<number[]>([])
watch(() => formData.files, (files) => {
  questionCounts.value = files.map(() => 10)
})

const noteTypeOptions = computed(() => [
  {
    label: t('option.localFiles'),
    value: 'files',
  },
  // TODO: notion db
  // {
  //   label: t('option.notion'),
  //   value: 'notion',
  // },
])

// Form item disable computed
const disabled = computed(() => {
  if (!props.noteName) return true
  if (!formData.uploadType) return true
  if (!formData.files.length && formData.uploadType === 'files') return true
  if (formData.uploadType === 'files' && (questionCounts.value.length !== formData.files.length || questionCounts.value.some((count) => !Number.isInteger(count) || count < 1 || count > 30))) return true
  if (!formData.notion && formData.uploadType === 'notion') return true

  return false
})

// Handle add note event
const [submit, submitLoading] = useFetch(props.APIFun)
const [checkLlmApiState, checkKeyLoading] = useFetch(
  PROFILE_API.checkLlmApiState
)
const handleConfirm = async () => {
  if (checkKeyLoading.value || submitLoading.value) return
  if (!PROFILE_STORE.checkHasSettedModel()) return

  const { _formData, validFiles } = generateFormdata()
  if (!validFiles.length) return

  const res = await checkLlmApiState()
  if (res.code !== 0) return
  if (res.data === 'free') MessagePlugin.warning(t('message.rateLimit'), 5000)

  try {
    const result = await submit({ id: props.noteId, formData: _formData })
    for (const file of result.data?.files || []) {
      const message = t('message.fileQuestionResult', { name: file.filename, requested: file.requested, count: file.generated })
      if (file.generated < file.requested) MessagePlugin.warning(message, 8000)
      else MessagePlugin.success(message, 6000)
    }
    if (result.code !== 0) return
    initFormData()
    emits('success')
  } catch {
    return
  } finally {
    await NOTE_STORE.getNotes()
  }
}

const generateFormdata = () => {
  const _formData = new FormData()
  const validFiles: File[] = []
  _formData.append('language', locale.value)
  _formData.append('uploadType', formData.uploadType!)
  _formData.append('questionType', formData.questionType)
  _formData.append('noteName', props.noteName)
  _formData.append('notionId', formData.notion)
  if (formData.files.length > 3) {
    MessagePlugin.warning(t('message.uploadTooMany'))
    return { _formData, validFiles }
  }
  for (const [index, file] of formData.files.entries()) {
    if (!/\.(md|pdf)$/i.test(file.name)) {
      MessagePlugin.warning(t('message.uploadMarkdownOnly'))
      return { _formData, validFiles: [] }
    }
    _formData.append('files', file)
    _formData.append('questionCounts', String(questionCounts.value[index]))
    validFiles.push(file)
  }
  return {
    _formData,
    validFiles,
  }
}

const initFormData = () => {
  formData.uploadType = 'files'
  formData.files = []
  formData.notion = ''
}
</script>

<style scoped lang="scss">
:deep(.v-field__field) {
  height: 38px;
  font-size: 14px;

  .v-field__input {
    padding-top: 5px !important;
  }
}

:deep(.t-upload__flow-bottom) {
  display: none;
}

:deep(.t-upload__flow-card-area) {
  border-radius: 10px;
  border-width: 2px;

  .t-upload__flow-empty {
    user-select: none !important;
  }
}
</style>
