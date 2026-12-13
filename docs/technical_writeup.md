# Technical Write-Up: Talent Market Scout Agent

**Assessment:** Joveo AI Enablement Engineer Technical Assessment  
**Repository:** https://github.com/sowbagya29/Talent-Market-Scout-Agent  
**Live App:** https://talent-market-scout-agent-8k92ths7s8m2ss8zytjkuf.streamlit.app/

---

## 1. Architecture

Talent Market Scout separates presentation, agent orchestration, domain contracts, external API access, deterministic analytics, report synthesis, and storage into loosely coupled Python layers:

- **Streamlit Interface (`app/main.py`, `app/ui/`):** A six-view enterprise workspace (*Dashboard*, *New Market Research*, *Research History*, *Market Intelligence*, *Reports*, *Settings*) built with a restrained light theme. The UI contains no business logic or direct HTTP calls; it delegates execution to `app/agent/runner.py` and reads persisted history from `app/services/persistence.py`.
- **LangGraph `StateGraph` & `AgentState` (`app/agent/`):** `AgentState` is a serializable `TypedDict` holding the original and clarified `HiringRequestDraft`, `clarification_questions`, `user_answers`, `clarification_round`, `max_clarification_rounds`, `search_plan`, `retrieved_jobs`, `search_metadata`, `market_analysis`, `market_report`, stage statuses, warnings, and errors.
- **Node Responsibilities & Conditional Routing:** Seven single-purpose nodes (`intake_request`, `assess_request_clarity`, `clarify_request`, `plan_search`, `retrieve_jobs`, `analyze_market_node`, `generate_report_node`) are connected via pure conditional routers (`route_after_intake`, `route_after_clarity`, `route_after_clarification`, `route_after_retrieval`, `route_after_analysis`). Separating validation, clarity assessment, retrieval, analytics, and reporting allows each stage to be unit-tested offline, isolates failures so upstream outputs survive downstream errors, and avoids monolithic prompts.
- **Pydantic v2 Schemas & Services (`app/models/`, `app/services/`):** Strict schemas enforce validated intakes, capped clarification payloads, `SearchPlan` contracts, normalized `JobPosting` objects, `MarketAnalysisResult`, and `MarketReport`. Dedicated services handle HTTPX Adzuna requests (`adzuna_client.py`), deterministic deduplication (`deduplication.py`), bounded multi-page orchestration (`job_search.py`), statistical/taxonomy analysis (`salary_analysis.py`, `skill_extraction.py`, `demand_analysis.py`, `market_analysis.py`), 13-section Markdown/JSON export (`report_generator.py`), and SQLite persistence (`persistence.py`).

---

## 2. Human-in-the-Loop

Underspecified requests (such as *"Engineer, Texas"*) degrade search precision. `assess_request_clarity` evaluates role specificity and geographic granularity using OpenAI structured output (`ChatOpenAI.with_structured_output(ClarificationAssessment)`) when `OPENAI_API_KEY` is active, or deterministic heuristics otherwise, emitting at most three `ClarificationQuestion` items per round.

When `route_after_clarity` detects ambiguity within budget, it routes to `clarify_request`, which builds a `ClarificationInterruptPayload` (containing the original request, current request, reasoning, and questions) and calls `langgraph.types.interrupt(...)`. LangGraph suspends execution at that exact node and checkpoints `AgentState` into `InMemorySaver` (configured with a `JsonPlusSerializer` allowlist) under the caller's `thread_id`.

When the user submits answers in Streamlit, `resume_research_workflow(thread_id, answers)` validates the payload upfront, verifies a paused checkpoint exists, and invokes `graph.invoke(Command(resume=cleaned_answers), config={"configurable": {"thread_id": thread_id}})`. Reusing the **exact same `thread_id`** is essential because LangGraph looks up the suspended checkpoint thread and injects `answers` as the return value of `interrupt()`, rather than restarting from `START`. `clarify_request` updates `request` and `user_answers`, increments `clarification_round`, and loops back to `assess_request_clarity` for reassessment. To prevent infinite loops, `max_clarification_rounds` (default `2`) bounds retries; once exhausted, `assess_request_clarity` logs an explicit warning and routes to `plan_search` with stated assumptions.

---

## 3. Failure Modes and Limitations

- **Missing & Predicted Salaries:** Job listings frequently omit compensation or return algorithmically predicted estimates (`salary_is_predicted`). `salary_analysis.py` never mixes currencies or blends predicted values into confirmed benchmarks, and marks `0%` disclosure or predicted-only samples explicitly.
- **Truncated Descriptions & Skill Taxonomy Limits:** Adzuna search snippets truncate full descriptions and omit structured skill tags. `skill_extraction.py` uses curated regex rules rather than unconstrained LLM extraction, trading recall on rare/emerging tools for reproducibility and zero fabricated skills.
- **Incomplete Market Coverage:** Bounded queries (`max_queries=4`, `max_pages_per_query=2`, `max_total_results=100`) retrieve a snapshot rather than the entire labour market; every analysis surfaces sample size, core-field coverage, and a confidence indicator (`insufficient` to `high`).
- **API Failures & Missing Credentials:** Missing keys skip external calls cleanly; HTTP `401`/`403`/`429`/`5xx`, timeouts, and malformed payloads are caught with credential redaction and partial-failure retention, while OpenAI errors (such as rate limits) fall back to deterministic logic.
- **In-Memory Checkpointing:** `InMemorySaver` keeps paused interrupt threads only for the lifetime of the server process; restarting the server clears active mid-interrupt threads, although completed or interrupted snapshots are recorded in SQLite.

---

## 4. What I Would Build Next

- **Persistent Checkpoint Storage:** Replace `InMemorySaver` with LangGraph's `SqliteSaver` or `PostgresSaver` so paused human-in-the-loop threads survive server restarts and multi-worker deployments.
- **Richer Skill Extraction:** Augment the deterministic taxonomy with a grounded LLM extraction pass constrained by span citations against fetched full-description pages.
- **Expanded Retrieval & Ranking:** Add configurable Adzuna `sort_by`/`max_days_old` controls, country auto-inference from clarified locations, and secondary job-feed adapters.
- **LLM Output Evaluation:** Build an automated evaluation suite measuring clarification question relevance and narrative factual consistency against `MarketAnalysisResult`.
- **Observability & Regression Testing:** Add structured latency/error telemetry per node (e.g., LangSmith or OpenTelemetry) and scheduled contract tests against live sandbox endpoints.
