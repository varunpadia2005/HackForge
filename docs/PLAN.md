# HackForge: Engineering Plan and Codex Command Playbook

*Prepared for Varun. Role split: you are the product owner, I act as senior engineer (architecture, task breakdown, review), Codex is the implementer. Every phase below has ready-to-paste Codex commands and the acceptance checks I use to review its work.*

## Two-Week Delivery Plan

The MVP ships in 14 calendar days if the first release is smaller and Codex tasks run in parallel. The plan assumes about 6 focused hours a day from you for review, testing and merging, with Codex working unattended in between. With less time, drop the vault first, then the second scraper; expect about three weeks.

### What changes from the five-week plan

| Area | Five-week plan | Two-week plan |
| --- | --- | --- |
| Sources | Two scrapers | One guaranteed (Devpost); Devfolio only if its recon is clean by Day 4 |
| Past-winner corpus | Built in Phase 3 | Moved to v2 |
| Critic pass | Up to 2 regeneration rounds | 1 round |
| Identity | Email login | Anonymous device cookie |
| Vault | Kanban with drag and drop | List with a status dropdown |
| Monitoring | Sentry and an admin page | /sources/health plus an email alert |
| Release soak | 48 hours green | 24 hours green |

### Rules for running Codex in parallel

1. **Freeze the API contract by the end of Day 2.** The OpenAPI schema for hackathons, idea jobs and the vault is agreed first. The frontend builds against a mock server generated from it, starting Day 5.
2. **Run up to three Codex tasks at once**, each in its own git worktree and branch, and only when they touch different folders (scrapers, api, web).
3. **Never run two tasks that edit the same migration or schema file** at the same time.
4. **Hold two review blocks a day**, morning and evening. Anything unmerged by evening is the next morning's first job.
5. **If a gate slips by more than half a day, cut the stretch item instead of moving the date.** The stretch items are the Devfolio scraper and the LLM fallback in the prize parser.

## Day-by-Day Timeline

&#91;embedded content: timeline · 6 phases, 3 gates, 14 days\]

Frontend work starts on a mock API on Day 5 while the backend is still finishing. Each gate decides whether the next phase starts or a stretch item gets cut.

### Gates

| Gate | Passes when |
| --- | --- |
| Radar API live | `GET /hackathons` returns scored, filterable results from real scraped data, and re-running a sync creates no duplicates |
| Ideas end to end | 10 real hackathon URLs each return 5 valid ideas, and at least 12 of 20 sampled ideas pass my buildable-and-specific bar |
| Release checks pass | Phase 5 acceptance is met, the deploy is live, a backup restore is tested, and `/sources/health` stays green for 24 hours |

## 1. Working Agreement with Codex

Codex is fast but will drift, over-build, and invent APIs unless boxed in. These rules go into the repo as `AGENTS.md` on day one.

- **One task per branch, one branch per PR.** No task touches more than \~400 changed lines. If it needs more, split it.
- **Plan before code.** For every task, Codex first writes a short plan (files to touch, tests to add) and waits for approval on anything non-trivial.
- **Tests are part of the task.** No task is done without passing tests, `ruff`, and `mypy`.
- **No new dependencies** without asking and justifying.
- **No secrets in code.** Everything through env vars and `.env.example`.
- **Never fabricate data or endpoints.** If a site's structure is unclear, save the fixture and ask rather than guess.
- **Scrapers are tested against saved HTML/JSON fixtures**, never live sites, in CI.
- **Report format** at the end of each task: what changed, how to run it, what is not done, open questions.

**Your loop:** paste the task prompt into Codex, let it open a PR, paste the diff or summary back to me, I review against the acceptance checklist, you merge or send fixes. Never let Codex start the next task before the previous one is merged.

## 2. Locked Decisions (do not reopen mid-build)

