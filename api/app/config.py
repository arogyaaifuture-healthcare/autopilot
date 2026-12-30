from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: str = "postgresql+asyncpg://cf:cf@localhost:5432/cf"
    redis_url: str = "redis://localhost:6379/0"
    jwt_secret: str = "change-me"
    fernet_key: str = ""  # python -c "from cryptography.fernet import Fernet;print(Fernet.generate_key().decode())"
    web_url: str = "http://localhost:3000"
    api_url: str = "http://localhost:8000"
    cookie_secure: bool = False
    google_client_id: str = ""
    google_client_secret: str = ""
    instagram_app_id: str = ""
    instagram_app_secret: str = ""
    signup_bonus_credits: int = 20
    rate_limit_per_minute: int = 120
    max_video_minutes: int = 30
    anthropic_api_key: str = ""
    llm_model: str = "claude-sonnet-5-6"
    llm_effort: str = "low"            # low | medium | high; empty = do not send it (for a model without the setting)
    analysis_ttl_hours: int = 24
    topics_credit_cost: int = 2
    cookie_domain: str = ""          # production: ".yourdomain.com" so app. and api. subdomains share the session
    dev_auto_verify: bool = False      # LOCAL TESTING ONLY: treat new email accounts as confirmed (no mail server needed)
    allow_insecure_dev: bool = False  # lets the API boot with placeholder secrets (local only)
    auto_create_tables: bool = True   # dev convenience. Production: false + `alembic upgrade head`
    smtp_host: str = ""               # empty = emails are written to the server log (dev only)
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    mail_from: str = "VidSarathi <no-reply@localhost>"   # set MAIL_FROM to your own name and domain
    eleven_api_key: str = Field(default="", validation_alias=AliasChoices("ELEVENLABS_API_KEY", "ELEVEN_API_KEY"))
    eleven_model_id: str = "eleven_v3"   # Bengali and Punjabi are listed for eleven_v3 only (not multilingual_v2)
    eleven_default_voice_id: str = ""
    pexels_api_key: str = ""
    pixabay_api_key: str = ""
    openai_api_key: str = ""
    openai_image_model: str = "gpt-image-2.5-sunburst"   # gpt-image-1 was retired; check OpenAI's current model list
    openai_image_quality: str = "low"
    ai_image_credits: int = 2            # see PRICING.md; raise it if you raise the image quality
    seo_credit_cost: int = 1
    pexels_hourly_budget: int = 150      # Pexels free tier is 200 requests/hour; keep headroom
    media_dir: str = "./media"
    music_dir: str = "./music"           # put tracks you hold a licence for here; optional
    fonts_dir: str = ""                  # optional extra subtitle fonts
    render_parallel: int = 0             # 0 = auto (CPU cores / 2)
    runway_api_key: str = ""
    runway_model: str = "gen4_turbo"
    ai_clip_seconds: int = 5
    ai_clip_credits: int = 10            # per animated clip; the still image is charged separately (PRICING.md)
    sarvam_api_key: str = ""
    sarvam_model: str = "bulbul:v3"
    sarvam_speaker: str = "shubh"
    public_base_url: str = ""            # must be reachable from the internet for Instagram publishing (defaults to API_URL)
    instagram_graph_version: str = "v25.0"
    sentry_dsn: str = ""
    metrics_token: str = ""              # if set, /metrics requires 'Authorization: Bearer <token>'
    db_pool_size: int = 10
    db_max_overflow: int = 10
    log_json: bool = True
    autopilot_tick_seconds: int = 30
    email_reply_credits: int = 1
    comment_batch_credits: int = 1           # per batch of up to 20 new comments sorted and drafted
    comment_poll_minutes: int = 30
    channel_check_credits: int = 1
    shorts_find_credits: int = 2
    youtube_action_units_per_day: int = 7000   # replies and holds cost 50 units each of the 10,000 daily quota shared by everyone
    razorpay_key_id: str = ""
    razorpay_key_secret: str = ""
    razorpay_webhook_secret: str = ""
    # PayPal is for buyers outside India (Indian accounts cannot take domestic PayPal payments)
    paypal_client_id: str = ""
    paypal_client_secret: str = ""
    paypal_webhook_id: str = ""
    paypal_env: str = "live"             # live | sandbox
    # Google Cloud Text-to-Speech: all 10 languages, large monthly free allowance
    google_tts_api_key: str = ""
    google_tts_monthly_chars: int = 3_500_000   # our own stop, below Google's free WaveNet allowance; 0 = no limit
    app_name: str = "VidSarathi"
    # Running the service
    video_keep_days: int = 30            # video files older than this are deleted to save disk; 0 = keep forever
    admin_emails: str = ""               # comma separated; these accounts (email confirmed) get the /admin page
    alert_email: str = ""                # where server alerts go; empty = the admin emails
    disk_alert_percent: int = 85
    youtube_audit_passed: bool = False   # set true once Google approves the API audit; until then uploads are locked private


settings = Settings()
