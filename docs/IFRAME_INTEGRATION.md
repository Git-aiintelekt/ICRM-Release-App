# Showing Release Manager inside another application (iframe)

How to open Release Manager in an iframe on another website: the Django changes, the other application's changes,
sign-in, and security.

**Status: plan, not built yet.** None of the code below is in the app. The header change in step 1 was tried in a local
test (see [Test results](#test-results)). The single sign-on code in option C is a design and has not been run.

Words used here:

- **Release Manager**: this app (Django and React).
- **Host application**: the other website, whose page holds the iframe.
- **Origin**: `https://` + host name (+ port), for example `https://portal.example.com`, with no path and no final `/`.

## Contents

1. [How it works today](#1-how-it-works-today)
2. [Decide first](#2-decide-first)
3. [Changes in Release Manager](#3-changes-in-release-manager)
4. [Changes in the host application](#4-changes-in-the-host-application)
5. [Sign-in](#5-sign-in)
6. [Security settings](#6-security-settings)
7. [Put it on staging](#7-put-it-on-staging)
8. [Test it](#8-test-it)
9. [Problems and fixes](#9-problems-and-fixes)
10. [Undo it](#10-undo-it)

## 1. How it works today

Browsers refuse to show Release Manager in an iframe, on purpose:

| Setting | Where | What it does |
|---|---|---|
| `X_FRAME_OPTIONS = "DENY"` | `config/settings/prod.py` | Blocks every iframe |
| `"frame-ancestors": [CSP.NONE]` | `config/settings/base.py` | Blocks every iframe, but only when `CSP_ENFORCE=true`. Otherwise it only reports |

This stops **clickjacking**: another site showing the app invisibly and tricking a signed-in user into clicking its
buttons. So allow only the host application, never every website.

## 2. Decide first

| Option | Best for | Extra work |
|---|---|---|
| **A. Public page** | Clients who only read one product's or client's notes | Smallest: no sign-in |
| **B. Normal sign-in in the iframe** | Staff, when a second sign-in is acceptable | Small: no sign-in code |
| **C. Single sign-on (SSO)** | Staff already signed in to the host application | Largest: new endpoints and React code |

All three need sections 3 and 4. Only option C needs new sign-in code.

Collect these before starting:

- [ ] The host application's exact origins (staging and production)
- [ ] Option A, B or C
- [ ] Both applications run on **https**
- [ ] Who looks after the host application's pages and its security headers

## 3. Changes in Release Manager

### Step 1. Allow the host application

`X-Frame-Options` cannot name another website. The `frame-ancestors` rule can, so the page view uses that instead.

In `config/settings/base.py`:

```python
# Websites that may show the app in an iframe, separated by commas. Empty: only the app itself.
EMBED_ALLOWED_ORIGINS = env_list("EMBED_ALLOWED_ORIGINS")
```

In `frontend_app/views.py`, on the view that sends the React page:

```python
from django.conf import settings
from django.utils.csp import CSP
from django.views.decorators.cache import never_cache
from django.views.decorators.clickjacking import xframe_options_exempt
from django.views.decorators.csp import csp_override


@xframe_options_exempt
@csp_override({
    **settings.SECURE_CSP,
    "frame-ancestors": [CSP.SELF, *settings.EMBED_ALLOWED_ORIGINS],
})
@never_cache
def spa(request, path=""):
    ...  # the existing code stays the same
```

- **Keep `X_FRAME_OPTIONS = "DENY"`** in `prod.py`. It still protects the API and Django Admin.
- `**settings.SECURE_CSP` keeps the other rules when `CSP_ENFORCE=true`.
- With the list empty, other websites stay blocked.
- While `CSP_ENFORCE` is off, the browser console may still show a **report-only** message about `frame-ancestors`. It
  blocks nothing.

**For option A, open only the public page.** Use two views, so the signed-in pages stay blocked:

```python
public_spa = xframe_options_exempt(csp_override({
    **settings.SECURE_CSP,
    "frame-ancestors": [CSP.SELF, *settings.EMBED_ALLOWED_ORIGINS],
})(spa))    # spa itself keeps only @never_cache
```

In `config/urls.py`, import `public_spa` and add this line **before** the existing `spa` route:

```python
re_path(r"^(?P<path>public/.*)$", public_spa),
```

### Step 2. Close the `/index.html` gap

WhiteNoise sends `/index.html` straight from the build folder, before the frame protection runs. That address has no
protection **today**, with or without this plan. Close it in nginx:

```nginx
location = /index.html { return 301 /; }
```

### Step 3. Add the setting

In the server's `.env` (exact origins, no final `/`, never `*`):

```
EMBED_ALLOWED_ORIGINS=https://portal.example.com
```

For option A also set `PUBLIC_RELEASE_NOTES=true`.

### Not needed

- **CORS:** React in the iframe calls its own server, so these are not cross-site calls.
- **CSRF or `SameSite` changes:** the API uses a `Bearer` token, not a cookie. Signing in also sets a Django session
  cookie, but only Django Admin uses it. Django Admin should not be opened in the iframe.

When this is built, also add the setting to `.env.example`, `README.md` and `docs/STAGING_DEPLOYMENT.md`, and add unit
tests for the headers.

## 4. Changes in the host application

```html
<iframe
  src="https://release-manager.example.com/"
  title="Release Manager"
  style="width: 100%; height: 100vh; border: 0"
  allow="clipboard-write"
></iframe>
```

- **Option A:** use the link from **Copy public link** as `src`.
- `allow="clipboard-write"` lets the Copy buttons work.
- If the host application sends its own Content-Security-Policy, it must allow the iframe:
  `frame-src https://release-manager.example.com`
- Leave out the `sandbox` attribute unless the host's rules require it. If they do, the app needs at least:
  `allow-scripts allow-same-origin allow-forms allow-popups allow-popups-to-escape-sandbox allow-downloads allow-modals`
- Give the iframe plenty of width. In a narrow one the app switches to its phone layout.

If the host application is also Django, the iframe goes in its template and needs no Django setting there, except
`frame-src` when it uses a CSP.

## 5. Sign-in

React keeps the sign-in token in the browser's `localStorage` and sends it with each call. It lasts 8 hours unless
`TOKEN_TTL_SECONDS` is changed.

| Where the host application is | What users see |
|---|---|
| Same main domain, e.g. `portal.example.com` and `release-manager.example.com` | Normally one sign-in for the iframe and the app's own tab |
| Another domain | Browsers keep the iframe's storage separate, so users sign in again there |

On another domain, links that open a **new tab** (such as **Email / download**) may ask for sign-in again, because the
new tab does not share the iframe's storage. Strict browser privacy settings can also stop the sign-in from being
remembered.

### Option A: public page

No sign-in. Anyone with the link can read that product's or client's **approved** changes, without Jira numbers.
Changes still in **Draft** are not shown, and a version appears once one of its changes is approved.

### Option B: normal sign-in

Users sign in on the page inside the iframe. Nothing else to build.

### Option C: single sign-on

The host's **server** asks for a one-time code, and the iframe swaps that code for a normal sign-in token.

```
Host server     --(shared secret + email)-->  Release Manager   POST /api/embed/code
Host server     <--(one-time code, 60 s)----  Release Manager
Host page       --(postMessage: code)------>  iframe
iframe (React)  --(code)------------------->  Release Manager   POST /api/embed/session
iframe (React)  <--(sign-in token, user)----  Release Manager
```

**Settings**, in `base.py`:

```python
EMBED_SHARED_SECRET = env("EMBED_SHARED_SECRET", "")   # empty: single sign-on is off
```

Create the secret with `python -c "import secrets; print(secrets.token_urlsafe(48))"`. Keep it only in the two servers'
settings.

**Backend**, in `accounts/api.py` (design, not run). Add `import hmac` and `import secrets` if missing, and add both
routes to `config/urls.py`:

```python
EMBED_CODE_SECONDS = 60


@api_view(["POST"])
@throttle_classes([EmbedCodeThrottle])      # new: every call comes from the host's one server address
def embed_code(request):
    """Called by the host application's server, never by a browser."""
    sent = request.headers.get("X-Embed-Secret", "")
    secret = settings.EMBED_SHARED_SECRET
    if not secret or not hmac.compare_digest(sent.encode(), secret.encode()):
        return Response({"detail": "Not allowed."}, status=status.HTTP_403_FORBIDDEN)
    user = _find_user(str(request.data.get("email", "")).strip().lower())
    if user is None or not user.is_active:  # also refuse super admins here
        return Response({"detail": "No access."}, status=status.HTTP_403_FORBIDDEN)
    code = secrets.token_urlsafe(32)
    cache.set(f"embed-code:{code}", user.id, EMBED_CODE_SECONDS)
    return Response({"code": code})


@api_view(["POST"])
@throttle_classes([EmbedSessionThrottle])   # new
def embed_session(request):
    """Called by React in the iframe: swaps the code for a normal sign-in token."""
    key = f"embed-code:{str(request.data.get('code', ''))[:100]}"
    user_id = cache.get(key)
    if user_id is None or not cache.delete(key):  # delete() is True only once: a code works one time
        return Response({"detail": "The code has expired."}, status=status.HTTP_401_UNAUTHORIZED)
    user = AppUser.objects.filter(pk=user_id, is_active=True).first()
    if user is None:
        return Response({"detail": "No access."}, status=status.HTTP_403_FORBIDDEN)
    record(request, audit.LOGIN, user, details="single sign-on")
    return Response({"token": create_token(user.id), "user": user_json(user)})
```

The codes live in the server's memory. That is enough while the app runs as **one process**, as it must today.

**React in Release Manager.** `HOST_ORIGIN` is the allowed origin, given to React by the server (for example in
`/api/auth/options`). `startSession` is the existing function in `AuthContext.jsx`:

```js
useEffect(() => {
  if (window.parent === window || !HOST_ORIGIN) return undefined;
  const onMessage = async (event) => {
    if (event.origin !== HOST_ORIGIN || event.source !== window.parent) return;
    if (event.data?.type !== 'release-manager:code') return;
    const session = await exchangeEmbedCode(event.data.code); // new: POST /api/embed/session
    startSession(session);
  };
  window.addEventListener('message', onMessage);
  window.parent.postMessage({ type: 'release-manager:ready' }, HOST_ORIGIN);
  return () => window.removeEventListener('message', onMessage);
}, [startSession]);
```

**Host page:**

```js
const APP = 'https://release-manager.example.com';
const frame = document.querySelector('#release-manager');

window.addEventListener('message', async (event) => {
  if (event.origin !== APP || event.source !== frame.contentWindow) return;
  if (event.data?.type !== 'release-manager:ready') return;
  // The host's own endpoint: checks its signed-in user, then calls /api/embed/code from the server.
  const { code } = await (await fetch('/release-manager-code', { method: 'POST' })).json();
  frame.contentWindow.postMessage({ type: 'release-manager:code', code }, APP);
});
```

Add this listener **before** the iframe loads, or the "ready" message can be missed.

Rules for option C:

- The host's server takes the email from **its own signed-in user**, never from a value the browser sends.
- Release Manager uses the role saved in **Release Manager**. The host never sends a role.
- Users must already exist in Release Manager with the same email address.
- Get a new code each time the page opens, so a change of user in the host is followed.
- Signing out of the host does not sign out of Release Manager by itself. Decide whether that is needed.

## 6. Security settings

- [ ] `EMBED_ALLOWED_ORIGINS` has exact https origins only: no `*`, no whole-domain wildcards
- [ ] `X_FRAME_OPTIONS = "DENY"` is still in `prod.py`
- [ ] `/index.html` redirects to `/`
- [ ] nginx does not add its own `X-Frame-Options`
- [ ] The token and the shared secret are never in an iframe address, browser code, log or Git
- [ ] `postMessage` always names the exact origin, and the receiver checks `event.origin`
- [ ] One-time codes work once and end after 60 seconds
- [ ] Single sign-on is refused for inactive users and super admins
- [ ] Single sign-on has rate limits and is written to the audit log
- [ ] `APP_SECRET_KEY` is **not** changed or shared with the host application

An allowed host application is trusted: a security problem there can affect Release Manager users too.

## 7. Put it on staging

1. Back up the database and the uploads (`docs/STAGING_DEPLOYMENT.md`).
2. Pull the new code, and add the settings from section 3 to the server's `.env`.
3. Rebuild and start the app, in the folder with `docker-compose.yml`:

   ```bash
   sudo docker compose up -d --build app
   ```

   A plain `docker restart` does not read a changed `.env`.
4. Check that the setting reached the app:

   ```bash
   sudo docker exec release-manager-app-1 printenv EMBED_ALLOWED_ORIGINS
   ```

5. Add the `/index.html` rule to nginx, then test and reload nginx.

## 8. Test it

```bash
curl -s -o /dev/null -D - https://release-manager.example.com/ | grep -iE "x-frame|content-security"
```

Expected: a `content-security-policy` line with `frame-ancestors 'self' https://portal.example.com`, and **no**
`x-frame-options`. For option A, check the public page's address; `/` must still say `x-frame-options: DENY`.

- [ ] The iframe opens in the host application
- [ ] The iframe is blocked on a website that is not in the list
- [ ] `/index.html` redirects to `/`
- [ ] Sign-in works, and is kept after a page refresh
- [ ] Copy buttons, Word download, and links that open a new tab work
- [ ] It works in Chrome, Edge, Firefox and Safari
- [ ] Option C: a code is refused the second time, and after 60 seconds

### Test results

Local test on 23 December 2026 with the `prod` settings, before and after the step 1 view change. The headers were
checked; it was not opened in a real host application.

| Address | Today | With step 1 |
|---|---|---|
| `/` and `/public/release-notes` | `X-Frame-Options: DENY` | `frame-ancestors 'self'` + the allowed origin, no `X-Frame-Options` |
| `/api/auth/me` | `X-Frame-Options: DENY` | `X-Frame-Options: DENY` |
| `/index.html` | **No protection** | **No protection**: needs step 2 |

## 9. Problems and fixes

| Problem | Likely cause | Fix |
|---|---|---|
| "Refused to connect" or an empty frame | Origin not in the list, or `X-Frame-Options` still sent | Read the browser console (F12), then check the headers as in section 8 |
| The console names `frame-src` | The host application's own CSP blocks it | Add Release Manager's origin to the host's `frame-src` |
| The frame is blocked although the origin is listed | A final `/`, `http` instead of `https`, or a missing port | Use the exact origin |
| Setting changed, nothing happens | The container still has the old `.env` | `sudo docker compose up -d app` |
| Users sign in again in the iframe | The host is on another domain | Use the same main domain, or option C |
| A new tab asks for sign-in | The iframe's storage is separate from the tab's | Sign in once in that tab, or use the same main domain |
| Copy does nothing | `allow="clipboard-write"` is missing | Add it to the iframe |
| The public page says the notes aren't available | `PUBLIC_RELEASE_NOTES` is off, or the link was replaced | Set it to `true`, and copy the current link |

## 10. Undo it

Empty `EMBED_ALLOWED_ORIGINS` in `.env` and run `sudo docker compose up -d app`. Other websites are blocked again. For
option C also empty `EMBED_SHARED_SECRET`; people already signed in stay signed in until their token ends.
