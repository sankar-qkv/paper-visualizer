// A tiny made-up paper of two pages. It is our own text, so it can be in Git.

const PAGES = [
  [
    "A Small Fruit Sorter",
    "",
    "Abstract",
    "We present a small machine that sorts apples, pears and plums on a moving belt.",
    "Sorting by hand is slow and tiring, and people make more mistakes in the evening.",
    "",
    "1 Introduction",
    "Many small farms cannot pay for a large sorting machine.",
    "Our machine uses one cheap camera and a very small neural network.",
  ],
  [
    "2 Method",
    "The network looks at a photo and gives one raw score to every kind of fruit.",
    "The softmax function turns these raw scores into shares that are",
    "positive and add up to one.",
    "The machine then chooses the fruit with the largest share.",
    "",
    "3 Results",
    "The machine sorted 94 of 100 fruits correctly, while people sorted 91 of 100.",
    "It was tested only in bright light, which is a limit of this study.",
  ],
];

export const QUOTES = {
  problem: "Sorting by hand is slow and tiring, and people make more mistakes in the evening.",
  idea: "Our machine uses one cheap camera and a very small neural network.",
  scores: "gives one raw score to every kind of fruit",
  softmax: "The softmax function turns these raw scores into shares that are positive and add up to one.",
  choice: "The machine then chooses the fruit with the largest share.",
  results: "The machine sorted 94 of 100 fruits correctly",
  limit: "It was tested only in bright light, which is a limit of this study.",
};

/** Write the paper as a simple PDF file. */
export function makePaper() {
  const objects = ["<< /Type /Catalog /Pages 2 0 R >>", "", "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"];
  const kids = [];
  for (const lines of PAGES) {
    const text = lines.map((line) => `(${line.replace(/[\\()]/g, "\\$&")}) Tj T*`).join("\n");
    const drawing = `BT /F1 11 Tf 16 TL 60 720 Td\n${text}\nET`;
    objects.push(`<< /Length ${drawing.length} >>\nstream\n${drawing}\nendstream`);
    const page = `/MediaBox [0 0 612 792] /Contents ${objects.length} 0 R /Resources << /Font << /F1 3 0 R >> >>`;
    objects.push(`<< /Type /Page /Parent 2 0 R ${page} >>`);
    kids.push(`${objects.length} 0 R`);
  }
  objects[1] = `<< /Type /Pages /Kids [${kids.join(" ")}] /Count ${kids.length} >>`;

  let file = "%PDF-1.4\n";
  const places = objects.map((object, index) => {
    const place = file.length;
    file += `${index + 1} 0 obj\n${object}\nendobj\n`;
    return place;
  });
  const start = file.length;
  file += `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n`;
  file += places.map((place) => `${String(place).padStart(10, "0")} 00000 n \n`).join("");
  file += `trailer\n<< /Size ${objects.length + 1} /Root 1 0 R >>\nstartxref\n${start}\n%%EOF\n`;
  return Buffer.from(file, "latin1");
}
