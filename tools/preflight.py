"""Run on the server before going live:  python3 tools/preflight.py
Reads .env and lists what would stop a production launch. Prints names only, never values."""
import pathlib
import sys

path = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else pathlib.Path(__file__).resolve().parent.parent / ".env")
if not path.is_file():
    sys.exit("No .env found. Run: python3 tools/make_env.py")
env = {}
for line in path.read_text().splitlines():
    if "=" in line and not line.lstrip().startswith("#"):
        k, v = line.split("=", 1)
        env[k.strip()] = v.split(" #")[0].strip().strip('"').strip("'")

errors, warnings = [], []
for k in ("DOMAIN", "POSTGRES_PASSWORD", "JWT_SECRET", "FERNET_KEY", "ANTHROPIC_API_KEY", "GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET",
          "SMTP_HOST", "PEXELS_API_KEY"):
    if not env.get(k):
        errors.append(f"{k} is empty")
if env.get("POSTGRES_PASSWORD") and not env["POSTGRES_PASSWORD"].isalnum():
    errors.append("POSTGRES_PASSWORD must be letters and digits only")
if not any(env.get(k) for k in ("GOOGLE_TTS_API_KEY", "SARVAM_API_KEY", "ELEVENLABS_API_KEY")):
    errors.append("No voice key: set GOOGLE_TTS_API_KEY, SARVAM_API_KEY or ELEVENLABS_API_KEY")
razorpay = [env.get(k) for k in ("RAZORPAY_KEY_ID", "RAZORPAY_KEY_SECRET", "RAZORPAY_WEBHOOK_SECRET")]
paypal = [env.get(k) for k in ("PAYPAL_CLIENT_ID", "PAYPAL_CLIENT_SECRET", "PAYPAL_WEBHOOK_ID")]
if not all(razorpay):
    warnings.append("UPI is off (RAZORPAY_* incomplete)")
if not all(paypal):
    warnings.append("PayPal is off (PAYPAL_* incomplete)")
if env.get("RAZORPAY_KEY_ID", "").startswith("rzp_test"):
    warnings.append("Razorpay is using TEST keys")
if env.get("PAYPAL_ENV") == "sandbox":
    warnings.append("PayPal is in sandbox mode")
if not env.get("INSTAGRAM_APP_ID"):
    warnings.append("Instagram is off (INSTAGRAM_APP_ID empty)")
legal = path.parent / "web" / "app" / "legal.ts"
if legal.is_file() and '"[' in legal.read_text():
    warnings.append("web/app/legal.ts still has [placeholders] (privacy and terms pages)")
if not env.get("ADMIN_EMAILS"):
    warnings.append("ADMIN_EMAILS is empty: no admin page and no alert emails")
if env.get("YOUTUBE_AUDIT_PASSED", "").lower() != "true":
    warnings.append("YOUTUBE_AUDIT_PASSED is not true: users are told that uploads stay private")

for w in warnings:
    print("WARNING:", w)
for e in errors:
    print("MISSING:", e)
print("Ready to start." if not errors else f"{len(errors)} thing(s) to fix before launch.")
sys.exit(1 if errors else 0)
