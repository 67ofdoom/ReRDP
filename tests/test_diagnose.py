"""Known-problem analysis used by the GUI check."""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from rerdp import diagnose  # noqa: E402


BASE = {"client": "cordial", "running": True, "profile": "main",
        "cordial_installed": True, "revo_installed": True, "sober_installed": True,
        "build": True, "sober_apk": False, "logs": {}}


class Analyze(unittest.TestCase):
    def titles(self, **changes):
        facts = dict(BASE, **changes)
        return [i["title"] for i in diagnose.analyze(facts)]

    def test_a_healthy_session_reports_nothing(self):
        self.assertEqual(self.titles(), [])

    def test_missing_cordial_and_build_are_errors(self):
        self.assertIn("Cordial is not installed", self.titles(cordial_installed=False))
        self.assertIn("No Roblox build for Cordial",
                      self.titles(build=False, sober_apk=False))
        self.assertNotIn("No Roblox build for Cordial",
                         self.titles(build=False, sober_apk=True))
        self.assertIn("No Roblox build in this session",
                      self.titles(build=False, owner_build=True))

    def test_amd_crash_without_dri3_suggests_software_rendering(self):
        logs = diagnose.log_flags("SIGSEGV ... No DRI3 support detected")
        self.assertIn("Cordial crashed while starting (AMD + no DRI3)",
                      self.titles(logs=logs))

    def test_log_markers_map_to_fixes(self):
        self.assertTrue(diagnose.log_flags("there is no Roblox build to run")["no_build"])
        self.assertTrue(diagnose.log_flags("profiles may not contain links or special files")["links"])
        self.assertTrue(diagnose.log_flags("refusing to replace it")["refusing"])

    def test_revo_activity_skips_telemetry_and_portmaster(self):
        text = "\n".join([
            "[12:00:00] INFO: Starting Macro",
            '[12:00:01] INFO: {"event":"auto_resume"}',
            "[12:00:02] ERROR: portmaster websocket refused",
            "[12:00:03] WARNING: Joins keep failing",
            "[12:00:04] DEBUG: Executing routine open-roblox",
            "[12:00:05] INFO: Opening Roblox",
        ])
        lines = diagnose.recent_revo(text)
        messages = [line["message"] for line in lines]
        self.assertEqual(messages, ["INFO: Starting Macro", "WARNING: Joins keep failing",
                                    "INFO: Opening Roblox"])

    def test_activity_is_the_last_non_debug_line(self):
        text = "\n".join([
            "[12:00:00] DEBUG: Walk: speed 51, remaining: 6.25",
            "[12:00:01] INFO: Gathering Pine Tree: 01:04/10:00",
            "[12:00:02] DEBUG: Key Press: 4",
        ])
        self.assertEqual(diagnose.activity(text), "12:00:01  INFO: Gathering Pine Tree: 01:04/10:00")
        self.assertEqual(diagnose.activity("[12:00:00] DEBUG: Walk: speed 1"), "")

    def test_current_reads_the_session_log_and_handles_missing(self):
        with tempfile.TemporaryDirectory() as root:
            log = Path(root) / "user" / "revo.log"
            log.parent.mkdir()
            log.write_text("[12:00:01] INFO: Joining server\n")
            old = diagnose.LOG_DIR
            diagnose.LOG_DIR = root
            try:
                self.assertEqual(diagnose.current("user"), "12:00:01  INFO: Joining server")
                self.assertEqual(diagnose.current("other"), "")
            finally:
                diagnose.LOG_DIR = old

    def test_sober_mode_does_not_report_cordial_problems(self):
        titles = self.titles(client="sober", cordial_installed=False, build=False)
        self.assertNotIn("Cordial is not installed", titles)
        self.assertNotIn("No Roblox build for Cordial", titles)


if __name__ == "__main__":
    unittest.main()
