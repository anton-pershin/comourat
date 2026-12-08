"""Offline per-seed failure contracts for seed expansion."""

from __future__ import annotations

import logging
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
import requests

from comourat.clients.semantic_scholar import SemanticScholarClient
from comourat.collectors.seed_expander import (
    GEN_BACKWARD,
    GEN_FORWARD,
    GEN_SEARCH,
    SeedExpanderCore,
)
from comourat.models import PaperIdentity, PaperPage, PaperRecord

CORE_LOGGER = "comourat.collectors.seed_expander"
GENERATORS = (GEN_FORWARD, GEN_SEARCH, GEN_BACKWARD)
API_URL = "https://api.semanticscholar.org/graph/v1"


def _seed(
    title: str,
    arxiv_id: str,
    doi: str,
    content_item_id: str | None = None,
) -> SimpleNamespace:
    values = {"title": title, "arxiv_id": arxiv_id, "doi": doi}
    if content_item_id is not None:
        values["content_item_id"] = content_item_id
    return SimpleNamespace(**values)


def _record(title: str) -> PaperRecord:
    doi = f"10.1000/{title.lower().replace(' ', '-')}"
    return PaperRecord(identity=PaperIdentity.from_values(doi=doi), title=title)


class ScriptedGraphClient:
    """Return records and failures keyed by seed title and generator."""

    def __init__(self, seeds, records=None, failures=None):
        self._titles_by_arxiv = {seed.arxiv_id: seed.title for seed in seeds}
        self._records_by_operation = records or {}
        self._failures = failures or {}
        self.calls = []

    def _result(self, seed_title, generator):
        self.calls.append((seed_title, generator))
        failure = self._failures.get(seed_title)
        if failure is not None and failure[0] == generator:
            raise failure[1]
        return self._records_by_operation.get((seed_title, generator), [])

    def _identity_result(self, identity, generator):
        return self._result(self._titles_by_arxiv[identity.arxiv_id], generator)

    def get_citations(self, identity, continuation=None):
        return PaperPage(papers=self._identity_result(identity, GEN_FORWARD))

    def search_papers(self, query, continuation=None):
        return PaperPage(papers=self._result(query, GEN_SEARCH))

    def get_references(self, identity, limit=None):
        return self._identity_result(identity, GEN_BACKWARD)


def _core_warnings(caplog) -> list[str]:
    return [
        record.getMessage()
        for record in caplog.records
        if record.name == CORE_LOGGER and record.levelno == logging.WARNING
    ]


@pytest.mark.parametrize("failed_generator", GENERATORS)
def test_failed_middle_seed_skips_only_that_seed(failed_generator, caplog):
    seeds = [
        _seed("First seed", "2401.00001", "10.1000/first", "content-first"),
        _seed("Middle seed", "2401.00002", "10.1000/middle", "content-middle"),
        _seed("Third seed", "2401.00003", "10.1000/third", "content-third"),
    ]
    records = {
        ("First seed", GEN_FORWARD): [_record("Shared paper")],
        ("First seed", GEN_SEARCH): [_record("First search")],
        ("First seed", GEN_BACKWARD): [_record("First backward")],
        ("Middle seed", GEN_FORWARD): [_record("Middle forward")],
        ("Middle seed", GEN_SEARCH): [_record("Middle search")],
        ("Middle seed", GEN_BACKWARD): [_record("Middle backward")],
        ("Third seed", GEN_FORWARD): [_record("Third forward")],
        ("Third seed", GEN_SEARCH): [_record("Shared paper")],
        ("Third seed", GEN_BACKWARD): [_record("Third backward")],
    }
    client = ScriptedGraphClient(
        seeds,
        records=records,
        failures={
            "Middle seed": (
                failed_generator,
                requests.exceptions.HTTPError("HTTP 429"),
            )
        },
    )

    with caplog.at_level(logging.WARNING, logger=CORE_LOGGER):
        candidates, lines = SeedExpanderCore(paper_graph_client=client).expand(seeds)

    expected_calls = []
    for seed in seeds:
        for generator in GENERATORS:
            expected_calls.append((seed.title, generator))
            if seed.title == "Middle seed" and generator == failed_generator:
                break
    assert client.calls == expected_calls

    assert [paper.title for paper in candidates.papers] == [
        "Shared paper",
        "First search",
        "First backward",
        "Third forward",
        "Third backward",
    ]
    papers_by_title = {paper.title: paper for paper in candidates.papers}
    assert papers_by_title["Shared paper"].provenance == [GEN_FORWARD, GEN_SEARCH]
    assert papers_by_title["First search"].provenance == [GEN_SEARCH]
    assert papers_by_title["First backward"].provenance == [GEN_BACKWARD]
    assert papers_by_title["Third forward"].provenance == [GEN_FORWARD]
    assert papers_by_title["Third backward"].provenance == [GEN_BACKWARD]
    assert not any(title.startswith("Middle") for title in papers_by_title)

    assert lines == [
        "Seeds expanded: 2, skipped: 1, candidates out: 5",
        "forward_citations: 2 candidates",
        "relevance_search: 2 candidates",
        "backward_references: 2 candidates",
    ]
    warnings = _core_warnings(caplog)
    assert len(warnings) == 1
    for fragment in (
        "Middle seed",
        "content_item_id=content-middle",
        "arxiv_id=2401.00002",
        "doi=10.1000/middle",
        f"during {failed_generator}",
        "HTTP 429",
        "remaining expansion is skipped",
        "other seeds continue",
    ):
        assert fragment in warnings[0]


