"""Author affiliation extraction from arXiv HTML renderings.

arXiv's cheap metadata surfaces (RSS feed, abs page, Atom API) carry no
affiliations. The HTML rendering at https://arxiv.org/html/<id>v1 can carry
inline affiliation spans, numbered affiliation notes, tabular author blocks,
standalone author tables, custom numbered paragraphs, or unmarked frontmatter
blocks. Candidate names anchor the additional layouts. Unmarked institutions
are shared by every candidate only when no explicit affiliation is available.

Deterministic fetching only — no LLM. Papers whose render is missing
(HTTP error) or carries no non-empty affiliations get affiliations=None:
an explicit "unknown" state, not an empty result.
"""

import logging
import re
import time
import xml.etree.ElementTree as ET
from collections.abc import Iterator

import httpx
from bs4 import BeautifulSoup, NavigableString, PageElement, Tag

from comourat.models import PaperCandidateCollection

logger = logging.getLogger(__name__)

_CORRESPONDENCE_RE = re.compile(r"\s*Correspondence\s+to\s*:.*$", re.IGNORECASE)
_SECTION_CLASS_RE = re.compile(r"^ltx_(?:section|subsection|subsubsection)$")
_EMAIL_RE = re.compile(
    r"(?:\{[^{}]+\}|[A-Z0-9._%+-]+)@[A-Z0-9.-]+\.[A-Z]{2,}",
    re.IGNORECASE,
)
_THANKS_TRAILING_RE = re.compile(
    r"(?:\.\s*|\s+)(?:This\s+(?:work|research|paper)\b|We\s+thank\b|"
    r"Acknowledg\w*\b|Code\b|Data\b).*$",
    re.IGNORECASE,
)
_UNRELATED_NOTE_RE = re.compile(
    r"^(?:Corresponding\b|Correspondence\b|Equal\s+contribution\b|"
    r"These\s+authors\b|This\b|We\b|Acknowledg\w*\b|Funded\s+by\b|"
    r"Supported\s+by\b|Code\b|Data\b|Project\s+page\b|GitHub\s+repo\b|"
    r"Unrelated\s+note\b)",
    re.IGNORECASE,
)
_AFFILIATION_EXCLUDED_TAGS = frozenset({"sup", "math"})
_AFFILIATION_EXCLUDED_CLASSES = frozenset(
    {
        "ltx_ERROR",
        "ltx_note_mark",
        "ltx_note_type",
        "ltx_contact_name",
        "ltx_font_typewriter",
        "ltx_phantom",
    }
)
_FALLBACK_EXCLUDED_CLASSES = frozenset(
    {
        "ltx_abstract",
        "ltx_authors",
        "ltx_note",
        "ltx_figure",
        "ltx_table",
        "ltx_tabular",
        "ltx_bibliography",
    }
)


def _class_names(node: Tag) -> frozenset[str]:
    classes = node.get("class")
    if classes is None:
        return frozenset()
    if isinstance(classes, str):
        return frozenset(classes.split())
    return frozenset(classes)


def _normalized_text(
    node: Tag,
    *,
    excluded_tags: frozenset[str] = frozenset(),
    excluded_classes: frozenset[str] = frozenset(),
    text_separator: str = " ",
) -> str:
    """Return normalized visible text, excluding selected nested markup."""
    parts: list[str] = []
    for text in node.find_all(string=True):
        parent = text.parent
        excluded = False
        while parent is not None and parent is not node:
            classes = _class_names(parent)
            if parent.name in excluded_tags or classes & excluded_classes:
                excluded = True
                break
            parent = parent.parent
        if not excluded:
            parts.append(str(text))
    return " ".join(text_separator.join(parts).split())


