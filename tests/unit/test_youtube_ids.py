import pytest

from artist_collector.download.search import youtube_video_id


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("https://www.youtube.com/watch?v=YvUsIq7mvjo", "YvUsIq7mvjo"),
        ("https://youtu.be/YvUsIq7mvjo?t=10", "YvUsIq7mvjo"),
        ("https://www.youtube.com/shorts/YvUsIq7mvjo", "YvUsIq7mvjo"),
        ("YvUsIq7mvjo", "YvUsIq7mvjo"),
        ("not a video reference", None),
        ("https://example.com/watch?v=YvUsIq7mvjo", None),
    ],
)
def test_youtube_video_id(text: str, expected: str | None) -> None:
    assert youtube_video_id(text) == expected
