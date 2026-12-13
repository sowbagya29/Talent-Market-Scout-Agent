"""Job search orchestration service consuming a validated SearchPlan."""

from __future__ import annotations

import re

from app.config import Settings, get_settings
from app.models.job_posting import (
    JobPosting,
    JobSearchSummary,
    SearchExecutionStatus,
    SearchQueryMetadata,
    SortOrder,
)
from app.models.search_plan import SearchPlan
from app.services.adzuna_client import AdzunaClient, AdzunaClientError
from app.services.deduplication import deduplicate_postings


def _clean_location_for_adzuna(location: str) -> str | None:
    """Strip synthetic markers such as '(Remote)' before sending 'where' to Adzuna."""
    cleaned = re.sub(r"\(\s*remote\s*\)", "", location, flags=re.IGNORECASE).strip()
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip(" ,")
    if not cleaned or cleaned.lower() == "remote":
        return None
    return cleaned


def _dedupe_planned_locations(locations: list[str]) -> list[str | None]:
    """Build non-redundant Adzuna 'where' values while preserving distinct cities/regions."""
    raw_cleaned: list[str] = []
    for loc in locations:
        cleaned = _clean_location_for_adzuna(loc)
        if cleaned:
            raw_cleaned.append(cleaned)

    if not raw_cleaned:
        return [None]

    selected: list[str] = []
    for candidate in raw_cleaned:
        cand_lower = candidate.lower()
        is_prefix_of_existing = any(
            existing.lower() == cand_lower or existing.lower().startswith(f"{cand_lower},")
            for existing in selected
        )
        if not is_prefix_of_existing:
            selected.append(candidate)

    return selected  # type: ignore[return-value]


def _build_query_specs(
    plan: SearchPlan,
    *,
    max_queries: int,
) -> list[tuple[str, str | None]]:
    """Build ordered, deduplicated (what, where) pairs from a SearchPlan."""
    titles: list[str] = [plan.primary_job_title]
    seen_titles: set[str] = {plan.primary_job_title.strip().lower()}
    for alt in plan.alternative_job_titles:
        cleaned = alt.strip()
        if cleaned and cleaned.lower() not in seen_titles:
            seen_titles.add(cleaned.lower())
            titles.append(cleaned)

    locations = _dedupe_planned_locations(plan.locations)
    primary_location = locations[0]

    specs: list[tuple[str, str | None]] = []
    seen_specs: set[tuple[str, str]] = set()

    def _add_spec(title: str, loc: str | None) -> None:
        what = title
        if plan.work_mode and plan.work_mode.lower() == "remote" and "remote" not in what.lower():
            what = f"{what} remote"
        key = (what.lower(), (loc or "").lower())
        if key not in seen_specs:
            seen_specs.add(key)
            specs.append((what, loc))

    # Prioritize primary job title across planned locations, then alternative titles on primary loc.
    for loc in locations:
        _add_spec(titles[0], loc)
        if len(specs) >= max_queries:
            return specs[:max_queries]

    for alt_title in titles[1:]:
        _add_spec(alt_title, primary_location)
        if len(specs) >= max_queries:
            return specs[:max_queries]

    return specs[:max_queries]


