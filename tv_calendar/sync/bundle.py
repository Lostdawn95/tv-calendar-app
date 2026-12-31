"""Pack / unpack the files the phone needs.

A bundle is a zip holding the data file (``tv_shows.yaml``), every sidecar
JSON beside it named ``<stem>.<something>.json`` (season watch, date watch,
Steam link, ...) and a ``manifest.json``. The sync's own state file and the
``.bak`` backups are left out.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import zipfile
from datetime import datetime, timezone
from pathlib import Path

MANIFEST = "manifest.json"
FORMAT_VERSION = 1


def state_path_for(data_file) -> Path:
    p = Path(data_file)
    return p.with_name(p.stem + ".sync.json")


def bundle_files(data_file) -> list[Path]:
    """The data file first, then its sidecar JSONs, sorted."""
    data = Path(data_file)
    skip = {state_path_for(data).name}
    sidecars = sorted(
        p for p in data.parent.glob(data.stem + ".*.json")
        if p.is_file() and p.name not in skip
    )
    return [data, *sidecars]


def content_hash(files: list[Path]) -> str:
    """Hash of names + bytes, to skip uploading an unchanged bundle."""
    h = hashlib.sha256()
    for p in files:
        h.update(p.name.encode("utf-8") + b"\0")
        h.update(p.read_bytes())
        h.update(b"\0")
    return h.hexdigest()


def build(data_file, now: datetime | None = None) -> tuple[bytes, dict]:
    """Return ``(zip bytes, manifest)``."""
    files = bundle_files(data_file)
    if not files[0].is_file():
        raise FileNotFoundError(f"Data file not found: {files[0]}")
    manifest = {
        "format": FORMAT_VERSION,
        "created": (now or datetime.now(timezone.utc)).isoformat(timespec="seconds"),
        "data_file": files[0].name,
        "files": [p.name for p in files],
        "sha256": content_hash(files),
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for p in files:
            zf.write(p, arcname=p.name)
        zf.writestr(MANIFEST, json.dumps(manifest, indent=2))
    return buf.getvalue(), manifest


def _safe_name(name: str) -> str:
    """Only plain file names: no folders, no drive letters, no ``..``."""
    base = os.path.basename(name.replace("\\", "/"))
    if not base or base in {".", ".."} or base != name:
        raise ValueError(f"Unsafe name in bundle: {name!r}")
    return base


def peek_manifest(zip_bytes: bytes) -> dict:
    """The bundle's manifest, without writing anything."""
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
        return json.loads(zf.read(MANIFEST).decode("utf-8"))


def restore(zip_bytes: bytes, dest_dir) -> dict:
    """Write the bundle's files into ``dest_dir``; return its manifest.

    Each file is written to a temp name and swapped in, so a failure halfway
    never leaves a half-written data file behind.
    """
    dest = Path(dest_dir)
    dest.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
        manifest = json.loads(zf.read(MANIFEST).decode("utf-8"))
        if int(manifest.get("format", 0)) > FORMAT_VERSION:
            raise ValueError("This sync file is from a newer app version.")
        names = [_safe_name(n) for n in manifest.get("files", [])]
        if _safe_name(manifest.get("data_file", "")) not in names:
            raise ValueError("Bundle has no data file.")
        payload = {n: zf.read(n) for n in names}
    for name, data in payload.items():
        tmp = dest / (name + ".part")
        tmp.write_bytes(data)
        os.replace(tmp, dest / name)
    return manifest
