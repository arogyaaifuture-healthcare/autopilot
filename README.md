# CreatorFlow

AI video studio and automation for creators: analyse your YouTube or Instagram, find trending topics, write the script in your language, make a
cinematic video, write the title/description/thumbnail, publish, and optionally run all of it on Autopilot every day. Also an AI inbox assistant.

**Going live:** see [DEPLOY.md](DEPLOY.md).

## Run it locally (about 5 minutes)
Needs Docker and Node is NOT required (everything runs in containers).
```
python3 tools/make_env.py            # creates .env with fresh secrets (and DEV_AUTO_VERIFY=true so you can test without an email server)
# open .env and add the keys you have (see the table below). Email sign-up works with no keys at all.
docker compose up --build            # Postgres, Redis, API :8000, worker, web :3000
```
Open http://localhost:3000. Tables are created automatically on first start.
Without a mail server, confirmation/reset emails are printed in `docker compose logs api` (not needed locally because of DEV_AUTO_VERIFY).
If you run the web app outside Docker: `cd web && cp .env.local.example .env.local && npm install && npm run dev`.

## Set up YouTube and Instagram login

OAuth login requires provider credentials. The application does not include them and should never store them in Git.
Provider credentials belong only in the local `.env` file.

### YouTube / Google

1. Open [Google Cloud Console](https://console.cloud.google.com/) and create or select a project.
2. Configure the **OAuth consent screen** and add the Google accounts that will test the app while it is in Testing mode.
3. Enable **YouTube Data API v3** and **YouTube Analytics API**.
   Direct YouTube Data API link for project `828866714183`:
   `https://console.cloud.google.com/apis/library/youtube.googleapis.com?project=828866714183`
4. Under **APIs & Services > Credentials**, create an **OAuth 2.0 Client ID** with application type **Web application**.
5. Add this exact Authorized redirect URI:
   `http://localhost:8000/auth/google/callback`
6. Put the generated values in `.env`:
   ```text
   GOOGLE_CLIENT_ID=...
   GOOGLE_CLIENT_SECRET=...
   ```

### Instagram

1. Open [Meta for Developers](https://developers.facebook.com/apps/) and create an app.
2. Add **Instagram API with Instagram Login** (Business Login for Instagram).
3. Configure a valid OAuth redirect URI for the app:
   `http://localhost:8000/auth/instagram/callback`
4. Add an Instagram **Business or Creator** account and its test access as required by Meta's app review/testing configuration.
5. Put the generated values in `.env`:
   ```text
   INSTAGRAM_APP_ID=...
   INSTAGRAM_APP_SECRET=...
   ```

After changing `.env`, restart the containers:

```bash
docker compose up -d --build
```

## Keys and what each one unlocks (all optional except as noted)
| Setting | Needed for | Where to get it |
|---|---|---|
| `GOOGLE_CLIENT_ID/SECRET` | YouTube login, channel analysis, trends, upload | Google Cloud: enable YouTube Data API v3 + YouTube Analytics API, OAuth client (Web), redirect `http://localhost:8000/auth/google/callback` |
| `INSTAGRAM_APP_ID/SECRET` | Instagram login, analysis, Reels | Meta app with "Instagram API with Instagram Login", redirect `http://localhost:8000/auth/instagram/callback` |
| `ANTHROPIC_API_KEY` (+`LLM_MODEL`) | Topics, scripts, SEO, email replies | Anthropic console |
| `ELEVENLABS_API_KEY`, `ELEVEN_DEFAULT_VOICE_ID` | ElevenLabs voice (use `eleven_v3` for Bengali/Punjabi) | ElevenLabs |
| `SARVAM_API_KEY` | Sarvam voice (all 10 languages, cheaper) | Sarvam AI |
| `GOOGLE_TTS_API_KEY` | Google Cloud voice (all 10 languages, monthly free allowance) | Google Cloud |
| `PAYPAL_CLIENT_ID/SECRET/WEBHOOK_ID` | Payments from outside India | PayPal |
| `PEXELS_API_KEY`, `PIXABAY_API_KEY` | Free stock video and photos | Pexels, Pixabay |
| `OPENAI_API_KEY` | AI images (fallback, thumbnails) | OpenAI |
| `RUNWAY_API_KEY` | AI video clips | Runway |
| `RAZORPAY_*` | Buying credits by UPI | Razorpay |
| `SMTP_*` | Confirmation, reset and Autopilot report emails | any SMTP provider |
| `PUBLIC_BASE_URL` | Instagram Reels (Meta must fetch the video from a public HTTPS address) | your public API URL |
Every user can also bring their own keys (Account > Your own API keys): those steps then cost them 0 credits.

## What is built (mapped to what was asked)
- **Login:** YouTube, Instagram or email. **Different emails are fine:** an Instagram and a YouTube with different email addresses both connect to ONE CreatorFlow account (see below).
- **Analysis:** YouTube (videos, performance, audience age/gender/country) and Instagram (posts, engagement). **Trends:** YouTube's own trending charts for your audience's region and category. (Google Trends has no stable public API.)
- **Approval steps:** you approve the topic, length (up to 30 min), language and script. **10 languages:** English, Hindi, Bengali, Punjabi, Tamil, Telugu, Marathi, Gujarati, Kannada, Malayalam.
- **Video:** voice (ElevenLabs, Sarvam or Google), captions in the right script, cinematic grade, title and outro cards, whoosh effects at section changes, generated music (calm/uplift/dark, no licensing issues) or your licensed tracks, 16:9 and 9:16, 720p/1080p, preview, MP4 + SRT download.
- **Footage fallback:** Pexels video > Pixabay video > AI video clip (Runway, optional) > Pexels photo > Pixabay photo (both slow-zoom) > AI image (optional) > generated background. Paid steps are opt-in, capped, and unused credits are refunded.
- **Packaging:** 5 title options, description with auto chapters + credits + AI disclosure, tags, thumbnail hooks (using your channel's best titles and the trend signals), three thumbnails (+1 optional AI background).
- **Publish:** YouTube (resumable upload, scheduling, AI-disclosure flag) and Instagram Reels. Manual publishing always needs an explicit confirmation.
- **Autopilot:** choose a channel and long video, Shorts or both; optional approval before publishing; set a start time (e.g. 07:00), an optional go-live time (08:00), days, language, length, targets, a credit budget. Each run: analyse > pick the best unused trending topic > script > video > SEO > thumbnail > publish > email report. Per-step credit reserve and refund, budget cap, one run per user at a time, missed runs are skipped instead of posting at odd hours.
- **Inbox assistant:** IMAP/SMTP (Gmail, Outlook, Zoho, any). Replies in the sender's language following your instructions. Draft-for-approval or auto-send. Never answers newsletters/no-reply/automatic mail, never loops, never replies twice to a sender per day, never touches mail from before you switched it on.
- **Money:** credits, UPI through Razorpay (signature-verified webhooks, exactly-once crediting), free vs paid labels on every step, bring-your-own-key.
- **Scale and safety:** stateless API, queue in Postgres, any number of workers, rate limits, health/readiness/Prometheus metrics, JSON logs, optional Sentry, security headers.

## One person, several platforms, different emails
Your CreatorFlow account is the identity. YouTube and Instagram are connections to it.
1. Sign in with whichever you like (or email). Open **Account > Connected accounts** (or Studio) and press **Connect** for the other platform. It attaches to the account you are signed in to, whatever email that platform uses.
2. If you signed up twice by accident (e.g. once with Instagram, once with Google): connect the second platform while signed in to the first. If it already belongs to another CreatorFlow account you are offered **Merge**: videos, scripts, credits, automations and keys move over, then the duplicate is removed. Merging is only allowed for accounts created through a platform login (no password), so nobody can absorb an email/password account they do not own.
3. Instagram sign-in provides no email. Add one in **Account > Email** to receive Autopilot reports and recover the account.
4. You can connect several YouTube channels (pick each on Google's screen) and one Instagram account. Autopilot plans can each target their own channel.

## Speed (measured on a single CPU core in the build sandbox)
`python3 tools/benchmark_render.py --minutes 2 --resolution 1080` reproduces these on your machine.
| 1 core | speed | 10-minute video |
|---|---|---|
| 1080p cinematic | 0.78x real-time | about 13 min |
| 720p cinematic 16:9 | 1.48x | about 7 min |
| 720p cinematic 9:16 | 1.38x | about 7 min |
Scenes render in parallel, so time falls roughly with core count (4 cores: 1080p 10-minute video in about 3-4 min). Voice and downloads run alongside. AI clips add provider time (about a minute or more each, in parallel). Profiling found one costly filter (colorbalance) which was replaced; grain is optional.

## Scaling to many users
- API: run several containers behind a load balancer; probe `/ready`; scrape `/metrics`. Tune `DB_POOL_SIZE` and use PgBouncer for many API replicas.
- Workers: `docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --scale worker=4`. Scale on the `jobs{status="queued"}` and `jobs_oldest_queued_seconds` metrics. Rendering is CPU bound.
- Several machines: put `MEDIA_DIR` on a shared filesystem (AWS EFS, NFS) mounted identically on every API and worker host. Use managed Postgres and Redis.
- Load test: `locust -f loadtest/locustfile.py --host http://localhost:8000 -u 5000 -r 100 --headless -t 5m` (raise `RATE_LIMIT_PER_MINUTE` on the target).
- Production settings are in `docker-compose.prod.yml`: `COOKIE_SECURE=true`, `COOKIE_DOMAIN=.yourdomain.com`, `AUTO_CREATE_TABLES=false`, `DEV_AUTO_VERIFY=false`, real `SMTP_*`, `PUBLIC_BASE_URL`.

## Tests
- `cd api && pip install -r requirements.txt -r requirements-dev.txt && pytest -q tests` (needs ffmpeg + fonts-noto-core for the render tests).
- With Postgres: `TEST_DATABASE_URL=postgresql+asyncpg://cf:cf@localhost:5432/cf_test pytest -q tests` also runs the DB-backed flow (sign-up, concurrent charges, webhooks, linking, merge, Autopilot end to end).
- `python3 tools/static_check.py` (imports, undefined names, config keys, model columns). CI is in `.github/workflows/ci.yml` and also runs `next build`.

## Pricing placeholders you must set
`PACKS` in `api/app/routes/billing.py`, `AI_IMAGE_CREDITS`, `AI_CLIP_CREDITS`, and the per-provider credit costs in `api/app/providers/registry.py` are placeholders. Measure your real cost per finished minute, then set them.

## Upgrading an existing database
Back it up, then run `alembic upgrade head` from `api/` (production compose does this for you). Local development creates new tables automatically but does not alter old ones.

## Repo map
`web/` Next.js UI (login, dashboard, Studio, Autopilot, Inbox, Account) | `api/app/routes` HTTP API | `api/app/services` pipeline, providers, Autopilot, email assistant | `workers/worker.py` job runner + schedulers | `tools/` env generator, benchmark, checks, screenshots | `loadtest/` | `sql/` | `music/` your licensed tracks (optional).
