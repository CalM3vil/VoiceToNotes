from __future__ import annotations

from io import BytesIO
import time


def upload(client, name: str = "课堂.mp3", content: bytes = b"fake-audio",
           quality_profile: str = "quality"):
    return client.post("/api/v1/jobs",
                       files={"file": (name, BytesIO(content), "audio/mpeg")},
                       data={"qualityProfile": quality_profile})


def test_upload_creates_controlled_job(client, app):
    response = upload(client)
    assert response.status_code == 202
    body = response.json()
    assert body["status"] == "queued"
    assert set(body) == {"id", "status", "progress", "message"}

    job = app.state.repository.get_job(body["id"])
    assert job["original_name"] == "课堂.mp3"
    assert f"uploads/{body['id']}/source.mp3" in job["stored_path"]
    assert job["quality_profile"] == "quality"
    assert job["asr_model"] == "large-v3-turbo"
    assert "file_path" not in body


def test_rejects_unsupported_empty_and_large_files(client, app):
    assert upload(client, "notes.txt").status_code == 400
    assert upload(client, content=b"").status_code == 400
    assert upload(client, content=b"x" * 33).status_code == 413
    assert app.state.repository.list_jobs() == []


def test_worker_completes_job_and_orders_segments(client, app):
    job_id = upload(client).json()["id"]
    assert app.state.worker.process_once() is True

    response = client.get(f"/api/v1/jobs/{job_id}")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "completed"
    assert body["progress"] == 100
    assert [segment["text"] for segment in body["segments"]] == ["大家好。", "这是测试录音。"]
    assert body["qualityProfile"] == "quality"
    assert body["asrModel"] == "large-v3-turbo"
    assert app.state.worker.transcriber.last_model == "large-v3-turbo"
    assert app.state.worker.transcriber.released is True


def test_fast_profile_selects_small_model(client, app):
    job_id = upload(client, quality_profile="fast").json()["id"]
    app.state.worker.process_once()
    assert app.state.repository.get_job(job_id)["asr_model"] == "small"
    assert app.state.worker.transcriber.last_model == "small"


def test_invalid_audio_fails_and_can_retry(client, app):
    job_id = upload(client, content=b"invalid-data").json()["id"]
    app.state.worker.process_once()
    failed = client.get(f"/api/v1/jobs/{job_id}").json()
    assert failed["status"] == "failed"
    assert failed["errorCode"] == "INVALID_AUDIO"

    retried = client.post(f"/api/v1/jobs/{job_id}/retry")
    assert retried.status_code == 202
    assert retried.json()["status"] == "queued"
    assert app.state.repository.get_job(job_id)["attempt"] == 2


def test_retry_rejects_non_failed_and_missing_job(client):
    job_id = upload(client).json()["id"]
    assert client.post(f"/api/v1/jobs/{job_id}/retry").status_code == 409
    assert client.post("/api/v1/jobs/00000000-0000-0000-0000-000000000000/retry").status_code == 404


def test_sse_emits_terminal_event(client, app):
    job_id = upload(client).json()["id"]
    app.state.worker.process_once()
    with client.stream("GET", f"/api/v1/jobs/{job_id}/events") as response:
        content = "".join(response.iter_text())
    assert "event: complete" in content
    assert '"status": "completed"' in content


def test_diarization_assigns_and_renames_speakers(client, app):
    job_id = upload(client).json()["id"]
    app.state.worker.process_once()
    response = client.post(f"/api/v1/jobs/{job_id}/diarization",
                           json={"numSpeakers": 2})
    assert response.status_code == 202
    for _ in range(100):
        body = client.get(f"/api/v1/jobs/{job_id}").json()
        if body["diarizationStatus"] == "completed":
            break
        time.sleep(0.01)
    assert [item["speaker"] for item in body["segments"]] == ["SPEAKER_00", "SPEAKER_01"]
    assert set(body["speakers"]) == {"SPEAKER_00", "SPEAKER_01"}
    renamed = client.put(f"/api/v1/jobs/{job_id}/speakers/SPEAKER_00",
                         json={"displayName": " Charles "})
    assert renamed.status_code == 200
    assert renamed.json()["speakers"]["SPEAKER_00"] == "Charles"


