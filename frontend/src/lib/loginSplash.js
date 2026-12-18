// The full-screen "Signing you in…" animation: a release note being written. It lives on <body>, outside React,
// so it stays on screen while the sign-in page is replaced by the app, then fades out.

const MIN_SHOWN_MS = 1200; // long enough to be seen, even when the server answers at once
const FADE_MS = 400;

let splash = null;
let shownAt = 0;
let hideTimer = null;

export function showLoginSplash(text = 'Signing you in…') {
  clearTimeout(hideTimer);
  if (!splash) {
    splash = document.createElement('div');
    splash.className = 'login-splash';
    splash.setAttribute('role', 'status');
    splash.setAttribute('aria-live', 'polite');
    // Coloured blobs behind; a release-note card that writes its lines, gets a tick and a burst of confetti;
    // the four kinds of change float around it; a bar sweeps underneath.
    const confetti = Array.from({ length: 12 }, (_, i) => `<i style="--i:${i}"></i>`).join('');
    splash.innerHTML =
      '<span class="login-splash-blob login-splash-blob-1"></span>' +
      '<span class="login-splash-blob login-splash-blob-2"></span>' +
      '<span class="login-splash-blob login-splash-blob-3"></span>' +
      '<div class="login-splash-scene" aria-hidden="true">' +
      '<span class="login-splash-pill pill-new">New</span>' +
      '<span class="login-splash-pill pill-improved">Improved</span>' +
      '<span class="login-splash-pill pill-fixed">Fixed</span>' +
      '<span class="login-splash-pill pill-security">Security</span>' +
      '<div class="login-splash-card">' +
      '<span class="login-splash-tag">v</span>' +
      '<span class="login-splash-line"></span><span class="login-splash-line"></span>' +
      '<span class="login-splash-line"></span><span class="login-splash-tick">\u2713</span>' +
      `<span class="login-splash-confetti">${confetti}</span>` +
      '</div></div><div class="login-splash-bar" aria-hidden="true"><span></span></div>' +
      '<p class="login-splash-text"></p>';
    document.body.appendChild(splash);
  }
  splash.querySelector('.login-splash-text').textContent = text;
  splash.classList.remove('leaving');
  shownAt = Date.now();
}

// Fades the animation out once it has been shown for MIN_SHOWN_MS (or at once, e.g. after a failed sign-in).
export function hideLoginSplash({ immediately = false } = {}) {
  if (!splash) return;
  const wait = immediately ? 0 : Math.max(0, MIN_SHOWN_MS - (Date.now() - shownAt));
  clearTimeout(hideTimer);
  hideTimer = setTimeout(() => {
    splash.classList.add('leaving');
    hideTimer = setTimeout(() => {
      splash?.remove();
      splash = null;
    }, FADE_MS);
  }, wait);
}
