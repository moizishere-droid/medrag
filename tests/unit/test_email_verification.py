"""Email transport and confirmation URLs, without network access."""
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from medrag.api.email_address import normalize_email
from medrag.api.email_verification import configured, confirmation_page, send_confirmation


def provider(**changes):
    values = dict(
        smtp_host="smtp.example.com", smtp_port=587, smtp_security="starttls",
        smtp_username="sender@example.com", smtp_password="synthetic-secret",
        smtp_from_email="sender@example.com", public_origin="https://medrag.example.com",
        email_verify_url=None, email_verification_hours=24,
    )
    return SimpleNamespace(**{**values, **changes})


class EmailConfirmationTests(unittest.TestCase):
    def test_normalization_accepts_plus_tags_and_rejects_invalid_addresses(self):
        self.assertEqual(normalize_email(" User+Test@Example.COM "), "user+test@example.com")
        for address in ("no-email", "a@@example.com", "a..b@example.com", "a@example", "a@-example.com",
                        "a@example.com\r\nBcc:evil@example.com", "a b@example.com"):
            with self.subTest(address=address), self.assertRaises(ValueError):
                normalize_email(address)

    def test_configuration_requires_tls_url_and_smtp_credentials(self):
        self.assertTrue(configured(provider()))
        self.assertFalse(configured(provider(smtp_password=None)))
        self.assertFalse(configured(provider(public_origin="http://remote.example.com")))
        self.assertFalse(configured(provider(email_verify_url="https://example.com/verify?token=bad")))
        self.assertFalse(configured(provider(email_verify_url="https://other.example.com/verify")))
        self.assertTrue(configured(provider(public_origin="http://localhost:8501", email_verify_url="http://localhost:8000/auth/verify-email")))

    def test_smtp_uses_starttls_and_sends_confirmation_button(self):
        token = "a" * 43
        with patch("medrag.api.email_verification.smtplib.SMTP") as smtp:
            client = MagicMock()
            smtp.return_value.__enter__.return_value = client
            send_confirmation(provider(), "new@example.com", token)
            client.starttls.assert_called_once()
            client.login.assert_called_once_with("sender@example.com", "synthetic-secret")
            message = client.send_message.call_args.args[0]
            self.assertEqual(message["To"], "new@example.com")
            self.assertIn("Confirm email", message.get_body(("html",)).get_content())
            self.assertIn("https://medrag.example.com/api/auth/verify-email#token=" + token,
                          message.get_body(("plain",)).get_content())

    def test_ssl_mode_never_uses_plain_smtp(self):
        with patch("medrag.api.email_verification.smtplib.SMTP_SSL") as smtp_ssl, \
             patch("medrag.api.email_verification.smtplib.SMTP") as smtp:
            send_confirmation(provider(smtp_port=465, smtp_security="ssl"), "new@example.com", "b" * 43)
            smtp_ssl.assert_called_once()
            smtp.assert_not_called()

    def test_confirmation_page_requires_explicit_click_and_posts_token(self):
        page = confirmation_page(provider())
        self.assertIn('button.addEventListener("click"', page)
        self.assertIn('method: "POST"', page)
        self.assertIn("location.hash", page)
        self.assertIn("https://medrag.example.com/?page=login", page)
        self.assertIn("https://medrag.example.com/?page=workspace", page)
        self.assertIn("location.replace(button.dataset.workspaceUrl)", page)


if __name__ == "__main__":
    unittest.main()
