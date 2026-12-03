import pytest

from artist_collector.filter.classify import classify
from artist_collector.filter.normalize import normalize
from artist_collector.models import ExclusionReason


def _classify(title: str, duration: int | None = 240, keep: set[ExclusionReason] | None = None):
    return classify(normalize(title), duration, frozenset(keep or set()))


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("Song", None),
        ("Live and Let Die", None),
        ("Song (Album Version)", None),
        ("Song (Remastered 2011)", None),
        ("Song (Deluxe Edition)", None),
        ("Song (Live)", ExclusionReason.LIVE),
        ("Song (Live at Wembley)", ExclusionReason.LIVE),
        ("Song - Live at Wembley", ExclusionReason.LIVE),
        ("Song (Remix)", ExclusionReason.REMIX),
        ("Song (Radio Edit)", ExclusionReason.REMIX),
        ("Song (Extended Mix)", ExclusionReason.REMIX),
        ("Song (Acoustic)", ExclusionReason.ALT_RENDITION),
        ("Song (Acoustic Version)", ExclusionReason.ALT_RENDITION),
        ("Song (Karaoke Version)", ExclusionReason.INSTRUMENTAL),
        ("Song (Instrumental)", ExclusionReason.INSTRUMENTAL),
        ("Song (Demo)", ExclusionReason.DEMO),
        ("Song (Taylor's Version)", ExclusionReason.RE_RECORD),
        ("Song (Slowed + Reverb)", ExclusionReason.MEME),
        ("Song (2011 Version)", ExclusionReason.ALT_RENDITION),
        ("Song (Peel Session)", ExclusionReason.SESSION),
    ],
)
def test_category(title: str, expected: ExclusionReason | None) -> None:
    assert _classify(title).category == expected


def test_short_intro_is_non_song() -> None:
    assert _classify("Intro", 45).category == ExclusionReason.NON_SONG


def test_long_intro_is_a_song() -> None:
    assert _classify("Intro", 240).category is None


def test_remaster_is_hint_not_exclusion() -> None:
    classification = _classify("Song (Remastered 2011)")
    assert classification.category is None
    assert classification.excluded is False
    assert classification.is_remaster is True


def test_keep_live_marks_category_but_does_not_exclude() -> None:
    classification = _classify("Song (Live)", keep={ExclusionReason.LIVE})
    assert classification.category == ExclusionReason.LIVE
    assert classification.excluded is False
