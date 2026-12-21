"""Shared authentication rules can be tested without framework dependencies."""

import unittest

from medrag.api.auth_rules import normalize_name, validate_signup_password


class AuthRulesTests(unittest.TestCase):
    def test_accepts_short_and_international_names(self):
        for name, expected in (("A", "a"), ("Li", "li"), ("  Abdul Moiz  ", "abdul moiz"),
                               ("ÉLodie", "élodie"), ("李", "李"), ("A-B's", "a-b's")):
            with self.subTest(name=name):
                self.assertEqual(normalize_name(name), expected)

    def test_rejects_blank_reserved_or_unsafe_names(self):
        for name in ("", "   ", "name@example.com", "bad\x00name", "a" * 65):
            with self.subTest(name=name), self.assertRaises(ValueError):
                normalize_name(name)

    def test_password_accepts_boundary_and_preserves_original_value(self):
        password = "Research12!a"
        self.assertEqual(len(password), 12)
        self.assertEqual(validate_signup_password(password), password)
        self.assertEqual(validate_signup_password(password + " "), password + " ")

    def test_rejects_each_missing_password_requirement(self):
        for password in ("short12!A", "Longpassword1!", "longpassword12!", "Longpassword12",
                         "Longpassword12 ", "Research12!a" + "a" * 117):
            with self.subTest(password=password), self.assertRaises(ValueError):
                validate_signup_password(password)


if __name__ == "__main__":
    unittest.main()
