"""Controlled arXiv HTML affiliation layout tests for issue #32."""

from unittest.mock import MagicMock

import pytest

from comourat.collectors.arxiv_html_affiliations import (
    ArxivHtmlAffiliationFetcherCore,
    _extract_affiliations,
)
from comourat.models import PaperCandidate, PaperCandidateCollection

NUMBERED_NOTES_HTML = """
<article class="ltx_document">
<p class="ltx_p ltx_align_center">
<span class="ltx_text ltx_font_bold">Faraz Tahmasebi</span>
<sup class="ltx_sup">1</sup>
<span class="ltx_text ltx_font_bold">Michael Pellauer</span>
<sup class="ltx_sup">2</sup>
<span class="ltx_text ltx_font_bold">Hyoukjun Kwon</span>
<sup class="ltx_sup">1</sup>
<span class="ltx_text ltx_font_bold">Sitao Huang</span>
<sup class="ltx_sup">1</sup>
</p>
<span class="ltx_note ltx_role_footnotetext">
<sup class="ltx_note_mark">†</sup>
<span class="ltx_note_outer"><span class="ltx_note_content">
<sup class="ltx_note_mark">†</sup>
<span class="ltx_note_type">footnotetext: </span>
<sup class="ltx_sup">1</sup>Department of Computer Science, University of
California, Irvine, CA, USA
<sup class="ltx_sup">2</sup>NVIDIA, USA.
Correspondence to: Faraz Tahmasebi &lt;tahmasef@uci.edu&gt;.
</span></span></span>
<div class="ltx_abstract">Abstract</div>
</article>
"""


TABULAR_AUTHORS_HTML = """
<article class="ltx_document ltx_authors_1line">
<div class="ltx_authors"><span class="ltx_creator ltx_role_author">
<span class="ltx_personname"><span class="ltx_tabular ltx_align_top">
<span class="ltx_tbody">
<span class="ltx_tr">
<span class="ltx_td"><span class="ltx_p"><span class="ltx_text ltx_font_bold">Anna Kuzina</span></span></span>
<span class="ltx_td"><span class="ltx_p"><span class="ltx_text ltx_font_bold">Mart van Baalen</span></span></span>
</span>
<span class="ltx_tr">
<span class="ltx_td"><span class="ltx_p">Qualcomm AI Research<sup class="ltx_sup">‡</sup></span></span>
<span class="ltx_td"><span class="ltx_p">Qualcomm AI Research</span></span>
</span>
<span class="ltx_tr">
<span class="ltx_td"><span class="ltx_p"><span class="ltx_text ltx_font_typewriter">akuzina@qti.qualcomm.com</span></span></span>
<span class="ltx_td"><span class="ltx_p"><span class="ltx_text ltx_font_typewriter">mart@qti.qualcomm.com</span></span></span>
</span>
<span class="ltx_tr">
<span class="ltx_td"><span class="ltx_p"><span class="ltx_text ltx_font_bold">Paul N. Whatmough</span></span></span>
<span class="ltx_td"><span class="ltx_p"><span class="ltx_text ltx_font_bold">Babak Ehteshami Bejnordi</span></span></span>
</span>
<span class="ltx_tr">
<span class="ltx_td"><span class="ltx_p">Qualcomm AI Research</span></span>
<span class="ltx_td"><span class="ltx_p">NVIDIA</span></span>
</span>
<span class="ltx_tr">
<span class="ltx_td"><span class="ltx_p"><span class="ltx_text ltx_font_typewriter">pwhatmou@qti.qualcomm.com</span></span></span>
<span class="ltx_td"><span class="ltx_p"><span class="ltx_text ltx_font_typewriter">babakint@gmail.com</span></span></span>
</span>
</span></span></span></span></div>
<span class="ltx_note ltx_role_footnotetext"><span class="ltx_note_content">
<sup class="ltx_note_mark">3</sup>Qualcomm AI Research is an initiative of Qualcomm Technologies, Inc.
</span></span>
</article>
"""


