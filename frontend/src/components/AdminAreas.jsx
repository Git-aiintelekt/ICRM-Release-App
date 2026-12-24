import { useState } from 'react';
import { PAGE_AREAS, TAB_AREAS } from '../lib/areas';
import { updateAdminAreas } from '../services/adminSettingsService';

const names = (list, user) => list.filter((area) => user.areas.includes(area.id)).map((area) => area.label);

// Settings → Users & access, "Can see" of an admin.
export function AdminAreasSummary({ user }) {
  const pages = names(PAGE_AREAS, user);
  const tabs = names(TAB_AREAS, user);
  return (
    <>
      <span className="cell-sub">Every product and client</span>
      <span className="cell-sub">Menu: {pages.join(', ') || 'Release Notes only'}</span>
      <span className="cell-sub">Settings: {tabs.join(', ') || 'no tabs'}</span>
    </>
  );
}

// The form under an admin's row: which menus and Settings tabs this admin opens. Super admins only.
export function AdminAreasEditor({ user, onSaved, onCancel }) {
  const [picked, setPicked] = useState(user.areas);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  const toggle = (id) => setPicked(picked.includes(id) ? picked.filter((a) => a !== id) : [...picked, id]);

  const save = async (event) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      onSaved(await updateAdminAreas(user.id, picked));
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  };

  const group = (title, areas) => (
    <fieldset className="admin-areas-group" disabled={busy}>
      <legend>{title}</legend>
      {areas.map((area) => (
        <label key={area.id} className="user-access-check">
          <input type="checkbox" checked={picked.includes(area.id)} onChange={() => toggle(area.id)} />
          <span>
            {area.label}
            {area.note && <small>{area.note}</small>}
          </span>
        </label>
      ))}
    </fieldset>
  );

  return (
    <form className="user-access" onSubmit={save}>
      <p className="user-access-intro">
        <strong>What {user.displayName || user.username} can open.</strong> Tick the menus and Settings tabs this admin needs.
        Release Notes is always there. Approving changes, deleting a whole version and the connection keys stay with super
        admins.
      </p>
      <div className="admin-areas">
        {group('Menu', PAGE_AREAS)}
        {group('Settings tabs', TAB_AREAS)}
      </div>
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
      <div className="user-access-actions">
        <button type="submit" className="button button-primary" disabled={busy}>
          {busy ? 'Saving…' : 'Save access'}
        </button>
        <button type="button" className="button button-ghost" onClick={onCancel} disabled={busy}>
          Cancel
        </button>
      </div>
    </form>
  );
}
