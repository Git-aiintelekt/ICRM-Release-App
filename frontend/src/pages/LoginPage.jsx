import { useEffect, useState } from 'react';
import { useAuth } from '../context/AuthContext';
import { getAuthOptions, requestSignupCode, verifySignupCode } from '../services/authService';
import { Link, navigate } from '../lib/router';
import { startPage } from '../lib/navigation';
import { hideLoginSplash, showLoginSplash } from '../lib/loginSplash';
import PasswordInput from '../components/PasswordInput';

function safeNext(search) {
  const next = new URLSearchParams(search).get('next');
  // Only allow same-site paths, never "//evil.example" or absolute URLs.
  return next && next.startsWith('/') && !next.startsWith('//') && next !== '/login' && next !== '/' ? next : null;
}

const LEDE = {
  email: "Enter your email. We'll send you a code to confirm it's yours.",
  code: null, // the server's message, with the address
  password: 'Your email is confirmed. Choose a password to finish.',
};
const BUTTON = { email: 'Send code', code: 'Confirm email', password: 'Create account' };

function LoginPage({ search }) {
  const { login, register } = useAuth();
  const [mode, setMode] = useState('signin');
  // Creating an account: 'email' → 'code' (from the email) → 'password'.
  const [step, setStep] = useState('email');
  const [code, setCode] = useState('');
  const [sent, setSent] = useState(null);
  const [signupToken, setSignupToken] = useState(null);
  const [wait, setWait] = useState(0); // seconds until another code can be sent
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [displayName, setDisplayName] = useState('');
  const [error, setError] = useState(null);
  const [submitting, setSubmitting] = useState(false);
  // Until the server answers, sign-up stays hidden rather than offered and then refused.
  const [options, setOptions] = useState({ registrationOpen: false, registrationDomains: [] });

  useEffect(() => {
    getAuthOptions()
      .then(setOptions)
      .catch(() => null);
  }, []);

  useEffect(() => {
    if (wait <= 0) return undefined;
    const timer = setTimeout(() => setWait(wait - 1), 1000);
    return () => clearTimeout(timer);
  }, [wait]);

  const isSignIn = mode === 'signin' || !options.registrationOpen;
  const domainsText = options.registrationDomains.map((domain) => `@${domain}`).join(', ');

  const restart = (nextMode) => {
    setMode(nextMode);
    setStep('email');
    setCode('');
    setPassword('');
    setSignupToken(null);
    setError(null);
  };

  const sendCode = async () => {
    const reply = await requestSignupCode(email.trim());
    setSent(reply.message);
    setWait(reply.resendSeconds);
    setCode('');
    setStep('code');
  };

  // One request of the sign-up steps: shows its error and frees the button again.
  const run = async (task) => {
    setError(null);
    setSubmitting(true);
    try {
      await task();
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  };

  const handleSubmit = async (event) => {
    event.preventDefault();
    if (!isSignIn && step === 'email') {
      run(sendCode);
      return;
    }
    if (!isSignIn && step === 'code') {
      run(async () => {
        setSignupToken((await verifySignupCode(email.trim(), code)).signupToken);
        setStep('password');
      });
      return;
    }
    setError(null);
    setSubmitting(true);
    showLoginSplash(isSignIn ? 'Signing you in…' : 'Creating your account…');
    try {
      const user = isSignIn
        ? await login(email, password)
        : await register(signupToken, password, displayName);
      // The release manager (admin) starts on the Dashboard (unless it's turned off); everyone else on the release notes.
      navigate(safeNext(search) ?? startPage(user), { replace: true });
      hideLoginSplash();
    } catch (err) {
      hideLoginSplash({ immediately: true });
      setError(err.message);
      setSubmitting(false);
    }
  };

  return (
    <div className="page auth-page auth-page-split">
      <aside className="auth-showcase" aria-hidden="true">
        <svg className="auth-showcase-art" viewBox="0 0 320 200" fill="none">
          {/* A release timeline: shipped versions, the current one, the next one planned. */}
          <path d="M20 150 C 90 150, 110 60, 180 60 S 270 40, 300 30" stroke="currentColor" strokeOpacity="0.35"
            strokeWidth="2" strokeDasharray="6 6" />
          <circle cx="40" cy="150" r="9" fill="currentColor" fillOpacity="0.55" />
          <circle cx="110" cy="118" r="9" fill="currentColor" fillOpacity="0.7" />
          <circle cx="180" cy="60" r="14" fill="currentColor" />
          <path d="M173 60 l5 5 l10 -11" stroke="#23308f" strokeWidth="3" strokeLinecap="round"
            strokeLinejoin="round" />
          <circle cx="300" cy="30" r="9" stroke="currentColor" strokeWidth="2" strokeDasharray="3 3" />
          <rect x="196" y="92" width="104" height="58" rx="10" fill="currentColor" fillOpacity="0.14" />
          <rect x="210" y="106" width="60" height="6" rx="3" fill="currentColor" fillOpacity="0.8" />
          <rect x="210" y="120" width="76" height="5" rx="2.5" fill="currentColor" fillOpacity="0.45" />
          <rect x="210" y="132" width="48" height="5" rx="2.5" fill="currentColor" fillOpacity="0.45" />
        </svg>
        <p className="auth-showcase-kicker">Release Manager</p>
        <blockquote className="auth-showcase-quote">
          “Ship it, note it, share it. Every release tells a story — make sure your clients can read it.”
        </blockquote>
        <ul className="auth-showcase-points">
          <li>Release notes for every product and client you add</li>
          <li>Built from Jira issues and Bitbucket or GitHub release branches</li>
          <li>One public link per product for your clients</li>
        </ul>
      </aside>
      <div className="auth-card">
        <h1>{isSignIn ? 'Sign in' : 'Create an account'}</h1>
        <p className="auth-lede">
          {isSignIn
            ? 'Sign in to see the Jira issues and admin tools your account has access to.'
            : (LEDE[step] ?? sent)}
        </p>

        <form className="auth-form" onSubmit={handleSubmit} noValidate>
          {!isSignIn && step === 'password' && (
            <label className="field">
              <span>Display name</span>
              <input
                className="input"
                value={displayName}
                onChange={(event) => setDisplayName(event.target.value)}
                autoComplete="name"
                maxLength={150}
              />
            </label>
          )}
          <label className="field">
            <span>Email</span>
            <input
              className="input"
              type="email"
              inputMode="email"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              autoComplete={isSignIn ? 'username' : 'email'}
              placeholder="you@company.com"
              readOnly={!isSignIn && step !== 'email'}
              required
              autoFocus
            />
            {!isSignIn && step === 'email' && domainsText && <small className="field-hint">Use your {domainsText} address.</small>}
          </label>
          {!isSignIn && step === 'code' && (
            <>
              <label className="field">
                <span>Code from the email</span>
                <input
                  className="input auth-code"
                  inputMode="numeric"
                  value={code}
                  onChange={(event) => setCode(event.target.value.replace(/\D/g, '').slice(0, 6))}
                  autoComplete="one-time-code"
                  placeholder="000000"
                  required
                  autoFocus
                />
                <small className="field-hint">Not there? Check the spam folder.</small>
              </label>
              <div className="auth-code-actions">
                <button type="button" className="link-button" disabled={submitting || wait > 0} onClick={() => run(sendCode)}>
                  {wait > 0 ? `Send again in ${wait}s` : 'Send again'}
                </button>
                <button type="button" className="link-button" disabled={submitting} onClick={() => restart('register')}>
                  Change email
                </button>
              </div>
            </>
          )}
          {(isSignIn || step === 'password') && (
            <label className="field">
              <span>Password</span>
              <PasswordInput
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                autoComplete={isSignIn ? 'current-password' : 'new-password'}
                required
                minLength={isSignIn ? undefined : 8}
              />
              {!isSignIn && (
                <small className="field-hint">
                  At least 8 characters.{' '}
                  <button type="button" className="link-button" disabled={submitting} onClick={() => restart('register')}>
                    Start again
                  </button>
                </small>
              )}
            </label>
          )}
          {isSignIn && (
            <Link to="/forgot-password" className="auth-forgot">
              Forgot password?
            </Link>
          )}

          {error && (
            <p className="form-error" role="alert">
              {error}
            </p>
          )}

          <button type="submit" className="button button-primary button-block"
            disabled={submitting || (!isSignIn && ((step === 'email' && !email.trim()) || (step === 'code' && code.length < 6)))}>
            {submitting ? 'Please wait…' : isSignIn ? 'Sign in' : BUTTON[step]}
          </button>
        </form>

        {options.registrationOpen ? (
          <p className="auth-switch">
            {isSignIn ? "Don't have an account?" : 'Already have an account?'}{' '}
            <button
              type="button"
              className="link-button"
              disabled={submitting}
              onClick={() => restart(isSignIn ? 'register' : 'signin')}
            >
              {isSignIn ? 'Create one' : 'Sign in'}
            </button>
          </p>
        ) : (
          <p className="auth-switch">Need an account? Ask an administrator.</p>
        )}
      </div>
    </div>
  );
}

export default LoginPage;
