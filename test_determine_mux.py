"""Synthetic wavelength pairs for the mux helpers and standalone CLI."""
import subprocess
import sys
import unittest
from unittest.mock import patch

from install_skill import BASE, NAME


SCRIPT = BASE / "skills" / NAME / "scripts" / "determine_mux.py"
with patch.object(sys, "path", [str(SCRIPT.parent), *sys.path]):
    from determine_mux import determine_mux, has_wave_in_set, match_peer_wavelength


GROUPS = (
    ["1271-1291", "1311-1331", "1351-1371"],
    ["1471-1491", "1511-1531", "1551-1571"],
    ["1271-1331", "1291-1351", "1311-1371"],
    ["1471-1531", "1491-1551", "1511-1571"],
)


def directed_pairs(group):
    for pair in group:
        left, right = pair.split("-")
        yield left, right
        yield right, left


class DetermineMuxTests(unittest.TestCase):
    def test_explicit_pairs_match_only_their_own_group_in_both_directions(self):
        for group in GROUPS:
            for bbp, rru in directed_pairs(group):
                with self.subTest(bbp=bbp, rru=rru):
                    self.assertEqual(determine_mux(bbp, rru), group)
                    for candidate in GROUPS:
                        self.assertEqual(has_wave_in_set(candidate, bbp, rru), candidate == group)

    def test_missing_rru_uses_first_peer_in_mapping_order(self):
        for group in (GROUPS[2], GROUPS[1]):
            for bbp, peer in directed_pairs(group):
                with self.subTest(bbp=bbp):
                    self.assertEqual(match_peer_wavelength(bbp), peer)
                    self.assertEqual(determine_mux(bbp), group)
                    self.assertEqual(determine_mux(bbp, None), group)

    def test_missing_or_unknown_bbp_and_unmatched_explicit_rru(self):
        self.assertIsNone(match_peer_wavelength("1550"))
        self.assertIsNone(determine_mux(None, "1291"))
        self.assertIsNone(determine_mux("1550"))
        for rru in ("1271", "1311", "1471", "1550"):
            with self.subTest(rru=rru):
                self.assertIsNone(determine_mux("1271", rru))

    def test_invalid_wavelengths(self):
        for args in (("invalid",), ("1271nm", "1291"), ("1271", "invalid")):
            with self.subTest(args=args), self.assertRaises(ValueError):
                determine_mux(*args)

    def test_standalone_cli(self):
        cmd = [sys.executable, "-B", "-X", "utf8", SCRIPT]
        for args, expected in ((("1271", "1291"), str(GROUPS[0])),
                               (("1271",), str(GROUPS[2])),
                               (("1271", "1311"), "无合分波器(未匹配到波长组)")):
            with self.subTest(args=args):
                result = subprocess.run([*cmd, *args], encoding="utf-8", capture_output=True, check=True)
                self.assertEqual(result.stdout.strip(), expected)
        result = subprocess.run([*cmd, "1271", "invalid"], capture_output=True)
        self.assertNotEqual(result.returncode, 0)


if __name__ == "__main__":
    unittest.main()
