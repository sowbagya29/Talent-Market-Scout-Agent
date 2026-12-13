# Talent Market Scout Agent

**Joveo AI Enablement Engineer Technical Assessment**

- **GitHub Repository:** https://github.com/sowbagya29/Talent-Market-Scout-Agent
- **Live Application:** https://talent-market-scout-agent-8k92ths7s8m2ss8zytjkuf.streamlit.app/
- **Technical Write-Up:** [docs/technical_writeup.md](docs/technical_writeup.md)

**Talent Market Scout Agent** is an enterprise talent market intelligence application built with Streamlit, LangGraph, OpenAI, and the Adzuna Jobs API. It intakes hiring requests, resolves role or geography ambiguity through a stateful Human-in-the-Loop clarification workflow (`interrupt()` / `Command(resume=...)`), retrieves and deduplicates live vacancies from Adzuna, runs deterministic salary, skill, and demand analyses, exports 13-section Markdown and JSON reports, and persists research runs in SQLite.

---

## Live Demo

- **Deployed Streamlit Application:** https://talent-market-scout-agent-8k92ths7s8m2ss8zytjkuf.streamlit.app/

---

## 1. Project Overview

Hiring managers and talent acquisition teams frequently initiate market scoping with underspecified inputs such as *"Engineer in Texas"* or *"Data Professional in Bangalore"*. Querying job boards directly on broad prompts produces noisy vacancy counts and unreliable compensation benchmarks.

**Talent Market Scout** uses a typed LangGraph `StateGraph` to validate and clarify ambiguous requests before planning bounded Adzuna searches, deduplicating postings, computing evidence-backed analytics, and generating structured executive reports inside an Enterprise Intelligence Light Theme Streamlit workspace.

---

## 2. Problem Statement

- Ambiguous hiring intakes distort market sizing and waste external API calls.
- Raw job-board feeds contain duplicate listings, missing compensation figures, algorithmically predicted salaries mixed with confirmed offers, and truncated job descriptions.
- Typical stateless chat wrappers obscure workflow progress, fabricate missing statistics, or fail abruptly when API keys are absent.

---

## 3. Solution Architecture

The repository separates presentation, agent orchestration, domain contracts, external API connectors, analytics, reporting, and storage into modular packages:

- **Streamlit Enterprise UI (`app/main.py`, `app/ui/`)** — Enterprise Intelligence Light Theme (`#17243A` navy sidebar, `#4356A6` indigo accent, `#F5F6F8` workspace, `Inter` typography).
- **LangGraph Agent (`app/agent/`)** — Typed `AgentState`, `InMemorySaver` checkpointing, `interrupt()` / `Command(resume=...)` clarification, bounded retries, and OpenAI structured output with deterministic fallback.
- **Domain Models (`app/models/`)** — Pydantic v2 schemas for hiring requests, clarification payloads, search plans, normalized job postings, market analyses, 13-section reports, and SQLite records.
- **Services (`app/services/`)** — HTTPX Adzuna client, deterministic deduplication, bounded search orchestrator, salary/skill/demand analyzers, Markdown/JSON report generator, and SQLite `ResearchRepository`.

For module-level details, see [docs/architecture.md](docs/architecture.md) and [docs/technical_writeup.md](docs/technical_writeup.md).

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
flowchart TD
    UI[Streamlit UI] --> Intake[Intake Request]
    Intake --> Clarity[Assess Request Clarity]
    Clarity --> Decision{Clarity Decision}
    Decision -->|Ambiguous| Interrupt["Clarification using interrupt()"]
    Interrupt --> Answers[User Answers]
    Answers --> Resume["Resume using Command(resume)"]
    Resume --> Clarity
    Decision -->|Clear or Max Rounds Reached| Plan[Search Planning]
    Plan --> Retrieve[Adzuna Job Retrieval]
    Retrieve --> Dedupe[Deduplication]
    Dedupe --> Analysis[Market Analysis]
    Analysis --> Report[Report Generation]
    Report --> Persist[(SQLite Persistence)]
    Persist --> UI