| Area | Decision | Why |
| --- | --- | --- |
| Language | Python 3.12 everywhere (workers + API) | One language for scrapers, LLM calls, and API. Faster to iterate than Go for this project. |
| API | FastAPI, Pydantic v2, SQLAlchemy 2.0, Alembic | Typed, async, easy for Codex to generate correctly. |
| DB | PostgreSQL 16 + pgvector | Metadata and embeddings in one place. |
| Queue and schedule | Redis + Celery (beat for schedules) | Boring and well understood. |
| Scraping | httpx + selectolax first; Playwright only where JS is unavoidable | Cheaper, faster, less fragile. API/RSS/sitemap before HTML. |
| LLM | Provider abstraction, Gemini default, structured JSON output validated by Pydantic | Swap models without rewrites; cheap model for cleanup, strong model for remix. |
| Frontend | Next.js (App Router) + Tailwind + TanStack Query, light mode | Matches your original spec. |
| Infra (dev) | docker compose (postgres, redis, api, worker, web) | One command to run everything. |
| Tooling | uv, ruff, mypy, pytest, pre-commit, GitHub Actions | Keeps Codex honest. |

## 3. MVP Scope (what ships) and Cut List (what does not)

**Ships in MVP:**

1. One scraper guaranteed (Devpost); Devfolio only if its recon is clean by Day 4
2. Normalized hackathon store with cash vs. non-cash prize split
3. Rule-based legitimacy score with visible reasons
4. Filterable radar dashboard
5. URL-to-ideas: paste a hackathon URL, get 5 track-mapped idea blueprints
6. Idea vault (simple saved list, no login)

**Cut until v2:** Daily 5 feed, Frankenstein remix, Unstop/MLH/Hack2skill/Luma scrapers, team matching, pitch kit, alerts, login and auth, Kanban drag-and-drop, the past-winner corpus, Sentry and admin dashboards, payments.

**Why remix is v2:** it needs a clean corpus of past winners first. Building that corpus is the first v2 task, so remix follows right after it.

## 4. Repository Layout

```
hackforge/
  AGENTS.md
  docker-compose.yml
  .env.example
  Makefile
  apps/
    api/            # FastAPI app
      app/
        main.py
        config.py
        db/         # models, session, migrations (alembic)
        routers/    # hackathons, ideas, vault, health
        services/   # legitimacy, prize_parser, ideation
        llm/        # provider interface, prompts, schemas
    worker/         # celery app, tasks, schedules
    scrapers/
      base.py       # Scraper interface, run recorder
      devpost/
      devfolio/
      fixtures/     # saved HTML/JSON for tests
    web/            # Next.js app
  packages/
    shared-schemas/ # JSON schemas shared across api and web
  docs/
    decisions/      # short ADRs
    runbook.md
```

## 5. Core Data Model (v1)

Codex implements this in Phase 1 via Alembic migrations. I review the schema before any scraper code merges.

- IDs are `BIGINT GENERATED BY DEFAULT AS IDENTITY` primary keys. Timestamps are timezone-aware `TIMESTAMPTZ`. Unspecified nullable columns have no default and default to `NULL`.
- **sources**:
  - `id BIGINT` primary key; `name VARCHAR(100) NOT NULL`; `base_url TEXT NOT NULL`.
  - `scraper_status VARCHAR(32) NOT NULL DEFAULT 'pending'`, checked against `pending`, `healthy`, `failed`; `last_success_at TIMESTAMPTZ NULL`.
  - Unique constraints on `name` and `base_url`.
- **scraper_runs**:
  - `id BIGINT` primary key; `source_id BIGINT NOT NULL` references `sources.id` with default `NO ACTION`.
  - `started_at TIMESTAMPTZ NOT NULL DEFAULT now()`; `finished_at TIMESTAMPTZ NULL`.
  - `status VARCHAR(32) NOT NULL DEFAULT 'running'`, checked against `running`, `success`, `failed`; `items_found INTEGER NOT NULL DEFAULT 0`; `items_new INTEGER NOT NULL DEFAULT 0`; `error_text TEXT NULL`.
  - Check constraints require `items_found >= 0` and `items_new >= 0`. B-tree indexes on `source_id` and `started_at`.
