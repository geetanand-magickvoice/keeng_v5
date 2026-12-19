"""Transactional email — plain text + simple HTML, spam-safe headers."""

from __future__ import annotations

import asyncio
import logging
import re
import smtplib
from email.message import EmailMessage
from email.utils import formataddr, make_msgid, parseaddr
from html import escape

from app.core.config import get_settings

log = logging.getLogger("app.email")

# Last messages sent with the console backend; handy in tests and local dev.
outbox: list[EmailMessage] = []


def plain_body(msg: EmailMessage) -> str:
    """Prefer the text/plain part (works for multipart HTML mail)."""
    part = msg.get_body(preferencelist=("plain",))
    if part is not None:
        return part.get_content()
    return msg.get_content()


def _from_parts() -> tuple[str, str]:
    """Display name + email from SMTP_FROM (falls back to smtp_user)."""
    s = get_settings()
    name, addr = parseaddr(s.smtp_from)
    if not addr and s.smtp_user:
        addr = s.smtp_user
    if not name:
        name = "Keeng"
    return name, addr


def _domain() -> str:
    _, addr = _from_parts()
    if "@" in addr:
        return addr.split("@", 1)[1]
    return "keeng.app"


def _wrap_html(*, preheader: str, title: str, body_html: str) -> str:
    """Minimal black/white layout — table-based for client support, no scripts."""
    brand = escape("Keeng")
    pre = escape(preheader)
    heading = escape(title)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8"/>
  <meta name="viewport" content="width=device-width, initial-scale=1"/>
  <meta name="color-scheme" content="light"/>
  <meta name="supported-color-schemes" content="light"/>
  <title>{heading}</title>
</head>
<body style="margin:0;padding:0;background:#F5F5F4;color:#0A0A0A;font-family:'Plus Jakarta Sans',Arial,Helvetica,sans-serif;-webkit-font-smoothing:antialiased;">
  <div style="display:none;max-height:0;overflow:hidden;opacity:0;color:transparent;">
    {pre}
  </div>
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="background:#F5F5F4;padding:32px 16px;">
    <tr>
      <td align="center">
        <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="max-width:480px;background:#FFFFFF;border-radius:16px;border:1px solid #EBEBEA;overflow:hidden;">
          <tr>
            <td style="padding:28px 28px 8px;border-bottom:1px solid #EBEBEA;">
              <p style="margin:0;font-size:15px;font-weight:800;letter-spacing:-0.02em;color:#0A0A0A;">{brand}</p>
            </td>
          </tr>
          <tr>
            <td style="padding:28px;">
              <h1 style="margin:0 0 16px;font-size:24px;line-height:30px;font-weight:700;letter-spacing:-0.015em;color:#0A0A0A;">{heading}</h1>
              {body_html}
            </td>
          </tr>
          <tr>
            <td style="padding:0 28px 28px;">
              <p style="margin:0;font-size:12px;line-height:16px;font-weight:500;color:#8A8A87;">
                You are receiving this because of activity on your Keeng account.
                If this was not you, you can ignore this message.
              </p>
            </td>
          </tr>
        </table>
        <p style="margin:16px 0 0;font-size:12px;line-height:16px;color:#8A8A87;">
          Keeng · Salon management
        </p>
      </td>
    </tr>
  </table>
