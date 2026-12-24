"""Per-session game GPU selection: env mapping, persistence and start plumbing."""
import pathlib
import sys
import tempfile
import unittest
from unittest.mock import mock_open, patch

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from rerdp import client, helper, settings  # noqa: E402


def sysfs(vendor, device, driver):
    table = {
        "/sys/class/drm/renderD129/device/vendor": vendor + "\n",
        "/sys/class/drm/renderD129/device/device": device + "\n",
    }

    def fake_open(path, *a, **k):
        if path in table:
            return mock_open(read_data=table[path])(path, *a, **k)
        raise FileNotFoundError(path)

    return patch("builtins.open", fake_open), \
        patch("os.readlink", return_value=f"/sys/bus/pci/drivers/{driver}")


class GameGpu(unittest.TestCase):
    def test_auto_sets_nothing(self):
        self.assertEqual(helper.game_gpu_env("auto"), {})

    def test_nvidia_sets_only_the_vulkan_device(self):
        opened, linked = sysfs("0x10de", "0x2786", "nvidia")
        with opened, linked:
            env = helper.game_gpu_env("/dev/dri/renderD129")
        self.assertEqual(env, {"MESA_VK_DEVICE_SELECT": "10de:2786"})

    def test_a_non_nvidia_gpu_also_only_pins_vulkan(self):
        opened, linked = sysfs("0x1002", "0x164e", "amdgpu")
        with opened, linked:
            env = helper.game_gpu_env("/dev/dri/renderD129")
        self.assertEqual(env, {"MESA_VK_DEVICE_SELECT": "1002:164e"})

    def test_a_missing_node_is_ignored(self):
        with patch("builtins.open", side_effect=FileNotFoundError):
            self.assertEqual(helper.game_gpu_env("/dev/dri/renderD999"), {})

    def test_choice_is_persisted_per_session(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(settings, "PATH", str(pathlib.Path(tmp) / "settings.json")):
                self.assertEqual(client.game_gpu("rerdp1"), "auto")
                client.set_game_gpu("rerdp1", "/dev/dri/renderD129")
                self.assertEqual(client.game_gpu("rerdp1"), "/dev/dri/renderD129")
                self.assertEqual(client.game_gpu("rerdp2"), "auto")

    def test_the_server_never_follows_the_game_gpu(self):
        source = (ROOT / "src" / "rerdp" / "helper.py").read_text()
        self.assertNotIn('env["RERDP_RENDERNODE"] = game_gpu', source)

    def test_nvidia_is_offered_and_routed_to_game_gpu_not_xvnc(self):
        source = (ROOT / "src" / "rerdp" / "gui.py").read_text()
        self.assertIn("server_nodes = list(self.nodes)", source)
        self.assertIn("server_nodes = list(nodes)", source)
        with patch("os.readlink", return_value="/sys/bus/pci/drivers/nvidia"):
            self.assertEqual(helper.session_gpu_plan("/dev/dri/renderD129", "auto"),
                             ("auto", "/dev/dri/renderD129"))
        with patch("os.readlink", return_value="/sys/bus/pci/drivers/amdgpu"):
            self.assertEqual(helper.session_gpu_plan("/dev/dri/renderD128", "auto"),
                             ("/dev/dri/renderD128", "auto"))

    def test_start_passes_the_choice_to_the_helper(self):
        with patch.object(client, "call", return_value={}) as call, \
                patch.object(client, "push_autostart"), \
                patch("rerdp.webhook.ensure_monitor"), \
                patch.object(client, "gpu_mode", return_value="auto"), \
                patch.object(client, "game_gpu", return_value="/dev/dri/renderD129"):
            client.start("rerdp1")
        args = call.call_args[0]
        self.assertIn("--game-gpu", args)
        self.assertEqual(args[args.index("--game-gpu") + 1], "/dev/dri/renderD129")


if __name__ == "__main__":
    unittest.main()
