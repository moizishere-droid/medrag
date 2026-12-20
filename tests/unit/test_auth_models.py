"""Validate registration and sign-in request models without external services."""
import unittest

from pydantic import ValidationError

from medrag.api.models import Credentials, RegistrationCredentials, VerificationRequest


PASSWORD = "long-test-password"


class AuthModelTests(unittest.TestCase):
    def test_signup_normalizes_username_and_email(self):
        request = RegistrationCredentials(username="Researcher", email="User+tag@Example.COM", password=PASSWORD)
        self.assertEqual(request.username, "researcher")
        self.assertEqual(request.email, "user+tag@example.com")

    def test_signup_rejects_missing_invalid_email_and_invalid_username(self):
        for fields in (
            {"username": "researcher"},
            {"username": "researcher", "email": "not-an-email"},
            {"username": "researcher@example.com", "email": "user@example.com"},
            {"username": "bad user", "email": "user@example.com"},
        ):
            with self.subTest(fields=fields), self.assertRaises(ValidationError):
                RegistrationCredentials(password=PASSWORD, **fields)

    def test_legacy_username_and_verified_email_login_formats(self):
        self.assertEqual(Credentials(username="Researcher", password=PASSWORD).username, "researcher")
        self.assertEqual(Credentials(username="User@Example.COM", password=PASSWORD).username, "user@example.com")
        with self.assertRaises(ValidationError):
            Credentials(username="bad@email", password=PASSWORD)

    def test_password_limits_are_preserved(self):
        for password in ("short", "a" * 129):
            with self.subTest(password_length=len(password)), self.assertRaises(ValidationError):
                RegistrationCredentials(username="researcher", email="user@example.com", password=password)

    def test_verification_token_validation(self):
        self.assertEqual(VerificationRequest(token="a" * 43).token, "a" * 43)
        for token in ("tiny", "a" * 42, "a" * 44, "a" * 42 + "!"):
            with self.subTest(token=token), self.assertRaises(ValidationError):
                VerificationRequest(token=token)


if __name__ == "__main__":
    unittest.main()
