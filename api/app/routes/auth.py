from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

import hashlib
import logging
import re

import httpx
from email_validator import EmailNotValidError, validate_email
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import credits
from ..config import settings
from ..db import get_db
from ..deps import session_user, ip_rate_limit
from ..models import OAuthAccount, User
from ..security import (encrypt, decrypt, fingerprint, hash_password, make_purpose_token, make_token, new_state,
                        read_purpose_token, verify_password)
from ..services import channels, mailer, usage, youtube
from ..deps import current_user

router = APIRouter(prefix="/auth", tags=["auth"])
log = logging.getLogger("auth")
GOOGLE_SCOPES = ("openid email profile https://www.googleapis.com/auth/youtube.readonly "
                 "https://www.googleapis.com/auth/yt-analytics.readonly")  # upload scope requested later, when needed
IG_SCOPES = "instagram_business_basic,instagram_business_content_publish"


def _set_session(resp, user: User):
    resp.set_cookie("session", make_token(user.id, user.session_version or 0), httponly=True, samesite="lax",
                    secure=settings.cookie_secure, max_age=7 * 86400, path="/", domain=settings.cookie_domain or None)
    return resp


async def _new_user(db: AsyncSession, email: str | None, name: str, pw_hash: str | None = None, verified: bool = False) -> User:
    user = User(email=email, name=name, password_hash=pw_hash, email_verified=verified)
    db.add(user)
    await db.flush()
    first = True
    if email:     # only a fingerprint of the address is kept, so deleting and re-registering earns nothing new
        first = await usage.first_time(db, "bonus:" + hashlib.sha256(email.lower().encode()).hexdigest()[:32])
    if first:
        await credits.apply(db, user.id, settings.signup_bonus_credits, "signup_bonus", f"signup:{user.id}")
    return user


def _clean_name(name: str) -> str:
    """Names appear in emails we send, so they must not be able to carry a message or a link."""
    name = " ".join(name.split())
    return "" if re.search(r"://|www\.|\.[a-z]{2,}/", name, re.I) else name[:60]


class Register(BaseModel):
    email: str
    password: str = Field(min_length=8, max_length=128)
    name: str = Field(default="", max_length=200)


class Login(BaseModel):
    email: str
    password: str


@router.post("/register", dependencies=[Depends(ip_rate_limit)])
async def register(body: Register, db: AsyncSession = Depends(get_db)):
    try:
        email = validate_email(body.email, check_deliverability=False).normalized.lower()
    except EmailNotValidError:
        raise HTTPException(400, "Enter a valid email address")
    if await db.scalar(select(User).where(func.lower(User.email) == email)):
        raise HTTPException(409, "An account with this email already exists. Try signing in.")
    user = await _new_user(db, email, _clean_name(body.name), hash_password(body.password), verified=settings.dev_auto_verify)
    await db.commit()
    await _send_verification(user)
    return _set_session(JSONResponse({"ok": True}), user)


@router.post("/login", dependencies=[Depends(ip_rate_limit)])
async def login(body: Login, db: AsyncSession = Depends(get_db)):
    user = await db.scalar(select(User).where(func.lower(User.email) == body.email.strip().lower()))
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, "Email or password is incorrect")  # same message for both cases, no account probing
    return _set_session(JSONResponse({"ok": True}), user)


@router.post("/logout")
async def logout():
    r = JSONResponse({"ok": True})
    r.delete_cookie("session", path="/", domain=settings.cookie_domain or None)
    return r


def _state_redirect(url: str, state: str):
    r = RedirectResponse(url)
    r.set_cookie("oauth_state", state, httponly=True, samesite="lax", secure=settings.cookie_secure, max_age=600, domain=settings.cookie_domain or None)
    return r


def _check_state(request: Request, state: str):
    if not state or state != request.cookies.get("oauth_state"):
        raise HTTPException(400, "Login expired. Please try again.")


def _fail(msg: str, signed_in: bool = False):
    return RedirectResponse(f"{settings.web_url}/{'settings' if signed_in else ''}?error={msg}")