- **hackathons**:
  - `id BIGINT` primary key; `source_id BIGINT NOT NULL` references `sources.id` with default `NO ACTION`; `external_id VARCHAR(255) NOT NULL`; `title TEXT NOT NULL`; `url TEXT NOT NULL`.
  - `organizer TEXT NULL`; `mode hackathon_mode NULL` (`online`, `offline`, `hybrid`); `city TEXT NULL`.
  - `start_at TIMESTAMPTZ NULL`; `end_at TIMESTAMPTZ NULL`; `registration_deadline TIMESTAMPTZ NULL`.
  - `team_min INTEGER NULL`; `team_max INTEGER NULL`; `entry_fee_inr NUMERIC(12,2) NULL`; `student_only BOOLEAN NULL`.
  - `tracks JSONB NULL`; `description TEXT NULL`; `raw_hash TEXT NULL`; `first_seen_at TIMESTAMPTZ NOT NULL DEFAULT now()`; `last_seen_at TIMESTAMPTZ NOT NULL DEFAULT now()`.
  - `sponsors JSONB NULL`; `judging_criteria TEXT NULL`; `participants_count INTEGER NULL`; `winning_teams_count INTEGER NULL`.
  - Unique constraint on (`source_id`, `external_id`). Check constraints require `team_min >= 1`, `team_max >= team_min` when both are non-null, `end_at >= start_at` when both are non-null, `entry_fee_inr >= 0`, `participants_count >= 0`, and `winning_teams_count >= 0`. B-tree indexes on `start_at`, `registration_deadline`, and `organizer`.
- **hackathon_prizes**:
  - `id BIGINT` primary key; `hackathon_id BIGINT NOT NULL` references `hackathons.id` with `ON DELETE CASCADE`.
  - `label TEXT NOT NULL`; `amount_inr NUMERIC(12,2) NULL`; `kind prize_kind NOT NULL` (`cash`, `credits`, `voucher`, `swag`, `other`); `raw_text TEXT NULL`; `is_approximate BOOLEAN NOT NULL DEFAULT false`.
  - Check constraint requires `amount_inr >= 0`. B-tree index on `hackathon_id`.
- Foreign keys use deterministic names and `NO ACTION` unless otherwise stated. Check constraints require valid status values and non-negative counts and amounts. Constraint and index names use the SQLAlchemy metadata naming convention.
- **legitimacy\_scores**: id, hackathon\_id, score (0-100), signals (jsonb: each signal, weight, passed, reason), computed\_at, rubric\_version
- **idea\_jobs**: id, hackathon\_id, status, model, started\_at, finished\_at, error\_text
- **ideas**: id, job\_id, hackathon\_id, title, hook, solution, mvp\_scope, stack (jsonb), sponsor\_apis (jsonb), kind (direct/remix), created\_at
- **vault\_items**: id, user\_id, idea\_id, note, status (saved/applied/won/lost), created\_at
- **users**: id, device\_id (cookie), created\_at (minimal; email login is v2)
- **past\_projects** (v2, not built in the MVP): id, hackathon\_id, title, summary, url, is\_winner, core\_mechanic, domain, tech\_twist, embedding vector

## 6. Timeline Overview

Phases overlap on purpose, so the day ranges below are calendar days and add up to more than 14 days of work:

| Phase | Goal | Calendar days |
| --- | --- | --- |
| 0 | Repo, tooling, CI, docker, AGENTS.md | Day 1 |
| 1 | One scraper, schema, prize parsing, schedule | Days 2-6 |
| 2 | Legitimacy score and radar API | Days 5-7 |
| 3 | Ideation engine: URL to 5 ideas | Days 6-10 |
| 4 | Frontend on a mock API, then wired up | Days 5-11 |
| 5 | Integration, prompt tuning, hardening, deploy, dogfood | Days 12-14 |
| v2 | Remix, corpus, daily feed, alerts, team matching, pitch kit | after MVP |

