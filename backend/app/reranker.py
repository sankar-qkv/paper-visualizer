"""Reads the question and a chunk together and says how well they match. Runs on this computer."""

import logging
import math
import threading
import time
from collections.abc import Sequence

from fastembed.rerank.cross_encoder import TextCrossEncoder

from app.config import settings

logger = logging.getLogger(__name__)

MODEL = "Xenova/ms-marco-MiniLM-L-6-v2"
TRY_AGAIN_AFTER = 300  # seconds. A failed download is slow, so do not repeat it on every search.

_model: TextCrossEncoder | None = None
_failed_at: float | None = None
_loading = threading.Lock()


class RerankerUnavailable(Exception):
    """The model could not be loaded or used."""


def score(question: str, texts: Sequence[str]) -> list[float]:
    """One score from 0 to 1 for each text, in the same order. Higher is a better match."""
    model = _get_model()
    try:
        # Small batches keep memory use low.
        raw = list(model.rerank(question, list(texts), batch_size=8))
    except Exception as error:
        logger.exception("The reranker failed")
        raise RerankerUnavailable from error
    # The model gives any number, such as -11 or 8. This squeezes it between 0 and 1 and keeps the order.
    return [1 / (1 + math.exp(-number)) for number in raw]


def _get_model() -> TextCrossEncoder:
    """Load the model once, on first use. The very first time, it is downloaded."""
    global _model, _failed_at
    with _loading:
        if _model is None:
            if _failed_at is not None and time.monotonic() - _failed_at < TRY_AGAIN_AFTER:
                raise RerankerUnavailable
            try:
                _model = TextCrossEncoder(MODEL, cache_dir=str(settings.model_folder))
            except Exception as error:
                _failed_at = time.monotonic()
                logger.exception("Could not load the reranker")
                raise RerankerUnavailable from error
        return _model