def _merge_redirect(current_id: str, other_id: str, provider: str):
    t = make_purpose_token(current_id, "merge", 15, o=other_id, p=provider)
    return RedirectResponse(f"{settings.web_url}/settings?merge={t}")


async def _take_over(db: AsyncSession, user: User):
    """The real owner of an unconfirmed address arrived: remove the password, sessions and anything planted to collect their data."""
    from sqlalchemy import delete
    from ..models import AutopilotPlan, ChannelAssistant, EmailAutomation, UserKey
    user.password_hash = None
    user.session_version = (user.session_version or 0) + 1
    for model in (UserKey, EmailAutomation, AutopilotPlan, ChannelAssistant):
        await db.execute(delete(model).where(model.user_id == user.id))


class LinkConflict(Exception):
    def __init__(self, code: str, other_user_id: str | None = None):
        self.code, self.other_user_id = code, other_user_id


async def _upsert_oauth(db, provider, puid, name, access, refresh, scopes, expires_in, email=None, link_user_id=None, same_account_only=False, channel_id="", channel_title="") -> User:
    rows = (await db.scalars(select(OAuthAccount).where(OAuthAccount.provider == provider, OAuthAccount.provider_user_id == puid))).all()
    known = rows[0] if rows else None      # this identity is already linked (maybe with another of its channels)
    acct = next((r for r in rows if r.channel_id == channel_id), None) or next((r for r in rows if not r.channel_id), None)
    if not channel_id and known:
        acct = next((r for r in rows if r.selected), known)
    if link_user_id:    # the visitor is signed in: this connect is meant for THEIR account, whatever email the other platform uses
        if known and known.user_id != link_user_id:
            raise LinkConflict("already_linked", known.user_id)       # this Instagram/Google identity belongs to a different CreatorFlow account
        if provider == "instagram" and not known and await db.scalar(
                select(OAuthAccount.id).where(OAuthAccount.user_id == link_user_id, OAuthAccount.provider == provider)):
            raise LinkConflict("different_account")                  # one Instagram per account: no silent replace
        if same_account_only and not known:
            raise LinkConflict("different_account")                  # upload permission must be granted by a connected Google account
    if provider == "google" and not channel_id and any(r.channel_id for r in rows):
        raise LinkConflict("channel_unreadable")    # we can't tell which channel these tokens are for: don't overwrite any
    if known:
        user = await db.get(User, known.user_id)
    else:
        user = await db.get(User, link_user_id) if link_user_id else None  # "Connect YouTube" while signed in
        if not user and email:
            user = await db.scalar(select(User).where(func.lower(User.email) == email))
            if user and not user.email_verified:
                await _take_over(db, user)  # someone may have pre-registered this email: nothing of theirs may survive
        if user and email and (user.email or "").lower() == email:
            user.email_verified = True  # Google proved ownership
        if not user:
            user = await _new_user(db, email, name, verified=True)  # platform-authenticated identity
    if not acct:
        acct = OAuthAccount(user_id=user.id, provider=provider, provider_user_id=puid)
        db.add(acct)
    if channel_id:
        acct.channel_id, acct.channel_title = channel_id, channel_title[:200]
    if provider == "google":      # the channel just connected becomes the one Studio works on
        for other in await channels.google_accounts(db, user.id):
            other.selected = False
        acct.selected = True
    acct.display_name = name
    acct.access_token_enc = encrypt(access)
    if refresh:  # Google only returns this on first consent: never overwrite with empty
        acct.refresh_token_enc = encrypt(refresh)
    acct.scopes = scopes
    acct.expires_at = datetime.now(timezone.utc) + timedelta(seconds=expires_in) if expires_in else None
    return user


# ---- YouTube / Google ----
@router.get("/google/start")
async def google_start():
    if not settings.google_client_id:
        return _fail("youtube_not_configured")
    state = new_state()
    q = urlencode({"client_id": settings.google_client_id, "redirect_uri": f"{settings.api_url}/auth/google/callback",
                   "response_type": "code", "scope": GOOGLE_SCOPES, "access_type": "offline",
                   "include_granted_scopes": "true", "prompt": "consent select_account", "state": state})
    return _state_redirect(f"https://accounts.google.com/o/oauth2/v2/auth?{q}", state)