def _http_response(payload, status_code=200):
    response = MagicMock()
    response.status_code = status_code
    response.headers = {}
    response.json.return_value = payload
    if status_code >= 400:
        response.raise_for_status.side_effect = requests.exceptions.HTTPError(
            f"HTTP {status_code}", response=response
        )
    return response


def test_semantic_scholar_retry_exhaustion_skips_seed_and_continues(caplog):
    http = MagicMock()

    def get(url, **kwargs):
        if url.endswith("/paper/ARXIV:2401.00001"):
            return _http_response({"message": "limited"}, status_code=429)
        if url.endswith("/paper/ARXIV:2401.00002"):
            return _http_response({"paperId": "successful-seed"})
        if url.endswith("/paper/successful-seed/citations"):
            return _http_response(
                {
                    "data": [
                        {
                            "citingPaper": {
                                "title": "Successful candidate",
                                "authors": [{"name": "A. Author"}],
                                "abstract": "Abstract",
                                "externalIds": {"ArXiv": "2401.00003"},
                            }
                        }
                    ],
                    "next": None,
                }
            )
        if url.endswith("/paper/search"):
            return _http_response({"data": [], "next": None})
        if url.endswith("/paper/successful-seed/references"):
            return _http_response({"data": [], "next": None})
        raise AssertionError(f"Unexpected request: {url}")

    http.get.side_effect = get
    client = SemanticScholarClient(
        api_key="test-credential",
        api_url=API_URL,
        http_client=http,
        max_retries=1,
        backoff_seconds=0,
        regular_delay_seconds=0,
        jitter_seconds=0,
    )
    seeds = [
        _seed("Failing seed", "2401.00001", "10.1000/failing", "content-failing"),
        _seed("Successful seed", "2401.00002", "10.1000/successful"),
    ]

    with caplog.at_level(logging.WARNING, logger=CORE_LOGGER):
        candidates, lines = SeedExpanderCore(paper_graph_client=client).expand(seeds)

    failed_attempts = [
        call
        for call in http.get.call_args_list
        if call.args[0].endswith("/paper/ARXIV:2401.00001")
    ]
    assert len(failed_attempts) == 2
    assert [paper.title for paper in candidates.papers] == ["Successful candidate"]
    assert lines == [
        "Seeds expanded: 1, skipped: 1, candidates out: 1",
        "forward_citations: 1 candidates",
        "relevance_search: 0 candidates",
        "backward_references: 0 candidates",
    ]
    warnings = _core_warnings(caplog)
    assert len(warnings) == 1
    assert "Failing seed" in warnings[0]
    assert "HTTP 429" in warnings[0]
    assert GEN_FORWARD in warnings[0]
    assert "test-credential" not in warnings[0]


def test_all_seeds_failed_returns_empty_collection_and_counts(caplog):
    seeds = [
        _seed("First failure", "2401.00001", "10.1000/first", "content-first"),
        _seed("Second failure", "2401.00002", "10.1000/second"),
    ]
    client = ScriptedGraphClient(
        seeds,
        failures={
            seed.title: (
                GEN_FORWARD,
                requests.exceptions.HTTPError("HTTP 429"),
            )
            for seed in seeds
        },
    )

    with caplog.at_level(logging.WARNING, logger=CORE_LOGGER):
        candidates, lines = SeedExpanderCore(paper_graph_client=client).expand(seeds)

    assert candidates.papers == []
    assert client.calls == [
        ("First failure", GEN_FORWARD),
        ("Second failure", GEN_FORWARD),
    ]
    assert lines == [
        "Seeds expanded: 0, skipped: 2, candidates out: 0",
        "forward_citations: 0 candidates",
        "relevance_search: 0 candidates",
        "backward_references: 0 candidates",
    ]
    warnings = _core_warnings(caplog)
    assert len(warnings) == 2
    assert "First failure" in warnings[0]
    assert "Second failure" in warnings[1]
    assert "content_item_id=content-first" in warnings[0]
    assert "content_item_id" not in warnings[1]


def test_candidate_conversion_exception_propagates(caplog):
    seed = _seed("Seed", "2401.00001", "10.1000/seed")
    client = ScriptedGraphClient(
        [seed], records={("Seed", GEN_FORWARD): [_record("Candidate")]}
    )
    conversion_error = ValueError("candidate conversion failed")

    def invalid_candidate(**kwargs):
        raise conversion_error

    with pytest.raises(ValueError) as exc_info:
        SeedExpanderCore(
            paper_graph_client=client, candidate_model=invalid_candidate
        ).expand([seed])

    assert exc_info.value is conversion_error
    assert client.calls == [("Seed", generator) for generator in GENERATORS]
    assert _core_warnings(caplog) == []


class Interruption(BaseException):
    """Controlled BaseException that is not an ordinary Exception."""


@pytest.mark.parametrize(
    "exception_type", [KeyboardInterrupt, SystemExit, Interruption]
)
def test_base_exception_from_graph_operation_propagates(exception_type, caplog):
    seed = _seed("Seed", "2401.00001", "10.1000/seed")
    interruption = exception_type("stop")
    client = ScriptedGraphClient([seed], failures={"Seed": (GEN_FORWARD, interruption)})

    with pytest.raises(exception_type) as exc_info:
        SeedExpanderCore(paper_graph_client=client).expand([seed])

    assert exc_info.value is interruption
    assert client.calls == [("Seed", GEN_FORWARD)]
    assert _core_warnings(caplog) == []
