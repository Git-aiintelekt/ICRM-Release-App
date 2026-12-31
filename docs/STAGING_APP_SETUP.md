# Release Manager on staging: connecting Jira and Bitbucket, and the app's setup

Steps for the Release Manager admin, done in the app after signing in to staging as an admin. The server side
(containers, backups, updates) is in [STAGING_INTEGRATIONS_INFRA.md](STAGING_INTEGRATIONS_INFRA.md).

**Never write a password or token in this file.** Tokens go only into the app's form, where they are stored encrypted.

---

## 1. Connect Jira and Bitbucket

Go to **Settings → Integrations → connection form**.

| Field | Value |
|---|---|
| Jira site URL | `https://groupfio.atlassian.net` |
| Jira account email | The Atlassian account email the token belongs to |
| Jira API token | A token for that account |
| Bitbucket workspace | `abycjohn` (the same as the local app) |
| Bitbucket account email | The same Atlassian email |
| Bitbucket API token | A Bitbucket API token for that account, with read access to repositories and pull requests |
| Anthropic API key | Leave empty: the robot assistant works without it |

**GitHub repositories** (as Rona uses): below the form, under **GitHub accounts**, enter a repository's address and its
token → **Connect**. One token per GitHub organisation or person.

**Where to get the tokens:**

- **Jira API token:** https://id.atlassian.com/manage-profile/security/api-tokens → **Create API token**.
- **Bitbucket API token:** the same page → **Create API token with scopes** → **Bitbucket** → read access to
  repositories and pull requests.
- **GitHub token:** GitHub → Settings → Developer settings → **Fine-grained tokens** → only the release repositories,
  read-only **Contents**, **Metadata** and **Pull requests**.

Then click **Save connection settings** → **Refresh and test connections**. Jira and Bitbucket (and GitHub, if set)
must show **Connected**. If one fails, the message names the cause (wrong token, no access to a project or repository).

## 2. Products and clients

**Settings → Products.** Add each product, then its clients.

| Product | Clients |
|---|---|
| _(fill in)_ | _(fill in)_ |
| | |
| | |

## 3. Repositories

**Settings → Products**, on each product's or client's card: its repositories. A client without its own uses its
product's (**Shared (all clients)**). GitHub repositories are written `owner/name`.

| Product or client | Repositories |
|---|---|
| _(fill in)_ | _(fill in)_ |
| | |
| | |

## 4. Release branches and Jira projects

**Settings → Integrations → What the screens show**, with the product picked in the menu.

| Product or client | Release branches | Jira projects |
|---|---|---|
| _(fill in)_ | _(fill in, e.g. `release/icrm_release_10_9_0_18122025`)_ | _(fill in)_ |
| | | |
| | | |

## 5. Client Jira rules

Pick the client in the menu; on its card add the Jira issues that belong to it: whole projects, **Source Client**
values, or single issues.

| Client | Jira projects | Source Client values | Single issues |
|---|---|---|---|
| _(fill in, e.g. C360 – Citi)_ | _(e.g. CT)_ | | |
| | | | |

## 6. Users, menu and robot

- **Settings → Users & access:** who is super admin (`FULLADMIN`), who is admin (`RELEASE_ADMIN`, release notes only) and who may see Jira (`JIRA_VIEWER`).
- **Can see → Configure** (users and Jira viewers): the products and clients each one sees, and only some Jira projects if
  needed. Until this is done they see nothing.
- **Settings → Menu:** pages not needed, and the **Robot assistant** switch.

| Person (email) | Admin | Jira viewer | Can see (products, clients, Jira projects) |
|---|---|---|---|
| _(fill in)_ | | | _(e.g. C360 – Citi: CT)_ |
| | | | |

## 7. Check

| Page | Expected |
|---|---|
| Settings → Integrations → Refresh and test connections | Jira and Bitbucket **Connected** |
| Dashboard | Each release branch's ticket counts and panels |
| Jira Tickets | The release's tickets; **All Jira tickets** lists the rest |
| Repositories, Commits & Pull Requests | The repositories and their commits |
| The robot → "Open tickets" | The latest release's counts |

**Release notes:** staging's database starts without versions. Publish them from drafts on staging, or export them
from the local app (**Import / Export**) and import them on staging.
