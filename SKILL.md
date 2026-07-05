---
name: get-x-video-transcript
description: Download a public X/Twitter video via x-downloader.com-compatible API calls, extract its audio, and transcribe it with an OpenAI API key found on the user's computer. Use when the user asks to transcribe, summarize from audio, or get text from an X/Twitter video URL and wants the final output to be a transcript rather than a saved video.
---

# Get X Video Transcript

## Quick Start

Use the bundled script for the full workflow:

```bash
python3 ~/.codex/skills/x-video-transcript/scripts/x_video_transcript.py "https://x.com/user/status/123"
```

By default, print only the transcript to stdout. Use `--output transcript.txt` to save the transcript. Use `--keep-dir path` only when the user wants intermediate MP4/audio artifacts retained.

## Workflow

1. Resolve the public X video with the observed X Downloader API:
   - `POST https://api.x-downloader.com/validate` with `{"url": "..."}`
   - `POST https://api.x-downloader.com/request` with `{"url": "...", "type": ".mp4"}`
   - If the request is pending, poll `GET https://api.x-downloader.com/download/{_id}` until `status` is `finished`.
2. Download the highest-resolution returned MP4 format from `https://{host}/{filename}`.
3. Extract mono speech audio with `ffmpeg`.
4. Transcribe with OpenAI's audio transcription endpoint using an API key found locally.
5. Return the text transcript as the final output.

## Key Handling

Never print or store API keys. The script checks, in order:

- `OPENAI_API_KEY` in the current environment
- common local shell/env files such as `.env`, `~/.env`, `~/.zshrc`, `~/.bashrc`, and `~/.bash_profile`

If no key is found, ask the user where their key is stored or ask them to export `OPENAI_API_KEY`.

## Constraints

Use this for public X/Twitter videos only. Do not attempt to bypass private, restricted, or login-only content. If the resolver reports errors like author limits, withheld content, moderator-hidden posts, or no video found, explain that the public resolver cannot access it.

Require `ffmpeg` to be installed. If it is missing, install it only with user approval or ask the user to install it.

## Script

`scripts/x_video_transcript.py` performs the complete process with only Python standard library plus the local `ffmpeg` binary.