@router.get("/google/callback")
async def google_callback(request: Request, code: str = "", state: str = "", error: str = "", db: AsyncSession = Depends(get_db)):
    if error or not code:
        return _fail("youtube_denied")
    _check_state(request, state)
    async with httpx.AsyncClient(timeout=15) as c:
        t = await c.post("https://oauth2.googleapis.com/token", data={
            "code": code, "client_id": settings.google_client_id, "client_secret": settings.google_client_secret,
            "redirect_uri": f"{settings.api_url}/auth/google/callback", "grant_type": "authorization_code"})
        if t.status_code != 200:
            return _fail("youtube_failed")
        tok = t.json()
        granted_scopes = tok.get("scope", "")
        if "youtube.readonly" not in granted_scopes:
            return _fail("youtube_permissions")
        info = (await c.get("https://openidconnect.googleapis.com/v1/userinfo",
                            headers={"Authorization": f"Bearer {tok['access_token']}"})).json()
    if "sub" not in info:
        return _fail("youtube_failed")
    channel_id, channel_title = await youtube.my_channel(tok["access_token"])   # the channel picked on Google's screen
    email = info.get("email").lower() if info.get("email_verified") and info.get("email") else None
    signed_in = await session_user(db, request.cookies.get("session"))
    me_id = signed_in.id if signed_in else None
    try:
        user = await _upsert_oauth(db, "google", info["sub"], info.get("name", ""), tok["access_token"], tok.get("refresh_token", ""),
                                   tok.get("scope", ""), tok.get("expires_in"), email, me_id, same_account_only=request.cookies.get("oauth_next") in ("studio", "manage"),
                                   channel_id=channel_id, channel_title=channel_title)
    except LinkConflict as c:
        await db.rollback()
        if c.code == "already_linked":
            return _merge_redirect(me_id, c.other_user_id, "google")
        if c.code == "channel_unreadable":
            return _fail("youtube_failed", bool(me_id))
        return _fail("youtube_other_account", True)
    await db.commit()
    nxt = request.cookies.get("oauth_next")
    resp = _set_session(RedirectResponse(f"{settings.web_url}/{nxt if nxt in ('studio', 'manage') else 'dashboard'}"), user)
    resp.delete_cookie("oauth_next", domain=settings.cookie_domain or None)
    return resp


async def _ask_google(db: AsyncSession, user: User, scope: str, back: str):
    """Extra permissions are asked only at the moment the user wants the feature, not at sign-up."""
    if not settings.google_client_id:
        return _fail("youtube_not_configured")
    if not await db.scalar(select(OAuthAccount.id).where(OAuthAccount.user_id == user.id, OAuthAccount.provider == "google").limit(1)):
        return RedirectResponse(f"{settings.api_url}/auth/google/start")    # connect YouTube first
    state = new_state()
    q = urlencode({"client_id": settings.google_client_id, "redirect_uri": f"{settings.api_url}/auth/google/callback", "response_type": "code",
                   "scope": f"https://www.googleapis.com/auth/{scope}", "access_type": "offline", "include_granted_scopes": "true",
                   "prompt": "consent", "state": state})
    r = _state_redirect(f"https://accounts.google.com/o/oauth2/v2/auth?{q}", state)
    r.set_cookie("oauth_next", back, httponly=True, samesite="lax", secure=settings.cookie_secure, max_age=600, domain=settings.cookie_domain or None)
    return r