def test_diarization_rejects_invalid_state_and_unknown_speaker(client):
    job_id = upload(client).json()["id"]
    assert client.post(f"/api/v1/jobs/{job_id}/diarization",
                       json={"numSpeakers": 3}).status_code == 422
    assert client.post(f"/api/v1/jobs/{job_id}/diarization",
                       json={"numSpeakers": 2}).status_code == 409
    assert client.put(f"/api/v1/jobs/{job_id}/speakers/SPEAKER_99",
                      json={"displayName": "X"}).status_code == 404


def test_diarization_reports_missing_local_model(client, app):
    job_id = upload(client).json()["id"]
    app.state.worker.process_once()
    app.state.diarizer.available = lambda: False
    response = client.post(f"/api/v1/jobs/{job_id}/diarization",
                           json={"numSpeakers": 2})
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "DIARIZATION_MODEL_UNAVAILABLE"
    assert client.get(f"/api/v1/jobs/{job_id}").json()["status"] == "completed"


def test_summary_generates_validated_citations(client):
    job_id = upload(client).json()["id"]
    client.app.state.worker.process_once()
    response = client.post(f"/api/v1/jobs/{job_id}/summary",
                           json={"template": "lecture"})
    assert response.status_code == 202
    for _ in range(100):
        body = client.get(f"/api/v1/jobs/{job_id}").json()
        if body["summaryStatus"] == "completed":
            break
        time.sleep(0.01)
    assert body["summary"]["title"] == "测试课堂"
    assert body["summary"]["template"] == "lecture"
    assert body["summaryProgress"] == 100
    assert body["summaryMessage"] == "总结完成"
    assert body["summary"]["highlights"][0]["citations"][0] == {
        "segmentId": body["segments"][0]["id"], "start": 0.0, "end": 1.2
    }


def test_summary_rejects_invalid_template_and_unavailable_model(client, app):
    job_id = upload(client).json()["id"]
    app.state.worker.process_once()
    assert client.post(f"/api/v1/jobs/{job_id}/summary",
                       json={"template": "unknown"}).status_code == 422
    app.state.summary_model.available = lambda: False
    response = client.post(f"/api/v1/jobs/{job_id}/summary",
                           json={"template": "conversation"})
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "LOCAL_SUMMARIZER_UNAVAILABLE"


def test_preview_export_conflict_and_audio_are_job_scoped(client, app):
    job_id = upload(client).json()["id"]
    assert client.get(f"/api/v1/jobs/{job_id}/markdown").status_code == 409
    client.app.state.worker.process_once()

    preview = client.get(f"/api/v1/jobs/{job_id}/markdown")
    assert preview.status_code == 200
    body = preview.json()
    assert body["relativePath"] == "1_Resources/语音转写/课堂.md"
    assert body["exists"] is False
    assert "?job=" + job_id in body["markdown"]

    audio = client.get(f"/api/v1/jobs/{job_id}/audio")
    assert audio.status_code == 200
    assert audio.content == b"fake-audio"
    partial_audio = client.get(f"/api/v1/jobs/{job_id}/audio",
                               headers={"Range": "bytes=0-3"})
    assert partial_audio.status_code == 206
    assert partial_audio.content == b"fake"

    exported = client.post(f"/api/v1/jobs/{job_id}/export", json={})
    assert exported.status_code == 200
    target = app.state.settings.obsidian_vault / exported.json()["relativePath"]
    assert target.read_text(encoding="utf-8") == body["markdown"]
    assert client.post(f"/api/v1/jobs/{job_id}/export", json={}).status_code == 409
    overwritten = client.post(f"/api/v1/jobs/{job_id}/export",
                              json={"overwrite": True})
    assert overwritten.status_code == 200
    assert overwritten.json()["overwritten"] is True
    assert not list(target.parent.glob("*.tmp"))


def test_export_request_rejects_path_fields(client):
    job_id = upload(client).json()["id"]
    client.app.state.worker.process_once()
    response = client.post(f"/api/v1/jobs/{job_id}/export",
                           json={"overwrite": False, "path": "/tmp/escape.md"})
    assert response.status_code == 422


