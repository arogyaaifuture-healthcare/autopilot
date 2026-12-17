"""Creates .env for local use with fresh secrets:  python3 tools/make_env.py"""
import base64, pathlib, secrets, sys
root = pathlib.Path(__file__).resolve().parent.parent
env = root / ".env"
if env.exists() and "--force" not in sys.argv:
    sys.exit(".env already exists (use --force to overwrite)")
text = (root / ".env.example").read_text()
fernet = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()   # same format cryptography's Fernet.generate_key() produces
text = text.replace("JWT_SECRET=", f"JWT_SECRET={secrets.token_urlsafe(48)}", 1).replace("FERNET_KEY=", f"FERNET_KEY={fernet}", 1).replace("DEV_AUTO_VERIFY=false", "DEV_AUTO_VERIFY=true", 1)
env.write_text(text)
print("Wrote .env with fresh JWT_SECRET and FERNET_KEY (and DEV_AUTO_VERIFY=true for local testing: remove it in production). Add your provider keys to it, then: docker compose up --build")