def _fetch_affiliations(html: str, authors: list[str] | None = None):
    candidate = PaperCandidate(
        title="Controlled paper",
        authors=["Alice"] if authors is None else authors,
        arxiv_id="2401.00001",
    )
    atom_response = MagicMock()
    atom_response.text = (
        '<feed xmlns="http://www.w3.org/2005/Atom"><entry>'
        "<published>2024-01-15T00:00:00Z</published>"
        "</entry></feed>"
    )
    html_response = MagicMock()
    html_response.text = html
    http_client = MagicMock()
    http_client.get.side_effect = [atom_response, html_response]

    return ArxivHtmlAffiliationFetcherCore(
        http_client=http_client, request_delay_seconds=0
    ).fetch_affiliations(PaperCandidateCollection(papers=[candidate]))


def _inline_author_block(author: str, affiliations: list[str]) -> str:
    affiliation_html = "".join(
        '<span class="ltx_contact ltx_role_affiliation">'
        '<span class="ltx_contact_name">Affiliation: </span>'
        f"{affiliation}</span>"
        for affiliation in affiliations
    )
    return (
        '<span class="ltx_creator ltx_role_author">'
        f'<span class="ltx_personname">{author}</span>'
        '<span class="ltx_note ltx_note_frontmatter ltx_role_thanks">'
        '<span class="ltx_note_content"><span class="ltx_text ltx_font_bold">'
        "Corresponding author.</span></span></span>"
        '<span class="ltx_author_notes"><span class="ltx_author_notes_content">'
        f"{affiliation_html}"
        '<span class="ltx_contact ltx_role_email">'
        '<span class="ltx_contact_name">Email: </span>'
        '<span class="ltx_text ltx_font_typewriter">author@example.test</span>'
        "</span></span></span></span>"
    )


def test_inline_affiliations_keep_order_and_remove_exact_duplicates():
    html = """
    <span class="ltx_personname">Alice</span>
    <span class="ltx_contact ltx_role_affiliation"><span class="ltx_contact_name">
    Affiliation: </span>University of Somewhere</span>
    <span class="ltx_contact ltx_role_affiliation"><span class="ltx_contact_name">
    Affiliation: </span>Research Lab</span>
    <span class="ltx_contact ltx_role_affiliation"><span class="ltx_contact_name">
    Affiliation: </span>Research Lab</span>
    <span class="ltx_personname">Bob</span>
    <span class="ltx_contact ltx_role_affiliation"><span class="ltx_contact_name">
    Affiliation: </span>Other Institute</span>
    """

    assert _extract_affiliations(html) == {
        "Alice": ["University of Somewhere", "Research Lab"],
        "Bob": ["Other Institute"],
    }


NORTHEASTERN_AFFILIATION = (
    "School of Computer Science and Engineering, Northeastern University, "
    "Shenyang, China"
)


@pytest.mark.parametrize(
    ("arxiv_id", "expected"),
    [
        (
            "2611.27741",
            {
                "Yao Tong": [
                    "Hangzhou Institute for Advanced Study",
                    "University of Chinese Academy of Sciences",
                    "Hangzhou, China",
                ],
                "Jiaxin Qi": [
                    "Computer Network Information Center",
                    "Chinese Academy of Sciences",
                    "Beijing, China",
                ],
                "Dingyu Zhang": [
                    "Hangzhou Institute for Advanced Study",
                    "University of Chinese Academy of Sciences",
                    "Hangzhou, China",
                ],
                "Jianqiang Huang": [
                    "Computer Network Information Center",
                    "Chinese Academy of Sciences",
                    "Beijing, China",
                ],
            },
        ),
        (
            "2611.27712",
            {
                "Xinyu Wang": [NORTHEASTERN_AFFILIATION],
                "Yingfeng Luo": [NORTHEASTERN_AFFILIATION],
                "Yuxin Gao": [NORTHEASTERN_AFFILIATION],
                "Anxiang Ma": [
                    NORTHEASTERN_AFFILIATION,
                    "NiuTrans Research, Shenyang, China",
                ],
                "Jingbo Zhu": [
                    NORTHEASTERN_AFFILIATION,
                    "NiuTrans Research, Shenyang, China",
                ],
                "Tong Xiao": [
                    NORTHEASTERN_AFFILIATION,
                    "NiuTrans Research, Shenyang, China",
                ],
            },
        ),
        (
            "2611.27100",
            {
                "Chenruo Liu": ["New York University"],
                "Quan Zhang": ["Michigan State University"],
                "Qi Lei": ["New York University"],
            },
        ),
    ],
)
def test_known_good_inline_examples_keep_their_mappings(arxiv_id, expected):
    html = '<div class="ltx_authors">'
    html += "".join(
        _inline_author_block(author, affiliations)
        for author, affiliations in expected.items()
    )
    html += "</div>"

    assert _extract_affiliations(html) == expected, arxiv_id


