import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile
import unittest

from mail_config import apply_mail_environment, mail_environment, write_overlay


def smtp_settings():
    return {
        "EMAIL_HOST": "smtp.163.com", "EMAIL_PORT": "465",
        "EMAIL_HOST_USER": "sender@example.test", "DEFAULT_FROM_EMAIL": "sender@example.test",
        "EMAIL_HOST_PASSWORD": 'fake-test-code-${SHOULD_STAY_LITERAL}-$`"\\\n',
        "EMAIL_USE_SSL": "true", "EMAIL_USE_TLS": "false",
    }


class MailConfigurationTests(unittest.TestCase):
    def test_missing_secret_preserves_existing_server_mail_configuration(self):
        config = {"services": {"django": {"environment": {"EMAIL_HOST": "existing"}}}}
        mail = mail_environment({})
        apply_mail_environment(config, mail)
        self.assertEqual(config["services"]["django"]["environment"], {"EMAIL_HOST": "existing"})

    def test_injection_updates_api_only_and_removes_old_file_overrides(self):
        config = {"services": {
            "django": {"environment": {"EMAIL_HOST_PASSWORD_FILE": "/old", "KEEP": "unchanged"}},
            "mysql": {"environment": {}}, "runtime-worker": {"environment": {}},
        }}
        mail = mail_environment(smtp_settings())
        apply_mail_environment(config, mail)
        env = config["services"]["django"]["environment"]
        self.assertEqual(
            env["EMAIL_HOST_PASSWORD"], smtp_settings()["EMAIL_HOST_PASSWORD"].replace("$", "$$")
        )
        self.assertNotIn("EMAIL_HOST_PASSWORD_FILE", env)
        self.assertEqual(env["KEEP"], "unchanged")
        self.assertEqual(config["services"]["mysql"]["environment"], {})
        self.assertEqual(config["services"]["runtime-worker"]["environment"], {})

    def test_overlay_keeps_literal_password_and_restricts_file_access(self):
        mail = mail_environment(smtp_settings())
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "mail.json"
            write_overlay(path, mail)
            env = json.loads(path.read_text(encoding="utf-8"))["services"]["django"]["environment"]
            self.assertEqual(
                env["EMAIL_HOST_PASSWORD"], smtp_settings()["EMAIL_HOST_PASSWORD"].replace("$", "$$")
            )
            self.assertEqual(env["EMAIL_HOST_PASSWORD_FILE"], "")
            if os.name != "nt":
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)

    def test_compose_preserves_escaped_password_and_clears_previous_file_setting(self):
        if not shutil.which("docker"):
            self.skipTest("Docker CLI is needed for Compose configuration validation")
        mail = mail_environment(smtp_settings())
        with tempfile.TemporaryDirectory() as directory:
            base, overlay = Path(directory) / "base.json", Path(directory) / "mail.json"
            base.write_text(json.dumps({"services": {"django": {
                "image": "test-image", "environment": {"EMAIL_HOST_PASSWORD_FILE": "/old"}
            }}}))
            write_overlay(overlay, mail)
            completed = subprocess.run(
                ["docker", "compose", "-f", str(base), "-f", str(overlay),
                 "config", "--format", "json"], capture_output=True, text=True, check=True,
            )
            env = json.loads(completed.stdout)["services"]["django"]["environment"]
            # `compose config` escapes dollars again so its output can be reused as a manifest.
            self.assertEqual(
                env["EMAIL_HOST_PASSWORD"], smtp_settings()["EMAIL_HOST_PASSWORD"].replace("$", "$$")
            )
            self.assertEqual(env["EMAIL_HOST_PASSWORD_FILE"], "")
            self.assertNotIn("SHOULD_STAY_LITERAL", completed.stderr)

    def test_missing_secret_creates_empty_overlay(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "mail.json"
            write_overlay(path, {})
            self.assertEqual(json.loads(path.read_text()), {"services": {}})

    def test_incomplete_or_insecure_configuration_is_rejected_without_secret_in_error(self):
        cases = [
            {"EMAIL_HOST": ""}, {"EMAIL_USE_TLS": "true"},
            {"EMAIL_USE_SSL": "false"}, {"EMAIL_PORT": "0"}, {"EMAIL_PORT": "wrong"},
        ]
        for changes in cases:
            with self.subTest(changes=changes):
                with self.assertRaises(ValueError) as caught:
                    mail_environment({**smtp_settings(), **changes})
                self.assertNotIn(smtp_settings()["EMAIL_HOST_PASSWORD"], str(caught.exception))


if __name__ == "__main__":
    unittest.main()
