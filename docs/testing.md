# Testing & Validation Guide

## Test Suite Organization

- `tests/unit/`
  - `test_config.py`: Central Pydantic settings, defaults (`ADZUNA_COUNTRY="in"`), placeholder handling, and secret masking.
  - `test_app_imports.py`: Credential-free package imports across `app.*` and draft validation.
  - `test_agent_models.py`: Clarification bounds (max 3 questions), option cleaning, `SearchPlan` deduplication.
  - `test_agent_routing_and_llm.py`: Conditional routing, deterministic clarity heuristics, mocked `ChatOpenAI` structured output, and fallback error handling without secret leakage.
  - `test_adzuna_client.py`: `httpx.MockTransport` tests for endpoint path/query params, HTTP 400/401/403/429/500, timeouts, invalid JSON, malformed responses, and credential redaction.
  - `test_job_posting.py`: Adzuna payload normalization, missing company/salary, URL validation, ISO-8601 date parsing, and unexpected values.
  - `test_deduplication.py`: Adzuna ID primary deduplication, normalized fallback keys, preservation of richest records, and distinct-vacancy retention.
  - `test_job_search_service.py`: Pagination, `max_pages_per_query`, `max_total_results`, multi-location/alternative-title search, empty vs partial failure vs total failure.
  - `test_market_analysis.py`: Currency isolation, confirmed vs predicted salary separation, incomplete ranges, skill deduplication per posting, demand distributions, and small-sample warnings.
  - `test_report_generator.py`: 13-section Markdown/JSON generation, deterministic fallback, mocked OpenAI narrative synthesis, numeric consistency, path traversal guards.
  - `test_persistence.py`: SQLite save/upsert deduplication by `thread_id`, retrieval, status updates, report listing, and corrupted JSON resilience.
- `tests/integration/`
  - `test_langgraph_workflow.py`: Graph compilation, clear requests, ambiguous interrupt/resume loop, max clarification rounds, invalid resume handling.
  - `test_agent_job_retrieval.py`: Mocked Adzuna retrieval inside the compiled LangGraph graph.
  - `test_end_to_end_pipeline.py`: Full mocked end-to-end pipeline from intake through clarification, retrieval, market analysis, 13-section report generation, and SQLite persistence.
  - `test_streamlit_app.py`: Headless `AppTest` verification for Dashboard, navigation, hiring-request submission, interactive Clarification Interface resume, Market Intelligence, Reports, and secret-safe Settings.

## Commands

```powershell
.\.venv\Scripts\python.exe -m pytest -W error
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
```

All automated tests run completely offline using `httpx.MockTransport`, `MagicMock`, and `streamlit.testing.v1.AppTest`. No live OpenAI or Adzuna credentials are required.