def test_numbered_note_affiliations_map_shared_and_distinct_references():
    affiliations = _extract_affiliations(NUMBERED_NOTES_HTML)

    assert list(affiliations) == [
        "Faraz Tahmasebi",
        "Michael Pellauer",
        "Hyoukjun Kwon",
        "Sitao Huang",
    ]
    california = (
        "Department of Computer Science, University of California, Irvine, CA, USA"
    )
    assert affiliations == {
        "Faraz Tahmasebi": [california],
        "Michael Pellauer": ["NVIDIA, USA."],
        "Hyoukjun Kwon": [california],
        "Sitao Huang": [california],
    }
    assert all(
        "Correspondence" not in affiliation
        for values in affiliations.values()
        for affiliation in values
    )


def test_tabular_affiliations_align_by_column_and_skip_emails_and_notes():
    assert _extract_affiliations(TABULAR_AUTHORS_HTML) == {
        "Anna Kuzina": ["Qualcomm AI Research"],
        "Mart van Baalen": ["Qualcomm AI Research"],
        "Paul N. Whatmough": ["Qualcomm AI Research"],
        "Babak Ehteshami Bejnordi": ["NVIDIA"],
    }


def test_all_empty_affiliation_lists_are_unknown():
    result, lines = _fetch_affiliations('<span class="ltx_personname">Alice</span>')

    assert result.papers[0].affiliations is None
    assert result.papers[0].publication_date == "2024-01-15"
    assert "with affiliations: 0" in lines[0]
    assert "- Controlled paper" in lines


def test_partial_affiliations_retain_empty_author_lists():
    result, lines = _fetch_affiliations(
        '<span class="ltx_personname">Alice</span>'
        '<span class="ltx_contact ltx_role_affiliation">'
        '<span class="ltx_contact_name">Affiliation: </span>University</span>'
        '<span class="ltx_personname">Bob</span>'
    )

    assert result.papers[0].affiliations == {"Alice": ["University"], "Bob": []}
    assert "with affiliations: 1" in lines[0]
    assert "- Controlled paper" not in lines


STANDALONE_TABLE_AUTHORS = ["Akshat Valse", "Mahdi Samani", "Ali Jannesari"]
STANDALONE_TABLE_AFFILIATIONS = [
    "Department of Computer Science",
    "Iowa State University",
]
STANDALONE_TABLE_HTML = """
<article class="ltx_document">
<h1 class="ltx_title ltx_title_document">Standalone author table</h1>
<div class="ltx_abstract"><p class="ltx_p">Abstract text.</p></div>
<table class="ltx_tabular ltx_centering ltx_align_middle">
<tbody class="ltx_tbody">
<tr class="ltx_tr">
<td class="ltx_td"><span class="ltx_text ltx_font_bold">Akshat Valse</span></td>
<td class="ltx_td"><span class="ltx_text ltx_font_bold">Mahdi Samani</span></td>
<td class="ltx_td"><span class="ltx_text ltx_font_bold">Ali Jannesari</span></td>
</tr>
<tr class="ltx_tr">
<td class="ltx_td">Department of Computer Science</td>
<td class="ltx_td">Department of Computer Science</td>
<td class="ltx_td">Department of Computer Science</td>
</tr>
<tr class="ltx_tr">
<td class="ltx_td">Iowa State University</td>
<td class="ltx_td">Iowa State University</td>
<td class="ltx_td">Iowa State University</td>
</tr>
<tr class="ltx_tr">
<td class="ltx_td"><span class="ltx_font_typewriter">avalse@iastate.edu</span></td>
<td class="ltx_td"><span class="ltx_font_typewriter">msamani@iastate.edu</span></td>
<td class="ltx_td"><span class="ltx_font_typewriter">jannesar@iastate.edu</span></td>
</tr>
</tbody>
</table>
<section class="ltx_section"><p class="ltx_p">Body text.</p></section>
</article>
"""


