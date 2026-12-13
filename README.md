# Talent Market Scout Agent

An enterprise talent market intelligence platform built for the **Joveo AI Enablement Intern** technical assessment. The application accepts hiring requests, resolves role or location ambiguity through a LangGraph Human-in-the-Loop workflow, retrieves live vacancies via the Adzuna Jobs API, runs deterministic salary/skill/demand intelligence analyses, exports 13-section Markdown and JSON reports, and persists research history in SQLite.

---

## 1. Project Overview

Hiring managers and talent acquisition teams frequently start market scoping with underspecified inputs (such as *"Engineer in Texas"* or *"Data Professional in Bangalore"*). Running raw job-board queries on vague prompts yields noisy vacancy counts and distorted compensation benchmarks.

**Talent Market Scout** solves this with a stateful LangGraph agent that validates and clarifies ambiguous hiring requests before building a structured `SearchPlan`, querying Adzuna within bounded limits, deduplicating vacancies, analyzing market supply and compensation rigorously, and delivering stakeholder-ready intelligence inside an enterprise Streamlit interface.

---

## 2. Problem Statement

- Ambiguous hiring intakes lead to inaccurate market sizing and wasted API calls.
- Raw job-board responses contain duplicate ads, missing salaries, algorithmically predicted compensation mixed with confirmed offers, and truncated descriptions.
- Standard chatbot wrappers hide execution state, invent missing statistics, or fail abruptly when API credentials are absent.

---

## 3. Solution Architecture

The codebase separates presentation, agent orchestration, models, external connectors, analytics, reporting, and persistence into independent modules:

- **Streamlit Enterprise UI (`app/main.py`, `app/ui/`)** — Enterprise Intelligence Light Theme (`#17243A` navy sidebar, `#4356A6` indigo accent, `#F5F6F8` workspace, `Inter` typography).
- **LangGraph Agent (`app/agent/`)** — Typed `AgentState`, `InMemorySaver` checkpointing, `interrupt()` / `Command(resume=...)` clarification, bounded retries, and OpenAI structured output with deterministic fallbacks.
- **Domain Contracts (`app/models/`)** — Pydantic v2 schemas for requests, clarification payloads, search plans, normalized job postings, market analysis metrics, reports, and persistence records.
- **Services (`app/services/`)** — HTTPX Adzuna client, deterministic deduplication, bounded search orchestrator, salary/skill/demand analyzers, Markdown/JSON report generator, and SQLite `ResearchRepository`.

For a deeper breakdown, see [docs/architecture.md](docs/architecture.md).

---

## 4. Technology Stack

- **Runtime:** Python 3.11+ (verified on Python 3.12.4)
- **Web Interface:** Streamlit
- **Agent Orchestration:** LangGraph (`StateGraph`, `InMemorySaver`, `interrupt`, `Command`)
- **LLM Integration:** LangChain, `langchain-openai`, OpenAI API (`ChatOpenAI.with_structured_output`)
- **Job Market API:** Adzuna Jobs API over `httpx`
- **Validation & Config:** Pydantic v2, `pydantic-settings`, `python-dotenv`
- **Persistence:** Python standard-library `sqlite3`
- **Testing & Quality:** Pytest, `streamlit.testing.v1.AppTest`, `httpx.MockTransport`, Ruff

---

## 5. Architecture Diagram

```mermaid
flowchart LR
    UI[Streamlit Enterprise UI] --> Runner[Agent Runner & Checkpoint Manager]
    Runner --> Graph[LangGraph StateGraph + InMemorySaver]
    Graph --> LLM[OpenAI Structured Output / Deterministic Fallback]
    Graph --> Search[JobSearchService + AdzunaClient + Deduplication]
    Search --> Adzuna[(Adzuna Jobs API)]
    Graph --> Analysis[Salary, Skill & Demand Analyzers]
    Analysis --> Report[Markdown & JSON Report Generator]
    UI --> Repo[(SQLite ResearchRepository)]
    Runner --> Repo
    Report --> Exports[(reports/*.md & *.json)]
```

