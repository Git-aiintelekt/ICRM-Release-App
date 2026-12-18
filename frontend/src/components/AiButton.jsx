import { useState } from 'react';
import { useAuth } from '../context/AuthContext';

// "✦ Write with AI": runs write() (a Claude call through the server) and shows its error. Hidden until AI is set up.
// confirmReplace: asked first when it would replace text already typed.
function AiButton({ label = 'Write with AI', write, confirmReplace, disabled }) {
  const { user } = useAuth();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  if (!user?.aiEnabled) {
    return null;
  }
  const run = async () => {
    if (confirmReplace && !window.confirm(confirmReplace)) return;
    setBusy(true);
    setError(null);
    try {
      await write();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <span className="ai-button-wrap">
      <button type="button" className="ai-button" onClick={run} disabled={busy || disabled} title="Claude writes a draft; check it before saving">
        <span aria-hidden="true">✦</span> {busy ? 'Writing…' : label}
      </button>
      {error && <span className="form-error ai-button-error">{error}</span>}
    </span>
  );
}

export default AiButton;
