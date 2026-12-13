"""Unit tests for JobSearchService orchestration, pagination, and partial failures."""

from __future__ import annotations

import httpx

from app.config import Settings
from app.models.search_plan import SearchPlan
from app.services.adzuna_client import AdzunaClient
from app.services.job_search import JobSearchService


def _make_settings() -> Settings:
    return Settings(
        _env_file=None,
        ADZUNA_APP_ID="search-app-id",
        ADZUNA_APP_KEY="search-app-key",
        ADZUNA_COUNTRY="in",
    )


def _job_item(job_id: str, title: str, company: str = "Acme") -> dict[str, object]:
    return {
        "id": job_id,
        "title": title,
        "company": {"display_name": company},
        "location": {"display_name": "Bengaluru"},
        "redirect_url": f"https://www.adzuna.in/land/ad/{job_id}",
    }


def test_job_search_service_skips_when_credentials_missing() -> None:
    """Missing credentials must skip search without HTTP calls."""
    settings = Settings(_env_file=None, ADZUNA_APP_ID="", ADZUNA_APP_KEY="")
    plan = SearchPlan(
        primary_job_title="Python Developer",
        locations=["Bengaluru"],
        search_rationale="Single city search.",
    )
    service = JobSearchService(settings=settings)
    summary = service.search(plan)

    assert summary.status == "skipped"
    assert summary.postings == []
    assert summary.queries_executed == []
    assert len(summary.warnings) == 1


def test_job_search_single_query_pagination_and_page_limit() -> None:
    """Pagination must advance pages up to max_pages_per_query and respect total_count."""
    calls: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        page_num = request.url.path.rsplit("/", 1)[-1]
        calls.append((request.url.params.get("what", ""), page_num))
        if page_num == "1":
            return httpx.Response(
                200,
                json={
                    "count": 10,
                    "results": [
                        _job_item("1", "Python Developer"),
                        _job_item("2", "Python Developer"),
                    ],
                },
            )
        if page_num == "2":
            return httpx.Response(
                200,
                json={
                    "count": 10,
                    "results": [
                        _job_item("3", "Python Developer"),
                        _job_item("4", "Python Developer"),
                    ],
                },
            )
        return httpx.Response(
            200,
            json={"count": 10, "results": [_job_item("5", "Python Developer")]},
        )

    plan = SearchPlan(
        primary_job_title="Python Developer",
        locations=["Bengaluru"],
        search_rationale="Paginated single-query test.",
    )
    with AdzunaClient(settings=_make_settings(), transport=httpx.MockTransport(handler)) as client:
        summary = JobSearchService(
            client=client,
            settings=_make_settings(),
            max_pages_per_query=2,
            results_per_page=2,
            max_total_results=20,
        ).search(plan)

    assert calls == [("Python Developer", "1"), ("Python Developer", "2")]
    assert summary.status == "success"
    assert summary.raw_count == 4
    assert summary.deduplicated_count == 4
    assert summary.queries_executed[0].pages_fetched == 2


def test_job_search_alternative_titles_multiple_locations_and_result_cap() -> None:
    """Service should query multiple locations and alternative titles within max_total_results."""
    calls: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        what = request.url.params.get("what", "")
        where = request.url.params.get("where", "")
        calls.append((what, where))
        if where == "Bengaluru" and what == "Python Developer":
            return httpx.Response(
                200,
                json={
                    "count": 2,
                    "results": [
                        _job_item("10", "Python Developer"),
                        _job_item("11", "Python Developer"),
                    ],
                },
            )
        if where == "Hyderabad" and what == "Python Developer":
            return httpx.Response(
                200,
                json={
                    "count": 2,
                    "results": [
                        _job_item("11", "Python Developer"),  # duplicate across locations
                        _job_item("12", "Python Developer"),
                    ],
                },
            )
        return httpx.Response(
            200,
            json={
                "count": 2,
                "results": [
                    _job_item("13", "Python Engineer"),
                    _job_item("14", "Python Engineer"),
                ],
            },
        )

    plan = SearchPlan(
        primary_job_title="Python Developer",
        alternative_job_titles=["Python Engineer"],
        locations=["Bengaluru", "Hyderabad"],
        search_rationale="Multi-location and alt title search.",
    )
    with AdzunaClient(settings=_make_settings(), transport=httpx.MockTransport(handler)) as client:
        summary = JobSearchService(
            client=client,
            settings=_make_settings(),
            max_pages_per_query=1,
            results_per_page=10,
            max_total_results=5,
            max_queries=3,
        ).search(plan)

    assert calls == [
        ("Python Developer", "Bengaluru"),
        ("Python Developer", "Hyderabad"),
        ("Python Engineer", "Bengaluru"),
    ]
    assert summary.status == "success"
    assert summary.raw_count == 5  # capped at max_total_results=5
    assert summary.duplicates_removed == 1
    assert summary.deduplicated_count == 4


def test_job_search_empty_vs_partial_failure_vs_total_failure() -> None:
    """Empty responses, partial failures, and total failures must have distinct statuses."""
    plan = SearchPlan(
        primary_job_title="Python Developer",
        alternative_job_titles=["Python Engineer"],
        locations=["Bengaluru"],
        search_rationale="Failure mode testing.",
    )

    # 1. Empty successful search
    def empty_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"count": 0, "results": []})

    with AdzunaClient(
        settings=_make_settings(), transport=httpx.MockTransport(empty_handler)
    ) as client:
        empty_summary = JobSearchService(client=client, settings=_make_settings()).search(plan)
    assert empty_summary.status == "empty"
    assert empty_summary.errors == []

    # 2. Partial failure: first query succeeds, second fails with 500
    def partial_handler(request: httpx.Request) -> httpx.Response:
        if request.url.params.get("what") == "Python Developer":
            return httpx.Response(200, json={"count": 1, "results": [_job_item("21", "Py Dev")]})
        return httpx.Response(500, json={"error": "upstream error"})

    with AdzunaClient(
        settings=_make_settings(), transport=httpx.MockTransport(partial_handler)
    ) as client:
        partial_summary = JobSearchService(
            client=client,
            settings=_make_settings(),
            max_pages_per_query=1,
        ).search(plan)
    assert partial_summary.status == "partial_failure"
    assert len(partial_summary.postings) == 1
    assert len(partial_summary.errors) == 1
    assert len(partial_summary.warnings) == 1

    # 3. Total API failure
    def fail_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"error": "rate limit"})

    with AdzunaClient(
        settings=_make_settings(), transport=httpx.MockTransport(fail_handler)
    ) as client:
        failed_summary = JobSearchService(
            client=client,
            settings=_make_settings(),
            max_pages_per_query=1,
        ).search(plan)
    assert failed_summary.status == "failed"
    assert failed_summary.postings == []
    assert len(failed_summary.errors) == 2
