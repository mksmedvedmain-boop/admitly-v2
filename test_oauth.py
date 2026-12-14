"""Run in a separate process with python test_oauth.py. No external requests."""

import os
import secrets
import unittest
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient


class LoginTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        env = {
            "DATABASE_URL": "sqlite:///" + temp.name + "/test.db",
            "OAUTH_ORIGIN": "https://testserver",
        }
        for name in ("GOOGLE", "YANDEX"):
            env[name + "_CLIENT_ID"] = name.lower()
            env[name + "_CLIENT_SECRET"] = secrets.token_hex()
        config = patch.dict(os.environ, env)
        config.start()
        cls.addClassCleanup(config.stop)
        import main

        cls.addClassCleanup(main.engine.dispose)
        cls.client = TestClient(main.app, base_url=env["OAUTH_ORIGIN"])
        cls.addClassCleanup(cls.client.close)

    def start(self, provider):
        response = self.client.post(f"/auth/social/{provider}/start")
        self.assertEqual(response.status_code, 200)
        params = parse_qs(urlsplit(response.json()["url"]).query)
        self.assertEqual(params["code_challenge_method"], ["S256"])
        self.assertEqual(
            params["redirect_uri"], [f"https://testserver/auth/callback/{provider}"]
        )
        return {
            "provider": provider,
            "code": secrets.token_urlsafe(),
            "state": params["state"][0],
        }

    def login(self, provider, subject, guest=None):
        body = self.start(provider)
        headers = {"X-Guest-Token": guest} if guest else {}
        profile = {
            "sub" if provider == "google" else "id": subject,
            "email": "same@example.org",
            "default_email": "same@example.org",
        }
        with patch(
            "social_auth._json",
            side_effect=[{"access_token": secrets.token_hex()}, profile],
        ):
            result = self.client.post("/auth/social", json=body, headers=headers)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(self.client.post("/auth/social", json=body).status_code, 400)
        user = result.json()
        self.assertTrue(user["isRegistered"])
        url = "/users/" + str(user["id"])
        bearer = {"Authorization": "Bearer " + user["sessionToken"]}
        self.assertEqual(self.client.get(url, headers=bearer).status_code, 200)
        self.assertEqual(self.client.get(url, headers=headers).status_code, 401)
        self.client.post("/auth/logout", headers=bearer)
        self.assertEqual(self.client.get(url, headers=bearer).status_code, 401)
        return user["id"]

    def test_guest_and_same_email(self):
        guest = self.client.post("/users", json={}).json()
        first = self.login("google", "123", guest["guestId"])
        self.assertEqual(first, guest["id"])
        second = self.login("yandex", "123", guest["guestId"])
        self.assertNotEqual(first, second)
        self.assertEqual(self.login("google", "123"), first)
        self.assertEqual(self.login("yandex", "123"), second)
        self.assertNotEqual(self.login("google", "456", guest["guestId"]), first)

    def test_failure_and_cancel(self):
        for provider in ("google", "yandex"):
            body = self.start(provider)
            url = (
                f"/auth/callback/{provider}?error=access_denied&state=" + body["state"]
            )
            response = self.client.get(url, follow_redirects=False)
            self.assertIn("error=access_denied", response.headers["location"])
            self.assertEqual(response.status_code, 303)
            with patch("social_auth._json") as call:
                invalid = dict(body, state="0" * 64)
                self.assertEqual(
                    self.client.post("/auth/social", json=invalid).status_code, 400
                )
                with patch("social_auth.time.time", return_value=0):
                    self.assertEqual(
                        self.client.post("/auth/social", json=body).status_code, 400
                    )
                call.assert_not_called()
                call.side_effect = TimeoutError()
                self.assertEqual(
                    self.client.post("/auth/social", json=body).status_code, 401
                )
                call.side_effect = [{"access_token": secrets.token_hex()}, {}]
                self.assertEqual(
                    self.client.post("/auth/social", json=body).status_code, 401
                )

    def test_disabled_methods(self):
        for path in ("/auth/register", "/auth/login", "/users/1/register"):
            self.assertIn(self.client.post(path, json={}).status_code, (404, 405))
        self.assertEqual(
            self.client.post("/auth/social/telegram/start").status_code, 404
        )
        with patch.dict(os.environ, GOOGLE_CLIENT_SECRET=""):
            self.assertEqual(
                self.client.post("/auth/social/google/start").status_code, 503
            )


if __name__ == "__main__":
    unittest.main()
