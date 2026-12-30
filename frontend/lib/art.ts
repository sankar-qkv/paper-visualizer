// The drawings of the website. Each kind is a small function that returns shapes on a field of 640 × 360.
// Chance comes from a seed (the id of the paper), so the same paper always gets the same drawing.

export type Shape = {
  look: "line" | "accent" | "dot" | "accent-dot" | "sheet"; // the colours are in globals.css
  opacity: number;
} & (
  | { d: string; width: number }
  | { x: number; y: number; r: number }
  | { x: number; y: number; w: number; h: number }
);

type Random = () => number; // from 0 to 1

const line = (d: string, width = 1.5, opacity = 1, look: Shape["look"] = "line"): Shape => ({ look, d, width, opacity: round(opacity) });
const dot = (x: number, y: number, r: number, look: Shape["look"] = "dot", opacity = 1): Shape => ({ look, x: round(x), y: round(y), r, opacity });
const bar = (x: number, y: number, w: number, h: number, look: Shape["look"], opacity: number): Shape => ({ look, x, y: round(y), w, h: round(h), opacity: round(opacity) });
const round = (value: number) => Math.round(value * 100) / 100; // the server and the browser must write the same text

function curve(f: (x: number) => number, steps = 160): string {
  return Array.from({ length: steps + 1 }, (_, step) => {
    const x = (640 * step) / steps;
    return `${step ? "L" : "M"}${round(x)} ${round(f(x))}`;
  }).join("");
}

const KINDS = {
  /** Words that look at each other. */
  arcs(random: Random) {
    const chosen = 2 + Math.floor(random() * 7);
    const shapes: Shape[] = [];
    const place = (index: number) => 50 + index * 54;
    for (let from = 0; from < 11; from++) {
      for (let to = from + 1; to < 11; to++) {
        const fromChosen = from === chosen || to === chosen;
        if (random() > (fromChosen ? 0.6 : 0.2)) continue;
        const strength = 0.25 + random() * 0.75;
        const top = round(262 - ((to - from) * 54 * 0.5 + 16) * 1.15);
        const d = `M${place(from)} 262C${place(from)} ${top} ${place(to)} ${top} ${place(to)} 262`;
        shapes.push(line(d, round(1 + strength * 4), 0.35 + strength * 0.6, fromChosen ? "accent" : "line"));
      }
    }
    for (let index = 0; index < 11; index++) {
      shapes.push(index === chosen ? dot(place(index), 262, 8, "accent-dot") : dot(place(index), 262, 5));
    }
    return shapes;
  },

  /** A signal that grows and fades. */
  signal(random: Random) {
    const peak = 0.4 + random() * 0.35;
    const speed = 9 + random() * 5;
    const wave = (side: number) => (x: number) => {
      const t = x / 640;
      const loud = t < peak ? 0.12 + 0.9 * (t / peak) ** 3.2 : 1.02 * Math.exp((peak - t) * 13);
      return 180 + side * 105 * loud * Math.sin(2 * Math.PI * (4 * t + speed * t ** 3));
    };
    // It is silent before and after, so a wide box is filled to its edges.
    const signal = (side: number) => `M-640 180${curve(wave(side), 420).replace("M", "L")}L1280 180`;
    return [line(signal(1), 3), line(signal(-0.72), 2, 0.75, "accent")];
  },

  /** Layers with shortcuts between them. */
  layers(random: Random) {
    const count = 6 + Math.floor(random() * 4);
    const start = round((640 - count * 58) / 2);
    const shapes: Shape[] = [];
    for (let index = 0; index < count; index++) {
      const height = 74 + Math.floor(random() * 50);
      const d = `M${start + index * 58} ${285 - index * 12}l42 -25v-${height}l-42 25z`;
      shapes.push(line(d, 1.6, 0.6 + (index / count) * 0.4, "sheet"));
    }
    for (let index = Math.floor(random() * 2); index + 2 < count; index += 2) {
      const x = start + 21 + index * 58;
      const y = 170 - index * 12;
      shapes.push(line(`M${x} ${y}C${x + 10} ${y - 80} ${x + 106} ${y - 104} ${x + 116} ${y - 24}`, 3.2, 1, "accent"));
    }
    return shapes;
  },

  /** A way down into a valley. */
  valley(random: Random) {
    const centre = { x: 350 + random() * 120, y: 170 + random() * 50 };
    const turn = random() * 6;
    const shapes: Shape[] = [];
    for (let ring = 1; ring <= 11; ring++) {
      const points = Array.from({ length: 80 }, (_, step) => {
        const angle = (step / 80) * 2 * Math.PI;
        const far = ring * 25 * (1 + 0.2 * Math.sin(2 * angle + turn) + 0.1 * Math.sin(3 * angle + ring * 0.12));
        return `${round(centre.x + 1.45 * far * Math.cos(angle))} ${round(centre.y + 0.8 * far * Math.sin(angle))}`;
      });
      shapes.push(line(`M${points.join("L")}Z`, 1.5, 1 - ring * 0.065));
    }
    const start = { x: 50 + random() * 40, y: 45 + random() * 60 };
    const way = Array.from({ length: 7 }, (_, step) => {
      const part = step / 6;
      const swing = step === 0 || step === 6 ? 0 : (step % 2 ? 1 : -1) * 52 * (1 - part);
      return { x: round(start.x + (centre.x - start.x) * part), y: round(start.y + (centre.y - start.y) * part + swing) };
    });
    shapes.push(line(`M${way.map(({ x, y }) => `${x} ${y}`).join("L")}`, 3.2, 1, "accent"));
    way.forEach(({ x, y }, step) => shapes.push(dot(x, y, step === 6 ? 9 : 5, "accent-dot")));
    return shapes;
  },

  /** Points in groups, with a line between the groups. */
  groups(random: Random) {
    const slope = -0.35 - random() * 0.35;
    const border = (x: number) => 180 + slope * (x - 320) + 26 * Math.sin(x / 75 + slope * 9);
    const points = Array.from({ length: 70 }, () => {
      const x = 20 + random() * 600;
      const y = 25 + random() * 310;
      const far = y - border(x);
      if (Math.abs(far) < 22) return null; // the line stays free
      return dot(x, y, round(3 + random() * 5), far < 0 ? "accent-dot" : "dot", round(0.35 + random() * 0.6));
    });
    return [line(curve(border), 3), ...points.filter((point) => point !== null)];
  },

  /** A table of numbers, drawn as brightness. */
  grid(random: Random) {
    const chosen = Math.floor(random() * 13);
    return Array.from({ length: 13 * 7 }, (_, index) => {
      const column = index % 13;
      const row = Math.floor(index / 13);
      return bar(36 + column * 44, 48 + row * 38, 36, 30, column === chosen ? "accent-dot" : "dot", 0.1 + random() ** 2 * 0.8);
    });
  },
} satisfies Record<string, (random: Random) => Shape[]>;

