"""Speech to text with faster-whisper on the CPU. The model loads on first use and stays in memory,
so only the first recording after a start pays the loading time."""

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from faster_whisper import WhisperModel

from app import config


@dataclass(frozen=True)
class Segment:
    start_ms: int
    end_ms: int
    text: str


@lru_cache(maxsize=1)
def _model() -> WhisperModel:
    return WhisperModel(config.WHISPER_MODEL, device="cpu", compute_type="int8",
                        download_root=str(config.MODELS_DIR))


def transcribe(path: Path) -> tuple[list[Segment], int]:
    """Returns the spoken segments with their times, and the audio length in ms."""
    # vad_filter skips silence, which stops Whisper inventing words in quiet stretches;
    # segment times still refer to the original audio.
    segments, info = _model().transcribe(str(path), language=config.WHISPER_LANGUAGE,
                                         vad_filter=True, beam_size=5, hotwords=config.WHISPER_HOTWORDS)
    result = [
        Segment(round(s.start * 1000), round(s.end * 1000), s.text.strip())
        for s in segments
        if s.text.strip()
    ]
    return result, round(info.duration * 1000)
