// What FastAPI sends us. See backend/app/schemas.py.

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
