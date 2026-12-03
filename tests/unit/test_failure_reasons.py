from artist_collector.download.fetch import _classify_error
from artist_collector.models import FailureReason


def test_bot_check_is_detected() -> None:
    message = "ERROR: [youtube] abc: Sign in to confirm you're not a bot."
    assert _classify_error(message) is FailureReason.BOT_CHECK


def test_unavailable_video_is_detected() -> None:
    assert _classify_error("ERROR: Video unavailable") is FailureReason.UNAVAILABLE


def test_missing_ffmpeg_is_conversion_error() -> None:
    assert _classify_error("ffmpeg not found; postprocessing failed") is FailureReason.CONVERT_ERROR
