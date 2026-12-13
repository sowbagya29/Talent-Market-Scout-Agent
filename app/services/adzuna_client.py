"""HTTPX client for the official Adzuna Jobs API search endpoint."""

from __future__ import annotations

from types import TracebackType
from typing import Any, Literal

import httpx

from app.config import Settings, get_settings
from app.models.job_posting import AdzunaSearchPageResponse, JobPosting, SortOrder

ADZUNA_BASE_URL = "https://api.adzuna.com/v1/api"
_VALID_SORT_ORDERS: frozenset[str] = frozenset({"relevance", "date", "salary"})

AdzunaErrorType = Literal[
    "configuration_error",
    "auth_error",
    "rate_limit",
    "http_error",
    "timeout",
    "network_error",
    "invalid_response",
    "validation_error",
]


class AdzunaClientError(Exception):
    """Typed exception raised by AdzunaClient without exposing credentials."""

    def __init__(
        self,
        message: str,
        *,
        error_type: AdzunaErrorType,
        status_code: int | None = None,
    ) -> None:
        super().__init__(message)
        self.error_type = error_type
        self.status_code = status_code


class AdzunaClient:
    """Reusable synchronous HTTPX client for querying the Adzuna Jobs API."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        base_url: str = ADZUNA_BASE_URL,
        timeout_seconds: float = 15.0,
        transport: httpx.BaseTransport | None = None,
        http_client: httpx.Client | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._base_url = base_url.rstrip("/")
        self._timeout_seconds = timeout_seconds
        self._owns_client = http_client is None
        if http_client is not None:
            self._client = http_client
        else:
            client_kwargs: dict[str, Any] = {"timeout": timeout_seconds}
            if transport is not None:
                client_kwargs["transport"] = transport
            self._client = httpx.Client(**client_kwargs)

    def __enter__(self) -> AdzunaClient:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        self.close()

    def close(self) -> None:
        """Close the underlying HTTPX client if owned by this instance."""
        if self._owns_client:
            self._client.close()

    def _sanitize_text(self, text: str) -> str:
        """Strip configured Adzuna credentials from any error message."""
        sanitized = text
        if self._settings.adzuna_app_id:
            sanitized = sanitized.replace(self._settings.adzuna_app_id, "[REDACTED]")
        if self._settings.adzuna_app_key:
            secret_key = self._settings.adzuna_app_key.get_secret_value()
            if secret_key:
                sanitized = sanitized.replace(secret_key, "[REDACTED]")
        return sanitized

    def _validate_configuration(self) -> tuple[str, str]:
        """Validate that Adzuna credentials are configured before issuing a request."""
        if not self._settings.is_adzuna_configured or self._settings.adzuna_app_key is None:
            raise AdzunaClientError(
                "Adzuna credentials (ADZUNA_APP_ID and ADZUNA_APP_KEY) are not configured.",
                error_type="configuration_error",
            )
        app_id = (self._settings.adzuna_app_id or "").strip()
        app_key = self._settings.adzuna_app_key.get_secret_value().strip()
        return app_id, app_key

    def search_jobs(
        self,
        *,
        what: str | None = None,
        where: str | None = None,
        country: str | None = None,
        page: int = 1,
        results_per_page: int = 20,
        sort_by: SortOrder | None = "relevance",
    ) -> AdzunaSearchPageResponse:
        """Query the Adzuna Jobs search endpoint and return normalized JobPosting records."""
        app_id, app_key = self._validate_configuration()

        target_country = (country or self._settings.adzuna_country or "in").strip().lower()
        if not target_country or len(target_country) != 2 or not target_country.isalpha():
            raise AdzunaClientError(
                f"Invalid Adzuna country code: {target_country!r}. Expected a 2-letter ISO code.",
                error_type="validation_error",
            )

        if page < 1:
            raise AdzunaClientError(
                "Adzuna page number must be >= 1.",
                error_type="validation_error",
            )
        if results_per_page < 1 or results_per_page > 50:
            raise AdzunaClientError(
                "Adzuna results_per_page must be between 1 and 50.",
                error_type="validation_error",
            )
        if sort_by is not None and sort_by not in _VALID_SORT_ORDERS:
            raise AdzunaClientError(
                f"Unsupported Adzuna sort_by value: {sort_by!r}.",
                error_type="validation_error",
            )

        endpoint = f"{self._base_url}/jobs/{target_country}/search/{page}"
        params: dict[str, str | int] = {
            "app_id": app_id,
            "app_key": app_key,
            "results_per_page": results_per_page,
        }
        if what and what.strip():
            params["what"] = what.strip()
        if where and where.strip():
            params["where"] = where.strip()
        if sort_by:
            params["sort_by"] = sort_by

        try:
            response = self._client.get(
                endpoint,
                params=params,
                headers={"Accept": "application/json"},
            )
        except httpx.TimeoutException as exc:
            raise AdzunaClientError(
                f"Adzuna API request timed out after {self._timeout_seconds}s "
                f"({type(exc).__name__}).",
                error_type="timeout",
            ) from exc
        except httpx.RequestError as exc:
            raise AdzunaClientError(
                f"Adzuna API network error occurred ({type(exc).__name__}).",
                error_type="network_error",
            ) from exc

        status_code = response.status_code
        if status_code in {401, 403}:
            raise AdzunaClientError(
                f"Adzuna API authentication failed with HTTP {status_code}.",
                error_type="auth_error",
                status_code=status_code,
            )
        if status_code == 429:
            raise AdzunaClientError(
                "Adzuna API rate limit exceeded (HTTP 429).",
                error_type="rate_limit",
                status_code=status_code,
            )
        if status_code >= 400:
            raise AdzunaClientError(
                f"Adzuna API returned HTTP {status_code}.",
                error_type="http_error",
                status_code=status_code,
            )

        try:
            payload = response.json()
        except ValueError as exc:
            raise AdzunaClientError(
                "Adzuna API returned invalid JSON.",
                error_type="invalid_response",
                status_code=status_code,
            ) from exc

        if not isinstance(payload, dict):
            raise AdzunaClientError(
                "Unexpected Adzuna API response type: expected a JSON object.",
                error_type="invalid_response",
                status_code=status_code,
            )

        if "exception" in payload or ("error" in payload and "results" not in payload):
            api_msg = self._sanitize_text(str(payload.get("display") or payload.get("error") or ""))
            detail = f": {api_msg}" if api_msg else "."
            raise AdzunaClientError(
                f"Adzuna API returned an error response{detail}",
                error_type="invalid_response",
                status_code=status_code,
            )

        raw_results = payload.get("results")
        if not isinstance(raw_results, list):
            raise AdzunaClientError(
                "Unexpected Adzuna API response structure: missing 'results' list.",
                error_type="invalid_response",
                status_code=status_code,
            )

        raw_count = payload.get("count", len(raw_results))
        try:
            total_count = max(0, int(raw_count))
        except (TypeError, ValueError):
            total_count = len(raw_results)

        jobs: list[JobPosting] = []
        for item in raw_results:
            normalized = JobPosting.from_adzuna_result(item, country=target_country)
            if normalized is not None:
                jobs.append(normalized)

        return AdzunaSearchPageResponse(
            country=target_country,
            page=page,
            results_per_page=results_per_page,
            total_count=total_count,
            raw_result_count=len(raw_results),
            jobs=jobs,
        )
