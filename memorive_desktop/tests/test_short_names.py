"""A paper's short name and the folder name made from it (platform/naming.py).

The paper's id stays DOC_<hash>; people read "Zhang2024 Sleep and memory". The titles below are of published
papers; the Chinese ones are made up for the test.
"""
from __future__ import annotations

import pytest

from memorive.platform import naming as n

PAPER = "DOC_7A2F91D0C8E6B145"


def _zotero(creators, date, title, short=""):
    return n.short_name(n.family_name(creators), n.publication_year(date), n.short_title(title, short))


def test_a_zotero_item_gives_family_name_year_and_short_title():
    assert _zotero([{"creatorType": "author", "lastName": "张", "firstName": "三"}], "2024年3月", "睡眠与记忆：一项纵向研究") == "张2024 睡眠与记忆"
    assert _zotero([{"creatorType": "author", "lastName": "欧阳", "firstName": "修"}], "2019-05-02", "厌氧膜生物反应器研究进展") \
        == "欧阳2019 厌氧膜生物反应器研究进展"  # a compound family name stays whole
    assert _zotero([{"creatorType": "author", "lastName": "van der Waals", "firstName": "J. D."}], "1873",
                   "Over de continuiteit van den gas- en vloeistoftoestand") == \
        "van der Waals1873 Over de continuiteit van den gas- en vloeistoftoestand"
    assert _zotero([{"creatorType": "author", "lastName": "Müller", "firstName": "Jörg"}], "2020", "Über Membranen",
                   short="Membranen") == "Müller2020 Membranen"  # Zotero's Short Title as it is
    assert _zotero([{"creatorType": "editor", "lastName": "Editor"}, {"creatorType": "author", "lastName": "Kim"}],
                   "2021", "Sleep") == "Kim2021 Sleep"  # the first author, not the editor


def test_without_a_family_name_or_a_year_the_short_title_alone():
    assert _zotero([{"creatorType": "author", "name": "World Health Organization"}], "n.d.",
                   "Guidelines for drinking-water quality") == "Guidelines for drinking-water quality"
    assert _zotero(["Smith, John"], "2020", "Sleep and memory") == "Sleep and memory"  # an older companion's strings
    assert _zotero([], "2020", "Sleep and memory") == "Sleep and memory"
    assert n.short_name("Smith", "2020", "") == "Smith2020"


def test_the_year_is_the_first_four_digit_year():
    assert n.publication_year("2020", "2019-11-03") == "2020"  # the formal year before the item's date
    assert n.publication_year("", "Published online 11 March 2019") == "2019"
    assert n.publication_year("vol. 12345") == ""


def test_a_short_title_is_the_main_title_within_its_length():
    assert n.short_title("Current trends in textile wastewater treatment—bibliometric review") == \
        "Current trends in textile wastewater treatment"
    assert n.short_title("Method X: A/B Testing in Practice") == "Method X"
    assert n.short_title("Combined anaerobic-aerobic treatment of azo dyes - A short review of bioreactor studies") == \
        "Combined anaerobic-aerobic treatment of azo dyes"
    long = n.short_title("Recover energy from domestic wastewater using anaerobic membrane bioreactor Operating "
                         "parameters optimization and energy balance analysis")
    assert long == "Recover energy from domestic wastewater using anaerobic…" and n.utf16_length(long) <= n.SHORT_TITLE_MAX
    assert n.short_title("  Review paper on   current technologies ") == "Review paper on current technologies"


def test_a_paper_without_a_bibliography_takes_its_short_name_from_the_file_name():
    assert n.short_name_of_file("Textiles wastewater treatment technology A review.pdf") == \
        "Textiles wastewater treatment technology A review"
    assert n.short_name_of_file(r"G:\papers\厌氧膜生物反应器处理市政污水研究进展.pdf") == "厌氧膜生物反应器处理市政污水研究进展"
    assert n.short_name_of_file("研究生开题报告（通用） .doc") == "研究生开题报告（通用）"
    assert n.short_name_of_file("Smith et al. 2020") == "Smith et al. 2020"  # no file extension to drop


@pytest.mark.parametrize("name, folder", [
    ("A/B: Does it work?", f"[{PAPER}] A_B - Does it work"),
    ("A\\B: Does it work?", f"[{PAPER}] A_B - Does it work"),
    ("Results...", f"[{PAPER}] Results"),
    ('**??<>|"', f"[{PAPER}]"),
    ("Line\x01one\ttwo\nthree", f"[{PAPER}] Lineone two three"),
])
def test_a_folder_name_windows_accepts(name, folder):
    assert n.disk_name(PAPER, name) == folder


def test_a_folder_name_stays_within_its_budget_in_utf16():
    folder = n.disk_name(PAPER, "Recent advances in the biodegradation of azo dyes")
    assert folder == f"[{PAPER}] Recent advances in the" and n.utf16_length(folder) <= n.FOLDER_NAME_MAX
    emoji = n.disk_name(PAPER, "🙂" * 20)
    assert n.utf16_length(emoji) <= n.FOLDER_NAME_MAX and emoji.endswith("🙂")  # no emoji cut in half
    chinese = n.disk_name(PAPER, "处理实际纺织废水的厌氧膜生物反应器的性能及膜污染物特征")
    assert n.utf16_length(chinese) == n.FOLDER_NAME_MAX


def test_a_path_too_deep_for_the_budget_is_seen():
    deep = "D:\\" + "\\".join(["a very long folder name of the data"] * 6)
    folder = n.disk_name(PAPER, "Recent advances in the biodegradation of azo dyes")
    assert n.path_fits("D:\\Memorive", folder, "[Card].md")
    assert not n.path_fits(deep, folder, "structure", "pages", "page-0001.png")
