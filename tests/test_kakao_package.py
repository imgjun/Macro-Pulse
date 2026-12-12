from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "windows"))

from macro_pulse.delivery.kakao_package import KST, save_kakao_package  # noqa: E402

import kakao_post  # noqa: E402


class SaveKakaoPackageTests(unittest.TestCase):
    def test_saves_message_images_and_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image = root / "heatmap.png"
            image.write_bytes(b"fake-png")
            missing = root / "missing.png"

            package_dir = save_kakao_package(
                "[KR 마감]\nKOSPI: 2,500.75 (+0.65%)",
                "KR",
                image_paths=[str(image), str(missing)],
                outbox_dir=root / "outbox",
                now_kst=datetime(2026, 12, 15, 15, 35, tzinfo=KST),
            )

            self.assertEqual(package_dir.name, "2026-12-15_KR")
            self.assertIn(
                "KOSPI", (package_dir / "message.txt").read_text("utf-8")
            )
            manifest = json.loads(
                (package_dir / "manifest.json").read_text("utf-8")
            )
            self.assertEqual(manifest["mode"], "KR")
            self.assertEqual(manifest["market_date"], "2026-12-15")
            self.assertEqual(len(manifest["images"]), 1)
            self.assertEqual(manifest["images"][0]["file"], "images/01.png")
            self.assertTrue((package_dir / "images" / "01.png").is_file())

    def test_rejects_bad_mode_and_empty_summary(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                save_kakao_package("text", "EU", outbox_dir=tmp)
            with self.assertRaises(ValueError):
                save_kakao_package("  ", "US", outbox_dir=tmp)

    def test_resave_keeps_posted_marker(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            outbox = Path(tmp) / "outbox"
            now = datetime(2026, 12, 15, 5, 5, tzinfo=KST)
            package_dir = save_kakao_package(
                "first", "US", outbox_dir=outbox, now_kst=now
            )
            (package_dir / "posted.json").write_text("{}", encoding="utf-8")

            save_kakao_package("second", "US", outbox_dir=outbox, now_kst=now)

            self.assertTrue((package_dir / "posted.json").exists())
            self.assertEqual(
                (package_dir / "message.txt").read_text("utf-8"), "second"
            )


class PosterGuardTests(unittest.TestCase):
    def _make_package(self, root: Path) -> Path:
        return save_kakao_package(
            "US summary",
            "US",
            outbox_dir=root / "outbox",
            now_kst=datetime(2026, 12, 15, 5, 5, tzinfo=KST),
        )

    def test_load_package_ok(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._make_package(root)
            package_dir, manifest, message = kakao_post.load_package(
                root / "outbox", "US", "2026-12-15"
            )
            self.assertEqual(message, "US summary")
            self.assertEqual(manifest["mode"], "US")
            self.assertTrue(package_dir.is_dir())

    def test_stop_file_blocks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._make_package(root)
            (root / "outbox" / "STOP").write_text("stop", encoding="utf-8")
            with self.assertRaises(kakao_post.GuardError) as ctx:
                kakao_post.load_package(root / "outbox", "US", "2026-12-15")
            self.assertEqual(ctx.exception.exit_code, 0)

    def test_already_posted_blocks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            package_dir = self._make_package(root)
            (package_dir / "posted.json").write_text("{}", encoding="utf-8")
            with self.assertRaises(kakao_post.GuardError) as ctx:
                kakao_post.load_package(root / "outbox", "US", "2026-12-15")
            self.assertEqual(ctx.exception.exit_code, 0)

    def test_stale_package_refused(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._make_package(root)
            with self.assertRaises(kakao_post.GuardError) as ctx:
                kakao_post.load_package(root / "outbox", "US", "2026-12-16")
            self.assertEqual(ctx.exception.exit_code, 2)

    def test_two_failures_create_stop(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            outbox = Path(tmp) / "outbox"
            outbox.mkdir()
            kakao_post.record_failure(outbox, "US", "first")
            self.assertFalse((outbox / "STOP").exists())
            kakao_post.record_failure(outbox, "US", "second")
            self.assertTrue((outbox / "STOP").exists())


if __name__ == "__main__":
    unittest.main()
