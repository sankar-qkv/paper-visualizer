"""Questions about three public arXiv papers, for measuring the search and the answers.

Every question has a few words from the place in the paper that answers it. A chunk with these words is a right one.
The questions use other words than the paper where possible, because people do that too.
"""

PAPERS = {
    "1706.03762": "Attention Is All You Need",
    "1512.03385": "Deep Residual Learning for Image Recognition",
    "1602.03837": "Observation of Gravitational Waves from a Binary Black Hole Merger",
}

# paper: [(question, words in the right place, what a right answer must contain)]
# The last part is only there for the questions that are also sent to Gemini.
ANSWERED = {
    "1706.03762": [
        ("How many layers does the encoder have?", "encoder is composed of a stack of", r"\b(6|six)\b"),
        ("Why are the dot products divided by the square root of dk?", "extremely small gradients", r"gradient"),
        ("How many attention heads are used?", "parallel attention layers, or heads", r"\b(8|eight)\b"),
        ("How does the model know the order of the words?", "relative or absolute position", r"position"),
        ("What stops the decoder from looking at later words?", "prevent positions from attending to subsequent", None),
        ("How big is the inner part of the feed-forward network?", "inner-layer has dimensionality", r"2,?048"),
        ("Which optimizer was used for training?", "We used the Adam optimizer", r"Adam"),
        ("How long did it take to train the big model?", "3.5 days", r"3\.5"),
        ("Which graphics cards were used?", "8 NVIDIA P100", r"P100"),
        ("What score did it reach for English to German translation?", "28.4 BLEU", r"28\.4"),
        ("How strong was the dropout?", "rate of Pdrop", r"0\.1"),
        ("Does it work for tasks other than translation?", "English constituency parsing", r"pars"),
        ("Why is self-attention better than recurrent layers for long distances?", "maximum path length", None),
        ("What data was used to train the English-German model?", "standard WMT 2014 English-German dataset", r"WMT"),
    ],
    "1512.03385": [
        ("What goes wrong when plain networks get deeper?", "degradation problem", r"degrad|saturat|error"),
        ("Is overfitting the reason why deeper networks do worse?", "not caused by overfitting", r"\b(no|not)\b"),
        ("Do the shortcut connections add parameters?", "neither extra parameter nor computational complexity", r"\b(no|not|neither)\b"),
        ("How deep is the deepest network tested on ImageNet?", "152 layers", r"152"),
        ("What error rate won the ILSVRC 2015 competition?", "3.57", r"3\.57"),
        ("Why do the deeper models use three layers in a block instead of two?", "concerns on the training time that we can afford", r"time"),
        ("What happened with a network of over 1000 layers?", "1202-layer network", r"overfit|worse|7\.93"),
        ("How is a shortcut made when the sizes do not match?", "extra zero entries padded", None),
        ("What was the batch size?", "mini-batch size of 256", r"256"),
        ("Was dropout used?", "do not use dropout", r"\b(no|not)\b"),
        ("How many training pictures does ImageNet have?", "1.28 million training images", r"1\.28"),
        ("How much did it help object detection on COCO?", "28% relative improvement", r"28"),
        ("How does the cost compare with VGG?", "lower complexity than VGG", r"lower|less|fewer|18%"),
    ],
    "1602.03837": [
        ("When was the signal seen?", "September 14, 2015 at 09:50:45", r"September 14"),
        ("How heavy were the two black holes?", "initial black hole masses are", r"36"),
        ("How much energy was sent out as gravitational waves?", "radiated in gravitational waves", r"3(\.0)?|three"),
        ("How far away was it?", "410", r"410"),
        ("How sure are they that it is not a false alarm?", "1 event per 203", r"203[ ,]?000|5\.1"),
        ("How long are the arms of the detector?", "4 km", r"4 ?k(m|ilo)|four"),
        ("Why are there two detectors far apart?", "widely separated detectors", None),
        ("How did they rule out noise from the surroundings?", "environmental sensors", None),
        ("How fast did the frequency of the signal rise?", "35 to 250 Hz", r"35"),
        ("Why must the objects be black holes and not neutron stars?", "not have the required mass", None),
        ("How heavy is the black hole that was left?", "final black hole mass is", r"62"),
        ("Who first predicted gravitational waves?", "predicted the existence of gravitational waves", r"Einstein"),
        ("How much later did the signal reach the second detector?", "6.9", r"6\.9|7"),
    ],
}

# The papers do not say this. The only right answer is "this paper does not seem to answer that question".
UNANSWERED = {
    "1706.03762": [
        "How much electricity did the training use?",
        "How well does it recognise objects in photos?",
        "Can the model write computer code?",
        "How many people tested the translations by hand?",
    ],
    "1512.03385": [
        "How fast does the network run on a phone?",
        "How does it compare with vision transformers?",
        "How much did the training cost in dollars?",
    ],
    "1602.03837": [
        "How much did it cost to build LIGO?",
        "What does the discovery say about dark matter?",
        "Which galaxy were the black holes in?",
    ],
}
