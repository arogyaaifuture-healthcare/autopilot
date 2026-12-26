# Going live

## 1. Server and domain
- A Linux server with Docker and Compose 2.24+. Video rendering is CPU bound: 4 cores or more is a sensible start.
- DNS A records for `yourdomain.com` and `api.yourdomain.com` pointing at the server. Open ports 80 and 443.

## 2. Settings
```bash
python3 tools/make_env.py
```
Then in `.env`: set `DOMAIN`, `POSTGRES_PASSWORD` (letters and digits only, it goes into a URL), `DEV_AUTO_VERIFY=false`, `SMTP_*`,
`ANTHROPIC_API_KEY`, a voice key (`SARVAM_API_KEY` or `ELEVENLABS_API_KEY`), `PEXELS_API_KEY`, `PIXABAY_API_KEY`,
`GOOGLE_CLIENT_ID/SECRET`, `INSTAGRAM_APP_ID/SECRET`, `RAZORPAY_*`.

## 3. Start
```bash
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build
```
Database tables are created and upgraded by the `migrate` service. Upgrading an existing database: take a backup first.
(A database from before "phase 4" also needs `sql/upgrade_to_phase4.sql` once.)

Upgrading an existing install:
- Postgres only reads `POSTGRES_PASSWORD` when the database is first created. An existing database keeps its old password, so change it first:
  `docker compose exec db psql -U cf -d cf -c "ALTER ROLE cf PASSWORD 'the-new-password'"`.
- YouTube accounts connected before this version have no channel stored. It is filled in on the next channel analysis or reconnect,
  so users should press Analyze (or reconnect) once.

## 4. Approvals (start these early, they are reviewed by people)
- **Google:** add `https://api.yourdomain.com/auth/google/callback` as a redirect URI, publish the OAuth consent screen and request
  verification. In "Testing" mode you are limited to 100 test users and they must reconnect every 7 days.
- **YouTube API:** upload one test video and check that it can be made public. Request more quota if you need it.
- **Meta:** add `https://api.yourdomain.com/auth/instagram/callback` and request app review.
- **Razorpay:** complete business KYC. Turn on only UPI in the dashboard. Add a webhook to
  `https://api.yourdomain.com/billing/webhook/razorpay` with the `order.paid` event.
- **Legal pages:** `/privacy` and `/terms` are drafts. Fill the bracketed parts and have them checked before launch.

## 5. Before charging users
Measure what a finished minute costs you and set the credit prices (see README).

## Limits of "no human involved"
- Users connect their accounts once. If Google or Meta revokes access, they must reconnect.
- "Go live at" 09:00 means YouTube's own scheduler when the video is ready 16+ minutes early, otherwise the upload starts at 09:00.
  Set "Start at" early enough for rendering.
- Unverifiable claims are rewritten out. If any remain, the video waits for the owner's approval instead of publishing.
- YouTube does not pay for mass-produced, templated videos. Original insight and variety matter.
