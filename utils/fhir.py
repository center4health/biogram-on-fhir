"""FHIR API client utilities for OAuth authentication and resource querying."""

import logging
import time
import uuid
from typing import Any
from urllib.parse import urlencode

import aiohttp
import jwt

logger = logging.getLogger(__name__)


class FHIRAuthError(Exception):
    """Raised when FHIR OAuth authentication fails."""


class FHIRQueryError(Exception):
    """Raised when a FHIR query fails."""


async def get_oauth_token(
    *,
    auth_endpoint: str,
    client_id: str,
    secret: str,
    timeout_seconds: int = 30,
) -> str:
    """
    Perform OAuth2 client credentials authentication for FHIR server access.

    Uses JWT bearer assertion for backend service authentication as per
    SMART on FHIR Backend Services specification.

    Args:
        auth_endpoint: FHIR Server OAuth2 token endpoint URL.
        client_id: Registered client application ID.
        secret: Private key (PEM format) for signing JWT assertions.
        timeout_seconds: HTTP request timeout in seconds.

    Returns:
        OAuth2 access token string.

    Raises:
        FHIRAuthError: If authentication fails or no token is returned.
    """
    grant_type = "client_credentials"
    client_assertion_type = "urn:ietf:params:oauth:client-assertion-type:jwt-bearer"

    payload = {
        "iss": client_id,
        "sub": client_id,
        "aud": auth_endpoint,
        "jti": str(uuid.uuid4()),
        "exp": int(time.time()) + 300,  # 5 minute expiry
    }

    jwt_token = jwt.encode(payload, key=secret, algorithm="RS384")

    body = urlencode(
        {
            "grant_type": grant_type,
            "client_assertion_type": client_assertion_type,
            "client_assertion": jwt_token,
        }
    )

    headers = {"Content-Type": "application/x-www-form-urlencoded"}
    timeout = aiohttp.ClientTimeout(total=timeout_seconds)

    try:
        async with (
            aiohttp.ClientSession(timeout=timeout) as session,
            session.post(auth_endpoint, data=body, headers=headers) as response,
        ):
            response_json = await response.json()

            if response.status != 200:
                error_msg = response_json.get(
                    "error_description", response_json.get("error", "")
                )
                raise FHIRAuthError(
                    f"Authentication failed with status {response.status}: {error_msg}"
                )

            access_token = response_json.get("access_token")
            if not access_token:
                raise FHIRAuthError("No access_token in authentication response")

            logger.debug("Successfully obtained OAuth token")
            return access_token

    except aiohttp.ClientError as e:
        raise FHIRAuthError(f"HTTP error during authentication: {e}") from e


async def query(
    *,
    url: str,
    token: str,
    session: aiohttp.ClientSession,
) -> dict[str, Any]:
    """
    Query a FHIR resource endpoint with automatic pagination.

    Args:
        url: FHIR resource URL to query.
        token: OAuth2 access token for authorization.
        session: aiohttp ClientSession for connection reuse.

    Returns:
        Combined FHIR Bundle containing all entries from paginated results.

    Raises:
        FHIRQueryError: If the query fails or returns an error response.
    """
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/fhir+json",
    }

    resources: list[dict[str, Any]] = []
    next_url: str | None = url

    try:
        while next_url:
            async with session.get(next_url, headers=headers) as response:
                if response.status != 200:
                    text = await response.text()
                    raise FHIRQueryError(
                        f"FHIR query failed with status {response.status}: {text}"
                    )

                data = await response.json()

            if data.get('resourceType') != 'Bundle':
                return data
            elif "entry" in data:
                resources.extend(data["entry"])

            # Check for next page link
            next_url = None
            for link in data.get("link", []):
                if link.get("relation") == "next":
                    next_url = link.get("url")
                    break

        logger.debug("FHIR query returned %d entries", len(resources))
        return {
            "resourceType": "Bundle",
            "entry": resources,
        }

    except aiohttp.ClientError as e:
        raise FHIRQueryError(f"HTTP error during FHIR query: {e}") from e
