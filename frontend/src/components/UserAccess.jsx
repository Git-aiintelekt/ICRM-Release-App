import { useState } from 'react';
import { useProduct } from '../context/ProductContext';
import { AdminAreasSummary } from './AdminAreas';
import { updateUserProducts } from '../services/adminSettingsService';

// Settings → Users & access: what one user or Jira viewer may see, in the table.
// canConfigure: only super admins choose an admin's menus and tabs.
export function AccessSummary({ user, open, onToggle, canConfigure }) {
  const { products } = useProduct();
  if (user.role === 'superadmin') {
    return <span className="cell-sub">Everything</span>;
  }
  return (
    <>
      {user.role === 'admin' && <AdminAreasSummary user={user} />}
      {user.role !== 'admin' && user.access.length === 0 && <span className="cell-sub">Nothing assigned yet</span>}
      {user.role !== 'admin' && user.access.map((a) => (
        <span key={a.productId} className="cell-sub">
          {a.label}
          {products.some((p) => p.parentId === a.productId) && ' – Shared (all clients)'}
          {a.projects.length > 0 && `: only ${a.projects.join(', ')}`}
        </span>
      ))}
      {(canConfigure || user.role !== 'admin') && (
        <button type="button" className="button button-secondary" onClick={onToggle} aria-expanded={open}>
          {open ? 'Close' : 'Configure'}
        </button>
      )}
    </>
  );
}

// The form under the user's row: tick products and clients, and for each its Jira projects (All, or only
// some). The server applies it to every page, not only to the pickers (releases/access.py).
export function AccessEditor({ user, projectKeys, onSaved, onCancel }) {
  const { products } = useProduct();
  // product id -> its Jira projects; a product that isn't a key isn't assigned.
  const [picked, setPicked] = useState(() => Object.fromEntries(user.access.map((a) => [a.productId, a.projects])));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const ordered = products
    .filter((p) => p.parentId == null)
    .flatMap((top) => {
      const clients = products.filter((p) => p.parentId === top.id);
      // With clients, the product is only a heading; its shared notes, every client's changes, are the last row.
      return clients.length ? [{ heading: top.name, id: `heading-${top.id}` }, ...clients, { ...top, shared: true }] : [top];
    });
  const rows = ordered.filter((p) => !p.heading);

  const toggleProduct = (id) => {
    const next = { ...picked };
    if (next[id]) delete next[id];
    else next[id] = [];
    setPicked(next);
  };
  const everything = rows.length > 0 && rows.every((p) => picked[p.id]);
  const toggleEverything = () =>
    setPicked(everything ? {} : Object.fromEntries(rows.map((p) => [p.id, picked[p.id] ?? []])));
  // Choosing a Jira project of a product that isn't ticked ticks it too.
  const toggleProject = (id, key) => {
    const current = picked[id] ?? [];
    setPicked({ ...picked, [id]: current.includes(key) ? current.filter((k) => k !== key) : [...current, key] });
  };
  const things = user.role === 'user' ? 'changes' : 'changes and tickets';

  const save = async (event) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      onSaved(
        await updateUserProducts(
          user.id,
          Object.entries(picked).map(([id, projects]) => ({ productId: Number(id), projects }))
        )
      );
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  };

  return (
    <form className="user-access" onSubmit={save}>
      <p className="user-access-intro">
        <strong>What {user.displayName || user.username} can see.</strong> Tick a product or client, or click its Jira
        projects: <strong>All</strong>, or only some (e.g. CT). A project that isn&apos;t listed is added in{' '}
        <strong>Settings → Integrations → Jira projects</strong>.
      </p>
      <div className="user-access-table">
        <div className="user-access-row user-access-head">
          <label className="user-access-check">
            <input
              type="checkbox"
              checked={everything}
              ref={(box) => {
                if (box) box.indeterminate = !everything && Object.keys(picked).length > 0;
              }}
              onChange={toggleEverything}
              disabled={busy}
            />
            <span>All products and clients</span>
          </label>
          <span>Jira projects</span>
          <span>What they will see</span>
        </div>
        {ordered.map((p) => {
          if (p.heading) {
            return (
              <div key={p.id} className="user-access-row user-access-product">
                {p.heading}
              </div>
            );
          }
          const projects = picked[p.id];
          const keys = [...new Set([...projectKeys, ...(projects ?? [])])];
          return (
            <div key={p.id} className={p.parentId == null && !p.shared ? 'user-access-row' : 'user-access-row user-access-client'}>
              <label className="user-access-check">
                <input type="checkbox" checked={Boolean(projects)} onChange={() => toggleProduct(p.id)} disabled={busy} />
                <span>
                  {p.shared ? 'Shared (all clients)' : p.name}
                  {p.shared && <small>Every client&apos;s changes, also of clients not ticked here</small>}
                </span>
              </label>
              <div className="user-access-projects" role="group" aria-label={`Jira projects of ${p.label}`}>
                <button
                  type="button"
                  className={projects?.length === 0 ? 'chip chip-active' : 'chip'}
                  aria-pressed={projects?.length === 0}
                  onClick={() => setPicked({ ...picked, [p.id]: [] })}
                  disabled={busy}
                >
                  All
                </button>
                {keys.map((key) => (
                  <button
                    key={key}
                    type="button"
                    className={projects?.includes(key) ? 'chip chip-active' : 'chip'}
                    aria-pressed={Boolean(projects?.includes(key))}
                    onClick={() => toggleProject(p.id, key)}
                    disabled={busy}
                  >
                    {key}
                  </button>
                ))}
              </div>
              <span className={projects ? 'user-access-sees' : 'user-access-none'}>
                {!projects && 'Not shown'}
                {projects?.length === 0 && (p.shared ? `All ${things} of every client` : `All ${things}`)}
                {projects?.length > 0 && `Only ${projects.join(', ')} ${things}`}
              </span>
            </div>
          );
        })}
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
