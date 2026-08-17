<script setup lang="ts">
import { onBeforeUnmount, onMounted } from 'vue'

import TranscriptView from './components/TranscriptView.vue'
import UploadPanel from './components/UploadPanel.vue'
import { useJobsStore } from './stores/jobs'

const store = useJobsStore()
const deepLinkTime = Number(new URLSearchParams(window.location.search).get('t') ?? 0)

onMounted(async () => {
  await store.refreshJobs()
  const jobId = new URLSearchParams(window.location.search).get('job')
  if (jobId) await store.selectJob(jobId)
})
onBeforeUnmount(store.dispose)
</script>

<template>
  <main>
    <header class="masthead">
      <a class="brand" href="#" aria-label="声笺首页">声笺 <span>/ voice to notes</span></a>
      <p>录音不离开本机</p>
    </header>

    <div class="layout">
      <section class="workspace">
        <UploadPanel :uploading="store.uploading" @upload="store.createJob" />
        <p v-if="store.error" class="global-error" role="alert">{{ store.error }}</p>
        <TranscriptView
          v-if="store.selectedJob"
          :job="store.selectedJob"
          :connection-interrupted="store.connectionInterrupted"
          :initial-time="deepLinkTime"
          :markdown-preview="store.markdownPreview"
          :export-result="store.exportResult"
          :evaluation="store.evaluation"
          @retry="store.retrySelected"
          @diarize="store.diarizeSelected"
          @rename-speaker="store.renameSelectedSpeaker"
          @correct-segment="store.correctSelectedSegment"
          @set-reference="store.setSelectedSegmentReference"
          @confirm-corrections="store.confirmSelectedCorrections"
          @summarize="store.summarizeSelected"
          @preview="store.previewSelected"
          @export="store.exportSelected"
        />
        <section v-else class="empty-state">
          <p>转写完成后，带时间戳的文本会出现在这里。</p>
        </section>
      </section>

      <aside aria-labelledby="history-title">
        <div class="aside-heading">
          <h2 id="history-title">最近任务</h2>
          <button type="button" class="text-button" @click="store.refreshJobs">刷新</button>
        </div>
        <p v-if="store.loading" class="muted">正在读取…</p>
        <p v-else-if="store.jobs.length === 0" class="muted">还没有录音。</p>
        <button
          v-for="job in store.jobs"
          :key="job.id"
          type="button"
          class="history-item"
          :class="{ active: store.selectedJob?.id === job.id }"
          @click="store.selectJob(job.id)"
        >
          <span>{{ job.originalName }}</span>
          <small>{{ job.status }} · {{ job.progress }}%</small>
        </button>
      </aside>
    </div>
  </main>
</template>
