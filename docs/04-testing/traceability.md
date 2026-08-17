# 追踪矩阵

| Slice | Requirement | Rules | Contract | Tests | Status |
|---|---|---|---|---|---|
| SLICE-01 | VTN-UPLOAD-01 | BR-FILE-01, BR-PATH-01 | POST /jobs | `test_upload_*`, `test_rejects_*` passed; real M4A accepted | Done |
| SLICE-01 | VTN-JOB-01 | BR-JOB-01, BR-GPU-01 | GET/POST retry | worker/retry tests passed; CUDA job completed | Done |
| SLICE-01 | VTN-PROGRESS-01 | BR-LOG-01 | GET /events | SSE terminal test passed | Done |
| SLICE-01 | VTN-TRANSCRIPT-01 | BR-PRIVACY-01 | GET /jobs/{id} | segment/domain tests passed; real audio produced 34 segments | Done |
| SLICE-02 | VTN-SPEAKER-01 | BR-SPEAKER-01/03, BR-PRIVACY-01 | POST /jobs/{id}/diarization | automated tests passed; 74:59 real audio produced two speakers | Done |
| SLICE-02 | VTN-SPEAKER-02 | BR-SPEAKER-02 | PUT /jobs/{id}/speakers/{label} | rename validation/API test and Vue build passed | Done |
| SLICE-05 | VTN-EXPORT-01 | BR-EXPORT-01 | GET /jobs/{id}/markdown | renderer/API tests; real preview/file SHA-256 equal | Done |
| SLICE-05 | VTN-EXPORT-02 | BR-PATH-02, BR-EXPORT-02 | POST /jobs/{id}/export | path-field rejection, conflict, overwrite and no-temp tests passed | Done |
| SLICE-05 | VTN-EXPORT-03 | BR-PATH-02 | GET /jobs/{id}/audio | job-scoped audio API test and Vue production build passed | Done |
| SLICE-06 | VTN-CORRECTION-01 | BR-CORRECTION-01/02 | PUT /jobs/{id}/segments/{segmentId} | edit/idempotent/restore API tests and cloned real job passed | Done |
| SLICE-06 | VTN-CORRECTION-02 | BR-CORRECTION-03 | PUT segment errors | stale revision, cross-job, empty and summary-lock tests passed | Done |
| SLICE-06 | VTN-CORRECTION-03 | BR-SUMMARY-08 | Job/Summary version fields, Markdown preview | stale/export/regenerate tests and Vue build passed | Done |
| SLICE-07 | VTN-EVAL-01 | BR-EVAL-01/02 | PUT segment reference | explicit/idempotent/stale/cross-job tests and real clone passed | Done |
| SLICE-07 | VTN-EVAL-02 | BR-EVAL-03/04 | GET job evaluation | normalization, known counts and empty-reference tests passed | Done |
| SLICE-07 | VTN-EVAL-03 | BR-EVAL-04 | evaluation status/coverage | 600-second boundary test and Vue build passed | Done |
| SLICE-08 | VTN-EVAL-04 | BR-EVAL-05/06 | POST confirm-corrections | explicit/scoped/idempotent API test; 205 formal marks added | Done |
| SLICE-08 | VTN-REGENERATE-01 | BR-SUMMARY-08, BR-EXPORT-01/02 | summary + markdown/export | revision 214 match and exported hash equality | Done |
