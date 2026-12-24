import { useEffect, useState } from 'react';
import { HiddenChange } from '../components/SensitiveReview';
import { Spinner } from '../components/Spinner';
import { useProduct } from '../context/ProductContext';
import { announceReleaseChange } from '../lib/releaseChanges';
import { Link } from '../lib/router';
import { getReleasesToCheck } from '../services/releaseService';

// Admins, opened from the "Sensitive info" popup in its own tab: the changes hidden for sensitive information, one at a
// time. ?item=<id> starts at that change. Once one is edited clean, shown or removed, the next takes its place.
export default function SensitivePage({ search }) {
  const { product } = useProduct();
  const [releases, setReleases] = useState(null);
  const [error, setError] = useState(null);
  const [index, setIndex] = useState(0);

  useEffect(() => {
    let live = true;
    getReleasesToCheck()
      .then((loaded) => {
        if (live) {
          const first = Number(new URLSearchParams(search).get('item'));
          setIndex(Math.max(0, hiddenIn(loaded).findIndex(({ item }) => item.id === first)));
          setReleases(loaded);
        }
      })
      .catch((err) => live && setError(err.message));
    return () => {
      live = false;
    };
  }, [search]);

  const hidden = hiddenIn(releases ?? []);
  const at = Math.min(index, hidden.length - 1);
  const current = hidden[at];
  const go = (to) => {
    setIndex(to);
    window.scrollTo(0, 0);
  };
  const saved = (updated) => {
    setIndex(at);
    setReleases((all) => all.map((r) => (r.id === updated.id ? updated : r)));
    announceReleaseChange();
  };

  return (
    <div className="page sensitive-page">
      <div className="sensitive-page-head">
        <Link to="/" className="button button-secondary">
          ← Back to Release Notes
        </Link>
        <h1>
          <span className="page-intro-name">
            Sensitive information to check
            {product && <span className="sensitive-product"> {product.label}</span>}
          </span>
        </h1>
        {current && (
          <div className="sensitive-nav">
            <button type="button" className="button button-secondary" onClick={() => go(at - 1)} disabled={at === 0}>
              ← Previous
            </button>
            <span aria-live="polite">
              <strong>{at + 1}</strong> of {hidden.length}
            </span>
            <button type="button" className="button button-secondary" onClick={() => go(at + 1)} disabled={at === hidden.length - 1}>
              Next →
            </button>
          </div>
        )}
      </div>
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
      {!releases && !error && <Spinner label="Loading changes to check" />}
      {current && (
        <section className="sensitive-card">
          <HiddenChange key={current.item.id} release={current.release} item={current.item} onSaved={saved} />
        </section>
      )}
      {releases && !current && (
        <section className="sensitive-card">
          <p>Nothing left to check: every change is shown on Release Notes.</p>
          <Link to="/" className="button button-primary">
            Go to Release Notes
          </Link>
        </section>
      )}
    </div>
  );
}

function hiddenIn(releases) {
  return releases.flatMap((release) =>
    release.items.filter((item) => item.sensitive?.length > 0).map((item) => ({ release, item }))
  );
}
