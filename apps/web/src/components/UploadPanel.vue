<script setup lang="ts">
import { ref } from 'vue'
import type { QualityProfile } from '../types'

defineProps<{ uploading: boolean }>()
const emit = defineEmits<{ upload: [file: File, qualityProfile: QualityProfile] }>()

const file = ref<File | null>(null)
const qualityProfile = ref<QualityProfile>('quality')

function onChange(event: Event): void {
  const input = event.target as HTMLInputElement
  file.value = input.files?.[0] ?? null
}

function submit(): void {
  if (file.value) emit('upload', file.value, qualityProfile.value)
}
</script>

<template>
  <section class="upload-panel" aria-labelledby="upload-title">
    <div>
      <p class="eyebrow">本地转写</p>
      <h2 id="upload-title">放入一段中文录音</h2>
      <p class="hint">音频留在本机，由 RTX 3050 串行处理。支持 MP3、M4A、WAV、MP4，最大 500 MiB。</p>
    </div>
    <div class="upload-actions">
      <label class="quality-picker" for="quality-profile">
        <span>转写质量</span>
        <select id="quality-profile" v-model="qualityProfile">
          <option value="quality">高质量 · large-v3-turbo</option>
          <option value="fast">快速 · small</option>
        </select>
      </label>
      <label class="file-picker">
        <span>{{ file?.name ?? '选择录音' }}</span>
        <input type="file" accept=".mp3,.m4a,.wav,.mp4,audio/*,video/mp4" @change="onChange" />
      </label>
      <button type="button" :disabled="!file || uploading" @click="submit">
        {{ uploading ? '正在上传…' : '开始转写' }}
      </button>
    </div>
  </section>
</template>
