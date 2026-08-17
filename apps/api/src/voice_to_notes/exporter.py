from __future__ import annotations

import json
import os
import re
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote, urlencode


def timestamp(seconds: float) -> str:
    total = int(seconds)
    return f"{total // 60:02d}:{total % 60:02d}"


def safe_note_name(original_name: str) -> str:
    stem = Path(original_name).stem
    stem = re.sub(r'[\\/:*?"<>|\x00-\x1f\x7f]', "-", stem).strip(" .")
    return (stem[:180] or "语音笔记") + ".md"


def yaml_string(value: object) -> str:
    return json.dumps(str(value), ensure_ascii=False)


def playback_url(web_url: str, job_id: str, seconds: float) -> str:
    query = urlencode({"job": job_id, "t": f"{seconds:.3f}"})
    return f"{web_url.rstrip('/')}?{query}"


def render_markdown(job: dict, web_url: str,
                    quality_note: str = "机器转写初稿，请结合原音校对。") -> str:
    summary = job.get("summary")
    title = summary["title"] if summary else Path(job["original_name"]).stem

    def link(seconds: float) -> str:
        return f"[{timestamp(seconds)}]({playback_url(web_url, job['id'], seconds)})"

    lines = [
        "---",
        f"title: {yaml_string(title)}",
        f"source_file: {yaml_string(job['original_name'])}",
        f"transcribed_at: {yaml_string(job['updated_at'])}",
        "status: 机器初稿待校对",
        "tags:",
        "  - 语音转写",
        "---",
        "",
        f"# {title}",
        "",
        "> [!warning] 转写质量",
        f"> {quality_note}",
        "",
        "## 内容提要（模型初稿）",
        "",
    ]
    if summary and not job.get("summary_stale", False):
        lines.extend([summary["overview"], "", "### 重点", ""])
        for item in summary["highlights"]:
            citations = " ".join(link(citation["start"]) for citation in item["citations"])
            lines.append(f"- {item['text']} {citations}".rstrip())
        if summary["action_items"]:
            lines.extend(["", "### 行动项", ""])
            for item in summary["action_items"]:
                citations = " ".join(link(citation["start"]) for citation in item["citations"])
                lines.append(f"- {item['text']} {citations}".rstrip())
    else:
        lines.append("正文已修改，原总结已过期，请重新生成。" if summary else "尚未生成总结。")
    lines.extend(["", "## 带时间戳转写（机器初稿）", ""])
    speakers = job.get("speakers", {})
    for segment in job["segments"]:
        speaker = segment.get("speaker")
        prefix = f"**{speakers.get(speaker, speaker)}：** " if speaker else ""
        lines.append(f"- {link(segment['start'])} {prefix}{segment['text']}")
    lines.extend([
        "", "## 处理信息", "",
        f"- 任务 ID：`{job['id']}`",
        f"- 转写片段：{len(job['segments'])}",
        f"- 说话人：{len(speakers)}",
    ])
    return "\n".join(lines) + "\n"


@dataclass(frozen=True)
class ExportPreview:
    markdown: str
    file_name: str
    relative_path: str
    exists: bool


class ExportConflictError(Exception):
    pass


class ObsidianExporter:
    def __init__(self, vault: Path, export_dir: Path, web_url: str):
        self.vault = vault.expanduser().resolve()
        self.export_root = (self.vault / export_dir).resolve()
        if not self.export_root.is_relative_to(self.vault):
            raise ValueError("Obsidian export directory escapes vault")
        self.web_url = web_url
        self._lock = threading.Lock()

    def preview(self, job: dict) -> ExportPreview:
        file_name = safe_note_name(job["original_name"])
        target = self._target(file_name)
        relative = target.relative_to(self.vault).as_posix()
        return ExportPreview(render_markdown(job, self.web_url), file_name,
                             relative, target.exists())

    def export(self, job: dict, overwrite: bool) -> tuple[ExportPreview, bool, str]:
        preview = self.preview(job)
        target = self._target(preview.file_name)
        self.export_root.mkdir(parents=True, exist_ok=True)
        temporary: Path | None = None
        with self._lock:
            existed = target.exists()
            if existed and not overwrite:
                raise ExportConflictError(target.name)
            try:
                descriptor, name = tempfile.mkstemp(
                    prefix=f".{target.name}.", suffix=".tmp", dir=self.export_root
                )
                temporary = Path(name)
                with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
                    handle.write(preview.markdown)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(temporary, target)
                temporary = None
                directory_fd = os.open(self.export_root, os.O_RDONLY)
                try:
                    os.fsync(directory_fd)
                finally:
                    os.close(directory_fd)
            finally:
                if temporary is not None:
                    temporary.unlink(missing_ok=True)
        uri = "obsidian://open?" + urlencode({
            "vault": self.vault.name,
            "file": preview.relative_path.removesuffix(".md"),
        }, quote_via=quote)
        return preview, existed, uri

    def _target(self, file_name: str) -> Path:
        target = (self.export_root / file_name).resolve()
        if target.parent != self.export_root or not target.is_relative_to(self.vault):
            raise ValueError("invalid export target")
        return target