Total: 14 calendar days. The cost is a smaller first release, listed in the Two-Week Delivery Plan above.

---

## 7. Phase 0: Foundations (Day 1)

**Goal:** a repo where `make up` starts everything and CI is green on an empty app.

**Task 0.1: Scaffold**

> You are implementing Task 0.1 of HackForge. First write a plan, then wait for approval. Create the monorepo layout described in docs (apps/api, apps/worker, apps/scrapers, apps/web, packages/shared-schemas). Python 3.12 with uv, FastAPI hello-world with a `/health` endpoint, Celery worker with one no-op task, Next.js app with a blank page. Add docker-compose with postgres:16 (pgvector enabled), redis, api, worker, web. Add a Makefile with `up`, `down`, `test`, `lint`, `migrate`. Do not add any dependency beyond FastAPI, SQLAlchemy, Alembic, Celery, redis, httpx, pydantic, pytest, ruff, mypy.

**Task 0.2: Quality gates**

> Add ruff, mypy (strict on app code), pytest, pre-commit, and a GitHub Actions workflow that runs lint, type-check, and tests on every PR. Add AGENTS.md at repo root containing exactly the working-agreement rules I provide below. \[paste Section 1 rules\]

**Task 0.3: Config and logging**

> Add typed settings via pydantic-settings, `.env.example` listing every variable, and structured JSON logging with a request id. No secrets committed.

**Acceptance:** `make up` brings up all services; `/health` returns 200; CI is green; a fresh clone runs with only `.env` copied from `.env.example`.

**My review checklist:** no stray dependencies, settings typed, Dockerfiles use non-root user, CI actually fails when a test fails (ask Codex to prove it with a deliberately broken test on a throwaway branch).

---

## 8. Phase 1: Data Pipeline (Days 2-6)

**Goal:** one source flowing into Postgres on a schedule, with visible health (a second only if recon is clean).

**Task 1.1: Schema and migrations**

> Implement the SQLAlchemy models and an initial Alembic migration for: sources, scraper\_runs, hackathons, hackathon\_prizes. Use the exact columns I specify. \[paste Section 5 relevant tables\]. Add a seed script for the sources table. Add tests that migrate up and down on a clean database.

I review the schema myself before 1.2 starts. Schema mistakes are the most expensive ones.

**Task 1.2: Scraper base and run recorder**

> Create `scrapers/base.py` with an abstract `Scraper` class: `fetch_listing()`, `fetch_detail(item)`, `normalize(raw) -> HackathonIn`. Add a runner that records every run in scraper\_runs (status, counts, error text), upserts hackathons on (source\_id, external\_id), and updates last\_seen\_at. Use a Pydantic `HackathonIn` model as the only contract between scrapers and the database. Include polite defaults: timeouts, retry with backoff, a per-domain rate limit, and a clear User-Agent.

**Task 1.3: Source recon (read-only)**

> Before writing any scraper for Devpost, investigate and report: does it expose a public API, JSON endpoints used by its own frontend, RSS, or a sitemap? Check robots.txt and terms for scraping restrictions. Save 3 sample responses as fixtures. Output a short findings note in docs/decisions/. Do not write the scraper yet.

Repeat 1.3 for Devfolio. **You read both findings notes and decide:** if a source prohibits scraping or is locked down, we drop it and substitute another. This is a business and legal call, not a Codex call.

**Task 1.4: Devpost scraper**

> Implement the Devpost scraper using the approach from the findings note. Tests must run against saved fixtures only. Handle pagination, missing fields, and date parsing with timezone awareness. Map to HackathonIn.

**Task 1.5: Devfolio scraper (stretch, only if Day 6 is free)**

> Same contract as Task 1.4 for Devfolio. Use Playwright only if the findings note says there is no non-browser route.

**Task 1.6: Prize parser**

