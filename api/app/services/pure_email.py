"""Email assistant rules (pure): never answer automated mail, never loop, build properly threaded replies."""
import re
from email.message import EmailMessage
from email.utils import formataddr, getaddresses, parseaddr

NOREPLY = re.compile(r"(^|[._+-])(no[-_.]?reply|do[-_.]?not[-_.]?reply|donotreply|mailer-daemon|postmaster|bounce|notifications?|alerts?)([._+@-]|$)", re.I)


def skip_reason(headers: dict, from_addr: str, own_addr: str) -> str | None:
    """headers: lower-cased header name -> value. Returns why we must NOT auto-reply, or None."""
    h = {k.lower(): (v or "") for k, v in headers.items()}
    sender = parseaddr(from_addr)[1].lower()
    if not sender:
        return "no sender address"
    if sender == parseaddr(own_addr)[1].lower():
        return "sent by the mailbox owner"
    if h.get("auto-submitted", "no").strip().lower() not in ("", "no"):
        return "automatic message"
    if h.get("precedence", "").strip().lower() in ("bulk", "list", "junk", "auto_reply"):
        return "bulk or list mail"
    if "list-id" in h or "list-unsubscribe" in h:
        return "mailing list or newsletter"
    if "x-auto-response-suppress" in h or "x-autoreply" in h or "x-autorespond" in h:
        return "automatic message"
    if "multipart/report" in h.get("content-type", "").lower():
        return "delivery or read report"
    if NOREPLY.search(sender.split("@")[0] + "@"):
        return "no-reply sender"
    return None


def reply_subject(subject: str) -> str:
    s = (subject or "").strip() or "(no subject)"
    return s if re.match(r"(?i)^re:", s) else f"Re: {s}"


def quote_excerpt(text: str, n: int = 600) -> str:
    return "\n".join("> " + l for l in (text or "").strip()[:n].splitlines())


def build_reply(orig_headers: dict, from_addr: str, own_addr: str, from_name: str, body: str, signature: str) -> EmailMessage:
    h = {k.lower(): v for k, v in orig_headers.items()}
    msg = EmailMessage()
    msg["From"] = formataddr((from_name, parseaddr(own_addr)[1])) if from_name else parseaddr(own_addr)[1]
    msg["To"] = parseaddr(h.get("reply-to") or from_addr)[1]
    msg["Subject"] = reply_subject(h.get("subject", ""))
    mid = h.get("message-id", "").strip()
    if mid:
        msg["In-Reply-To"] = mid
        msg["References"] = (h.get("references", "") + " " + mid).strip()
    msg["Auto-Submitted"] = "auto-replied"          # RFC 3834: other robots must not answer this
    msg["X-Auto-Response-Suppress"] = "All"
    msg.set_content(body.strip() + (f"\n\n{signature.strip()}" if signature.strip() else ""))
    return msg


def build_draft_notice(owner_addr: str, own_addr: str, orig_from: str, orig_subject: str, orig_text: str, draft: str) -> EmailMessage:
    msg = EmailMessage()
    msg["From"], msg["To"] = parseaddr(own_addr)[1], parseaddr(owner_addr)[1]
    msg["Subject"] = f"[Draft reply for your approval] {reply_subject(orig_subject)}"
    msg["Auto-Submitted"] = "auto-generated"
    msg.set_content(f"Your assistant drafted this reply to {orig_from}. Nothing was sent.\n\n----- DRAFT -----\n{draft.strip()}\n\n"
                    f"----- THEIR MESSAGE (excerpt) -----\n{quote_excerpt(orig_text)}\n")
    return msg


def plain_text(msg, limit: int = 4000) -> str:
    """Prefer text/plain; fall back to stripped HTML."""
    part = msg.get_body(preferencelist=("plain", "html")) if hasattr(msg, "get_body") else None
    if part is None:
        return ""
    try:
        t = part.get_content()
    except Exception:
        return ""
    if part.get_content_type() == "text/html":
        t = re.sub(r"(?s)<(script|style).*?</\1>", " ", t)
        t = re.sub(r"(?i)<\s*(br|/p|/div|/li|/tr|/h[1-6])[^>]*>", "\n", t)     # keep paragraph breaks so quoted history can be cut
        t = re.sub(r"<[^>]+>", " ", t)
    t = "\n".join(l.strip() for l in re.sub(r"[ \t]+", " ", t).splitlines())
    t = re.split(r"\n(?:On .{5,80} wrote:|-{2,}\s*Original Message|From: .+\nSent: )", t)[0]   # drop quoted history
    return re.sub(r"\n{3,}", "\n\n", t).strip()[:limit]


def recipients_all(headers: dict) -> list[str]:
    h = {k.lower(): v for k, v in headers.items()}
    return [a.lower() for _, a in getaddresses([h.get("to", ""), h.get("cc", "")]) if a]
