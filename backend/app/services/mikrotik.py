import logging

import httpx

from app.config import Settings

logger = logging.getLogger(__name__)


class MikroTikService:
    """Minimal RouterOS REST client used for connectivity checks."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    @property
    def _base_url(self) -> str:
        scheme = "https" if self._settings.mikrotik_use_ssl else "http"
        return f"{scheme}://{self._settings.mikrotik_host}:{self._settings.mikrotik_port}"

    async def check_connection(self) -> bool:
        timeout = httpx.Timeout(connect=3.0, read=3.0, write=3.0, pool=3.0)
        try:
            async with httpx.AsyncClient(
                base_url=self._base_url,
                auth=(
                    self._settings.mikrotik_username,
                    self._settings.mikrotik_password,
                ),
                timeout=timeout,
                verify=self._settings.mikrotik_verify_ssl,
            ) as client:
                response = await client.get("/rest/system/resource")
                response.raise_for_status()
                return True
        except (httpx.HTTPError, OSError):
            logger.info("MikroTik connectivity check failed")
            return False