def test_segment_correction_preserves_machine_text_and_can_restore(client):
    job_id = upload(client).json()["id"]
    client.app.state.worker.process_once()
    initial = client.get(f"/api/v1/jobs/{job_id}").json()
    segment = initial["segments"][0]

    corrected = client.put(
        f"/api/v1/jobs/{job_id}/segments/{segment['id']}",
        json={"text": "大家好，这是人工校对。", "expectedRevision": 0},
    )
    assert corrected.status_code == 200
    body = corrected.json()
    assert body["transcriptRevision"] == 1
    assert body["segments"][0]["text"] == "大家好，这是人工校对。"
    assert body["segments"][0]["machineText"] == "大家好。"
    assert body["segments"][0]["corrected"] is True
    assert body["segments"][0]["editedAt"] is not None

    unchanged = client.put(
        f"/api/v1/jobs/{job_id}/segments/{segment['id']}",
        json={"text": "大家好，这是人工校对。", "expectedRevision": 1},
    ).json()
    assert unchanged["transcriptRevision"] == 1

    restored = client.put(
        f"/api/v1/jobs/{job_id}/segments/{segment['id']}",
        json={"text": segment["machineText"], "expectedRevision": 1},
    ).json()
    assert restored["transcriptRevision"] == 2
    assert restored["segments"][0]["corrected"] is False
    assert restored["segments"][0]["editedAt"] is None


