"""Mantenimiento manual del seed EDEngineer y recarga del catálogo local."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import urllib.error
import urllib.request
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from app.catalog_loader import (
    DEFAULT_DATA_DIR,
    CatalogLoadError,
    CatalogRefreshConflict,
    run_catalog_load,
)
from app.db import connection, ensure_db

REPOSITORY = "https://github.com/msarilar/EDEngineer"
RAW_BASE = "https://raw.githubusercontent.com/msarilar/EDEngineer"
API_COMMIT_URL = "https://api.github.com/repos/msarilar/EDEngineer/commits/master"
DATA_FILES = ("blueprints.json", "entryData.json")
NOTICE_TEMPLATE = """# EDEngineer data snapshot

The files `blueprints.json` and `entryData.json` in this directory are unmodified data files from
[msarilar/EDEngineer]({repository}), commit `{commit}` ({reference}), downloaded on {downloaded_at}.

EDEngineer is Copyright (c) 2016 Max and is distributed under the MIT License. See `LICENSE` in this
directory. Only game data files are redistributed; no EDEngineer source code is included.

Elite Dangerous is a trademark of Frontier Developments plc.
This project is an unofficial community tool.
"""


def _now_iso() -> str:
    return (
        datetime.now(UTC)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _download(url: str, timeout: int = 30) -> bytes:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "EliteTradePlanner-Engineering/0.1",
            "Accept": "application/json, application/octet-stream;q=0.9, */*;q=0.8",
        },
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def _resolve_commit(timeout: int = 30) -> tuple[str, str]:
    """Devuelve (sha, fecha de commit) de master en GitHub."""
    try:
        payload = json.loads(_download(API_COMMIT_URL, timeout=timeout))
        sha = str(payload["sha"])
        commit_date = str(payload.get("commit", {}).get("committer", {}).get("date") or "")
        if sha:
            return sha, commit_date
    except (OSError, ValueError, KeyError, urllib.error.URLError):
        pass
    raise RuntimeError("No se pudo resolver el commit actual de EDEngineer master")


def download_sources(
    data_dir: Path | str | None = None, *, timeout: int = 30
) -> dict[str, Any]:
    """Descarga raw files verificados y actualiza LICENSE/NOTICE/VERSION.json."""
    root = Path(data_dir) if data_dir else DEFAULT_DATA_DIR
    ed_dir = root / "edengineer"
    ed_dir.mkdir(parents=True, exist_ok=True)

    commit, commit_date = _resolve_commit(timeout=timeout)
    downloaded_at = _now_iso()
    version: dict[str, Any] = {
        "source": "EDEngineer",
        "repository": REPOSITORY,
        "commit": commit,
        "version": date.today().isoformat(),
        "downloaded_at": downloaded_at,
        "files": {},
    }

    for name in DATA_FILES:
        url = f"{RAW_BASE}/{commit}/EDEngineer/Resources/Data/{name}"
        data = _download(url, timeout=timeout)
        try:
            parsed = json.loads(data.decode("utf-8-sig"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"Archivo descargado inválido: {name}: {exc}") from exc
        if not isinstance(parsed, list):
            raise RuntimeError(f"Archivo descargado no es una lista: {name}")
        (ed_dir / name).write_bytes(data)
        version["files"][name] = {
            "url": url,
            "sha256": _sha256(data),
            "rows": len(parsed),
        }

    license_url = f"{RAW_BASE}/{commit}/LICENSE"
    license_data = _download(license_url, timeout=timeout)
    (ed_dir / "LICENSE").write_bytes(license_data)

    reference = f"master, {commit_date}" if commit_date else "master"
    (ed_dir / "NOTICE.md").write_text(
        NOTICE_TEMPLATE.format(
            repository=REPOSITORY,
            commit=commit,
            reference=reference,
            downloaded_at=downloaded_at,
        ),
        encoding="utf-8",
    )
    (ed_dir / "VERSION.json").write_text(
        json.dumps(version, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return version


def reload_catalog(data_dir: Path | str | None = None) -> dict[str, Any]:
    ensure_db()
    with connection() as conn:
        return run_catalog_load(conn, data_dir)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Descarga el snapshot EDEngineer y recarga el catálogo local."
    )
    parser.add_argument(
        "--download",
        action="store_true",
        help="Descarga blueprints.json/entryData.json/LICENSE desde GitHub antes de recargar.",
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=None,
        help="Directorio de datos alternativo (por defecto engineering/data).",
    )
    args = parser.parse_args(argv)

    try:
        if args.download:
            version = download_sources(args.data_dir)
            print(
                "EDEngineer descargado: commit "
                f"{version['commit']} ({version['downloaded_at']})"
            )
        status = reload_catalog(args.data_dir)
    except CatalogRefreshConflict as exc:
        print(
            "ERROR: el nuevo catálogo elimina IDs referenciados: "
            + ", ".join(exc.missing_ids),
            file=sys.stderr,
        )
        return 2
    except (CatalogLoadError, RuntimeError, OSError, urllib.error.URLError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    counts = status["counts"]
    print(
        "Catálogo recargado: "
        f"{counts['materials']} materiales, {counts['blueprints']} blueprints, "
        f"{counts['experimentals']} experimentales, {counts['engineers']} ingenieros, "
        f"{counts['module_mappings']} mapeos de módulo."
    )
    for warning in status["warnings"]:
        print(f"AVISO: {warning}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
