# GOVERNANCE

## Data the app uses

- The demo login credentials (`DEMO_USERNAME`, `DEMO_PASSWORD`) from the local
  `.env` file. They are read only by `config.py`, are never sent to any model,
  and are substituted into the browser only at the moment of typing during a
  recording. A filter in `core/llm_client.py` additionally removes the password
  value from any text before it goes to a model, and no password value is ever
  written to `steps.json`, `action_log.json`, `script.json` or any log.
- The project files the user creates in the Setup screen: demo name, product
  URL, login requirement, the click steps, the documentation uploads, and the
  demo brief (audience, export preset, tone, goal).
- Recordings it produces: the screen video, per-step screenshots, the action
  log, the narration script incl. its chunk citations, and the rendered output
  videos. Everything is stored under the local `data/projects/<project_id>/`
  folder, which is excluded from git.

## Where data goes

- All model calls go through `core/llm_client.py`, which sends requests ONLY to
  the base URLs configured in `.env` (`LLM_BASE_URL`, `VISION_BASE_URL`,
  `EMBED_BASE_URL`, `TTS_BASE_URL`), guarded against any non-http(s) value.
  Those are the class-provided endpoints at the course host.
- Documentation chunks used by the script writer are retrieved locally from the
  project's own knowledge base (Chroma/BM25 index under
  `data/projects/<project_id>/chroma/`); they are sent to the model as clearly
  marked documentation blocks.
- No file is uploaded anywhere: the app stores all data locally and sends only
  the text needed for each step (step instructions, retrieved chunks, brief) to
  the class endpoints, and the recorded screenshots to the vision model.

## Human approval

- The demo brief, the click steps and the documentation are explicit user
  inputs from the Setup screen; nothing is generated there.
- The generated narration script must be reviewed and approved in the Review
  screen before it becomes part of an output. Editing steps or documents clears
  downstream browser actions, so a human re-records or re-plans them.
- Deleting a project requires ticking a confirmation checkbox in the Setup
  screen; the Recording/Output screens never delete data by themselves.

## Known limitations

- Only web-based products with a reachable URL can be recorded; desktop or
  native apps are out of scope.
- The quality of the recording depends on clear, unambiguous step descriptions
  and expected screens - vague steps can make the planner choose the wrong
  element, and recordings are best-effort on screens that change faster than
  the capture frame rate.
- Voice quality depends on the class text-to-speech endpoint; the narration
  text, audience and preset are ours, the voice itself is the endpoint's.
