# Going live

**Website on Cloudflare and backend on your own server (vidsarathi.com)? Follow `DEPLOY_CLOUDFLARE.md`.** This file has the details
of the approvals, and the setup where one server runs everything.

## Order of work
| When | Do |
|---|---|
| Day 1 | Buy the domain. Start the approvals in section 4 (other people review them, so they take longest) |
| Day 1-2 | Server, DNS, `.env`, start the stack (sections 1-3) |
| Day 3-5 | Full trial run with your own accounts (section 6) |
| After approvals | Open sign-up to the public |

## 1. Server and domain
- A Linux server (Ubuntu LTS) with Docker and Compose 2.24+. Video rendering is CPU bound: start with 4 vCPU, 8 GB RAM, 100 GB disk, in
  Mumbai or Bangalore if most users are in India.
- DNS A records for `yourdomain.com` and `api.yourdomain.com` pointing at the server. Open only ports 22, 80 and 443.

## 2. Settings
```bash
git clone <repo> /opt/creatorflow && cd /opt/creatorflow
python3 tools/make_env.py       # fresh JWT_SECRET and FERNET_KEY
python3 tools/preflight.py      # lists what is still missing
```
In `.env` set: `DOMAIN`, `APP_NAME`, `MAIL_FROM`, `POSTGRES_PASSWORD` (letters and digits only), `DEV_AUTO_VERIFY=false`, `SMTP_*`,
`ANTHROPIC_API_KEY`, `PEXELS_API_KEY`, `PIXABAY_API_KEY`, `GOOGLE_CLIENT_ID/SECRET`, `INSTAGRAM_APP_ID/SECRET`,
`RAZORPAY_*`, `PAYPAL_*` and at least one voice key.

**Voices.** `GOOGLE_TTS_API_KEY` covers all 10 languages with a large monthly free allowance: in Google Cloud enable
"Cloud Text-to-Speech API" and billing, create an API key and restrict it to that API. The app stops at
`GOOGLE_TTS_MONTHLY_CHARS` (default 3,500,000, roughly 60 hours of speech or more) so you are not billed by surprise; check Google's
current allowance. `SARVAM_API_KEY` / `ELEVENLABS_API_KEY` are optional paid voices with more natural speech.

## 3. Start
```bash
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build
curl https://api.yourdomain.com/health
```
Database tables are created and upgraded by the `migrate` service. HTTPS certificates are automatic.

**Backups.** Add to cron, and copy the folder to another machine:
`15 3 * * * cd /opt/creatorflow && BACKUP_MEDIA=1 ./deploy/backup.sh >> /var/log/creatorflow-backup.log 2>&1`
Keep a copy of `FERNET_KEY` somewhere safe: without it, stored account tokens cannot be read.
Restore (with `C="docker compose -f docker-compose.yml -f docker-compose.prod.yml"`):
```bash
$C stop api worker
$C exec -T db pg_restore -U cf -d cf --clean --if-exists < db-DATE.dump
$C run --rm -T --no-deps api tar -C /data -xz < media-DATE.tar.gz
$C start api worker
```

**Updating:** `./deploy/backup.sh && git pull` and the same `up -d --build`.

Upgrading an existing install:
- Back up first. A database from before "phase 4" also needs `sql/upgrade_to_phase4.sql` once.
- Postgres only reads `POSTGRES_PASSWORD` when the database is first created. An existing database keeps its old password, so change it first:
  `docker compose exec db psql -U cf -d cf -c "ALTER ROLE cf PASSWORD 'the-new-password'"`.
- YouTube accounts connected earlier have no channel stored. It is filled in on the next channel analysis or reconnect.

## 4. Approvals

### Google (sign-in and YouTube)
1. Google Cloud project: enable YouTube Data API v3 and YouTube Analytics API.
2. OAuth consent screen: app name, support email, home page `https://yourdomain.com`, privacy `https://yourdomain.com/privacy`,
   terms `https://yourdomain.com/terms`, authorised domain `yourdomain.com` (verify it in Search Console).
3. OAuth client (Web): redirect URI `https://api.yourdomain.com/auth/google/callback`.
4. **While testing:** add each user's Gmail under "Test users" (100 at most). Their connection expires every 7 days and they reconnect.
5. **For public sign-up:** publish the app and submit for verification: a reason for each YouTube scope and an unlisted screen recording
   showing the consent screen and how each scope is used. Without it, new users see a warning and are capped at 100.
