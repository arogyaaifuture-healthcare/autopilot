import uuid
from datetime import datetime, timezone

from sqlalchemy import JSON, BigInteger, Boolean, Float, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base


def _id() -> str:
    return uuid.uuid4().hex


def _now() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    email: Mapped[str | None] = mapped_column(String(320), unique=True, nullable=True)  # Instagram login has no email
    name: Mapped[str] = mapped_column(String(200), default="")
    password_hash: Mapped[str | None] = mapped_column(String(100), nullable=True)
    email_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    session_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0")   # raise it to sign out every device
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class Usage(Base):
    """Monthly totals for shared provider allowances (e.g. free voice characters)."""
    __tablename__ = "usage_counters"
    key: Mapped[str] = mapped_column(String(48), primary_key=True)
    month: Mapped[str] = mapped_column(String(7), primary_key=True)
    amount: Mapped[int] = mapped_column(BigInteger, default=0)


class ChannelAssistant(Base):
    """What the owner lets the app handle on one channel."""
    __tablename__ = "channel_assistants"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    channel_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    modes: Mapped[dict] = mapped_column(JSON, default=dict)           # question|praise|correction|spam -> off|ask|auto
    voice: Mapped[str] = mapped_column(Text, default="")              # how the owner talks, what never to claim
    daily_limit: Mapped[int] = mapped_column(Integer, default=20)
    watch_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    next_poll_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    last_error: Mapped[str | None] = mapped_column(String(300), nullable=True)
    audit: Mapped[dict | None] = mapped_column(JSON, nullable=True)    # latest channel report
    video_mode: Mapped[str] = mapped_column(String(8), default="off", server_default="off")   # new uploads: off|ask|auto
    weekly_report: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    next_report_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    next_care_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    manage_error: Mapped[str | None] = mapped_column(String(300), nullable=True)


class VideoSuggestion(Base):
    """A proposed change to the text of a video already on YouTube."""
    __tablename__ = "video_suggestions"
    __table_args__ = (UniqueConstraint("channel_id", "video_id"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    channel_id: Mapped[str] = mapped_column(String(64))
    video_id: Mapped[str] = mapped_column(String(32))
    old: Mapped[dict] = mapped_column(JSON, default=dict)              # title, description, tags when suggested
    new: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(10), default="pending")  # pending|sending|done|rejected|failed
    error: Mapped[str | None] = mapped_column(String(300), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class CommentItem(Base):
    __tablename__ = "comment_items"
    __table_args__ = (UniqueConstraint("channel_id", "comment_id"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    channel_id: Mapped[str] = mapped_column(String(64))
    comment_id: Mapped[str] = mapped_column(String(128))
    video_id: Mapped[str] = mapped_column(String(32), default="")
    author: Mapped[str] = mapped_column(String(200), default="")
    text: Mapped[str] = mapped_column(Text, default="")
    category: Mapped[str] = mapped_column(String(12), default="other")
    action: Mapped[str] = mapped_column(String(8), default="none")     # reply | hold | none
    reply_text: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(10), default="pending")  # pending|sending|done|rejected|skipped|failed
    error: Mapped[str | None] = mapped_column(String(300), nullable=True)
    acted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class OAuthAccount(Base):
    __tablename__ = "oauth_accounts"
    # one Google login can own several YouTube channels (brand accounts), so the channel is part of the identity
    __table_args__ = (UniqueConstraint("provider", "provider_user_id", "channel_id", name="uq_oauth_identity_channel"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    provider: Mapped[str] = mapped_column(String(20))  # google | instagram
    provider_user_id: Mapped[str] = mapped_column(String(100))
    display_name: Mapped[str] = mapped_column(String(200), default="")
    channel_id: Mapped[str] = mapped_column(String(64), default="", server_default="")        # YouTube channel; "" for Instagram
    channel_title: Mapped[str] = mapped_column(String(200), default="", server_default="")
    selected: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))  # the channel Studio works on
    access_token_enc: Mapped[str] = mapped_column(Text, default="")
    refresh_token_enc: Mapped[str] = mapped_column(Text, default="")
    scopes: Mapped[str] = mapped_column(Text, default="")
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class LedgerEntry(Base):
    """Append-only credit ledger. Balance = SUM(delta). Never update or delete rows."""
    __tablename__ = "credit_ledger"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    delta: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(String(50))
    job_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    idempotency_key: Mapped[str] = mapped_column(String(100), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (
        Index("ix_jobs_status_created", "status", "created_at"),
        Index("uq_jobs_one_active", "user_id", "kind", unique=True,
              postgresql_where=text("status in ('queued','running') and kind not in ('video','autopilot_run')")),
    )
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(20), default="queued")  # queued|running|done|failed
    progress: Mapped[int] = mapped_column(Integer, default=0)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    result: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    credits_reserved: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)


class ChannelProfile(Base):
    __tablename__ = "channel_profiles"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    channel_id: Mapped[str] = mapped_column(String(64), primary_key=True, default="", server_default="")  # one analysis per channel
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    analyzed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class Topic(Base):
    __tablename__ = "topics"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(300))
    data: Mapped[dict] = mapped_column(JSON, default=dict)  # angle, why_now, evidence, scores, risks
    status: Mapped[str] = mapped_column(String(20), default="proposed")  # proposed|approved|rejected
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class Script(Base):
    __tablename__ = "scripts"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    topic_id: Mapped[str] = mapped_column(ForeignKey("topics.id", ondelete="CASCADE"))
    language: Mapped[str] = mapped_column(String(8))
    minutes: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="draft")  # draft|approved
    content: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)


