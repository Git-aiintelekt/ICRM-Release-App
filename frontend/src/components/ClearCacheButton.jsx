import { useState } from 'react';
import { clearIntegrationCache } from '../services/integrationsService';

// "Clear cache & refresh": the server forgets its saved Jira / Bitbucket / GitHub answers, then onCleared() reloads
// the page's data, so a ticket closed or moved in Jira a moment ago shows at once (answers are otherwise reused for a
// few minutes).
function ClearCacheButton({ onCleared, busy = false }) {
  const [clearing, setClearing] = useState(false);
  const [error, setError] = useState(null);

  const clear = async () => {
    setClearing(true);
    setError(null);
    try {
      await clearIntegrationCache();
      await onCleared();
    } catch (err) {
      setError(err.message);
    } finally {
      setClearing(false);
    }
  };

  const working = clearing || busy;
  return (
    <span className="clear-cache">
      <button
        type="button"
        className="button button-ghost button-reload"
        onClick={clear}
        disabled={working}
        aria-busy={working}
        title="Read Jira, Bitbucket and GitHub again now, e.g. after closing or changing a ticket"
      >
        <span className={working ? 'reload-icon spinning' : 'reload-icon'} aria-hidden="true">
          ↻
        </span>
        {working ? 'Refreshing…' : 'Clear cache & refresh'}
      </button>
      {error && <span className="form-error clear-cache-error">{error}</span>}
    </span>
  );
}

export default ClearCacheButton;
