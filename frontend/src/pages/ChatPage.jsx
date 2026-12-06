import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { AlertCircle, BookOpen, MessageSquare, Send, Trash2 } from "lucide-react";
import { api } from "../api/client";

const EXAMPLE_QUESTIONS = [
  "What are the features of the Hyundai Alcazar?",
  "Compare the Hyundai Alcazar and Hyundai Creta.",
  "What are the differences between Alcazar variants?",
  "Should I choose the Hyundai i20 or Hyundai Aura?",
];

export default function ChatPage() {
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");
  const [completedDocsCount, setCompletedDocsCount] = useState(null);

  const bottomRef = useRef(null);

  useEffect(() => {
    async function checkDocs() {
      try {
        const docs = await api.listDocuments();
        const completed = docs.filter((d) => d.status === "Completed").length;
        setCompletedDocsCount(completed);
      } catch {
        setCompletedDocsCount(null);
      }
    }
    checkDocs();
  }, []);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, sending]);

  async function sendQuestion(questionText) {
    const trimmed = questionText.trim();
    if (!trimmed || sending) return;

    setError("");
    const userMessage = { role: "user", content: trimmed };
    const nextMessages = [...messages, userMessage];
    setMessages(nextMessages);
    setInput("");
    setSending(true);

    try {
      const historyPayload = messages.map((m) => ({
        role: m.role,
        content: m.content,
      }));
      const res = await api.askAssistant(trimmed, historyPayload);

      const assistantMessage = {
        role: "assistant",
        content: res.answer,
        sources: res.sources || [],
        retrievedCount: res.retrieved_count || 0,
      };
      setMessages((prev) => [...prev, assistantMessage]);
    } catch (err) {
      setError(err.message || "Failed to generate response.");
    } finally {
      setSending(false);
    }
  }

  function handleSubmit(e) {
    e.preventDefault();
    sendQuestion(input);
  }

  function handleClearChat() {
    setMessages([]);
    setError("");
  }

  return (
    <div className="chat-page">
      <div className="chat-header">
        <div>
          <h1>AI Automotive Assistant</h1>
          <p className="muted-text">
            Ask about Hyundai features, variant differences, comparisons, or vehicle recommendations
            based on your uploaded brochures.
          </p>
        </div>

        {messages.length > 0 && (
          <button
            type="button"
            className="btn btn-outline btn-sm"
            onClick={handleClearChat}
            disabled={sending}
          >
            <Trash2 size={15} />
            <span>Clear Chat</span>
          </button>
        )}
      </div>

      {completedDocsCount === 0 && (
        <div className="alert alert-warning">
          <AlertCircle size={17} />
          <span>
            You do not have any processed Hyundai brochures yet.{" "}
            <Link to="/documents">Upload brochures on the Documents page</Link> so the assistant can
            answer using real brochure data.
          </span>
        </div>
      )}

      {error && <div className="alert alert-error">{error}</div>}

      <div className="chat-window card">
        <div className="chat-messages">
          {messages.length === 0 ? (
            <div className="chat-empty">
              <MessageSquare size={30} className="empty-icon" />
              <h2>Ask a question about Hyundai vehicles</h2>
              <p className="muted-text">
                Select an example question below or type your own question. Answers are retrieved
                exclusively from your uploaded Hyundai brochures.
              </p>

              <div className="example-questions">
                {EXAMPLE_QUESTIONS.map((q) => (
                  <button
                    key={q}
                    type="button"
                    className="example-question-btn"
                    onClick={() => sendQuestion(q)}
                    disabled={sending}
                  >
                    {q}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            messages.map((msg, index) => (
              <div key={index} className={`chat-message chat-message-${msg.role}`}>
                <div className="message-role-label">
                  {msg.role === "user" ? "You" : "Hyundai Assistant"}
                </div>

                <div className="message-bubble">
                  {msg.role === "assistant" ? (
                    <div className="markdown-body">
                      <ReactMarkdown remarkPlugins={[remarkGfm]}>{msg.content}</ReactMarkdown>
                    </div>
                  ) : (
                    <p>{msg.content}</p>
                  )}
                </div>

                {msg.role === "assistant" && msg.sources && msg.sources.length > 0 && (
                  <details className="sources-box">
                    <summary className="sources-summary">
                      <BookOpen size={14} />
                      <span>
                        Source References ({msg.sources.length} retrieved brochure chunk
                        {msg.sources.length === 1 ? "" : "s"})
                      </span>
                    </summary>
                    <div className="sources-list">
                      {msg.sources.map((src, sIdx) => (
                        <div key={sIdx} className="source-item">
                          <div className="source-meta">
                            <strong>{src.document_name}</strong>
                            <span> · {src.vehicle_model}</span>
                            <span> · Page {src.page_number}</span>
                            <span className="source-score">
                              Relevance: {Math.round(src.score * 100)}%
                            </span>
                          </div>
                          <p className="source-excerpt">{src.excerpt}</p>
                        </div>
                      ))}
                    </div>
                  </details>
                )}
              </div>
            ))
          )}

          {sending && (
            <div className="chat-message chat-message-assistant">
              <div className="message-role-label">Hyundai Assistant</div>
              <div className="message-bubble loading-bubble">
                <div className="spinner-sm" />
                <span>Searching brochures and generating answer...</span>
              </div>
            </div>
          )}

          <div ref={bottomRef} />
        </div>

        <form onSubmit={handleSubmit} className="chat-input-bar">
          <input
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Ask about Hyundai models, variants, features, comparisons, or recommendations..."
            disabled={sending}
          />
          <button
            type="submit"
            className="btn btn-primary"
            disabled={sending || !input.trim()}
          >
            <Send size={16} />
            <span>Send</span>
          </button>
        </form>
      </div>
    </div>
  );
}