---

## 6. Agent Workflow Explanation

1. **`intake_request`** — Validates and normalizes the `HiringRequestDraft`.
2. **`assess_request_clarity`** — Evaluates whether role and location are specific enough using `ChatOpenAI` structured output (when `OPENAI_API_KEY` is configured) or deterministic heuristics.
3. **`clarify_request`** — Invoked conditionally when ambiguous; pauses via `interrupt()` and returns targeted questions (up to 3 per round).
4. **`plan_search`** — Builds a structured `SearchPlan` containing primary title, alternative titles, locations, keywords, and rationale.
5. **`retrieve_jobs`** — Executes bounded paginated Adzuna queries and deterministic deduplication (or skips gracefully when Adzuna keys are unset).
6. **`analyze_market`** — Computes salary statistics, technical skill rankings, and demand distributions with reliability indicators.
7. **`generate_report`** — Synthesizes a 13-section `MarketReport` and saves `.md` and `.json` artifacts under `reports/`.

See [docs/agent_workflow.md](docs/agent_workflow.md) for the complete state transition diagram.

---

## 7. Human-in-the-Loop Implementation

- Ambiguous requests pause inside `clarify_request` via `langgraph.types.interrupt(payload)` with checkpoint state preserved under a unique `thread_id` in `InMemorySaver`.
- The Streamlit **New Market Research** page detects `status == "interrupted"` and renders the **Clarification Interface** showing the original request, reasoning, and dynamic choice/text inputs.
- Submitting answers invokes `resume_research_workflow(thread_id, answers)` using `Command(resume=answers)` on the **exact same `thread_id`**, updating `request`, saving `user_answers`, and reassessing clarity before planning.
- `max_clarification_rounds` (default `2`) prevents infinite clarification loops and appends explicit warnings if ambiguity remains.

---

## 8. Adzuna API Integration

- Endpoint: `GET https://api.adzuna.com/v1/api/jobs/{country}/search/{page}`
- Query parameters: `app_id`, `app_key`, `results_per_page`, `what`, `where`, and `sort_by` (`relevance`, `date`, `salary`).
- Default country: `in` (configurable via `ADZUNA_COUNTRY`).
- Safety controls: explicit `15s` timeout, page/query/result caps (`max_queries=4`, `max_pages_per_query=2`, `max_total_results=100`), partial-failure retention, empty-vs-failed distinction, and strict credential redaction in exceptions.

---

## 9. Market Intelligence Methodology

- **Salary Analysis (`app/services/salary_analysis.py`):** Groups strictly by currency and prediction status (`salary_is_predicted`), never combining different currencies or mixing predicted estimates into confirmed benchmarks. Handles single-bound ranges and flags small samples.
- **Skill Extraction (`app/services/skill_extraction.py`):** Uses deterministic regex-boundary taxonomy matching across 7 categories, normalizing aliases and deduplicating skills per posting so repeated mentions do not inflate posting-level demand percentages.
- **Demand Analysis (`app/services/demand_analysis.py`):** Computes observed frequencies for titles, title patterns, locations, seniority cues, work-mode cues, and named employers while counting undisclosed values explicitly.
- **Reliability (`app/services/market_analysis.py`):** Reports sample size, core-field coverage percentage, missing-data counts, warnings, and evidence confidence (`insufficient`, `low`, `moderate`, `high`).

---

## 10. Project Structure