// These two are only chosen by name. Waves would look too much like a signal in the library.

/** Slow and fast waves together. */
function waves(random: Random): Shape[] {
  const shift = random() * 6;
  const accent = Math.floor(random() * 3);
  return Array.from({ length: 7 }, (_, index) => {
    const wave = (x: number) => 180 + (index - 3) * 19 + (46 - index * 4) * Math.sin(x / (28 + index * 19) + index * 0.7 + shift);
    return line(curve(wave), 2, 0.9 - index * 0.09, index % 3 === accent ? "accent" : "line");
  });
}

/** Shares that add up to one. */
function shares(): Shape[] {
  return [0.06, 0.54, 0.1, 0.05, 0.16, 0.04, 0.05].map((share, index) =>
    bar(70 + index * 74, 246 - share * 230, 46, share * 230, index === 1 ? "accent-dot" : "dot", index === 1 ? 1 : 0.45),
  );
}

export type Kind = keyof typeof KINDS | "shares" | "waves";
const NAMES = Object.keys(KINDS) as (keyof typeof KINDS)[];

/** The shapes for a seed. Without a kind, the seed chooses that too. */
export function draw(seed: string, kind?: Kind): Shape[] {
  if (kind === "shares") return shares();
  const random = randomFrom(seed);
  if (kind === "waves") return waves(random);
  const chosen = NAMES[Math.floor(random() * NAMES.length)];
  return KINDS[kind ?? chosen](random);
}

// Whole words that say clearly which drawing fits. Everything else gets none.
const FITS: [Kind, RegExp][] = [
  ["shares", /\b(softmax|probabilit(y|ies))\b/i],
  ["arcs", /\b(self-attention|attention)\b/i],
  ["valley", /\b(gradients?|gradient descent|optimi[sz](er|ation)|minimum)\b/i],
  ["waves", /\b(positional encodings?|sine|cosine|frequenc(y|ies))\b/i],
  ["layers", /\b(layers?|residual|convolutions?)\b/i],
  ["grid", /\b(matrix|matrices|dot products?)\b/i],
];

/** The drawing that fits a text, or null. */
export function kindFor(text: string): Kind | null {
  return FITS.find(([, words]) => words.test(text))?.[0] ?? null;
}

/** The same seed always gives the same row of numbers (the method is called mulberry32). */
function randomFrom(seed: string): Random {
  let state = 2166136261;
  for (const letter of seed) state = Math.imul(state ^ letter.codePointAt(0)!, 16777619);
  return () => {
    state = (state + 0x6d2b79f5) | 0;
    let mixed = Math.imul(state ^ (state >>> 15), 1 | state);
    mixed = (mixed + Math.imul(mixed ^ (mixed >>> 7), 61 | mixed)) ^ mixed;
    return ((mixed ^ (mixed >>> 14)) >>> 0) / 4294967296;
  };
}
