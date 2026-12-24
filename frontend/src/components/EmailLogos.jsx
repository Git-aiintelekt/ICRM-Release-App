import { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { ApiState } from './IntegrationUI';
import { useApi } from '../lib/integrationData';
import { addEmailLogo, getEmailLogos, removeEmailLogo } from '../services/adminReleaseEditService';

const MAX_MB = 1; // the server checks the same (releases/api.py MAX_LOGO_BYTES)

// Add and remove logos, and with onUse pick one. No <form>: on the email page this is inside the email's form.
function LogoLibrary({ logos, onSaved, chosen = null, onUse }) {
  const [picked, setPicked] = useState(null); // { file, url }: chosen, not saved yet
  const [name, setName] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => () => picked && URL.revokeObjectURL(picked.url), [picked]);

  const pick = (event) => {
    const file = event.target.files[0];
    event.target.value = '';
    if (!file) return;
    if (file.size > MAX_MB * 1024 * 1024) {
      setError(`The logo is larger than ${MAX_MB} MB.`);
      return;
    }
    setError(null);
    setPicked({ file, url: URL.createObjectURL(file) });
    if (!name.trim()) setName(file.name.replace(/\.[^.]+$/, '').slice(0, 100));
  };
  const run = async (call) => {
    setBusy(true);
    setError(null);
    try {
      onSaved(await call());
      return true;
    } catch (err) {
      setError(err.message);
      return false;
    } finally {
      setBusy(false);
    }
  };
  const save = async () => {
    if (await run(() => addEmailLogo(name.trim(), picked.file))) {
      setPicked(null);
      setName('');
    }
  };

  return (
    <div className="logo-library">
      <div className="logo-add">
        <label className={`button button-secondary${busy ? ' is-disabled' : ''}`}>
          {picked ? 'Choose another picture' : 'Choose a picture'}
          <input type="file" accept="image/png,image/jpeg,image/gif" onChange={pick} disabled={busy} hidden />
        </label>
        {picked && (
          <>
            <img src={picked.url} alt="The chosen logo" className="logo-image" />
            <input className="input" value={name} onChange={(event) => setName(event.target.value)} maxLength={100} placeholder="Name, e.g. Citi" aria-label="Logo name" />
            <button type="button" className="button button-primary" onClick={save} disabled={busy || !name.trim()}>
              {busy ? 'Saving…' : 'Save logo'}
            </button>
          </>
        )}
        <span className="cell-sub">PNG, JPG or GIF, up to {MAX_MB} MB.</span>
      </div>
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
      {logos.length > 0 ? (
        <ul className="logo-grid">
          {logos.map((logo) => (
            <li key={logo.id} className={`logo-tile${chosen === logo.id ? ' is-chosen' : ''}`}>
              {onUse ? (
                <button type="button" className="logo-use" onClick={() => onUse(logo.id)} disabled={busy} title={`Use ${logo.name}`}>
                  <img src={logo.url} alt="" className="logo-image" />
                  <span className="logo-name">{logo.name}</span>
                </button>
              ) : (
                <>
                  <img src={logo.url} alt="" className="logo-image" />
                  <span className="logo-name" title={logo.name}>
                    {logo.name}
                  </span>
                </>
              )}
              <button
                type="button"
                className="button button-ghost"
                disabled={busy}
                aria-label={`Remove ${logo.name}`}
                onClick={() => window.confirm(`Remove the logo ${logo.name}? No product can use it any more. Emails already sent keep it.`) && run(() => removeEmailLogo(logo.id))}
              >
                Remove
              </button>
            </li>
          ))}
        </ul>
      ) : (
        <p className="cell-sub">No logos yet.</p>
      )}
    </div>
  );
}

function LogoPopup({ logos, chosen, onUse, onSaved, onClose }) {
  useEffect(() => {
    const onEsc = (event) => event.key === 'Escape' && onClose();
    window.addEventListener('keydown', onEsc);
    return () => window.removeEventListener('keydown', onEsc);
  }, [onClose]);
  return createPortal(
    <div className="modal-backdrop" onMouseDown={(event) => event.target === event.currentTarget && onClose()}>
      <div className="modal logo-popup" role="dialog" aria-modal="true" aria-labelledby="logo-popup-title">
        <div className="modal-head">
          <h3 id="logo-popup-title">Choose a logo</h3>
          <button type="button" className="modal-close" onClick={onClose} aria-label="Close">
            ×
          </button>
        </div>
        <div className="modal-body">
          {logos.length > 0 && <p className="cell-sub">Click a logo to use it in this email.</p>}
          <LogoLibrary logos={logos} onSaved={onSaved} chosen={chosen} onUse={onUse} />
        </div>
        <div className="modal-foot">
          <button type="button" className="button button-secondary" onClick={onClose}>
            Close
          </button>
        </div>
      </div>
    </div>,
    document.body
  );
}

const POSITIONS = [
  ['left', 'Left'],
  ['center', 'Center'],
  ['right', 'Right'],
];

// Email / download: only the logo of this email and where it goes; the popup has all of them. value: a logo's id or null.
export function LogoPicker({ logos, value, onChange, align, onAlign, onSaved, disabled }) {
  const [open, setOpen] = useState(false);
  const logo = logos.find((entry) => entry.id === value);
  return (
    <div className="field">
      <div className="address-label">
        <span>Logo (optional)</span>
        <button type="button" className="address-add" onClick={() => setOpen(true)} disabled={disabled} title="Choose, add or remove logos" aria-label="Choose a logo">
          +
        </button>
        {!logo && <span className="cell-sub">No logo. Click + to choose one.</span>}
      </div>
      {logo && (
        <div className="logo-position">
          <span className="logo-picked">
            <img src={logo.url} alt="" className="logo-image" />
            <span className="logo-name" title={logo.name}>
              {logo.name}
            </span>
            <button type="button" className="chip-remove" onClick={() => onChange(null)} disabled={disabled} aria-label="No logo" title="No logo">
              ×
            </button>
          </span>
          <span>Position</span>
          <div className="logo-position" role="radiogroup" aria-label="Logo position">
            {POSITIONS.map(([id, label]) => (
              <label key={id} className={`logo-tile logo-choice${align === id ? ' is-chosen' : ''}`}>
                <input type="radio" name="email-logo-position" checked={align === id} onChange={() => onAlign(id)} disabled={disabled} />
                {label}
              </label>
            ))}
          </div>
        </div>
      )}
      {open && (
        <LogoPopup
          logos={logos}
          chosen={value}
          onUse={(id) => {
            onChange(id);
            setOpen(false);
          }}
          onSaved={onSaved}
          onClose={() => setOpen(false)}
        />
      )}
    </div>
  );
}

// Settings → Email logos.
export default function EmailLogosTab() {
  const loaded = useApi(() => getEmailLogos(), []);
  const [changed, setChanged] = useState(null); // the list after an add or remove
  return (
    <>
      <p className="settings-hint">
        Logos for release notes emails, shared by every product and client. On <strong>Email / download</strong>, the +
        beside Logo opens them to pick one for that email.
      </p>
      <ApiState state={loaded} loadingText="Loading the logos…">
        {(data) => <LogoLibrary logos={changed ?? data} onSaved={setChanged} />}
      </ApiState>
    </>
  );
}
