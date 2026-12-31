import { useEffect } from 'react';
import { createPortal } from 'react-dom';
import { formatSize } from '../lib/uploadLimits';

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
// the text of the release notes document if it is attached, and the button that sends it.
export default function EmailPreview({ email, busy, error, onSend, onClose }) {
  const { document: doc } = email;
  const attached = [email.attachment, ...email.files].filter(Boolean);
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
                      📎 {file.name} <span className="cell-sub">{formatSize(file.size)}</span>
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
            {email.links.length > 0 && (
              <div className="email-preview-links">
                <strong>Images and videos</strong>
                <ul>
                  {email.links.map((link) => (
                    <li key={link.url}>
                      <a href={link.url} target="_blank" rel="noreferrer">
                        {link.name}
                      </a>{' '}
                      <span className="cell-sub">{formatSize(link.size)}</span>
                    </li>
                  ))}
                </ul>
                <span className="cell-sub">{email.linksUntil}</span>
              </div>
            )}
          </div>
          {email.links.length > 0 && (
            <p className="cell-sub">
              Sent as links, so the email stays small enough to arrive.
              {email.picturesLinked && ' The screenshots are left out of the Word document for the same reason.'} Anyone who has a
              link can open that file without signing in.
            </p>
          )}
          {email.linksLocal && (
            <p className="form-error" role="alert">
              These links only open on this computer: the server&apos;s APP_BASE_URL setting is still localhost.
            </p>
          )}
          {email.code && (
            <div className="email-preview-code">
              <h4>Inside {email.code.name}</h4>
              {email.code.lines && (
                <p className="form-error" role="note">
                  Everyone this email goes to will see source code. {email.code.hidden > 0 && `${email.code.hidden} possible passwords, keys or personal details are hidden in it. `}
                  The check can miss some: download the document and read it if it goes to a client.
                </p>
              )}
              {email.code.issues.map((issue) => (
                <details key={issue.key}>
                  <summary>
                    {issue.key} · {issue.files.length} {issue.files.length === 1 ? 'file' : 'files'}
                  </summary>
                  <ul>
                    {issue.files.map((path) => (
                      <li key={path}>{path}</li>
                    ))}
                  </ul>
                </details>
              ))}
            </div>
          )}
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
