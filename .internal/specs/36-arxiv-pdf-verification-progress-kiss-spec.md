## arXiv PDF verification progress

### 1. Requirement analysis

This spec implements approved GitHub issue #36.

**R1 — One progress record per paper.** `ArxivPdfVerifierCore.verify` must emit exactly one INFO log record for each paper after its verification outcome is available. Use the standard module logger named `comourat.verification.arxiv_pdf`. Emit the record after `_verify_one` returns or after the existing exception handler creates an `API_ERROR` outcome. Empty input must emit no progress records.

**R2 — Progress context.** Each progress record must contain the paper's one-based position, the total number of input papers, the paper title, and the final outcome status. Use the message format `arXiv PDF verification <position>/<total>: paper=<title repr> status=<status>`, where `<title repr>` is the Python representation of the title. This format keeps embedded title line breaks inside one log line.

**R3 — Existing verification contract.** Preserve the public interfaces, outcome types, outcome order, title matching, PDF URL creation, and per-paper exception handling. Add no constructor arguments, logging handlers, monitoring dependencies, or application-specific configuration. Keep all tests offline.

Expected behavior variants:

- **B1 — Mixed completed outcomes.** A batch with verified, not-found, title-mismatch, and API-error outcomes emits one ordered INFO record per paper with the corresponding status.
- **B2 — Contained request failure.** An exception handled by the existing verification loop still produces an `api_error` progress record, and later papers produce their own records.
- **B3 — Empty batch.** No papers and no progress records are produced.

### 2. Tests

Extend `tests/test_comourat_verification.py` with focused logging tests.

- **T1 — Mixed-outcome progress records.** Covers R1, R2, R3, B1, and B2. Verify four papers with controlled client results for all four statuses. Capture only the core module logger at INFO level. Assert the exact ordered messages, logger name, levels, one-based positions, total count, titles, and statuses. Also assert that the returned outcomes retain their existing order and values.
- **T2 — Empty-input silence.** Covers R1, R3, and B3. Capture the core module logger at INFO level, verify an empty list, and assert an empty outcome collection and no core progress records.
- **T3 — Complete checks.** Covers all requirements and variants. Run focused tests, the complete offline suite, formatting, import-order, lint, type, build, and whitespace checks. Review the spec against the implementation.

### 3. High-level solution design

#### 3.1 Project design

The first diagram copies the constitution design. Green marks the changed processing component. Public interfaces and data models do not change.

```mermaid
flowchart LR
  subgraph Comourat
    Clients[Content-source clients]
    Collectors[Content collectors]
    Models[Data models]
    Processors[Resolution, assessment, verification, and enrichment]
    Clients --> Collectors
    Collectors --> Models
    Collectors --> Processors
    Processors --> Models
  end
  Caller[Library caller] --> Collectors
  Caller --> Clients
  Caller --> Processors
  class Processors changed;
  classDef changed fill:#d9fdd2,stroke:#267326,stroke-width:2px;
```

#### 3.2 Per-paper progress flow

Add a module-level standard logger. Keep the existing `try` and `except` boundary. After an outcome is available, append it as before and emit one lazy-format INFO record with its index, total, title representation, and status. Do not log from `_verify_one`, because that would require separate records for the exception path or duplicate logging logic.

```mermaid
flowchart TD
  Paper[Next paper] --> Verify[Existing per-paper verification]
  Verify -->|returned outcome| Outcome[Verification outcome]
  Verify -->|handled Exception| ApiError[Existing API_ERROR outcome]
  ApiError --> Outcome
  Outcome --> Append[Append outcome in input order]
  Append --> Log[Emit one INFO progress record]
  Log --> More{More papers?}
  More -->|yes| Paper
  More -->|no| Return[Return existing outcome collection]
  class Log changed;
  classDef changed fill:#d9fdd2,stroke:#267326,stroke-width:2px;
```

#### 3.3 Todo list

1. [x] Write the specification and focused tests.
2. [x] Run the focused tests and confirm that the new progress test fails.
3. [x] Implement per-paper INFO progress logging.
4. [x] Run the focused tests and fix failures.
5. [x] Review the specification and implementation.
6. [x] Run the complete suite and all repository quality checks.
7. [x] Push the assigned branch and open a draft pull request linked to issue #36.

#### 3.4 Modification summary

| File | Action |
|------|--------|
| `.internal/specs/36-arxiv-pdf-verification-progress-kiss-spec.md` | New: requirements, tests, and selected design. |
| `comourat/verification/arxiv_pdf.py` | Modified: add the module logger and one progress record per processed paper. |
| `tests/test_comourat_verification.py` | Modified: cover mixed-outcome progress records and empty-input silence. |