def _custom_author(name: str, reference: str, *, math_marker: bool = False) -> str:
    math = (
        '<math class="ltx_Math"><semantics><mo>∗</mo>'
        '<annotation encoding="application/x-tex">\\ast</annotation>'
        "</semantics></math>"
        if math_marker
        else ""
    )
    return (
        '<span class="ltx_text">'
        f'{name}<sup class="ltx_sup">'
        f'<span class="ltx_text ltx_font_medium">{reference}</span>{math}</sup>'
        "</span>"
    )


CUSTOM_NUMBERED_AUTHORS = [
    "Zhixuan Liu",
    "Ziyue Xu",
    "Yixing Zhang",
    "Zhuoyu Wu",
    "Yufan Deng",
    "Ruiyang Si",
    "Kewei Zhang",
    "Zhen Dong",
    "Yuqi Su",
    "Daquan Zhou",
]
CUSTOM_NUMBERED_HTML = (
    """
<article class="ltx_document">
<div class="ltx_para ltx_align_center"><p class="ltx_p">
<span class="ltx_text ltx_font_bold">
"""
    + "".join(
        [
            _custom_author("Zhixuan Liu", "1", math_marker=True),
            _custom_author("Ziyue Xu", "1", math_marker=True),
            _custom_author("Yixing Zhang", "1", math_marker=True),
            _custom_author("Zhuoyu Wu", "1,2", math_marker=True),
            _custom_author("Yufan Deng", "1"),
        ]
    )
    + """
</span></p></div>
<div class="ltx_para ltx_align_center"><p class="ltx_p">
<span class="ltx_text ltx_font_bold">
"""
    + "".join(
        [
            _custom_author("Ruiyang Si", "1"),
            _custom_author("Kewei Zhang", "1"),
            _custom_author("Zhen Dong", "3"),
            _custom_author("Yuqi Su", "1†"),
            _custom_author("Daquan Zhou", "1†"),
        ]
    )
    + """
</span></p></div>
<div class="ltx_para ltx_align_center"><p class="ltx_p">
<span class="ltx_text"><sup class="ltx_sup">1</sup>DAGroup, Peking University</span>
<span class="ltx_text"><sup class="ltx_sup">2</sup>Monash University</span>
<span class="ltx_text"><sup class="ltx_sup">3</sup>UCSB</span>
</p></div>
<div class="ltx_para ltx_align_center"><p class="ltx_p">
<sup class="ltx_sup">∗</sup>Equal Contribution,
<sup class="ltx_sup">†</sup>Corresponding Authors
</p></div>
<section class="ltx_section"><p class="ltx_p">Body text.</p></section>
</article>
"""
)
CUSTOM_NUMBERED_EXPECTED = {
    author: ["DAGroup, Peking University"] for author in CUSTOM_NUMBERED_AUTHORS
}
CUSTOM_NUMBERED_EXPECTED["Zhuoyu Wu"] = [
    "DAGroup, Peking University",
    "Monash University",
]
CUSTOM_NUMBERED_EXPECTED["Zhen Dong"] = ["UCSB"]


def _shared_affiliations(
    authors: list[str], affiliations: list[str]
) -> dict[str, list[str]]:
    return {author: list(affiliations) for author in authors}