def _clean_affiliation_string(text: str) -> str:
    """Remove non-affiliation text while preserving institution punctuation."""
    text = " ".join(text.split())
    text = _EMAIL_RE.sub("", text)
    text = _CORRESPONDENCE_RE.sub("", text)
    text = re.sub(r"\(\s*\)", "", text)
    text = " ".join(text.split()).strip()
    text = re.sub(r"^(?:(?:&|,|;)\s*|\band\b\s*)+", "", text, flags=re.IGNORECASE)
    return text.strip(" ,;<>")


def _visible_affiliation_text(
    node: Tag, *, extra_excluded_classes: frozenset[str] = frozenset()
) -> str:
    text = _normalized_text(
        node,
        excluded_tags=_AFFILIATION_EXCLUDED_TAGS,
        excluded_classes=_AFFILIATION_EXCLUDED_CLASSES | extra_excluded_classes,
    )
    return _clean_affiliation_string(text)


def _is_body_section(node: Tag) -> bool:
    return node.name == "section" and any(
        _SECTION_CLASS_RE.fullmatch(name) for name in _class_names(node)
    )


def _is_frontmatter(node: Tag) -> bool:
    """Return whether a node precedes the first document body section."""
    current: Tag | None = node
    while isinstance(current, Tag):
        if _is_body_section(current):
            return False
        current = current.parent
    return node.find_previous("section", class_=_SECTION_CLASS_RE) is None


def _frontmatter_descendants(soup: BeautifulSoup) -> Iterator[PageElement]:
    """Yield frontmatter nodes without visiting the document body."""
    for node in soup.descendants:
        if isinstance(node, Tag) and _is_body_section(node):
            break
        yield node


def _is_excluded_fallback_node(node: Tag) -> bool:
    current: Tag | None = node
    while isinstance(current, Tag):
        classes = _class_names(current)
        if classes & _FALLBACK_EXCLUDED_CLASSES or any(
            "acknowledg" in name.lower() for name in classes
        ):
            return True
        current = current.parent
    return False


def _valid_unmarked_affiliation(text: str) -> bool:
    return bool(text) and _UNRELATED_NOTE_RE.match(text) is None


def _add_affiliations(
    target: dict[str, list[str]], author: str, affiliations: list[str]
) -> None:
    if not author:
        return
    retained = target.setdefault(author, [])
    for affiliation in affiliations:
        if affiliation and affiliation not in retained:
            retained.append(affiliation)


def _merge_affiliations(
    target: dict[str, list[str]], source: dict[str, list[str]]
) -> None:
    for author, affiliations in source.items():
        _add_affiliations(target, author, affiliations)


def _extract_inline_affiliations(soup: BeautifulSoup) -> dict[str, list[str]]:
    """Extract affiliation spans assigned to the most recent inline author."""
    result: dict[str, list[str]] = {}
    current_author: str | None = None
    nodes = soup.select(".ltx_personname, .ltx_contact.ltx_role_affiliation")
    for node in nodes:
        if "ltx_personname" in _class_names(node):
            if node.select_one(".ltx_tabular") is not None:
                current_author = None
                continue
            current_author = _normalized_text(
                node, excluded_classes=frozenset({"ltx_role_affiliation"})
            )
            _add_affiliations(result, current_author, [])
            continue

        if current_author is not None:
            affiliation = _normalized_text(
                node, excluded_classes=frozenset({"ltx_contact_name"})
            )
            _add_affiliations(result, current_author, [affiliation])
    return result


def _extract_table_affiliations(
    table: Tag, candidate_authors: frozenset[str] | None = None
) -> dict[str, list[str]]:
    """Align bold name rows and affiliation rows in one author table."""
    result: dict[str, list[str]] = {}
    current_authors: list[str] = []
    for row in table.select(".ltx_tr"):
        cells = row.select(".ltx_td")
        if not cells:
            continue
        if any(cell.select_one(".ltx_font_bold") for cell in cells):
            current_authors = []
            for cell in cells:
                author = _normalized_text(
                    cell,
                    excluded_tags=frozenset({"sup"}),
                    excluded_classes=frozenset({"ltx_font_typewriter"}),
                )
                if candidate_authors is not None and author not in candidate_authors:
                    author = ""
                current_authors.append(author)
                _add_affiliations(result, author, [])
            continue
        if any(cell.select_one(".ltx_font_typewriter") for cell in cells):
            current_authors = []
            continue
        for author, cell in zip(current_authors, cells, strict=False):
            affiliation = _normalized_text(cell, excluded_tags=frozenset({"sup"}))
            _add_affiliations(result, author, [affiliation])
    return result


