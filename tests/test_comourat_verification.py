"""Standalone tests for neutral arXiv PDF verification (spec 22, AC9)."""

import logging
from unittest.mock import MagicMock

from comourat.models import PaperRecord
from comourat.verification.arxiv_pdf import (
    ArxivPdfVerificationStatus,
    ArxivPdfVerifierCore,
)

CORE_LOGGER = "comourat.verification.arxiv_pdf"


def _paper(title="Attention Is All You Need"):
    return PaperRecord(title=title)


def _verifier(client=None, threshold=0.9):
    client = client or MagicMock()
    return (
        ArxivPdfVerifierCore(
            arxiv_client=client,
            title_similarity_threshold=threshold,
        ),
        client,
    )


class TestArxivPdfVerifierCore:
    def test_matching_title_returns_pdf_url(self):
        client = MagicMock()
        client.search_by_title.return_value = (
            "1706.03762",
            "Attention Is All You Need",
        )
        core, _ = _verifier(client)

        result = core.verify([_paper()])

        outcome = result.outcomes[0]
        assert outcome.status == ArxivPdfVerificationStatus.VERIFIED
        assert outcome.pdf_url == "https://arxiv.org/pdf/1706.03762"
        assert outcome.reason is None
        client.search_by_title.assert_called_once_with("Attention Is All You Need")

    def test_no_arxiv_result_has_distinct_outcome(self):
        client = MagicMock()
        client.search_by_title.return_value = None
        core, _ = _verifier(client)

        outcome = core.verify([_paper()]).outcomes[0]

        assert outcome.status == ArxivPdfVerificationStatus.NOT_FOUND
        assert outcome.pdf_url is None

    def test_title_mismatch_has_distinct_outcome(self):
        client = MagicMock()
        client.search_by_title.return_value = ("2401.99999", "Different title")
        core, _ = _verifier(client)

        outcome = core.verify([_paper()]).outcomes[0]

        assert outcome.status == ArxivPdfVerificationStatus.TITLE_MISMATCH
        assert outcome.pdf_url is None

    def test_request_error_has_distinct_outcome_and_continues(self):
        client = MagicMock()
        client.search_by_title.side_effect = [
            TimeoutError("request timed out"),
            ("1706.03762", "Attention Is All You Need"),
        ]
        core, _ = _verifier(client)

        result = core.verify([_paper(), _paper()])

        assert [o.status for o in result.outcomes] == [
            ArxivPdfVerificationStatus.API_ERROR,
            ArxivPdfVerificationStatus.VERIFIED,
        ]
        assert result.outcomes[0].pdf_url is None
        assert result.outcomes[1].pdf_url == "https://arxiv.org/pdf/1706.03762"

    def test_mixed_similarity_is_rejected_at_threshold(self):
        client = MagicMock()
        client.search_by_title.return_value = ("2401.00001", "Unrelated paper")
        core, _ = _verifier(client, threshold=1.0)

        outcome = core.verify([_paper()]).outcomes[0]

        assert outcome.status == ArxivPdfVerificationStatus.TITLE_MISMATCH

    def test_logs_one_info_progress_record_per_paper(self, caplog):
        papers = [
            _paper("Verified\npaper"),
            _paper("Missing paper"),
            _paper("Mismatched paper"),
            _paper("Failed paper"),
        ]
        client = MagicMock()
        client.search_by_title.side_effect = [
            ("1706.03762", "Verified\npaper"),
            None,
            ("2401.99999", "Different title"),
            TimeoutError("request timed out"),
        ]
        core, _ = _verifier(client)

        with caplog.at_level(logging.INFO, logger=CORE_LOGGER):
            result = core.verify(papers)

        records = [record for record in caplog.records if record.name == CORE_LOGGER]
        assert [record.levelno for record in records] == [logging.INFO] * 4
        assert [record.getMessage() for record in records] == [
            "arXiv PDF verification 1/4: paper='Verified\\npaper' status=verified",
            "arXiv PDF verification 2/4: paper='Missing paper' status=not_found",
            "arXiv PDF verification 3/4: paper='Mismatched paper' "
            "status=title_mismatch",
            "arXiv PDF verification 4/4: paper='Failed paper' status=api_error",
        ]
        assert "\n" not in records[0].getMessage()
        assert [outcome.status for outcome in result.outcomes] == [
            ArxivPdfVerificationStatus.VERIFIED,
            ArxivPdfVerificationStatus.NOT_FOUND,
            ArxivPdfVerificationStatus.TITLE_MISMATCH,
            ArxivPdfVerificationStatus.API_ERROR,
        ]
        assert result.outcomes[0].pdf_url == "https://arxiv.org/pdf/1706.03762"

    def test_empty_input_returns_empty_outcomes_without_progress_logs(self, caplog):
        core, _ = _verifier()

        with caplog.at_level(logging.INFO, logger=CORE_LOGGER):
            result = core.verify([])

        assert result.outcomes == []
        assert not [record for record in caplog.records if record.name == CORE_LOGGER]