@router.get("/google/upload/start")
async def google_upload_start(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    return await _ask_google(db, user, "youtube.upload", "studio")


@router.get("/google/comments/start")
async def google_comments_start(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    return await _ask_google(db, user, "youtube.force-ssl", "manage")


# ---- Instagram (Business Login for Instagram). Verify endpoints against current Meta docs before launch ----
@router.get("/instagram/start")
async def instagram_start():
    if not settings.instagram_app_id:
        return _fail("instagram_not_configured")
    state = new_state()
    q = urlencode({"client_id": settings.instagram_app_id, "redirect_uri": f"{settings.api_url}/auth/instagram/callback",
                   "response_type": "code", "scope": IG_SCOPES, "state": state})
    return _state_redirect(f"https://www.instagram.com/oauth/authorize?{q}", state)


@router.get("/instagram/callback")
async def instagram_callback(request: Request, code: str = "", state: str = "", error: str = "", db: AsyncSession = Depends(get_db)):
    if error or not code:
        return _fail("instagram_denied")
    _check_state(request, state)
    code = code.removesuffix("#_")
    async with httpx.AsyncClient(timeout=15) as c:
        t = await c.post("https://api.instagram.com/oauth/access_token", data={
            "client_id": settings.instagram_app_id, "client_secret": settings.instagram_app_secret,
            "grant_type": "authorization_code", "redirect_uri": f"{settings.api_url}/auth/instagram/callback", "code": code})
        if t.status_code != 200:
            return _fail("instagram_failed")
        short = t.json()
        ll = await c.get("https://graph.instagram.com/access_token", params={
            "grant_type": "ig_exchange_token", "client_secret": settings.instagram_app_secret, "access_token": short["access_token"]})
        tok = ll.json() if ll.status_code == 200 else {"access_token": short["access_token"], "expires_in": 3600}
        me = (await c.get("https://graph.instagram.com/me", params={"fields": "user_id,username", "access_token": tok["access_token"]})).json()
    puid = str(me.get("user_id") or short.get("user_id"))
    signed_in = await session_user(db, request.cookies.get("session"))
    me_id = signed_in.id if signed_in else None
    try:
        user = await _upsert_oauth(db, "instagram", puid, me.get("username", ""), tok["access_token"], "", IG_SCOPES, tok.get("expires_in"), None, me_id)
    except LinkConflict as c:
        await db.rollback()
        if c.code == "already_linked":
            return _merge_redirect(me_id, c.other_user_id, "instagram")
        return _fail("instagram_other_account", True)
    await db.commit()
    return _set_session(RedirectResponse(f"{settings.web_url}/{'studio' if me_id else 'dashboard'}"), user)


# ---- email verification, password reset, disconnect, delete ----
async def _send_verification(user: User):
    if not user.email or user.email_verified:
        return
    token = make_purpose_token(user.id, "verify", 60 * 24 * 3, e=user.email)
    try:
        await mailer.send(user.email, f"Confirm your email for {settings.app_name}",
                          f"Hi {user.name or 'there'},\n\nConfirm your email to unlock video creation:\n{settings.web_url}/verify?token={token}\n\nThis link expires in 3 days. If you didn't sign up, ignore this email.")
    except Exception:
        log.exception("could not send verification email")  # never block sign-up on email trouble


class TokenIn(BaseModel):
    token: str


@router.post("/verify")
async def verify_email(body: TokenIn, db: AsyncSession = Depends(get_db)):
    d = read_purpose_token(body.token, "verify")
    user = await db.get(User, d["sub"]) if d else None
    if not user or user.email != d.get("e"):
        raise HTTPException(400, "This link is invalid or has expired. Request a new one.")
    user.email_verified = True
    await db.commit()
    return {"ok": True}


@router.post("/verify/resend", dependencies=[Depends(ip_rate_limit)])
async def resend_verification(user: User = Depends(current_user)):
    await _send_verification(user)
    return {"ok": True}


class Forgot(BaseModel):
    email: str


@router.post("/forgot", dependencies=[Depends(ip_rate_limit)])
async def forgot(body: Forgot, db: AsyncSession = Depends(get_db)):
    user = await db.scalar(select(User).where(func.lower(User.email) == body.email.strip().lower()))
    if user:
        token = make_purpose_token(user.id, "reset", 30, h=fingerprint(user.password_hash))
        try:
            await mailer.send(user.email, f"Reset your {settings.app_name} password",
                              f"Use this link within 30 minutes to choose a new password:\n{settings.web_url}/reset?token={token}\n\nIf you didn't ask for this, ignore this email.")
        except Exception:
            log.exception("could not send reset email")
    return {"ok": True}  # same answer whether or not the account exists


class Reset(BaseModel):
    token: str
    password: str = Field(min_length=8, max_length=128)


@router.post("/reset", dependencies=[Depends(ip_rate_limit)])
async def reset(body: Reset, db: AsyncSession = Depends(get_db)):
    d = read_purpose_token(body.token, "reset")
    user = await db.get(User, d["sub"]) if d else None
    if not user or d.get("h") != fingerprint(user.password_hash):  # fingerprint changes after use, so a link works once
        raise HTTPException(400, "This reset link is invalid or has already been used.")
    user.password_hash = hash_password(body.password)
    user.session_version = (user.session_version or 0) + 1      # signs out anyone else holding a session
    user.email_verified = True  # they proved they control the inbox
    await db.commit()
    return _set_session(JSONResponse({"ok": True}), user)


@router.post("/disconnect/{provider}")
async def disconnect(provider: str, account_id: str | None = None, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    accts = (await db.scalars(select(OAuthAccount).where(OAuthAccount.user_id == user.id))).all()
    targets = [a for a in accts if a.provider == provider and (account_id is None or a.id == account_id)]
    if not targets:
        raise HTTPException(404, "Not connected")
    if not user.password_hash and len(targets) == len(accts):
        raise HTTPException(400, "This is your only way to sign in. Set a password first (use Forgot password), then disconnect.")
    gone = {t.id for t in targets}
    for t in targets:
        # revoking ends the whole Google grant, so only do it when no other channel of that login stays connected
        if not any(a.provider_user_id == t.provider_user_id and a.id not in gone for a in accts):
            await _revoke(t)
        await db.delete(t)
    await db.commit()
    return {"ok": True}


async def _revoke(acct: OAuthAccount):
    """Best effort: tell Google to revoke our access when the user disconnects or deletes their account."""
    if acct.provider != "google":
        return
    try:
        tok = decrypt(acct.refresh_token_enc) or decrypt(acct.access_token_enc)
        async with httpx.AsyncClient(timeout=10) as c:
            await c.post("https://oauth2.googleapis.com/revoke", data={"token": tok})
    except Exception:
        log.warning("token revoke failed", exc_info=True)


class DeleteIn(BaseModel):
    confirm: str


@router.post("/delete-account")
async def delete_account(body: DeleteIn, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    if body.confirm != "DELETE":
        raise HTTPException(400, 'Type DELETE to confirm')
    for a in (await db.scalars(select(OAuthAccount).where(OAuthAccount.user_id == user.id))).all():
        await _revoke(a)
    import shutil
    from pathlib import Path
    shutil.rmtree(Path(settings.media_dir) / user.id, ignore_errors=True)   # their videos and thumbnails
    await db.delete(user)  # cascades to tokens, credits, jobs, topics, scripts. Keep payment records elsewhere if your accountant needs them.
    await db.commit()
    r = JSONResponse({"ok": True})
    r.delete_cookie("session", path="/", domain=settings.cookie_domain or None)
    return r


class MergeIn(BaseModel):
    token: str


@router.post("/merge")
async def merge_accounts(body: MergeIn, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """Moves everything from the other account into the signed-in one. Allowed only if the other account was created through a platform
    login (no password), so nobody can absorb an email/password account they do not own."""
    d = read_purpose_token(body.token, "merge")
    if not d or d["sub"] != user.id:
        raise HTTPException(400, "This merge link has expired. Connect the account again.")
    other = await db.get(User, d.get("o"))
    if not other or other.id == user.id:
        raise HTTPException(400, "Nothing to merge.")
    if other.password_hash:
        raise HTTPException(403, "That account has its own email and password, so it cannot be merged automatically. Sign in to it directly.")
    from ..models import Job
    if await db.scalar(select(Job.id).where(Job.user_id == other.id, Job.status.in_(["queued", "running"]))):
        raise HTTPException(409, "That account has a job running. Try again in a few minutes.")
    summary = await _merge(db, user, other)
    await db.commit()
    return summary


async def _merge(db, keep: User, gone: User) -> dict:
    import shutil
    from pathlib import Path
    from sqlalchemy import delete, update
    from ..models import (AutopilotPlan, AutopilotRun, ChannelAssistant, ChannelProfile, CommentItem, EmailAutomation, EmailLog, Job, LedgerEntry, Script, Topic, UserKey, Video, VideoSuggestion)
    root = Path(settings.media_dir)
    # media first (paths contain the user id)
    for v in (await db.scalars(select(Video).where(Video.user_id == gone.id))).all():
        old = root / v.rel_dir
        new_rel = f"{keep.id}/{Path(v.rel_dir).name}"
        if old.is_dir():
            (root / keep.id).mkdir(parents=True, exist_ok=True)
            shutil.move(str(old), str(root / new_rel))
        v.rel_dir = new_rel
    # connections: the signed-in account keeps its own YouTube/Instagram; the other's are moved only where this account has none of that kind
    have = {x.provider for x in (await db.scalars(select(OAuthAccount).where(OAuthAccount.user_id == keep.id))).all()}
    for x in (await db.scalars(select(OAuthAccount).where(OAuthAccount.user_id == gone.id))).all():
        if x.provider == "instagram" and x.provider in have:
            await db.delete(x)
        else:
            x.user_id, x.selected = keep.id, x.selected and "google" not in have
    for model in (LedgerEntry, Topic, Script, Video, Job, AutopilotPlan, AutopilotRun, EmailAutomation, EmailLog, CommentItem, VideoSuggestion):
        await db.execute(update(model).where(model.user_id == gone.id).values(user_id=keep.id))
    # one-per-user tables: keep the signed-in account's own rows when both have one
    mine = set((await db.scalars(select(UserKey.provider).where(UserKey.user_id == keep.id))).all())
    for k in (await db.scalars(select(UserKey).where(UserKey.user_id == gone.id))).all():
        if k.provider in mine:
            await db.delete(k)
        else:
            k.user_id = keep.id
    managed = set((await db.scalars(select(ChannelAssistant.channel_id).where(ChannelAssistant.user_id == keep.id))).all())
    await db.execute(delete(ChannelAssistant).where(ChannelAssistant.user_id == gone.id, ChannelAssistant.channel_id.in_(managed)))
    await db.execute(update(ChannelAssistant).where(ChannelAssistant.user_id == gone.id).values(user_id=keep.id))
    analysed = set((await db.scalars(select(ChannelProfile.channel_id).where(ChannelProfile.user_id == keep.id))).all())
    await db.execute(delete(ChannelProfile).where(ChannelProfile.user_id == gone.id, ChannelProfile.channel_id.in_(analysed)))
    await db.execute(update(ChannelProfile).where(ChannelProfile.user_id == gone.id).values(user_id=keep.id))
    if not keep.email and gone.email:
        keep.email, keep.email_verified = gone.email, gone.email_verified
    await db.flush()
    await db.delete(gone)
    return {"ok": True}


class AddEmail(BaseModel):
    email: str


@router.post("/add-email", dependencies=[Depends(ip_rate_limit)])
async def add_email(body: AddEmail, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """Instagram sign-in gives us no email. Add one so reports and account recovery work."""
    if user.email:
        raise HTTPException(409, "This account already has an email")
    try:
        email = validate_email(body.email, check_deliverability=False).normalized.lower()
    except EmailNotValidError:
        raise HTTPException(400, "Enter a valid email address")
    if await db.scalar(select(User).where(func.lower(User.email) == email)):
        raise HTTPException(409, "That email belongs to another CreatorFlow account. Connect the matching platform to merge them, or use a different email.")
    user.email, user.email_verified = email, False
    await db.commit()
    await _send_verification(user)
    return {"ok": True}
