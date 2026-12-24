import { useEffect, useRef, useState } from "react";
import { useAuth } from "../context/AuthContext";
import { useProduct } from "../context/ProductContext";
import { Link } from "../lib/router";
import { publicKeyOf } from "../lib/navigation";
import { askApp, askAssistant, askPublic } from "../services/aiService";

const START_SUGGESTIONS = [
  "What's new in the latest version?",
  "Open tickets",
  "Security fixes",
  "Versions",
  "Help",
];
const PUBLIC_SUGGESTIONS = START_SUGGESTIONS.filter((s) => s !== "Open tickets");
const MOOD_SECONDS = 2;
const HIDDEN_KEY = "robotHidden"; // this browser only: the person put the robot away (the chat still opens from Ask)

const storedHidden = () => {
  try {
    return window.localStorage.getItem(HIDDEN_KEY) === "1";
  } catch {
    return false;
  }
};

// **bold** and "- " bullets from the answer, as React elements (no HTML from the answer is ever rendered).
function Answer({ text }) {
  const inline = (line, key) =>
    line
      .split(/(\*\*[^*]+\*\*)/g)
      .map((part, i) =>
        part.startsWith("**") && part.endsWith("**") ? (
          <strong key={`${key}-${i}`}>{part.slice(2, -2)}</strong>
        ) : (
          part
        ),
      );
  const blocks = [];
  let list = null;
  text.split("\n").forEach((raw, index) => {
    const line = raw.trimEnd();
    const bullet = line.match(/^\s*[-*•]\s+(.*)$/);
    if (bullet) {
      list = list ?? [];
      list.push(<li key={index}>{inline(bullet[1], index)}</li>);
      return;
    }
    if (list) {
      blocks.push(<ul key={`ul-${index}`}>{list}</ul>);
      list = null;
    }
    if (line.trim()) blocks.push(<p key={index}>{inline(line, index)}</p>);
  });
  if (list) blocks.push(<ul key="ul-end">{list}</ul>);
  return <div className="assistant-answer">{blocks}</div>;
}

// The robot: an original little character drawn here (SVG) and animated with CSS only (App.css, "robot").
function Robot() {
  return (
    <svg className="robot-svg" viewBox="0 0 64 80" aria-hidden="true">
      <line x1="32" y1="5" x2="32" y2="12" className="robot-stroke" />
      <circle cx="32" cy="5" r="3.2" className="robot-light" />
      <rect x="9" y="22" width="4" height="9" rx="2" className="robot-ear" />
      <rect x="51" y="22" width="4" height="9" rx="2" className="robot-ear" />
      <rect
        x="12"
        y="12"
        width="40"
        height="28"
        rx="11"
        className="robot-head"
      />
      <rect
        x="17"
        y="18"
        width="30"
        height="15"
        rx="7.5"
        className="robot-visor"
      />
      <g className="robot-eyes">
        <ellipse cx="25.5" cy="25.5" rx="3" ry="3.4" className="robot-eye" />
        <ellipse cx="38.5" cy="25.5" rx="3" ry="3.4" className="robot-eye" />
      </g>
      <path d="M27 36 Q32 38.5 37 36" className="robot-mouth" />
      <g className="robot-leg robot-leg-left">
        <rect
          x="21"
          y="62"
          width="7"
          height="12"
          rx="3"
          className="robot-limb"
        />
        <rect
          x="18.5"
          y="72"
          width="11"
          height="5"
          rx="2.5"
          className="robot-foot"
        />
      </g>
      <g className="robot-leg robot-leg-right">
        <rect
          x="36"
          y="62"
          width="7"
          height="12"
          rx="3"
          className="robot-limb"
        />
        <rect
          x="34.5"
          y="72"
          width="11"
          height="5"
          rx="2.5"
          className="robot-foot"
        />
      </g>
      <g className="robot-arm robot-arm-left">
        <rect
          x="8"
          y="44"
          width="6"
          height="15"
          rx="3"
          className="robot-limb"
        />
      </g>
      <g className="robot-arm robot-arm-right">
        <rect
          x="50"
          y="44"
          width="6"
          height="15"
          rx="3"
          className="robot-limb"
        />
      </g>
      <rect
        x="15"
        y="42"
        width="34"
        height="22"
        rx="8"
        className="robot-body"
      />
      <circle cx="32" cy="53" r="4.5" className="robot-core" />
    </svg>
  );
}