THANKS_AFFILIATION_AUTHORS = ["Jun He", "Deying Yu"]
THANKS_AFFILIATION_HTML = """
<article class="ltx_document">
<div class="ltx_authors">
<span class="ltx_creator ltx_role_author"><span class="ltx_personname">Jun&nbsp;He</span></span>
<span class="ltx_creator ltx_role_author"><span class="ltx_personname">Deying&nbsp;Yu</span>
<span class="ltx_note ltx_note_frontmatter ltx_role_thanks">
<sup class="ltx_note_mark">†</sup><span class="ltx_note_content">
<sup class="ltx_note_mark">†</sup><span class="ltx_note_type">thanks: </span>
OpenKedge Research ({junhe,deying}@openkedge.io). This work builds on earlier research
<cite class="ltx_cite">[<a class="ltx_ref">1</a>]</cite>. Code is described in Appendix F.
</span></span></span>
</div>
<section class="ltx_section"><p class="ltx_p">Body text.</p></section>
</article>
"""

MIXED_PLAIN_TEXT_AUTHORS = [
    "Ziwen Zhao",
    "Haowei He",
    "Shuangyong Song",
    "Menglin Yang",
]
MIXED_PLAIN_TEXT_AFFILIATIONS = [
    "The Hong Kong University of Science and Technology (Guangzhou)",
    "Xingchen AGI Lab, China Telecom",
]
MIXED_PLAIN_TEXT_HTML = """
<article class="ltx_document">
<div class="ltx_authors">
<span class="ltx_creator ltx_role_author"><span class="ltx_personname">Ziwen Zhao</span></span>
<span class="ltx_creator ltx_role_author"><span class="ltx_personname">Haowei He</span></span>
<span class="ltx_creator ltx_role_author"><span class="ltx_personname">
Shuangyong Song &amp; Menglin Yang
<span class="ltx_text"><img alt="[Uncaptioned image]" class="ltx_graphics"/></span>
The Hong Kong University of Science and Technology (Guangzhou)
</span>
<span class="ltx_author_notes"><span class="ltx_author_notes_content">
<span class="ltx_contact ltx_role_email"><span class="ltx_contact_name">Email: </span>
<a href="mailto:,%20">
<span class="ltx_text ltx_font_typewriter">{zzhao681}@connect.hkust-gz.edu.cn</span>,
<span class="ltx_text ltx_font_typewriter">{menglinyang}@hkust-gz.edu.cn</span>
Xingchen AGI Lab, China Telecom
<span class="ltx_text ltx_phantom">hidden</span>
<span class="ltx_text ltx_font_typewriter">{hehw1,songshy}@chinatelecom.cn</span>
</a></span></span></span></span>
</div>
<section class="ltx_section"><p class="ltx_p">Body text.</p></section>
</article>
"""

CENTERED_NUMBERED_AUTHORS = [
    "Meng Li",
    "Peisong Wang",
    "Hongli Wen",
    "Qinghao Hu",
    "Zhihui Wei",
    "Jian Cheng",
]
CENTERED_NUMBERED_AFFILIATIONS = [
    "Nanjing University of Science and Technology",
    "Institute of Automation, Chinese Academy of Sciences",
]
CENTERED_NUMBERED_AUTHOR_HTML = "".join(
    f'<span class="ltx_personname">{author}</span>'
    for author in CENTERED_NUMBERED_AUTHORS
)
CENTERED_NUMBERED_HTML = f"""
<article class="ltx_document">
<div class="ltx_authors">{CENTERED_NUMBERED_AUTHOR_HTML}</div>
<div class="ltx_abstract"><p class="ltx_p">Abstract text.</p></div>
<div class="ltx_logical-block ltx_align_bottom"><div class="ltx_para">
<p class="ltx_p ltx_align_center"><sup class="ltx_sup">1</sup>
Nanjing University of Science and Technology,
<sup class="ltx_sup">2</sup>Institute of Automation, Chinese Academy of Sciences</p>
<p class="ltx_p ltx_align_center">{{limeng2024, gswei}}@njust.edu.cn,
{{peisong.wang, jcheng}}@nlpr.ia.ac.cn</p>
</div></div>
<section class="ltx_section"><p class="ltx_p ltx_align_center">
<sup class="ltx_sup">3</sup>Body University</p></section>
</article>
"""

