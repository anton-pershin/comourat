## arXiv HTML frontmatter affiliations

### 1. Requirement analysis

This spec implements approved GitHub issue #38. It extends Comourat spec 32 and implements the Comourat parser portion of the approved [Mourat spec 51](https://github.com/anton-pershin/mourat/blob/gerry/wf_d7479d5e40c145b49fcc7889c0b897fc/.internal/specs/51-arxiv-html-frontmatter-affiliations-kiss-spec.md). The maintainer selected Option B: institutions from a supported unmarked-frontmatter layout are shared by every candidate author, but only when no explicit layout supplies a non-empty affiliation.

- **R1 — Existing contract and behavior.** Keep `ArxivHtmlAffiliationFetcherCore.fetch_affiliations`, its author-to-affiliations mapping, neutral data models, and caller configuration unchanged. Preserve the existing inline, numbered-footnote, and nested-tabular mappings, affiliation order, exact duplicate removal, request pacing, Atom publication-date retrieval, HTTP failure behavior, partial mappings, and unknown-affiliation behavior. Extraction remains deterministic and does not use an LLM.
- **R2 — Candidate author names.** Pass existing `PaperCandidate.authors` values to `_extract_affiliations`. Use those names to anchor author recognition in the new layouts. New mappings must use clean candidate names without affiliation text, email text, superscripts, math markers, or LaTeXML error text. Existing calls that supply only HTML must remain valid. Do not infer affiliations through author-name-to-email matching heuristics.
- **R3 — Explicit standalone layouts.** Support a standalone frontmatter table that aligns bold candidate-author cells with later affiliation cells by column and skips typewriter email rows. Support custom candidate-author paragraphs whose nested numeric superscripts refer to numbered affiliation paragraphs. Explicit references and table columns determine the affected authors instead of Option B.
- **R4 — Option B unmarked-frontmatter fallback.** Only when all existing and R3 explicit mappings have empty affiliation lists, extract institutions from affiliation-bearing frontmatter thanks notes, plain-text author and author-note blocks, centered affiliation paragraphs, and logical-block affiliation paragraphs. Limit extraction to frontmatter, including supported blocks between the abstract and the first section. Assign every extracted institution to every candidate author in candidate order. Preserve institution source order and remove exact duplicates. Do not apply this fallback when an explicit mapping is usable.
- **R5 — Text cleaning and negative controls.** Exclude superscripts, math markers, email addresses, note labels, LaTeXML error nodes, correspondence-only notes, trailing acknowledgments, unrelated frontmatter notes, and body text from fallback affiliations. A correspondence-only note, email-only block, unrelated note, or document without supported affiliation evidence must not create an affiliation.
- **R6 — Dependency boundary.** Keep all HTML parsing in Comourat. Do not change Mourat, other collectors, source routing, influence scoring, or any public data model. Record the Comourat pull request and its merged commit for the later Mourat adapter and authority-input integration.
- **R7 — Offline verification.** Retain the five exact spec-32 regression fixtures and add controlled fixtures based on the seven approved examples. Use mocked HTTP responses. Automated tests must not require live provider access or credentials. Run the complete Comourat offline tests and quality checks.

Expected behavior variants:

