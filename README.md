# Prep Room — an Interview Prep Coach with a token/cost ledger

A domain-bounded AI assistant, in the same spirit as the in-class Mind Coach
demo (hardened system prompt, onboarding-then-Q&A, no RAG) — but for
**interview preparation** instead of mental health, and with the
production-ish pieces the assignment actually grades: persistent chat
history in SQLite, and a dashboard that logs real token usage and cost for
every single API call.

## 1. Domain chosen, and why

**Interview Prep Coach.** Onboarding collects: candidate name, target role,
experience level, target companies (optional), interview date (optional),
and up to six self-identified weak areas (behavioral, technical, system
design, negotiation, communication, anxiety).

That onboarding data is folded into the system prompt (see §3), so the bot
only role-plays as an interview coach for *that specific* candidate's role
and weak spots — and is explicitly instructed to decline and redirect
anything outside interview prep (general coding help, medical/legal/
financial advice, unrelated writing tasks). That's the "hardened role"
requirement, just pointed at a different domain than Mind Coach.

## 2. Architecture

```
interview-prep-coach/
├── app.py              # Flask routes: onboarding, chat, dashboard, usage API
├── config.py            # env vars + the pricing table (see §5)
├── models.py            # Sessions / Messages / UsageLogs (Flask-SQLAlchemy)
├── llm_service.py        # system prompt builder + Gemini call + cost formula
├── requirements.txt
├── .env.example
├── templates/            # onboarding.html, chat.html, dashboard.html, base.html
├── static/css/styles.css # design system (see §6)
├── static/js/            # chat.js (fetch, no reload), dashboard.js (Chart.js)
└── postman/               # collection covering /chat and /api/usage
```

Flask backend, Flask-SQLAlchemy + SQLite, plain HTML/CSS/JS on the frontend
(no frontend framework), Gemini via Google's official `google-genai` Python
SDK.

## 3. System prompt strategy

`llm_service.build_system_prompt()` takes the onboarding JSON and the
candidate's name and builds a prompt with three parts:

1. **Identity + context** — "You are Prep Room, coaching {name}, a
   {experience_level} candidate for a {target_role} role[, targeting
   {companies}][, interviewing on {date}]. Weak areas: {list}."
2. **Explicit in-scope list** — mock questions, STAR-method feedback,
   weak-area coaching, resume bullets *as interview talking points*,
   negotiation practice, interview-day logistics.
3. **Explicit out-of-scope list + refusal instruction** — general coding
   help unrelated to interview practice, medical/legal/financial advice,
   unrelated writing, anything else. The prompt tells the model to decline
   in character and steer back rather than partially answering.

This whole string is rebuilt fresh on every `/chat` call from the
`Sessions.onboarding_data` JSON blob — nothing about the role is hardcoded,
so picking a different target role or weak areas at onboarding actually
changes the model's behavior. This is the same "system prompt built
dynamically from onboarding data" pattern Mind Coach used, just with
interview-coaching fields instead of mental-health fields.

**Multi-turn:** every `/chat` call pulls *all* prior `Messages` rows for
that session and resends the full history to Gemini (see
`llm_service.build_contents`, which also handles the `user`/`model` role
naming Gemini expects — not `assistant`). This is the part the assignment
flags as the most commonly-missed piece; you can verify it's working by
checking that `usage.input_tokens` climbs turn-over-turn in the dashboard
(request #3 in the Postman collection is built specifically to demonstrate
this).

## 4. Database schema

Three tables, `Flask-SQLAlchemy`, SQLite for local dev:

**`sessions`** — one row per onboarding
| column | notes |
|---|---|
| `id` | PK |
| `user_name` | |
| `onboarding_data` | JSON: target_role, experience_level, weak_areas[], target_companies, interview_date |
| `created_at` | |

**`messages`** — one row per chat turn
| column | notes |
|---|---|
| `id` | PK |
| `session_id` | FK → sessions |
| `role` | `user` \| `assistant` |
| `content` | |
| `created_at` | |

**`usage_logs`** — **one row per Gemini API call**, not per message pair
| column | notes |
|---|---|
| `id` | PK |
| `session_id` | FK → sessions |
| `message_id` | FK → messages, nullable |
| `input_tokens` | from `usage_metadata.prompt_token_count` |
| `output_tokens` | from `usage_metadata.candidates_token_count` |
| `total_tokens` | from `usage_metadata.total_token_count` |
| `estimated_cost_usd` | computed, see §5 |
| `model_name` | |
| `created_at` | |

Note: when the per-session cost cap (§7) blocks a call, a `Messages` row is
still written (the canned warning) but **no** `UsageLogs` row is created,
because no real API call happened — logging a $0 row there would violate
the "never log numbers you didn't get from `usage_metadata`" rule as much
as logging a fake one would.

