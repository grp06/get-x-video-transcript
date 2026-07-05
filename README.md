# Get X Video Transcript

An Agent Skill for turning a public X/Twitter video URL into a plain text transcript.

Paste a post URL, and the skill does the boring parts: resolve the public video, download the best MP4 it can find, extract speech-friendly audio with `ffmpeg`, send that audio to OpenAI transcription, and return text. No video file is the final product; the transcript is.

## What is in here

This repo is laid out as an installable Agent Skill:

```text
get-x-video-transcript/
├── SKILL.md
├── agents/
│   └── openai.yaml
└── scripts/
    └── x_video_transcript.py
```

The `SKILL.md` stays intentionally short so an agent can load only the workflow it needs. The repeatable, fiddly work lives in `scripts/x_video_transcript.py`, which keeps the behavior easier to test and less likely to drift.

That shape follows the current Agent Skills pattern: a skill is a folder with `SKILL.md`, optional scripts, and optional resources. Codex and other skills-compatible agents use the skill metadata for discovery, then load the full instructions only when the task matches.

## Install

Clone this repo into your Codex skills directory:

```bash
mkdir -p ~/.codex/skills
git clone https://github.com/grp06/get-x-video-transcript.git ~/.codex/skills/get-x-video-transcript
```

Restart Codex if it does not notice the new skill right away.

## Requirements

- Python 3.10+
- `ffmpeg` on your `PATH`
- An OpenAI API key available on your computer

The script looks for `OPENAI_API_KEY` in the current environment first. If it is not exported, it checks common local env files such as `.env`, `~/.env`, `~/.zshrc`, and `~/.bashrc`.

It never prints the key, writes it to disk, or commits anything. Please still keep your own `.env` files out of Git.

## Use

Ask Codex something like:

```text
Use get-x-video-transcript to transcribe https://x.com/someone/status/1234567890
```

Or run the script directly:

```bash
python3 ~/.codex/skills/get-x-video-transcript/scripts/x_video_transcript.py "https://x.com/someone/status/1234567890"
```

To write the transcript to a file:

```bash
python3 ~/.codex/skills/get-x-video-transcript/scripts/x_video_transcript.py \
  "https://x.com/someone/status/1234567890" \
  --output transcript.txt
```

By default, temporary MP4/audio files are deleted. If you want to inspect them:

```bash
python3 ~/.codex/skills/get-x-video-transcript/scripts/x_video_transcript.py \
  "https://x.com/someone/status/1234567890" \
  --keep-dir work/example
```

## How it works

The skill uses the same public flow exposed by x-downloader.com’s frontend:

1. `POST https://api.x-downloader.com/validate`
2. `POST https://api.x-downloader.com/request`
3. `GET https://api.x-downloader.com/download/{id}` when polling is needed
4. Download the highest-resolution MP4 returned by the resolver
5. Extract mono MP3 audio with `ffmpeg`
6. Send the audio to OpenAI’s transcription endpoint
7. Print the text transcript

This is intentionally a small tool, not a general video archiver.

## Boundaries

This only targets public X/Twitter videos. It does not try to bypass private accounts, login-only posts, author visibility limits, withheld content, or moderation restrictions.

The x-downloader API is an unofficial dependency. If that service changes its endpoints or response shape, this skill may need an update.

Also: make sure you have the rights to download and transcribe the media you use this with. The tool gives you a transcript; it does not give you permission.

## Why this is a skill

This task has a lot of small steps that are easy for an agent to re-invent slightly differently every time. Packaging it as a skill gives the agent a tight workflow, while the script handles the fragile parts deterministically.

The result is boring in a good way: one URL in, transcript text out.

## References

- Agent Skills overview: https://agentskills.io/home
- Agent Skills best practices: https://agentskills.io/skill-creation/best-practices
- Using scripts in Agent Skills: https://agentskills.io/skill-creation/using-scripts
- Codex Agent Skills docs: https://developers.openai.com/codex/skills
