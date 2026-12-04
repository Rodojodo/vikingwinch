from __future__ import annotations

import os
from dataclasses import dataclass
from urllib.parse import quote

import httpx
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from domain.operator.model import Operator
from domain.squadron.model import Squadron


@dataclass(frozen=True)
class ClerkOperator:
    service_no: str
    name: str
    squadron_id: str


async def _get_clerk_operator(subject: str) -> ClerkOperator:
    secret_key = os.getenv("CLERK_SECRET_KEY")
    if not secret_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Clerk provisioning is not configured",
        )

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(
                f"https://api.clerk.com/v1/users/{quote(subject, safe='')}",
                headers={"Authorization": "Bearer " + secret_key},
            )
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Clerk is unavailable",
        ) from exc

    if response.status_code == 404:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Authenticated user was not found in Clerk",
        )
    if response.status_code in (401, 403):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Clerk provisioning credentials were rejected",
        )
    if response.status_code >= 400:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Clerk rejected the provisioning request",
        )

    try:
        data = response.json()
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Clerk returned an invalid response",
        ) from exc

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
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Clerk profile is missing first name, last name, operator, or squadron data",
        )
    return ClerkOperator(service_no=service_no, name=name, squadron_id=squadron_id)


async def resolve_operator(db: AsyncSession, subject: str) -> Operator:
    operator = await db.scalar(select(Operator).where(Operator.auth_subject == subject))
    provider_operator = await _get_clerk_operator(subject)

    squadron = await db.get(Squadron, provider_operator.squadron_id)
    if squadron is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Operator's squadron is not configured",
        )

    service_number_operator = await db.scalar(
        select(Operator).where(Operator.service_no == provider_operator.service_no)
    )
    if service_number_operator is not None and service_number_operator is not operator:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Operator service number is already linked to another identity",
        )
    if operator is not None and operator.service_no != provider_operator.service_no:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Provider operator number does not match the linked identity",
        )

    if operator is None:
        operator = Operator(
            service_no=provider_operator.service_no,
            auth_subject=subject,
            name=provider_operator.name,
            squadron_id=provider_operator.squadron_id,
            qualification_level="operator",
        )
        db.add(operator)
    else:
        operator.name = provider_operator.name
        operator.squadron_id = provider_operator.squadron_id

    await db.commit()
    await db.refresh(operator)
    return operator
