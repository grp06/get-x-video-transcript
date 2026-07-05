#!/usr/bin/env python3
"""Download a public X video through x-downloader API calls and transcribe it."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path


API_BASE = "https://api.x-downloader.com"
VALIDATE_URL = f"{API_BASE}/validate"
REQUEST_URL = f"{API_BASE}/request"
DOWNLOAD_STATE_URL = f"{API_BASE}/download"
OPENAI_TRANSCRIPTION_URL = "https://api.openai.com/v1/audio/transcriptions"
DEFAULT_MODEL = "gpt-4o-transcribe"


class SkillError(RuntimeError):
    pass


def http_json(method: str, url: str, payload: dict | None = None, timeout: int = 60) -> dict:
    headers = {
        "user-agent": "Mozilla/5.0 x-video-transcript-skill",
        "origin": "https://x-downloader.com",
        "referer": "https://x-downloader.com/",
    }
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["content-type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise SkillError(f"HTTP {exc.code} from {url}: {detail[:500]}") from exc
    except urllib.error.URLError as exc:
        raise SkillError(f"Network error calling {url}: {exc}") from exc
    try:
        return json.loads(body)
    except json.JSONDecodeError as exc:
        raise SkillError(f"Expected JSON from {url}, got: {body[:500]}") from exc


def validate_url(url: str) -> None:
    parsed = urllib.parse.urlparse(url)
    host = parsed.netloc.lower()
    if not host.endswith(("x.com", "twitter.com")):
        raise SkillError("Expected an x.com or twitter.com URL.")
    result = http_json("POST", VALIDATE_URL, {"url": url})
    if result.get("status") != "ok":
        raise SkillError(f"X Downloader rejected the URL: {result}")


def format_error(response: dict) -> str:
    message = str(response.get("error") or response.get("message") or response)
    lowered = message.lower()
    if "account owner limits" in lowered:
        return "The author limited who can view this post, so the public resolver cannot access it."
    if "withheld" in lowered:
        return "The post appears to be withheld, so the public resolver cannot access it."
    if "moderator hid this post" in lowered:
        return "The post appears to be hidden by moderation, so the public resolver cannot access it."
    if "no video could be found" in lowered or "no status found" in lowered:
        return "No public video was found for that X URL."
    return f"X Downloader could not resolve the video: {message}"


def resolve_video(url: str, poll_seconds: int = 2, max_wait_seconds: int = 90) -> dict:
    response = http_json("POST", REQUEST_URL, {"url": url, "type": ".mp4"})
    deadline = time.time() + max_wait_seconds
    while response.get("status") not in {"finished", "error"}:
        video_id = response.get("_id") or response.get("id")
        if not video_id:
            raise SkillError(f"Resolver returned no job id: {response}")
        if time.time() > deadline:
            raise SkillError("Timed out waiting for X Downloader to finish preparing the video.")
        time.sleep(poll_seconds)
        response = http_json("GET", f"{DOWNLOAD_STATE_URL}/{video_id}")
    if response.get("status") == "error":
        raise SkillError(format_error(response))
    if not response.get("host") or not response.get("filename"):
        raise SkillError(f"Resolver response did not include a downloadable file: {response}")
    return response


def choose_format(response: dict) -> tuple[str, str]:
    formats = response.get("formats") or []
    if formats:
        def pixels(item: dict) -> int:
            match = re.search(r"(\d+)x(\d+)", str(item.get("label", "")))
            return int(match.group(1)) * int(match.group(2)) if match else 0

        selected = max(formats, key=pixels)
        return str(selected.get("host") or response["host"]), str(selected["filename"])
    return str(response["host"]), str(response["filename"])


def download_file(url: str, destination: Path) -> None:
    req = urllib.request.Request(url, headers={"user-agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=180) as resp, destination.open("wb") as out:
            shutil.copyfileobj(resp, out)
    except urllib.error.URLError as exc:
        raise SkillError(f"Could not download resolved video: {exc}") from exc


def find_openai_key(start_dir: Path) -> str:
    env_key = os.environ.get("OPENAI_API_KEY")
    if env_key:
        return env_key.strip().strip('"').strip("'")

    candidates: list[Path] = []
    for parent in [start_dir, *start_dir.parents]:
        candidates.append(parent / ".env")
    home = Path.home()
    candidates.extend([
        home / ".env",
        home / ".zshrc",
        home / ".zprofile",
        home / ".bashrc",
        home / ".bash_profile",
        home / ".profile",
    ])

    seen: set[Path] = set()
    pattern = re.compile(r"^\s*(?:export\s+)?OPENAI_API_KEY\s*=\s*(.+?)\s*$")
    for path in candidates:
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        try:
            for line in path.read_text(errors="ignore").splitlines():
                match = pattern.match(line)
                if not match:
                    continue
                value = match.group(1).strip().strip('"').strip("'")
                if value and not value.startswith("$"):
                    return value
        except OSError:
            continue
    raise SkillError("OPENAI_API_KEY was not found in the environment or common local env files.")


def extract_audio(video_path: Path, audio_path: Path) -> None:
    if shutil.which("ffmpeg") is None:
        raise SkillError("ffmpeg is required but was not found on PATH.")
    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(video_path),
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-b:a",
        "32k",
        str(audio_path),
    ]
    result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if result.returncode != 0:
        raise SkillError(f"ffmpeg failed: {result.stderr[-2000:]}")


def multipart_form(fields: dict[str, str], file_field: str, file_path: Path) -> tuple[bytes, str]:
    boundary = f"----x-video-transcript-{int(time.time() * 1000)}"
    chunks: list[bytes] = []
    for name, value in fields.items():
        chunks.append(f"--{boundary}\r\n".encode())
        chunks.append(f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode())
        chunks.append(str(value).encode())
        chunks.append(b"\r\n")
    chunks.append(f"--{boundary}\r\n".encode())
    chunks.append(
        (
            f'Content-Disposition: form-data; name="{file_field}"; '
            f'filename="{file_path.name}"\r\n'
            "Content-Type: audio/mpeg\r\n\r\n"
        ).encode()
    )
    chunks.append(file_path.read_bytes())
    chunks.append(b"\r\n")
    chunks.append(f"--{boundary}--\r\n".encode())
    return b"".join(chunks), boundary


def transcribe(audio_path: Path, api_key: str, model: str) -> str:
    body, boundary = multipart_form(
        {"model": model, "response_format": "text"},
        "file",
        audio_path,
    )
    req = urllib.request.Request(
        OPENAI_TRANSCRIPTION_URL,
        data=body,
        headers={
            "authorization": f"Bearer {api_key}",
            "content-type": f"multipart/form-data; boundary={boundary}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=300) as resp:
            return resp.read().decode("utf-8").strip()
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise SkillError(f"OpenAI transcription failed with HTTP {exc.code}: {detail[:1000]}") from exc
    except urllib.error.URLError as exc:
        raise SkillError(f"OpenAI transcription request failed: {exc}") from exc


def run(args: argparse.Namespace) -> str:
    validate_url(args.url)
    response = resolve_video(args.url, max_wait_seconds=args.max_wait_seconds)
    host, filename = choose_format(response)
    video_url = f"https://{host}/{filename}"

    work_root = Path(args.keep_dir).expanduser() if args.keep_dir else None
    if work_root:
        work_root.mkdir(parents=True, exist_ok=True)
        temp_context = None
        work_dir = work_root
    else:
        temp_context = tempfile.TemporaryDirectory(prefix="x-video-transcript-")
        work_dir = Path(temp_context.name)

    try:
        video_path = work_dir / "source.mp4"
        audio_path = work_dir / "audio.mp3"
        download_file(video_url, video_path)
        extract_audio(video_path, audio_path)
        api_key = find_openai_key(Path.cwd())
        transcript = transcribe(audio_path, api_key, args.model)
        if args.output:
            Path(args.output).expanduser().write_text(transcript + "\n")
        return transcript
    finally:
        if temp_context is not None:
            temp_context.cleanup()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", help="Public x.com/twitter.com video URL")
    parser.add_argument("--output", help="Optional transcript output path")
    parser.add_argument("--keep-dir", help="Optional directory for intermediate MP4/audio files")
    parser.add_argument("--model", default=DEFAULT_MODEL, help=f"OpenAI transcription model, default: {DEFAULT_MODEL}")
    parser.add_argument("--max-wait-seconds", type=int, default=90, help="Maximum wait for video resolver")
    args = parser.parse_args()
    try:
        transcript = run(args)
    except SkillError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(transcript)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
