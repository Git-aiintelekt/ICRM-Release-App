# Release Manager on staging: integrations and accounts (for the infra team)

What the infra team needs to run Release Manager on the staging server: the containers, the service accounts and
tokens it needs, where to enter them, and the routine commands (password reset, backup, update). Read this before
changing anything on the server.

The app itself is described in the [README](../README.md); a first installation in
[STAGING_DEPLOYMENT.md](STAGING_DEPLOYMENT.md).

**Never put a password or token in this file, a chat, an email or a ticket.** Tokens are entered only in the app's
form (Settings → Integrations), where they are stored encrypted.

---

## 1. What runs where

| Container | Image | Port | Notes |
|---|---|---|---|
| `release-manager-app-1` | `release-manager:staging` | `127.0.0.1:8610` → `8000` | waitress, `config.settings.prod`, one process. nginx sends the staging web address here. |
| `release-manager-db-1` | `mysql:5.5` | `3306`, Docker network only | Database `release_manager`. Reachable only from the app container. |

- **Users, passwords, tokens and release notes live in `release_manager`**, not in anyone's local copy. A password
  that works on a developer's computer does not work on staging.
- **Uploaded files** (screenshots, Word files) live in the folder `UPLOAD_DIR` points to; back it up with the database.
- **Never change `APP_SECRET_KEY`** in the app's environment once set: every sign-in ends and the saved Jira /
  Bitbucket / GitHub tokens can no longer be read (they must then be entered again).
- **Run one app process only**: sign-in lockouts and rate limits are kept in memory.

## 2. Service accounts to create

Use **service (team) accounts**, not a person's own account, so the app keeps working when people change roles.
Each needs **read access only**.

| For | Account | Access needed |
|---|---|---|
| **Jira** (`groupfio.atlassian.net`) | An Atlassian account, e.g. a `release-manager@…` team mailbox | **Browse** the Jira projects the app shows (CS, IBP, CT, CP, and any added later). |
| **Bitbucket** (workspace `abycjohn`) | The same Atlassian account, a member of the workspace | **Read** on the release repositories (C360, IUC, PB). |
| **GitHub** (only if GitHub repositories are used, e.g. `Git-aiintelekt/ICRM-Release-App`) | A GitHub machine user or the organization | **Read** on those repositories. |
| **Anthropic** (optional) | An Anthropic Console account with billing | Only for the "Write with AI" buttons. The robot assistant works without it. |

### Tokens

| Token | Where to create | Settings |
|---|---|---|
| **Jira API token** | https://id.atlassian.com/manage-profile/security/api-tokens → **Create API token**, signed in as the Jira service account | Name: `release-manager-staging`. Pick the longest expiry allowed and note the date. |
| **Bitbucket API token** | Same page → **Create API token with scopes** → app **Bitbucket** | Read scopes for **repositories** and **pull requests** (e.g. `read:repository:bitbucket`, `read:pullrequest:bitbucket`), plus read on the user/workspace if offered. Alternative: a workspace or repository **access token** with read on repositories and pull requests. |
| **GitHub token** | GitHub → Settings → Developer settings → **Fine-grained tokens** | Repository access: only the release repositories. Permissions: **Contents**, **Metadata**, **Pull requests**, all read-only. (A classic token with `repo` also works.) |
| **Anthropic API key** (optional) | https://platform.claude.com → **API keys** | Name: `release-manager-staging`. |

Record **which account owns each token and when it expires** in the team's password manager, not here.

## 3. Enter them in the app

1. Sign in to staging as an admin.
2. Go to **Settings → Integrations → connection form** and fill in:

   | Field | Value |
   |---|---|
   | Jira site URL | `https://groupfio.atlassian.net` |
   | Jira account email | The Jira service account's email |
   | Jira API token | Its token |
   | Bitbucket workspace | `abycjohn` |
   | Bitbucket account email | The Bitbucket service account's email (with an API token) |
   | Bitbucket API token **or** Bitbucket access token | Either one |
   | Anthropic API key (AI) | Optional |

   For GitHub repositories: under **GitHub accounts** below the form, a repository's address and its token → **Connect**.

3. Click **Save connection settings**, then **Refresh and test connections**. Jira and Bitbucket (and GitHub, if set)
   must show **Connected**. An error names the cause (wrong token, no access to a project or repository).
4. A saved token shows as `••••••••` plus its last 4 characters. **Edit** replaces it and **Remove** deletes it. The
   **eye** shows it for 30 seconds after re-entering your own password; that view is recorded in the Audit log.