class JobSearchService:
    """Service coordinating paginated Adzuna searches and deduplication for a SearchPlan."""

    def __init__(
        self,
        *,
        client: AdzunaClient | None = None,
        settings: Settings | None = None,
        max_pages_per_query: int = 2,
        results_per_page: int = 20,
        max_total_results: int = 100,
        max_queries: int = 4,
        sort_by: SortOrder = "relevance",
    ) -> None:
        if max_pages_per_query < 1:
            raise ValueError("max_pages_per_query must be >= 1.")
        if results_per_page < 1 or results_per_page > 50:
            raise ValueError("results_per_page must be between 1 and 50.")
        if max_total_results < 1:
            raise ValueError("max_total_results must be >= 1.")
        if max_queries < 1:
            raise ValueError("max_queries must be >= 1.")

        self._client = client
        self._settings = settings or get_settings()
        self._max_pages_per_query = max_pages_per_query
        self._results_per_page = results_per_page
        self._max_total_results = max_total_results
        self._max_queries = max_queries
        self._sort_by: SortOrder = sort_by

    def search(self, plan: SearchPlan, *, country: str | None = None) -> JobSearchSummary:
        """Execute bounded, deduplicated Adzuna searches for a validated SearchPlan."""
        if not self._settings.is_adzuna_configured and self._client is None:
            return JobSearchSummary(
                status="skipped",
                warnings=[
                    "Adzuna credentials (ADZUNA_APP_ID, ADZUNA_APP_KEY) are not configured; "
                    "skipped job retrieval."
                ],
            )

        target_country = (country or self._settings.adzuna_country or "in").strip().lower()
        query_specs = _build_query_specs(plan, max_queries=self._max_queries)

        if self._client is not None:
            return self._execute_queries(self._client, query_specs, target_country)

        with AdzunaClient(settings=self._settings) as owned_client:
            return self._execute_queries(owned_client, query_specs, target_country)

    def _execute_queries(
        self,
        client: AdzunaClient,
        query_specs: list[tuple[str, str | None]],
        country: str,
    ) -> JobSearchSummary:
        """Run paginated queries within configured caps and handle partial failures."""
        raw_postings: list[JobPosting] = []
        queries_executed: list[SearchQueryMetadata] = []
        errors: list[str] = []
        warnings: list[str] = []

        for what_query, where_loc in query_specs:
            if len(raw_postings) >= self._max_total_results:
                warnings.append(
                    f"Reached max_total_results cap ({self._max_total_results}); "
                    "stopped remaining queries."
                )
                break

            pages_requested = 0
            pages_fetched = 0
            query_results_count = 0
            query_error: str | None = None

            for page in range(1, self._max_pages_per_query + 1):
                if len(raw_postings) >= self._max_total_results:
                    break

                pages_requested += 1
                try:
                    page_resp = client.search_jobs(
                        what=what_query,
                        where=where_loc,
                        country=country,
                        page=page,
                        results_per_page=self._results_per_page,
                        sort_by=self._sort_by,
                    )
                except AdzunaClientError as exc:
                    loc_label = where_loc or "any"
                    query_error = (
                        f"Query '{what_query}' (location='{loc_label}', page={page}): {exc}"
                    )
                    errors.append(query_error)
                    break

                pages_fetched += 1
                remaining = self._max_total_results - len(raw_postings)
                accepted_jobs = page_resp.jobs[:remaining]
                raw_postings.extend(accepted_jobs)
                query_results_count += len(accepted_jobs)

                if len(raw_postings) >= self._max_total_results:
                    break
                if page_resp.raw_result_count < self._results_per_page or not page_resp.jobs:
                    break
                if query_results_count >= page_resp.total_count:
                    break

            if query_error is not None:
                q_status = "partial_failure" if pages_fetched > 0 else "failed"
            elif query_results_count == 0:
                q_status = "empty"
            else:
                q_status = "success"

            queries_executed.append(
                SearchQueryMetadata(
                    query=what_query,
                    location=where_loc,
                    country=country,
                    pages_requested=pages_requested,
                    pages_fetched=pages_fetched,
                    results_received=query_results_count,
                    status=q_status,
                    error=query_error,
                )
            )

        deduped_postings, duplicates_removed = deduplicate_postings(raw_postings)

        overall_status: SearchExecutionStatus
        if not queries_executed:
            overall_status = "empty"
        elif all(meta.status == "failed" for meta in queries_executed):
            overall_status = "failed"
        elif any(meta.status in {"failed", "partial_failure"} for meta in queries_executed):
            overall_status = "partial_failure"
            warnings.append(
                "One or more Adzuna queries failed; retained results from successful queries."
            )
        elif not deduped_postings:
            overall_status = "empty"
        else:
            overall_status = "success"

        return JobSearchSummary(
            postings=deduped_postings,
            raw_count=len(raw_postings),
            deduplicated_count=len(deduped_postings),
            duplicates_removed=duplicates_removed,
            queries_executed=queries_executed,
            status=overall_status,
            errors=errors,
            warnings=warnings,
        )


def search_jobs_for_plan(
    plan: SearchPlan,
    *,
    settings: Settings | None = None,
    client: AdzunaClient | None = None,
    country: str | None = None,
    max_pages_per_query: int = 2,
    results_per_page: int = 20,
    max_total_results: int = 100,
    max_queries: int = 4,
    sort_by: SortOrder = "relevance",
) -> JobSearchSummary:
    """Convenience wrapper to run JobSearchService for a validated SearchPlan."""
    service = JobSearchService(
        client=client,
        settings=settings,
        max_pages_per_query=max_pages_per_query,
        results_per_page=results_per_page,
        max_total_results=max_total_results,
        max_queries=max_queries,
        sort_by=sort_by,
    )
    return service.search(plan, country=country)