6. Channel management (comments and video text) asks, only from users who turn it on, for `https://www.googleapis.com/auth/youtube.force-ssl`. Add it to the
   consent screen and include it in the same verification (the redirect URI is the same as above).
- Comment quota: replying or holding a comment costs 50 units, and the whole service shares 10,000 units a day by default.
  Changing a video's text also costs 50 units. `YOUTUBE_ACTION_UNITS_PER_DAY=7000` allows 140 comment actions and video changes
  a day **across all users**, leaving room for reading.
  Apply for a higher quota (YouTube API Services audit and quota extension form) before many people use it.
- Uploads: each project has its own daily upload quota (default 100 a day). Request more in the console before you need it.

### Meta (Instagram) - only needed for Instagram posting
- Users need an Instagram Business or Creator account.
- Create a Meta app with the Instagram use case, redirect URI `https://api.yourdomain.com/auth/instagram/callback`.
- Posting for *other people's* accounts needs Advanced Access through App Review: working public site, privacy policy, 1024x1024 icon,
  test instructions and a screen recording for each permission. Meta may also ask for business verification.
- Until approved, only accounts added as testers in the Meta app work. You can launch with YouTube only and add this later.

### Razorpay (India, UPI)
Complete KYC. Turn on only UPI. Webhook `https://api.yourdomain.com/billing/webhook/razorpay`, event `order.paid`.

### PayPal (outside India, US dollars)
Indian PayPal accounts can take payments only from abroad. Open a PayPal **Business** account, create a REST app at
developer.paypal.com, and add a webhook `https://api.yourdomain.com/billing/webhook/paypal` with the events
`CHECKOUT.ORDER.APPROVED`, `PAYMENT.CAPTURE.COMPLETED`, `PAYMENT.CAPTURE.REFUNDED` and `PAYMENT.CAPTURE.REVERSED`. Put the client id, secret and webhook id in `.env`. Test with `PAYPAL_ENV=sandbox` first.
Ask your accountant about GST/LUT for export of services and the purpose code PayPal asks for.

### Refunds
Credits are **not** removed automatically when you refund a payment or a buyer wins a dispute (Razorpay or PayPal). Refund in the
provider's dashboard, then remove the credits (here 100, from the buyer's email; use the payment id so it cannot run twice):
```bash
docker compose -f docker-compose.yml -f docker-compose.prod.yml exec api python -c "
import asyncio; from sqlalchemy import select; from app import credits; from app.db import SessionLocal; from app.models import User
async def main():
    async with SessionLocal() as db:
        u = await db.scalar(select(User).where(User.email == 'buyer@example.com'))
        await credits.apply(db, u.id, -100, 'refund_adjustment', 'refund:PAYMENT_ID'); await db.commit()
asyncio.run(main())"
```
It refuses if the credits are already spent.

## 5. Legal and prices
- `/privacy` and `/terms` are drafts. Fill in `web/app/legal.ts` and have the pages checked before launch.
- Pack prices are in `api/app/routes/billing.py`; the reasoning is in `PRICING.md`. After the trial run, compare it with your real bills.

## 6. Trial run before real users
1. Register, confirm the email (proves SMTP works), connect YouTube, analyse the channel.
2. Make one Short and one long video in Hindi with the Google voice. Listen to it.
3. Upload as public and check on YouTube that it is public.
4. Set an Autopilot plan 30 minutes ahead and confirm it posts by itself.
5. Buy the smallest pack by UPI, and by PayPal (sandbox first). Credits must arrive once.
6. Run `./deploy/backup.sh` and restore it on a spare machine.

## Limits of "no human involved"
- Users connect their accounts once. If Google or Meta revokes access (every 7 days while in Testing), they must reconnect.
- "Go live at" 09:00 means YouTube's own scheduler when the video is ready 16+ minutes early, otherwise the upload starts at 09:00.
  Set "Start at" early enough for rendering.
- Unverifiable claims are rewritten out. If any remain, the video waits for the owner's approval instead of publishing.
- YouTube does not pay for mass-produced, templated videos. Original insight and variety matter.
