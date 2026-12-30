"use client";

import { type FormEvent, type KeyboardEvent, useEffect, useRef, useState } from "react";

import { Art } from "@/components/art";
import { Confirm } from "@/components/confirm";
import { useMe } from "@/components/me";
import { MessageView } from "@/components/message";
import { request } from "@/lib/client";
import type { Chat, ChatInfo, ChatList, Citation, Message } from "@/lib/types";

const MIN_QUESTION = 3; // the same limits as in FastAPI
const MAX_QUESTION = 500;

// For somebody who does not know how to begin. They fit almost every paper.
const EXAMPLES = ["What problem does this paper solve?", "How does the method work?", "What are the limits?"];

type DemoAnswer = { answer: string } & Pick<Message, "citations" | "insufficient_evidence">;

type Props = {
  paperId: string;
  firstChats: ChatInfo[];
  latest: Chat | null;
  visible: boolean;
  onShow: (citation: Citation) => void;
};

export function ChatPanel({ paperId, firstChats, latest, visible, onShow }: Props) {
  const { is_demo: isDemo } = useMe();
  const [chats, setChats] = useState(firstChats);
  const [current, setCurrent] = useState<string | null>(latest?.id ?? null); // null: a chat that has not begun
  const [messages, setMessages] = useState<Message[]>(latest?.messages ?? []);
  const [text, setText] = useState("");
  const [asking, setAsking] = useState<string | null>(null); // the question that waits for its answer
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const end = useRef<HTMLDivElement>(null);
  const field = useRef<HTMLTextAreaElement>(null);
  const question = useRef<HTMLDialogElement>(null);
  const busy = asking !== null || loading;

  // Scroll to a new message, but keep the place when somebody only comes back to this tab.
  const scrolledFor = useRef<unknown[]>([]);
  useEffect(() => {
    const [oldMessages, oldAsking] = scrolledFor.current;
    if (!visible || (oldMessages === messages && oldAsking === asking)) return;
    scrolledFor.current = [messages, asking];
    end.current?.scrollIntoView({ block: "end" });
  }, [messages, asking, visible]);

  async function refreshChats() {
    const answer = await request<ChatList>(`conversations?limit=100&document_id=${paperId}`);
    if (answer.ok) setChats(answer.data.items);
  }

  async function ask() {
    const words = text.trim();
    if (words.length < MIN_QUESTION || busy) return;
    setAsking(words);
    setText("");
    setError(null);

    const failed = await sendQuestion(words);
    setAsking(null);
    if (failed) {
      setError(failed);
      setText(words); // so it can be sent again
    }
  }

  async function sendQuestion(words: string): Promise<string | null> {
    if (isDemo) {
      // The demo saves nothing, so other visitors never see this question.
      const answer = await request<DemoAnswer>(`documents/${paperId}/ask`, "POST", { question: words });
      if (!answer.ok) return answer.error;
      const { answer: content, ...rest } = answer.data;
      const id = crypto.randomUUID();
      const asked: Message = {
        id: `${id}-question`, role: "user", content: words, searched_for: null, citations: [], insufficient_evidence: false,
      };
      setMessages((all) => [...all, asked, { id, role: "assistant", content, searched_for: null, ...rest }]);
      return null;
    }
    let id = current;
    if (id === null) {
      // A chat is saved when its first question is asked. If that fails, the next try uses the same chat.
      const started = await request<ChatInfo>("conversations", "POST", { document_id: paperId });
      if (!started.ok) return started.error;
      id = started.data.id;
      setCurrent(id);
    }
    const answer = await request<{ question: Message; answer: Message }>(`conversations/${id}/messages`, "POST", {
      question: words,
    });
    if (!answer.ok) return answer.error;
    setMessages((all) => [...all, answer.data.question, answer.data.answer]);
    await refreshChats(); // the first question becomes the title
    return null;
  }

  async function open(id: string) {
    if (!id) {
      setCurrent(null);
      setMessages([]);
      setError(null);
      return;
    }
    setLoading(true);
    setError(null);
    const answer = await request<Chat>(`conversations/${id}?limit=200`);
    setLoading(false);
    if (!answer.ok) return setError(answer.error);
    setCurrent(id);
    setMessages(answer.data.messages);
  }

  async function remove() {
    if (!current) return;
    setLoading(true);
    const answer = await request(`conversations/${current}`, "DELETE");
    setLoading(false);
    if (!answer.ok && answer.status !== 404) return setError(answer.error);
    setChats((all) => all.filter((chat) => chat.id !== current));
    open("");
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    ask();
  }

  function sendWithEnter(event: KeyboardEvent) {
    // Shift+Enter makes a new line. isComposing: Enter that only finishes a word, for example in Japanese.
    if (event.key !== "Enter" || event.shiftKey || event.nativeEvent.isComposing) return;
    event.preventDefault();
    ask();
  }

  // Without a title it has no question yet, so there is nothing to go back to.
  const withQuestions = chats.filter((chat) => chat.title !== null);
  const isListed = withQuestions.some((chat) => chat.id === current);

  return (
    <div className="flex h-full flex-col">
      {!isDemo && <div className="flex shrink-0 gap-1 px-4 pt-3 pb-1">
        <select
          aria-label="Chat"
          className="min-w-0 flex-1 truncate rounded-lg border border-line bg-desk px-2.5 py-2 text-sm transition-colors hover:border-edge"
          value={isListed ? current! : ""}
          onChange={(event) => open(event.target.value)}
          disabled={busy}
        >
          <option value="">New chat</option>
          {withQuestions.map((chat) => (
            <option key={chat.id} value={chat.id}>
              {chat.title}
            </option>
          ))}
        </select>
        <button className="button-quiet" onClick={() => open("")} disabled={busy || !isListed}>
          New
        </button>
        <button className="button-quiet" onClick={() => question.current?.showModal()} disabled={busy || !isListed}>
          Delete
        </button>
      </div>}

      <div className="min-h-0 flex-1 overflow-y-auto px-6 py-5" aria-live="polite">
        {messages.length === 0 && !asking && (
          <>
            <Art seed={paperId} kind="signal" part="0 50 640 260" fit="contain" className="picture mb-5 h-36 w-full rounded-xl" />
            <p className="text-soft">
              Ask anything about this paper. What comes from the paper has a yellow number, and clicking it shows you the
              exact words.{isDemo && " In the demo each question stands alone, and nothing is saved."}
            </p>
            <ul aria-label="Example questions" className="mt-5 flex flex-wrap gap-2">
              {EXAMPLES.map((example) => (
                <li key={example}>
                  <button
                    className="rounded-full bg-raised px-4 py-2 text-left text-sm transition-colors hover:bg-line"
                    onClick={() => {
                      setText(example);
                      field.current?.focus();
                    }}
                  >
                    {example}
                  </button>
                </li>
              ))}
            </ul>
          </>
        )}
        <div className="grid gap-7">
          {messages.map((message) => (
            <MessageView key={message.id} message={message} onShow={onShow} />
          ))}
          {asking && (
            <>
              <p className="max-w-[85%] justify-self-end rounded-2xl rounded-br-sm bg-raised px-4 py-2.5 whitespace-pre-wrap wrap-anywhere">{asking}</p>
              <div className="max-w-48">
                <p className="text-soft">Reading the paper…</p>
                <span className="working mt-2" />
              </div>
            </>
          )}
        </div>
        <div ref={end} />
      </div>

      <form className="shrink-0 px-4 pt-2 pb-4" onSubmit={submit}>
        {error && <p role="alert" className="mb-2 text-sm text-wrong">{error}</p>}
        <div className="field-group flex items-end gap-1.5 bg-room">
          <textarea
            ref={field}
            className="max-h-40 flex-1 resize-none field-sizing-content"
            aria-label="Your question"
            placeholder="Ask about this paper"
            rows={1}
            maxLength={MAX_QUESTION}
            value={text}
            onChange={(event) => setText(event.target.value)}
            onKeyDown={sendWithEnter}
          />
          <button className="button" disabled={busy || text.trim().length < MIN_QUESTION}>Ask</button>
        </div>
      </form>

      <Confirm
        dialog={question}
        title="Delete this chat?"
        text="Its questions and answers are deleted. The paper stays. This cannot be undone."
        button="Delete chat"
        onConfirm={remove}
      />
    </div>
  );
}