class Video(Base):
    __tablename__ = "videos"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    script_id: Mapped[str] = mapped_column(ForeignKey("scripts.id", ondelete="CASCADE"))
    job_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    title: Mapped[str] = mapped_column(String(300), default="")
    language: Mapped[str] = mapped_column(String(8))
    fmt: Mapped[str] = mapped_column(String(12))          # landscape | portrait
    resolution: Mapped[int] = mapped_column(Integer)      # 720 | 1080
    duration: Mapped[float] = mapped_column(Float, default=0)
    size_bytes: Mapped[int] = mapped_column(BigInteger, default=0)
    rel_dir: Mapped[str] = mapped_column(String(200))     # folder under MEDIA_DIR
    attributions: Mapped[list] = mapped_column(JSON, default=list)
    meta: Mapped[dict] = mapped_column(JSON, default=dict)             # scene timings (for chapters), where each visual came from
    seo: Mapped[dict | None] = mapped_column(JSON, nullable=True)      # titles, description, tags, thumbnail hooks
    thumbnails: Mapped[list] = mapped_column(JSON, default=list)       # file names under rel_dir
    youtube: Mapped[dict | None] = mapped_column(JSON, nullable=True)  # uploaded video id/url/privacy
    ig: Mapped[dict | None] = mapped_column(JSON, nullable=True)       # published Instagram reel id/permalink
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class UserKey(Base):
    """Bring-your-own-key: the user's own provider keys, encrypted. Steps that use them cost the user 0 credits."""
    __tablename__ = "user_keys"
    __table_args__ = (UniqueConstraint("user_id", "provider"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    provider: Mapped[str] = mapped_column(String(20))
    key_enc: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class AutopilotPlan(Base):
    __tablename__ = "autopilot_plans"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(100), default="My channel")
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    tz: Mapped[str] = mapped_column(String(64), default="Asia/Kolkata")
    start_time: Mapped[str] = mapped_column(String(5), default="07:00")          # when the run starts (local time)
    publish_time: Mapped[str | None] = mapped_column(String(5), nullable=True)   # when the video goes live (local time); null = as soon as ready
    days: Mapped[list] = mapped_column(JSON, default=lambda: [0, 1, 2, 3, 4, 5, 6])   # Monday=0
    config: Mapped[dict] = mapped_column(JSON, default=dict)
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class AutopilotRun(Base):
    __tablename__ = "autopilot_runs"
    __table_args__ = (UniqueConstraint("plan_id", "scheduled_for"),)   # two workers can never start the same run
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    plan_id: Mapped[str] = mapped_column(ForeignKey("autopilot_plans.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    scheduled_for: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(20), default="queued")   # queued|running|done|failed
    steps: Mapped[list] = mapped_column(JSON, default=list)
    result: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    credits_spent: Mapped[int] = mapped_column(Integer, default=0)
    pending: Mapped[dict | None] = mapped_column(JSON(none_as_null=True), nullable=True)   # paid step in flight: refunded if the worker dies
    config: Mapped[dict | None] = mapped_column(JSON, nullable=True)                       # plan settings and channel, frozen when queued
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)   # next post still to send
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class EmailAutomation(Base):
    __tablename__ = "email_automations"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(100), default="Inbox assistant")
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    imap_host: Mapped[str] = mapped_column(String(200))
    imap_port: Mapped[int] = mapped_column(Integer, default=993)
    smtp_host: Mapped[str] = mapped_column(String(200))
    smtp_port: Mapped[int] = mapped_column(Integer, default=587)
    username: Mapped[str] = mapped_column(String(320))
    password_enc: Mapped[str] = mapped_column(Text)
    instructions: Mapped[str] = mapped_column(Text, default="")        # tone, rules, facts the assistant may use
    signature: Mapped[str] = mapped_column(Text, default="")
    mode: Mapped[str] = mapped_column(String(10), default="draft")     # draft (email it to the owner) | send
    poll_minutes: Mapped[int] = mapped_column(Integer, default=5)
    max_per_day: Mapped[int] = mapped_column(Integer, default=30)
    last_uid: Mapped[int] = mapped_column(Integer, default=0)
    next_poll_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class EmailLog(Base):
    __tablename__ = "email_logs"
    __table_args__ = (UniqueConstraint("automation_id", "message_id"),)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    automation_id: Mapped[str] = mapped_column(ForeignKey("email_automations.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    message_id: Mapped[str] = mapped_column(String(300))
    from_addr: Mapped[str] = mapped_column(String(320), default="")
    subject: Mapped[str] = mapped_column(String(300), default="")
    action: Mapped[str] = mapped_column(String(12))                    # replied | drafted | pending | sending | skipped | error
    meta: Mapped[dict | None] = mapped_column(JSON, nullable=True)     # what is needed to send an approved draft
    reason: Mapped[str] = mapped_column(String(300), default="")
    reply_text: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