- **B1 — Existing explicit layouts.** Inline spans, numbered footnotes, and nested tables retain their exact current mappings.
- **B2 — Standalone table.** For arXiv `2612.29390`, Akshat Valse, Mahdi Samani, and Ali Jannesari each receive `Department of Computer Science` and `Iowa State University` in that order.
- **B3 — Custom numbered paragraphs.** For arXiv `2612.29160`, Zhuoyu Wu receives `DAGroup, Peking University` and `Monash University`; Zhen Dong receives `UCSB`; Zhixuan Liu, Ziyue Xu, Yixing Zhang, Yufan Deng, Ruiyang Si, Kewei Zhang, Yuqi Su, and Daquan Zhou receive `DAGroup, Peking University`. All ten candidate names remain clean keys.
- **B4 — Affiliation-bearing thanks note.** For arXiv `2612.27765`, Jun He and Deying Yu each receive `OpenKedge Research`. The trailing acknowledgment and citation text is excluded.
- **B5 — Mixed plain-text author block.** For arXiv `2612.28819`, Ziwen Zhao, Haowei He, Shuangyong Song, and Menglin Yang are the only four clean keys. Each receives `The Hong Kong University of Science and Technology (Guangzhou)` and `Xingchen AGI Lab, China Telecom` in that source order.
- **B6 — Unmarked numbered and shared blocks.** For arXiv `2612.28182`, Meng Li, Peisong Wang, Hongli Wen, Qinghao Hu, Zhihui Wei, and Jian Cheng each receive `Nanjing University of Science and Technology` and `Institute of Automation, Chinese Academy of Sciences`. For arXiv `2612.28357`, Jinchang Zhang, Mingxuan Xia, Ziyi Weng, Gongsheng Yuan, Lei Feng, Zhen Zhu, Peng Lu, and Haobo Wang each receive `State Key Laboratory of Blockchain and Data Security, Zhejiang University`, `Innovation and Management Center, School of Software Technology(Ningbo), Zhejiang University`, and `Hangzhou High-Tech Zone (Binjiang) Institute of Blockchain and Data Security`; `Peng Lu` has no `\corresponding` suffix. For arXiv `2612.28907`, Yixiang Tang, Qi Hao, and Pengyang Wang each receive `State Key Laboratory of Internet of Things for Smart City`, `Department of Computer Science`, and `Faculty of Information Science and Computing, University of Macau`.
- **B7 — Explicit-mapping precedence.** An unmarked frontmatter block does not add institutions to a paper for which an existing or R3 explicit layout supplies a non-empty affiliation.
- **B8 — Unknown remains unknown.** Unsupported or empty evidence produces no affiliations. The fetcher retains `affiliations=None` when every extracted list is empty or no mapping exists.

### 2. Tests

Add focused tests to `tests/test_comourat_arxiv_html_affiliations.py` without weakening its existing assertions.

- **T1 — Existing-layout regression.** Covers R1, R7, and B1. Retain and run the exact fixtures for `2611.27741`, `2611.27712`, `2611.27100`, `2611.27092`, and `2611.27500`. Assert exact mappings, affiliation order, duplicate removal, email exclusion, note exclusion, and correspondence removal.
- **T2 — Standalone table.** Covers R2, R3, R7, and B2. Use controlled markup from `2612.29390` with three author columns, two affiliation rows, and one email row outside `ltx_personname`. Assert the exact three mappings and clean keys.
- **T3 — Custom numbered paragraphs.** Covers R2, R3, R5, R7, and B3. Use controlled markup from `2612.29160` with nested numeric superscripts, math markers, ten authors, three affiliation entries, and a correspondence note. Assert every exact mapping and clean key. Include a candidate name split across nested inline tags.
- **T4 — Option B examples.** Covers R2, R4, R5, R7, and B4 through B6. Use controlled markup from `2612.27765`, `2612.28819`, `2612.28182`, `2612.28357`, and `2612.28907`. Assert exact mappings, institution order, clean candidate keys, excluded emails and notes, and shared assignment to every candidate author. Include trailing thanks-note text without a period and without a space after a period.
- **T5 — Precedence and negative controls.** Covers R4, R5, R7, B7, and B8. Combine usable existing and standalone explicit mappings with unmarked blocks and assert that fallback adds nothing. Separately test a correspondence-only thanks note, an email-only block, an unrelated frontmatter note, body-only institution text, and no affiliation markup. Assert empty extraction or unchanged explicit mappings.
- **T6 — Fetch contract and candidate-name bridge.** Covers R1, R2, R6, R7, and B2 through B8. Use mocked Atom and HTML responses. Verify that candidate author names reach extraction, publication dates and request behavior remain intact, partial mappings remain unchanged, and all-empty results retain the unknown outcome. Verify that an HTML-only helper call remains valid.
- **T7 — Complete verification.** Covers all requirements and variants. Run focused tests, the complete offline suite, formatting, import-order, lint, type, build, and whitespace checks. Review the module documentation and this spec against the implementation.

### 3. High-level solution design

#### 3.1 Implementation repos

- `anton-pershin/comourat`: management repository and implementation repository.

The first diagram copies the constitution design and marks the changed collector in green. The data models and public interfaces do not change.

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

The second diagram shows extraction precedence. Existing and standalone explicit parsers run first. The Option B fallback runs only when every explicit affiliation list is empty. Green marks new or changed parts.