def _extract_tabular_affiliations(soup: BeautifulSoup) -> dict[str, list[str]]:
    """Extract tables nested in person-name containers."""
    result: dict[str, list[str]] = {}
    for person in soup.select(".ltx_personname"):
        for table in person.select(".ltx_tabular"):
            _merge_affiliations(result, _extract_table_affiliations(table))
    return result


def _extract_standalone_tabular_affiliations(
    soup: BeautifulSoup, authors: list[str]
) -> dict[str, list[str]]:
    """Extract standalone tables only for exact candidate-name cells."""
    result: dict[str, list[str]] = {}
    candidates = frozenset(" ".join(author.split()) for author in authors)
    if not candidates:
        return result
    for table in soup.select(".ltx_tabular"):
        if table.find_parent(class_="ltx_personname") is not None:
            continue
        if not _is_frontmatter(table):
            continue
        extracted = _extract_table_affiliations(table, candidates)
        _merge_affiliations(result, extracted)
    return result


def _numbered_note_affiliations(note: Tag) -> dict[str, str]:
    """Read numeric references and affiliation text from one footnote."""
    content = note.select_one(".ltx_note_content") or note
    affiliations: dict[str, str] = {}
    reference: str | None = None
    parts: list[str] = []

    def retain_current() -> None:
        if reference is None:
            return
        text = " ".join(" ".join(parts).split())
        text = _CORRESPONDENCE_RE.sub("", text).strip()
        if reference and text:
            affiliations[reference] = text

    for child in content.children:
        if (
            isinstance(child, Tag)
            and child.name == "sup"
            and "ltx_sup" in _class_names(child)
        ):
            retain_current()
            reference = _normalized_text(child)
            if not reference.isdecimal():
                reference = None
            parts = []
            continue
        if reference is None:
            continue
        if isinstance(child, NavigableString):
            parts.append(str(child))
        elif isinstance(child, Tag):
            parts.append(
                _normalized_text(
                    child,
                    excluded_tags=frozenset({"sup"}),
                    excluded_classes=frozenset({"ltx_note_mark", "ltx_note_type"}),
                )
            )
    retain_current()
    return affiliations


def _next_superscript_sibling(node: Tag) -> Tag | None:
    sibling = node.next_sibling
    while isinstance(sibling, NavigableString) and not str(sibling).strip():
        sibling = sibling.next_sibling
    if (
        not isinstance(sibling, Tag)
        or sibling.name != "sup"
        or "ltx_sup" not in _class_names(sibling)
    ):
        return None
    return sibling


def _extract_numbered_affiliations(soup: BeautifulSoup) -> dict[str, list[str]]:
    """Map bold authors to affiliations through numeric note references."""
    result: dict[str, list[str]] = {}
    for note in soup.select(".ltx_role_footnotetext"):
        affiliations = _numbered_note_affiliations(note)
        if not affiliations:
            continue
        name_nodes = note.find_all_previous("span", class_="ltx_font_bold")
        for name_node in reversed(name_nodes):
            if "ltx_text" not in _class_names(name_node):
                continue
            marker = _next_superscript_sibling(name_node)
            if marker is None:
                continue
            marker_text = _normalized_text(marker)
            if re.fullmatch(r"[\d\s,]+", marker_text) is None:
                continue
            references = [
                reference
                for reference in re.findall(r"\d+", marker_text)
                if reference in affiliations
            ]
            if references:
                author = _normalized_text(name_node)
                _add_affiliations(
                    result, author, [affiliations[ref] for ref in references]
                )
    return result


