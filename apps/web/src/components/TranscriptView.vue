<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from 'vue'
import { audioUrl } from '../services/api'
import type { Evaluation, ExportResult, Job, MarkdownPreview, SummaryTemplate } from '../types'
import { formatTimestamp } from '../utils/time'

const props = defineProps<{ job: Job; connectionInterrupted: boolean; initialTime: number; markdownPreview: MarkdownPreview | null; exportResult: ExportResult | null; evaluation: Evaluation | null }>()
const emit = defineEmits<{ retry: []; diarize: []; renameSpeaker: [label: string, name: string]; correctSegment: [segmentId: number, text: string, expectedRevision: number]; setReference: [segmentId: number, verified: boolean, expectedRevision: number]; confirmCorrections: [expectedRevision: number]; summarize: [template: SummaryTemplate]; preview: []; export: [overwrite: boolean] }>()
const summaryTemplate = ref<SummaryTemplate>('conversation')
const player = ref<HTMLAudioElement | null>(null)
const editingSegment = ref<number | null>(null)
const correctionDraft = ref('')
const unverifiedCorrections = computed(() =>
  props.job.segments.filter((segment) => segment.corrected && !segment.referenceVerified).length,
)

function seek(seconds: number): void {
  if (!player.value) return
  player.value.currentTime = seconds
  void player.value.play()
}

function restoreDeepLink(): void {
  if (props.initialTime > 0 && player.value) player.value.currentTime = props.initialTime
}

async function copyMarkdown(): Promise<void> {
  if (props.markdownPreview) await navigator.clipboard.writeText(props.markdownPreview.markdown)
}

function exportNote(): void {
  const overwrite = props.markdownPreview?.exists
    ? window.confirm('同名笔记已存在，确定覆盖吗？') : false
  if (props.markdownPreview?.exists && !overwrite) return
  emit('export', overwrite)
}

onMounted(async () => {
  if (props.initialTime > 0) {
    await nextTick()
    seek(props.initialTime)
  }
})

function submitSpeaker(label: string, event: Event): void {
  const form = event.currentTarget as HTMLFormElement
  emit('renameSpeaker', label, String(new FormData(form).get('name') ?? ''))
}

function beginCorrection(segmentId: number, text: string): void {
  editingSegment.value = segmentId
  correctionDraft.value = text
}

function cancelCorrection(): void {
  editingSegment.value = null
  correctionDraft.value = ''
}

function saveCorrection(segmentId: number): void {
  if (!correctionDraft.value.trim()) return
  emit('correctSegment', segmentId, correctionDraft.value, props.job.transcriptRevision)
  cancelCorrection()
}

function restoreMachineText(segmentId: number, machineText: string): void {
  emit('correctSegment', segmentId, machineText, props.job.transcriptRevision)
  cancelCorrection()
}

function confirmAllCorrections(): void {
  const accepted = window.confirm(
    `将 ${unverifiedCorrections.value} 个已校对片段加入人工参考集。仅当这些片段都已对照原音确认准确时继续。`,
  )
  if (accepted) emit('confirmCorrections', props.job.transcriptRevision)
}
</script>

