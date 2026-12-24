"""Distribution detection and package-command tests; no installs or system changes."""
import importlib.util
import pathlib
import sys
import unittest
from unittest.mock import patch

ROOT = pathlib.Path(__file__).resolve().parents[1]
ROOT_A = ROOT
sys.path.insert(0, str(ROOT / "src"))
spec = importlib.util.spec_from_file_location("rerdp_installer_tui", ROOT / "installer" / "tui.py")
tui = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tui)


def has_commands(*available):
    available = set(available)
    return lambda name: f"/usr/bin/{name}" if name in available else None


class DistroDetection(unittest.TestCase):
    def test_detects_the_supported_package_families(self):
        cases = [
            ({"ID": "fedora", "ID_LIKE": ""}, ("dnf", "dnf5"), "dnf"),
            ({"ID": "arch", "ID_LIKE": ""}, ("pacman",), "pacman"),
            ({"ID": "debian", "ID_LIKE": ""}, ("apt-get",), "apt"),
            ({"ID": "ubuntu", "ID_LIKE": "debian"}, ("apt-get",), "apt"),
            ({"ID": "linuxmint", "ID_LIKE": "ubuntu debian"}, ("apt-get",), "apt"),
            ({"ID": "endeavouros", "ID_LIKE": "arch"}, ("pacman",), "pacman"),
        ]
        for release, commands, expected in cases:
            with self.subTest(release=release):
                self.assertEqual(tui.package_manager(release, has_commands(*commands)), expected)

    def test_ids_are_tokens_not_substrings(self):
        self.assertEqual(tui.distro_ids({"ID": "myarchvariant", "ID_LIKE": "debianlike"}),
                         {"myarchvariant", "debianlike"})
        self.assertIsNone(tui.package_manager({"ID": "myarchvariant", "ID_LIKE": "debianlike"}, has_commands()))

    def test_known_distro_does_not_fall_back_to_another_manager(self):
        self.assertIsNone(tui.package_manager({"ID": "fedora", "ID_LIKE": ""}, has_commands("apt-get")))
        self.assertEqual(tui.package_manager({"ID": "unknown", "ID_LIKE": ""}, has_commands("dnf5")), "dnf")

    def test_dnf5_binary_is_used_when_dnf_is_not_present(self):
        which = has_commands("dnf5")
        self.assertEqual(tui.package_manager_command("dnf", which), "dnf5")
        with patch.object(tui, "package_manager_command", return_value="dnf5"):
            self.assertEqual(tui.install_cmd("dnf", ["gtk4"]),
                             ["dnf5", "install", "-y", "--setopt=install_weak_deps=False", "gtk4"])

    def test_vnc_runtime_libraries_are_checked_on_every_family(self):
        row = next(row for row in tui.CHECKS if row[0].startswith("VNC runtime libraries"))
        for lib in ("libXft.so.2", "libXinerama.so.1", "libXrandr.so.2", "libfontconfig.so.1"):
            self.assertIn(lib, (ROOT_A / "installer" / "tui.py").read_text())
        for pm, pkgs in (("dnf", ["libXft", "libXinerama", "libXrandr", "fontconfig"]),
                         ("pacman", ["libxft", "libxinerama", "libxrandr", "fontconfig"]),
                         ("apt", ["libxft2", "libxinerama1", "libxrandr2", "libfontconfig1"])):
            for pkg in pkgs:
                self.assertIn(pkg, row[2][pm])

    def test_library_check_detects_a_missing_library(self):
        self.assertTrue(tui.lib_check("libXrandr.so.2")())
        self.assertFalse(tui.lib_check("libdoesnotexist.so.99")())

    def test_cordial_mask_dependencies_are_installed_on_every_family(self):
        expected = {
            "dnf": {"flatpak", "flatpak-spawn", "xdotool", "xprop", "libXres"},
            "pacman": {"flatpak", "flatpak-xdg-utils", "xdotool", "xorg-xprop", "libxres"},
            "apt": {"flatpak", "flatpak-xdg-utils", "xdotool", "x11-utils", "libxres1"},
        }
        for pm, required in expected.items():
            required = required | {"xdg-utils"}
            packages = {package for _, _, families in tui.CHECKS for package in families[pm]}
            with self.subTest(pm=pm):
                self.assertTrue(required <= packages, required - packages)

    def test_package_commands_match_each_family(self):
        self.assertEqual(tui.install_cmd("pacman", ["tigervnc"]),
                         ["pacman", "-S", "--needed", "--noconfirm", "tigervnc"])
        with patch.object(tui, "package_manager_command", return_value="apt-get"):
            self.assertEqual(tui.install_cmd("apt", ["xauth"]),
                             ["apt-get", "install", "-y", "--no-install-recommends", "xauth"])

    def test_fedora_tigervnc_split_uses_release_appropriate_package(self):
        row = next(row for row in tui.CHECKS if row[0] == "VNC server (Xvnc)")
        old = tui.packages_for(row[0], "dnf", row[2]["dnf"], {"ID": "fedora", "VERSION_ID": "43"})
        current = tui.packages_for(row[0], "dnf", row[2]["dnf"], {"ID": "fedora", "VERSION_ID": "45"})
        other = tui.packages_for(row[0], "dnf", row[2]["dnf"], {"ID": "rocky", "VERSION_ID": "9"})
        self.assertEqual(old, ["tigervnc-server-minimal"])
        self.assertEqual(current, ["tigervnc-x11-server"])
        self.assertEqual(other, ["tigervnc-server-minimal"])

    def test_apt_and_arch_server_packages_are_defined(self):
        row = next(row for row in tui.CHECKS if row[0] == "VNC server (Xvnc)")
        self.assertEqual(row[2]["pacman"], ["tigervnc"])
        self.assertEqual(row[2]["apt"], ["tigervnc-standalone-server"])

    def test_arch_desktops_use_explicit_core_packages_not_package_groups(self):
        self.assertIn("mate-session-manager", tui.DESKTOPS["mate"][2]["pacman"])
        self.assertNotIn("mate", tui.DESKTOPS["mate"][2]["pacman"])
        self.assertIn("xfce4-session", tui.DESKTOPS["xfce"][2]["pacman"])
        self.assertNotIn("xfce4", tui.DESKTOPS["xfce"][2]["pacman"])


if __name__ == "__main__":
    unittest.main()
