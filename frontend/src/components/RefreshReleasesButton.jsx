import { useState } from 'react';
import { refreshReleaseNotes } from '../services/integrationsService';

const changes = (n) => `${n} new change${n === 1 ? '' : 's'}`;

function resultText({ added, versions }) {
  if (added === 0) {
    return 'Release notes are up to date: nothing new on the release branches.';
  }
  const each = Object.entries(versions).map(([version, n]) => `${version} (${n})`);
  return `${changes(added)} added as draft${added === 1 ? '' : 's'}: ${each.join(', ')}. A super admin approves them.`;
}

// Admins: read the release branches again now, instead of waiting for the automatic sync. onResult({ text, error })
// says what happened; onDone() reloads the page's releases.
function RefreshReleasesButton({ onDone, onResult }) {
  const [working, setWorking] = useState(false);

  const refresh = async () => {
    setWorking(true);
    onResult(null);
    try {
      const result = await refreshReleaseNotes();
      await onDone();
      onResult({ text: resultText(result) });
    } catch (err) {
      onResult({ text: err.message, error: true });
    } finally {
      setWorking(false);
    }
  };

  return (
    <button
      type="button"
      className="button button-secondary hero-action button-reload"
      onClick={refresh}
      disabled={working}
      aria-busy={working}
      title="Add the newest commits and Jira tickets of the release branches now"
    >
      <span className={working ? 'reload-icon spinning' : 'reload-icon'} aria-hidden="true">
        ↻
      </span>
      {working ? 'Refreshing…' : 'Refresh'}
    </button>
  );
}

export default RefreshReleasesButton;
