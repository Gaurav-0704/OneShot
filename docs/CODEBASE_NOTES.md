# Codebase notes: what each module does and where it came from

OneShot combines its own pipeline code with a few pieces from open-source
projects. This file maps every module to its origin so you can trace logic
when something needs fixing. Updated 2026-12 to match the code; the earlier
version described a browser auto-apply layer (`appliers/`, `browser/`) that
was removed when OneShot became review-and-submit-yourself only.

## Third-party code in the repo

| Upstream | What we use | How |
|---|---|---|
| [cullenwatson/JobSpy](https://github.com/cullenwatson/JobSpy) | `core/_vendor/jobspy/` (about 4,000 lines) | **Vendored** source. `core/scraper.py` puts `_vendor/` on `sys.path` and calls `scrape_jobs`. Not modified on purpose; upgrade by re-copying. |
| [rotsl/resume-tailor](https://github.com/rotsl/resume-tailor) | `core/parser.py`, `core/pdf_generator.py`, `config/resume_instructions.md` | **Copied**, with later fixes (fonts, resume/cover-letter layout). |
| rotsl/resume-tailor | `core/tailor.py`, the "ABSOLUTE RULES" anti-hallucination block in `llm/prompts.py` | **Ported**: structure kept, routed through `llm/client.py`. |
| [GodsScion/Auto_job_applier_linkedIn](https://github.com/GodsScion/Auto_job_applier_linkedIn) | `core/tracker.py` | **Reimplemented** from its submitted/failed-job CSV tracking. |

Everything else is original to this repo.

## Pipeline (`agents/`)

| Module | Role |
|---|---|
| `orchestrator.py` | Runs a full pass: profile → discovery → parallel tailoring → packaging → learning. Guarantees exactly N saved applications when N are requested. |
| `profile.py` | Builds the `UserProfile` from `config/` YAML and the master résumé; LLM extraction of contact details, links and location from the résumé. |
| `discovery.py` | Scrapes boards via JobSpy, applies the geo filter, freshness window (auto-widening) and the seen-jobs store, then LLM fit scoring. |
| `tailor.py` | Per job: optional company brief, combined résumé + cover letter + ATS-style self-audit in one call, then the rewrite loop keeping the best score. |
| `humanizer.py` | Deterministic clean-up plus optional LLM polish of generated text (`core/text_clean.py`). |
| `packager.py` | Writes PDFs and the pending-review record; pre-bakes Copilot answers. |
| `copilot.py` | Agent wrapper around `core/copilot.py`. |
| `learner.py`, `history.py` | Post-run keyword-gap analysis; archives each run's pending list under `outputs/history/`. |

## Core (`core/`)

| Module | Role |
|---|---|
| `filter.py` | Rule filters, batched LLM fit scoring, and the staged JSON-repair used everywhere LLM JSON is parsed (`benchmark.py --mode repair`). |
| `seen_store.py` | SQLite cross-run memory; matches reposts by content hash and a location-insensitive key. |
| `copilot.py` | Screening-question classifier, composite confidence score, and the years-of-experience fabrication guardrail. |
| `qa_memory.py` | Stores approved answers in SQLite and reuses them on similar questions (OpenAI embeddings if a key is set, word-overlap otherwise). |
| `text_clean.py` | Strips markdown, filler phrases, placeholders and excess em-dashes. |
| `showcase.py` | Optional portfolio PDF built from your public GitHub repos and profile. |
| `usage.py`, `cache.py` | API call/cost counter; JSON disk cache for company briefs, research and GitHub enrichment. |
| `scraper.py` | Thin wrapper over the vendored JobSpy. |

## LLM layer (`llm/`)

- `client.py`: single-provider client (Claude, OpenAI or Gemini chosen by `LLM_PROVIDER`). No cross-provider fallback by design.
- `prompts.py`: all system and user prompts.

## Web app (`webapp/`)

- `app.py`: Flask factory, password gate, CSRF origin check, session cookie settings.
- `security.py`: production detection, startup config check, login throttle, `/api/env` key allowlist.
- `routes/`: REST + SSE endpoints (`api.py` settings/profile/applications, `pipeline.py` runs, `copilot.py`, `files.py`, `history.py`).
- `pipeline_runner.py`, `background.py`: run the pipeline and periodic discovery in background threads (single gunicorn worker by design; state is in-process).
- `wsgi.py` (repo root): production entry point; refuses to start without `APP_PASSWORD` and `SECRET_KEY`.

## Known gaps

- `extension/` (Chrome extension) is incomplete: `manifest.json` references a `popup.html` that does not exist, and the content script calls the local server cross-origin, which the server does not allow. Treat it as a stub.
- The vendored JobSpy and copied resume-tailor files do not carry their upstream license files yet.
- Agents and most routes are only covered indirectly; tests focus on filtering, the seen-jobs store, the LLM client, Copilot helpers and web security.