LOGICAL_BLOCK_AUTHORS = [
    "Jinchang Zhang",
    "Mingxuan Xia",
    "Ziyi Weng",
    "Gongsheng Yuan",
    "Lei Feng",
    "Zhen Zhu",
    "Peng Lu",
    "Haobo Wang",
]
LOGICAL_BLOCK_AFFILIATIONS = [
    "State Key Laboratory of Blockchain and Data Security, Zhejiang University",
    (
        "Innovation and Management Center, School of Software Technology(Ningbo), "
        "Zhejiang University"
    ),
    "Hangzhou High-Tech Zone (Binjiang) Institute of Blockchain and Data Security",
]
LOGICAL_BLOCK_AUTHOR_HTML = "".join(
    f'<span class="ltx_personname">{author}</span>'
    for author in LOGICAL_BLOCK_AUTHORS
    if author != "Peng Lu"
)
LOGICAL_BLOCK_AUTHOR_HTML += (
    '<span class="ltx_personname">Peng Lu'
    '<span class="ltx_ERROR undefined">\\corresponding</span></span>'
    '<span class="ltx_personname">Haobo Wang</span>'
)
LOGICAL_BLOCK_HTML = f"""
<article class="ltx_document">
<div class="ltx_authors">{LOGICAL_BLOCK_AUTHOR_HTML}</div>
<div class="ltx_abstract"><p class="ltx_p">Abstract text.</p></div>
<div class="ltx_logical-block ltx_align_bottom"><div class="ltx_para">
<p class="ltx_p ltx_align_center"><sup class="ltx_sup">1</sup>
State Key Laboratory of Blockchain and Data Security, Zhejiang University</p>
<p class="ltx_p ltx_align_center"><sup class="ltx_sup">2</sup>
Innovation and Management Center, School of Software Technology(Ningbo), Zhejiang University</p>
<p class="ltx_p ltx_align_center"><sup class="ltx_sup">3</sup>
Hangzhou High-Tech Zone (Binjiang) Institute of Blockchain and Data Security</p>
<p class="ltx_p ltx_align_center">{{zhangjinchang, xiamingxuan}}@zju.edu.cn</p>
</div></div>
<section class="ltx_section"><p class="ltx_p">Body text.</p></section>
</article>
"""

SHARED_LINES_AUTHORS = ["Yixiang Tang", "Qi Hao", "Pengyang Wang"]
SHARED_LINES_AFFILIATIONS = [
    "State Key Laboratory of Internet of Things for Smart City",
    "Department of Computer Science",
    "Faculty of Information Science and Computing, University of Macau",
]
SHARED_LINES_AUTHOR_HTML = "".join(
    f'<span class="ltx_personname">{author}</span>'
    for author in SHARED_LINES_AUTHORS
    if author != "Pengyang Wang"
)
SHARED_LINES_AUTHOR_HTML += """
<span class="ltx_personname">Pengyang Wang
<span class="ltx_note ltx_note_frontmatter ltx_role_thanks">
<span class="ltx_note_content"><sup class="ltx_note_mark">†</sup>
<span class="ltx_note_type">thanks: </span>Corresponding author.</span>
</span></span>
"""
SHARED_LINES_HTML = f"""
<article class="ltx_document">
<div class="ltx_authors">{SHARED_LINES_AUTHOR_HTML}</div>
<div class="ltx_abstract"><p class="ltx_p">Abstract text.</p></div>
<div class="ltx_para ltx_noindent ltx_align_center"><p class="ltx_p">
State Key Laboratory of Internet of Things for Smart City<br class="ltx_break"/>
Department of Computer Science<br class="ltx_break"/>
Faculty of Information Science and Computing, University of Macau
</p></div>
<div class="ltx_para ltx_align_center"><p class="ltx_p">
<a class="ltx_font_typewriter" href="mailto:mc55064@um.edu.mo">mc55064@um.edu.mo</a>
<a class="ltx_font_typewriter" href="mailto:qihao@um.edu.mo">qihao@um.edu.mo</a>
</p></div>
<section class="ltx_section"><p class="ltx_p">Body text.</p></section>
</article>
"""