</body>
</html>"""


def _button(url: str, label: str) -> str:
    safe_url = escape(url, quote=True)
    safe_label = escape(label)
    return (
        f'<a href="{safe_url}" '
        'style="display:inline-block;background:#0A0A0A;color:#FFFFFF;text-decoration:none;'
        "font-size:13px;line-height:16px;font-weight:600;padding:14px 22px;border-radius:10px;\">"
        f"{safe_label}</a>"
    )


def _paragraph(text: str) -> str:
    return (
        f'<p style="margin:0 0 14px;font-size:15px;line-height:22px;font-weight:400;color:#5C5C5A;">'
        f"{escape(text)}</p>"
    )


def _code_block(code: str) -> str:
    digits = escape(code)
    return (
        '<div style="margin:20px 0;padding:18px 16px;text-align:center;background:#F5F5F4;'
        'border:1px solid #EBEBEA;border-radius:12px;">'
        f'<p style="margin:0;font-size:32px;line-height:38px;font-weight:700;letter-spacing:0.28em;'
        f'color:#0A0A0A;font-family:Consolas,Menlo,Monaco,monospace;">{digits}</p>'
        "</div>"
    )


def _html_from_plain(subject: str, body: str) -> str:
    parts: list[str] = []
    for chunk in re.split(r"\n\s*\n", body.strip()):
        lines = "<br/>".join(escape(line) for line in chunk.splitlines())
        parts.append(
            '<p style="margin:0 0 14px;font-size:15px;line-height:22px;font-weight:400;color:#5C5C5A;">'
            f"{lines}</p>"
        )
    return _wrap_html(
        preheader=subject,
        title=subject,
        body_html="".join(parts) or _paragraph(body),
    )


def _send_smtp(msg: EmailMessage) -> None:
    s = get_settings()
    with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=15) as smtp:
        if s.smtp_starttls:
            smtp.starttls()
        if s.smtp_user and s.smtp_password:
            smtp.login(s.smtp_user, s.smtp_password)
        smtp.send_message(msg)


def _build_message(*, to: str, subject: str, text: str, html: str) -> EmailMessage:
    s = get_settings()
    display, addr = _from_parts()
    msg = EmailMessage()
    msg["From"] = formataddr((display, addr))
    msg["To"] = to
    msg["Subject"] = subject
    msg["Reply-To"] = formataddr((display, addr))
    msg["Message-ID"] = make_msgid(domain=_domain())
    msg["X-Auto-Response-Suppress"] = "OOF, AutoReply"
    msg["Auto-Submitted"] = "auto-generated"
    # ZeptoMail's SMTP username is "emailapikey", not an address. Only set
    # Sender when the login is itself a mailbox.
    if s.smtp_user and "@" in s.smtp_user:
        msg["Sender"] = s.smtp_user

    msg.set_content(text.strip() + "\n", charset="utf-8")
    msg.add_alternative(html, subtype="html", charset="utf-8")
    return msg


async def send_email(to: str, subject: str, body: str, *, html: str | None = None) -> bool:
    """Send multipart email (plain + HTML). Failures are logged; returns False on error."""
    s = get_settings()
    html_body = html if html is not None else _html_from_plain(subject, body)
    msg = _build_message(to=to, subject=subject, text=body, html=html_body)
    try:
        if s.email_backend == "smtp":
            await asyncio.to_thread(_send_smtp, msg)
            log.info("email sent to=%s subject=%s", to, subject)
        else:
            outbox.append(msg)
            del outbox[:-50]
            log.info("email (console backend) to=%s subject=%s\n%s", to, subject, body)
        return True
    except Exception:
        log.exception("Failed to send email to %s", to)
        return False


async def send_password_reset(to: str, name: str, token: str) -> None:
    s = get_settings()
    link = f"{public_frontend_url()}/reset-password?token={token}"
    minutes = s.password_reset_ttl_minutes
    first = (name or "").strip().split(" ", 1)[0] or "there"
    subject = "Reset your Keeng password"
    text = (
        f"Hi {first},\n\n"
        f"Use this link to set a new password. It expires in {minutes} minutes.\n\n"
        f"{link}\n\n"
        "If you did not ask for this, you can ignore this email.\n"
    )
    html = _wrap_html(
        preheader=f"Password reset link — expires in {minutes} minutes",
        title="Reset your password",
        body_html=(
            _paragraph(f"Hi {first},")
            + _paragraph(
                f"We received a request to reset your Keeng password. This link expires in {minutes} minutes."
            )
            + f'<p style="margin:8px 0 20px;">{_button(link, "Set new password")}</p>'
            + _paragraph(f"Or paste this link into your browser: {link}")
        ),
    )
    await send_email(to, subject, text, html=html)


async def send_login_code(to: str, name: str, code: str) -> None:
    first = (name or "").strip().split(" ", 1)[0] or "there"
    subject = "Your Keeng sign-in code"
    text = (
        f"Hi {first},\n\n"
        f"Your Keeng sign-in code is {code}. It expires in 10 minutes.\n\n"
        "If you did not try to sign in, you can ignore this email.\n"
    )
    html = _wrap_html(
        preheader=f"Your sign-in code is {code}",
        title="Sign-in code",
        body_html=(
            _paragraph(f"Hi {first},")
            + _paragraph("Use this code to finish signing in to Keeng. It expires in 10 minutes.")
            + _code_block(code)
            + _paragraph("For your security, never share this code with anyone.")
        ),
    )
    await send_email(to, subject, text, html=html)


async def send_booking(to: str, subject: str, body: str) -> None:
    await send_email(to, subject, body)


# Live React desk (not the Framer marketing site on apex keeng.app).
_APP_ORIGIN = "https://login.keeng.app"


def public_frontend_url() -> str:
    """Desk origin for invite/reset links.

    Local/dev keeps FRONTEND_URL (e.g. http://localhost:5173) so the token is
    opened against the same API/DB that issued it. Production rewrites IP,
    localhost mistakes, and the Framer apex to login.keeng.app.
    """
    s = get_settings()
    # FRONTEND_URL must be one origin. If someone pasted a CORS list, pick the desk host.
    raw = (s.frontend_url or "").strip()
    candidates = [p.strip().rstrip("/") for p in raw.split(",") if p.strip()]
    preferred = next((u for u in candidates if "login.keeng.app" in u), None)
    url = preferred or (candidates[0] if candidates else "")

    # Dev/test: never rewrite to production — that makes every invite look "expired".
    if s.environment in {"development", "test"}:
        return url or "http://localhost:5173"

    # Production: never email IP / localhost / apex Framer site invite links.
    if (
        not url
        or "103.30.72.18" in url
        or url.startswith("http://localhost")
        or url.startswith("http://127.")
        or "," in url
        or url.rstrip("/") in {"https://keeng.app", "http://keeng.app", "https://www.keeng.app", "http://www.keeng.app"}
    ):
        return _APP_ORIGIN
    return url


def invite_link(token: str) -> str:
    return f"{public_frontend_url()}/accept-invite?token={token}"


async def send_invite(to: str, name: str, business: str, token: str) -> bool:
    s = get_settings()
    link = invite_link(token)
    hours = max(1, int(s.invite_ttl_hours))
    validity = f"{hours // 24} days" if hours >= 48 and hours % 24 == 0 else f"{hours} hours"
    first = (name or "").strip().split(" ", 1)[0] or "there"
    biz = business or "your salon"
    subject = f"You're invited to {biz} on Keeng"
    text = (
        f"Hi {first},\n\n"
        f"{biz} has added you on Keeng. Set your password to get started:\n\n"
        f"{link}\n\n"
        f"This link expires in {validity}.\n"
    )
    html = _wrap_html(
        preheader=f"Join {biz} on Keeng — {link}",
        title="You're invited",
        body_html=(
            _paragraph(f"Hi {first},")
            + _paragraph(f"{biz} added you on Keeng. Set a password to open your workspace.")
            + f'<p style="margin:8px 0 20px;">{_button(link, "Accept invite")}</p>'
            + _paragraph(f"Or paste this link into your browser: {link}")
            + _paragraph(f"This link expires in {validity}.")
        ),
    )
    return await send_email(to, subject, text, html=html)
