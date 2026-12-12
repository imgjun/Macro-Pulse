"""Save a KakaoTalk posting package (text + images) to the outbox.

Macro-Pulse generates the US report in the early morning KST and the KR
report mid-afternoon, while the KakaoTalk open-chat posts go out at
09:00 and 16:00 KST. Generation and posting are therefore decoupled:
this module stores the exact text and images to post under
``outbox/<YYYY-MM-DD>_<US|KR>/`` and the Windows poster script
(``windows/kakao_post.py``) picks the package up at posting time.

Nothing here talks to KakaoTalk. Saving a package never blocks or
replaces the Telegram flow; callers should treat failures as non-fatal.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

KST = timezone(timedelta(hours=9), name="KST")

MESSAGE_FILENAME = "message.txt"
MANIFEST_FILENAME = "manifest.json"
POSTED_FILENAME = "posted.json"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def package_dir_name(market_date: str, mode: str) -> str:
    return f"{market_date}_{mode}"


def save_kakao_package(
    summary: str,
    mode: str,
    image_paths: list[str] | None = None,
    outbox_dir: Path | str = Path("outbox"),
    now_kst: datetime | None = None,
) -> Path:
    """Write message.txt, copied images, and manifest.json. Returns dir.

    Re-running on the same day overwrites the package contents but never
    touches an existing posted.json marker, so a package that was
    already posted to KakaoTalk is not posted again.
    """
    normalized_mode = mode.strip().upper()
    if normalized_mode not in {"KR", "US"}:
        raise ValueError(f"mode must be KR or US, got {mode!r}")
    if not summary.strip():
        raise ValueError("summary must not be empty")

    created_at = now_kst or datetime.now(KST)
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=KST)
    created_at = created_at.astimezone(KST)
    market_date = created_at.date().isoformat()

    package_dir = Path(outbox_dir) / package_dir_name(market_date, normalized_mode)
    images_dir = package_dir / "images"
    images_dir.mkdir(parents=True, exist_ok=True)

    message_path = package_dir / MESSAGE_FILENAME
    message_path.write_text(summary, encoding="utf-8")

    image_entries = []
    for index, raw_path in enumerate(image_paths or [], start=1):
        source = Path(raw_path)
        if not source.is_file():
            continue
        suffix = source.suffix.lower() or ".jpg"
        target = images_dir / f"{index:02d}{suffix}"
        shutil.copyfile(source, target)
        image_entries.append(
            {
                "file": f"images/{target.name}",
                "source_name": source.name,
                "sha256": _sha256(target),
                "bytes": target.stat().st_size,
            }
        )

    manifest = {
        "mode": normalized_mode,
        "market_date": market_date,
        "created_at_kst": created_at.isoformat(),
        "message_file": MESSAGE_FILENAME,
        "message_sha256": _sha256(message_path),
        "images": image_entries,
    }
    (package_dir / MANIFEST_FILENAME).write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return package_dir
