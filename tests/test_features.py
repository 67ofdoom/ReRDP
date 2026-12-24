"""Tests for log aliases, contact form validation, Sober FPS check and Revo discovery."""
import json
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from rerdp import diagnose, log_alias, report, settings, webhook  # noqa: E402
from rerdp import cordial_compat  # noqa: E402


class LogAlias(unittest.TestCase):
    def test_candidates_are_stable_and_machine_specific(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = Path(tmp) / "machine-a"
            b = Path(tmp) / "machine-b"
            a.write_text("aaaa-1111\n")
            b.write_text("bbbb-2222\n")
            with patch.object(log_alias, "MACHINE_ID_PATHS", (str(a),)), \
                    patch.object(log_alias, "UUID_PATH", str(Path(tmp) / "missing")):
                first = log_alias.candidates(5)
                self.assertEqual(first, log_alias.candidates(5))
                self.assertTrue(all(log_alias.valid(name) for name in first))
            with patch.object(log_alias, "MACHINE_ID_PATHS", (str(b),)), \
                    patch.object(log_alias, "UUID_PATH", str(Path(tmp) / "missing")):
                self.assertNotEqual(first, log_alias.candidates(5))

    def test_remembers_alias_and_labels_sessions(self):
        with tempfile.TemporaryDirectory() as home, \
                patch.object(settings, "PATH", home + "/settings.json"):
            name = log_alias.candidates(1)[0]
            self.assertTrue(log_alias.remember(name))
            self.assertEqual(log_alias.current(), name)
            self.assertEqual(log_alias.session_label("rerdp2"), "Session 2")
            self.assertEqual(log_alias.session_label("other"), "Session")
            with open(settings.PATH, encoding="utf-8") as stream:
                self.assertEqual(json.load(stream)["log_alias"], name)


class ContactAndLogs(unittest.TestCase):
    def test_send_carries_alias_session_and_scrubs_error_detail(self):
        with patch.object(report, "ENDPOINT", "https://worker.test/report"), \
                patch.object(webhook, "logs_attachment", return_value=("x.tar.gz", b"d")), \
                patch.object(report, "install_id", return_value="abcd1234efgh"), \
                patch.object(log_alias, "current", return_value="FurnaceCowSeptember"), \
                patch.object(log_alias, "fingerprint", return_value="a" * 32), \
                patch.object(log_alias, "candidates", return_value=["FurnaceCowSeptember"]), \
                patch.object(report, "_form", return_value=webhook.Delivery("ok")) as form:
            report.send("rerdp1", kind="error", detail="contact test@example.com")
        self.assertEqual(form.call_args.kwargs["alias"], "FurnaceCowSeptember")
        self.assertEqual(form.call_args.kwargs["session"], "Session 1")
        self.assertEqual(form.call_args.kwargs["fingerprint"], "a" * 32)
        self.assertIn("[email]", form.call_args.kwargs["detail"])

    def test_contact_validation_and_anonymous(self):
        with patch.object(report, "ENDPOINT", "https://worker.test/report"), \
                patch.object(report, "install_id", return_value="abcd1234efgh"), \
                patch.object(log_alias, "current", return_value="FurnaceCowSeptember"), \
                patch.object(log_alias, "fingerprint", return_value="a" * 32), \
                patch.object(log_alias, "candidates", return_value=["FurnaceCowSeptember"]), \
                patch.object(report, "_form", return_value=webhook.Delivery("ok")) as form:
            with self.assertRaises(ValueError):
                report.send_contact("bug", "Subject", "Details", discord="", anonymous=False)
            with self.assertRaises(ValueError):
                report.send_contact("bug", "Subject", "Details", discord="user", anonymous=False,
                                    files=[("virus.exe", b"x")])
            with self.assertRaises(ValueError):
                report.send_contact("wrong", "Subject", "Details", discord="user", anonymous=False)
            result = report.send_contact("bug", "Subject", "Details", discord="secret",
                                         anonymous=True, include_alias=False,
                                         files=[("proof.png", b"123")])
            self.assertEqual(result.status, "ok")
            kwargs = form.call_args.kwargs
            self.assertEqual(kwargs["kind"], "contact")
            self.assertEqual(kwargs["extra_fields"]["discord"], "")
            self.assertEqual(kwargs["alias"], "")
            self.assertEqual(kwargs["fingerprint"], "")
            self.assertEqual([name for name, _blob in kwargs["files"]], ["proof.png"])
            self.assertEqual(kwargs["files"][0][1], b"123")

    def test_unsafe_attachment_names_rejected(self):
        for name in ("run.exe", "script.sh", "page.html", "a.svg", ""):
            with self.subTest(name=name), self.assertRaises(ValueError):
                report.contact_attachment(name or "", b"x")
        self.assertEqual(report.contact_attachment("proof.txt", b"hello")[0], "proof.txt")


class Checks(unittest.TestCase):
    def test_software_sober_gets_low_fps_warning(self):
        issues = diagnose.analyze({
            "client": "sober", "sober_installed": True, "graphics": "software",
            "logs": diagnose.log_flags("MESA-EGL: warning: egl: failed to create dri2 screen"),
            "running": True,
        })
        self.assertTrue(any("FPS" in issue["title"] for issue in issues))
        issue = next(i for i in issues if "FPS" in i["title"])
        self.assertEqual(issue["severity"], "warning")
        self.assertIn("Games use", issue["fix"])

    def test_future_revo_flatpak_id_is_discovered(self):
        responses = [
            types.SimpleNamespace(returncode=1, stdout=""),
            types.SimpleNamespace(returncode=0,
                                  stdout="org.example.RevolutionMacroNext\norg.example.Other\n"),
        ]
        with patch.object(cordial_compat.subprocess, "run", side_effect=responses):
            ids = cordial_compat.installed_revo_ids()
        self.assertEqual(ids, ["org.example.RevolutionMacroNext"])
        self.assertTrue(cordial_compat.matches_revo("org.example.RevolutionMacroNext"))
        self.assertFalse(cordial_compat.matches_revo("org.example.Other"))

    def test_fps_writer_rejects_out_of_range(self):
        from rerdp import cordial_profiles
        self.assertTrue(cordial_profiles.valid_fps("137"))
        self.assertFalse(cordial_profiles.valid_fps("0"))
        self.assertFalse(cordial_profiles.valid_fps("1001"))


if __name__ == "__main__":
    unittest.main()
