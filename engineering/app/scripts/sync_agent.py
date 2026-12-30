"""Agente local engineering-sync: lee journals y sube el snapshot a la nube."""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from typing import Any

from app.config import default_journal_dir, env_value, load_config
from app.sources import journals


def _default_journal_dir() -> str:
    configured = env_value("ETP_JOURNAL_DIR")
    if configured:
        return configured
    try:
        configured = load_config().get("journal_dir")
    except OSError:
        configured = None
    return str(configured or default_journal_dir())


def build_synced_payload(journal_dir: str) -> dict[str, Any]:
    data = journals.read_journals(journal_dir)
    return journals.to_import_payload(data)


def post_snapshot(
    api_url: str, token: str, payload: dict[str, Any], timeout: int = 30
) -> dict[str, Any]:
    url = f"{api_url.rstrip('/')}/api/sync/commander"
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=body,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def sync_once(api_url: str, token: str, journal_dir: str) -> dict[str, Any]:
    payload = build_synced_payload(journal_dir)
    return post_snapshot(api_url, token, payload)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="engineering-sync",
        description=(
            "Lee los journals locales y sube el estado del comandante "
            "a la Guía de Ingeniería."
        ),
    )
    parser.add_argument(
        "--api-url",
        "--url",
        dest="api_url",
        default=env_value("ETP_SYNC_URL") or "http://127.0.0.1:8788",
        help="URL base del backend (env ETP_SYNC_URL).",
    )
    parser.add_argument(
        "--token",
        default=env_value("ETP_SYNC_TOKEN"),
        help="Token bearer de sincronización (env ETP_SYNC_TOKEN).",
    )
    parser.add_argument(
        "--journal-dir",
        default=_default_journal_dir(),
        help="Carpeta de journals (env ETP_JOURNAL_DIR o config.json).",
    )
    args = parser.parse_args(argv)
    if not args.token:
        print("Falta el token: usa --token o ETP_SYNC_TOKEN", file=sys.stderr)
        return 2
    try:
        result = sync_once(args.api_url, args.token, args.journal_dir)
    except journals.JournalsError as exc:
        print(f"Error leyendo journals: {exc.code}: {exc.message}", file=sys.stderr)
        return 1
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        print(f"Error del servidor ({exc.code}): {detail[:500]}", file=sys.stderr)
        return 1
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        print(f"No se pudo sincronizar: {exc}", file=sys.stderr)
        return 1
    snapshot = result.get("snapshot") if isinstance(result, dict) else None
    print(
        json.dumps(
            {
                "synced": bool(result.get("synced")) if isinstance(result, dict) else False,
                "snapshot_id": snapshot.get("id") if isinstance(snapshot, dict) else None,
                "materials_count": snapshot.get("materials_count")
                if isinstance(snapshot, dict)
                else None,
                "engineers_count": snapshot.get("engineers_count")
                if isinstance(snapshot, dict)
                else None,
                "source": snapshot.get("source") if isinstance(snapshot, dict) else None,
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