### Replacing a developer's tokens with the team's

At first a developer may have entered their own tokens. To switch:

1. Create the service accounts and tokens (section 2).
2. In **Settings → Integrations**, click **Edit** on each field, enter the team's value and **Save**.
3. **Refresh and test connections**: everything must show **Connected**.
4. Tell the developer, so they can revoke their personal tokens at id.atlassian.com / GitHub.

### When a token expires or is revoked

Jira or Bitbucket pages show "not connected" or an authorisation error, and the Dashboard shows no counts. Create a new
token for the same service account and enter it with **Edit** (section 3). Nothing else changes.

## 4. What else is set in the app (not secrets)

Done once by an admin; kept in the database:

- **Settings → Products:** C360, IUC and Sales Audit, their clients (C360 – PB, C360 – Rona, C360 – Citi, IUC – PB) and
  each one's repositories.
- **Settings → Integrations → What the screens show:** release branches per product (e.g.
  `release/icrm_release_10_9_0_18122025`), Jira projects.
- **Client Jira rules** (on each client's card): e.g. C360 – Citi keeps only Jira project **CT**.
- **Settings → Menu:** pages turned off, and the **Robot assistant** switch.
- **Settings → Users & access:** who is super admin (`FULLADMIN`), who is admin (`RELEASE_ADMIN`, release notes only) and who may see Jira (`JIRA_VIEWER`).

## 5. Routine commands (on the staging server)

### Check the app's database and accounts (prints no passwords)

```bash
sudo docker exec -it release-manager-app-1 python manage.py shell -c "
from django.conf import settings
from accounts.models import AppUser
d = settings.DATABASES['default']; print('Database:', d['NAME'], 'on', d.get('HOST'))
for u in AppUser.objects.all().order_by('id'):
    print(u.id, u.email, 'enabled' if u.is_active else 'DISABLED', 'admin' if u.is_admin else '-')
"
```

### Reset a user's password (typed at a hidden prompt, never on the command line)

Passwords are stored as one-way hashes: they can be **reset**, never read back.

```bash
sudo docker exec -it release-manager-app-1 python manage.py shell -c "
import getpass
from accounts.models import AppUser
u = AppUser.objects.get(email='admin@aiintelekt.com')
p = getpass.getpass('New password: ')
assert p == getpass.getpass('Again: '), 'Passwords differ'
u.set_password(p); u.is_active = True; u.save()
print('Password set for', u.email)
"
sudo docker restart release-manager-app-1   # also clears a sign-in lock after 5 wrong tries
```

Signed-in admins can also reset other users from **Settings → Users & access**, or users can use **Forgot password**
if email is set up.

### Back up (before every update)

```bash
# Database (asks for the MySQL root password set for the db container)
sudo docker exec -i release-manager-db-1 mysqldump -u root -p --single-transaction release_manager \
  > ~/backups/release_manager_$(date +%Y%m%d_%H%M).sql
# Uploaded files: copy the folder UPLOAD_DIR points to (see the app container's environment / volumes)
```

### Update to new code

The image does not change when code is pushed to GitHub: it must be rebuilt.

1. The change is merged into `main` on GitHub (`Git-aiintelekt/ICRM-Release-App`).
2. **Back up** (above).
3. Get the new code into the build folder (`git pull`) and rebuild the image the way it was first built, e.g.
   `docker compose up -d --build` in the folder with the `docker-compose.yml`. The frontend is built into the image
   (`npm run build`).
4. Run the database changes: `sudo docker exec -it release-manager-app-1 python manage.py setup` (creates missing
   tables and runs migrations; safe to run again).
5. Check: `curl http://127.0.0.1:8610/api/health` → `{"status":"ok","database":"ok"}`; sign in;
   **Settings → Integrations → Refresh and test connections**.

On MySQL 5.5 some automatic schema changes fail; the app's migrations already handle that. Don't edit tables by hand.

### Logs

```bash
sudo docker logs --tail 200 release-manager-app-1
```

## 6. Checklist for handover

- [ ] Jira, Bitbucket (and GitHub) service accounts created, with read access only
- [ ] Tokens created, owner and expiry recorded in the password manager
- [ ] Tokens entered in **Settings → Integrations**; all **Connected**
- [ ] Developer's personal tokens replaced and revoked
- [ ] At least two admins in **Settings → Users & access** (so one can reset the other)
- [ ] Daily backup of the `release_manager` database and the `UPLOAD_DIR` folder
- [ ] Who to call when a token expires is written down