> Create `services/prize_parser.py` that turns raw prize text into rows in hackathon\_prizes with kind in {cash, credits, voucher, swag, other} and amount\_inr. Handle INR and USD (convert with a configurable static rate, flagged as approximate), ranges, and phrases like 'worth $50k in credits'. Rule-based first; use the LLM only as a fallback for text the rules cannot classify, behind a flag, with the result validated by Pydantic. Provide at least 30 test cases from real fixtures, including ugly ones.

**Task 1.7: Scheduling and health**

> Add Celery beat schedules to sync each source every 6 hours. Add `GET /sources/health` returning each source's last run status, last success time, and items found. A source with no success in 24 hours must show as 'stale'.

**Acceptance for Phase 1:**

- One source produces at least 50 real hackathons in the DB with prizes parsed
- Re-running a sync creates zero duplicates
- Breaking a scraper on purpose (edit a selector) shows 'failed' in /sources/health rather than silently returning nothing
- All scraper tests pass offline

**My review checklist:** idempotent upserts, no hard-coded dates, timezone handling, rate limiting actually applied, errors captured not swallowed, fixtures real and not hand-written.

---

## 9. Phase 2: Legitimacy Score and Radar API (Days 5-7)

**Goal:** a transparent 0-100 score with reasons, and a filterable API.

**Rubric v1 (I specify, Codex implements):**

| Signal | Weight | Passes when |
| --- | --- | --- |
| Free entry | 15 | entry\_fee\_inr is 0 |
| Prize breakdown stated | 15 | at least one prize row with an amount |
| Judging criteria published | 15 | description or page contains a criteria section |
| Named sponsors/organizer | 15 | organizer present and at least one sponsor listed |
| Past edition exists | 15 | prior hackathon with same organizer or series in DB |
| Clear dates and rules | 10 | start, end, deadline, team size all present |
| Cash share of prizes | 10 | cash is at least 40 percent of total prize value |
| User reports (v2) | negative | not in MVP |

Each signal records its weight, pass/fail, and a human-readable reason. The score is the sum of passed weights. The rubric is versioned so scores can be recomputed when rules change.

**Task 2.1: Scoring service**

> Implement `services/legitimacy.py` as a pure function: `score(hackathon, prizes, history) -> LegitimacyResult` using the rubric in the spec. No LLM calls. Store results in legitimacy\_scores with rubric\_version. Add a Celery task that rescoring runs after each sync. Unit test every signal in both pass and fail states.

**Task 2.2: Radar API**

> Add `GET /hackathons` with filters: mode, city, free\_only, student\_eligible, team\_size, min\_cash\_prize, min\_score, deadline\_before, text query. Add sorting by score, deadline, cash prize. Cursor pagination. Return the score and its signals in the response. Add `GET /hackathons/{id}`. Include OpenAPI examples and tests for every filter, including combinations.

**Task 2.3: Win-odds field (cheap and useful)**

> Where the source exposes participant count or number of winning teams, store them and expose `prize_per_team_estimate`. Null when unknown. Never guess.

**Acceptance:** every score is explainable from stored signals; filtering by cash prize greater than 50000 and free\_only returns correct results against a seeded test set; unknown values stay null rather than defaulting.

**My review checklist:** scoring is deterministic, rubric version stored, no LLM in the score path, filters tested with edge cases (null prize, null deadline).

---

## 10. Phase 3: Ideation Engine (Days 6-10)

**Goal:** paste a URL, get 5 strong, track-specific, buildable blueprints.

**Task 3.1: LLM layer**

> Create `llm/` with a `LLMProvider` interface (`complete_json(prompt, schema, model_tier)`), a Gemini implementation, and a fake provider for tests. Enforce JSON output validated by Pydantic with one automatic repair retry. Log token usage per call to a table. Model tier 'fast' and 'strong' map to configurable model names. No prompts inline in code; prompts live in `llm/prompts/` as versioned files.

**Task 3.2: Context extraction**

