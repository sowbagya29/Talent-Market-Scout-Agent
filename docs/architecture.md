# Architecture Overview

Talent Market Scout follows a layered Python architecture separating presentation, agent orchestration, domain models, external integrations, analytics, reporting, and local persistence.

## System Layers

1. **Presentation Layer (`app/main.py`, `app/ui/`)**
   - Streamlit multi-view shell adhering to the **Enterprise Intelligence — Light Theme** palette (`#17243A` navy sidebar, `#4356A6` indigo accent, `#F5F6F8` background, `#FFFFFF` surfaces, `Inter` typography).
   - Six views: `Dashboard`, `New Market Research`, `Research History`, `Market Intelligence`, `Reports`, and `Settings`.
   - Zero business logic or raw API calls inside UI components.

2. **Agent Orchestration Layer (`app/agent/`)**
   - `state.py`: Typed `AgentState` (`TypedDict`) shared across nodes and checkpointed.
   - `llm.py`: `ChatOpenAI.with_structured_output(ClarificationAssessment)` when `OPENAI_API_KEY` is configured, paired with a deterministic rule-based evaluator when unconfigured or on API failure.
   - `nodes.py`: `intake_request`, `assess_request_clarity`, `clarify_request` (via `interrupt()`), `plan_search`, `retrieve_jobs`, `analyze_market_node`, and `generate_report_node`.
   - `routing.py`: Pure conditional routing functions preventing infinite clarification loops and isolating downstream failures.
   - `graph.py`: Compiles `StateGraph(AgentState)` with `InMemorySaver` and `JsonPlusSerializer(allowed_msgpack_modules=...)`.
   - `runner.py`: Streamlit-independent `start_research_workflow` and `resume_research_workflow` helpers returning `AgentExecutionResult`.

3. **Domain Models (`app/models/`)**
   - Pydantic v2 schemas for hiring requests, clarification interrupts, search plans, normalized Adzuna job postings, market analyses, 13-section market reports, and SQLite records.

4. **Services & Data Layer (`app/services/`)**
   - `adzuna_client.py`: Synchronous `httpx.Client` wrapper for `GET https://api.adzuna.com/v1/api/jobs/{country}/search/{page}` with explicit timeouts, typed error mapping, and secret redaction.
   - `deduplication.py`: Deterministic deduplication by Adzuna `job_id` or normalized `(title, company, location, redirect_url)` fallback, retaining the most complete record.
   - `job_search.py`: Bounded multi-query/multi-page orchestrator with partial-failure retention.
   - `salary_analysis.py`, `skill_extraction.py`, `demand_analysis.py`, `market_analysis.py`: Deterministic statistical and regex-taxonomy analytics with reliability indicators.
   - `report_generator.py`: 13-section Markdown + JSON report builder with OpenAI narrative synthesis and deterministic fallback, exported safely inside `reports/`.
   - `persistence.py`: SQLite `ResearchRepository` storing runs keyed uniquely by `thread_id`.