<template>
  <article class="transcript-card">
    <header class="job-header">
      <div>
        <p class="eyebrow">{{ job.status }}</p>
        <h2>{{ job.originalName }}</h2>
      </div>
      <span class="attempt">{{ job.qualityProfile === 'fast' ? '快速' : job.qualityProfile === 'quality' ? '高质量' : '旧任务' }} · {{ job.asrModel ?? '模型未知' }} · 第 {{ job.attempt }} 次</span>
    </header>

    <div v-if="job.status !== 'completed'" class="progress-block" aria-live="polite">
      <div class="progress-copy"><span>{{ job.message }}</span><strong>{{ job.progress }}%</strong></div>
      <progress :value="job.progress" max="100">{{ job.progress }}%</progress>
      <p v-if="connectionInterrupted" class="warning">进度连接暂时中断；任务仍在后端运行，可重新选择任务恢复。</p>
      <div v-if="job.status === 'failed'" class="failure">
        <p>{{ job.errorMessage ?? '处理失败，请查看后端日志。' }}</p>
        <button type="button" @click="$emit('retry')">重试任务</button>
      </div>
    </div>

    <section v-if="job.status === 'completed'" class="speaker-tools" aria-labelledby="speaker-title">
      <h3 id="speaker-title">说话人</h3>
      <button v-if="job.diarizationStatus === 'not_started' || job.diarizationStatus === 'failed'"
              type="button" @click="$emit('diarize')">按两人分离</button>
      <p v-if="['queued', 'processing'].includes(job.diarizationStatus)" aria-live="polite">正在本地分析说话人…</p>
      <p v-if="job.diarizationStatus === 'failed'" class="warning">{{ job.diarizationError }}</p>
      <form v-for="(name, label) in job.speakers" :key="label"
            @submit.prevent="submitSpeaker(label, $event)">
        <label :for="`speaker-${label}`">{{ label }}</label>
        <input :id="`speaker-${label}`" name="name" :value="name" maxlength="40" required>
        <button type="submit">保存名称</button>
      </form>
    </section>

    <section v-if="job.status === 'completed'" class="playback" aria-labelledby="playback-title">
      <h3 id="playback-title">原音回听</h3>
      <audio ref="player" controls preload="metadata" :src="audioUrl(job.id)" @loadedmetadata="restoreDeepLink"></audio>
      <p class="muted">点击下方任一时间戳即可从对应位置播放。</p>
    </section>

    <section v-if="job.status === 'completed'" class="summary-tools" aria-labelledby="summary-title">
      <h3 id="summary-title">本地总结</h3>
      <div class="summary-actions">
        <label for="summary-template">场景</label>
        <select id="summary-template" v-model="summaryTemplate">
          <option value="conversation">两人对话</option>
          <option value="lecture">课堂讲授</option>
          <option value="meeting">多人会议</option>
          <option value="talk">讲座分享</option>
        </select>
        <button type="button" :disabled="['queued', 'processing'].includes(job.summaryStatus)"
                @click="$emit('summarize', summaryTemplate)">
          {{ job.summary ? '重新生成' : '生成总结' }}
        </button>
      </div>
      <div v-if="['queued', 'processing'].includes(job.summaryStatus)" aria-live="polite">
        <p>{{ job.summaryMessage }} · {{ job.summaryProgress }}%</p>
        <progress :value="job.summaryProgress" max="100">{{ job.summaryProgress }}%</progress>
      </div>
      <p v-if="job.summaryStatus === 'failed'" class="warning">{{ job.summaryError }}</p>
      <article v-if="job.summary" class="summary-result">
        <p v-if="job.summaryStale" class="warning">正文已修改，这份总结基于旧版本。请重新生成后再作为正式提要使用。</p>
        <h3>{{ job.summary.title }}</h3>
        <p>{{ job.summary.overview }}</p>
        <h4>重点</h4>
        <ul>
          <li v-for="item in job.summary.highlights" :key="item.text">
            {{ item.text }}
            <small v-for="citation in item.citations" :key="citation.segmentId">
              [{{ formatTimestamp(citation.start) }}]
            </small>
          </li>
        </ul>
        <template v-if="job.summary.actionItems.length">
          <h4>行动项</h4>
          <ul><li v-for="item in job.summary.actionItems" :key="item.text">{{ item.text }}</li></ul>
        </template>
      </article>
    </section>

    <section v-if="job.status === 'completed'" class="export-tools" aria-labelledby="export-title">
      <h3 id="export-title">Obsidian 笔记</h3>
      <div class="summary-actions">
        <button type="button" @click="$emit('preview')">生成 Markdown 预览</button>
        <button v-if="markdownPreview" type="button" @click="copyMarkdown">复制 Markdown</button>
        <button v-if="markdownPreview" type="button" @click="exportNote">
          {{ markdownPreview.exists ? '确认覆盖到 Obsidian' : '写入 Obsidian' }}
        </button>
      </div>
      <p v-if="markdownPreview" class="muted">
        目标：{{ markdownPreview.relativePath }}{{ markdownPreview.exists ? '（已存在）' : '' }}
      </p>
      <textarea v-if="markdownPreview" readonly :value="markdownPreview.markdown" aria-label="Markdown 预览"></textarea>
      <p v-if="exportResult" class="export-success">
        已写入 {{ exportResult.relativePath }} · <a :href="exportResult.obsidianUri">在 Obsidian 打开</a>
      </p>
    </section>

    <section v-if="job.status === 'completed' && evaluation" class="evaluation-card" aria-labelledby="evaluation-title">
      <div class="evaluation-heading">
        <div>
          <p class="eyebrow">人工参考集</p>
          <h3 id="evaluation-title">中文 CER 评估</h3>
        </div>
        <strong>{{ Math.round(evaluation.coverage * 100) }}%</strong>
      </div>
      <progress :value="evaluation.verifiedSeconds" :max="evaluation.targetSeconds"></progress>
      <p>已听并确认 {{ (evaluation.verifiedSeconds / 60).toFixed(1) }} / {{ (evaluation.targetSeconds / 60).toFixed(0) }} 分钟 · {{ evaluation.verifiedSegments }} 段 · {{ evaluation.referenceCharacters }} 字</p>
      <p v-if="evaluation.cer !== null" class="cer-value">CER {{ (evaluation.cer * 100).toFixed(2) }}% <small>S {{ evaluation.substitutions }} · D {{ evaluation.deletions }} · I {{ evaluation.insertions }}</small></p>
      <p v-if="evaluation.status === 'insufficient'" class="warning">覆盖不足 10 分钟，当前数值仅供试算，不能用于模型或降噪决策。</p>
      <p v-else class="export-success">参考覆盖已达到质量决策门槛。</p>
      <button v-if="unverifiedCorrections > 0" type="button" class="confirm-corrections"
              @click="confirmAllCorrections">
        确认 {{ unverifiedCorrections }} 个已校对片段
      </button>
    </section>

    <ol v-if="job.status === 'completed'" class="segments" aria-label="带时间戳转写">
      <li v-for="segment in job.segments" :key="segment.id" :class="{ corrected: segment.corrected }">
        <button type="button" class="timestamp-button" @click="seek(segment.start)">{{ formatTimestamp(segment.start) }}</button>
        <strong v-if="segment.speaker">{{ job.speakers[segment.speaker] ?? segment.speaker }}</strong>
        <div class="segment-copy">
          <template v-if="editingSegment === segment.id">
            <textarea v-model="correctionDraft" maxlength="5000" aria-label="校对转写文本"></textarea>
            <div class="segment-actions">
              <button type="button" :disabled="!correctionDraft.trim()" @click="saveCorrection(segment.id)">保存</button>
              <button type="button" class="text-button" @click="cancelCorrection">取消</button>
              <button v-if="segment.corrected" type="button" class="text-button"
                      @click="restoreMachineText(segment.id, segment.machineText)">恢复机器原稿</button>
            </div>
            <details v-if="segment.corrected"><summary>查看机器原稿</summary><p>{{ segment.machineText }}</p></details>
          </template>
          <template v-else>
            <p>{{ segment.text }}</p>
            <div class="segment-actions">
              <small v-if="segment.corrected" class="corrected-mark">已校对</small>
              <small v-if="segment.referenceVerified" class="reference-mark">已听并确认</small>
              <button type="button" class="text-button"
                      :disabled="['queued', 'processing'].includes(job.summaryStatus)"
                      @click="beginCorrection(segment.id, segment.text)">编辑</button>
              <button type="button" class="text-button"
                      @click="$emit('setReference', segment.id, !segment.referenceVerified, job.transcriptRevision)">
                {{ segment.referenceVerified ? '取消参考标记' : '已听并确认' }}
              </button>
            </div>
          </template>
        </div>
      </li>
    </ol>
  </article>
</template>
