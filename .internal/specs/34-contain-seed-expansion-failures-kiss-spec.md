## Contain seed expansion failures

### 1. Requirement analysis

This spec implements approved GitHub issue #34. It applies the Comourat core part of the approved design in [Mourat spec 47](https://github.com/anton-pershin/mourat/blob/28a9a1c/.internal/specs/47-continue-seed-expansion-after-failure-kiss-spec.md). Mourat retains its adapter and owns its pipeline verification separately.

**R1 — Per-seed containment.** `SeedExpanderCore.expand` must contain an `Exception` from the active forward-citation, relevance-search, or backward-reference graph operation. This includes `requests.exceptions.HTTPError` after Semantic Scholar retries are exhausted. Do not catch `BaseException` subclasses.

**R2 — Warning context.** Log one warning for each contained failure. Include the seed title, `content_item_id` when available, `arxiv_id`, `doi`, active generator name, and error. State that the seed's remaining expansion is skipped while other seeds continue. Do not add credentials.

**R3 — Per-seed staging and continuation.** Stage records until all three operations succeed for a seed. After a failure, discard that seed's staged records and run no later operation for it. Retain candidates merged from earlier seeds and continue with later seeds. Return an empty candidate collection if every seed fails.

**R4 — Existing semantics and counts.** Preserve generator order, budgets, canonical-identity deduplication, provenance merging, and provider retry policies. Count only records merged from successful seeds in per-generator counts. Report successful and skipped seed counts as `Seeds expanded: <successful>, skipped: <skipped>, candidates out: <unique>`.

**R5 — Failure boundary and scope.** Keep candidate conversion outside the containment boundary so conversion errors propagate. Add no configuration, model fields, provider-specific branches, or changes outside the core and its tests. Keep all verification offline.

Expected behavior variants:

- **B1 — All seeds succeed.** Existing expansion behavior remains unchanged, with zero skipped seeds.
- **B2 — One seed fails in any operation.** Only that seed is skipped; its partial records and later operations are excluded.
- **B3 — Every seed fails.** The result is empty and all seeds are counted as skipped.
- **B4 — Candidate conversion fails.** The conversion exception propagates without a skipped-seed warning.
- **B5 — A `BaseException` occurs.** It propagates without continuation or a skipped-seed warning.

### 2. Tests

Add focused tests to `tests/test_comourat_seed_expander.py` and extend the existing collector regression only where useful.

- **T1 — Failed middle seed.** Covers R1 through R4 and B2. Parameterize three seeds over all three generator operations. Raise an HTTP 429 error for the middle seed. Use distinct and shared records for the successful seeds. Assert warning context, exact operation order, skipped later operations, discarded partial records, continuation, canonical deduplication, provenance, per-generator counts, and seed counts. Extend the existing all-success provenance regression to cover B1 and zero skipped seeds.
- **T2 — Retry exhaustion.** Covers R1, R3, R4, and B2. Use a real `SemanticScholarClient` with scripted HTTP responses, `max_retries=1`, and zero delays. Exhaust HTTP 429 responses for the first seed and return a successful citation for the second. Assert two attempts for the failing request, one contained warning, and the successful candidate.
- **T3 — All seeds fail.** Covers R1 through R4 and B3. Assert an empty collection, one warning per seed, zero successful seeds, accurate skipped seeds, and zero per-generator counts.
- **T4 — Unrelated failures propagate.** Covers R1, R5, B4, and B5. Assert candidate-conversion `Exception` propagation and `BaseException` propagation without containment warnings.
- **T5 — Complete checks.** Covers all requirements and variants. Run focused tests, the complete offline suite, formatting, import-order, lint, type, build, and whitespace checks. Review the spec against the implementation.

### 3. High-level solution design

#### 3.1 Project design

The first diagram copies the constitution design. Green marks the changed collector. Public interfaces and data models do not change.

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
  class Collectors changed;
  classDef changed fill:#d9fdd2,stroke:#267326,stroke-width:2px;
```

#### 3.2 Per-seed control flow

Invoke each operation in its own narrow `try` block that catches only `Exception`. Append returned records to a per-seed staged list. Merge the staged list only after all three operations succeed. Candidate conversion stays in the merge phase, outside the operation handler.

```mermaid
flowchart TD
  Seed[Next seed] --> Invoke[Invoke next generator in existing order]
  Invoke -->|success| Stage[Stage returned records]
  Stage --> More{All three generators succeeded?}
  More -->|no| Invoke
  More -->|yes| Merge[Convert and merge records with existing semantics]
  Invoke -->|ordinary exception| Warn[Log one contextual warning]
  Warn --> Skip[Discard staged records and count skipped seed]
  Merge --> Next{More seeds?}
  Skip --> Next
  Next -->|yes| Seed
  Next -->|no| Summary[Return candidates and successful/skipped counts]
  class Invoke,Stage,More,Warn,Skip,Summary changed;
  classDef changed fill:#d9fdd2,stroke:#267326,stroke-width:2px;
```

#### 3.3 Todo list

1. [x] Write the specification and focused tests.
2. [x] Run the focused tests and confirm the new cases fail.
3. [x] Implement per-seed containment, staging, warnings, and counts.
4. [x] Run the focused tests and fix failures.
5. [x] Review the specification and implementation.
6. [x] Run the complete suite and all repository quality checks.
7. [x] Push the assigned branch and open a draft pull request linked to issue #34.

#### 3.4 Modification summary

| File | Action |
|------|--------|
| `.internal/specs/34-contain-seed-expansion-failures-kiss-spec.md` | New: requirements, tests, and selected design. |
| `comourat/collectors/seed_expander.py` | Modified: contain graph-operation failures per seed and stage records before merging. |
| `tests/test_comourat_seed_expander.py` | New: focused failure, retry, continuation, count, and propagation tests. |
| `tests/test_comourat_collectors.py` | Modified: retain the existing all-success provenance regression and check zero skipped seeds. |
