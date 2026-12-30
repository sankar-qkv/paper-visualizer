"""Turn text into numbers that represent its meaning. Runs on this computer, so text never leaves it."""

import logging
import threading
from collections.abc import Sequence
from pathlib import Path

import numpy as np
import onnxruntime
from tokenizers import Tokenizer

from app.config import settings
from app.model_files import get_files

logger = logging.getLogger(__name__)

SIZE = 384  # how many numbers our model, bge-small-en-v1.5, gives for each text
LONGEST = 512  # it reads no more tokens than this
TOGETHER = 16  # texts at once. Small groups keep memory use low.
# The makers of this model say to put this before questions, but not before the texts being searched.
QUESTION_PREFIX = "Represent this sentence for searching relevant passages: "



class EmbeddingUnavailable(Exception):
    """The model could not be loaded, for example because its first download failed."""


def embed_passages(texts: Sequence[str]) -> list[list[float]]:
    model = _get_model()
    return [vector for start in range(0, len(texts), TOGETHER) for vector in model.embed(texts[start : start + TOGETHER])]


def embed_question(question: str) -> list[float]:
    return embed_passages([QUESTION_PREFIX + question])[0]


class _Model:
    def __init__(self, folder: Path):
        self.tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
        self.tokenizer.enable_truncation(LONGEST)
        self.tokenizer.enable_padding()
        self.session = onnxruntime.InferenceSession(folder / "model_optimized.onnx", providers=["CPUExecutionProvider"])

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        parts = self.tokenizer.encode_batch(list(texts))
        ids = np.array([part.ids for part in parts], dtype=np.int64)
        mask = np.array([part.attention_mask for part in parts], dtype=np.int64)
        given = {"input_ids": ids, "attention_mask": mask, "token_type_ids": np.zeros_like(ids)}
        first = self.session.run(None, given)[0][:, 0]  # this model puts the meaning of the whole text first
        return (first / np.linalg.norm(first, axis=1, keepdims=True)).tolist()


_model: _Model | None = None
_loading = threading.Lock()


def _get_model() -> _Model:
    """Load the model once, on first use. The very first time, it is downloaded."""
    global _model
    with _loading:
        if _model is None:
            try:
                _model = _Model(get_files(settings.model_folder))
            except Exception as error:
                logger.exception("Could not load the embedding model")
                raise EmbeddingUnavailable from error
        return _model