def test_standalone_table_maps_affiliations_by_candidate_column():
    result = _extract_affiliations(STANDALONE_TABLE_HTML, STANDALONE_TABLE_AUTHORS)

    assert result == _shared_affiliations(
        STANDALONE_TABLE_AUTHORS, STANDALONE_TABLE_AFFILIATIONS
    )
    assert list(result) == STANDALONE_TABLE_AUTHORS


def test_custom_numbered_paragraphs_use_nested_references_and_clean_names():
    result = _extract_affiliations(CUSTOM_NUMBERED_HTML, CUSTOM_NUMBERED_AUTHORS)

    assert result == CUSTOM_NUMBERED_EXPECTED
    assert list(result) == CUSTOM_NUMBERED_AUTHORS
    assert all(
        marker not in author
        for author in result
        for marker in ("1", "2", "3", "∗", "†", "\\ast")
    )


def test_custom_numbered_parser_supports_names_split_across_inline_tags():
    html = CUSTOM_NUMBERED_HTML.replace(
        "Zhuoyu Wu", 'Zhuoyu <span class="ltx_text">W</span>u'
    )

    assert _extract_affiliations(html, CUSTOM_NUMBERED_AUTHORS) == (
        CUSTOM_NUMBERED_EXPECTED
    )


@pytest.mark.parametrize(
    ("arxiv_id", "html", "authors", "affiliations"),
    [
        (
            "2612.27765",
            THANKS_AFFILIATION_HTML,
            THANKS_AFFILIATION_AUTHORS,
            ["OpenKedge Research"],
        ),
        (
            "2612.28819",
            MIXED_PLAIN_TEXT_HTML,
            MIXED_PLAIN_TEXT_AUTHORS,
            MIXED_PLAIN_TEXT_AFFILIATIONS,
        ),
        (
            "2612.28182",
            CENTERED_NUMBERED_HTML,
            CENTERED_NUMBERED_AUTHORS,
            CENTERED_NUMBERED_AFFILIATIONS,
        ),
        (
            "2612.28357",
            LOGICAL_BLOCK_HTML,
            LOGICAL_BLOCK_AUTHORS,
            LOGICAL_BLOCK_AFFILIATIONS,
        ),
        (
            "2612.28907",
            SHARED_LINES_HTML,
            SHARED_LINES_AUTHORS,
            SHARED_LINES_AFFILIATIONS,
        ),
    ],
)
def test_option_b_frontmatter_layouts_share_clean_affiliations(
    arxiv_id, html, authors, affiliations
):
    result = _extract_affiliations(html, authors)

    assert result == _shared_affiliations(authors, affiliations), arxiv_id
    assert list(result) == authors
    assert all(
        excluded not in affiliation
        for values in result.values()
        for affiliation in values
        for excluded in (
            "@",
            "Corresponding author",
            "This work",
            "Body University",
            "\\corresponding",
        )
    )


@pytest.mark.parametrize(
    "trailing",
    [
        " This work builds on earlier research",
        ".We thank the reviewers",
    ],
    ids=["without-period", "without-space-after-period"],
)
def test_thanks_affiliation_removes_trailing_text_without_sentence_spacing(trailing):
    html = THANKS_AFFILIATION_HTML.replace(
        "). This work builds on earlier research", f"){trailing}"
    )

    assert _extract_affiliations(html, THANKS_AFFILIATION_AUTHORS) == (
        _shared_affiliations(THANKS_AFFILIATION_AUTHORS, ["OpenKedge Research"])
    )


