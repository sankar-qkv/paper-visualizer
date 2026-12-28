"""Turn text into numbers that represent its meaning. Runs on this computer, so text never leaves it."""

import logging
import threading
from collections.abc import Sequence

from fastembed import TextEmbedding

from app.config import settings

logger = logging.getLogger(__name__)

MODEL = "BAAI/bge-small-en-v1.5"
SIZE = 384  # how many numbers this model gives for each text
# The makers of this model say to put this before questions, but not before the texts being searched.
QUESTION_PREFIX = "Represent this sentence for searching relevant passages: "

_model: TextEmbedding | None = None
_loading = threading.Lock()


class EmbeddingUnavailable(Exception):
    """The model could not be loaded, for example because its first download failed."""


def embed_passages(texts: Sequence[str]) -> list[list[float]]:
    # Small batches keep memory use low.
    return [vector.tolist() for vector in _get_model().embed(texts, batch_size=16)]


def embed_question(question: str) -> list[float]:
    return embed_passages([QUESTION_PREFIX + question])[0]


def _get_model() -> TextEmbedding:
    """Load the model once, on first use. The very first time, it is downloaded."""
    global _model
    with _loading:
        if _model is None:
            try:
                _model = TextEmbedding(MODEL, cache_dir=str(settings.model_folder))
            except Exception as error:
                logger.exception("Could not load the embedding model")
                raise EmbeddingUnavailable from error
        return _model
