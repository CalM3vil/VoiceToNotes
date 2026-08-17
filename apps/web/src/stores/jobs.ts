import { computed, ref } from 'vue'
import { defineStore } from 'pinia'

import { confirmCorrectedReferences, correctSegment, exportToObsidian, getEvaluation, getJob, getMarkdownPreview, listJobs, renameSpeaker, retryJob, setSegmentReference, startDiarization, startSummary, subscribeToJob, uploadAudio } from '../services/api'
import type { Evaluation, ExportResult, Job, JobCreated, MarkdownPreview, ProgressEventData, QualityProfile, SummaryTemplate } from '../types'

export const useJobsStore = defineStore('jobs', () => {
  const jobs = ref<Job[]>([])
  const selectedJob = ref<Job | null>(null)
  const uploading = ref(false)
  const loading = ref(false)
  const error = ref<string | null>(null)
  const connectionInterrupted = ref(false)
  const markdownPreview = ref<MarkdownPreview | null>(null)
  const exportResult = ref<ExportResult | null>(null)
  const evaluation = ref<Evaluation | null>(null)
  let unsubscribe: (() => void) | null = null

  const isProcessing = computed(() =>
    selectedJob.value !== null && !['completed', 'failed'].includes(selectedJob.value.status),
  )

  async function refreshJobs(): Promise<void> {
    loading.value = true
    error.value = null
    try {
      jobs.value = await listJobs()
    } catch (cause) {
      error.value = cause instanceof Error ? cause.message : '无法读取任务列表'
    } finally {
      loading.value = false
    }
  }

  async function selectJob(id: string): Promise<void> {
    error.value = null
    markdownPreview.value = null
    exportResult.value = null
    evaluation.value = null
    try {
      selectedJob.value = await getJob(id)
      if (selectedJob.value.status === 'completed') {
        evaluation.value = await getEvaluation(id)
      }
      if (!['completed', 'failed'].includes(selectedJob.value.status)) {
        watchJob(id)
      }
    } catch (cause) {
      error.value = cause instanceof Error ? cause.message : '无法读取任务'
    }
  }

  async function previewSelected(): Promise<void> {
    if (!selectedJob.value) return
    error.value = null
    try {
      markdownPreview.value = await getMarkdownPreview(selectedJob.value.id)
    } catch (cause) {
      error.value = cause instanceof Error ? cause.message : '无法生成 Markdown 预览'
    }
  }

  async function exportSelected(overwrite = false): Promise<void> {
    if (!selectedJob.value) return
    error.value = null
    try {
      exportResult.value = await exportToObsidian(selectedJob.value.id, overwrite)
      markdownPreview.value = await getMarkdownPreview(selectedJob.value.id)
    } catch (cause) {
      error.value = cause instanceof Error ? cause.message : '导出失败'
    }
  }

  async function createJob(file: File, qualityProfile: QualityProfile): Promise<void> {
    uploading.value = true
    error.value = null
    try {
      const created = await uploadAudio(file, qualityProfile)
      await selectJob(created.id)
      await refreshJobs()
    } catch (cause) {
      error.value = cause instanceof Error ? cause.message : '上传失败'
    } finally {
      uploading.value = false
    }
  }

  function mergeProgress(created: JobCreated | ProgressEventData): void {
    if (!selectedJob.value) return
    selectedJob.value = {
      ...selectedJob.value,
      status: created.status,
      progress: created.progress,
      message: created.message,
      errorCode: 'errorCode' in created ? created.errorCode : selectedJob.value.errorCode,
      errorMessage: 'errorMessage' in created ? created.errorMessage : selectedJob.value.errorMessage,
    }
  }

  function watchJob(id: string): void {
    unsubscribe?.()
    connectionInterrupted.value = false
    unsubscribe = subscribeToJob(
      id,
      mergeProgress,
      async (data) => {
        mergeProgress(data)
        await selectJob(id)
        await refreshJobs()
      },
      () => {
        connectionInterrupted.value = true
      },
    )
  }

  async function retrySelected(): Promise<void> {
    if (!selectedJob.value) return
    error.value = null
    try {
      const retried = await retryJob(selectedJob.value.id)
      mergeProgress(retried)
      watchJob(selectedJob.value.id)
    } catch (cause) {
      error.value = cause instanceof Error ? cause.message : '重试失败'
    }
  }

  async function diarizeSelected(): Promise<void> {
    if (!selectedJob.value) return
    error.value = null
    try {
      selectedJob.value = await startDiarization(selectedJob.value.id)
      const id = selectedJob.value.id
      while (['queued', 'processing'].includes(selectedJob.value.diarizationStatus)) {
        await new Promise((resolve) => setTimeout(resolve, 1000))
        selectedJob.value = await getJob(id)
      }
    } catch (cause) {
      error.value = cause instanceof Error ? cause.message : '说话人分离失败'
    }
  }

  async function renameSelectedSpeaker(label: string, displayName: string): Promise<void> {
    if (!selectedJob.value) return
    error.value = null
    try {
      selectedJob.value = await renameSpeaker(selectedJob.value.id, label, displayName)
    } catch (cause) {
      error.value = cause instanceof Error ? cause.message : '说话人重命名失败'
    }
  }

  async function correctSelectedSegment(segmentId: number, text: string,
                                        expectedRevision: number): Promise<void> {
    if (!selectedJob.value) return
    error.value = null
    try {
      selectedJob.value = await correctSegment(
        selectedJob.value.id, segmentId, text, expectedRevision,
      )
      markdownPreview.value = null
      exportResult.value = null
      evaluation.value = await getEvaluation(selectedJob.value.id)
    } catch (cause) {
      const message = cause instanceof Error ? cause.message : '保存校对失败'
      try {
        selectedJob.value = await getJob(selectedJob.value.id)
      } finally {
        error.value = message
      }
    }
  }

  async function setSelectedSegmentReference(segmentId: number, verified: boolean,
                                             expectedRevision: number): Promise<void> {
    if (!selectedJob.value) return
    error.value = null
    try {
      selectedJob.value = await setSegmentReference(
        selectedJob.value.id, segmentId, verified, expectedRevision,
      )
      evaluation.value = await getEvaluation(selectedJob.value.id)
    } catch (cause) {
      const message = cause instanceof Error ? cause.message : '更新参考集失败'
      try {
        selectedJob.value = await getJob(selectedJob.value.id)
        evaluation.value = await getEvaluation(selectedJob.value.id)
      } finally {
        error.value = message
      }
    }
  }

  async function confirmSelectedCorrections(expectedRevision: number): Promise<void> {
    if (!selectedJob.value) return
    error.value = null
    try {
      const result = await confirmCorrectedReferences(selectedJob.value.id, expectedRevision)
      selectedJob.value = result.job
      evaluation.value = await getEvaluation(result.job.id)
    } catch (cause) {
      error.value = cause instanceof Error ? cause.message : '批量确认失败'
    }
  }

  async function summarizeSelected(template: SummaryTemplate): Promise<void> {
    if (!selectedJob.value) return
    error.value = null
    try {
      selectedJob.value = await startSummary(selectedJob.value.id, template)
      const id = selectedJob.value.id
      while (['queued', 'processing'].includes(selectedJob.value.summaryStatus)) {
        await new Promise((resolve) => setTimeout(resolve, 1000))
        selectedJob.value = await getJob(id)
      }
    } catch (cause) {
      error.value = cause instanceof Error ? cause.message : '本地总结失败'
    }
  }

  function dispose(): void {
    unsubscribe?.()
    unsubscribe = null
  }

  return {
    jobs, selectedJob, uploading, loading, error, connectionInterrupted,
    markdownPreview, exportResult, evaluation,
    isProcessing, refreshJobs, selectJob, createJob, retrySelected,
    diarizeSelected, renameSelectedSpeaker, correctSelectedSegment,
    setSelectedSegmentReference,
    confirmSelectedCorrections,
    summarizeSelected, previewSelected,
    exportSelected, dispose,
  }
})
