# LangGraph Agent Workflow

## State Graph Topology

```mermaid
flowchart TD
    START([START]) --> Intake[intake_request]
    Intake -->|valid| Clarity[assess_request_clarity]
    Intake -->|invalid| EndNode([END])
    Clarity -->|clear or max rounds reached| Plan[plan_search]
    Clarity -->|ambiguous & rounds left| Clarify[clarify_request<br/>LangGraph interrupt]
    Clarity -->|error| EndNode
    Clarify -->|Command resume answers| Clarity
    Clarify -->|invalid resume| EndNode
    Plan --> Retrieve[retrieve_jobs]
    Retrieve -->|success / empty / partial / skipped| Analyze[analyze_market]
    Retrieve -->|total failure| EndNode
    Analyze -->|success| Report[generate_report]
    Analyze -->|failure| EndNode
    Report --> EndNode
```

## Human-in-the-Loop Mechanics

1. `assess_request_clarity` identifies ambiguous role titles (e.g., `"Engineer"`, `"Developer"`, `"Data Professional"`) or broad geographies (e.g., `"Texas"`, `"India"` for non-remote searches) and emits up to 3 `ClarificationQuestion` items.
2. `clarify_request` constructs a `ClarificationInterruptPayload` and calls `langgraph.types.interrupt(...)`, pausing execution and persisting state in `InMemorySaver`.
3. The caller resumes the exact same `thread_id` via `resume_research_workflow(thread_id, answers)`, which validates input before issuing `Command(resume=cleaned_answers)`.
4. `clarify_request` merges answers into `request` and `user_answers`, then transitions back to `assess_request_clarity`.
5. `max_clarification_rounds` (default `2`) caps loops so repeated ambiguity proceeds to `plan_search` with explicit warnings instead of looping indefinitely.

## Failure & Degradation Guarantees

- **Missing OpenAI Key:** Both clarity assessment and report narrative synthesis switch automatically to deterministic fallbacks (`llm_mode="deterministic_fallback"`).
- **Missing Adzuna Keys:** `retrieve_jobs` skips HTTP calls (`search_status="skipped"`), preserving `search_plan` while `analyze_market` and `generate_report` document zero-posting limitations cleanly.
- **Partial Adzuna Failures:** Successful postings from prior queries/pages are retained (`search_status="partial_failure"`) with errors surfaced in `search_errors` and `warnings`.
- **Downstream Errors:** Failures in `analyze_market` or `generate_report` preserve upstream `search_plan`, `retrieved_jobs`, and `market_analysis`.
