"""Who spoke when, worked out from the voices themselves. sherpa-onnx finds where speech changes hands
(pyannote segmentation) and groups the pieces by voice print (WeSpeaker), on the CPU with no PyTorch.
Each transcript line then takes the speaker who talks most during it.
The worker runs this file as its own process: sherpa-onnx holds Python's global lock for the whole run,
which froze the web server, uploads included, for up to half a minute."""

import json
import subprocess
import sys
from dataclasses import asdict, dataclass
from functools import lru_cache
from pathlib import Path

import sherpa_onnx
from faster_whisper.audio import decode_audio

from app import config

SPEAKER_MODELS = config.MODELS_DIR / "speaker"
SEGMENTATION_MODEL = SPEAKER_MODELS / "sherpa-onnx-pyannote-segmentation-3-0" / "model.onnx"
EMBEDDING_MODEL = SPEAKER_MODELS / "wespeaker_en_voxceleb_resnet34_LM.onnx"
# Two voice prints closer than this (cosine distance) count as one person. sherpa-onnx's default, 0.5,
# merged two different women's voices in the shop recording; 0.4 counts all five test recordings right.
SAME_SPEAKER_THRESHOLD = 0.4
RUN_TIMEOUT_SECONDS = 300


@dataclass(frozen=True)
class Turn:
    start_ms: int
    end_ms: int
    speaker: int  # 1 is whoever speaks first


def available() -> bool:
    return SEGMENTATION_MODEL.exists() and EMBEDDING_MODEL.exists()


@lru_cache(maxsize=1)
def _pipeline() -> sherpa_onnx.OfflineSpeakerDiarization:
    return sherpa_onnx.OfflineSpeakerDiarization(sherpa_onnx.OfflineSpeakerDiarizationConfig(
        segmentation=sherpa_onnx.OfflineSpeakerSegmentationModelConfig(
            pyannote=sherpa_onnx.OfflineSpeakerSegmentationPyannoteModelConfig(model=str(SEGMENTATION_MODEL))),
        embedding=sherpa_onnx.SpeakerEmbeddingExtractorConfig(model=str(EMBEDDING_MODEL)),
        clustering=sherpa_onnx.FastClusteringConfig(num_clusters=-1, threshold=SAME_SPEAKER_THRESHOLD),
    ))


def turns(path: Path) -> list[Turn]:
    """Speaker turns in time order, numbered by first appearance."""
    pipeline = _pipeline()
    samples = decode_audio(str(path), sampling_rate=pipeline.sample_rate)
    raw = pipeline.process(samples).sort_by_start_time()
    numbers: dict[int, int] = {}
    for piece in raw:
        numbers.setdefault(piece.speaker, len(numbers) + 1)
    return [Turn(round(piece.start * 1000), round(piece.end * 1000), numbers[piece.speaker]) for piece in raw]


def turns_in_own_process(path: Path) -> list[Turn]:
    """turns(), run as a separate Python process so the server keeps answering meanwhile."""
    done = subprocess.run([sys.executable, "-m", "app.diarize", str(path)], cwd=config.ROOT, capture_output=True,
                          text=True, timeout=RUN_TIMEOUT_SECONDS, check=True)
    return [Turn(**item) for item in json.loads(done.stdout.strip().splitlines()[-1])]


def speaker_for(start_ms: int, end_ms: int, speaker_turns: list[Turn]) -> int | None:
    """The speaker who overlaps this stretch the most, or None when nobody does."""
    best, best_overlap = None, 0
    for turn in speaker_turns:
        overlap = min(end_ms, turn.end_ms) - max(start_ms, turn.start_ms)
        if overlap > best_overlap:
            best, best_overlap = turn.speaker, overlap
    return best


def talk_time(speaker_turns: list[Turn]) -> dict[int, int]:
    """Milliseconds each speaker talks."""
    totals: dict[int, int] = {}
    for turn in speaker_turns:
        totals[turn.speaker] = totals.get(turn.speaker, 0) + turn.end_ms - turn.start_ms
    return totals


if __name__ == "__main__":
    print(json.dumps([asdict(turn) for turn in turns(Path(sys.argv[1]))]))
