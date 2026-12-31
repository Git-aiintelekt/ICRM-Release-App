# Release Manager: user guide

How the whole system works, from a commit on a release branch to release notes in a client's inbox, page by page,
with screenshots. For installing and running the server see [STAGING_DEPLOYMENT.md](STAGING_DEPLOYMENT.md); for the
technical reference, the [README](../README.md).

> The screenshots show made-up sample data.

---

## Contents

1. [What Release Manager does](#1-what-release-manager-does)
2. [The release process from start to finish](#2-the-release-process-from-start-to-finish)
3. [Who can do what](#3-who-can-do-what)
4. [Signing in](#4-signing-in)
5. [The menu: product, client, search, Ask](#5-the-menu-product-client-search-ask)
6. [Release Notes](#6-release-notes)
7. [Dashboard](#7-dashboard)
8. [Jira Tickets](#8-jira-tickets)
9. [Repositories](#9-repositories)
10. [Commits & Pull Requests](#10-commits--pull-requests)
11. [Import / Export: creating release notes](#11-import--export-creating-release-notes)
12. [Emailing release notes to a client](#12-emailing-release-notes-to-a-client)
13. [The public link for clients](#13-the-public-link-for-clients)
14. [The robot assistant](#14-the-robot-assistant)
15. [Settings (super admins)](#15-settings-super-admins)
16. [On a phone](#16-on-a-phone)
17. [Questions and problems](#17-questions-and-problems)

---

## 1. What Release Manager does

Release Manager keeps the **release notes** of every product (C360, IUC, Sales Audit, …) and of each **client** of a
product (e.g. C360 – Citi), and builds them from the work that was actually shipped:

- **Jira** says *what* each change is (title, description, type, status).
- **Bitbucket or GitHub** says *which* changes went into a release: the Jira keys (e.g. `CT-532`) in the commits on
  the release branch (e.g. `release/icrm_release_10_9_0_18122025`).
- The app turns those into a version's release notes (**New**, **Improved**, **Fixed**, **Security**), shows live
  Jira counts for each release, and shares the notes with clients by **e-mail** or a **public link**.

| Word | Meaning |
|---|---|
| **Product** | C360, IUC, Sales Audit, … |
| **Client** | A customer of a product with its own release notes, e.g. C360 – Citi. **Shared (all clients)** is the product itself. |
| **Version** | One release, e.g. 10.9.0: released or **Coming soon**, with its changes. |
| **Latest** | The released version with the highest number. |
| **Release branch** | `release/<project>_release_<version>_<date>`, with each project's own name, e.g. `release/cstore_release_1_0_0_30122026` or `release/icrm_release_10_9_0_18122025`: version 10.9.0, 18 December 2025 ([section 11](#release-branch-names-and-dates)). |
| **Jira key** | The ticket's ID, e.g. `CS-6809`. Written at the start of a commit message, it links the commit to the ticket. |

## 2. The release process from start to finish

```
 Developers                     Release Manager (admin)                    Clients
 ───────────                    ───────────────────────                    ───────
 1. Commit with the Jira key    3. Draft release notes from the branch
    "CT-532: Loyalty fix"          (Import / Export)
 2. Merge into the release      4. Review, publish, approve                6. Receive the e-mail,
    branch                      5. E-mail them / share the public link        or open the public link
                                ── afterwards ──
                                · New commits on the branch are added automatically
                                · Dashboard and Jira Tickets show live status
```

1. **Developers write the Jira key first in the commit message**, e.g. `CT-532: Loyalty enrollment fix`, and merge
   into the release branch. (For GitHub repositories, only the first line of the message is read.)
2. **An admin creates the version:** **Import / Export → Draft from a release branch → Draft release notes**. The app
   reads the branch's commits that aren't on the previous version's branch, looks up each Jira key and fills in the
   changes.
3. **Review and publish:** every field can be edited before **Publish**. Nothing is saved until then.
4. **Approve** (super admins): each change starts as a **Draft**. **Approve** the ones to send and to show on
   the public page, or **Approve all**.
5. **Keep it up to date:** issues committed to the release branch later are **added automatically** the next time
   the release notes are viewed. The **Dashboard** and **Jira Tickets** show each ticket's live Jira status.
6. **Share:** **Email / download** on the version (with saved To / Cc addresses, a message and attachments), or the
   client's **public link** (no sign-in, no Jira numbers).
7. **Clients** read the notes in their mail or on their public page.

For a **client** (e.g. Citi), pick it in the menu first: everything you draft, publish, count and send is then
that client's. A client that shares the product's release branch can have **Jira rules** (e.g. only project CT), so
its notes and counts keep only its own tickets.

## 3. Who can do what

| Role | Can |
|---|---|
| **Everyone signed in** | Read the release notes of the products and clients assigned to them, search, use the robot assistant. |
| **Jira viewer** (`JIRA_VIEWER`) | Also: Dashboard, Jira Tickets, Repositories, Commits & Pull Requests, Jira numbers in the notes. |
| **Admin** (`RELEASE_ADMIN`) | Also: create, edit, delete, publish and e-mail changes of release notes; open the menus and Settings tabs a super admin chose for them (usually every menu, the audit log, Menu, Email logos and Server settings). Not: approving changes, deleting a whole version. |
| **Super admin** (`FULLADMIN`) | Everything, also settings, users, products and clients, integrations, menu, audit log and deleting versions. |
| **Clients (no account)** | Only their public link: the approved changes of their own release notes, without Jira numbers. |

**Users and Jira viewers see only the products and clients assigned to them**, and nothing until a super admin assigns
some ([section 15](#who-sees-what)).

Super admins give roles in **Settings → Users & access**. Pages an admin turned off (Settings → Menu) are hidden for everyone.

## 4. Signing in

![Sign-in page](images/user-guide/01-sign-in.png)

- Sign in with your **e-mail** and **password**. The eye shows the password as you type.
- **Forgot password?** e-mails a link (valid for 30 minutes, usable once).
- **Create one:** self sign-up, for company e-mail addresses only. Enter your e-mail and click **Send code**, type the
  6-digit code from the e-mail (valid for 10 minutes), then choose a password. A new account sees no
  release notes until a super admin assigns products or clients to it.
- After 5 wrong passwords the account is locked for 15 minutes.
- The first sign-in of a default login (superadmin or admin) asks for a new password before anything else.

## 5. The menu: product, client, search, Ask

![Release Notes page with the menu](images/user-guide/02-release-notes.png)

- **Product** and **Client**: what every page is about. **Shared (all clients)** is the product itself. The browser
  remembers the choice. Super admins get a **+** to add a product or client.
- **Search**: type a word or a Jira ID and press Enter: Release Notes opens filtered by it.
- **✦ Ask**: opens the robot assistant ([section 14](#14-the-robot-assistant)).
- **Pages:** the list in the menu; the logo opens Release Notes. **Sign out** is under your name at the top of the menu.
- **Collapse:** the arrow at the top of the menu makes it a narrow strip of icons, so the page gets more room. Click it
  again to open it. The strip keeps the product or client name and **+** (both open the menu), the red sensitive number and
  the public link button. On small screens the menu is a bar at the top; **☰** opens the list of pages.

## 6. Release Notes

The home page (picture above): the release notes of the selected product or client.

- **▸ Release notes** at the top: click it to open the section with the search, the filters, **Versions** and **At a
  glance**; click again to hide it. Every page has such a line, with its description and totals.
- **Versions** and **At a glance** buttons: click to open or close the panels at the sides. Closed, the notes use the full
  width. The browser remembers your choice.
- **Versions** (left panel): newest first, with a colour bar of their changes; **By Jira project** below it.
- **Search changes or Jira ID**, and chips to show only **New**, **Improved**, **Fixed** or **Security**.
- **Each version:** Latest / Coming soon badge, date, summary, highlights, the changes by category (Jira numbers link
  to Jira), known issues, upgrade notes, screenshots.
- **At a glance** (right panel, wide screens): the version you're reading and its counts.

**Admins** also have:

| Button | Does |
|---|---|
| **Create release notes** | Opens Import / Export. |
| **Refresh** | Adds the newest commits and tickets of the published release branches now, as drafts, and says how many. |
| **Copy public link** | Copies this product's or client's public page address. |
| **Edit release** | Change date, status (released / coming soon), summary, highlights, known issues, upgrade notes; add a change or changes from CSV; add screenshots or videos; **Delete version**. |
| **Edit** / **Delete** next to a change | Change or remove that one change. A deleted change is never added back automatically. |
| **Approve** / **Move to draft** next to a change | Super admins only. Every change starts as a **Draft**. Only **Approved** ones show on the public page and go into the Word document you download or email. |
| **Files changed** next to a change with a Jira number | Lists the files changed for that Jira in this version, from its Bitbucket and GitHub commits. Click a file to see its lines of code before and after, side by side. It can be downloaded as a Word document: the list of files, or the files with code (for developers). Needs the Commits & Pull Requests page. |
| **Approve all** (next to Email / download) | Super admins only. Approves every draft of the version at once. |
| **Sensitive info** (red button in the menu) | Changes hidden because their text may hold a password, server address or customer details. Click it to check them: **Edit text** to remove it, or **It's safe, show it**. **Open in new page** shows them one by one, with **Previous** / **Next** and **Back to Release Notes**. "This Jira has more lines" means the text was cut at 2,000 characters: open the Jira for the rest. |
| **Email / download** | Opens in a new browser tab: send the notes to a client, or download them ([section 12](#12-emailing-release-notes-to-a-client)). |

## 7. Dashboard

![Dashboard](images/user-guide/03-dashboard.png)

Live Jira status of each published release branch (Jira viewers and admins).

- **Release:** pick a version; the cards show its **total tickets**, **open**, **resolved / closed**, **bugs** and
  **resolved bugs**.
- **What these count:** only tickets named in commits on that release branch. A ticket open in Jira that no commit
  names (e.g. work for the next version) is not counted; **See every open ticket in Jira Tickets →** lists those.
- **Open tickets:** the first 5, with **View all N open tickets →** to Jira Tickets.
- **By status**, **By issue type**, **By Jira project:** the release's tickets in bars.
- **Release progress** and **Bug fixes** (the last two lines): how much of the release is finished, in words and percent.
- **Published release branches:** every release in one table.
- **Clear cache & refresh:** counts are kept for 5 minutes; after changing a ticket in Jira, click it to see the
  change at once.

With a **client** picked, only that client's tickets are counted, by its Jira rules:

![Dashboard for a client](images/user-guide/04-dashboard-client.png)

## 8. Jira Tickets

![Jira Tickets](images/user-guide/05-jira-tickets.png)

Live tickets from Jira, with filters: **Search** (key or text), **Status category** (open, resolved, closed, bugs),
**Issue type**, **Status**, **Release version**, **Created** dates.

- **Release version:** one release's tickets (those in its release notes), or **All Jira tickets (any release)**:
  everything in the Jira projects, committed or not. For a client, "all" means the tickets its Jira rules match.
- **Files changed** (admins, with a release version chosen): the files changed for that Jira, with the lines before and after.
- **Clear cache & refresh** reads Jira again.
- The **Imported** tab lists Jira issues from uploaded files.

## 9. Repositories

![Repositories](images/user-guide/06-repositories.png)

The Bitbucket and GitHub repositories linked to the selected product or client, and their release branches with the
last commit. **Add / remove repositories** and **Add / remove branches** (super admins) choose what the pages show.
**Hiding a version:** removing its release branch takes it out of all the product's repositories at once (the app asks
first) and hides the version on every page and on the public page; Import / Export shows it as not published. Nothing
is deleted: add the branch back to show the version again, with its notes. Products that share a repository share its
branches too.

## 10. Commits & Pull Requests

![Commits & Pull Requests](images/user-guide/07-commits.png)

Recent commits of a repository and branch, with the **live Jira status** of every key in the message, and the
**Pull requests** tab (open, merged, declined). Use it to check that a fix really went into the release branch.
A commit does not by itself mean the ticket is done: the Jira status says that.

## 11. Import / Export: creating release notes

![Import / Export](images/user-guide/08-import-export.png)

Check the product or client in the menu first: the review says where it **publishes to**.

### From the release branch (usual way)

1. **Draft from a release branch → Version:** pick the version (the app lists the release branches it found and
   which earlier branch it compares with).
2. **Draft release notes.** The app reads the commits, looks up their Jira issues and fills the review screen:
   each issue becomes a change with its Jira summary and description: Bug → **Fixed**, Story / Epic / feature →
   **New**, Security (type or label) → **Security**; a Task is placed by its wording ("Fix …" → Fixed, "Add new …" →
   New, otherwise Improved).
3. **Review:** edit the version, date, status, summary, highlights, known issues, upgrade notes and each change;
   remove what shouldn't be there; add screenshots.
4. **Publish.** The version appears on Release Notes, with every change as a **Draft**: a super admin approves them there before you
   download or e-mail the notes, or share the public link.

A version that already exists is refused: edit it on Release Notes, or delete it and draft again.
**Or pick the branch yourself** drafts from any branch (e.g. a client's own branch or a hotfix).

### Release branch names and dates

| Branch name | What the app does |
|---|---|
| `release/icrm_release_10_9_0_18122025` | A release branch: listed as version 10.9.0, counted on the Dashboard, new tickets added automatically once published. |
| `release/cstore_release_1_0_0_30122026` | The same for another project: any name of letters, digits and `-`. |
| `icrm_release_10_9_0_18122025` (no `release/`) | Not listed as a version. Used only to compare with the next version; draft from it with **Or pick the branch yourself**. |
| `icrm_release_10_9_0_18122025_bkp1` or any other name | Not a release branch. Can be picked by hand too. |

- **The date is the end of the branch name**, read as day, month, year: `18122025` is 18 December 2025, `140924` is
  14 September 2024. It is not taken from Git, Bitbucket or Jira.
- It fills in the **Release date** of the draft. Change it before **Publish**, or later with **Edit release**, if the
  release went live on another day. The published date no longer follows the branch.
- A date that doesn't exist (`32132025`) is left empty. Don't write the month first: `10082025` is read as 10 August.
- Versions are ordered by their number, not by this date.

### Adding changes from a CSV file

On Release Notes: **Edit release → Add changes from CSV**. **CSV format** beside it has a sample to download.

| Column | What to write |
|---|---|
| **Title** | Required. What changed. |
| **Category** | New, Improved, Fixed or Security. Empty: guessed from the title. |
| **Jira ID** | e.g. CT-401. Optional. |
| **Description** | Optional, up to 2,000 characters. |

The first row holds the column names; then one change per row. In Excel, save as **CSV UTF-8**. The changes arrive as
**Drafts**; a file with a Version column must be for the same version.

### Export

Lower on the page: the selected product's release notes as **JSON** or **CSV**.

## 12. Emailing release notes to a client

![Email / download](images/user-guide/13-email.png)

On Release Notes, the version → **Email / download** (admins). It opens in a new tab; **Back to Release Notes** is at the top.

| Field | How it works |
|---|---|
| **To**, **Cc** | Pick from the client's **saved addresses** (the **+** opens them: add several, remove), or type any address and press Enter. Each product or client has its own list. |
| **Logo** | The **+** opens your logos: click one to show it at the top of this email, or add and remove logos (PNG, JPG or GIF, up to 1 MB; shared by all products). Then choose its **Position**: Left, Center or Right. The **×** beside it takes it off. |
| **Message** | The text of the email; nothing is added to it. The **+** opens **saved messages** (shared by all products): use, add, edit, delete. |
| **Attachments** | **Attach release notes** adds the approved changes as a Word document. **Attach files** adds up to 10 of your own files: documents (pdf, Word, Excel, PowerPoint, CSV, text, zip) 10 MB together, pictures up to 10 MB each, videos up to 25 MB each. Videos, and pictures that don't fit in 10 MB together, are sent as links. **Attach code changes** adds the files changed for the Jira issues you choose, as one Word document: only the list of files, or with their source code (for developers). Possible passwords and keys are shown as **[hidden]**, but the check can miss some: read the document before it goes to a client. Nothing is attached unless you attach it. |
| **Preview email** | Shows the email exactly as it will be sent: From, To, Cc, subject, message, and what you attached, with the text of the release notes document if you attached it. **Back to edit** to change something, or **Send**. Nothing is sent before that. |
| **Download Word document** | Downloads the release notes document: the approved changes with their screenshots. A video is a **▶ Watch the video** link under its change: it opens in the browser without signing in, until the date beside it. |

![Preview email](images/user-guide/15-email-preview.png)

The notes sent are exactly the selected client's version. Every e-mail is recorded in the audit log.

## 13. The public link for clients

Each product and client has its own address, `…/public/release-notes/<key>`:

- Opens **without sign-in**, shows the **approved** changes of that product or client, **without Jira numbers**. A version
  appears once at least one of its changes is approved.
- One client's link never shows another client's notes.
- The page has a search box, the latest version and the robot (**✦ Ask**), which answers from those release notes only.
  Click **Release notes** at the top to hide or show the title section and filters.
- **Copy public link** on Release Notes, or **Settings → Products → Copy**. **New link** replaces it; the old one
  stops working (use it if a link was sent to the wrong person).

## 14. The robot assistant

![Robot assistant](images/user-guide/11-robot-chat.png)

A small robot stands in the bottom left corner of every page. **Click it** (or **✦ Ask**) to chat.
It answers from this app's data about the selected product or client (no internet, no AI service):

| Ask | Answer |
|---|---|
| `CT-532` | Its Jira status, and which version's notes have it |
| What's new in 10.9.0? | Changes by category and the new features |
| Open tickets / Bugs in 10.9.0 | Counts and open tickets, with links |
| Security fixes / New features | The list |
| Compare 10.8.5 and 10.9.0 | Changes and tickets of each |
| Versions | Every version |
| find export | Changes that mention the words |

Click the suggestion buttons instead of typing. Anything outside the app gets "I answer from this app's data". Jira
answers only for Jira viewers and admins.

- **Hide robot** (in the chat) puts it away for you; **✦ Ask** still opens the chat, where **Show robot** brings it back.
- An admin turns it off for everyone in **Settings → Menu → Robot assistant**.

## 15. Settings (super admins)

| Tab | What it's for |
|---|---|
| **Users & access** | Choose the role (super admin, admin, Jira viewer or user); choose which products, clients and Jira projects a user or Jira viewer sees, and which menus and Settings tabs an admin opens; enable or disable an account (accounts are never deleted). |
| **Audit log** | Who signed in, published, edited, deleted, e-mailed or changed settings, and when. Download as CSV. For admins too. |
| **Products** | Products and clients, their repositories, public links, and each client's Jira rules. |
| **Integrations** | Jira, Bitbucket and GitHub connection (tokens shown masked), **Refresh and test connections**, and what the screens show (branches, Jira projects, Jira fix versions). |
| **Menu** | Turn pages and the robot on or off for everyone. For admins too. |
| **Email logos** | The logos for release notes emails: **Choose a picture**, name it, **Save logo**; **Remove** takes one away. Shared by all products. For admins too. |
| **Server settings** | The settings kept on the server, with the value in use and what each does. Read only; passwords and tokens are never shown. For admins too. |

### Who sees what

![Settings → Users & access → Configure](images/user-guide/14-user-access.png)

For an admin, **Configure** lists the menus and Settings tabs: tick what this admin needs, then **Save access**. The admin sees it after refreshing the page. With Users & access an admin manages users and Jira viewers, never admins; Integrations leaves out the connection keys. Super admins always have everything.

For a user or Jira viewer, click **Configure** under **Can see**:

- **Tick a product or client**, or **All products and clients** (today's; tick ones added later too).
- **Jira projects:** choose **All** or only some, e.g. **CT** in the Citi row: only CT changes and tickets show. Clicking
  a project ticks its row too; clicking off the last one goes back to **All**.
- **What they will see** says the result of each row. Then **Save access**.
- **Shared (all clients)** under a product is every client's changes. For someone who may see only Citi and Rona, tick
  those two and leave **Shared** unticked: their menu then lists only Citi and Rona.
- A project that isn't listed is added in **Integrations → Jira projects**.

### Jira fix versions (optional)

**Integrations → Jira fix versions** limits the **Jira Tickets** page to tickets with those fix versions in Jira, for
everyone and every product and client. Empty (**All fix versions**) is the usual setting: a release's tickets come from
its release branch, not from the fix version. It doesn't change the Dashboard or the release notes.

### Products and clients

![Settings → Products](images/user-guide/09-settings-products.png)

1. **New product:** type a name → **Add**.
2. **A client:** pick the product in the menu → **+** beside Client (or the product's card).
3. **Repositories:** on the card, type a Bitbucket repository (`icrm-base-framework-master`) or a GitHub one
   (`owner/name`) → **Add repository**. For another GitHub account, first connect it on **Settings → Integrations → GitHub accounts**. Without its own, a client uses the product's (**Shared**).
4. **Which Jira issues are the client's** (if it shares the product's branch): whole Jira projects (e.g. CT),
   **Source Client** values, or single issues. Without rules, every issue on the branch is the client's.
   A ticket added under **Single issues** belongs to that client and leaves the product's other clients: with the whole project CS on PB, add Citi's two CS tickets to Citi, and PB gets the rest. If both need it, add it to both.
   For many tickets, use **Import from Excel**: download the sample, fill its **Jira ID** column, one ID per row. Each ID is checked in Jira; the ones found are added, and the others are listed with their row and the reason.

### Menu

![Settings → Menu](images/user-guide/10-settings-menu.png)

Switch off pages nobody uses; they disappear from the menu for everyone. Release Notes and Settings always stay on.

## 16. On a phone

![Phone view](images/user-guide/12-mobile.png)

The app works on phones: the menu opens from **☰** at the top, the product and client pickers are below it, and the robot
stands in the corner.

## 17. Questions and problems

| Question | Answer |
|---|---|
| A ticket is open in Jira but not on the Dashboard. | No commit on that release branch names it (e.g. it is for the next version), or the selected client's rules leave it out. See **Jira Tickets → All Jira tickets**. |
| I changed a ticket in Jira and the page still shows the old status. | **Clear cache & refresh** (Dashboard, Jira Tickets). Otherwise it updates within 5 minutes. |
| A new commit isn't in the release notes yet. | An admin clicks **Refresh** on Release Notes. Otherwise it is added automatically when the release notes are viewed (at most every 5 minutes) and shows on the next view. In Bitbucket the commit needs a Jira key. |
| A client sees another client's ticket. | Add Jira rules to the client (Settings → Products → the client's card). |
| "No product or client is assigned to your account yet." | A super admin has to choose what you see: Settings → Users & access → Can see → Configure. |
| A page or the robot is missing. | An admin turned it off (Settings → Menu), or it isn't turned on for your account (Settings → Users & access). |
| "Incorrect email or password". | Check the e-mail; after 5 tries wait 15 minutes; use **Forgot password?**, or ask an admin. |
| Jira or Bitbucket "not connected". | A super admin: Settings → Integrations → **Refresh and test connections**; a token may have expired. |
| Publishing says the version exists. | Edit it on Release Notes, or delete it there and publish again. |
