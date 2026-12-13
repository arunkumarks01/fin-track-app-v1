"""Encrypted persistence for Kite API credentials."""

from __future__ import annotations

import json
import logging

import asyncpg
from pydantic import SecretStr

from app.core.config import Settings

log = logging.getLogger(__name__)


async def load(settings: Settings, conn: object) -> Settings:
    token = settings.api_auth_token.get_secret_value()
    try:
        row = await conn.fetchrow(  # type: ignore[attr-defined]
            "SELECT pgp_sym_decrypt(ciphertext,$1) AS credentials "
            "FROM app.kite_credentials WHERE singleton=true",
            token,
        )
    except asyncpg.PostgresError:
        log.warning("stored Kite credentials could not be decrypted; using environment values")
        return settings
    if row is None:
        return settings
    try:
        payload = json.loads(row["credentials"])
    except ValueError:
        log.warning("stored Kite credentials could not be decrypted; using environment values")
        return settings
    key, secret = SecretStr(payload["key"]), SecretStr(payload["secret"])
    return settings.model_copy(update={"kite_api_key": key, "kite_api_secret": secret})
