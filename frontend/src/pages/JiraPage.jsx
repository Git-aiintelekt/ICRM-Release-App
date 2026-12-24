import { useEffect, useState } from 'react';
import { formatDateTime, formatNumber, serviceHealth, useApi } from '../lib/integrationData';
import { IntroText, PageIntro } from '../components/PageIntro';
import JiraIssueDetails from '../components/JiraIssueDetails';
import { Spinner } from '../components/Spinner';
import JiraIssueList from '../components/JiraIssueList';
import LiveJiraTickets from '../components/LiveJiraTickets';
import { useAuth } from '../context/AuthContext';
import { Link } from '../lib/router';
import { getJiraIssueDetail, getJiraIssues } from '../services/jiraService';
import { getIntegrationStatus } from '../services/integrationsService';
import { canOpen } from '../lib/areas';

// The imported 10.9 Jira list with seed and table data (unchanged from before the live integration).
function ImportedJiraIssues() {
  const [issues, setIssues] = useState([]);
  const [selectedId, setSelectedId] = useState(null);
  const [detail, setDetail] = useState(null);
  const [listLoading, setListLoading] = useState(true);
  const [detailLoading, setDetailLoading] = useState(false);
  const [listError, setListError] = useState(null);
  const [detailError, setDetailError] = useState(null);

  useEffect(() => {
    getJiraIssues()
      .then((data) => {
        setIssues(data);
        if (data.length > 0) {
          setSelectedId(data[0].jiraId);
        }
      })
      .catch(() => setListError('Unable to load Jira issues. Please try again later.'))
      .finally(() => setListLoading(false));
  }, []);

  useEffect(() => {
    if (!selectedId) {
      return;
    }
    setDetailLoading(true);
    setDetailError(null);
    getJiraIssueDetail(selectedId)
      .then(setDetail)
      .catch(() => setDetailError('Unable to load issue details.'))
      .finally(() => setDetailLoading(false));
  }, [selectedId]);

  return (
    <>
      {listLoading && <Spinner label="Loading Jira issues" />}
      {listError && <p className="status-text status-error">{listError}</p>}
      {!listLoading && !listError && issues.length === 0 && <p className="status-text">No Jira issues imported yet.</p>}

      {!listLoading && !listError && issues.length > 0 && (
        <div className="jira-layout">
          <JiraIssueList issues={issues} selectedId={selectedId} onSelect={setSelectedId} />
          <JiraIssueDetails issue={detail} loading={detailLoading} error={detailError} />
        </div>
      )}
    </>
  );
}

// The imported list is hidden; set to true to bring its tab back.
const SHOW_IMPORTED = false;

const TABS = [
  { id: 'live', label: 'Live tickets' },
  ...(SHOW_IMPORTED ? [{ id: 'imported', label: 'Imported release data' }] : []),
];

// Asked for only while the page's top section is open.
function JiraIntro() {
  const { user } = useAuth();
  const status = useApi(() => getIntegrationStatus(), []);
  const jira = status.data?.jira;
  const keys = jira?.projectKeys ?? [];
  return (
    <IntroText
      stats={
        jira && [
          { label: 'Projects', value: formatNumber(keys.length), sub: keys.join(', ') || 'none added' },
          { label: 'Jira', value: serviceHealth(jira).state, text: true, sub: `Synced ${formatDateTime(jira.lastSuccessAt)}`, wide: true },
        ]
      }
    >
      Live tickets from Jira (projects {keys.join(', ') || '…'})
      {SHOW_IMPORTED ? ', and the imported Jira list with its seed and table data.' : '.'}
      {canOpen(user, 'integrations') && (
        <>
          {' '}
          <Link to="/settings#integrations">Add or remove Jira projects</Link>
        </>
      )}
    </IntroText>
  );
}

function JiraPage({ search = '' }) {
  // Only the choice between the two tabs needs it.
  const status = useApi(() => (SHOW_IMPORTED ? getIntegrationStatus() : Promise.resolve(null)), []);
  // #imported, or filters in the URL (links from the Dashboard), pick the tab; otherwise it follows the status.
  const [chosen, setChosen] = useState(() => {
    if (!SHOW_IMPORTED) return 'live';
    if (window.location.hash === '#imported') return 'imported';
    return search.length > 1 ? 'live' : null;
  });
  // Until Jira is connected, open on the imported data, as this page always did.
  const tab = chosen ?? (status.loading ? null : status.data?.jira.configured ? 'live' : 'imported');

  const selectTab = (id) => {
    setChosen(id);
    window.history.replaceState(null, '', `${window.location.pathname}${window.location.search}${id === 'imported' ? '#imported' : ''}`);
  };

  return (
    <div className="page jira-page">
      <PageIntro title="Jira tickets">
        <JiraIntro />
      </PageIntro>
      {TABS.length > 1 && (
        <div className="tabs" role="tablist" aria-label="Jira sections">
          {TABS.map((item) => (
            <button
              key={item.id}
              type="button"
              role="tab"
              id={`tab-${item.id}`}
              aria-selected={tab === item.id}
              aria-controls={`panel-${item.id}`}
              className={tab === item.id ? 'tab active' : 'tab'}
              onClick={() => selectTab(item.id)}
            >
              {item.label}
            </button>
          ))}
        </div>
      )}

      {tab === null && <Spinner />}
      {tab && (
        <div role="tabpanel" id={`panel-${tab}`} aria-labelledby={`tab-${tab}`} className="tab-panel">
          {tab === 'live' ? <LiveJiraTickets search={search} /> : <ImportedJiraIssues />}
        </div>
      )}
    </div>
  );
}

export default JiraPage;