def _custom_affiliation_references(soup: BeautifulSoup) -> dict[str, str]:
    """Read direct numeric references from custom affiliation paragraphs."""
    affiliations: dict[str, str] = {}
    for node in _frontmatter_descendants(soup):
        if not isinstance(node, Tag) or "ltx_text" not in _class_names(node):
            continue
        parent = node.parent
        if not isinstance(parent, Tag) or "ltx_p" not in _class_names(parent):
            continue
        if node.find_parent(class_="ltx_font_bold"):
            continue
        marker = next(
            (
                child
                for child in node.children
                if isinstance(child, Tag)
                and child.name == "sup"
                and "ltx_sup" in _class_names(child)
            ),
            None,
        )
        if marker is None:
            continue
        reference = _normalized_text(marker, excluded_tags=frozenset({"math"}))
        if not reference.isdecimal():
            continue
        affiliation = _visible_affiliation_text(node)
        if _valid_unmarked_affiliation(affiliation):
            affiliations[reference] = affiliation
    return affiliations


def _extract_custom_numbered_affiliations(
    soup: BeautifulSoup, authors: list[str]
) -> dict[str, list[str]]:
    """Map clean candidate names through nested numeric superscripts."""
    affiliations = _custom_affiliation_references(soup)
    candidates = {" ".join(author.split()) for author in authors}
    references_by_author: dict[str, list[str]] = {}
    if not affiliations or not candidates:
        return {}

    for node in _frontmatter_descendants(soup):
        if not isinstance(node, Tag) or "ltx_text" not in _class_names(node):
            continue
        marker = node.find("sup", class_="ltx_sup")
        if marker is None:
            continue
        candidate = _normalized_text(
            node,
            excluded_tags=_AFFILIATION_EXCLUDED_TAGS,
            excluded_classes=frozenset({"ltx_ERROR"}),
            text_separator="",
        )
        if candidate not in candidates:
            continue
        marker_text = _normalized_text(marker, excluded_tags=frozenset({"math"}))
        references = [
            reference
            for reference in re.findall(r"\d+", marker_text)
            if reference in affiliations
        ]
        if references:
            references_by_author.setdefault(candidate, references)

    result: dict[str, list[str]] = {}
    for author in authors:
        candidate = " ".join(author.split())
        references = references_by_author.get(candidate, [])
        if references:
            _add_affiliations(
                result, candidate, [affiliations[ref] for ref in references]
            )
    return result


def _extract_thanks_affiliation(note: Tag) -> str | None:
    content = note.select_one(".ltx_note_content") or note
    text = _visible_affiliation_text(content)
    text = _THANKS_TRAILING_RE.sub("", text)
    text = _clean_affiliation_string(text).strip(" .")
    return text if _valid_unmarked_affiliation(text) else None


def _extract_plain_author_affiliation(person: Tag, authors: list[str]) -> str | None:
    text = _visible_affiliation_text(
        person,
        extra_excluded_classes=frozenset(
            {"ltx_note", "ltx_author_notes", "ltx_role_affiliation"}
        ),
    )
    for author in sorted(authors, key=len, reverse=True):
        text = text.replace(" ".join(author.split()), "")
    text = _clean_affiliation_string(text)
    return text if _valid_unmarked_affiliation(text) else None


def _supported_affiliation_paragraph(paragraph: Tag) -> bool:
    if _is_excluded_fallback_node(paragraph):
        return False
    if "ltx_align_center" in _class_names(paragraph):
        return True
    parent = paragraph.parent
    if isinstance(parent, Tag) and "ltx_align_center" in _class_names(parent):
        return True
    return paragraph.find_parent(class_="ltx_logical-block") is not None


def _numeric_superscript(node: Tag) -> bool:
    return (
        node.name == "sup"
        and "ltx_sup" in _class_names(node)
        and _normalized_text(node, excluded_tags=frozenset({"math"})).isdecimal()
    )


