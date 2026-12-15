# OneShot

OneShot prepares one tailored application per job instead of sending the same résumé everywhere. It searches job boards for recent postings, scores how well each one fits your résumé, then writes a tailored résumé, a cover letter and draft answers to likely screening questions. You review everything and submit it yourself: OneShot never applies on your behalf.

### Live demo: [oneshot.up.railway.app](https://oneshot.up.railway.app/)

The demo is password-protected because it runs on the owner's API key. It is a single shared workspace, so anything uploaded there is visible to other demo users. To use OneShot with your own data, run your own copy:

```bash
python run.py            # web UI at http://127.0.0.1:5001
python run.py run        # CLI: search + tailor, results in pending_review.csv
```

---

## What it does

1. **Self-critique rewrite loop.** After writing a résumé, the model scores it against the job description (an LLM-based "ATS-style" audit, not a real applicant-tracking system) and rewrites using the missed keywords until it reaches a target score or runs out of attempts. The best-scoring version is kept.
2. **Fresh postings, no repeats.** Search starts at the tightest time window and widens only if nothing is found. A SQLite store remembers jobs you have already seen, including reposts under a new ID or a different location string (see `tests/test_seen_store.py`).
3. **Draft screening answers.** For each prepared application, the Copilot drafts answers to common screening and behavioral questions from your profile and résumé, each with a confidence score.
4. **Fabrication check.** Prompts forbid adding facts that are not in your résumé, and a guardrail flags answers that claim a number of years not present in your profile. This is a narrow check (years of experience only), not a general fact-checker, so always review the output.
5. **Location filter.** Jobs outside your allowed countries are dropped, which removes the overseas "remote" roles that JobSpy-based searches often return.
6. **Tolerant of broken LLM output.** A staged JSON-repair step recovers most truncated or malformed model responses instead of failing the run (measured below).
7. **One provider, visible cost.** The provider you choose (Claude, OpenAI or Gemini) runs the whole engine with no silent fallback to another provider. Calls and estimated cost are shown in Settings.

---

## Benchmarks

`benchmark.py` has three sections. Only one has a published result so far.

| Benchmark | Needs API key | Result |
|---|---|---|
| JSON repair: 40 deliberately broken LLM outputs (`--mode repair`) | No | **75% recovered (30/40)**: clean 10/10, unescaped newlines 8/10, trailing commas 8/10, truncated 4/10. Runs in CI on every push. |
| Fit scoring: 25 hand-labeled jobs vs. accept-everything baseline (`--mode scoring`) | Yes | Not yet published. |
| ATS rewrite loop: first-pass vs. rewritten score on 3 sample jobs (`--mode rewrite`) | Yes | Not yet published. |

The test cases are small and were written by the author, so treat these as sanity checks rather than general accuracy claims. `--simulate` prints placeholder numbers to check the report layout; they are not measurements.

---

## Quick start

**Use Python 3.11 or 3.12** (3.13 may fail to build some wheels).

```bash
git clone https://github.com/Gaurav-0704/OneShot
cd OneShot
python setup.py          # Windows: py -3.12 setup.py
```

One command sets up a virtualenv, installs everything, asks for an API key (Gemini has a free tier), and opens the UI. Then: **Profile** → upload your résumé (it auto-fills your details) → **Settings** → confirm your key/provider → **Search & Run** → set terms → **Start Run**.

Everything you generate stays on your machine under `config/` and `outputs/` (both gitignored).

> Deploying to a server? `Procfile` / `railway.toml` / `wsgi.py` / `runtime.txt` are deploy-only and ignored locally. See **Deploying** below.

---

## How the pipeline runs

```
ProfileAgent    your résumé + profile (and GitHub, if you add it)
   ↓
DiscoveryAgent  scrape LinkedIn / Indeed / Glassdoor / ZipRecruiter / Google
   ↓            geo-filter · freshness + repost kill · LLM fit score (1–10)
TailorAgent     per job: company brief → résumé + cover letter + ATS audit
   ↓                     rewrite until it clears the bar, keep the best
HumanizerAgent  strip AI-tells; truth-check against your real facts
   ↓
PackagerAgent   ready-to-apply record + pre-baked Copilot answers
   ↓
LearnerAgent    post-run gap analysis across your recent runs
```

Generation runs in parallel; ask for N applications and you get **exactly N** saved (failures don't eat your quota).

---

## Outputs

```
outputs/
  pending_review.csv     finished applications waiting for your review
  applied_jobs.csv       the ones you marked as applied
  tailored/<slug>/       per-job: resume.pdf, cover_letter.pdf, ats_audit.txt, copilot_data.json
  seen_jobs.sqlite       cross-run memory (the "never twice" engine)
  last_discovered.json   latest scored discovery snapshot
  api_usage.json         per-provider call counts + estimated cost
```

---

## Configuration & CLI

Edit everything in the web UI, or directly in `config/` (`personal.yaml`, `preferences.yaml`, `questions.yaml`, `master_resume.*`).

```bash
python run.py run --limit 5        prepare 5 applications
python run.py run --no-score       skip LLM fit scoring (faster/cheaper)
python run.py run --site linkedin  restrict to one board
python run.py status               today / lifetime counts
```

---

## Deploying

The deployed entry point (`wsgi.py` under gunicorn, or any Railway or Vercel environment) **refuses to start** unless these are set, because the server holds your API key and résumé:

| Variable | Required | Purpose |
|---|---|---|
| `APP_PASSWORD` | Yes | Shared login password, at least 12 characters. |
| `SECRET_KEY` | Yes | Session signing key, at least 32 characters: `python -c "import secrets; print(secrets.token_hex(32))"` |
| `LLM_PROVIDER` + matching `*_API_KEY` | Yes | The provider and its key. On a deployment, keys can only be changed in the host's environment variables, not from the Settings page. |
| `ALLOW_DEMO_RESET` | No | Set to `1` to enable the "Clear data & start fresh" button. Off by default on deployments. |
| `ALLOWED_ORIGIN` | No | Only if another site must call the API cross-origin. |
| `ONESHOT_ENV=local` | No | Disables the startup check. Only for a private machine that is not reachable from the internet. |

On a deployment the login is rate-limited per IP, the session cookie is `Secure`/`HttpOnly`/`SameSite=Lax`, cross-origin writes are rejected and the "open folder" endpoint is disabled.

---

## Source attribution

Parts of OneShot come from open-source projects (module-by-module detail in `docs/CODEBASE_NOTES.md`):

- [cullenwatson/JobSpy](https://github.com/cullenwatson/JobSpy) — job-board scraping (vendored in `core/_vendor/jobspy/`)
- [rotsl/resume-tailor](https://github.com/rotsl/resume-tailor) — résumé parsing, PDF generation and formatting rules (copied), tailoring prompt structure (ported)
- [GodsScion/Auto_job_applier_linkedIn](https://github.com/GodsScion/Auto_job_applier_linkedIn) — tracker schema and prompt ideas (reimplemented)

---

## License

MIT. See [LICENSE](LICENSE).

Copyright © 2026 Gaurav Singh Thakur.
