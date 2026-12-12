"""Post a Macro-Pulse package to a KakaoTalk open chat via PC KakaoTalk.

Windows only. Run by Task Scheduler at 09:00 KST (US) and 16:00 KST (KR):

    python windows\\kakao_post.py --mode US
    python windows\\kakao_post.py --mode KR

The package is produced earlier by Macro-Pulse itself
(``--kakao-package``) under ``outbox/<YYYY-MM-DD>_<mode>/``.

Safety guards, in order:
  1. ``outbox/STOP`` file present        -> do nothing, exit 0
  2. ``posted.json`` already in package  -> already posted, exit 0
  3. manifest market_date is not today (KST) -> refuse, exit 2
  4. opened chat window title is not exactly the target room
                                          -> refuse to send, exit 3
  5. two consecutive failures            -> create outbox/STOP

KakaoTalk has no official bot API for open chats, so this drives the
official PC client UI. That can be treated as unofficial automation
under Kakao's policy and risks account restriction. The account owner
accepted that risk on 2026-12-12; keep the volume at two posts a day
to one room, and stop immediately if Kakao shows any restriction.

UI calibration: PC KakaoTalk window structure changes between
versions. The steps marked CALIBRATE must be verified on the actual PC
against a test room before this is pointed at the real room.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

KST = timezone(timedelta(hours=9), name="KST")
DEFAULT_ROOM = "Greed is Good!! 슬기로운 투자생활"
MAX_CONSECUTIVE_FAILURES = 2


class GuardError(Exception):
    """A safety guard refused to post. Carries the process exit code."""

    def __init__(self, message: str, exit_code: int) -> None:
        super().__init__(message)
        self.exit_code = exit_code


def load_package(outbox: Path, mode: str, today_kst: str) -> tuple[Path, dict, str]:
    """Apply guards 1-3 and return (package_dir, manifest, message)."""
    if (outbox / "STOP").exists():
        raise GuardError("outbox/STOP exists; automation is stopped", 0)

    package_dir = outbox / f"{today_kst}_{mode}"
    if (package_dir / "posted.json").exists():
        raise GuardError(f"{package_dir} already posted", 0)
    if not package_dir.is_dir():
        raise GuardError(f"package not found: {package_dir}", 2)

    manifest = json.loads((package_dir / "manifest.json").read_text("utf-8"))
    if manifest.get("market_date") != today_kst or manifest.get("mode") != mode:
        raise GuardError(
            f"stale or mismatched package: {manifest.get('market_date')} "
            f"{manifest.get('mode')} != {today_kst} {mode}",
            2,
        )

    message = (package_dir / manifest["message_file"]).read_text("utf-8")
    if not message.strip():
        raise GuardError("package message is empty", 2)
    for entry in manifest.get("images", []):
        if not (package_dir / entry["file"]).is_file():
            raise GuardError(f"package image missing: {entry['file']}", 2)
    return package_dir, manifest, message


def record_failure(outbox: Path, mode: str, reason: str) -> None:
    outbox.mkdir(parents=True, exist_ok=True)
    counter_path = outbox / f".failures_{mode}.json"
    count = 0
    if counter_path.exists():
        try:
            count = int(json.loads(counter_path.read_text("utf-8"))["count"])
        except (ValueError, KeyError, json.JSONDecodeError):
            count = 0
    count += 1
    counter_path.write_text(
        json.dumps(
            {
                "count": count,
                "last_reason": reason,
                "last_at_kst": datetime.now(KST).isoformat(),
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    if count >= MAX_CONSECUTIVE_FAILURES:
        (outbox / "STOP").write_text(
            f"Auto-stopped after {count} consecutive {mode} failures.\n"
            f"Last reason: {reason}\n"
            "Delete this file to resume after checking KakaoTalk.\n",
            encoding="utf-8",
        )


def record_success(outbox: Path, mode: str, package_dir: Path, image_count: int) -> None:
    (package_dir / "posted.json").write_text(
        json.dumps(
            {
                "posted_at_kst": datetime.now(KST).isoformat(),
                "room": DEFAULT_ROOM,
                "images": image_count,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    counter_path = outbox / f".failures_{mode}.json"
    if counter_path.exists():
        counter_path.unlink()


def save_screenshot(log_dir: Path, mode: str, label: str) -> None:
    try:
        import pyautogui

        log_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(KST).strftime("%Y-%m-%d_%H%M%S")
        pyautogui.screenshot(str(log_dir / f"{stamp}_{mode}_{label}.png"))
    except Exception:
        pass  # A missing screenshot must not mask the real result.


def set_clipboard_text(text: str) -> None:
    import win32clipboard
    import win32con

    win32clipboard.OpenClipboard()
    try:
        win32clipboard.EmptyClipboard()
        win32clipboard.SetClipboardData(win32con.CF_UNICODETEXT, text)
    finally:
        win32clipboard.CloseClipboard()


def set_clipboard_image(path: Path) -> None:
    import io

    import win32clipboard
    import win32con
    from PIL import Image

    image = Image.open(path).convert("RGB")
    buffer = io.BytesIO()
    image.save(buffer, "BMP")
    dib = buffer.getvalue()[14:]  # Strip BMP header -> CF_DIB payload.
    win32clipboard.OpenClipboard()
    try:
        win32clipboard.EmptyClipboard()
        win32clipboard.SetClipboardData(win32con.CF_DIB, dib)
    finally:
        win32clipboard.CloseClipboard()


def open_room(room: str):
    """Open the target chat in PC KakaoTalk and verify its title.

    CALIBRATE on the real PC: the search shortcut and result selection
    below are the standard PC KakaoTalk flow, but window titles and
    focus behaviour must be confirmed against a test room first.
    """
    from pywinauto import Desktop

    desktop = Desktop(backend="uia")
    main = None
    for window in desktop.windows():
        if "카카오톡" in window.window_text():
            main = window
            break
    if main is None:
        raise GuardError("PC KakaoTalk main window not found (logged out?)", 3)

    main.set_focus()
    time.sleep(0.8)
    # CALIBRATE: Ctrl+F focuses chat search in PC KakaoTalk.
    main.type_keys("^f", set_foreground=True)
    time.sleep(0.5)
    set_clipboard_text(room)
    main.type_keys("^v", set_foreground=True)
    time.sleep(1.2)  # Let search results settle.
    main.type_keys("{ENTER}", set_foreground=True)
    time.sleep(1.2)

    # The opened chat is its own window titled with the room name.
    for window in Desktop(backend="uia").windows():
        if window.window_text().strip() == room:
            window.set_focus()
            time.sleep(0.5)
            return window
    raise GuardError(
        f"opened chat title is not exactly {room!r}; refusing to send", 3
    )


def post_to_room(room: str, message: str, image_paths: list[Path], send_key: str) -> None:
    import pyautogui

    chat = open_room(room)
    human_pause = lambda: time.sleep(random.uniform(0.6, 1.4))  # noqa: E731

    # Text first. Paste is one clipboard operation, so embedded
    # newlines do not send line by line; verify in the test room that
    # the PC client's Enter-to-send setting behaves as expected.
    set_clipboard_text(message)
    chat.type_keys("^v", set_foreground=True)
    human_pause()
    if send_key == "ctrl-enter":
        pyautogui.hotkey("ctrl", "enter")
    else:
        pyautogui.press("enter")
    human_pause()

    # Images one at a time via clipboard paste + preview confirm.
    # CALIBRATE: confirm the preview dialog's default button is send.
    for image_path in image_paths:
        set_clipboard_image(image_path)
        chat.type_keys("^v", set_foreground=True)
        time.sleep(random.uniform(1.0, 1.8))
        pyautogui.press("enter")
        human_pause()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["US", "KR"], required=True)
    parser.add_argument("--outbox", default="outbox")
    parser.add_argument("--room", default=DEFAULT_ROOM)
    parser.add_argument(
        "--send-key",
        choices=["enter", "ctrl-enter"],
        default="enter",
        help="Key that sends a message in this PC KakaoTalk install.",
    )
    parser.add_argument(
        "--jitter-max-seconds",
        type=int,
        default=90,
        help="Random start delay so posts are not at the exact same second.",
    )
    parser.add_argument(
        "--check-only",
        action="store_true",
        help="Run the package guards and exit without touching KakaoTalk.",
    )
    args = parser.parse_args(argv)

    outbox = Path(args.outbox)
    today_kst = datetime.now(KST).date().isoformat()
    log_dir = Path("logs") / "kakao"

    try:
        package_dir, manifest, message = load_package(outbox, args.mode, today_kst)
    except GuardError as error:
        print(f"[kakao_post] {error}")
        if error.exit_code != 0:
            record_failure(outbox, args.mode, str(error))
        return error.exit_code

    image_paths = [package_dir / entry["file"] for entry in manifest["images"]]
    print(
        f"[kakao_post] package ok: {package_dir} "
        f"({len(message)} chars, {len(image_paths)} images)"
    )
    if args.check_only:
        return 0

    if args.jitter_max_seconds > 0:
        delay = random.uniform(0, args.jitter_max_seconds)
        print(f"[kakao_post] waiting {delay:.0f}s before posting")
        time.sleep(delay)

    try:
        post_to_room(args.room, message, image_paths, args.send_key)
    except GuardError as error:
        print(f"[kakao_post] {error}")
        save_screenshot(log_dir, args.mode, "refused")
        record_failure(outbox, args.mode, str(error))
        return error.exit_code
    except Exception as error:  # UI broke mid-post: never auto-retry.
        print(f"[kakao_post] posting failed: {error}")
        save_screenshot(log_dir, args.mode, "failed")
        record_failure(outbox, args.mode, repr(error))
        return 4

    save_screenshot(log_dir, args.mode, "posted")
    record_success(outbox, args.mode, package_dir, len(image_paths))
    print(f"[kakao_post] posted {args.mode} package to {args.room!r}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
