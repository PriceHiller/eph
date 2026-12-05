import runpy
import unittest
from pathlib import Path

overlay_paths = runpy.run_path(str(Path(__file__).with_name("probe-root-overlay.py")))[
    "overlay_paths"
]
ROOT = b"1 0 0:1 / / rw - btrfs /dev/root rw\n"


class MountPlanTests(unittest.TestCase):
    def test_includes_ordinary_mounts_parent_first_and_decodes_paths(self):
        mountinfo = ROOT + (
            b"4 3 0:1 /cache /home/user/my\\040cache rw - btrfs /dev/root rw\n"
            b"3 1 0:1 /home /home rw - btrfs /dev/root rw\n"
            b"2 1 0:2 / /nix/store ro - btrfs /dev/root rw\n"
        )
        self.assertEqual(
            overlay_paths(mountinfo),
            list(
                map(
                    Path,
                    (
                        "/",
                        "/home",
                        "/nix/store",
                        "/home/user/my cache",
                    ),
                )
            ),
        )

    def test_skips_replaced_subtrees_but_not_path_prefixes(self):
        mountinfo = ROOT + (
            b"2 1 0:2 / /run rw,noexec - tmpfs tmpfs rw\n"
            b"3 2 0:3 / /run/user/1000 rw,noexec - tmpfs tmpfs rw\n"
            b"4 1 0:4 / /runtime rw - tmpfs tmpfs rw\n"
        )
        self.assertEqual(overlay_paths(mountinfo), [Path("/"), Path("/runtime")])

    def test_refuses_unsupported_mounts(self):
        for extra, reason in (
            (b"2 1 0:2 / / rw - tmpfs tmpfs rw\n", "stacked"),
            (b"2 1 0:2 / /api rw - proc proc rw\n", "special filesystem proc"),
            (b"2 1 0:2 / /net rw - autofs systemd rw\n", "special filesystem autofs"),
            (b"2 1 0:2 / /data rw,noexec - tmpfs tmpfs rw\n", "noexec"),
        ):
            with (
                self.subTest(reason=reason),
                self.assertRaisesRegex(ValueError, reason),
            ):
                overlay_paths(ROOT + extra)

    def test_minimal_plan_includes_only_ancestors_of_targets(self):
        mountinfo = ROOT + (
            b"2 1 0:2 / /home rw - btrfs /dev/root rw\n"
            b"3 1 0:3 / /net rw - autofs systemd rw\n"
        )
        self.assertEqual(
            overlay_paths(mountinfo, needed_by=(Path("/home/user"),)),
            [Path("/"), Path("/home")],
        )