```mermaid
flowchart TD
  Html[arXiv HTML] --> Existing[Existing inline, note, and nested-table parsers]
  Authors[Candidate author names] --> Standalone[Standalone table and custom numbered parsers]
  Html --> Standalone
  Existing --> Explicit{Any non-empty explicit affiliation?}
  Standalone --> Explicit
  Explicit -->|yes| Exact[Retain explicit author mappings]
  Explicit -->|no| Fallback[Scoped unmarked-frontmatter extraction]
  Authors --> Fallback
  Fallback --> Shared[Assign every institution to every candidate author]
  Exact --> Result[Existing author affiliation result]
  Shared --> Result
  Result --> Known{Any non-empty affiliation?}
  Known -->|yes| KnownResult[Retain mapping]
  Known -->|no| Unknown[Unknown affiliations]
  class Standalone,Explicit,Fallback,Shared changed;
  classDef changed fill:#d9fdd2,stroke:#267326,stroke-width:2px;
```

BeautifulSoup remains the only HTML parser. Small helpers clean visible text, recognize candidate-anchored explicit evidence, and extract supported frontmatter lines. The custom parser iterates only nodes before the first body section and joins nested inline text without inserting spaces into candidate names. Thanks-note cleaning accepts trailing-text boundaries with or without sentence punctuation. The existing merge helper retains explicit order and exact duplicate removal. A separate shared-assignment path prevents empty or dirty explicit keys from contaminating Option B results. No source, model, configuration, or assessor interface is added.

#### 3.2 Todo list

1. [x] Read the approved Mourat specification, investigation, and maintainer Option B decision.
2. [x] Create the Comourat KISS specification without new terminology or constitution changes.
3. [x] Add controlled tests and confirm that the seven new examples fail before implementation.
4. [x] Implement candidate-name propagation, standalone explicit extraction, and the scoped Option B fallback.
5. [x] Run focused tests and fix extraction, precedence, cleaning, and negative-control failures.
6. [x] Run the complete offline suite and all repository quality checks.
7. [x] Update this specification with implementation evidence, push the assigned branch, and open [draft pull request #39](https://github.com/anton-pershin/comourat/pull/39).
8. [ ] Wait for required CI on the exact head, resolve review no-pass items, and mark the pull request ready.
9. [ ] After maintainer integration, record the merged Comourat commit for Mourat issue #51.

#### 3.3 Implementation evidence

- The unchanged base passed eight focused tests. After adding the new tests and before parser implementation, 15 tests failed and ten passed. The failures covered the absent candidate-name argument, all seven new examples, precedence calls, and the fetcher bridge.
- The initial focused file passed 25 tests. After the maintenance review, three new regression cases failed before the fixes. The revised focused file passes all 28 tests, and the focused affiliation and collector files pass 34 tests together.
- The initial complete offline suite passed 710 tests. The revised complete offline suite passes **713 tests**. No live provider access or credentials are used by the test suite.
- The review revision removes trailing thanks-note text with or without sentence punctuation, stops custom-parser iteration at the first body section, and recognizes candidate names split across nested inline tags.
- `black --check comourat tests` leaves 59 files unchanged; `isort --check-only comourat tests` passes; `pylint comourat` reports 10.00/10; `mypy comourat` reports no issues in 33 source files; `python -m build` builds the source and wheel distributions; and `git diff --check` passes.
- Supplemental live-markup diagnostics, which are not automated-test dependencies, matched the exact expected mappings for `2612.27765`, `2612.28819`, `2612.28182`, `2612.28357`, `2612.28907`, and `2612.29160`. The large `2612.29390` response exceeded the diagnostic command timeout. Its controlled fixture reproduces the inspected three-column source table, and its offline tests pass.
- Dependency integration: [pull request #39](https://github.com/anton-pershin/comourat/pull/39) records the implementation. The merged commit is pending maintainer integration and must be recorded here and supplied to Mourat issue #51.

#### 3.4 Modification summary

| File | Action |
|------|--------|
| `.internal/specs/38-arxiv-html-frontmatter-affiliations-kiss-spec.md` | New: Comourat requirements, exact behavior, tests, design, and dependency evidence. |
| `comourat/collectors/arxiv_html_affiliations.py` | Modified: candidate-anchored standalone explicit extraction and scoped Option B fallback. |
| `tests/test_comourat_arxiv_html_affiliations.py` | Modified: seven controlled layouts, existing-layout regression, precedence, negative controls, and fetcher bridge tests. |
