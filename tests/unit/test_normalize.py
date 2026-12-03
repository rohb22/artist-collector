from artist_collector.filter.normalize import normalize


def test_strips_live_qualifier() -> None:
    norm = normalize("Song (Live at Wembley)")
    assert norm.key == "song"
    assert norm.title == "Song"
    assert norm.qualifiers == ("Live at Wembley",)


def test_strips_track_number() -> None:
    assert normalize("07. Song Name").key == "song name"


def test_strips_trailing_remaster() -> None:
    norm = normalize("Song - Remastered 2011")
    assert norm.key == "song"
    assert norm.qualifiers == ("Remastered 2011",)


def test_strips_diacritics() -> None:
    assert normalize("Café del Mar").key == "cafe del mar"


def test_extracts_feature_in_brackets() -> None:
    norm = normalize("Song (feat. Drake)")
    assert norm.key == "song"
    assert norm.feature == "Drake"


def test_extracts_trailing_feature() -> None:
    norm = normalize("Song feat. Drake")
    assert norm.key == "song"
    assert norm.feature == "Drake"
    assert norm.title == "Song"


def test_keeps_punctuation_normalized() -> None:
    assert normalize("AC/DC Tribute").key == "ac dc tribute"
    assert normalize("Don't Stop Me Now").key == "dont stop me now"


def test_live_and_let_die_is_not_a_live_marker() -> None:
    norm = normalize("Live and Let Die")
    assert norm.key == "live and let die"
    assert norm.qualifiers == ()


def test_bonus_track_qualifier_removed() -> None:
    assert normalize("The Song (Bonus Track)").key == "the song"
