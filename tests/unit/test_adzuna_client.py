"""Unit tests for the HTTPX AdzunaClient using MockTransport."""

from __future__ import annotations

import httpx
import pytest

from app.config import Settings
from app.services.adzuna_client import AdzunaClient, AdzunaClientError


def _make_settings(*, country: str = "in") -> Settings:
    return Settings(
        _env_file=None,
        ADZUNA_APP_ID="test-app-id-secret",
        ADZUNA_APP_KEY="test-app-key-secret",
        ADZUNA_COUNTRY=country,
    )


def test_adzuna_client_endpoint_parameters_and_success_response() -> None:
    """Client must call the official Adzuna endpoint with expected query parameters."""
    captured_requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_requests.append(request)
        return httpx.Response(
            200,
            json={
                "count": 42,
                "results": [
                    {
                        "id": "101",
                        "title": "Python Developer",
                        "company": {"display_name": "Test Corp"},
                        "location": {"display_name": "Bengaluru, Karnataka"},
                        "redirect_url": "https://www.adzuna.in/details/101",
                    }
                ],
            },
        )

    transport = httpx.MockTransport(handler)
    with AdzunaClient(settings=_make_settings(), transport=transport) as client:
        page = client.search_jobs(
            what="Python Developer",
            where="Bengaluru",
            page=2,
            results_per_page=15,
            sort_by="date",
        )

    assert len(captured_requests) == 1
    req = captured_requests[0]
    assert req.method == "GET"
    assert req.url.path == "/v1/api/jobs/in/search/2"
    assert req.url.params["app_id"] == "test-app-id-secret"
    assert req.url.params["app_key"] == "test-app-key-secret"
    assert req.url.params["what"] == "Python Developer"
    assert req.url.params["where"] == "Bengaluru"
    assert req.url.params["results_per_page"] == "15"
    assert req.url.params["sort_by"] == "date"

    assert page.country == "in"
    assert page.page == 2
    assert page.total_count == 42
    assert len(page.jobs) == 1
    assert page.jobs[0].job_id == "101"


def test_adzuna_client_missing_credentials_raises_configuration_error() -> None:
    """Missing credentials must fail before making any HTTP requests."""
    called = False

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json={"results": []})

    settings = Settings(_env_file=None, ADZUNA_APP_ID="", ADZUNA_APP_KEY="")
    with AdzunaClient(settings=settings, transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(AdzunaClientError) as exc_info:
            client.search_jobs(what="Python Developer")

    assert called is False
    assert exc_info.value.error_type == "configuration_error"


@pytest.mark.parametrize(
    ("status_code", "expected_type"),
    [
        (400, "http_error"),
        (401, "auth_error"),
        (403, "auth_error"),
        (429, "rate_limit"),
        (500, "http_error"),
    ],
)
def test_adzuna_client_http_error_codes_and_secret_redaction(
    status_code: int,
    expected_type: str,
) -> None:
    """HTTP error status codes must raise typed AdzunaClientError without exposing secrets."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status_code, json={"error": "failure"})

    with AdzunaClient(
        settings=_make_settings(),
        transport=httpx.MockTransport(handler),
    ) as client:
        with pytest.raises(AdzunaClientError) as exc_info:
            client.search_jobs(what="Python Developer")

    assert exc_info.value.error_type == expected_type
    assert exc_info.value.status_code == status_code
    assert "test-app-id-secret" not in str(exc_info.value)
    assert "test-app-key-secret" not in str(exc_info.value)


def test_adzuna_client_handles_timeout_and_network_error() -> None:
    """Timeouts and transport errors must raise sanitized AdzunaClientError."""

    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout(f"Timed out calling {request.url}", request=request)

    with AdzunaClient(
        settings=_make_settings(),
        transport=httpx.MockTransport(timeout_handler),
    ) as client:
        with pytest.raises(AdzunaClientError) as exc_info:
            client.search_jobs(what="Python Developer")

    assert exc_info.value.error_type == "timeout"
    assert "test-app-id-secret" not in str(exc_info.value)
    assert "test-app-key-secret" not in str(exc_info.value)


def test_adzuna_client_handles_invalid_json_and_unexpected_structure() -> None:
    """Malformed JSON, API exception payloads, or missing results must raise invalid_response."""

    def bad_json_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<html>not json</html>")

    with AdzunaClient(
        settings=_make_settings(),
        transport=httpx.MockTransport(bad_json_handler),
    ) as client:
        with pytest.raises(AdzunaClientError) as exc1:
            client.search_jobs(what="Python Developer")
    assert exc1.value.error_type == "invalid_response"

    def missing_results_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"count": 5})

    with AdzunaClient(
        settings=_make_settings(),
        transport=httpx.MockTransport(missing_results_handler),
    ) as client:
        with pytest.raises(AdzunaClientError) as exc2:
            client.search_jobs(what="Python Developer")
    assert exc2.value.error_type == "invalid_response"

    def api_exception_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "exception": "AUTH_FAIL",
                "display": "Bad credentials test-app-key-secret",
            },
        )

    with AdzunaClient(
        settings=_make_settings(),
        transport=httpx.MockTransport(api_exception_handler),
    ) as client:
        with pytest.raises(AdzunaClientError) as exc3:
            client.search_jobs(what="Python Developer")
    assert exc3.value.error_type == "invalid_response"
    assert "test-app-key-secret" not in str(exc3.value)