def _paragraph_affiliations(paragraph: Tag) -> list[str]:
    """Split one supported paragraph at numeric references or line breaks."""
    if not _is_frontmatter(paragraph) or not _supported_affiliation_paragraph(
        paragraph
    ):
        return []
    children = list(paragraph.children)
    has_numeric_marker = any(
        isinstance(child, Tag) and _numeric_superscript(child) for child in children
    )
    has_break = any(isinstance(child, Tag) and child.name == "br" for child in children)
    if not has_numeric_marker and not has_break:
        if paragraph.find("sup", class_="ltx_sup") is not None:
            return []
        text = _visible_affiliation_text(paragraph)
        return [text] if _valid_unmarked_affiliation(text) else []

    result: list[str] = []
    parts: list[str] = []
    saw_numeric_marker = False

    def retain_current() -> None:
        text = _clean_affiliation_string(" ".join(parts))
        parts.clear()
        if _valid_unmarked_affiliation(text):
            result.append(text)

    for child in children:
        if isinstance(child, NavigableString):
            parts.append(str(child))
            continue
        if not isinstance(child, Tag):
            continue
        if child.name == "sup":
            if _numeric_superscript(child):
                if saw_numeric_marker:
                    retain_current()
                else:
                    parts.clear()
                saw_numeric_marker = True
            continue
        if child.name == "br":
            retain_current()
            continue
        parts.append(
            _normalized_text(
                child,
                excluded_tags=_AFFILIATION_EXCLUDED_TAGS,
                excluded_classes=_AFFILIATION_EXCLUDED_CLASSES,
            )
        )
    retain_current()
    return result


def _extract_unmarked_affiliations(
    soup: BeautifulSoup, authors: list[str]
) -> list[str]:
    """Extract Option B institutions in frontmatter source order."""
    result: list[str] = []
    selector = (
        ".ltx_note_frontmatter.ltx_role_thanks, "
        ".ltx_authors .ltx_personname, "
        ".ltx_authors .ltx_contact.ltx_role_email, "
        "p.ltx_p"
    )
    for node in soup.select(selector):
        if not _is_frontmatter(node):
            continue
        classes = _class_names(node)
        extracted: list[str] = []
        if "ltx_role_thanks" in classes:
            affiliation = _extract_thanks_affiliation(node)
            if affiliation is not None:
                extracted.append(affiliation)
        elif "ltx_personname" in classes:
            affiliation = _extract_plain_author_affiliation(node, authors)
            if affiliation is not None:
                extracted.append(affiliation)
        elif "ltx_role_email" in classes:
            affiliation = _visible_affiliation_text(node)
            if _valid_unmarked_affiliation(affiliation):
                extracted.append(affiliation)
        elif node.name == "p":
            extracted.extend(_paragraph_affiliations(node))
        for affiliation in extracted:
            if affiliation not in result:
                result.append(affiliation)
    return result


def _extract_affiliations(
    html: str, authors: list[str] | None = None
) -> dict[str, list[str]]:
    """Author -> affiliation pairs from supported arXiv HTML layouts."""
    soup = BeautifulSoup(html, "html.parser")
    candidate_authors = list(authors) if authors is not None else []
    result: dict[str, list[str]] = {}
    for extracted in (
        _extract_inline_affiliations(soup),
        _extract_numbered_affiliations(soup),
        _extract_tabular_affiliations(soup),
        _extract_standalone_tabular_affiliations(soup, candidate_authors),
        _extract_custom_numbered_affiliations(soup, candidate_authors),
    ):
        _merge_affiliations(result, extracted)
    if any(result.values()) or not candidate_authors:
        return result

    shared = _extract_unmarked_affiliations(soup, candidate_authors)
    if not shared:
        return result
    return {
        candidate: list(shared)
        for author in candidate_authors
        if (candidate := " ".join(author.split()))
    }


