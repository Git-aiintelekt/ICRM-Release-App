import { useEffect } from 'react';
import { createPortal } from 'react-dom';

const size = (bytes) => (bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`);

function Pictures({ count }) {
  return count > 0 ? (
    <p className="cell-sub">
      {count} {count === 1 ? 'picture' : 'pictures'} in the document
    </p>
  ) : null;
}

function Lines({ title, lines }) {
  return lines.length > 0 ? (
    <>
      <h5>{title}</h5>
      <ul>
        {lines.map((line, index) => (
          <li key={index}>{line}</li>
        ))}
      </ul>
    </>
  ) : null;
}

// Email / download → Preview email: the email as the server will send it (releases/services/release_email.py preview),
// the text of the release notes document if it is attached, and the button that sends it. files: the sender's own attachments.
export default function EmailPreview({ email, files, busy, error, onSend, onClose }) {
  const { document: doc } = email;
  const attached = [email.attachment, ...files].filter(Boolean);
  const people = email.to.length + email.cc.length;

  useEffect(() => {
    const onEsc = (event) => event.key === 'Escape' && !busy && onClose();
    window.addEventListener('keydown', onEsc);
    return () => window.removeEventListener('keydown', onEsc);
  }, [busy, onClose]);

  return createPortal(
    <div className="modal-backdrop">
      <div className="modal email-preview" role="dialog" aria-modal="true" aria-labelledby="email-preview-title">
        <div className="modal-head">
          <h3 id="email-preview-title">Check the email before sending</h3>
          <button type="button" className="modal-close" onClick={onClose} disabled={busy} aria-label="Close">
            ×
          </button>
        </div>
        <div className="modal-body">
          <dl className="email-preview-head">
            <dt>From</dt>
            <dd>{email.from}</dd>
            <dt>To</dt>
            <dd>{email.to.join(', ')}</dd>
            {email.cc.length > 0 && (
              <>
                <dt>Cc</dt>
                <dd>{email.cc.join(', ')}</dd>
              </>
            )}
            {email.replyTo.length > 0 && (
              <>
                <dt>Replies go to</dt>
                <dd>{email.replyTo.join(', ')}</dd>
              </>
            )}
            <dt>Subject</dt>
            <dd>
              <strong>{email.subject}</strong>
            </dd>
            {attached.length > 0 && (
              <>
                <dt>Attached</dt>
                <dd>
                  {attached.map((file, index) => (
                    <span key={index} className="email-preview-file">
                      📎 {file.name} <span className="cell-sub">{size(file.size)}</span>
                    </span>
                  ))}
                </dd>
              </>
            )}
          </dl>
          <div className="email-preview-body">
            {email.logo && (
              <div className="email-preview-logo" style={{ textAlign: email.logo.align }}>
                <img src={email.logo.url} alt={email.logo.name} width={email.logo.width} height={email.logo.height} />
              </div>
            )}
            {email.body || <span className="cell-sub">No message typed.</span>}
          </div>
          {doc && <h4>Inside {email.attachment.name}</h4>}
          {doc && (
            <div className="email-preview-doc">
              <p className="email-preview-doc-title">{doc.title}</p>
              <p className="cell-sub">{doc.when}</p>
              {doc.summary && <p className="email-preview-text">{doc.summary}</p>}
              <Lines title="Highlights" lines={doc.highlights} />
              <Pictures count={doc.pictures} />
              {doc.sections.map((section) => (
                <section key={section.heading}>
                  <h5>{section.heading}</h5>
                  {section.items.map((item, index) => (
                    <div key={index} className="email-preview-item">
                      <p>
                        {item.jiraId && <span className="cell-sub">{item.jiraId} </span>}
                        <strong>{item.title}</strong>
                      </p>
                      {item.description && <p className="email-preview-text">{item.description}</p>}
                      <Pictures count={item.pictures} />
                    </div>
                  ))}
                </section>
              ))}
              <Lines title="Known issues" lines={doc.knownIssues} />
              <Lines title="Upgrade notes" lines={doc.upgradeNotes} />
            </div>
          )}
        </div>
        {error && (
          <p className="form-error email-preview-error" role="alert">
            {error}
          </p>
        )}
        {email.delivery !== 'smtp' && (
          <p className="cell-sub email-preview-error">This server is in test mode: the email is not delivered.</p>
        )}
        <div className="modal-foot">
          <button type="button" className="button button-secondary" onClick={onClose} disabled={busy}>
            Back to edit
          </button>
          <button type="button" className="button button-primary" onClick={onSend} disabled={busy}>
            {busy ? 'Sending…' : `Send to ${people} ${people === 1 ? 'person' : 'people'}`}
          </button>
        </div>
      </div>
    </div>,
    document.body
  );
}
