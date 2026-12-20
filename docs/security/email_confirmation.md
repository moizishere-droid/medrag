# Email confirmation setup

New MedRAG users must register with a unique username, a unique email address
and the existing 12–128 character password. After submission, MedRAG sends an
email containing a **Confirm email** button. The link opens a confirmation page
where the user explicitly confirms; this avoids ordinary email-security
link previews automatically activating accounts. Afterwards, the user signs in
with a username or confirmed email. Existing username-only accounts and their
chat histories remain intact.

## Configure a real SMTP provider

Use a sender mailbox or authorized SMTP relay from your email service. Keep the
credentials in a private local environment or the existing Modal secret
`medrag-demo`, never in Git or chat. The sender address must be authorized by
the provider. Provider-specific login credentials or app passwords may be
required; use the provider's documented settings.

| Key | Value |
| --- | --- |
| SMTP_HOST | Your provider's SMTP hostname |
| SMTP_PORT | 587 for STARTTLS or 465 for implicit TLS, as required by the provider |
| SMTP_SECURITY | starttls or ssl |
| SMTP_USERNAME | SMTP account identifier |
| SMTP_PASSWORD | SMTP password or app-specific credential |
| SMTP_FROM_EMAIL | Authorized sender address |
| EMAIL_VERIFICATION_HOURS | 24 by default |
| MEDRAG_PUBLIC_ORIGIN | The actual frontend origin (already configured on Modal) |

The deployed Modal origin is `https://moizishere-droid--medrag.modal.run`.
The verification endpoint is derived as `<origin>/api/auth/verify-email`.
For direct (non-proxied) development, use
`MEDRAG_EMAIL_VERIFY_URL=http://localhost:8000/auth/verify-email` and
set `MEDRAG_PUBLIC_ORIGIN` to the local frontend origin. Local and portable
Compose forward the SMTP settings and derive the proxied public origin.

Do not set SMTP secrets until you have a provider and permission to use its
sender. Confirm outbound SMTP connectivity and delivery on the actual host;
this change alone is not proof of successful delivery.

## Migration and safety

- PostgreSQL adds nullable email and verification timestamp columns plus a
  case-insensitive unique index and a table of hashed verification tokens.
- Historical accounts have a null email, so their existing sessions and
  username logins remain valid. No chats are deleted or reassigned.
- A new user receives no session token or cookie until verification.
- Confirmation tokens are single-use, expire after 24 hours by default and
  are replaced upon resend. Opening the link alone does not activate an account.
- Resend requires the correct username/email and password and is rate-limited.
- If SMTP delivery fails at registration, the pending account is rolled back.
- The sender uses TLS; missing configuration or delivery errors do not bypass
  verification. Unverified accounts that never complete registration remain
  pending and reserve their username/email.

## Verify before deploying

1. Configure SMTP settings privately for a local test or staging deployment.
2. Register with a mailbox you own, check that login is blocked, and verify
   the actual confirmation email arrives.
3. Click the email link and confirm in the browser; sign in with email and username.
4. Verify that duplicate names/addresses, expired tokens, and used tokens are rejected.
5. Verify an existing username-only account can still open its own chats and
   another user cannot read them.
6. Once the local/staging check passes, update the existing Modal secret,
   redeploy and repeat the smoke test with a mailbox you control.

The integration tests use a fake SMTP sender and an isolated PostgreSQL
database. They do not send real emails or touch the production database.

## Hosted smoke test — 20 December 2026

The Modal deployment was tested with a user-authorized Gmail recipient.
The user confirmed delivery of the real verification email and completed the
confirmation step. Malformed email addresses were rejected; a valid pending
registration was blocked from signing in before confirmation. After
confirmation, both username and email logins succeeded. The new account
opened an empty workspace, the three question-and-answer pairs were restored after refresh and
re-login, and sign-out returned to the public landing page. The unauthenticated
sessions endpoint denied access. Health checks reported Qdrant, Neo4j and
PostgreSQL healthy. The temporary test account and its conversation remain
in the hosted database; no existing accounts or conversations were deleted.
Legacy logins and cross-account isolation were exercised in isolated
integration tests, not independently re-tested with two hosted accounts.