class ArxivHtmlAffiliationFetcherCore:
    """Attaches author affiliations and true publication dates.

    Pass-through by count: every candidate is returned. Two in-flight
    fields change: `affiliations` (None when unknown) and
    `publication_date`, set from the arXiv Atom API's `published` field —
    the FIRST submission date, not the last revision. On Atom API failure
    the date stays None rather than a wrong value. Fetching is paced:
    `request_delay_seconds` between requests.
    """

    _ATOM_API_URL = "https://export.arxiv.org/api/query"

    def __init__(
        self,
        http_client: httpx.Client,
        request_delay_seconds: float = 1.0,
    ) -> None:
        self.http_client = http_client
        self.request_delay_seconds = request_delay_seconds

    def _fetch_first_publication_date(self, arxiv_id: str) -> str | None:
        """First-publication date (YYYY-MM-DD) from the Atom API; None on failure.

        `published` is the original submission date; `updated` would be the
        last revision, which is NOT what the pipeline stores.
        """
        ns = {"a": "http://www.w3.org/2005/Atom"}
        try:
            r: httpx.Response = self.http_client.get(
                self._ATOM_API_URL, params={"id_list": arxiv_id}
            )
            r.raise_for_status()
            root = ET.fromstring(r.text)
            entry = root.find("a:entry", ns)
            if entry is None:
                logger.warning("Atom API returned no entry for %s", arxiv_id)
                return None
            published = entry.find("a:published", ns)
            if published is None or not published.text:
                return None
            return published.text[:10]  # YYYY-MM-DD
        except Exception as exc:  # pylint: disable=broad-exception-caught
            logger.warning("publication-date fetch failed for '%s': %s", arxiv_id, exc)
            return None

    def fetch_affiliations(
        self, data: PaperCandidateCollection
    ) -> tuple[PaperCandidateCollection, list[str]]:
        t_start = time.monotonic()
        fetched = 0
        with_affiliations = 0
        dated = 0
        unknown: list[str] = []
        undated: list[str] = []
        total = len(data.papers)

        for i, paper in enumerate(data.papers, 1):
            if paper.arxiv_id is None:
                unknown.append(paper.title)
                continue

            # True first-publication date from the Atom API (one request).
            date = self._fetch_first_publication_date(paper.arxiv_id)
            if date is not None:
                paper.publication_date = date
                dated += 1
            else:
                undated.append(paper.title)

            url = f"https://arxiv.org/html/{paper.arxiv_id}v1"
            try:
                r: httpx.Response = self.http_client.get(url)
                r.raise_for_status()
                html = r.text
            except Exception as exc:  # pylint: disable=broad-exception-caught
                logger.warning(
                    "affiliation fetch failed for '%s' (%s): %s",
                    paper.title,
                    url,
                    exc,
                )
                unknown.append(paper.title)
                paper.affiliations = None
                if i < total:
                    time.sleep(self.request_delay_seconds)
                continue

            fetched += 1
            affs = _extract_affiliations(html, paper.authors)
            if any(affs.values()):
                paper.affiliations = affs
                with_affiliations += 1
            else:
                paper.affiliations = None
                unknown.append(paper.title)

            if i < total:
                time.sleep(self.request_delay_seconds)

        update_count = sum(1 for p in data.papers if p.announce_type == "replace")
        lines = [
            (
                f"Papers: {total}, fetched: {fetched}, with affiliations: "
                f"{with_affiliations}, affiliations unknown: {len(unknown)}, "
                f"dated from Atom API: {dated}, undated: {len(undated)}, "
                f"updates (announce type 'replace'): {update_count}"
            ),
            "Affiliations unknown for:",
        ]
        lines.extend(f"- {t}" for t in unknown)
        if undated:
            lines.append("Publication date unavailable for:")
            lines.extend(f"- {t}" for t in undated)
        lines.append(f"(stage took {time.monotonic() - t_start:.1f}s)")
        return data, lines
