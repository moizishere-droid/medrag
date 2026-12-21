"""Validate registration and sign-in request models without external services."""
import unittest

from pydantic import ValidationError

from medrag.api.models import Credentials, RegistrationCredentials, VerificationRequest


PASSWORD = "Long-test-password-12!"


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
            {"username": "   ", "email": "user@example.com"},
            {"username": "bad\nuser", "email": "user@example.com"},
        ):
            with self.subTest(fields=fields), self.assertRaises(ValidationError):
                RegistrationCredentials(password=PASSWORD, **fields)

    def test_legacy_username_and_verified_email_login_formats(self):
        self.assertEqual(Credentials(username="Researcher", password=PASSWORD).username, "researcher")
        self.assertEqual(Credentials(username="User@Example.COM", password=PASSWORD).username, "user@example.com")
        with self.assertRaises(ValidationError):
            Credentials(username="bad@email", password=PASSWORD)

    def test_names_can_be_short_or_contain_spaces_and_unicode(self):
        for name, normalized in (("A", "a"), ("Li", "li"), ("Abdul Moiz", "abdul moiz"), ("Élodie", "élodie"), (" 李 ", "李")):
            with self.subTest(name=name):
                self.assertEqual(RegistrationCredentials(username=name, email="user@example.com", password=PASSWORD).username, normalized)
                self.assertEqual(Credentials(username=name, password="old").username, normalized)

    def test_password_limits_are_preserved(self):
        for password in ("short", "a" * 129):
            with self.subTest(password_length=len(password)), self.assertRaises(ValidationError):
                RegistrationCredentials(username="researcher", email="user@example.com", password=password)

    def test_new_password_requires_two_digits_uppercase_and_special_character(self):
        for password in ("Longpassword1!", "longpassword12!", "Longpassword12", "Longpassword12 "):
            with self.subTest(password=password), self.assertRaises(ValidationError):
                RegistrationCredentials(username="A", email="user@example.com", password=password)
        password = "Research12!a"  # Exactly 12 characters.
        self.assertEqual(RegistrationCredentials(username="A", email="user@example.com", password=password).password, password)
        # Existing logins and resends are not subject to the new signup policy.
        self.assertEqual(Credentials(username="A", password="old-password").password, "old-password")

    def test_verification_token_validation(self):
        self.assertEqual(VerificationRequest(token="a" * 43).token, "a" * 43)
        for token in ("tiny", "a" * 42, "a" * 44, "a" * 42 + "!"):
            with self.subTest(token=token), self.assertRaises(ValidationError):
                VerificationRequest(token=token)


if __name__ == "__main__":
    unittest.main()
