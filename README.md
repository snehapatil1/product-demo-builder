<h1 align="center">DemoPro</h1>

<p align="center">
  <b>Product Demo Builder</b> (<code>product-demo-builder</code>)<br>
  Turns your product's click steps and documents into a narrated demo video of the real product.
</p>

<p align="center">
  <img src="docs/media/demopro-home.gif" alt="The DemoPro home page" width="720">
</p>

Product Demo Builder turns documented click steps and a product's documentation into polished, narrated demo videos tailored to each audience. You define the workflow and the docs once, then the app records the product, writes a grounded narration script for your chosen audience, and renders shareable videos.

New to DemoPro? Start with the [User Guide](docs/USER_GUIDE.md).

## Contents

- [Why DemoPro](#why-demopro)
- [Key features](#key-features)
- [How it works](#how-it-works)
- [Screenshot tour](#screenshot-tour)
- [Tech stack](#tech-stack)
- [Models and endpoints](#models-and-endpoints)
- [Project structure](#project-structure)
- [Quick Start](#quick-start)
  - [1. Requirements](#1-requirements)
  - [2. Install](#2-install)
  - [3. Configure .env](#3-configure-env)
  - [4. Start the apps](#4-start-the-apps)
- [Make a demo in 6 steps](#make-a-demo-in-6-steps)
- [Run the tests](#run-the-tests)
  - [Sample project for testing](#sample-project-for-testing)
- [Documentation](#documentation)
- [Security and privacy](#security-and-privacy)
- [Limitations](#limitations)
- [Team](#team)

## Why DemoPro

**The problem.** A good product demo video usually takes days and several people: someone plans the clicks, someone records the screen, someone writes and records the narration, and someone edits it all together. The finished video goes out of date with every product change, and one video rarely fits every audience. An executive, an engineer, a new user and an investor each need to hear something different.

**What DemoPro does about it.** You describe the clicks once, in plain language, and upload your own product documents. DemoPro then opens your web product in a real browser, performs the steps, and records the screen. It writes a narration for the audience you choose, based on your documents, and lets a person review and approve every line before it builds the video with a voiceover and captions. When the product changes, you can make a new version of the same demo.

**Real footage only.** DemoPro records the real web product in a browser. It never generates fake footage: every frame in the video comes from the recording. It works only with web-based products that open at a web address, not with desktop or phone apps.

## Key features

- **Automated browser recording.** DemoPro performs each click step in Chromium with a visible cursor, and records the screen and a screenshot per step.
- **Screen checks with a vision model.** After each step, a vision model compares the screenshot with the expected screen you described.
- **Scripts grounded in your own documents (RAG).** Your PDF, Markdown and text files are indexed, and the narration for each step is written from the matching parts. An AI check then flags any line the documents don't support.
- **Audience-specific narration.** Choose Executive, Technical, New user or Investor, and rewrite the whole script for another audience in one click.
- **Human review and approval.** Edit, rewrite or approve each segment. The video can only be built once every segment is approved.
- **Voiceover and captions.** The narration is spoken by a text-to-speech model, and every video comes with a downloadable captions file (SRT).
- **Three export presets.** Social — 60 seconds (square), Website — 3 minutes (widescreen) and Full walkthrough (widescreen, no time limit).
- **Version history.** Save each finished video as a version, view or download older versions, and create a new version when the product changes.

## How it works

```mermaid
flowchart LR
    S["1. Setup<br/>click steps, documents, brief"] --> R["2. Record<br/>browser performs each step"]
    R --> W["3. Script<br/>narration for each step"]
    W --> V["4. Review<br/>edit and approve"]
    V --> B["5. Build video<br/>voiceover and captions"]
    B --> O["6. Output<br/>watch, download, versions"]
    O -.->|Create New Version| R

    S -->|uploads| D[("Product documents")]
    D --> I["Document index<br/>(ChromaDB)"]
    I -->|matching parts per step| W

    CHAT{{"Chat model"}} -.->|plans each click| R
    VIS{{"Vision model"}} -.->|checks each screen| R
    EMB{{"Embeddings model"}} -.->|indexes documents| I
    CHAT -.->|writes and checks narration| W
    TTS{{"Text-to-speech model"}} -.->|speaks the narration| B
```

The four screens in the app follow the same order: **Dashboard** (your projects), **Setup** (step 1), **Review** (steps 2 to 5) and **Output** (step 6).

## Screenshot tour

**Dashboard.** Your projects at a glance, with their status, and a short guided tour of the app.

<img src="docs/ui-screenshots/dashboard.png" alt="The Dashboard screen" width="720">

**Setup.** Enter the demo name, the product's web address, the click steps, the product documents and the demo brief (audience, length, tone and goal).

<img src="docs/ui-screenshots/setup.png" alt="The Setup screen" width="720">

**Review.** Record the product, write the script, then edit, rewrite and approve each segment next to its screenshot before building the video.

<img src="docs/ui-screenshots/review-project.png" alt="The Review screen" width="720">

**Output.** Watch and download the video and its captions, save versions, browse the version history and create a new version.

<img src="docs/ui-screenshots/output.png" alt="The Output screen" width="720">

## Tech stack

| Area | Tool |
|---|---|
| Language | Python 3.11 |
| User interface | Streamlit |
| Browser recording | Playwright with Chromium |
| AI model calls | OpenAI Python client, pointed at the class endpoints |
| Document reading and search | pypdf and ChromaDB |
| Video and audio | MoviePy and FFmpeg |
| Images | Pillow |
| Settings | python-dotenv (`.env` file) |
| Sample product (Tasklane) | Flask |
| Tests | pytest |

## Models and endpoints

DemoPro uses four class endpoints. The addresses, ports and model names below come from `.env.example`; replace `CLASS_HOST` with the server address from class. Model names must match the ids each server lists at `<base url>/models`.

| Role | Setting | Address in `.env.example` | Port | Model in `.env.example` |
|---|---|---|---|---|
| Chat (plans clicks, writes and checks the script) | `LLM_BASE_URL`, `LLM_MODEL` | `http://CLASS_HOST:9000/v1` | 9000 | `DeepSeek-V4-Flash-0731` |
| Vision (checks each recorded screen) | `VISION_BASE_URL`, `VISION_MODEL` | `http://CLASS_HOST:9001/v1` | 9001 | `cyankiwi/Qwen3.6-35B-A3B-AWQ-4bit` |
| Embeddings (indexes and searches documents) | `EMBED_BASE_URL`, `EMBED_MODEL` | `http://CLASS_HOST:9002/v1` | 9002 | `nvidia/Nemotron-3-Embed-1B-BF16` |
| Text-to-speech (voiceover) | `TTS_BASE_URL`, `TTS_MODEL` | `http://CLASS_HOST:9008/v1` | 9008 | `chatterbox-v3` |

Optional: `TTS_VOICE` picks the voice for the text-to-speech endpoint, either `default` (the bundled voice) or an id from `<TTS_BASE_URL>/voices`.

Local addresses: the DemoPro app runs at http://localhost:8501 and the Tasklane sample product at http://localhost:8600.

## Project structure

```text
product-demo-builder/
├── app.py              Starts the app and shows the Dashboard
├── config.py           Loads every setting from .env
├── pages/              The Setup, Review and Output screens
├── core/               Recording, screen checks, document search, script writing,
│                       voiceover, video building and version history
├── sample_app/         Tasklane, the sample web product, and its documents
├── tests/              Automated tests, manual check scripts and a sample project
├── docs/               User Guide, screenshots and the home page GIF
├── assets/             App icon, fonts and Dashboard styles
├── data/projects/      Your demo projects, one folder each (local only, not committed)
├── GOVERNANCE.md       What data is used, where it goes, and human approval
├── PROGRESS.md         Build notes for each project phase
├── requirements.txt    Python packages
└── .env.example        Template for your .env settings
```

## Quick Start

Follow these four steps in order. Each command block can be copied as it is.

### 1. Requirements

- Python 3.11 (the project is tested with `python3.11`)
- FFmpeg (`ffmpeg -version` should work in the terminal)
- A configured `.env` with the class endpoint addresses and a demo login (see below)

### 2. Install

From this folder, inside a virtual environment:

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium
```

### 3. Configure .env

Copy `.env.example` to `.env`, then fill in:

- `LLM_BASE_URL`, `VISION_BASE_URL`, `EMBED_BASE_URL`, `TTS_BASE_URL` — the class endpoint addresses (see the course materials for the exact values), plus `LLM_MODEL`, `VISION_MODEL`, `EMBED_MODEL`, `TTS_MODEL`.
- `API_KEY` — the class API key if the endpoints require one.
- `DEMO_USERNAME` and `DEMO_PASSWORD` — the demo login of the product you record. These are read only from `.env` and are never written to any project file or log. When a recording needs to sign in, capture replaces the `{{DEMO_USERNAME}}` / `{{DEMO_PASSWORD}}` placeholders with these values at the moment of typing. Replay (including Create New Version) types them only on the project's own origin, and the password only into a password field. The password is never sent to any model; the username can appear in the screenshots sent to the vision model, because it is typed on screen. Never commit `.env`.

```bash
cp .env.example .env
```

### 4. Start the apps

1. **Sample app** (Tasklane, the web product we record demos of) — in its own terminal, it runs at http://localhost:8600:

   ```bash
   python sample_app/app.py
   ```

   Data is kept in memory. Restart the app or open http://localhost:8600/reset to restore the original sample data before a new recording.

2. **Main app** (Streamlit) — in another terminal:

   ```bash
   streamlit run app.py
   ```

   Open http://localhost:8501. The three screens are Setup, Review and Output.

   The app opens on the Dashboard, which lists your projects.

## Make a demo in 6 steps

1. **Set up** (Setup screen): start a new draft, enter a demo name, the product URL (e.g. `http://localhost:8600`), tick *Login required*, add the click steps (one row per action with an expected screen — or paste them as numbered lines), upload product documentation (PDF, Markdown or text), and choose the audience, export preset, tone and demo goal. Click **Save project**.
2. **Start the product** on the URL from step 1 (if it is the sample app, open http://localhost:8600/reset first so the demo starts from a clean state).
3. **Record** (Review screen): click **Record product** — the app opens the product in Chromium, performs every step with a visible cursor, captures a video and screenshots, and verifies each screen. To reuse the actions from a previous recording without planning again, tick *Replay saved actions* first.
4. **Write the script** (Review screen): click **Write script** to generate narration for the audience and preset you chose. Review the segments, rewrite any segment whose wording you want changed, and check the accuracy results.
5. **Output** (Output screen): preview the current demo, review the demo details, and click **Save This Version** to publish it.
6. **Iterate and share**: use **Create New Version** to record or rebuild a new version, and browse older ones in the version history (View). Download the video and share it with your audience.

## Run the tests

Automated suite (endpoint-dependent tests use the values in `.env`):

```bash
pytest tests/
```

Manual check scripts, one per phase:

```bash
python tests/try_endpoints.py        # one call to each class endpoint
python tests/try_capture.py <project_id> [--replay]   # record one project
python tests/try_script.py <project_id>               # write and check a script
python tests/try_render.py <project_id>               # render a video
python tests/validate_phase5.py <project_id>          # validate script files
python tests/check_review.py <project_id>             # end-to-end review check
```

### Sample project for testing

`tests/fixtures/sample_project/` is a complete example project (8 steps from sign-in to the Dashboard) that follows the shared data formats. To use it in the app, copy it into the data folder under its project_id:

```bash
cp -R tests/fixtures/sample_project data/projects/demo_20261110_1430
```

## Documentation

- [User Guide](docs/USER_GUIDE.md) — a step-by-step guide to every screen for first-time, non-technical users, with common messages and an FAQ.
- [GOVERNANCE.md](GOVERNANCE.md) — what data the app uses, where it goes, where people must approve, and the known limitations.

## Security and privacy

A short summary of [GOVERNANCE.md](GOVERNANCE.md):

- **Your data stays local.** Project files, recordings, scripts and videos are stored under `data/projects/<project_id>/` on your computer. That folder is excluded from git, and no file is uploaded anywhere.
- **Only the class endpoints are called.** All model calls go through `core/llm_client.py`, which sends requests only to the four base URLs in `.env`. They receive only what each step needs: step instructions, the matching document parts, the brief, and the recorded screenshots for the vision model.
- **The demo login is protected.** It is read only from `.env`. A filter removes the password from any text before it goes to a model, and the password is never written to the project files or any log.
- **People stay in charge.** The steps, documents and brief are entered by a person. Every narration segment must be reviewed and approved before it can be part of a video. Deleting a project needs a ticked confirmation box.

## Limitations

- **Web-based products only.** DemoPro can record only products that open at a reachable web address. Desktop and phone apps are out of scope.
- **Clear steps matter.** Recording quality depends on clear, unambiguous step descriptions and expected screens. Vague steps can make DemoPro choose the wrong button or field.
- **The class endpoints set speed and voice quality.** How fast recording, script writing and voiceovers run depends on the class endpoints and how busy they are. The voice itself comes from the class text-to-speech model; the narration text is DemoPro's.
