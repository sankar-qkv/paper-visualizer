// Plays Gemini in the journey test: free, never busy, and it always says the same.
import { createServer } from "node:http";

import { QUOTES } from "./paper.mjs";

export const FAILS_ONCE = "Largest share"; // the first lesson about this concept fails, so "Try again" can be tested

export function startGemini(port) {
  let hasFailed = false;

  const server = createServer(async (request, response) => {
    let body = "";
    for await (const piece of request) body += piece;
    const send = (code, data) => {
      response.writeHead(code, { "content-type": "application/json" });
      response.end(JSON.stringify(data));
    };
    try {
      const { contents, generationConfig } = JSON.parse(body);
      const data = JSON.parse(contents[0].parts[0].text);
      const form = generationConfig.responseJsonSchema.properties; // says which answer our app is waiting for
      if (data.concept === FAILS_ONCE && "in_paper" in form && !hasFailed) {
        hasFailed = true;
        return send(400, { error: { message: "The stand-in fails here on purpose" } });
      }
      const text = JSON.stringify(answer(form, data));
      send(200, { candidates: [{ finishReason: "STOP", content: { parts: [{ text }] } }] });
    } catch (error) {
      console.error("The stand-in for Gemini cannot answer this:", error);
      send(400, { error: { message: "The stand-in does not know this request" } });
    }
  });
  return new Promise((resolve) => server.listen(port, "127.0.0.1", () => resolve(server)));
}

function answer(form, data) {
  const cite = (name) => citation(data.passages, QUOTES[name]);
  if ("parts" in form) {
    if (!/softmax/i.test(data.question)) return { parts: [] };
    return { parts: [{ text: "Softmax turns raw scores into shares.", citations: cite("softmax") }] };
  }
  if ("question" in form) {
    const isFollowUp = data.question === "Why is it needed?";
    return { question: isFollowUp ? "Why does the machine need softmax?" : data.question };
  }
  if ("concepts" in form) return overview(cite);
  if ("in_paper" in form) return lesson(cite);
  if ("animation" in form) {
    return { animation: "softmax", title: "Softmax", labels: ["apple", "pear", "plum"], scores: [2, 1, 0] };
  }
  throw new Error(`Unknown form: ${Object.keys(form)}`);
}

/** Our app checks every quote, so the number must belong to the passage that really has these words. */
function citation(passages, quote) {
  const found = passages.find(({ text }) => text.replace(/\s+/g, " ").includes(quote));
  return found ? [{ passage: found.number, quote }] : [];
}

function overview(cite) {
  return {
    summary: [{ text: "A cheap machine sorts fruit with one camera.", citations: cite("idea") }],
    problem: [{ text: "Sorting fruit by hand is slow.", citations: cite("problem") }],
    main_ideas: [{ text: "A very small network is enough.", citations: cite("idea") }],
    method: [{ text: "Scores become shares, and the largest one wins.", citations: cite("choice") }],
    results: [{ text: "It sorted 94 of 100 fruits correctly.", citations: cite("results") }],
    limitations: [{ text: "It was only tested in bright light.", citations: cite("limit") }],
    concepts: [
      {
        name: FAILS_ONCE,
        explanation: "The fruit with the most support is chosen.",
        citations: cite("choice"),
        animation_idea: "The tallest bar lights up.",
      },
    ],
  };
}

function lesson(cite) {
  return {
    in_paper: true,
    idea: { text: "The machine chooses the fruit with the largest share.", citations: cite("choice") },
    know_first: [{ text: "A share is a part of a whole.", citations: [] }],
    steps: [
      { title: "Scores go in", parts: [{ text: "Every fruit gets one raw score.", citations: cite("scores") }] },
      { title: "Shares come out", parts: [{ text: "Softmax makes the shares.", citations: cite("softmax") }] },
    ],
    formulas: [
      {
        latex: "p_i = \\frac{e^{z_i}}{\\sum_j e^{z_j}}",
        meaning: "One share is one power divided by the sum of all powers.",
        symbols: [{ symbol: "z_i", meaning: "the raw score of fruit i" }],
        citations: cite("softmax"),
      },
    ],
    example: "Scores 0 and 0 give the shares 0.5 and 0.5.",
    common_mistake: "The largest share does not have to be more than one half.",
    questions: [{ question: "What do all shares add up to?", answer: "To one." }],
  };
}