def test_existing_explicit_mapping_precedes_unmarked_frontmatter():
    html = """
    <article class="ltx_document">
    <div class="ltx_authors"><span class="ltx_personname">Alice</span>
    <span class="ltx_contact ltx_role_affiliation">Explicit Institute</span></div>
    <div class="ltx_abstract"><p class="ltx_p">Abstract.</p></div>
    <div class="ltx_para ltx_align_center"><p class="ltx_p">
    <sup class="ltx_sup">1</sup>Fallback University</p></div>
    </article>
    """

    assert _extract_affiliations(html, ["Alice"]) == {"Alice": ["Explicit Institute"]}


def test_standalone_explicit_mapping_precedes_unmarked_frontmatter():
    html = STANDALONE_TABLE_HTML.replace(
        '<section class="ltx_section">',
        '<div class="ltx_para ltx_align_center"><p class="ltx_p">'
        '<sup class="ltx_sup">1</sup>Fallback University</p></div>'
        '<section class="ltx_section">',
    )

    assert _extract_affiliations(html, STANDALONE_TABLE_AUTHORS) == (
        _shared_affiliations(STANDALONE_TABLE_AUTHORS, STANDALONE_TABLE_AFFILIATIONS)
    )


CORRESPONDENCE_ONLY_HTML = """
<article class="ltx_document"><div class="ltx_authors">
<span class="ltx_personname">Alice</span>
<span class="ltx_note ltx_note_frontmatter ltx_role_thanks">
<span class="ltx_note_content"><sup class="ltx_note_mark">†</sup>
<span class="ltx_note_type">thanks: </span>Corresponding author.</span></span>
</div></article>
"""


@pytest.mark.parametrize(
    "html",
    [
        CORRESPONDENCE_ONLY_HTML,
        """
        <div class="ltx_authors"><span class="ltx_personname">Alice</span>
        <span class="ltx_author_notes"><span class="ltx_contact ltx_role_email">
        <span class="ltx_contact_name">Email: </span>
        <span class="ltx_font_typewriter">alice@example.test</span>
        </span></span></div>
        """,
        """
        <span class="ltx_personname">Alice</span>
        <div class="ltx_para ltx_align_center"><p class="ltx_p">
        <sup class="ltx_sup">1</sup>Equal contribution</p></div>
        """,
        """
        <span class="ltx_personname">Alice</span>
        <section class="ltx_section"><div class="ltx_para ltx_align_center">
        <p class="ltx_p"><sup class="ltx_sup">1</sup>Body University</p>
        </div></section>
        """,
        '<span class="ltx_personname">Alice</span><p class="ltx_p">No evidence.</p>',
    ],
    ids=[
        "correspondence-only",
        "email-only",
        "unrelated-note",
        "body-only",
        "no-affiliation",
    ],
)
def test_negative_controls_do_not_create_affiliations(html):
    result = _extract_affiliations(html, ["Alice"])

    assert not any(result.values())
    assert all(
        "University" not in affiliation and "contribution" not in affiliation
        for values in result.values()
        for affiliation in values
    )


def test_html_only_helper_call_remains_valid():
    assert _extract_affiliations(STANDALONE_TABLE_HTML) == {}


def test_fetcher_passes_candidate_authors_to_standalone_extraction():
    result, lines = _fetch_affiliations(STANDALONE_TABLE_HTML, STANDALONE_TABLE_AUTHORS)

    assert result.papers[0].affiliations == _shared_affiliations(
        STANDALONE_TABLE_AUTHORS, STANDALONE_TABLE_AFFILIATIONS
    )
    assert result.papers[0].publication_date == "2024-01-15"
    assert "with affiliations: 1" in lines[0]


def test_new_negative_control_retains_unknown_fetch_outcome():
    result, lines = _fetch_affiliations(CORRESPONDENCE_ONLY_HTML)

    assert result.papers[0].affiliations is None
    assert result.papers[0].publication_date == "2024-01-15"
    assert "with affiliations: 0" in lines[0]
    assert "- Controlled paper" in lines
