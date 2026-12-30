# Going live: website on Cloudflare, backend on your server

| Part | Address | Runs on | Deployed by |
|---|---|---|---|
| Website | `vidsarathi.com` | Cloudflare | GitHub Actions, on every change to `web/` on `main` |
| API, video rendering, database | `api.vidsarathi.com` | Your Linux server | You, with `./deploy/backend.sh` |

The backend cannot run on Cloudflare: it renders video with FFmpeg and needs Postgres and always-running workers.

## 1. Buy the domain and the server
1. Buy `vidsarathi.com`. Buying it in Cloudflare (**Domain Registration**) saves a step. Bought elsewhere: add the site in Cloudflare and
   change the nameservers at your registrar to the two Cloudflare shows. Also consider `vidsarthi.com`, a likely misspelling.
2. Rent an Ubuntu LTS server: start with 4 vCPU, 8 GB RAM, 100 GB disk (Mumbai or Bangalore for Indian users). Note its IP address.

## 2. DNS in Cloudflare
- Add an **A** record: name `api`, value the server's IP, proxy status **DNS only** (grey cloud). With the orange cloud the server sees
  Cloudflare's address instead of the visitor's, so sign-in limits would be shared between strangers.
- Do **not** add a record for `vidsarathi.com` itself; the website deploy creates it. Delete any parking record on it.
- Optional: send `www` to the main address with a Cloudflare redirect rule. The app must be opened on `vidsarathi.com`.

## 3. Website: connect CI/CD
1. Cloudflare: create an API token from the **Edit Cloudflare Workers** template, limited to your account and the `vidsarathi.com` zone.
2. Copy your **Account ID** (shown in the Workers & Pages overview).
3. GitHub: repository **Settings > Secrets and variables > Actions > New repository secret**:
   `CLOUDFLARE_API_TOKEN` and `CLOUDFLARE_ACCOUNT_ID`.
4. **Actions > deploy-web > Run workflow**. After that it runs by itself when `web/` changes on `main`.
5. Open `https://vidsarathi.com`. Sign-in works once the backend is up.

Different names are set as repository **variables** (not secrets): `API_URL`, `APP_NAME`; also change the domain in `web/wrangler.jsonc`.
Do not also connect the repository in Cloudflare's own "Workers Builds", or every change is deployed twice.

## 4. Backend: first deploy
On the server:
```bash
curl -fsSL https://get.docker.com | sudo sh
sudo ufw allow OpenSSH && sudo ufw allow 80 && sudo ufw allow 443 && sudo ufw enable
sudo usermod -aG docker $USER      # then log out and in again

ssh-keygen -t ed25519 -f ~/.ssh/id_ed25519 -N ""
cat ~/.ssh/id_ed25519.pub          # add in GitHub: repository Settings > Deploy keys (read only)

sudo mkdir -p /opt/vidsarathi /var/backups/vidsarathi && sudo chown $USER /opt/vidsarathi /var/backups/vidsarathi
git clone git@github.com:arogyaaifuture-healthcare/autopilot.git /opt/vidsarathi && cd /opt/vidsarathi
python3 tools/make_env.py
nano .env
```
In `.env` set:
```
DOMAIN=vidsarathi.com
APP_NAME=VidSarathi
POSTGRES_PASSWORD=<long, letters and digits only>
DEV_AUTO_VERIFY=false
MAIL_FROM=VidSarathi <no-reply@vidsarathi.com>
```
plus your keys: `SMTP_*`, `ANTHROPIC_API_KEY`, `PEXELS_API_KEY`, `PIXABAY_API_KEY`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`,
`GOOGLE_TTS_API_KEY`, `RAZORPAY_*`, `PAYPAL_*`. Then:
```bash
./deploy/backend.sh
```
It stops and lists anything missing, and finishes when `https://api.vidsarathi.com/health` answers.

**Updating the backend later:** `cd /opt/vidsarathi && ./deploy/backend.sh` (it backs up the database first). When a change touches
both parts, update the backend as soon as you merge.

**Nightly backup** (`crontab -e`), and copy the folder to another machine:
`15 3 * * * cd /opt/vidsarathi && BACKUP_MEDIA=1 ./deploy/backup.sh >> $HOME/vidsarathi-backup.log 2>&1`

Keep a copy of `.env` somewhere safe. Without `FERNET_KEY`, connected accounts cannot be read again.

## 5. Email
- Receiving `support@vidsarathi.com`: Cloudflare **Email Routing** forwards it to your Gmail.
- Sending sign-up and reset emails needs an SMTP service (for example Amazon SES, Brevo or Resend). Add the SPF and DKIM records it
  gives you in Cloudflare DNS, then put its details in `SMTP_*`.

## 6. Accounts that need approval (start early)
Details are in `DEPLOY.md` section 4. The addresses to enter:

| Where | Value |
|---|---|
| Google consent screen: home, privacy, terms | `https://vidsarathi.com`, `/privacy`, `/terms` |
| Google OAuth redirect URI | `https://api.vidsarathi.com/auth/google/callback` |
| Instagram redirect URI (only if used) | `https://api.vidsarathi.com/auth/instagram/callback` |
| Razorpay webhook (`order.paid`) | `https://api.vidsarathi.com/billing/webhook/razorpay` |
| PayPal webhook | `https://api.vidsarathi.com/billing/webhook/paypal` |

## 7. Before inviting users
1. Fill the bracketed parts in `web/app/privacy/page.tsx` and `web/app/terms/page.tsx` (business name, address, contact email, date,
   providers, backup period, refund policy, governing law). Google and the payment companies read these pages.
2. Do the trial run in `DEPLOY.md` section 6 with your own accounts.
