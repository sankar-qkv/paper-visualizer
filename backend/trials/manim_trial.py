"""Trial for step 18a: how often does Manim code written by Gemini work?

Run from backend:  python -m trials.manim_trial MODEL [concept ...]
Results go to trials/results/MODEL. A concept that already has a result is skipped.
"""

import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Semaphore

from app import llm
from app.render import RenderError, run_manim
from app.scene_code import find_problems, repair_scene, write_scene

RESULTS = Path(__file__).parent / "results"
DRAWING = Semaphore(1)  # one container at a time for each model, because drawing needs a lot of memory

CONCEPTS = {
    "residual_connection": "A layer changes its input x into F(x). A residual connection also carries x around the "
    "layer and adds it, so the output is x + F(x). If the layer learns nothing, x still passes through unchanged. "
    "This makes very deep networks easier to train.",
    "dropout": "During training, dropout switches off each neuron with a fixed chance, such as one half, and chooses "
    "again at every training step. The network cannot depend on a single neuron. When training is finished, all "
    "neurons are switched on.",
    "gradient_descent": "The loss is a curve and we look for its lowest point. At each step we measure the slope and "
    "move a little in the downhill direction: new w = w minus learning rate times slope. The steps become smaller as "
    "the slope becomes flatter near the bottom.",
    "multi_head_attention": "Attention runs several times in parallel, and each run is called a head. Every head gets "
    "its own smaller version of the queries, keys and values, so each head can look for a different relation between "
    "words. The outputs of all heads are placed side by side and mixed by one last matrix.",
    "masked_attention": "When a model writes text, a word may look only at itself and at earlier words, not at later "
    "ones. In the square table of scores, the cells above the diagonal are set to minus infinity before softmax, so "
    "those weights become 0 and each row still adds up to 1.",
    "convolution": "A small grid of weights, called a filter, slides over an image. At each place, the numbers of the "
    "image under the filter are multiplied by the weights and added up. The sum becomes one cell of the output. A 4 by "
    "4 image with a 3 by 3 filter gives a 2 by 2 output.",
    "layer_normalisation": "Take the numbers of one word vector, subtract their mean, and divide by their standard "
    "deviation. The result has mean 0 and standard deviation 1. Then a learned scale and shift are applied. It keeps "
    "the numbers in a steady range from layer to layer.",
    "encoder_decoder": "The encoder reads the whole input sentence and turns it into a list of vectors, one for each "
    "word. The decoder writes the output one word at a time. For each new word it looks at the words written so far "
    "and at all the encoder vectors.",
    "backpropagation": "The forward pass calculates the output and the loss from left to right. The backward pass goes "
    "from right to left and uses the chain rule: the slope of the loss for an early value is the slope of the next step "
    "times the local slope. Example: y = w times x, loss = (y minus target) squared.",
    "beam_search": "A model writes a sentence word by word. Beam search keeps the best few unfinished sentences, for "
    "example 2. At each step it extends each of them with possible next words, multiplies the probabilities, and keeps "
    "only the best 2 again. In the end it picks the best complete sentence.",
}


def try_concept(model: str, concept: str) -> dict:
    folder = RESULTS / model
    result = {"concept": concept, "model": model, "problems": [], "ran": False}
    name, explanation = concept.replace("_", " "), CONCEPTS[concept]
    started = time.time()
    code = write_scene(name, explanation, model)
    result["writing_seconds"] = [round(time.time() - started)]
    for attempt in (1, 2):
        (folder / f"{concept}.{attempt}.py").write_text(code, encoding="utf-8")
        result["attempts"] = attempt
        problem = "\n".join(find_problems(code))
        if not problem:
            try:
                with DRAWING:
                    run_manim(code, "Concept", draw=False)
                    video = run_manim(code, "Concept", "low")
            except RenderError as error:
                problem = error.details or str(error)
            else:
                (folder / f"{concept}.mp4").write_bytes(video)
                result["ran"] = True
                break
        result["problems"].append(problem[-3000:])
        if attempt == 1:
            started = time.time()
            code = repair_scene(name, explanation, code, problem, model)
            result["writing_seconds"].append(round(time.time() - started))
    return result


def main() -> None:
    model, wanted = sys.argv[1], sys.argv[2:] or list(CONCEPTS)
    if not re.fullmatch(r"[a-z0-9.-]+", model):
        sys.exit("Give the name of a Gemini model")
    folder = RESULTS / model
    folder.mkdir(parents=True, exist_ok=True)

    def one(concept: str) -> None:
        file = folder / f"{concept}.json"
        if file.exists():
            return
        try:
            result = try_concept(model, concept)
        except llm.LlmUnavailable as error:
            # Not a result: Gemini gave no answer. Running the trial again tries this one again.
            print(f"{model} {concept}: no answer: {error}", flush=True)
            return
        file.write_text(json.dumps(result, indent=2), encoding="utf-8")
        print(f"{model} {concept}: ran={result['ran']} attempts={result['attempts']}", flush=True)

    with ThreadPoolExecutor(2) as pool:
        list(pool.map(one, wanted))


if __name__ == "__main__":
    main()