> Given a hackathon URL, fetch the page and produce a `HackathonContext` object: theme, tracks (name and problem statement), sponsors with their products/APIs, judging criteria, team size, duration, prior edition links. Use the fast model for extraction with a strict schema. Cache by URL plus content hash. Missing fields must be null, not invented.

**Task 3.3: Idea generation**

> Implement `services/ideation.py`: from HackathonContext generate exactly 5 ideas, each mapped to one track or sponsor bounty. Each idea schema: title, hook (why judges remember it), user flow, core features, mvp\_scope (build vs mock), stack, sponsor\_apis\_used, risks. The prompt must explicitly reject generic chatbots, CRUD apps, and thin API wrappers, and require each idea to name its specific differentiator.

**Task 3.4: Critic and feasibility pass**

> Add a second pass using the strong model that scores each idea 1-5 on novelty, feasibility for a 3-person team in 24 hours, track fit, and demo-ability. Drop ideas scoring below threshold and regenerate to maintain 5. Store the scores with each idea. Cap regeneration at 1 round.

**Task 3.5: Endpoint and job flow**

> Add `POST /hackathons/{id}/ideas` and `POST /ideas/from-url`. Generation runs as a Celery job (idea\_jobs). Add `GET /idea-jobs/{id}` for status polling and `GET /hackathons/{id}/ideas` for results. Rate limit per user. Add a cost guard: abort a job that exceeds a configurable token budget.

**Task 3.6: Past-winner corpus (moved to v2, do not start)**

> From Devpost project galleries linked in hackathon pages, store winning and non-winning projects in past\_projects: title, summary, url, is\_winner. Then run an offline job that uses the fast model to extract core\_mechanic, domain, and tech\_twist per project and stores an embedding. No user-facing feature yet. Respect rate limits and robots rules.

**Acceptance:**

- 10 real hackathon URLs produce 5 valid ideas each with no schema failures
- I manually read 20 ideas and at least 12 pass my bar: specific, buildable, not generic
- A job that blows the token budget aborts cleanly
- Fake-provider tests cover the entire pipeline offline

**My review checklist:** prompts versioned, schema validation on every LLM output, no hallucinated sponsor APIs (cross-check against the extracted sponsor list), cost logged, regeneration capped.

**Prompt-quality loop (you and me, not Codex):** you run the engine on 5 hackathons you actually know, paste the outputs to me, I tighten the prompts and rubric. Expect three rounds. This is where the product's value is decided.

---

## 11. Phase 4: Frontend (Days 5-11, parallel)

**Goal:** a clean light-mode dashboard that makes the first three minutes feel good.

**Task 4.1: Shell and data layer**

> Set up Next.js with Tailwind, a typed API client generated from the FastAPI OpenAPI schema, TanStack Query, and an app layout with nav: Radar, Vault. Add loading, empty, and error states as reusable components.

**Task 4.2: Radar table**

> Build the Radar page: filterable, sortable table with columns for title, mode and city, deadline, cash prize, non-cash value, legitimacy score badge, and prize per team when known. Filters as a left rail on desktop and a sheet on mobile. Filter state lives in the URL. Hovering the score shows the signals and reasons.

**Task 4.3: Hackathon drawer**

> Clicking a row opens a side drawer with details, prize breakdown (cash vs fluff visual), tracks, sponsors, score reasons, and a 'Generate ideas' button that starts a job, shows progress, and renders the 5 idea cards.

**Task 4.4: Idea blueprint view**

> Clicking an idea expands the full blueprint: hook, user flow, 24-hour MVP scope split into 'build' and 'mock', stack, sponsor APIs, risks, critic scores. Add copy-as-markdown.

**Task 4.5: Vault**

> Skip login: identify the user with an anonymous device id in a cookie. Add a bookmark button on ideas and a Vault page as a simple list with a status dropdown (Saved, Applied, Won, Lost). No drag and drop.

**Task 4.6: Paste-a-URL box**

> On the Radar page add a prominent input: paste any hackathon URL, get ideas. This is the shortest path to value and your best demo.