```text
Talent-market-scout/
├── .streamlit/config.toml
├── app/
│   ├── __init__.py
│   ├── main.py
│   ├── config.py
│   ├── agent/
│   │   ├── __init__.py
│   │   ├── graph.py
│   │   ├── llm.py
│   │   ├── nodes.py
│   │   ├── routing.py
│   │   ├── runner.py
│   │   └── state.py
│   ├── models/
│   │   ├── __init__.py
│   │   ├── agent_result.py
│   │   ├── clarification.py
│   │   ├── hiring_request.py
│   │   ├── job_posting.py
│   │   ├── market_analysis.py
│   │   ├── market_report.py
│   │   ├── research_record.py
│   │   └── search_plan.py
│   ├── services/
│   │   ├── __init__.py
│   │   ├── adzuna_client.py
│   │   ├── deduplication.py
│   │   ├── demand_analysis.py
│   │   ├── job_search.py
│   │   ├── market_analysis.py
│   │   ├── persistence.py
│   │   ├── report_generator.py
│   │   ├── salary_analysis.py
│   │   └── skill_extraction.py
│   ├── tools/__init__.py
│   └── ui/
│       ├── __init__.py
│       ├── components.py
│       └── pages.py
├── docs/
│   ├── agent_workflow.md
│   ├── architecture.md
│   └── testing.md
├── samples/
│   ├── ambiguous_request/
│   └── clear_request/
├── tests/
│   ├── unit/
│   └── integration/
├── .env.example
├── .gitignore
├── pyproject.toml
├── requirements.txt
└── README.md
```

---

## 11. Installation Instructions

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

On macOS/Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

---

## 12. Environment Configuration

Copy `.env.example` to `.env` in the repository root and set your credentials locally (`.env` is gitignored and must never be committed):

```env
OPENAI_API_KEY=your_openai_api_key_here
OPENAI_MODEL=gpt-4o-mini

ADZUNA_APP_ID=your_adzuna_app_id_here
ADZUNA_APP_KEY=your_adzuna_app_key_here
ADZUNA_COUNTRY=in
```

---

## 13. Running the Application

```powershell
streamlit run app/main.py
```

---

## 14. Running Tests

```powershell
python -m pytest -W error
python -m ruff check .
python -m ruff format --check .
```

See [docs/testing.md](docs/testing.md) for detailed test coverage.

---

## 15. API Configuration

- **OpenAI API:** Optional for local testing. When `OPENAI_API_KEY` is configured, powers `assess_request_clarity` structured output and narrative synthesis in `generate_market_report`. When absent, deterministic fallbacks operate offline.
- **Adzuna Jobs API:** Optional for startup and UI navigation. Required for live vacancy retrieval (`ADZUNA_APP_ID` and `ADZUNA_APP_KEY`). When absent, the workflow skips retrieval cleanly with explicit warnings.

---

## 16. Sample Workflow

Representative input fixtures (clearly marked as non-live sample data) are available in:
- `samples/clear_request/` (`python_developer_bangalore.json`, `senior_java_backend_hyderabad.json`)
- `samples/ambiguous_request/` (`engineer_texas.json`, `data_professional_bangalore.json`)

**End-to-end flow:**
1. Open **New Market Research** and submit `"Engineer"` in `"Texas"`.
2. LangGraph pauses at round 1 and displays targeted clarification inputs (`job_title` and `location`).
3. Provide `"Python Backend Engineer"` and `"Austin, TX"`, then click **Submit Clarifications & Resume**.
4. The workflow resumes the same `thread_id`, builds the `SearchPlan`, queries Adzuna (or skips cleanly if unconfigured), runs market analysis, exports `.md` and `.json` reports, and saves the run to SQLite (`data/talent_market_scout.db`).
5. Inspect charts/tables on **Market Intelligence** and download exports on **Reports**.

---

## 17. Known Limitations

- **In-memory LangGraph checkpointer:** `InMemorySaver` stores active interrupt checkpoints for the running server process; restarting the server clears paused in-memory checkpoints while completed runs remain persisted in SQLite.
- **Adzuna snippet coverage:** Adzuna search listings frequently return truncated descriptions and omit employer-confirmed salaries on a portion of vacancies, which directly constrains skill extraction and salary sample sizes.
- **Deterministic skill taxonomy:** Skill matching relies on curated regex rules rather than unconstrained LLM extraction to ensure reproducibility and zero skill fabrication.
- **Offline test verification:** Automated validation mocks HTTPX and OpenAI calls unless live credentials are supplied locally.