// The assistant: a robot stands in the bottom left corner of every signed-in page; click it (or Ask in the header) to chat.
// Answers come from this app's own data about the selected product or client (releases/services/app_assistant.py),
// with no AI service. When Claude is set up (user.aiEnabled), questions it doesn't recognise go to Claude.
// publicPath: on the public page, whoever opens it: only that page's release notes, no Jira and no Claude.
function AssistantChat({ publicPath = null, publicLabel = null }) {
  const { user: signedInUser } = useAuth();
  const user = publicPath ? null : signedInUser;
  const { product } = useProduct();
  const [open, setOpen] = useState(false);
  const [turns, setTurns] = useState([]); // {role, content, links?, suggestions?, ai?, error?}
  const [question, setQuestion] = useState("");
  const [busy, setBusy] = useState(false);
  const [mood, setMood] = useState("idle"); // idle, thinking, happy, sad
  const [robotHidden, setRobotHidden] = useState(storedHidden);
  const toggleRobot = () => {
    const next = !robotHidden;
    setRobotHidden(next);
    try {
      if (next) window.localStorage.setItem(HIDDEN_KEY, "1");
      else window.localStorage.removeItem(HIDDEN_KEY);
    } catch {
      // private browsing: hidden for this page only
    }
  };
  const endRef = useRef(null);
  const inputRef = useRef(null);
  const moodTimer = useRef(null);
  const who = (publicPath ? publicLabel : product?.label) ?? "this product";
  // The answers link to the signed-in pages ("/?q=…", "/#icrm-v1090"): the public page is at its own address.
  const pageLink = (to) => (publicPath ? publicPath + to.replace(/^\//, "") : to);

  // A conversation is about one product or client.
  const [seenProduct, setSeenProduct] = useState(product?.id);
  if (product?.id !== seenProduct) {
    setSeenProduct(product?.id);
    setTurns([]);
  }

  useEffect(() => {
    endRef.current?.scrollIntoView({ block: "end" });
  }, [turns, busy]);
  useEffect(() => {
    if (open) inputRef.current?.focus();
  }, [open]);
  useEffect(() => {
    const show = () => setOpen(true); // the header's Ask button
    window.addEventListener("assistant:open", show);
    return () => window.removeEventListener("assistant:open", show);
  }, []);
  useEffect(() => () => clearTimeout(moodTimer.current), []);

  const feel = (next) => {
    clearTimeout(moodTimer.current);
    setMood(next);
    moodTimer.current = setTimeout(() => setMood("idle"), MOOD_SECONDS * 1000);
  };

  const ask = async (text) => {
    const q = text.trim();
    if (!q || busy) return;
    setTurns((current) => [...current, { role: "user", content: q }]);
    setQuestion("");
    setBusy(true);
    try {
      const reply = await (publicPath ? askPublic(q, publicKeyOf(publicPath)) : askApp(q));
      let turn = {
        role: "assistant",
        content: reply.text,
        links: reply.links,
        suggestions: reply.suggestions,
      };
      if (!reply.understood && user?.aiEnabled) {
        // Not one of the built-in questions: Claude answers from the release notes.
        const history = turns
          .filter((t) => !t.error)
          .map(({ role, content }) => ({ role, content }));
        const ai = await askAssistant(q, history);
        turn = { role: "assistant", content: ai.answer, ai: true };
      }
      setTurns((current) => [...current, turn]);
      feel("happy");
    } catch (err) {
      setTurns((current) => [
        ...current,
        { role: "assistant", content: err.message, error: true },
      ]);
      feel("sad");
    } finally {
      setBusy(false);
    }
  };
  const submit = (event) => {
    event.preventDefault();
    ask(question);
  };
  const onKey = (event) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      ask(question);
    }
  };

  const last = turns[turns.length - 1];
  const suggestions = busy
    ? []
    : turns.length === 0
      ? publicPath
        ? PUBLIC_SUGGESTIONS
        : START_SUGGESTIONS
      : (last?.suggestions ?? []);

  return (
    <>
      {!robotHidden && (
        <button
          type="button"
          className={`robot robot-${busy ? "thinking" : mood}${open ? " robot-parked" : ""}`}
          onClick={() => setOpen(!open)}
          aria-expanded={open}
          aria-controls="assistant-panel"
          aria-label={
            open ? "Close the Release assistant" : "Open the Release assistant"
          }
        >
          <Robot />
          {!open && <span className="robot-bubble">Ask me about {who}!</span>}
        </button>
      )}
      {open && (
        <section
          id="assistant-panel"
          className="assistant-panel"
          aria-label="Release assistant"
        >
          <header className="assistant-head">
            <div>
              <strong>Release assistant</strong>
              <span>{publicPath ? "Releases" : "Releases, Jira tickets"} and changes of {who}</span>
            </div>
            {turns.length > 0 && (
              <button
                type="button"
                className="assistant-clear"
                onClick={() => setTurns([])}
                disabled={busy}
              >
                New chat
              </button>
            )}
            <button
              type="button"
              className="assistant-clear"
              onClick={toggleRobot}
              title={
                robotHidden
                  ? "Bring the robot back"
                  : "Put the robot away (Ask in the menu still opens this chat)"
              }
            >
              {robotHidden ? "Show robot" : "Hide robot"}
            </button>
            <button
              type="button"
              className="assistant-close"
              onClick={() => setOpen(false)}
              aria-label="Close"
            >
              ×
            </button>
          </header>
          <div className="assistant-body" aria-live="polite">
            {turns.length === 0 && (
              <div className="assistant-welcome">
                <p>
                  Hi! I&apos;m the Release assistant. Ask me about{" "}
                  <strong>{who}</strong>: what&apos;s new in a version,{" "}
                  {publicPath ? (
                    "security fixes, a word to look for"
                  ) : (
                    <>
                      open tickets, a Jira ID like <strong>CT-532</strong>
                    </>
                  )}
                  , or compare two versions.
                </p>
              </div>
            )}
            {turns.map((turn, index) => (
              <div
                key={index}
                className={`assistant-msg ${turn.role}${turn.error ? " error" : ""}`}
              >
                {turn.role === "assistant" && !turn.error ? (
                  <Answer text={turn.content} />
                ) : (
                  <p>{turn.content}</p>
                )}
                {turn.links?.length > 0 && (
                  <div className="assistant-links">
                    {turn.links.map((link) => (
                      <Link key={link.to} to={pageLink(link.to)}>
                        {link.label} →
                      </Link>
                    ))}
                  </div>
                )}
                {turn.ai && (
                  <p className="assistant-note">
                    Answered by AI: check the release notes before sharing.
                  </p>
                )}
              </div>
            ))}
            {busy && (
              <div
                className="assistant-msg assistant typing"
                aria-label="The assistant is looking"
              >
                <span />
                <span />
                <span />
              </div>
            )}
            {suggestions.length > 0 && (
              <div className="assistant-suggestions">
                {suggestions.map((s) => (
                  <button key={s} type="button" onClick={() => ask(s)}>
                    {s}
                  </button>
                ))}
              </div>
            )}
            <div ref={endRef} />
          </div>
          <form className="assistant-input" onSubmit={submit}>
            <textarea
              ref={inputRef}
              rows={1}
              value={question}
              onChange={(event) => setQuestion(event.target.value)}
              onKeyDown={onKey}
              placeholder={publicPath ? "Ask about releases…" : "Ask about releases or a Jira ID…"}
              maxLength={500}
              aria-label="Your question"
            />
            <button
              type="submit"
              disabled={busy || !question.trim()}
              aria-label="Send"
            >
              ➤
            </button>
          </form>
          <p className="assistant-foot">
            Answers come from {publicPath ? "the release notes of" : "this app's data for"} {who}.
          </p>
        </section>
      )}
    </>
  );
}

export default AssistantChat;
