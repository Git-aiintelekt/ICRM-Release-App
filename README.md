# Release Manager

Release Manager is the app for writing, publishing and sharing release notes for **C360, IUC, Sales Audit** and their
clients. Release notes come from a Word document, a CSV file, or straight from Bitbucket release branches and their
Jira issues. The app also shows live Jira ticket counts, Bitbucket repositories, branches, commits and pull requests
for the product you pick, and gives each product and client its own public release notes link.

| | |
|---|---|
| Backend | Django 6.1, Django REST Framework (Python 3.14) |
| Frontend | React 19, built with Vite, served by Django |
| Database | MySQL 5.5 through a small compatibility backend (`config/db_backends/mysql55`) |
| Integrations | Jira Cloud (REST v3), Bitbucket Cloud (API 2.0) and GitHub (REST + GraphQL), read through the server |

## Contents

1. [Key ideas](#key-ideas)
2. [Local development](#local-development)
3. [Using the app, page by page](#using-the-app-page-by-page)
4. [Products and clients](#products-and-clients)
5. [Public release notes](#public-release-notes)
6. [Release notes from Word, CSV or Bitbucket](#release-notes-from-word-csv-or-bitbucket)
7. [Screenshots and videos](#screenshots-and-videos)
8. [Jira and Bitbucket (live data)](#jira-and-bitbucket-live-data)
9. [Users, roles and sign-in security](#users-roles-and-sign-in-security)
10. [Email](#email)
    - [The robot assistant](#the-robot-assistant)
    - [AI: Claude answers and writing help](#ai-claude-answers-and-writing-help)
11. [Database](#database)
12. [API](#api)
13. [Project structure](#project-structure)
14. [Settings (.env)](#settings-env)
15. [Environments and deployment](#environments-and-deployment)
16. [Testing](#testing)
17. [Troubleshooting](#troubleshooting)
18. [History](#history)

---

## Key ideas

| Term | Meaning |
|---|---|
| **Product** | C360, IUC, Sales Audit, or any product an admin adds. Picked in the header; every page then shows that product only. |
| **Client** | A client of a product (e.g. IUC → Client A). It has its **own repositories, branches and version numbers**. A product's own entry, shown as **Shared (all clients)**, is for things all its clients share; C360 uses only that. |
| **Version** | One release of a product or client, e.g. 10.9.0: released or **Coming soon**, with a date, summary, highlights, known issues, upgrade notes and a screenshot gallery. A version number is unique per product or client, so Client A and Client B can each have 3.2.0. |
| **Change** | One item in a version: a category (New feature, Improvement, Bug fix, Security), a title, a description, an optional Jira ID and screenshots or videos. |
| **Latest** | The released version with the highest number, per product or client (10.10.0 > 10.9.0), set automatically after every publish, edit and delete (`releases/services/latest.py`). |
| **Release branch** | A Bitbucket or GitHub branch named `release/<project>_release_<version>_<date>` (any project name: letters, digits, `-`), e.g. `release/icrm_release_10_9_0_18122025` is 10.9.0, started 18 Dec 2025. Used to draft release notes and count a release's Jira tickets. |
| **Roles** | `FULLADMIN` (super admin): everything. `RELEASE_ADMIN` (admin): the release notes, and the menus and Settings tabs a super admin chose for them; no approving. `JIRA_VIEWER`: release notes plus the Jira and Bitbucket pages. Everyone else who signs in: release notes only. |

---

## Local development

Needs Python 3.14, Node.js 24 and a running MySQL server (here `C:\Program Files\MySQL\MySQL Server 5.5`, running as a
Windows service). The database itself doesn't need to exist.

### First-time setup (after cloning)

In PowerShell. Steps 1 to 3 are needed once per checkout: git has no Python packages, no built web pages and no
`.env`.

```powershell
git clone https://github.com/Git-aiintelekt/ICRM-Release-App.git
cd ICRM-Release-App
```

1. **Python environment and packages**
   ```powershell
   py -3.14 -m venv .venv
   .venv\Scripts\pip install -r requirements.txt
   ```
2. **Settings (`.env`)**: not in git. Create it from the template (or copy one from a teammate) and fill it in.
   ```powershell
   copy .env.example .env
   notepad .env
   ```
   - `DB_PASSWORD`: the MySQL password of `DB_USER` (default `root`).
   - `DB_NAME`: the database to use. A name that doesn't exist yet (e.g. `release_notes`) gives a new, empty one,
     created on first start; `react_database` uses the existing data.
   - `DJANGO_SECRET_KEY` and `APP_SECRET_KEY`: two long random texts
     (`.venv\Scripts\python -c "import secrets; print(secrets.token_urlsafe(50))"`). Keep `APP_SECRET_KEY` once it's
     set: the Jira and Bitbucket tokens saved in the app are encrypted with it.
   - `JIRA_*` / `BITBUCKET_*`: optional; they can be entered in the app instead (step 5).

   Screenshots are saved under `UPLOAD_DIR` (default `media\` in this folder, created when needed). Every setting is
   listed in [Settings (.env)](#settings-env).
3. **Build the React frontend (required).** Django serves the UI from `frontend\dist`, which isn't in git. Without it,
   http://localhost:8000 shows "The React app isn't built yet".
   ```powershell
   cd frontend
   npm ci
   npm run build
   cd ..
   ```
4. **Start it.** MySQL must be running; nothing else needs preparing.
   ```powershell
   .venv\Scripts\python manage.py runserver 8000
   ```
   On start, Django runs `manage.py setup`, which:
   - creates the database named in `DB_NAME` if it doesn't exist,
   - creates or updates every table (`migrate`; on an existing database it adds only what is missing),
   - creates the products **iCRM, IUC and Sales Audit** (migration `releases/0002`),
   - creates two default logins when there are no users yet: the super admin **`superadmin@aiintelekt.com` / `superadmin`**
     (email: `DEFAULT_SUPERADMIN_EMAIL`) and the admin **`admin@aiintelekt.com` / `admin`** (`DEFAULT_ADMIN_EMAIL`). A
     database that has users already gets them from `manage.py default_logins`. It also renames an older database's `releasemanager` account to it (keeping its password),
   - marks the Latest version of every product.

   On a server started with waitress instead of `runserver`, run `.venv\Scripts\python manage.py setup` once after
   each deployment.
5. **Sign in and connect Jira and Bitbucket.** Open http://localhost:8000 and sign in as
   `superadmin@aiintelekt.com` / `superadmin`. The app asks for a new password (at least 8 characters) before anything else works. Unless `.env`
   already has them, open **Settings / Integrations → Integrations → Jira and Bitbucket connection**, enter the Jira
   site URL, email and API token and the Bitbucket workspace, email and API token, save, and click **Refresh and test
   connections**.
6. **Set up products and clients** (optional): **Settings → Products**, or the **+** buttons in the header. See
   [Products and clients](#products-and-clients).
7. **First release notes.** A new database has none. Pick the product (and client) in the header, open
   **Import / Export**, use **Draft from a release branch**, review and
   **Publish**. Versions can be published in any order; Latest is always the highest released number.

### Every time

```powershell
.venv\Scripts\python manage.py runserver 8000
```

Open http://localhost:8000. Stop with `Ctrl+C`. If port 8000 is in use, run `runserver 8001`.

### After `git pull`

| What changed | Run |
|---|---|
| Files in `frontend\` | `cd frontend; npm run build; cd ..` (`npm ci` first if `package.json` changed), then hard-refresh the browser (Ctrl+Shift+R) |
| `requirements.txt` | `.venv\Scripts\pip install -r requirements.txt` |
| New files in `*/migrations/` | Nothing with `runserver` (it runs `setup`); on a waitress server `manage.py setup`. Take a backup first (see [Database](#database)) |
| Only other Python files | Nothing; `runserver` reloads by itself, waitress needs a restart |

### Working on the React UI

Keep Django running, then in a second terminal run `cd frontend; npm run dev` and open http://localhost:5173. Vite
reloads on every save and passes `/api`, `/admin` and `/static` through to Django on port 8000. Lint with
`npx oxlint src` (in `frontend\`).

### Django Admin (off by default)

`/admin/` returns 404 and the React app hides its links. The React app's own `/api/admin/...` endpoints are not
affected. To switch it on, do both:

1. Server: set `ENABLE_DJANGO_ADMIN=true` in `.env` and restart Django.
2. React app: set `SHOW_ADMIN_LINKS = true` in `frontend/src/lib/navigation.js`, then `cd frontend; npm run build`.

Every `FULLADMIN` member then signs in to Django Admin with the same email and password; signing in to the React app
also signs you in to Admin. Admin has release versions (with their product), changes, screenshots, uploads, products
(with their repositories), users and the audit log.

```powershell
.venv\Scripts\python manage.py createsuperuser        # new admin: enter their email as the username
.venv\Scripts\python manage.py changepassword <username>
```

---

## Using the app, page by page

### Menu

- **Product and Client pickers** (signed in): choose the product, then, when it has clients, the client (or
  **Shared (all clients)**). Every page reloads for that choice, and the browser remembers it. Admins get a **+**
  beside each picker to add a product, or a client of the selected product (**+ Client** while it has none).
- **Each page starts with its name on a thin line**: a click opens its description, tiles and filters.
- **Light theme** for everyone (`data-theme="light"` in `frontend/index.html`); there is no theme menu.
- **Footer** of every signed-in page: the name Release Manager.
- **Menu on the left** (`SideMenu.jsx`, windows of 1000px and wider), always in view, so the page starts at the very top:
  the logo (opens Release Notes), your account button (name and role) with **Sign out** (this device; the API's `auth/logout-all` still
  ends every device's sign-in), the pickers, the pages you may open minus any an admin turned off in **Settings → Menu**,
  on Release Notes the **Sensitive info**, **Create release notes** and **Copy public link** buttons, a **search box** on the other pages
  (press Enter: Release Notes opens filtered by it, `/?q=…`; Release Notes has its own at the top right) and **✦ Ask** (opens the robot assistant, which stands at
  the bottom of the menu). The arrow at its top collapses it to icons; the browser remembers that. Collapsed, it still
  shows the product's or client's name and, for super admins, **+** (both open the menu), the number of sensitive changes
  and the public link button.
- **Narrower windows** have a bar at the top instead (`TopMenu.jsx`: the current page's name, and a button that opens the
  list) with the pickers under it (`SiteHeader.jsx`).

| Page | Who sees it |
|---|---|
| Dashboard | admins, Jira viewers (admins land here after signing in) |
| Release Notes | everyone signed in |
| Jira Tickets, Repositories, Commits & Pull Requests | admins, Jira viewers |
| Audit Logs, Import / Export, Settings / Integrations | admins |

### Dashboard

- **Jira tickets**: pick a published release; cards show total, open and resolved / closed tickets, and the same
  for bugs. These are the Jira issues mentioned in the release branch's commits **now** (the commits not on the
  previous version's branch, as Draft from Bitbucket reads them), with their live status, so issues committed after
  the release was published count too; the published release notes don't change. An issue moved to another Jira
  project is found under its old key and counted once. If Bitbucket can't be read, the counts fall back to the Jira IDs
  saved when the release was published, and the page says so. All 0 until a release branch is published.
  For a **client with Jira rules** (e.g. Citi with project CT) only its own issues from the shared branch are counted,
  as its release notes were drafted, and the page says so. The last two lines sum up the picked release: its finished
  tickets and fixed bugs, in percent (rounded down).
- **Speed:** reading the branches takes several seconds, so the server keeps the last counts and returns them at once;
  once older than `INTEGRATION_CACHE_SECONDS` it reads new ones in the
  background for the next visit. Only the first visit after the server starts (or after a cache clear) waits.
- **Clear cache & refresh** (Dashboard and Jira Tickets, for everyone who sees them): the server forgets every saved
  Jira, Bitbucket and GitHub answer and reads them again now, so a ticket closed, reopened or moved in Jira a moment
  ago shows at once. Otherwise answers are reused for `INTEGRATION_CACHE_SECONDS` (5 minutes). Audited as "cache
  cleared"; at most `THROTTLE_CACHE_CLEAR` (6 a minute) per user. `POST /api/integrations/cache/clear`.
- **What the counts are:** only tickets named in commits on the release branch. A ticket open in Jira that no commit
  on that branch names (e.g. work for a later version) isn't counted, so Jira's own totals are higher; the page says
  so and links to **Jira Tickets → All Jira tickets**, open ones.
- **Under the counts**, for the chosen release: its **open tickets** (the first 5 by key: key linked to Jira, summary,
  status; **View all N open tickets →** opens Jira Tickets filtered to that release and open tickets), and its tickets **by status**, **by issue type** and **by Jira project**, as bars.
- **Published release branches**: with more than one published, a table compares them.
- Whether Jira, Bitbucket and GitHub answer is on **Settings → Integrations**.

### Release Notes

- **The page's name on a thin line** (`PageIntro.jsx`), on every page: a click opens the section about the page (its
  description and summary tiles; on Release Notes also the side panel buttons and the category chips), and a
  second click closes it. Closed at first; the browser remembers it per page. A filter that is still on while it is
  closed is said beside the name, with **Show all**.
- **Versions** and **At a glance** buttons open and close the two side panels. Both start closed, so the notes use the
  full width; the browser remembers each. The public page starts with the top section and both panels open.
- **Admins**: **Create release notes** (opens Import / Export) and, while the public page is on, **Copy public link**
  (the selected product's or client's own link).
- **Versions list** (left panel, with the changes by Jira project), **search** (top right, beside the page's name; changes, or Jira ID for signed-in users), **category chips** with counts
  (All, New features, Improvements, Bug fixes, Security).
- **At a glance** (right panel, 1101px and wider): the version being read, its changes by kind (click one to
  filter) and **Back to top**.
- **Each version**: Latest / Coming soon badge, date, summary, highlights, changes grouped by category (Jira numbers
  link to Jira for admins), known issues, upgrade notes and the screenshot gallery. Within a category the **last
  added change is on top**; changes added together (one upload, draft or CSV import) keep their own order. The public
  page, email and exports use the same order.
- **Releases follow their release branch:** when a product's release notes are viewed (signed in or public), a
  background sync adds to each published release every Jira issue committed to its `release/` branch since, whatever
  its Jira status, with its Jira summary, description and category. At most once per `INTEGRATION_CACHE_SECONDS` per
  product; the page shows the new issues on the next view, on top. Skipped: keys Jira doesn't know (a typo in a
  commit), issues already there under a new key (moved project), and issues an admin **deleted** from the release or
  changed the Jira ID of: those are remembered (`integration_scope` rows of kind `REMOVED_ISSUE`) and never added
  back. In a GitHub repository, commits
  **without** a Jira key are added too, by the same rules as in a draft (not for a client with Jira rules); one that an
  admin deleted, renamed or left out of the draft isn't added again. Everything added is a draft. Each sync is in the
  audit log as "Branch sync". `RELEASE_BRANCH_SYNC=false` turns it off. Code:
  `integrations/release_sync.py`.
- **Refresh** (admins, in the menu on Release Notes): reads the release branches and Jira again now, adds what is new and
  says how many changes each version got. `POST /api/integrations/release-notes/refresh`, limited like Clear cache &
  refresh (`THROTTLE_CACHE_CLEAR`); works with `RELEASE_BRANCH_SYNC=false` too.
- **Draft and approve** (only super admins approve or move back to draft; admins add, edit and delete changes): every change starts as a **draft**: drafted from a branch, added by hand or by CSV, or
  added by the branch sync. **Approve** next to a change, or **Approve all** for the version, puts it on the public page, in the
  Word document and the email; **Move to draft** takes it out. With nothing approved, download and email are refused. Drafts
  still show on this page to signed-in users; only admins see the Draft / Approved label. Editing keeps the approval.
  Column `release_item.approved`, added by `releases/0006`; approvals are audited as `RELEASE_EDIT`.
- **Sensitive information** (`releases/services/sensitive.py`): a change whose title or description looks like it holds a
  password or key, a server's IP address, an email address, phone, card or social security number, or a customer's name or
  address is **hidden from everyone**: this page, the public page, the CSV export, the Word document, the email and the
  assistants. Admins see a red **Sensitive info** button with the number of hidden changes; its popup marks the text found,
  to **edit** it or to **show** the change as safe; **Open in new page** (`/sensitive`) goes through them one by one and has **Back to Release Notes**. Editing a text marked safe has it checked again
  (`release_item.sensitive_cleared`, added by `releases/0007`). It works by patterns, so it can miss things: read a change
  before approving it. The version's summary, highlights, known issues and upgrade notes, and screenshots, are not checked.
- **Code in descriptions** (`releases/services/code_blocks.py`): SQL, XML, JSON, Java, shell commands and stack traces are
  recognised and shown in a box with a **Copy** button, here, and in a box in the Word document. Jira's `{code}` / `{noformat}` and ``` marks work too.
- **Admins, per version**:
  - **Edit release**: change the date, status (released / coming soon, with an expected date), summary,
    highlights, known issues and upgrade notes; **Add change**; **Add changes from CSV**; **Edit** / **Delete** next
    to any change; add, caption or remove screenshots and videos (per change, or **Upload to gallery**); **Delete
    version**.
  - **Archive** (admins with the **Integrations** tab): takes an old version off every screen: Release Notes, the public
    page, Dashboard, Jira Tickets, exports and the assistants. Its notes, screenshots and approvals are kept, and links in emails already sent still work.
    **Settings → Archive versions** lists the selected product's or client's versions, with **Archive** and **Restore**.
    An archived version is never Latest (the next highest is), doesn't get new commits until it is restored, and can't be
    published over. Audited as `RELEASE_EDIT`; stored as `integration_scope` rows of kind `ARCHIVED_VERSION`.
  - **Email / download** (opens in a new tab, `/email?release=<id>&product=<id>`): download the version's **approved** changes as a Word document (`.docx`; each video is a **▶ Watch the video** link, like those in [emails](#email), that opens without signing in for `EMAIL_LINK_DAYS` days; no other links: Jira numbers
    are plain text and web addresses are taken out), or email it as an attachment (To, Cc, a
    message), sent as described in [Email](#email). Each product or client keeps its own **saved To / Cc
    addresses**: the **+** beside To or Cc opens them in a popup (add several at once, or remove them), and the To
    and Cc fields offer them in a dropdown (type to filter, "All saved", or type any other address and press Enter;
    typed addresses aren't saved). **Saved messages** are shared by every product: the **+** beside Message opens them in a
    popup, a grid of 10 per page (search, sort by Name or Message, « ‹ › » pages; click a row or **Use** to fill the
    message, **+ New message**, **Save the typed one**, **Edit**, **Delete**). With AI on, **✦ Write with AI** drafts
    the message. The email is only the typed message, and under it the links described below. Nothing is attached by
    itself: **📄 Attach release notes** adds the document (`notes: true` in the API), and the preview then shows its text. **Preview email** shows the email as the server will send it and the document's text
    (`POST /api/admin/releases/{id}/email/preview`, sends nothing); **Send** is in that preview. **📎 Attach files** adds up to 10 files: documents
    (pdf, Word, Excel, CSV, PowerPoint, txt, zip; 10 MB together; sent, not stored), pictures (10 MB each) and videos (25 MB each).
    Their names are in the audit log, and their content is checked ([File checks](#file-checks)).
    **Large pictures and videos are sent as links**, so the email stays under the 25 MB most mail servers take: pictures are attached
    while everything together fits 10 MB (the smallest first); the rest, and every video, are listed under the message as
    "Images and videos". With the release notes attached, the version's videos and WebP pictures are links too, and all its
    screenshots when the Word document would be too large with them. **Anyone who has a link can open that one file without
    signing in**, for `EMAIL_LINK_DAYS` (default 90) days, also while the public page is off; a link to a screenshot of the release notes stops
    working when its change is no longer approved. The links start with `APP_BASE_URL`: while that is localhost they open only on
    this computer, and the preview says so. Uploaded pictures and videos are kept in `<UPLOAD_DIR>/email-files/` and
    deleted once their links have ended (`releases/services/email_links.py`).
    **Logo**: pick one for this email and its position (left, center, right), from the popup the **+** opens (no logo unless one is picked), which also adds and removes logos, as Settings → Email logos
    does. The email is then also sent as HTML with the picture inside it (at most 240 × 80 pixels); without a logo it is
    plain text. Tables `release_email_logo` (the files are with the screenshots, in `<UPLOAD_DIR>/release-images/`),
    `release_email_contact` and `release_email_template`; changes are audited as `PRODUCT_CHANGE`.

### Files changed for a Jira issue

Admins who have the Commits page see **Files changed** beside each change with a Jira number (Release Notes) and each ticket of a
version (Jira Tickets): the files, and for each one the lines before and after (`GET /api/admin/releases/{id}/code-changes?key=`,
`integrations/code_changes.py`). They are read live and never stored: the version's release branch without the previous version's, its
commits that name the issue, then each commit's diff. Merge commits are left out, because they repeat other issues' work; the same
change committed twice shows once. Limits: the newest 40 commits of an issue, 1,500 lines of a file in one commit, 3 MB of one commit's diff
(GitHub: 300 files). The same as Word: `.../code-changes/file?key=&lines=1`. An email attaches it only when asked (`code`: the Jira
numbers, at most 30, approved changes only; `diff: true` for the lines). The Word document leaves out authors and commit messages, and
shows possible passwords, keys and personal details as `[hidden]` (`sensitive.mask`, a check by patterns that can miss some).

### Jira Tickets

Live tickets from the configured Jira projects, for one **published release** (the Jira issues of its release notes),
or **All Jira tickets (any release)**: every ticket in those projects, committed anywhere or not (`?release=all`). For
a client, "all" means the tickets its Jira rules match (projects, Source Client values, single issues, as one JQL
condition). Filter by type, status, created dates and search; on
wide screens the list scrolls in its own box, so the filters and page buttons stay in view. Admins add
or remove Jira projects on **Settings → Integrations**, which also shows whether Jira is connected.

### Repositories

- **Linked repositories** (admins): **Add / remove repositories** for the selected product or client: a Bitbucket slug
  (`icrm-b2b-master`) or a GitHub repository as `owner/name` (`acme/icrm-mobile`). Removing only unlinks it from this
  product; a repository the app doesn't know yet is checked in Bitbucket or GitHub first.
- Each card says whether the repository is on **Bitbucket** or **GitHub**.
- **Repository cards**: click one to see its branches (search, last commit, Jira keys, date, a link to its commits).
- **Add / remove branches** (admins): limit the screens to chosen branches of that repository. **Removing a version's
  `release/icrm_release_…` branch hides that version**: it leaves the Dashboard, Jira Tickets, Release Notes, the public
  page, exports and the assistants, and Import / Export lists it as **not published**. A version with a branch in
  several of the product's repositories leaves all of them at once (the page asks first and names them). It applies to every product or
  client that has the repository. Nothing is deleted: adding the branch back shows the version with its notes again.
  Publishing a hidden version anew replaces its kept notes (super admins only). Audited; stored as `integration_scope`
  rows of kind `HIDDEN_VERSION`. To hide a version without touching its branch, [archive it](#release-notes).

### Commits & Pull Requests

Recent commits or pull requests of one repository of the selected product or client, optionally one branch (or PR
state). Every Jira key in a message is shown with its **live** Jira status; a commit never marks an issue done.

### Audit Logs

Who signed in, what they opened and what changed: sign-ins, failed sign-ins, Jira views, release uploads, edits,
deletes, emails, access changes, integration and product changes. Filter, load more, or download as CSV (up to
10,000 entries). The same log is on **Settings → Audit log**.

### Import / Export

- The review screen (version, date, status, summary, highlights, known issues, upgrade notes, screenshots and every
  change, all editable) says which product or client it **publishes to** (the one in the header). Nothing is saved
  until **Publish**. A version that already exists for that product is refused: edit it on the Release Notes page, or
  delete it and draft it again.
- **Draft from a release branch**: pick a version that has a release branch in the selected product's repositories, click
  **Draft release notes**, review and publish. See [below](#release-notes-from-word-csv-or-bitbucket).
- **Export**: the selected product's release notes as JSON or CSV.

### Settings / Integrations

| Tab | What it does |
|---|---|
| **Users & access** | Every user: choose the role (super admin `FULLADMIN`, admin `RELEASE_ADMIN`, Jira viewer `JIRA_VIEWER` or user), enable or disable the account, and choose the products, clients and Jira projects a user or Jira viewer sees, or the menus and Settings tabs an admin opens (**Can see → Configure**). Accounts are disabled, never deleted (uploads and the audit log refer to them). You can't remove your own admin role. |
| **Audit log** | As the Audit Logs page. Admins too. |
| **Products** | Add products; per product: its **Shared (all clients)** repositories, its clients (add, remove) and each client's repositories; each one's **public link** with **Copy** and **New link**. See [Products and clients](#products-and-clients). |
| **Integrations** | **Refresh and test connections** (clears the cache), integration health, the **Jira and Bitbucket connection** (URL, emails, workspace, tokens and the Anthropic key; saved encrypted. A saved key shows as `••••••••` plus its last 4 characters, with **Edit**, **Remove** (keys saved in the app) and an **eye** that shows it in full for 30 seconds after you re-enter your own password; viewing, and a wrong password, are audited, and attempts count with the sign-in limit), **What the screens show** (the selected product's repositories, branches per repository, Jira projects, Jira fix versions). |
| **Archive versions** | Archive or restore the versions of the product or client picked in the menu. Shown to whoever has the Integrations tab. |
| **Menu** | Admins too. Turn menu pages on or off for everyone (Dashboard, Jira Tickets, Repositories, Commits & Pull Requests, Audit Logs, Import / Export) and the **Robot assistant**. A page that is off is gone from the menu and closed by its address too; admins then start on Release Notes. Release Notes and Settings always stay on. Stored as `MENU_HIDDEN` rows in `integration_scope`, audited as `INTEGRATION_SCOPE`. |
| **Email logos** | Admins too: the logos an email can have on top, shared by every product (`frontend/src/components/EmailLogos.jsx`). PNG, JPG or GIF, up to 1 MB, at most 50. |
| **Server settings** | Admins too: the `.env` settings with the value in use, whether it comes from `.env` or is the default, and what it does. Read only; secrets show only as set / not set (`GET /api/admin/server-settings`). List a new setting in `config/server_settings.py`. |

---

## Products and clients

### How it fits together

```
C360 ──────────── Shared (all clients)   repos: icrm-b2b-master, icrm-base-framework-master
IUC ───┬───────── Shared (all clients)   (usually empty)
       ├── Client A                      repos: Client A's own, branches, versions 3.2.0 …
       ├── Client B                      repos: Client B's own, branches, versions 5.0.1 …
       └── Client C                      …
Sales Audit ───── Shared (all clients)
```

- A **client** is stored as a product whose parent is the product (`release_product.parent_id`). Clients can't have
  clients of their own. **Shared (all clients)** is the product itself.
- Each product and each client has its **own release versions** (numbers unique within it), its own **Latest**, its
  own **repositories** and its own **public link**.
- The React app sends the selected product or client as the **`X-Product` header** on every API call;
  `releases/products.py` reads it (or `?product=<id>`), and without one the first product is used.
- **Jira projects are shared** by all products.

### Setting up IUC clients (example)

1. In the header pick **IUC**, click **+ Client**, type **Client A**, **Add**. Repeat for Client B and Client C (or
   use **Settings → Products → New client of IUC**).
2. Pick **IUC → Client A**. On **Repositories → Add / remove repositories**, add Client A's repository
   (its Bitbucket slug, or GitHub owner/name). Or add it on its card in Settings → Products.
3. On the Bitbucket page, click the repository and **Add / remove branches** for the branches to show.
4. Publish Client A's release notes with **Import / Export** while Client A is selected.
5. Share Client A's public link from **Settings → Products** (Client A's card → **Copy**).

### Clients that share the product's release branch (Rona, PB, Citi …)

C360's clients are built from C360's repository and the same `release/icrm_release_…` branch, so the branch mentions
every client's Jira issues. Each client's card in **Settings → Products** has **Which Jira issues are <client>'s**;
any one rule is enough:

| Rule | Example | Picks |
|---|---|---|
| Whole Jira project | `CT` | every issue of project CT (all Citi's) |
| Source Client value | `TT-Citi` | issues whose Jira field `JIRA_SOURCE_CLIENT_FIELD` (default "Source Client") has that value |
| Single issues | `ICRM-101` | issues added by hand: paste any text with keys in it (a list, an email, a Jira export). Such an issue is left out of the product's other clients, whatever their project or Source Client rules say, unless it is added by hand there too. **Import from Excel** (.xlsx or .csv, up to 2,000 IDs; sample `frontend/public/samples/jira-ids-sample.xlsx`) checks each ID in Jira, adds the ones found and lists the others with the reason (`POST /api/integrations/products/{id}/jira-rules/import`, `integrations/key_sheet.py`) |

A client without repositories of its own builds from its product's (`release_generator.release_repositories`). Pick
**C360 → Rona** in the header and use **Import / Export → Draft from a release branch**: the draft keeps only Rona's issues ("Only C360 – Rona's issues are
kept: 40 of 200"), and the automatic sync adds only Rona's new ones. Rona's public link shows only Rona's versions.
A client without rules keeps every issue on the branch; products (Shared) never filter. Changing rules doesn't touch
published releases: remove issues from them by hand, or delete the version and draft it again. Code:
`integrations/client_rules.py`; rules are `CLIENT_PROJECT`, `CLIENT_SOURCE` and `CLIENT_ISSUE` rows in
`integration_scope` (repository = the client's product id), audited as `PRODUCT_CHANGE`. Deleting one client's version
keeps the release branch in the screens' scope while another product or client with that repository has the version.

**A client's own branch** (e.g. `citi_icrm_release_10_9_0_18122025_jan826`, `hotfix/pb_icrm_release_10_7_…`)
doesn't follow the release naming, so it isn't listed as a version. Under **Draft from a release branch → Or pick the
branch yourself**, search part of its name, tick one branch per repository, check the version (guessed from the name)
and the branch it's compared with (the previous version's release branch), and draft; the client's rules still
apply. The automatic sync follows only `release/<project>_release_…` branches, so a version drafted from a hand-picked
branch isn't topped up later (`GET /api/integrations/release-notes/branches?q=`).

### Rules

| Action | Rule |
|---|---|
| Add a product or client | Admins. Names are trimmed; unique (ignoring case) among products, or among one product's clients. |
| Remove a product or client | Refused while it has release versions (delete them first), or while a product still has clients. The last product always stays. Its repository links go with it; the repositories stay in the app. |
| Link a repository | Admins. One repository can belong to several products or clients (e.g. a shared framework). |
| Unlink a repository | Only from that product or client; others keep it. |

### What is per product, and what is shared

| Per product or client | Shared |
|---|---|
| Release versions, Latest, uploads, drafts, exports | Jira projects |
| Linked repositories (Bitbucket, Commits, Dashboard, Draft from Bitbucket) | Branches added to a repository (stored per repository: two products using the **same** repository see the same branches) |
| Public link | Jira fix versions added in Settings (they limit only the Jira Tickets page, not the Dashboard or release notes); version start dates (stored by version number) |
| Email subject and file name ("IUC – Client A Release 3.2.0") | Release branch naming: the same form for every product (below) |

When clients use **different repositories**, their branches are fully separate too.

**Release branch naming:** Draft from Bitbucket and the Dashboard's per-release counts recognise only branches named
`release/<project>_release_<version>_<date>`, whatever the project's name. IUC clients without such branches can use **Or pick the branch yourself**
and browse their repositories, branches, commits and pull requests; only those two features need the naming
(`integrations/release_generator.py`, `BRANCH_RE`).

---

## Public release notes

A read-only release notes page anyone can open without signing in, for customers. It is **switched off by default**.

- **Switch on:** set `PUBLIC_RELEASE_NOTES=true` in `.env` and restart Django. Off, the page and `/api/public/...`
  answer 404 and nothing else changes.
- **One link per product and client:** `<APP_BASE_URL>/public/release-notes/<key>`, where the key is 16 random
  characters (`release_product.public_key`), e.g. `/public/release-notes/Xk3p9QwZ_aB7mT2c`. One version: add its
  anchor, e.g. `…/<key>#icrm-v1090`.
- **Safe to share:** the public API takes only the key (`?key=`), never a product id, so one client's link doesn't
  lead to another's. A product id in the URL or header is ignored there. Screenshots are served only with their own
  product's key. Product ids aren't in the public data, and the product list (`/api/products`) needs sign-in.
- **Where to get a link:** **Settings → Products**, each card → **Copy**. **New link** replaces the key; the old
  link then stops working for everyone. While the page is on, the Release Notes page's **Copy public link** copies the
  selected product's or client's link.
- **What it shows:** the **approved** changes only. A version appears once one of its changes is approved, with its highlights, known issues, upgrade notes and screenshots,
  **without Jira numbers** (left out on the server, not only hidden), without edit buttons, navigation or product
  picker. Upcoming versions are marked "Coming soon".
- **Header:** the logo, the product's or client's name, its latest version (a link to it) and **✦ Ask**. The search box is
  at the right end of the **Release notes** line.
  The **Release notes** line under it opens and closes the title section, filters and side panels, as on the signed-in page.
- **The robot** answers there too, from that page's release notes only: no Jira numbers, tickets or counts, and never
  Claude, even for someone signed in (`POST /api/public/assistant/ask?key=`, `THROTTLE_ASSISTANT` per client IP).
  Turning the robot off in **Settings → Menu** turns it off there as well.
- **The original link** `/public/release-notes` (no key) still works and shows the first product (C360).
- **Limits:** `/api/public/...` is rate-limited per client IP (`THROTTLE_PUBLIC`, default `60/min`; behind IIS / nginx
  set `NUM_PROXIES=1`). Screenshots are served with `Cache-Control: public`.
- **Reaching it from outside** (infrastructure): the server needs a public https address in `ALLOWED_HOSTS`,
  `CSRF_TRUSTED_ORIGINS` and `APP_BASE_URL`. To publish only this page, let the proxy pass `/public/`, `/assets/`,
  `/favicon.ico` and `/api/public/` from the internet and keep the rest internal.

---

## Release notes from Word, CSV or Bitbucket

**Uploading a Word or CSV file is hidden in the app** (`SHOW_FILE_UPLOAD` in `frontend/src/pages/UploadPage.jsx`; set it
to `true` and rebuild to bring it back). The server still accepts both formats. All three open the same review screen; nothing is saved until **Publish**, and the version goes to the product or
client selected in the header.

### Word document (.docx)

Required: a **version number** (e.g. a title line `C360 Release 11.1`) and **at least one change** (a bullet under a
heading such as *What's New* or *Bug Fixes*, or a row in a Jira table). Optional: `Status: Coming soon` and
`Planned release: October 2026`, a release date (`Released on September 28, 2026`; default today), a summary
paragraph, *Highlights* / *Known issues* / *Upgrade notes* sections, screenshots (a picture under a change belongs to
it; pictures under *Screenshots* go to the gallery; a caption line starts with `Screenshot:`), and a *Jira list* table
(Jira, Category, Title, Description). Start from the sample: `frontend/public/samples/iCRM-Release-11.1-sample.docx`
(also under Import / Export → Export while file upload is shown).

### CSV file

One change per row with a header row; only **Title** is required (Version, Release date, Status, Planned release,
Category, Jira ID, Description and more are optional). Sample: `frontend/public/samples/iCRM-Release-sample.csv`. On
the Release Notes page, **Add changes from CSV** adds a file's changes to an existing version: its **CSV format** line has the rules and a sample
without a Version column (`frontend/public/samples/release-changes-sample.csv`).

### Draft from Bitbucket

- Every branch named `release/<project>_release_<version>_<date>` in the selected product's repositories is a version
  (`release/icrm_release_10_9_0_18122025` = 10.9.0, 18 Dec 2025; older names use DDMMYY; copies such as `_bkp` or
  `citi_…` are ignored). A branch without `release/` in front (`icrm_release_10_9_0_18122025`) isn't listed as a version;
  it only serves as the previous version to compare with when that version has no `release/` branch.
- The version's date is the end of the branch name (day, month, year), not a Git or Jira date. It fills in the draft's
  release date, which can be edited; an impossible date is left empty.
- Its changes are the commits on that branch that aren't on the previous version's branch in the same repository.
- The Jira keys in those commit messages are looked up in Jira: summary → title, description → description, issue
  type → category (Bug → Bug fix; Story / New Feature / Epic → New feature; Security / Vulnerability type or a
  `security` label → Security; anything else by its wording).
- Warnings list issues Jira doesn't show and issues not done yet (remove them if they aren't in the release).
- **After publishing**, its release branches are added to the screens' branch scope, so Bitbucket, Commits and the
  Dashboard follow the published release. Deleting the version removes them again. Both are audited.

Code: `integrations/release_generator.py`.

---

## Screenshots and videos

On the Release Notes page, **Edit release → Add screenshot or video** (one change) or **Upload to gallery** (the whole
version) uploads a file, checked from its bytes, not its name ([File checks](#file-checks)):

| Kind | Formats | Largest | Shown as |
|---|---|---|---|
| Screenshot | PNG, JPEG, GIF (animated too), WebP | 10 MB (18 MB together when a new version is published; later ones are added one by one) | the picture, linked to its full size |
| Video | MP4, WebM | 25 MB | a muted, looping player that plays while on screen, with controls |

A 30-second screen recording is usually 1 to 5 MB as MP4 (often over 10 MB as a GIF), so record videos as MP4 (e.g.
Windows Snipping Tool → Record). PNG, JPEG and GIF screenshots of approved changes go into the downloaded and emailed Word document; WebP pictures and videos do not. Videos can't come from a Word document; Django Admin takes screenshots only. Videos
are served with byte ranges (`Range` → 206) so browsers can seek. Files live in `<UPLOAD_DIR>/release-images/`.
Behind IIS the default request limit (30 MB) is enough; behind nginx raise `client_max_body_size` to `26m`.

### File checks

Uploaded files are checked from their content (`releases/services/file_check.py`); the sizes are also checked in the
browser first (`frontend/src/lib/uploadLimits.js`).

- **Pictures and videos**: the whole file must be what its first bytes say. Damaged files, files with script code in
  them, and pictures over 12,000 pixels a side or 50 megapixels are refused; anything after a picture's end is cut off.
- **Documents attached to an email**: the content must match the extension. Refused: macros, PDFs with a script or
  another file inside, password-protected PDFs and zips (they can't be checked), and zips with programs, web pages or other zips in them.
- This is not a virus scanner: keep the antivirus of the server, the mail server and the computers on.

---

## Jira and Bitbucket (live data)

The Dashboard, Jira Tickets, Repositories and Commits & Pull Requests pages read Jira Cloud, Bitbucket Cloud and
GitHub **through Django** (`integrations/`). Tokens stay on the server; no response contains them. Without credentials
each page says which settings are missing, and the rest of the app works.

- **Configure:** **Settings → Integrations → Jira and Bitbucket connection** (Jira site URL, email, API token;
  Bitbucket workspace, email and API token, or an access token), then **Refresh and test connections**. Saved in
  `integration_credential`, encrypted with a key derived from `APP_SECRET_KEY` (changing that key makes them
  unreadable: enter them again). Anything not saved there is read from `JIRA_*` / `BITBUCKET_*` in `.env`.
- **Repositories:** the app's list is `BITBUCKET_REPOSITORIES` plus repositories admins add, minus `.env` ones they
  removed. Each product or client shows only the ones **linked to it** (see [Products](#products-and-clients)).
- **GitHub repositories** are named `owner/name` and live in the same lists as Bitbucket ones, so a product can have
  both; `integrations/repos.py` sends each call to `bitbucket_client.py` or `github_client.py`. Connect a
  token under **GitHub accounts** (or `GITHUB_TOKEN`): a fine-grained token with read access to **Contents**,
  **Metadata** and **Pull requests** of those repositories, or a classic token with `repo`. For GitHub Enterprise
  Server set `GITHUB_API_URL=https://<host>/api/v3`. Release branches, drafts, the Dashboard counts and the automatic
  sync work the same. Differences: a release branch's own commits come from GitHub's compare API; without a branch,
  Commits lists the default branch (Bitbucket: every branch); pull requests are OPEN, MERGED (closed and merged) or
  DECLINED (closed without merging), with no SUPERSEDED and no comment count.
  `manage.py check_integrations --github` tests the token and each GitHub repository.
- **Several GitHub accounts:** a fine-grained token reads one owner's repositories, so another owner (organisation or
  person) needs its own. **Settings → Integrations → GitHub accounts** (super admins): paste a repository's address and
  the token → **Connect**. It is saved, encrypted, only after it has read that repository's branches, commits and pull requests
  (`integration_credential`, name `@<owner>`). A repository is read with its owner's token, else with the main one (`GITHUB_TOKEN`, from
  `.env` or saved in the app earlier; listed there too). Then link the repository on **Settings → Products**. API: `/api/integrations/github-accounts`.

#### Step by step: a GitHub repository and its versions

Example: this app's own repository, `https://github.com/Git-aiintelekt/ICRM-Release-App`.

1. **Token.** GitHub → Settings → Developer settings → Fine-grained tokens → **Generate new token**. Resource owner
   **Git-aiintelekt**, Repository access **Only select repositories** → `ICRM-Release-App`, Repository permissions
   **Contents**, **Metadata** and **Pull requests**: Read-only. The organisation may have to approve the token.
2. **Connect.** Release Manager → **Settings → Integrations → GitHub accounts** → the repository's address
   and the token → **Connect** → **Refresh and test connections**: GitHub shows **Connected**.
3. **Link the repository.** **Settings → Products**: add a product (e.g. "Release Manager") or open one, and add the
   repository as `Git-aiintelekt/ICRM-Release-App` (owner/name, not the URL). Pick that product in the header:
   **Repositories** lists its branches, **Commits & Pull Requests** its commits and PRs.
4. **Make a version.** A version is a branch named `release/<project>_release_<version>_<DDMMYYYY>`, with your project's name. From the project folder:

   ```powershell
   git fetch origin
   git push origin origin/main:refs/heads/release/icrm_release_1_0_0_18122026
   ```

   (1.0.0, 18 Dec 2026). The next release is a new branch, e.g. `release/icrm_release_1_1_0_<date>`: its notes are the
   commits not on the 1.0.0 branch. The first version, with no older branch, takes every commit on it.
5. **Draft and publish.** **Import / Export → Draft from Bitbucket** (GitHub too) → pick the version → **Draft release
   notes** → review → **Publish**. It appears on **Release Notes**.
6. **Where the changes come from.** In a **GitHub** repository every commit is a change, with or without Jira:
   - a commit **with** a Jira key on its **first line** (`CT-123 …`) becomes that Jira issue (title, description, type
     from Jira). A key further down the message is only a mention (e.g. "tickets such as CS-4701") and is ignored;
   - a commit **without** one becomes a change itself: its first line is the title, the rest the description
     (`Co-Authored-By` / `Signed-off-by` lines dropped). The category comes from a prefix (`feat:` New feature,
     `fix:` Bug fix, `security:`, `perf:` / `refactor:` Improvement) or else from the wording ("Fix …", "Add …").
   - Left out: merge commits ("Merge pull request …"), `chore:`, `ci:`, `test:`, `build:`, `style:` commits, and
     repeats of the same title.
   - A client with **Jira rules** keeps only its Jira issues: commits without a key are left out (the draft says how
     many).
   - In **Bitbucket** repositories only Jira keys make changes, as before.
   - After publishing, new commits on the release branch are added by the same rules, as drafts: automatically when the
     release notes are viewed, or at once with **Refresh** on Release Notes.

---

## Users, roles and sign-in security

| Role | Can do |
|---|---|
| Super admin, `FULLADMIN` | Everything: every page, uploads and edits, deleting whole versions, products and clients, repositories and branches, users, integrations, menu, audit log, Django Admin |
| Admin, `RELEASE_ADMIN` | Release notes: create, import, edit, email and download, check sensitive information, plus the pages a Jira viewer reads. Which menus and Settings tabs is chosen per admin on **Users & access → Can see → Configure** (table `admin_areas`, `accounts/areas.py`, enforced by the server); the usual set is every menu, **Audit log**, **Menu**, **Email logos** and **Server settings** (read only). **Users & access** lets an admin manage users and Jira viewers only, never admins; **Integrations** leaves out the connection keys. Never: approving changes, choosing menus and tabs. Not unless given: users, products and clients, repositories, deleting a whole version |
| `JIRA_VIEWER` | Release Notes, Dashboard, Jira Tickets, Bitbucket, Commits & Pull Requests (read only) |
| Signed in, no role | Release Notes (read only) |

**Which products and clients:** super admins and admins see all of them. **Users and Jira viewers see only what a super
admin assigned** on **Settings → Users & access → Can see → Configure**, and nothing until then (new sign-ups too). A
product and its clients are ticked one by one, or all at once (**All products and clients** ticks today's; ones added
later must be ticked too); **Shared (all clients)** under a product is its shared notes, with every client's changes, and
is offered in the person's picker only when ticked. For
each one, **Jira projects** can be ticked too (e.g. Citi with CT): only those projects' changes and tickets are shown,
changes without a Jira key are left out, and so are versions with nothing left, the repository pages, and (for a
product's shared notes) the summary, highlights, known issues, upgrade notes and gallery, which describe everyone's
work. The server applies this to every page, screenshots and the assistants (`releases/access.py`, table
`release_user_access`); the pickers list only what is assigned and disappear when there is just one. **All Jira
tickets** needs Jira projects, on the person's access or as the client's Jira rules. The **public page**
is separate: while `PUBLIC_RELEASE_NOTES=true`, anyone with a public link can read it. Changes are audited as
`ACCESS_CHANGE`.

Roles are granted on **Settings → Users & access** (or in Django Admin); they live in `app_user_security_group` with
from / thru dates.

| What | How | Settings (`.env`) |
|---|---|---|
| Sign-in first | Every page opens on the sign-in form until the user signs in; release notes and screenshots need a signed-in user on the server too. The one exception is the [public page](#public-release-notes), when switched on. | |
| Default logins | `manage.py setup` creates `superadmin@aiintelekt.com` / `superadmin` and `admin@aiintelekt.com` / `admin` only when there are no users (emails: `DEFAULT_SUPERADMIN_EMAIL`, `DEFAULT_ADMIN_EMAIL`). In a database with users, `manage.py default_logins` creates `superadmin` and makes `admin` a limited admin. Every account signs in with its email address. Until its password is changed the API answers 403 to everything except `/api/auth/me`, `/change-password` and the sign-outs, and Django Admin refuses it. | |
| Rate limits | Sign-in, sign-up (codes emailed; codes and passwords checked) and password reset are counted per client IP; over the limit the API answers 429. | `THROTTLE_LOGIN` (10/min), `THROTTLE_REGISTER` (5/hour), `THROTTLE_REGISTER_CHECK` (30/hour), `THROTTLE_PASSWORD_RESET` (5/hour), `NUM_PROXIES` |
| Account lockout | After 5 failed sign-ins to one account its sign-in is refused for 15 minutes (audited). A password reset unlocks it. | `LOGIN_LOCKOUT_ATTEMPTS`, `LOGIN_LOCKOUT_SECONDS` |
| Sign out | **Sign out** (account button at the top of the menu) ends this device's token (`revoked_token`); `POST /api/auth/logout-all` ends every device's, its session cookie included (`user_token_cutoff`, audited). A password change or disabling an account also ends every earlier sign-in. | |
| Password reset | **Forgot password** emails a link valid for `PASSWORD_RESET_TTL_SECONDS` (default 30 minutes), usable once. | `APP_BASE_URL` |
| Self sign-up | The person enters their email, gets a 6-digit code by email, and chooses a password only after entering it. The code works once, for 10 minutes and 5 tries; one address gets at most one code a minute and 5 an hour. Codes are kept in memory, so a restart means asking for a new one. **Needs working email** (`EMAIL_MODE=smtp`). Limited to `@aiintelekt.com` addresses by default; can be switched off. | `ALLOW_REGISTRATION`, `REGISTRATION_EMAIL_DOMAINS` |
| Content Security Policy | Enforced: the browser runs only this site's own scripts. `false` only logs what would be blocked. | `CSP_ENFORCE` |
| Passwords | At least 8 characters, not only digits, and not one of the 20,000 most common. Checked when a password is chosen. | |
| Request size | Sign-in and public addresses take requests up to 64 KB, everything else up to 60 MB (`config/middleware.py`); larger ones get 413. | |
| Health check | `GET /api/health`: 200 `{"status": "ok"}`, or 503 when the database doesn't answer. | |

**Passwords** use the PBKDF2 format of the retired python-backend (`accounts/hashers.py`); sign-in tokens are signed
with `APP_SECRET_KEY` (`TOKEN_TTL_SECONDS`, default 8 hours). The lockout and rate limits live in the in-process cache:
restarting Django clears them, and they assume one server process (use Redis before running several).

---

## Email

Password resets and **Email / download** on a release send email. `EMAIL_MODE` in `.env` picks how:

| `EMAIL_MODE` | What happens | Used for |
|---|---|---|
| `file` | Each email is saved as an `.eml` file in `MAIL_FILE_DIR` (default `sent_emails/`). Nothing is sent. | Local development (default) |
| `smtp` | Sent through `SMTP_HOST`, `SMTP_PORT`, `SMTP_SECURITY` (`starttls` / `ssl` / `none`), `SMTP_USER`, `SMTP_PASSWORD`. | Mailtrap testing; production |
| `console` | Printed in the server console. | Quick checks |

`MAIL_FROM` is the sender (`Name <address>`); `SMTP_TIMEOUT` (seconds, default 20) is optional. A wrong value stops
Django at startup with a message naming the setting; passwords are never printed. The release email's subject and
attachment carry the product or client name, e.g. "IUC – Client A Release 3.2.0 - release notes".

**Test the settings:** `.venv\Scripts\python manage.py send_test_email you@example.com` (prints the mode, host, user,
whether a password is set, and the server's error if sending fails).

**Mailtrap** (mailtrap.io → Email Testing → My Inbox → SMTP): every email lands in the Mailtrap inbox, never a real
mailbox.

```
EMAIL_MODE=smtp
SMTP_HOST=sandbox.smtp.mailtrap.io
SMTP_PORT=2525
SMTP_SECURITY=starttls
SMTP_USER=<from the SMTP tab>
SMTP_PASSWORD=<from the SMTP tab>
```

**Production (infrastructure team):** set `EMAIL_MODE=smtp`, the company relay's `SMTP_*` values and a `MAIL_FROM` that
account may send as. Microsoft 365: `smtp.office365.com:587` needs Authenticated SMTP enabled for the mailbox, the
mailbox excluded from MFA / security defaults and Basic auth for SMTP still allowed ("Send As" permission for another
address). Direct Send (`aiintelekt-com.mail.protection.outlook.com:25`) only delivers to @aiintelekt.com and is
refused from IPs on Spamhaus lists; from a fixed server IP, add it to the domain's SPF record.

---

## The robot assistant

A small robot (an original SVG drawing, animated with CSS only) stands in the bottom left corner of every signed-in page and of the public page;
it doesn't walk around. Hover it for "Ask me about C360 – Citi!"; click it, or **✦ Ask** in the menu, to open the chat
above it. Its light and eyes
show its mood: thinking while it looks, a hop when it answers, red on an error.

- **Hide it just for me:** **Hide robot** in the chat's title bar puts it away in this browser; the chat still opens
  from **✦ Ask** in the menu, where **Show robot** brings it back.
- **Off for everyone:** an admin turns it off in **Settings → Menu → Robot assistant** (a `MENU_HIDDEN` row with the
  value `robot`): no robot, no chat, no **✦ Ask** button, until switched back on there.

**No AI service, no key, nothing leaves the server**: it answers a fixed set of questions from this app's own data
(`releases/services/app_assistant.py`, endpoint `POST /api/assistant/ask`), always about the product or client
selected in the header:

| Ask (or click a suggestion) | Answer |
|---|---|
| `CT-532`, "status of CS-6809" | Live Jira status, type and summary, and which versions' notes have it (or that no commit on a published release branch names it) |
| "What's new?", "what's new in 10.9.0", "latest" | Changes by category, highlights or the new features, link to the version |
| "Open tickets", "bugs in 10.9.0" | The Dashboard's counts for that release branch, the first 5 open tickets, links to Jira Tickets |
| "Security fixes", "new features", "improvements" (in a version) | The list, with Jira keys |
| "Compare 10.8.5 and 10.9.0" | Changes of each, and their Jira counts |
| "Versions" | Every version, date and number of changes |
| "find export" (any other words) | Changes whose title or description has all the words |
| "help", or anything else | What it can answer: it doesn't chat about anything outside this app |

- **Permissions as on the pages:** Jira answers and Jira keys only for admins and Jira viewers; a client sees only its
  own notes and, through the Dashboard counts, only the tickets its Jira rules keep.
- Answers have links (Release Notes, Jira Tickets filtered) and suggestions for the next question. The chat stays in
  the browser and starts over for another product. Questions aren't stored. `THROTTLE_ASSISTANT` (default 30 a minute)
  limits each user.
- **With Claude set up** (below), a question it doesn't recognise goes to Claude instead, marked "Answered by AI".

## AI: Claude answers and writing help

Release Manager uses **Claude** (Anthropic API, Python SDK `anthropic`; code in `releases/services/ai_assistant.py`).
Nothing AI shows until an admin enters an **Anthropic API key** in **Settings → Integrations** (saved encrypted, like
the Jira token) or sets `ANTHROPIC_API_KEY` in `.env`; then reload the page.

| Feature | Where | Who |
|---|---|---|
| **Free questions in the robot's chat** | Questions the robot doesn't recognise | Everyone signed in |
| **Write summary & highlights** | Edit release, and the review of an upload or draft (beside Summary) | Admins |
| **Write with AI** (email message) | Email / download, beside Message | Admins |

- **Claude in the chat** answers questions about the **selected product's or client's** release notes ("What's new in
  10.9.0?", "Which version fixed exports?", "Summarise the last 3 releases for Citi"). Those notes are sent as context
  (cached by the API between questions), so it answers only from what the user can already see, names versions and
  Jira keys, and says when the notes don't cover something. Above about 600,000 characters the oldest versions are left
  out, and the answer says which. The conversation stays in the browser; a new product starts a new chat.
- The **writing help** drafts text into the form; nothing is saved until the admin saves or publishes. Summaries and
  emails leave Jira keys out.
- **Data:** the release notes (titles, descriptions, Jira keys and summaries) of the selected product are sent to
  Anthropic with each request; screenshots, users and tokens are not. Questions aren't stored or audited.
- **Model and cost:** `AI_MODEL` (default `claude-opus-5-5`); each user can make `THROTTLE_AI` requests (default
  60 per hour). If Claude declines a request, the API retries it on another model (`fallbacks: "default"`).
- **Errors** (no key, wrong key, rate limit, no internet) show in the chat or beside the button as plain text.

## Database

`react_database` on `localhost:3306` by default (`DB_*` in `.env`). The original tables are used as they are: their
Django models are `managed = False`, and on an empty database `migrate` creates them (`CREATE TABLE IF NOT EXISTS` in
each app's `0001_initial`).

### Tables

| Table | Model | What it holds |
|---|---|---|
| `release_product` | `releases.Product` | Products and clients (`parent_id` = the product), display order, public link key |
| `release_product_repository` | `releases.ProductRepository` | Which Bitbucket repositories each product or client shows |
| `release_email_contact` | `releases.EmailContact` | Saved To / Cc addresses of each product or client |
| `release_email_template` | `releases.EmailTemplate` | Saved email messages, shared by every product |
| `release_email_logo` | `releases.EmailLogo` | Logos for release notes emails, shared by every product (file in `<UPLOAD_DIR>/release-images/`) |
| `admin_areas` | `accounts.AdminAreas` | The menus and Settings tabs chosen for an admin; no row = the usual set |
| `release_user_access` | `releases.UserProductAccess` | The products and clients each user or Jira viewer sees, and the Jira projects of each |
| `release_version` | `releases.ReleaseVersion` | Versions: product, number, date, status, summary, highlights, known issues, upgrade notes, Latest |
| `release_item` | `releases.ReleaseItem` | Changes: category, title, description, Jira ID, order |
| `release_image` | `releases.ReleaseImage` | Screenshots and videos (file in `<UPLOAD_DIR>/release-images/`) |
| `release_upload` | `releases.ReleaseUpload` | Every upload (file name, changes, who, when) |
| `app_user`, `app_user_security_group` | `accounts.AppUser`, `AppUserSecurityGroup` | Users and their roles |
| `revoked_token`, `user_token_cutoff` | `accounts` | Signed-out tokens |
| `audit_log` | `audit.AuditLog` | The audit log |
| `integration_scope` | `integrations.IntegrationScope` | Branches, fix versions, added Jira projects and repositories, version start dates, versions hidden with their branch, archived versions, menus turned off, clients' Jira rules |
| `integration_credential` | `integrations.IntegrationCredential` | Jira / Bitbucket connection settings, encrypted |
| `jira_issue`, `jira_seed_entry`, `jira_table_entry` | `jira` | The imported Jira list (its tab is hidden on the Jira page) |
| `django_*`, `auth_*` | Django | Migrations, sessions, admin log, permissions |
| `messages` | not mapped | Old demo table, unused |

### Release migrations

| Migration | Change |
|---|---|
| `releases/0001_initial` | The original release tables (created only if missing) |
| `releases/0002_products` | `release_product` and `release_product_repository`; iCRM, IUC, Sales Audit; every existing version and repository becomes iCRM's; `release_version.product_id` added and the unique key on `version` replaced by one on `(product_id, version)` |
| `releases/0003_product_clients` | `release_product.parent_id` (clients); names unique per product |
| `releases/0004_product_public_key` | `release_product.public_key`, a random key for every product and client |
| `releases/0006_item_approval` | `release_item.approved`: draft (0, also every existing change) or approved (1) |
| `releases/0007_item_sensitive_cleared` | `release_item.sensitive_cleared`: fingerprint of the text an admin marked as safe |
| `releases/0008_item_full_description` | `release_item.description` becomes `mediumtext`: descriptions may have 2,000 characters (longer Jira ones are cut there; it was 1,000). `manage.py refill_descriptions --apply` reads the ones already cut again from Jira |
| `releases/0009_rename_icrm_to_c360` | The product iCRM is renamed C360 (a new database too); its clients, versions, repositories, branches and public link stay the same |
| `accounts/0004_admin_areas` | `admin_areas`, a new table; existing tables are not changed |
| `releases/0011_email_logo` | `release_email_logo`, a new table; existing tables are not changed |
| `integrations/0010_archived_version_kind` | Archived versions, as rows of `integration_scope`; no table is changed |
| `releases/0010_user_access` | `release_user_access`. Users and Jira viewers see nothing until a super admin assigns their products |

**MySQL 5.5 and migrations:** Django 6 officially supports MySQL 8.0.11+. `config/db_backends/mysql55` lowers the
version check and creates `DATETIME` columns without fractional seconds. Some of Django's automatic schema changes
(e.g. dropping a unique key) read `information_schema.check_constraints`, which 5.5 doesn't have, so schema changes
there are written as plain SQL that checks what already exists (see `0003` and `0004`); a run that stopped halfway
then finishes on the next `migrate`. After upgrading the server to MySQL 8, set `ENGINE` to
`django.db.backends.mysql` in `config/settings/base.py`.

```powershell
.venv\Scripts\python manage.py migrate                 # apply migrations
.venv\Scripts\python manage.py showmigrations          # what is applied
.venv\Scripts\python manage.py makemigrations          # only after changing a model
```

### Backups

`backups/` (git-ignored) holds full dumps:
- `react_database_before_django_20260930_1435.sql`: before Django first touched the database.
- `react_database_before_products_20261023.sql`: before the products migrations.

Take one before applying new migrations:
```powershell
& "C:\Program Files\MySQL\MySQL Server 5.5\bin\mysqldump.exe" -uroot -p --single-transaction --result-file=backups\react_database_<date>.sql react_database
```
Restore with `mysql -uroot -p react_database -e "source <file>"` (forward slashes in the path). Don't use `>` or `<` for
this in Windows PowerShell: `>` saves UTF-16, which MySQL can't restore, and `<` isn't supported.

---

## API

All under `/api/` (`config/urls.py`). Signed-in calls send `Authorization: Bearer <token>`; product-specific calls also
send **`X-Product: <id>`** (the header's product or client; none = the first product). Errors come back as
`{"detail": "..."}` or `{"errors": {...}}`.

| Endpoint | View | Access |
|---|---|---|
| `GET /api/releases`, `/api/releases/{id}`, `/api/releases/version/{v}` | `releases.api` | signed in; the selected product's |
| `GET /api/release-images/{id}` | `releases.api.release_image` | signed in (session cookie or token) |
| `GET /api/public/releases`, `/api/public/releases/version/{v}`, `/api/public/product`, `/api/public/release-images/{id}` (all `?key=<public key>`) | `releases.api.public_*` | anyone while `PUBLIC_RELEASE_NOTES=true` (404 otherwise); no Jira numbers |
| `GET /api/public/email-files/{token}` | `releases.api.email_linked_file` | whoever has the link from an email, for `EMAIL_LINK_DAYS`; the signed token names one file |
| `POST /api/public/assistant/ask?key=<public key>` | `releases.api.public_assistant_ask` | anyone while `PUBLIC_RELEASE_NOTES=true` and the robot is on; release notes only |
| `GET /api/products` | `releases.api.list_products` | signed in (`publicKey` for admins only) |
| `POST /api/admin/products` (`{name, parentId?}`), `DELETE /api/admin/products/{id}`, `POST /api/admin/products/{id}/public-key` | `releases.api.add_product`, `remove_product`, `new_public_key` | super admin, audited as `PRODUCT_CHANGE` |
| `POST /api/integrations/products/{id}/repositories` (`{repository}`), `DELETE .../repositories/{slug}` | `integrations.api.product_repository_*` | super admin, audited as `PRODUCT_CHANGE` |
| `POST /api/admin/releases/parse` (file), `POST /api/admin/releases` (publish) | `releases.api.parse_upload`, `publish` | admin or super admin |
| `PATCH/DELETE /api/admin/releases/{id}`; `POST .../{id}/items`, `.../{id}/items/import`, `.../{id}/images`, `.../{id}/approval` (`{approved}`: every change; super admins); `GET .../{id}/notes-file`; `POST .../{id}/email`, `.../{id}/email/preview`; `POST /api/admin/email-files` (one picture or video for an email → `token`, sent in the email's `media`); `GET/POST /api/admin/email-logos`, `DELETE .../email-logos/{id}`, `GET .../email-logos/{id}/image`; `GET /api/admin/email-settings`, `POST /api/admin/email-contacts`, `DELETE .../email-contacts/{id}`, `POST /api/admin/email-templates`, `PUT/DELETE .../email-templates/{id}` (addresses are the `X-Product`'s) | `releases.api` | admin or super admin |
| `PATCH/DELETE /api/admin/release-items/{id}`, `/api/admin/release-images/{id}`; `POST /api/admin/release-items/{id}/approval` (`{approved}`: one change; super admins), `.../{id}/safe` (`{safe}`: show a change hidden for sensitive information) | `releases.api` | admin or super admin |
| `POST /api/auth/register/code` (`{email}`: emails the code), `/register/verify` (`{email, code}` → `signupToken`), `/register` (`{signupToken, password, displayName?}`), `/login`, `/forgot-password`, `/reset-password`, `/change-password`, `/logout`, `/logout-all`; `GET /api/auth/me`, `/api/auth/options` | `accounts.api` | public / signed in |
| `GET /api/admin/users`, `PATCH /api/admin/users/{id}`, `PUT /api/admin/users/{id}/products` | `accounts.api` | admin with **Users & access** (not for admins' accounts) |
| `PUT /api/admin/users/{id}/areas` (`{areas}`: an admin's menus and Settings tabs) | `accounts.api` | super admin |
| `GET /api/admin/audit-log`, `/api/admin/audit-log.csv` | `audit.api` | admin |
| `GET /api/jira-issues`, `/api/jira-issues/{id}` | `jira.api` | every role, audited |
| `GET /api/integrations/status`, `/dashboard`, `/jira/{filters,summary,issues,releases}`, `/bitbucket/repositories[/{slug}/{branches,commits,pullrequests}]` | `integrations.api` | every role (denials audited) |
| `POST /api/integrations/refresh` | `integrations.api.refresh` | admin or super admin, audited |
| `GET /api/admin/release-versions` (the `X-Product`'s versions, archived too), `POST /api/admin/releases/{id}/archive` (`{archived}`) | `releases.api` | admin with **Integrations** |
| `POST /api/integrations/scope`, `DELETE /api/integrations/scope/{id}` | `integrations.api.scope_*` | admin with **Integrations**, or with **Menu** for `MENU_HIDDEN` (the menu switches). Audited as `INTEGRATION_SCOPE` |
| `GET/PUT /api/integrations/credentials` (tokens never returned) | `integrations.api.credentials_settings` | super admin, audited (names only) |
| `GET /api/integrations/release-notes/versions`, `POST /api/integrations/release-notes/draft` | `integrations.api.release_*` | admin or super admin; nothing is saved |
| `GET /api/health` | `config.health` | public |

---

## Project structure

| Folder | What's in it |
|---|---|
| `config/` | Settings (`settings/base.py`, `dev.py`, `prod.py`), URLs, shared API helpers, email config, health check, the MySQL 5.5 backend |
| `accounts/` | Users, roles, sign-in, tokens, password hashing, `setup` and `send_test_email` commands |
| `audit/` | The audit log model, recording and the audit API |
| `releases/` | Products, clients, versions, changes, screenshots, saved email addresses and messages; `products.py` (which product a request is about); `services/` (Word / CSV parsers, images, Latest, JSON, email, `ai_assistant.py` for Claude) |
| `integrations/` | Jira, Bitbucket and GitHub clients (`repos.py` picks one per repository), cache, credentials, scope, release drafting (`release_generator.py`) and their API |
| `jira/` | The imported Jira list |
| `frontend/` | The React app: `src/pages/` (one per page), `src/components/`, `src/context/` (sign-in, product), `src/services/` (API calls), `src/lib/`; built into `frontend/dist/`. Sign-in, Release Notes and Change password are in the main bundle; every other page and the AI chat are separate files loaded when first opened (`lazy()` in `App.jsx`) |
| `frontend_app/` | Serves the built React app for every non-API URL |
| `scripts/` | `smoke_api.py`: every endpoint against the real database, rolled back |
| `media/`, `sent_emails/`, `backups/` | Uploaded files, saved emails, database dumps (all git-ignored) |

---

## Settings (.env)

`.env.example` lists every setting with comments. The main ones:

| Setting | Default | Purpose |
|---|---|---|
| `DJANGO_SETTINGS_MODULE` | `config.settings.dev` | `config.settings.prod` on a server |
| `DJANGO_SECRET_KEY`, `APP_SECRET_KEY` | (none) | Django's secret; the app's token and encryption secret (keep it) |
| `TOKEN_TTL_SECONDS`, `PASSWORD_RESET_TTL_SECONDS` | 28800, 1800 | Sign-in and reset link lifetimes |
| `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT` | `react_database`, `root`, -, `localhost`, `3306` | MySQL |
| `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`, `SECURE_SSL_REDIRECT`, `SECURE_HSTS_SECONDS` | - | Production |
| `APP_BASE_URL` | `http://localhost:8000` | Links in emails, those to pictures and videos too |
| `EMAIL_LINK_DAYS` | `90` | How many days links to pictures and videos in emails work |
| `DEFAULT_ADMIN_EMAIL` | `admin@aiintelekt.com` | Sign-in email of the default admin |
| `DEFAULT_SUPERADMIN_EMAIL` | `superadmin@aiintelekt.com` | Sign-in email of the default super admin |
| `UPLOAD_DIR` | `media/` | Screenshots and videos, and those sent as links in emails |
| `ENABLE_DJANGO_ADMIN` | `false` | Django Admin at `/admin/` |
| `PUBLIC_RELEASE_NOTES`, `THROTTLE_PUBLIC` | `false`, `60/min` | Public release notes |
| `ALLOW_REGISTRATION`, `REGISTRATION_EMAIL_DOMAINS` | `true`, `aiintelekt.com` | Self sign-up |
| `THROTTLE_LOGIN`, `THROTTLE_REGISTER`, `THROTTLE_REGISTER_CHECK`, `THROTTLE_PASSWORD_RESET`, `LOGIN_LOCKOUT_ATTEMPTS`, `LOGIN_LOCKOUT_SECONDS`, `NUM_PROXIES` | see [security](#users-roles-and-sign-in-security) | Sign-in protection |
| `CSP_ENFORCE` | `true` | Enforce the Content Security Policy |
| `EMAIL_MODE`, `MAIL_FILE_DIR`, `MAIL_FROM`, `SMTP_*` | `file`, `sent_emails` | [Email](#email) |
| `JIRA_BASE_URL`, `JIRA_CLOUD_ID`, `JIRA_EMAIL`, `JIRA_API_TOKEN` | - | Jira connection (or enter in the app) |
| `JIRA_PROJECT_KEYS` | `CS,IBP,CT,CP` | Jira projects (more can be added in the app) |
| `JIRA_BUG_ISSUE_TYPES`, `JIRA_RESOLVED_STATUSES`, `JIRA_CLOSED_STATUSES`, `JIRA_FIX_VERSION_MAP` | `Bug`, `Resolved`, `Closed,Done` | Ticket counting |
| `JIRA_SOURCE_CLIENT_FIELD` | `Source Client` | The Jira field (name or `customfield_…` id) a client's Source Client rules match |
| `BITBUCKET_WORKSPACE`, `BITBUCKET_EMAIL`, `BITBUCKET_API_TOKEN` / `BITBUCKET_ACCESS_TOKEN` | - | Bitbucket connection (or enter in the app) |
| `BITBUCKET_REPOSITORIES` | `icrm-base-framework-master,icrm-b2b-master` | Starting repositories, Bitbucket slugs or GitHub `owner/name` (more can be added in the app) |
| `ANTHROPIC_API_KEY` | - | Claude, for the AI features (or enter it in the app); without it they're hidden |
| `AI_MODEL`, `THROTTLE_AI` | `claude-opus-5-5`, `60/hour` | The Claude model, and AI requests per user |
| `THROTTLE_ASSISTANT` | `30/min` | Robot assistant questions per user (no AI) |
| `THROTTLE_CACHE_CLEAR` | `6/min` | **Clear cache & refresh** clicks per user |
| `AI_USE_LOCAL_SIGN_IN` | `false` | Local development only: `true` uses the SDK's own sign-in (`ant auth login`) when no key is set |
| `GITHUB_TOKEN`, `GITHUB_API_URL` | -, `https://api.github.com` | GitHub connection (or enter the token in the app); the URL only for GitHub Enterprise Server |
| `INTEGRATION_TIMEOUT_SECONDS`, `INTEGRATION_CACHE_SECONDS` | 15, 300 | Jira / Bitbucket request timeout and cache |
| `RELEASE_BRANCH_SYNC` | `true` | Published releases add the Jira issues committed to their release branch afterwards, by themselves (see Release Notes) |
| `AUTO_SYNC_MINUTES` | `60` | How often every product is synced by itself, without anyone opening a page: new Jira issues are added. `0` = only when a page is opened |

Secrets live only in `.env`, which is git-ignored.

---

## Environments and deployment

**Handover and expired tokens:** [`docs/HANDOVER_GUIDE.md`](docs/HANDOVER_GUIDE.md) (for the infra team: replace a token, move off
personal accounts, connect a repository, back up, update, restore; `Release_Manager_Handover_Guide.docx` is its Word copy).

**Step-by-step staging guide:** [`docs/STAGING_DEPLOYMENT.md`](docs/STAGING_DEPLOYMENT.md) (server requirements, `.env`,
database, waitress service, IIS / nginx, first sign-in, checks, updates and rollback). Claude Code follows it, with the
rules in [`CLAUDE.md`](CLAUDE.md).

| | Development | Staging / production |
|---|---|---|
| Settings | `config.settings.dev` (default in `manage.py`) | `config.settings.prod` (default in `config/wsgi.py`) |
| Server | `manage.py runserver` | `.venv\Scripts\waitress-serve --listen=127.0.0.1:8000 --max-request-body-size=62914560 config.wsgi:application`, behind IIS / nginx with https |
| DEBUG | on | off; `DJANGO_SECRET_KEY` and `APP_SECRET_KEY` required |
| Required `.env` | `DB_*` | `DB_*`, `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`, `APP_BASE_URL`, `EMAIL_MODE=smtp` and `SMTP_*` |
| Each deployment | `npm run build` | back up the database; `npm ci; npm run build` in `frontend/`; `manage.py setup` (migrations); `manage.py collectstatic`; restart waitress |

| Build | Command | Output |
|---|---|---|
| React app | `cd frontend; npm run build` | `frontend/dist/` |
| Django Admin static files (production) | `.venv\Scripts\python manage.py collectstatic` | `staticfiles/` |

---

## Testing

```powershell
.venv\Scripts\python manage.py test                         # 355 unit tests, mocked: no network, no database
.venv\Scripts\python manage.py check
.venv\Scripts\python manage.py makemigrations --check --dry-run
cd frontend; npx oxlint src; npm run build; cd ..
# Every API endpoint against the real database, in a transaction that is rolled back:
.venv\Scripts\python manage.py shell -c "exec(open('scripts/smoke_api.py', encoding='utf-8').read())"
```

The unit tests cover sign-in security, the audit export, health, email, releases, products and clients, public
links, and Jira / Bitbucket with mocked responses. The smoke script expects the imported Jira list (`jira_issue` rows);
on a database without them it stops at its "jira detail" check.

`bitbucket-pipelines.yml` runs the unit tests, `check`, the migration check, oxlint and the React build on every push
and pull request once the project is in a Bitbucket repository.

---

## Troubleshooting

| Problem | Fix |
|---|---|
| "The React app isn't built yet" | `cd frontend; npm ci; npm run build` |
| A change in the UI doesn't show | Rebuild the frontend, then hard-refresh (Ctrl+Shift+R) |
| No Product dropdown in the header | It shows when signed in and there are two or more products, or the product has clients, or you are an admin |
| A page is empty for a client | Link its repositories (Settings → Products or Bitbucket → Add / remove repositories); publish its release notes while it is selected |
| Draft from Bitbucket lists no versions | The selected product's repositories have no `release/<project>_release_<version>_<date>` branches |
| Jira / Bitbucket "not configured" | Settings → Integrations → Jira and Bitbucket connection, then Refresh and test connections |
| Public link says the notes aren't available | `PUBLIC_RELEASE_NOTES=true` and restart; or the link was replaced with **New link**: copy the current one |
| A migration fails with "Unknown table 'check_constraints'" | MySQL 5.5 can't run that automatic change: write it as plain SQL (see [Database](#database)) |
| Port 8000 in use | `runserver 8001` |
| No robot, no **✦ Ask** button | An admin turned it off: Settings → Menu → Robot assistant |
| No **Write with AI** buttons | Enter the Anthropic API key in Settings → Integrations (or `ANTHROPIC_API_KEY` in `.env` and restart), then reload the page |
| AI says the key is wrong, or "too many requests" | Check the key at platform.claude.com; the per-user limit is `THROTTLE_AI` (60/hour) |
| A Jira issue in a GitHub draft that isn't part of it | Its key is on a commit's first line; for GitHub only first-line keys count |
| `ModuleNotFoundError: anthropic` | `.venv\Scripts\pip install -r requirements.txt`, then restart |
| "Loading…" stays on a page | The browser has an old build: hard-refresh (Ctrl+Shift+R) |

---

## History

This app replaced `python-backend` (FastAPI) and `my-react-app`; both folders have been deleted. It still works on
that app's database (`react_database`) as it is, and keeps its password and token formats. Verified during that
migration (2026-09-30) against the real data: every admin page loads, 41/41 API checks, 16/16 browser checks.
Products, clients and per-client public links were added on 2026-10-23. On 2026-12-18: turning menu pages off, client
Jira rules (whole projects, Source Client values, single issues), clients using their product's repositories, the branch
picker, saved email addresses and messages, the AI assistant and writing help (Claude), and pages loaded on demand;
then email attachments, client-only Dashboard counts and panels, Clear cache & refresh, **All Jira tickets**, and the
robot assistant (answers from the app's data without AI).