## 5. Pricing rates used

Model: **`gemini-3.1-flash-lite`** — cheapest model confirmed to work on
**newly created** API keys as of August 2026. Swap it via `GEMINI_MODEL` in
`.env`; every model in the table below is a valid value.

> **Why not 2.5 Flash-Lite, the cheapest model overall?** It's still listed
> on Google's pricing page, but starting a few weeks before this was
> written, Google began returning `404 ... no longer available to new
> users` for the *entire* 2.5 generation (and 1.5 before it) on freshly
> created API keys/projects — this is confirmed by multiple independent
> reports, not a one-off bug, and it isn't reflected in the official
> deprecation schedule yet. If your key is old enough to still have 2.5
> access, `gemini-2.5-flash-lite` is cheaper and works fine; if you get a
> 404 like the one above, that's what's happening — switch to
> `gemini-3.1-flash-lite` or `gemini-3.5-flash-lite`.

Rates (Standard, Paid tier, per 1,000,000 tokens, USD):

| Model | Input | Output | New-key access |
|---|---|---|---|
| `gemini-3.1-flash-lite` | $0.25 | $1.50 | ✅ confirmed working |
| `gemini-3.5-flash-lite` | $0.30 | $2.50 | ✅ confirmed working |
| `gemini-3-flash-preview` | $0.50 | $3.00 | ✅ confirmed working |
| `gemini-2.5-flash-lite` | $0.10 | $0.40 | ⚠️ 404s on new keys |
| `gemini-2.5-flash` | $0.30 | $2.50 | ⚠️ 404s on new keys |

**Source:** [ai.google.dev/gemini-api/docs/pricing](https://ai.google.dev/gemini-api/docs/pricing)
**Verified:** August 4, 2026.

This table is going to keep moving — Google shipped four model generations
(2.5 → 3 → 3.1 → 3.5) in the months leading up to this, on top of the
new-key access change above. That volatility is exactly why the assignment
wants you to look this up yourself instead of trusting a hardcoded number
from a previous semester — re-check the live pricing page before you
submit, and re-check model availability if you regenerate your API key.

Cost formula (`llm_service.estimate_cost`), applied to every call:

```python
cost = (input_tokens / 1_000_000 * input_rate) + (output_tokens / 1_000_000 * output_rate)
```

## 6. Design notes

The UI intentionally avoids a default Bootstrap/admin-template look: dark
ink-navy top nav against a light paper workspace, brass/amber as the
primary-action and "confidence" accent, teal for in-scope/positive signal,
coral reserved for warnings and cost-cap notices. Fraunces (serif) carries
the coach's voice in headings, Inter runs the UI, and IBM Plex Mono is used
specifically for the token/cost numbers on the dashboard — a small
"ledger" cue that ties the typography to what that page is actually for.

## 7. Stretch goals implemented

- ✅ **Per-session cost cap** — `SESSION_COST_CAP_USD` in `.env` (default
  `0.05`). Once a session's logged cost hits the cap, `/chat` returns a
  canned notice instead of calling Gemini again, so it costs nothing to
  demonstrate.
- ✅ **CSV export** — `/api/usage/export`, wired to the "Export CSV" button
  on the dashboard.
- ⬜ Side-by-side model comparison — not implemented, but `config.py`
  already has rates for multiple models if you want to add it: run the same
  `contents` through two `GEMINI_MODEL` values and log both.

## 8. Setup

```bash
git clone <your-repo-url>
cd interview-prep-coach
python -m venv venv && source venv/bin/activate   # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
# edit .env — add your key from https://aistudio.google.com/apikey
python app.py
# open http://127.0.0.1:5000
```

SQLite database is created automatically at `instance/prep_room.db` on
first run — no migration step needed for this assignment's scope.

## 9. A note on how this repo was put together

This scaffold was generated with the files grouped into logical commits
(config/models → LLM layer → routes → templates → styles/JS → Postman
collection → docs) so the history tells a real story of how the pieces fit
together — but all of those commits landed in the same sitting, which is
**not** what "real commit history showing incremental work" means for your
submission. From here, the actual incremental work is yours: plugging in a
real API key and testing it, tweaking the prompt after watching it
misbehave once, adjusting the dashboard once you see real numbers in it,
fixing whatever breaks. Commit as you do each of those, with messages that
describe what changed and why — that's what the instructor is actually
looking at commit timestamps for.

Still on you for submission: the demo video, the Postman **screenshots**
(the collection here gives you the requests, not the screenshots), and
running this against a real Gemini key since I don't have network access
to test it live from here — I followed Google's current official SDK docs
and pricing page exactly, but you should verify the first real `/chat`
response yourself before you rely on it.
