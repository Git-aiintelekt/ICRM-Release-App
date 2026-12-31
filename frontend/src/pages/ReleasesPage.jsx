import { useEffect, useMemo, useState } from 'react';
import HeaderActions from '../components/HeaderActions';
import Icon from '../components/MenuIcon';
import { IntroText, PageIntro } from '../components/PageIntro';
import ReleaseEntry from '../components/ReleaseEntry';
import RefreshReleasesButton from '../components/RefreshReleasesButton';
import SensitiveReview from '../components/SensitiveReview';
import { Spinner } from '../components/Spinner';
import { useAuth } from '../context/AuthContext';
import { useProduct } from '../context/ProductContext';
import { publicKeyOf, publicLink } from '../lib/navigation';
import { onReleaseChange } from '../lib/releaseChanges';
import { CATEGORIES, CATEGORY_ORDER, formatReleaseDate, versionAnchor } from '../lib/releaseFormat';
import { usePanel } from '../lib/usePanel';
import { usePublicInfo } from '../lib/usePublicInfo';
import { Link, useLocation } from '../lib/router';
import { getAuthOptions } from '../services/authService';
import { getPublicReleases, getReleases, getReleasesToCheck } from '../services/releaseService';
import { canOpen } from '../lib/areas';

// Release manager only, while the public page is switched on: copies its link (or one version's) to share.
function CopyPublicLinkButton() {
  const { product } = useProduct();
  const [publicOn, setPublicOn] = useState(false);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    getAuthOptions()
      .then((options) => setPublicOn(Boolean(options.publicReleaseNotes)))
      .catch(() => null);
  }, []);

  if (!publicOn || !product?.publicKey) {
    return null;
  }
  const copy = async () => {
    // This product's or client's own link: its key, not its id, so other clients' links can't be guessed from it.
    const url = publicLink(product.publicKey);
    try {
      await navigator.clipboard.writeText(url);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      window.prompt('Copy the public link:', url);
    }
  };
  return (
    <button
      type="button"
      className="button button-secondary hero-action copy-link-button"
      onClick={copy}
      aria-label={copied ? 'Link copied' : 'Copy public link'}
      title="Copy public link: anyone with this link can read the approved changes without signing in (no Jira numbers)"
    >
      <Icon name={copied ? 'check' : 'link'} />
      {copied ? 'Link copied' : 'Copy public link'}
    </button>
  );
}

// Colour of each kind of change in the summary bars (the same as its label on the list).
const CATEGORY_TONE = { NEW_FEATURE: 'new', IMPROVEMENT: 'improved', BUG_FIX: 'fixed', SECURITY: 'security' };

function PanelToggle({ panel, open, onToggle, children }) {
  return (
    <button
      type="button"
      className={`chip panel-toggle panel-toggle-${panel}`}
      aria-expanded={open}
      aria-controls={open ? `releases-${panel}` : undefined}
      title={open ? 'Click to close' : 'Click to open'}
      onClick={onToggle}
    >
      <span className="panel-toggle-arrow" aria-hidden="true">
        ▸
      </span>
      {children}
    </button>
  );
}

// How many versions there are, and the latest version.
function releaseStats(releases) {
  const latest = releases.find((r) => r.isLatest);
  return [
    { label: 'Versions', value: releases.length },
    ...(latest
      ? [
          {
            label: 'Latest',
            value: <a href={`#${versionAnchor(latest.version)}`}>{latest.version}</a>,
            sub: formatReleaseDate(latest.releaseDate),
            wide: true,
          },
        ]
      : []),
  ];
}

// A thin bar of one version's changes by kind, in the same colours as the labels.
function MixBar({ items }) {
  if (items.length === 0) {
    return null;
  }
  return (
    <span className="mix-bar" aria-hidden="true">
      {CATEGORY_ORDER.map((key) => {
        const count = items.filter((item) => item.category === key).length;
        return count > 0 ? (
          <span key={key} className={`rail-tone-${CATEGORY_TONE[key]}`} style={{ flexGrow: count }} />
        ) : null;
      })}
    </span>
  );
}

const PROJECT_LIMIT = 6;
// Bar colours for the Jira projects, in order of size.
const PROJECT_TONES = ['#2563eb', '#7c3aed', '#10b981', '#f59e0b', '#ec4899', '#0ea5e9'];