```

---

## 6. Agent Workflow

1. **`intake_request`** — Validates and normalizes the `HiringRequestDraft`.
2. **`assess_request_clarity`** — Evaluates whether role and location are sufficiently specific using `ChatOpenAI` structured output (when `OPENAI_API_KEY` is configured) or deterministic heuristics.
3. **`clarify_request`** — Runs when ambiguity is detected within round limits; pauses execution with `interrupt()` and surfaces up to 3 targeted clarification questions.
4. **`plan_search`** — Builds a structured `SearchPlan` containing primary title, alternative titles, locations, keywords, and rationale.
5. **`retrieve_jobs`** — Executes bounded paginated Adzuna queries and deterministic deduplication (or skips safely when Adzuna credentials are unconfigured).
6. **`analyze_market`** — Computes salary statistics, technical skill rankings, and demand distributions with sample reliability metadata.
7. **`generate_report`** — Generates a 13-section `MarketReport` in Markdown and JSON, persisted alongside the run in SQLite.

See [docs/agent_workflow.md](docs/agent_workflow.md) for full routing rules and failure-handling behavior.

---

## 7. Human-in-the-Loop

- Ambiguous requests pause inside `clarify_request` via `langgraph.types.interrupt(payload)`, persisting state in `InMemorySaver` under a unique `thread_id`.
- The Streamlit **New Market Research** view detects `status == "interrupted"` and renders the **Clarification Interface** displaying the original request, reasoning, and dynamic choice/text inputs.
- Submitting answers invokes `resume_research_workflow(thread_id, answers)` with `Command(resume=answers)` on the **exact same `thread_id`**, updating `request` and `user_answers` before reassessing clarity.
- `max_clarification_rounds` (default `2`) prevents infinite loops and proceeds with explicit warnings if ambiguity persists.

---

## 8. Adzuna API Integration

- **Endpoint:** `GET https://api.adzuna.com/v1/api/jobs/{country}/search/{page}`
- **Parameters:** `app_id`, `app_key`, `results_per_page`, `what`, `where`, and `sort_by` (`relevance`, `date`, `salary`).
- **Default Country:** `in` (configurable via `ADZUNA_COUNTRY`).
- **Safety Controls:** Explicit `15s` timeout, query/page/result caps (`max_queries=4`, `max_pages_per_query=2`, `max_total_results=100`), partial-failure retention, empty-vs-failed distinction, and credential redaction in exceptions.

---

## 9. Market Intelligence Methodology

- **Salary Analysis (`app/services/salary_analysis.py`):** Groups strictly by currency and prediction status (`salary_is_predicted`), never combining currencies or mixing predicted estimates into confirmed benchmarks. Handles single-bound ranges and flags small samples.
- **Skill Extraction (`app/services/skill_extraction.py`):** Uses deterministic regex-boundary taxonomy rules across 7 technical categories, normalizing aliases and deduplicating skills per posting so repeated mentions do not inflate posting-level percentages.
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
│   ├── screenshots/
│   ├── agent_workflow.md
│   ├── architecture.md
│   ├── technical_writeup.md
│   └── testing.md
├── samples/
│   ├── ambiguous_request/
│   │   ├── input.json
│   │   ├── questions.json
│   │   ├── answers.json
│   │   ├── final_report.json
│   │   └── final_report.md
│   └── clear_request/
│       ├── input.json
│       ├── questions.json
│       ├── final_report.json
│       └── final_report.md
├── tests/
│   ├── conftest.py
│   ├── unit/
│   └── integration/
├── .env.example
├── .gitignore
├── pyproject.toml
├── requirements.txt
└── README.md
```

---

## 11. Installation

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

On macOS/Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

---

## 12. Environment Configuration

Copy `.env.example` to `.env` in the repository root and configure your keys locally (`.env` is excluded by `.gitignore` and must never be committed):

```env
OPENAI_API_KEY=your_openai_api_key_here
OPENAI_MODEL=gpt-4o-mini