def test_segment_correction_rejects_stale_revision_and_cross_job_segment(client):
    first_id = upload(client, name="first.mp3").json()["id"]
    second_id = upload(client, name="second.mp3").json()["id"]
    client.app.state.worker.process_once()
    client.app.state.worker.process_once()
    first = client.get(f"/api/v1/jobs/{first_id}").json()
    second = client.get(f"/api/v1/jobs/{second_id}").json()

    assert client.put(
        f"/api/v1/jobs/{first_id}/segments/{first['segments'][0]['id']}",
        json={"text": "第一次修改", "expectedRevision": 0},
    ).status_code == 200
    conflict = client.put(
        f"/api/v1/jobs/{first_id}/segments/{first['segments'][1]['id']}",
        json={"text": "旧页面修改", "expectedRevision": 0},
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "TRANSCRIPT_REVISION_CONFLICT"
    assert client.put(
        f"/api/v1/jobs/{first_id}/segments/{second['segments'][0]['id']}",
        json={"text": "跨任务修改", "expectedRevision": 1},
    ).status_code == 404
    assert client.put(
        f"/api/v1/jobs/{first_id}/segments/{first['segments'][0]['id']}",
        json={"text": "   ", "expectedRevision": 1},
    ).status_code == 422


def test_correction_marks_summary_stale_and_export_uses_current_text(client):
    job_id = upload(client).json()["id"]
    client.app.state.worker.process_once()
    client.post(f"/api/v1/jobs/{job_id}/summary", json={"template": "lecture"})
    for _ in range(100):
        before = client.get(f"/api/v1/jobs/{job_id}").json()
        if before["summaryStatus"] == "completed":
            break
        time.sleep(0.01)
    segment = before["segments"][0]
    after = client.put(
        f"/api/v1/jobs/{job_id}/segments/{segment['id']}",
        json={"text": "人工修订后的正文。", "expectedRevision": 0},
    ).json()
    assert after["summaryStale"] is True
    assert after["summary"]["sourceRevision"] == 0
    preview = client.get(f"/api/v1/jobs/{job_id}/markdown").json()["markdown"]
    assert "人工修订后的正文。" in preview
    assert "正文已修改，原总结已过期，请重新生成。" in preview
    assert "这是一段测试录音。" not in preview

    client.post(f"/api/v1/jobs/{job_id}/summary", json={"template": "lecture"})
    for _ in range(100):
        refreshed = client.get(f"/api/v1/jobs/{job_id}").json()
        if refreshed["summaryStatus"] == "completed":
            break
        time.sleep(0.01)
    assert refreshed["summaryStale"] is False
    assert refreshed["summary"]["sourceRevision"] == 1


def test_correction_is_locked_while_summary_is_queued(client, app):
    job_id = upload(client).json()["id"]
    app.state.worker.process_once()
    job = app.state.repository.start_summary(job_id)
    segment_id = job["segments"][0]["id"]
    response = client.put(
        f"/api/v1/jobs/{job_id}/segments/{segment_id}",
        json={"text": "不应写入", "expectedRevision": 0},
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "CORRECTION_LOCKED"
    current = client.get(f"/api/v1/jobs/{job_id}").json()
    assert current["segments"][0]["text"] == "大家好。"
    assert current["transcriptRevision"] == 0


def test_reference_marking_is_explicit_idempotent_and_cleared_by_edit(client):
    job_id = upload(client).json()["id"]
    client.app.state.worker.process_once()
    initial = client.get(f"/api/v1/jobs/{job_id}").json()
    segment = initial["segments"][0]

    marked = client.put(
        f"/api/v1/jobs/{job_id}/segments/{segment['id']}/reference",
        json={"verified": True, "expectedRevision": 0},
    )
    assert marked.status_code == 200
    marked_body = marked.json()
    assert marked_body["transcriptRevision"] == 0
    assert marked_body["segments"][0]["referenceVerified"] is True
    assert marked_body["segments"][0]["referenceVerifiedAt"] is not None

    repeated = client.put(
        f"/api/v1/jobs/{job_id}/segments/{segment['id']}/reference",
        json={"verified": True, "expectedRevision": 0},
    ).json()
    assert repeated["segments"][0]["referenceVerifiedAt"] == marked_body["segments"][0]["referenceVerifiedAt"]

    evaluation = client.get(f"/api/v1/jobs/{job_id}/evaluation").json()
    assert evaluation["status"] == "insufficient"
    assert evaluation["verifiedSegments"] == 1
    assert evaluation["cer"] == 0.0

    edited = client.put(
        f"/api/v1/jobs/{job_id}/segments/{segment['id']}",
        json={"text": "人工参考正文", "expectedRevision": 0},
    ).json()
    assert edited["segments"][0]["referenceVerified"] is False
    assert client.get(f"/api/v1/jobs/{job_id}/evaluation").json()["cer"] is None


def test_reference_marking_rejects_stale_revision_and_cross_job_segment(client):
    first_id = upload(client, name="first.mp3").json()["id"]
    second_id = upload(client, name="second.mp3").json()["id"]
    client.app.state.worker.process_once()
    client.app.state.worker.process_once()
    first = client.get(f"/api/v1/jobs/{first_id}").json()
    second = client.get(f"/api/v1/jobs/{second_id}").json()
    client.put(
        f"/api/v1/jobs/{first_id}/segments/{first['segments'][0]['id']}",
        json={"text": "先修改", "expectedRevision": 0},
    )
    conflict = client.put(
        f"/api/v1/jobs/{first_id}/segments/{first['segments'][0]['id']}/reference",
        json={"verified": True, "expectedRevision": 0},
    )
    assert conflict.status_code == 409
    assert client.put(
        f"/api/v1/jobs/{first_id}/segments/{second['segments'][0]['id']}/reference",
        json={"verified": True, "expectedRevision": 1},
    ).status_code == 404


def test_bulk_confirm_corrections_is_explicit_scoped_and_idempotent(client):
    job_id = upload(client).json()["id"]
    client.app.state.worker.process_once()
    initial = client.get(f"/api/v1/jobs/{job_id}").json()
    first, second = initial["segments"]
    client.put(
        f"/api/v1/jobs/{job_id}/segments/{second['id']}/reference",
        json={"verified": True, "expectedRevision": 0},
    )
    corrected = client.put(
        f"/api/v1/jobs/{job_id}/segments/{first['id']}",
        json={"text": "人工确认正文", "expectedRevision": 0},
    ).json()

    assert client.post(
        f"/api/v1/jobs/{job_id}/references/confirm-corrections",
        json={"confirmed": False, "expectedRevision": 1},
    ).status_code == 422
    result = client.post(
        f"/api/v1/jobs/{job_id}/references/confirm-corrections",
        json={"confirmed": True, "expectedRevision": 1},
    )
    assert result.status_code == 200
    body = result.json()
    assert body["newlyVerified"] == 1
    assert body["correctedSegments"] == 1
    assert body["job"]["transcriptRevision"] == 1
    assert all(segment["referenceVerified"] for segment in body["job"]["segments"])

    repeated = client.post(
        f"/api/v1/jobs/{job_id}/references/confirm-corrections",
        json={"confirmed": True, "expectedRevision": 1},
    ).json()
    assert repeated["newlyVerified"] == 0
    conflict = client.post(
        f"/api/v1/jobs/{job_id}/references/confirm-corrections",
        json={"confirmed": True, "expectedRevision": 0},
    )
    assert conflict.status_code == 409
    assert corrected["transcriptRevision"] == 1
