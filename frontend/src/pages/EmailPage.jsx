import { useEffect, useState } from 'react';
import { ReleaseEmailForm } from '../components/ReleaseEditors';
import { Spinner } from '../components/Spinner';
import { useProduct } from '../context/ProductContext';
import { Link } from '../lib/router';
import { getReleases } from '../services/releaseService';

// Admins, opened by "Email / download" on a version, in its own tab: /email?release=<id>&product=<id>.
export default function EmailPage({ search }) {
  const { product } = useProduct();
  const [releases, setReleases] = useState(null);
  const [error, setError] = useState(null);
  const release = releases?.find((r) => r.id === Number(new URLSearchParams(search).get('release')));

  useEffect(() => {
    let live = true;
    getReleases()
      .then((loaded) => live && setReleases(loaded))
      .catch((err) => live && setError(err.message));
    return () => {
      live = false;
    };
  }, []);

  return (
    <div className="page email-page">
      <div className="sensitive-page-head">
        <Link to="/" className="button button-secondary">
          ← Back to Release Notes
        </Link>
        <h1>
          <span className="page-intro-name">
            Email / download
            {release && (
              <span className="sensitive-product">
                {' '}
                {product?.label} {release.version}
              </span>
            )}
          </span>
        </h1>
      </div>
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
      {!releases && !error && <Spinner label="Loading the release" />}
      {releases && !release && (
        <section className="sensitive-card">
          <p>This version isn&apos;t in the release notes of {product?.label ?? 'this product'}. Open it again from Release Notes.</p>
        </section>
      )}
      {release && <ReleaseEmailForm release={release} />}
    </div>
  );
}
