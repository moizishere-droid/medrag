"""Deliver ownership-confirmation email over authenticated TLS SMTP."""
from email.message import EmailMessage
from html import escape
import smtplib
import ssl
from urllib.parse import urlsplit

from medrag.api.email_address import normalize_email


def _valid_web_url(url, *, origin=False):
    parsed = urlsplit(url)
    local = parsed.hostname in {"localhost", "127.0.0.1", "::1"}
    if (not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment
            or not (parsed.scheme == "https" or (parsed.scheme == "http" and local))
            or (origin and parsed.path not in {"", "/"})):
        raise ValueError("Invalid public confirmation address.")
    return url.rstrip("/")


def confirmation_url(settings):
    origin = _valid_web_url(settings.public_origin, origin=True)
    url = _valid_web_url(settings.email_verify_url or origin + "/api/auth/verify-email")
    # Auto-login uses a host-only cookie. Different ports are valid for local
    # development, but a different scheme/hostname cannot restore that cookie.
    public, verify = urlsplit(origin), urlsplit(url)
    if (public.scheme, public.hostname) != (verify.scheme, verify.hostname):
        raise ValueError("Confirmation must use the same host and scheme as MedRAG.")
    return url


def configured(settings):
    try:
        confirmation_url(settings)
        normalize_email(settings.smtp_from_email or "")
        return bool(settings.smtp_host and settings.smtp_username and settings.smtp_password)
    except ValueError:
        return False


def send_confirmation(settings, recipient, token):
    """No token, recipient or credentials should be logged by the caller."""
    if not configured(settings):
        raise RuntimeError("Email delivery is not configured.")
    # The fragment is never sent on HTTP GET, keeping the secret out of access
    # logs and preventing automated link-preview scanners from using the token.
    link = confirmation_url(settings) + "#token=" + token
    ttl = settings.email_verification_hours
    message = EmailMessage()
    message["Subject"] = "Confirm your MedRAG email"
    message["From"] = settings.smtp_from_email
    message["To"] = recipient
    message.set_content(
        f"Confirm your MedRAG email by opening this link and selecting Confirm email. You will be signed in automatically:\n\n"
        f"{link}\n\nThis link expires in {ttl} hours. If you did not sign up, ignore this message."
    )
    message.add_alternative(
        f"""<!doctype html><html><body style="font-family:Arial,sans-serif;color:#19263b">
        <h2>Confirm your MedRAG email</h2>
        <p>Verify your email to activate your account and sign in automatically to your private research workspace.</p>
        <p><a href="{escape(link, quote=True)}" style="display:inline-block;background:#3457a8;color:white;
        padding:14px 22px;border-radius:8px;text-decoration:none;font-weight:bold">Confirm email</a></p>
        <p>This link expires in {ttl} hours. If you did not sign up, ignore this message.</p>
        </body></html>""",
        subtype="html",
    )
    context = ssl.create_default_context()
    if settings.smtp_security == "ssl":
        client = smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=10, context=context)
    else:
        client = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10)
    with client as smtp:
        if settings.smtp_security == "starttls":
            smtp.starttls(context=context)
        smtp.login(settings.smtp_username, settings.smtp_password)
        smtp.send_message(message)


def confirmation_page(settings):
    """An explicit confirmation click prevents automated GET/prefetch activation."""
    login_url = escape(_valid_web_url(settings.public_origin, origin=True) + "/?page=login", quote=True)
    workspace_url = escape(_valid_web_url(settings.public_origin, origin=True) + "/?page=workspace", quote=True)
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta name="referrer" content="no-referrer"><title>Confirm email · MedRAG</title>
    <style>
    body{{margin:0;min-height:100vh;display:grid;place-items:center;background:#0d1729;color:#edf2ff;font:16px system-ui,sans-serif}}
    main{{box-sizing:border-box;max-width:480px;width:calc(100% - 32px);background:#172438;border:1px solid #2b405f;border-radius:16px;padding:36px}}
    h1{{font-size:26px}} p{{line-height:1.6;color:#cbd7eb}} button{{border:0;border-radius:8px;padding:12px 20px;background:#a5b7ff;color:#142036;font-weight:700;cursor:pointer}}
    button:disabled{{opacity:.5;cursor:default}} a{{color:#b6c7ff}} .brand{{font-weight:700;letter-spacing:.12em}}
    </style></head><body><main>
    <span class="brand">+ MEDRAG</span><h1>Confirm your email</h1>
    <p id="status" role="status">Confirm your email to activate your account and sign in automatically. Only continue if you requested this email.</p>
    <button id="confirm" type="button" data-workspace-url="{workspace_url}">Confirm email</button>
    <p><a href="{login_url}">Go to login</a></p>
    </main><script>
    const token = new URLSearchParams(location.hash.slice(1)).get("token");
    history.replaceState(null, "", location.pathname);
    const button = document.getElementById("confirm");
    const status = document.getElementById("status");
    if (!token || !/^[A-Za-z0-9_-]{{43}}$/.test(token)) {{
      status.textContent = "Invalid confirmation link. Open the email link again or request a new one.";
      button.disabled = true;
    }}
    button.addEventListener("click", async () => {{
      button.disabled = true;
      status.textContent = "Confirming your email…";
      try {{
        const response = await fetch(location.pathname, {{
          method: "POST", credentials: "same-origin", headers: {{"Content-Type": "application/json"}},
          body: JSON.stringify({{token}})
        }});
        const data = await response.json();
        if (response.ok && data.status === "verified") {{
          status.textContent = "Email confirmed! Opening your MedRAG workspace.";
          location.replace(button.dataset.workspaceUrl);
        }} else {{
          status.textContent = typeof data.detail === "string" ? data.detail : "Confirmation failed. Request a new email.";
          button.disabled = false;
        }}
      }} catch (_) {{
        status.textContent = "Could not reach MedRAG. Please try again.";
        button.disabled = false;
      }}
    }});
    </script></body></html>"""
