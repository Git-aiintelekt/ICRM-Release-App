import { ApiState } from './IntegrationUI';
import { useApi } from '../lib/integrationData';
import { getServerSettings } from '../services/adminSettingsService';

// Settings → Server settings (admins too): the settings kept in .env, with the values in use (config/server_settings.py). Read only: they change on the server.
export default function ServerSettings() {
  const groups = useApi(() => getServerSettings(), []);
  return (
    <>
      <p className="settings-hint">
        The values this server uses now. They can&apos;t be changed here: whoever manages the server edits{' '}
        <code>.env</code> and restarts the app. <strong>Default</strong> means nothing is set there, so the built-in
        value applies.
      </p>
      <ApiState state={groups} loadingText="Loading the server settings…">
        {(data) => (
          <div className="review-table-wrap">
            <table className="data-table server-settings">
              <thead>
                <tr>
                  <th scope="col">Setting</th>
                  <th scope="col">Value in use</th>
                  <th scope="col">What it does</th>
                </tr>
              </thead>
              {data.map((group) => (
                <tbody key={group.title}>
                  <tr>
                    <th scope="rowgroup" colSpan={3} className="server-settings-group">
                      {group.title}
                    </th>
                  </tr>
                  {group.rows.map((row) => (
                    <tr key={row.name}>
                      <td className="mono">{row.name}</td>
                      <td>
                        <strong>{row.value}</strong>
                        <span className="cell-sub">{row.fromEnv ? 'From .env' : 'Default'}</span>
                      </td>
                      <td>{row.purpose}</td>
                    </tr>
                  ))}
                </tbody>
              ))}
            </table>
          </div>
        )}
      </ApiState>
    </>
  );
}
