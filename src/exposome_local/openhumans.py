"""Optional Open Humans upload via the official `ohapi` client.

STATUS: not yet tested against a live Open Humans project (milestone 1 in docs/ROADMAP.md).
Until then, the safe path is: run locally, inspect exposure.json, upload it by hand.
"""
from __future__ import annotations


def upload(path: str, access_token: str, description: str = "Daily personal exposure (no coordinates)",
           tags: tuple[str, ...] = ("exposome", "environment")) -> None:
    try:
        from ohapi import api  # type: ignore
    except ImportError as e:  # pragma: no cover
        raise RuntimeError("pip install 'exposome-local[openhumans]'") from e
    member = api.exchange_oauth2_member(access_token)
    api.upload_file(path, {"description": description, "tags": list(tags)}, access_token,
                    project_member_id=member["project_member_id"])
