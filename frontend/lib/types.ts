// What FastAPI sends us. See backend/app/schemas.py.

export type User = {
  id: string;
  email: string;
  is_demo: boolean; // shared by all visitors, and may only look around
  can_make_videos: boolean; // false online, where new videos cannot be made
};

export type Paper = {
  id: string;
  title: string;
  authors: string[];
  status: "uploaded" | "processing" | "ready" | "failed";
  page_count: number | null;
  failure_reason: string | null;
  created_at: string;
};

export type PaperList = { items: Paper[]; total: number };

export type Citation = {
  number: number; // matches a mark such as [1] in the answer
  section: string | null;
  page_start: number;
  page_end: number;
  quote: string;
};

export type Message = {
  id: string;
  role: "user" | "assistant";
  content: string;
  searched_for: string | null; // the full question, when a follow-up was rewritten
  citations: Citation[];
  insufficient_evidence: boolean;
};

export type ChatInfo = { id: string; title: string | null };
export type ChatList = { items: ChatInfo[]; total: number };
export type Chat = ChatInfo & { messages: Message[] };

export type JobStatus = "queued" | "running" | "succeeded" | "failed";

export type Point = { text: string; citations: number[] };
export type Concept = { name: string; explanation: string; citations: number[] };
export type AnalysisResult = {
  summary: Point[];
  problem: Point[];
  main_ideas: Point[];
  method: Point[];
  results: Point[];
  limitations: Point[];
  concepts: Concept[];
  citations: Citation[];
};
export type Analysis = {
  status: JobStatus | "not_started";
  failure_reason: string | null;
  result: AnalysisResult | null; // the last good one, also while a new one is being made
};

export type LessonPart = Point & { source: "paper" | "background" };
export type FormulaInfo = {
  latex: string;
  meaning: string;
  symbols: { symbol: string; meaning: string }[];
  citations: number[];
};
export type LessonText = {
  idea: LessonPart;
  know_first: LessonPart[];
  steps: { title: string; parts: LessonPart[] }[];
  formulas: FormulaInfo[];
  example: string | null;
  common_mistake: string | null;
  questions: { question: string; answer: string }[];
  citations: Citation[];
};
export type LessonInfo = { id: string; concept: string; status: JobStatus; failure_reason: string | null };
export type LessonList = { items: LessonInfo[]; total: number };
export type Lesson = LessonInfo & { result: LessonText | null };

export type Animation = {
  status: JobStatus;
  failure_reason: string | null;
  warning: string | null; // set when an AI wrote the animation
  problems: string[]; // small mistakes that the check of the pictures found
};
