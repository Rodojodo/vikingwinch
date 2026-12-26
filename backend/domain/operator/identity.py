from __future__ import annotations

import os
from dataclasses import dataclass
from urllib.parse import quote

import httpx

from core.errors import Forbidden, ServiceUnavailable


@dataclass(frozen=True)
class ClerkOperator:
    service_no: str
    name: str
    squadron_id: str


async def fetch_clerk_operator(subject: str) -> ClerkOperator:
    secret_key = os.getenv("CLERK_SECRET_KEY")
    if not secret_key:
        raise ServiceUnavailable("Clerk provisioning is not configured")

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(
                f"https://api.clerk.com/v1/users/{quote(subject, safe='')}",
                headers={"Authorization": "Bearer " + secret_key},
            )
    except httpx.HTTPError as exc:
        raise ServiceUnavailable("Clerk is unavailable") from exc

    if response.status_code == 404:
        raise Forbidden("Authenticated user was not found in Clerk")
    if response.status_code in (401, 403):
        raise ServiceUnavailable("Clerk provisioning credentials were rejected")
    if response.status_code >= 400:
        raise ServiceUnavailable("Clerk rejected the provisioning request")

    try:
        data = response.json()
    except ValueError as exc:
        raise ServiceUnavailable("Clerk returned an invalid response") from exc

    metadata = data.get("public_metadata")
    if not isinstance(metadata, dict):
        metadata = {}
    service_no = str(metadata.get("operator_sn") or metadata.get("service_no") or "").strip()
    squadron_id = str(metadata.get("squadron_id") or "").strip()
    name_parts = [
        part.strip()
        for part in (data.get("first_name"), data.get("last_name"))
        if isinstance(part, str) and part.strip()
    ]
    name = " ".join(name_parts)
    if not service_no or not squadron_id or not name:
        raise Forbidden("Clerk profile is missing first name, last name, operator, or squadron data")
    return ClerkOperator(service_no=service_no, name=name, squadron_id=squadron_id)