ADZUNA_APP_ID=your_adzuna_app_id_here
ADZUNA_APP_KEY=your_adzuna_app_key_here
ADZUNA_COUNTRY=in
```

---

## 13. Running the Application (Local Execution)

To run the application locally on your machine:

```powershell
python -m streamlit run app/main.py
```

*(For the hosted public deployment, use the [Live Application](https://talent-market-scout-agent-8k92ths7s8m2ss8zytjkuf.streamlit.app/).)*

---

## 14. Testing

```powershell
python -m pytest -W error
python -m ruff check .
python -m ruff format --check .
```

See [docs/testing.md](docs/testing.md) for a breakdown of unit and integration test suites.

---

## 15. API Configuration

- **OpenAI API:** Optional for startup and offline tests. When `OPENAI_API_KEY` is configured and within quota, powers `assess_request_clarity` structured output and narrative synthesis in `generate_market_report`. When absent or rate-limited, deterministic fallbacks execute cleanly.
- **Adzuna Jobs API:** Required for live vacancy retrieval (`ADZUNA_APP_ID` and `ADZUNA_APP_KEY`). When absent, the workflow skips retrieval cleanly with explicit notices.

---

## 16. Sample Runs

Two completed assessment runs (executed against the live Adzuna Jobs API with deterministic narrative fallback when OpenAI quota was rate-limited) are stored under `samples/`:

### Sample 1: Clear Request — `Data Analyst`, `Bangalore` (`ADZUNA_COUNTRY=in`)
- **Behavior:** Passed clarity assessment without clarification (`0` rounds), planned searches, retrieved **98** deduplicated postings from Adzuna India, computed market intelligence (`25.5%` salary disclosure, top skills including SQL, Python, Power BI, ETL), and generated 13-section reports.
- **Files:**
  - [samples/clear_request/input.json](samples/clear_request/input.json)
  - [samples/clear_request/questions.json](samples/clear_request/questions.json)
  - [samples/clear_request/final_report.json](samples/clear_request/final_report.json)
  - [samples/clear_request/final_report.md](samples/clear_request/final_report.md)
- *(Additional sample input fixtures preserved: [python_developer_bangalore.json](samples/clear_request/python_developer_bangalore.json), [senior_java_backend_hyderabad.json](samples/clear_request/senior_java_backend_hyderabad.json))*

### Sample 2: Ambiguous Request — `Engineer`, `Texas` (`ADZUNA_COUNTRY=us`)
- **Behavior:** Detected ambiguous role and broad state geography, paused via LangGraph `interrupt()`, presented 2 targeted clarification questions (`job_title` and `location`), resumed the same `thread_id` via `Command(resume=...)` with `Python Backend Engineer` and `Austin, TX`, retrieved **28** deduplicated postings from Adzuna US (`6` confirmed / `22` predicted salaries), and generated 13-section reports.
- **Files:**
  - [samples/ambiguous_request/input.json](samples/ambiguous_request/input.json)
  - [samples/ambiguous_request/questions.json](samples/ambiguous_request/questions.json)
  - [samples/ambiguous_request/answers.json](samples/ambiguous_request/answers.json)
  - [samples/ambiguous_request/final_report.json](samples/ambiguous_request/final_report.json)
  - [samples/ambiguous_request/final_report.md](samples/ambiguous_request/final_report.md)
- *(Additional sample input fixtures preserved: [engineer_texas.json](samples/ambiguous_request/engineer_texas.json), [data_professional_bangalore.json](samples/ambiguous_request/data_professional_bangalore.json))*

---

## 17. Application Screenshots

*(Screenshots to be added manually under `docs/screenshots/` before final submission.)*

### Dashboard Home
![Dashboard Home](docs/screenshots/home.png)

### Clarification Interrupt Flow
![Clarification Interface](docs/screenshots/clarification.png)

### Market Intelligence Analytics
![Market Intelligence](docs/screenshots/market-intelligence.png)

### Generated Market Report
![Final Report](docs/screenshots/final-report.png)

---

## 18. Known Limitations

- **In-memory LangGraph checkpointer:** `InMemorySaver` stores paused interrupt checkpoints in process memory; restarting the server clears active mid-interrupt threads while persisted snapshots remain in SQLite.
- **Adzuna snippet coverage:** Adzuna listings frequently return truncated descriptions and omit confirmed employer salaries on many postings, limiting skill recall and confirmed salary sample sizes.
- **Deterministic skill taxonomy:** Skill matching relies on curated regex rules rather than unconstrained LLM extraction to ensure reproducibility and zero fabricated skills.
- **Offline test verification:** Automated Pytest suites run offline against `httpx.MockTransport` and mocked OpenAI clients so CI/local verification requires no API credits.
