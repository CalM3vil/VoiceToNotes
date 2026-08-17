import type { ApiError, ConfirmCorrectionsResult, Evaluation, ExportResult, Job, JobCreated, MarkdownPreview, ProgressEventData, QualityProfile, SummaryTemplate } from '../types'

export const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? 'http://127.0.0.1:8000/api/v1'

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, init)
  if (!response.ok) {
    let message = `请求失败（${response.status}）`
    try {
      const body = (await response.json()) as ApiError
      message = body.error.message
    } catch {
      // The fallback includes the HTTP status without exposing response content.
    }
    throw new Error(message)
  }
  return response.json() as Promise<T>
}

export function uploadAudio(file: File, qualityProfile: QualityProfile): Promise<JobCreated> {
  const data = new FormData()
  data.append('file', file)
  data.append('qualityProfile', qualityProfile)
  return request<JobCreated>('/jobs', { method: 'POST', body: data })
}

export function getJob(id: string): Promise<Job> {
  return request<Job>(`/jobs/${id}`)
}

export function listJobs(): Promise<Job[]> {
  return request<Job[]>('/jobs')
}

export function retryJob(id: string): Promise<JobCreated> {
  return request<JobCreated>(`/jobs/${id}/retry`, { method: 'POST' })
}

export function startDiarization(id: string): Promise<Job> {
  return request<Job>(`/jobs/${id}/diarization`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ numSpeakers: 2 }),
  })
}

export function renameSpeaker(id: string, label: string, displayName: string): Promise<Job> {
  return request<Job>(`/jobs/${id}/speakers/${encodeURIComponent(label)}`, {
    method: 'PUT', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ displayName }),
  })
}

export function correctSegment(id: string, segmentId: number, text: string,
                               expectedRevision: number): Promise<Job> {
  return request<Job>(`/jobs/${id}/segments/${segmentId}`, {
    method: 'PUT', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ text, expectedRevision }),
  })
}

export function setSegmentReference(id: string, segmentId: number, verified: boolean,
                                    expectedRevision: number): Promise<Job> {
  return request<Job>(`/jobs/${id}/segments/${segmentId}/reference`, {
    method: 'PUT', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ verified, expectedRevision }),
  })
}

export function getEvaluation(id: string): Promise<Evaluation> {
  return request<Evaluation>(`/jobs/${id}/evaluation`)
}

export function confirmCorrectedReferences(id: string,
                                           expectedRevision: number): Promise<ConfirmCorrectionsResult> {
  return request<ConfirmCorrectionsResult>(`/jobs/${id}/references/confirm-corrections`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ confirmed: true, expectedRevision }),
  })
}

export function startSummary(id: string, template: SummaryTemplate): Promise<Job> {
  return request<Job>(`/jobs/${id}/summary`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ template }),
  })
}

export function getMarkdownPreview(id: string): Promise<MarkdownPreview> {
  return request<MarkdownPreview>(`/jobs/${id}/markdown`)
}

export function exportToObsidian(id: string, overwrite = false): Promise<ExportResult> {
  return request<ExportResult>(`/jobs/${id}/export`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ overwrite }),
  })
}

export function audioUrl(id: string): string {
  return `${API_BASE_URL}/jobs/${id}/audio`
}

export function subscribeToJob(
  id: string,
  onProgress: (data: ProgressEventData) => void,
  onTerminal: (data: ProgressEventData) => void,
  onConnectionError: () => void,
): () => void {
  const source = new EventSource(`${API_BASE_URL}/jobs/${id}/events`)
  const parse = (event: MessageEvent<string>): ProgressEventData => JSON.parse(event.data) as ProgressEventData
  source.addEventListener('progress', (event) => onProgress(parse(event as MessageEvent<string>)))
  source.addEventListener('complete', (event) => {
    onTerminal(parse(event as MessageEvent<string>))
    source.close()
  })
  source.addEventListener('failed', (event) => {
    onTerminal(parse(event as MessageEvent<string>))
    source.close()
  })
  source.onerror = onConnectionError
  return () => source.close()
}