// Under the version list (signed-in users): how many of the selected version's changes came from each Jira project.
function JiraProjects({ release }) {
  const projects = {};
  (release?.items ?? []).forEach((item) => {
    const key = item.jiraId?.split('-')[0];
    if (key) {
      projects[key] = (projects[key] ?? 0) + 1;
    }
  });
  const ranked = Object.entries(projects).sort((a, b) => b[1] - a[1]).slice(0, PROJECT_LIMIT);
  if (ranked.length === 0) {
    return null;
  }
  const most = ranked[0][1];

  return (
    <section className="side-card side-card-projects" aria-label={`Changes by Jira project in ${release.version}`}>
      <p className="sidebar-title">By Jira project</p>
      <p className="side-card-version">Version {release.version}</p>
      <ul className="side-projects">
        {ranked.map(([key, count], index) => (
          <li key={key}>
            <span className="side-project-label">
              <strong>{key}</strong>
              <span>{count}</span>
            </span>
            <span className="side-project-track">
              <span
                className="side-project-fill"
                style={{ width: `${(count / most) * 100}%`, background: PROJECT_TONES[index % PROJECT_TONES.length] }}
              />
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}

// Right-hand panel (1101px and wider), when opened: the version being read, its changes by kind (click one to filter), and a way back up.
function GlanceRail({ release, category, onCategory }) {
  if (!release) {
    return null;
  }
  const counts = CATEGORY_ORDER.map((key) => [key, release.items.filter((item) => item.category === key).length]);
  const most = Math.max(1, ...counts.map(([, count]) => count));
  return (
    <aside className="releases-rail" id="releases-glance" aria-label="This version at a glance">
      <div className="rail-card">
        <p className="sidebar-title">At a glance</p>
        <p className="rail-version">Version {release.version}</p>
        <p className="rail-date">
          {release.status === 'UPCOMING'
            ? `Coming ${release.plannedLabel ?? 'soon'}`
            : `Released ${formatReleaseDate(release.releaseDate)}`}
        </p>
        <p className="rail-total">
          <strong>{release.items.length}</strong> changes
        </p>
        <ul className="rail-bars">
          {counts.map(([key, count]) => (
            <li key={key}>
              <button
                type="button"
                className={category === key ? 'rail-bar rail-bar-active' : 'rail-bar'}
                aria-pressed={category === key}
                onClick={() => onCategory(category === key ? 'ALL' : key)}
                title={category === key ? 'Show all changes' : `Show only ${CATEGORIES[key].heading.toLowerCase()}`}
              >
                <span className="rail-bar-label">
                  {CATEGORIES[key].label}
                  <span className="rail-bar-count">{count}</span>
                </span>
                <span className="rail-bar-track">
                  <span
                    className={`rail-bar-fill rail-tone-${CATEGORY_TONE[key]}`}
                    style={{ width: `${(count / most) * 100}%` }}
                  />
                </span>
              </button>
            </li>
          ))}
        </ul>
      </div>
      <button type="button" className="link-button rail-top" onClick={() => window.scrollTo({ top: 0, behavior: 'smooth' })}>
        ↑ Back to top
      </button>
    </aside>
  );
}

function matches(item, query) {
  return [item.title, item.description, item.jiraId].some((value) => value?.toLowerCase().includes(query));
}

// publicView: the public page (/public/release-notes) for anyone, signed in or not. Read-only, without Jira numbers.
function ReleasesPage({ publicView = false }) {
  const { user: signedInUser } = useAuth();
  const { product } = useProduct();
  // The public page: the product or client its link's key names (no product picker there).
  const publicKey = publicView ? publicKeyOf(window.location.pathname) : null;
  const publicLabel = usePublicInfo(publicKey, publicView)?.label;
  const productName = publicView ? (publicLabel ?? 'C360') : (product?.label ?? 'product');
  const user = publicView ? null : signedInUser;
  const isAdmin = Boolean(user?.isAdmin);
  // Admins also get the changes hidden for sensitive information: only the "Sensitive info" button shows those.
  const [allReleases, setReleases] = useState([]);
  const releases = useMemo(
    () => allReleases.map((release) => ({ ...release, items: release.items.filter((item) => !item.sensitive?.length) })),
    [allReleases]
  );
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [query, setQuery] = useState(() => new URLSearchParams(window.location.search).get('q') ?? '');
  const { search: urlSearch } = useLocation();
  // The search box of the other pages sends ?q=...: follow it while this page stays open (state adjusted during render).
  const [seenSearch, setSeenSearch] = useState(urlSearch);
  if (urlSearch !== seenSearch) {
    setSeenSearch(urlSearch);
    const q = new URLSearchParams(urlSearch).get('q');
    if (q !== null || publicView) setQuery(q ?? '');
  }
  const [category, setCategory] = useState('ALL');
  // The side panels: closed until opened, so the release notes get the width. The public page starts with both open.
  const panelKey = `releases-${publicView ? 'public-' : ''}`;
  const [versionsOpen, toggleVersions] = usePanel(`${panelKey}versions-open`, publicView);
  const [glanceOpen, toggleGlance] = usePanel(`${panelKey}glance-open`, publicView);
  // The top section with the filters (the search is beside its name). Closing it closes the side panels it opens too. The public page starts
  // with it open.
  const intro = usePanel(`page-intro-${publicView ? 'public-' : ''}Release notes-open`, publicView);
  const showVersions = intro[0] && versionsOpen;
  const showGlance = intro[0] && glanceOpen;
  const [activeAnchor, setActiveAnchor] = useState(null);
  const [refreshed, setRefreshed] = useState(null); // what the Refresh button did: { text, error }

  useEffect(() => {
    (publicView ? getPublicReleases(publicKey) : isAdmin ? getReleasesToCheck() : getReleases())
      .then(setReleases)
      .catch((err) =>
        setError(
          publicView && err.status === 404
            ? 'These release notes are not available: the link is old or the public page is switched off. Ask the release manager for a new link.'
            : 'Unable to load release history. Please try again later.'
        )
      )
      .finally(() => setLoading(false));
  }, [publicView, publicKey, isAdmin]);

  // Which version is Latest is decided on the server (the highest released number); reload when an edit moves it.
  const reload = () =>
    (publicView ? getPublicReleases(publicKey) : isAdmin ? getReleasesToCheck() : getReleases()).then(setReleases).catch(() => null);

  // Admins: a change checked in the "Sensitive info" tab shows here without a reload.
  useEffect(
    () => (isAdmin ? onReleaseChange(() => getReleasesToCheck().then(setReleases).catch(() => null)) : undefined),
    [isAdmin]
  );

  // Honour deep links like /#icrm-v109 once the content exists.
  useEffect(() => {
    if (releases.length > 0 && window.location.hash) {
      document.getElementById(window.location.hash.slice(1))?.scrollIntoView();
    }
  }, [releases]);

  const hasReleases = !loading && !error && releases.length > 0;
  const filtering = query.trim() !== '' || category !== 'ALL';
  const visible = useMemo(() => {
    const q = query.trim().toLowerCase();
    return releases
      .map((release) => ({
        release,
        items: release.items.filter(
          (item) => (category === 'ALL' || item.category === category) && (!q || matches(item, q))
        ),
      }))
      .filter(({ items }) => !filtering || items.length > 0);
  }, [releases, query, category, filtering]);

  // Highlight the version currently in view in the side navigation.
  useEffect(() => {
    const entries = document.querySelectorAll('.release-entry');
    if (entries.length === 0) {
      return undefined;
    }
    const observer = new IntersectionObserver(
      (observed) => {
        const top = observed.filter((e) => e.isIntersecting).sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top)[0];
        if (top) {
          setActiveAnchor(top.target.id);
        }
      },
      { rootMargin: '-80px 0px -60% 0px' }
    );
    entries.forEach((entry) => observer.observe(entry));
    return () => observer.disconnect();
  }, [visible]);

  const totals = useMemo(() => {
    const counts = { ALL: 0 };
    releases.forEach((release) =>
      release.items.forEach((item) => {
        counts.ALL += 1;
        counts[item.category] = (counts[item.category] ?? 0) + 1;
      })
    );
    return counts;
  }, [releases]);

  // At the right end of the page's name, in view whether the top section is open or closed.
  const searchBox = hasReleases && (
    <input
      type="search"
      className="input search-input"
      autoComplete="off"
      placeholder={publicView ? 'Search changes…' : 'Search changes or Jira ID…'}
      aria-label="Search release notes"
      value={query}
      onChange={(event) => setQuery(event.target.value)}
    />
  );
  const tools = hasReleases && (
    <div className="releases-toolbar">
      <PanelToggle panel="versions" open={showVersions} onToggle={toggleVersions}>
        Versions <span className="chip-count">{releases.length}</span>
      </PanelToggle>
      <PanelToggle panel="glance" open={showGlance} onToggle={toggleGlance}>
        At a glance
      </PanelToggle>
      <div className="filter-chips" role="group" aria-label="Filter by type">
        {['ALL', ...CATEGORY_ORDER].map((key) => (
          <button
            key={key}
            type="button"
            className={category === key ? 'chip chip-active' : 'chip'}
            aria-pressed={category === key}
            onClick={() => setCategory(key)}
          >
            {key === 'ALL' ? 'All' : CATEGORIES[key].label}
            <span className="chip-count">{totals[key] ?? 0}</span>
          </button>
        ))}
      </div>
    </div>
  );
  // Said beside the page's name, so changes a filter leaves out are not missed while the section is closed.
  const filter = [category !== 'ALL' && CATEGORIES[category].label, query.trim() && `“${query.trim()}”`].filter(Boolean).join(', ');

  return (
    <div className="page releases-page">
      <PageIntro
        title="Release notes"
        panel={intro}
        end={searchBox}
        aside={
          !intro[0] &&
          filtering && (
            <p className="page-intro-filter">
              Showing only {filter}
              <button
                type="button"
                className="link-button"
                onClick={() => {
                  setQuery('');
                  setCategory('ALL');
                }}
              >
                Show all
              </button>
            </p>
          )
        }
      >
        <IntroText stats={releases.length > 0 && releaseStats(releases)}>
          New features, improvements and bug fixes shipped in every {productName} release
          {publicView ? '.' : ', linked to their Jira tickets.'}
        </IntroText>
        {tools}
      </PageIntro>

      {user?.isAdmin && (
        <HeaderActions>
          <RefreshReleasesButton onDone={reload} onResult={setRefreshed} />
          <SensitiveReview
            releases={allReleases}
            onSaved={(updated) => setReleases((current) => current.map((r) => (r.id === updated.id ? updated : r)))}
          />
          {canOpen(user, 'import') && (
            <Link to="/upload" className="button button-primary hero-action">
              Create release notes
            </Link>
          )}
          <CopyPublicLinkButton />
        </HeaderActions>
      )}

      {refreshed && (
        <p className={refreshed.error ? 'form-error releases-refreshed' : 'form-success releases-refreshed'} role="status">
          {refreshed.text}
        </p>
      )}
      {loading && <Spinner label="Loading release history" />}
      {error && <p className="status-text status-error">{error}</p>}
      {!loading && !error && releases.length === 0 && <p className="status-text">No {productName} release notes are published yet.</p>}

      {hasReleases && (
        <div
          className={['releases-layout', showVersions && 'with-versions', showGlance && 'with-glance'].filter(Boolean).join(' ')}
        >
          {showVersions && (
            <aside className="releases-sidebar" id="releases-versions">
              <nav aria-label="Versions">
                <p className="sidebar-title">Versions</p>
                <ul className="sidebar-versions">
                  {releases.map((release) => {
                    const anchor = versionAnchor(release.version);
                    return (
                      <li key={release.id}>
                        <a href={`#${anchor}`} className={activeAnchor === anchor ? 'active' : undefined}>
                          <span className="sidebar-version">
                            {release.version}
                            {release.isLatest && <span className="sidebar-latest">Latest</span>}
                          </span>
                          <span className="sidebar-date">
                            {release.status === 'UPCOMING'
                              ? `Coming ${release.plannedLabel ?? 'soon'}`
                              : formatReleaseDate(release.releaseDate)}
                            {release.items.length > 0 && ` · ${release.items.length} changes`}
                          </span>
                          <MixBar items={release.items} />
                        </a>
                      </li>
                    );
                  })}
                </ul>
              </nav>
              {!publicView && (
                <JiraProjects
                  release={
                    releases.find((r) => versionAnchor(r.version) === activeAnchor) ??
                    releases.find((r) => r.isLatest) ??
                    releases[0]
                  }
                />
              )}
            </aside>
          )}

          <div className="releases-main">
            {visible.length === 0 && <p className="status-text">No changes match your search.</p>}
            {visible.map(({ release, items }) => (
              <ReleaseEntry
                key={release.id}
                release={release}
                items={items}
                filtering={filtering}
                canEdit={Boolean(user?.isAdmin)}
                canApprove={Boolean(user?.isSuperAdmin)}
                canDelete={Boolean(user?.isSuperAdmin)}
                canArchive={canOpen(user, 'integrations')}
                onChange={(updated) => {
                  const before = releases.find((r) => r.id === updated.id);
                  setReleases((current) => current.map((r) => (r.id === updated.id ? updated : r)));
                  if (before && before.isLatest !== updated.isLatest) {
                    reload(); // Latest moved to or from this version: the server has updated the others too
                  }
                }}
                onDeleted={(id) => {
                  const wasLatest = releases.find((r) => r.id === id)?.isLatest;
                  setReleases((current) => current.filter((r) => r.id !== id));
                  if (wasLatest) {
                    reload(); // the next highest version is the latest now
                  }
                }}
              />
            ))}
          </div>

          {showGlance && (
            <GlanceRail
              release={releases.find((r) => versionAnchor(r.version) === activeAnchor) ?? visible[0]?.release}
              category={category}
              onCategory={setCategory}
            />
          )}
        </div>
      )}
    </div>
  );
}

export default ReleasesPage;
