from artist_collector.download.search import Candidate, pick_best, reject_reason, score_candidate


def _candidate(
    video_id: str,
    title: str,
    duration: int,
    channel: str = "Some Channel",
    views: int | None = None,
) -> Candidate:
    return Candidate(
        video_id=video_id,
        title=title,
        duration_s=duration,
        channel=channel,
        view_count=views,
    )


def test_one_hour_mix_is_hard_rejected() -> None:
    candidate = _candidate("x", "Artist - Song (1 Hour Mix)", 3600)
    assert reject_reason(candidate, "Song") == "long loop"


def test_unexpected_remix_is_rejected() -> None:
    candidate = _candidate("x", "Artist - Song (Remix)", 200)
    assert reject_reason(candidate, "Song") is not None


def test_unexpected_live_is_rejected() -> None:
    candidate = _candidate("x", "Artist - Song (Live at Wembley)", 300)
    assert reject_reason(candidate, "Song") is not None


def test_song_whose_own_title_contains_live_is_allowed() -> None:
    candidate = _candidate("x", "Artist - Live Forever (Official Audio)", 276)
    assert reject_reason(candidate, "Live Forever") is None


def test_duration_guardrail_rejects_long_live_cut() -> None:
    candidate = _candidate(
        "x", "Daft Punk - Around The World", 605, "Daft Punk - Topic", 1_000_000
    )
    assert score_candidate(candidate, "Daft Punk", "Around the World", 427) == -1.0


def test_picks_official_audio_over_live_and_loops() -> None:
    candidates = [
        _candidate("bad", "Daft Punk - Around The World (Live)", 605, "Random Live", 5_000_000),
        _candidate(
            "good",
            "Daft Punk - Around The World (Official Audio)",
            429,
            "Daft Punk - Topic",
            60_000_000,
        ),
        _candidate("loop", "Daft Punk - Around The World (1 Hour Loop)", 3600, "Loops", 10_000),
    ]
    pick = pick_best(candidates, "Daft Punk", "Around the World", 427, 0.55)
    assert pick.candidate is not None
    assert pick.candidate.video_id == "good"


def test_no_result_above_min_score() -> None:
    candidate = _candidate("x", "Completely Different Thing", 200, "Nobody", 10)
    pick = pick_best([candidate], "Artist", "Song", 210, 0.9)
    assert pick.candidate is None
