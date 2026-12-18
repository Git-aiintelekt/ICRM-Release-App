import { useEffect, useRef, useState } from 'react';
import { useProduct } from '../context/ProductContext';
import { askAssistant } from '../services/aiService';

const SUGGESTIONS = [
  'What’s new in the latest release?',
  'List the security fixes',
  'Summarise the last 3 releases for a client',
  'Which version fixed export problems?',
];

// **bold** and "- " bullets from the answer, as React elements (no HTML from the answer is ever rendered).
function Answer({ text }) {
  const inline = (line, key) =>
    line.split(/(\*\*[^*]+\*\*)/g).map((part, i) =>
      part.startsWith('**') && part.endsWith('**') ? <strong key={`${key}-${i}`}>{part.slice(2, -2)}</strong> : part
    );
  const blocks = [];
  let list = null;
  text.split('\n').forEach((raw, index) => {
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

// The Release assistant: a chat button on every signed-in page. Claude answers from the selected product's or
// client's release notes; the conversation lives only in this page and starts over for another product.
function AssistantChat() {
  const { product } = useProduct();
  const [open, setOpen] = useState(false);
  const [turns, setTurns] = useState([]); // {role, content, leftOut?, error?}
  const [question, setQuestion] = useState('');
  const [busy, setBusy] = useState(false);
  const endRef = useRef(null);
  const inputRef = useRef(null);
  const who = product?.label ?? 'this product';

  // A conversation is about one product or client.
  const [seenProduct, setSeenProduct] = useState(product?.id);
  if (product?.id !== seenProduct) {
    setSeenProduct(product?.id);
    setTurns([]);
  }

  useEffect(() => {
    endRef.current?.scrollIntoView({ block: 'end' });
  }, [turns, busy]);
  useEffect(() => {
    if (open) inputRef.current?.focus();
  }, [open]);
  useEffect(() => {
    const show = () => setOpen(true);  // the header's Ask AI button
    window.addEventListener('assistant:open', show);
    return () => window.removeEventListener('assistant:open', show);
  }, []);

  const ask = async (text) => {
    const q = text.trim();
    if (!q || busy) return;
    const history = turns.filter((t) => !t.error).map(({ role, content }) => ({ role, content }));
    setTurns((current) => [...current, { role: 'user', content: q }]);
    setQuestion('');
    setBusy(true);
    try {
      const result = await askAssistant(q, history);
      setTurns((current) => [...current, { role: 'assistant', content: result.answer, leftOut: result.leftOut }]);
    } catch (err) {
      setTurns((current) => [...current, { role: 'assistant', content: err.message, error: true }]);
    } finally {
      setBusy(false);
    }
  };
  const submit = (event) => {
    event.preventDefault();
    ask(question);
  };
  const onKey = (event) => {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      ask(question);
    }
  };

  return (
    <>
      <button
        type="button"
        className={open ? 'assistant-fab open' : 'assistant-fab'}
        onClick={() => setOpen(!open)}
        aria-expanded={open}
        aria-controls="assistant-panel"
        title="Ask the Release assistant"
      >
        <span aria-hidden="true">{open ? '×' : '✦'}</span>
        {!open && <span className="assistant-fab-label">Ask AI</span>}
      </button>
      {open && (
        <section id="assistant-panel" className="assistant-panel" aria-label="Release assistant">
          <header className="assistant-head">
            <div>
              <strong>Release assistant</strong>
              <span>Answers from the release notes of {who}</span>
            </div>
            {turns.length > 0 && (
              <button type="button" className="assistant-clear" onClick={() => setTurns([])} disabled={busy}>
                New chat
              </button>
            )}
          </header>
          <div className="assistant-body" aria-live="polite">
            {turns.length === 0 && (
              <div className="assistant-welcome">
                <p>
                  Hi! Ask me anything about the release notes of <strong>{who}</strong>: what changed, when something
                  was fixed, or a summary for a client.
                </p>
                <div className="assistant-suggestions">
                  {SUGGESTIONS.map((s) => (
                    <button key={s} type="button" onClick={() => ask(s)}>
                      {s}
                    </button>
                  ))}
                </div>
              </div>
            )}
            {turns.map((turn, index) => (
              <div key={index} className={`assistant-msg ${turn.role}${turn.error ? ' error' : ''}`}>
                {turn.role === 'assistant' && !turn.error ? <Answer text={turn.content} /> : <p>{turn.content}</p>}
                {turn.leftOut?.length > 0 && (
                  <p className="assistant-note">Older versions not read (too long): {turn.leftOut.join(', ')}</p>
                )}
              </div>
            ))}
            {busy && (
              <div className="assistant-msg assistant typing" aria-label="The assistant is writing">
                <span />
                <span />
                <span />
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
              placeholder="Ask about the release notes…"
              maxLength={2000}
              aria-label="Your question"
            />
            <button type="submit" disabled={busy || !question.trim()} aria-label="Send">
              ➤
            </button>
          </form>
          <p className="assistant-foot">AI can make mistakes: check the release notes before sharing.</p>
        </section>
      )}
    </>
  );
}

export default AssistantChat;