**Acceptance:** works on a phone-width viewport; every list has an empty state; no unhandled promise errors in the console; Lighthouse accessibility above 90 on the Radar page.

**My review checklist:** server state not duplicated in local state, URL-synced filters, no layout shift on loading, API types generated not hand-written.

---

## 12. Phase 5: Integrate, Harden and Ship (Days 12-14)

**Task 5.1: Observability**

> Skip Sentry and the admin page. Use /sources/health for scraper status, log LLM spend per job, and send an email alert when a source is stale for more than 24 hours.

**Task 5.2: Security and abuse**

> Add rate limits on all POST endpoints, input validation on URLs (reject non-http(s), private IP ranges, and localhost to prevent SSRF), request size limits, and a CORS allowlist. Review dependency vulnerabilities.

**Task 5.3: Deploy**

> Write production Dockerfiles, a deployment config for one target (I will choose: a single VPS with docker compose behind Caddy is enough for MVP), automated migrations on deploy, nightly Postgres backups, and a runbook in docs/runbook.md.

**Task 5.4: Dogfood** You enter a real upcoming hackathon using only HackForge for discovery and ideas. Log every friction point. That list becomes the v2 priority order.

**Release gate:** all acceptance checks above met, backups verified by an actual restore, /sources/health stays green for 24 hours.

---

## 13. v2 Backlog (in my recommended order)

1. **Frankenstein remix.** First build the past-winner corpus (old Task 3.6), then retrieve winners by similarity to the current track, remix mechanics rather than whole products, and run the critic pass.
2. **Alerts** (Telegram or email) for saved filters and deadlines. This drives return visits.
3. **Pitch kit:** 3-minute script, slide outline, demo storyboard, likely judge Q&A.
4. **Result logging loop:** record outcomes in the vault and feed wins and losses back into prompts.
5. **More sources:** Unstop, MLH, Hack2skill, Luma, one at a time, each only after its recon note says it is allowed.
6. **Daily 5 feed**, but scored against upcoming hackathons so it ties into the core product.
7. **Team matching** and **execution mode** (hour-by-hour plan, repo scaffold, cut list).

## 14. Templates You Reuse Every Time

**Task prompt template**

> Task \[ID\]: \[name\]. Context: \[two sentences on why\]. Read AGENTS.md first. Write a plan listing files to change and tests to add, then wait for my approval. Scope: \[exact list\]. Out of scope: \[what not to touch\]. Acceptance: \[testable checks\]. When finished, reply with: summary of changes, how to run and test, anything incomplete, open questions.

**Review request to me (paste back after each PR)**

> Task \[ID\] done. Here is the diff summary and test output: \[paste\]. Review against the acceptance checklist and flag risks.

**Bug-fix prompt for Codex**

> Reproduce this first with a failing test: \[paste error and steps\]. Then fix the root cause, not the symptom. Do not change unrelated files. Show me the failing test before and passing test after.

## 15. Top Risks and Responses

| Risk | Response |
| --- | --- |
| A source blocks scraping or its terms forbid it | Recon note gates every scraper; drop the source or use partner/API routes |
| Scrapers break silently | scraper\_runs plus stale alerts; fixtures catch regressions |
| LLM ideas feel generic | Critic pass, strict schema, my prompt-tuning loop with your real hackathon tests |
| LLM costs creep | Token budget per job, per-user rate limit, spend dashboard |
| Codex over-builds or invents APIs | Plan-first rule, small PRs, fixtures, no unapproved dependencies |
| Scope creep from the cool v2 ideas | The cut list in Section 3 is law until the release gate passes |
| Wrongly flagging a good event as low-legitimacy | Show reasons for every score; never hide events, only rank them |

## 16. Your First Three Actions Today

1. Create an empty GitHub repo called hackforge.
2. Give Codex Task 0.1 and Task 0.2 using the template in Section 14.
3. Send me the plan Codex produces before it writes any code, and I will approve or correct it.
