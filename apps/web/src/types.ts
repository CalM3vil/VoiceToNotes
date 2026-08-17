export type JobStatus = 'queued' | 'probing' | 'transcribing' | 'completed' | 'failed'
export type DiarizationStatus = 'not_started' | 'queued' | 'processing' | 'completed' | 'failed'
export type SummaryStatus = 'not_started' | 'queued' | 'processing' | 'completed' | 'failed'
export type SummaryTemplate = 'conversation' | 'lecture' | 'meeting' | 'talk'
export type QualityProfile = 'fast' | 'quality'

export interface TranscriptSegment {
  id: number
  start: number
  end: number
  text: string
  machineText: string
  editedAt: string | null
  corrected: boolean
  referenceVerified: boolean
  referenceVerifiedAt: string | null
  speaker: string | null
}

export interface Job {
  id: string
  originalName: string
  status: JobStatus
  progress: number
  message: string
  errorCode: string | null
  errorMessage: string | null
  attempt: number
  createdAt: string
  updatedAt: string
  qualityProfile: QualityProfile | null
  asrModel: string | null
  transcriptRevision: number
  diarizationStatus: DiarizationStatus
  diarizationError: string | null
  speakers: Record<string, string>
  summaryStatus: SummaryStatus
  summaryError: string | null
  summaryProgress: number
  summaryMessage: string
  summary: Summary | null
  summaryStale: boolean
  segments: TranscriptSegment[]
}

export interface Citation { segmentId: number; start: number; end: number }
export interface SummaryItem { text: string; citations: Citation[] }
export interface Summary {
  template: SummaryTemplate
  model: string
  promptVersion: string
  title: string
  overview: string
  sourceRevision: number
  highlights: SummaryItem[]
  actionItems: SummaryItem[]
  createdAt: string
}

export interface JobCreated {
  id: string
  status: JobStatus
  progress: number
  message: string
}

export interface ProgressEventData {
  status: JobStatus
  progress: number
  message: string
  errorCode: string | null
  errorMessage: string | null
}

export interface ApiError {
  error: {
    code: string
    message: string
  }
}

export interface MarkdownPreview {
  markdown: string
  fileName: string
  relativePath: string
  exists: boolean
}

export interface ExportResult {
  relativePath: string
  obsidianUri: string
  overwritten: boolean
}

export interface SegmentEvaluation {
  segmentId: number
  start: number
  end: number
  referenceCharacters: number
  hits: number
  substitutions: number
  deletions: number
  insertions: number
  cer: number | null
}

export interface Evaluation {
  status: 'insufficient' | 'ready'
  targetSeconds: number
  verifiedSeconds: number
  coverage: number
  verifiedSegments: number
  referenceCharacters: number
  hits: number
  substitutions: number
  deletions: number
  insertions: number
  cer: number | null
  segmentResults: SegmentEvaluation[]
}

export interface ConfirmCorrectionsResult {
  job: Job
  newlyVerified: number
  correctedSegments: number
}
