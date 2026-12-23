import { useState } from 'react';
import { useAuth } from '../context/AuthContext';
import { ApiState } from './IntegrationUI';
import { useApi } from '../lib/integrationData';
import { NAV_ITEMS } from '../lib/navigation';
import { addScope, getIntegrationStatus, removeScope } from '../services/integrationsService';

const WHO = { canViewJira: 'Admins and Jira viewers', isAdmin: 'Admins', isSuperAdmin: 'Super admins' };
// Not a page: the robot assistant on every page (the server's integrations.models.ROBOT_MENU).
const ROBOT = { to: 'robot', label: 'Robot assistant', note: 'In the bottom left corner of every page', show: () => true, canHide: true };
const ROWS = [...NAV_ITEMS, ROBOT];

// Who sees a page while it's on (the same rule the top menu uses).
function audience(item) {
  if (item.show({ isAdmin: false, canViewJira: false })) return 'Everyone';
  if (item.show({ canViewJira: true })) return WHO.canViewJira;
  return item.show({ canViewJira: true, isAdmin: true }) ? WHO.isAdmin : WHO.isSuperAdmin;
}

// Settings → Menu: turn left-menu pages off (or back on) for everyone. Stored on the server (MENU_HIDDEN scope rows,
// audited as an integration scope change); a turned-off page is gone from the menu and closed by its address too.
function MenuTab() {
  const { refreshUser } = useAuth();
  const status = useApi(() => getIntegrationStatus(), []);
  const [busy, setBusy] = useState(null);
  const [error, setError] = useState(null);

  const toggle = async (item, turnOn, entry) => {
    setBusy(item.to);
    setError(null);
    try {
      if (turnOn) {
        await removeScope(entry.id);
      } else {
        await addScope({ kind: 'MENU_HIDDEN', value: item.to });
      }
      status.reload();
      await refreshUser();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(null);
    }
  };

  return (
    <ApiState state={status} loadingText="Loading the menu…">
      {(data) => {
        const hidden = data.scope.entries.filter((entry) => entry.kind === 'MENU_HIDDEN');
        return (
          <>
            <p className="settings-hint">
              Turn off the pages you don&apos;t need. A page that is off disappears from everyone&apos;s menu and can&apos;t
              be opened by its address either. Release Notes and Settings always stay on. The robot assistant can be turned off
              here too.
            </p>
            {error && (
              <p className="form-error" role="alert">
                {error}
              </p>
            )}
            <div className="review-table-wrap">
              <table className="data-table menu-table">
                <thead>
                  <tr>
                    <th scope="col">Page</th>
                    <th scope="col">Shown to</th>
                    <th scope="col">On</th>
                  </tr>
                </thead>
                <tbody>
                  {ROWS.map((item) => {
                    const entry = hidden.find((e) => e.value === item.to);
                    const on = !entry;
                    return (
                      <tr key={item.to} className={on ? undefined : 'row-muted'}>
                        <td>
                          <strong>{item.label}</strong>
                          {!item.canHide && <span className="cell-sub">Always on</span>}
                          {item.note && <span className="cell-sub">{item.note}</span>}
                        </td>
                        <td>{audience(item)}</td>
                        <td>
                          <label className={!item.canHide || busy ? 'toggle toggle-disabled' : 'toggle'}>
                            <input
                              type="checkbox"
                              role="switch"
                              checked={on}
                              disabled={!item.canHide || Boolean(busy)}
                              aria-label={`${item.label} ${on ? 'on' : 'off'}`}
                              onChange={(event) => toggle(item, event.target.checked, entry)}
                            />
                            <span className="toggle-track" aria-hidden="true" />
                          </label>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </>
        );
      }}
    </ApiState>
  );
}

export default MenuTab;
