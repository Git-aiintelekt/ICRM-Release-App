# Release Manager: handover guide for the infra team

How to keep Release Manager running without the developer who set it up: moving it off personal accounts, replacing an
expired token, connecting a new GitHub repository, managing users, and backup, update and restore.

**Never write a password or token in this file, an email, a chat or a ticket.** Keep them in the team's password manager.

| I need to… | Go to |
|---|---|
| Prepare before a person's account is deleted | [Section 2](#2-before-a-persons-account-is-deleted) |
| Fix a connection: a token expired | [Section 3](#3-when-a-token-expires) |
| Create a new token | [Section 4](#4-how-to-create-each-token) |
| Connect a new GitHub repository or product | [Section 5](#5-connect-a-new-github-repository) |
| Add or remove a person, reset a password | [Section 6](#6-people-and-passwords) |
| Back up, update, restart or move the server | [Section 7](#7-the-server) |

## 1. What the app depends on

| Part | Where it is set | What stops if it fails |
|---|---|---|
| Jira account (email + API token) | Settings → Integrations → Jira and Bitbucket connection, or `.env` | Jira tickets, Dashboard counts, new drafts with Jira details |
| Bitbucket account (email + API token) | The same place | Repositories, commits, drafts from Bitbucket branches |
| GitHub tokens, one for each GitHub owner | Settings → Integrations → GitHub accounts | Repositories, commits and drafts of that owner |
| Email account (`SMTP_USER`, `SMTP_PASSWORD`, `MAIL_FROM`) | `.env` on the server only | Release notes emails, forgotten passwords, sign-up codes |
| Super admin login | Settings → Users & access | Nobody can change settings or approve changes |
| Database and the `UPLOAD_DIR` folder | The server | Everything: these two hold all the data |
| `DJANGO_SECRET_KEY` and `APP_SECRET_KEY` | `.env` on the server | Never change them: sign-ins end, links in sent emails stop, and saved tokens can't be read |

Release notes that are already published stay visible when a token expires. Only new data stops arriving.

A value saved in the app is used before the one in `.env`. The label beside each field says **Saved here** or **From .env**.

## 2. Before a person's account is deleted

A token stops working when the account that created it is deleted or loses access. Do these steps **while the person's
account still works**, on every server that runs the app.

1. **Find what uses the person's account.**
   - Settings → Integrations: look at **Jira account email** and **Bitbucket account email**.
   - Ask the person which **GitHub accounts** tokens they created. The app can't tell.
   - In `.env` on the server: look at `SMTP_USER` and `MAIL_FROM`.
2. **Create team accounts** for Jira, Bitbucket, GitHub and email, for example `release-manager@…`, with read access only.
   Do not use another person's own account.
3. **Create new tokens** from the team accounts ([section 4](#4-how-to-create-each-token)).
4. **Enter them in the app** ([section 3](#3-when-a-token-expires), steps 3 to 5). Change an account's email and its token in the
   same save.
5. **Change the email account** in `.env` ([section 4](#email-account)).
6. **Check the super admins.** Settings → Users & access must show at least **two** active super admins who are staying. Sign in
   with each one once.
7. **Check who owns the code.** The GitHub organisation `Git-aiintelekt` needs at least two owners who are staying, and the
   infra team needs access to `Git-aiintelekt/ICRM-Release-App`.
8. **Get the secrets into the password manager:** the server's `.env` file, the MySQL login and the super admin login.
9. **Check that everything works:** Settings → Integrations → **Refresh and test connections** shows every service connected, and a
   test email arrives.
10. **Only now** disable the person in Settings → Users & access, and delete their accounts and old tokens.
11. **Test the connections once more** after the account is deleted.

If the account is **already deleted**, nothing is lost. Do steps 2 to 9 now: the app works again as soon as the new tokens are
saved. If no super admin can sign in, see [section 6](#nobody-can-sign-in-as-super-admin).

## 3. When a token expires

**Signs:** Settings → Integrations shows an error for Jira, Bitbucket or GitHub; a page says that the service rejected the
credentials; the Dashboard has no counts; or new commits no longer appear.

1. Sign in as **super admin** and open **Settings → Integrations**.
2. Click **Refresh and test connections**. The message names the service, and for GitHub the owner, that fails.
3. Create a new token for the **same account** ([section 4](#4-how-to-create-each-token)).
4. Enter it:
   - **Jira or Bitbucket:** click **Edit** beside the token, paste the new one, click **Save connection settings**.
   - **GitHub:** under **GitHub accounts**, click **Edit** in the owner's row. The repository address is filled in. Paste the new
     token and click **Connect**. It is saved only if it can read that repository.
5. Click **Refresh and test connections** again. Everything must show connected.
6. Write the new expiry date in the token list below and in the team calendar, with a reminder **two weeks before**.
7. Delete the old token in Jira, Bitbucket or GitHub.

No restart is needed, and no release notes are lost. Commits made while the token was expired are added after it is replaced:
open Release Notes and click **Refresh**.

### Token list

Fill this in without the token itself.

| Service | Account that owns the token | Expires on | Who renews it |
|---|---|---|---|
| Jira | | | |
| Bitbucket | | | |
| GitHub: `Git-aiintelekt` | | | |
| GitHub: `intelekt-claude` | | | |
| Email (app password) | | | |

## 4. How to create each token

Sign in with the **team account** first, not your own.

### Jira token

1. Open https://id.atlassian.com/manage-profile/security/api-tokens
2. Click **Create API token**. Name: `Release Manager`. Choose the longest expiry allowed.
3. Copy the token. It is shown only once.
4. The account must be able to see every Jira project that the app shows.

### Bitbucket token

1. Open the same page and click **Create API token with scopes**.
2. Choose the app **Bitbucket**.
3. Select the **read** scopes for repositories and pull requests.
4. Copy the token. The account must be a member of the Bitbucket workspace.

### GitHub token

One token is needed for each GitHub owner (organisation or person).

1. Open https://github.com/settings/personal-access-tokens/new
2. Token name: `Release Manager`. Expiration: 90 days, or as the company policy allows.
3. **Resource owner:** choose the owner of the repository, for example `intelekt-claude`. Do this before the next step.
4. **Repository access:** **Only select repositories**, then select the repositories. **All repositories** also includes future ones.
5. **Repository permissions:** **Contents** and **Pull requests**, both **Read-only**. Metadata is added automatically.
6. Click **Generate token** and copy it. If it shows as pending, an owner of the organisation must approve it.

If the owner is not in the **Resource owner** list, create a classic token at https://github.com/settings/tokens/new with only the
**repo** scope. Use it only when needed: it can also change code, although the app only reads.

### Email account

The email account is set only in `.env` on the server.

1. Prepare the mailbox that will send the emails. For Gmail or Google Workspace, turn on 2-Step Verification for it and create an
   **app password** at https://myaccount.google.com/apppasswords. The normal password does not work.
2. In `.env`, change `SMTP_USER`, `SMTP_PASSWORD` and `MAIL_FROM`. For another provider also change `SMTP_HOST` and `SMTP_PORT`.
   `EMAIL_MODE` must be `smtp`.
3. Restart the app ([section 7](#restart)).
4. Send a test. It prints the reason if sending fails:

   ```powershell
   .venv\Scripts\python manage.py send_test_email you@aiintelekt.com
   ```

## 5. Connect a new GitHub repository

1. **Token.** If the owner already has a row under Settings → Integrations → **GitHub accounts**, its token only needs to include the
   new repository: edit the token on GitHub and add it. For a new owner, create a token ([section 4](#github-token)).
2. **Connect a new owner.** Settings → Integrations → **GitHub accounts**: enter the repository address, for example
   `https://github.com/intelekt-claude/cstore-repo`, and the token, then click **Connect**.
3. **Product.** Settings → Products: add the product, or open one. Enter the repository as `intelekt-claude/cstore-repo` and click
   **Add repository**.
4. **Release branch.** On GitHub, open the repository, click the branch dropdown (usually `main`), type the name and click
   **Create branch**. The name must be:

   ```text
   release/<project>_release_<version>_<DDMMYYYY>
   ```

   For example `release/cstore_release_1_0_0_30122026` is version 1.0.0, dated 30 December 2026. The project name can have letters,
   digits and `-`. Each new version needs a new branch.
5. **Release notes.** Pick the product at the top left. Open **Import / Export → Draft from a release branch**, choose the version, click
   **Draft release notes**, review, and click **Publish**.
6. **Approve.** On Release Notes, a super admin approves the changes. Only approved changes go to clients.
7. **Access.** Settings → Users & access → **Configure**: choose who sees the product.

| Problem | What to do |
|---|---|
| "This token can't see…" | Check the token's resource owner and selected repositories, and that it was approved |
| "…can't read its branches" or "…pulls" | Give the token **Contents** and **Pull requests**, Read-only |
| No version is listed | Check the branch name, then click **Refresh and test connections** |
| The first version lists too many changes | There is no older release branch to compare with. Remove what isn't needed before publishing |

## 6. People and passwords

- **Add a person:** they click **Create one** on the sign-in page and confirm their company email with the code they receive. Then a
  super admin gives them a role and products in Settings → Users & access.
- **Someone leaves:** disable their account in Settings → Users & access. Accounts are never deleted, so the history stays.
- **Forgotten password:** they use **Forgot password?** on the sign-in page. It needs working email.
- **Locked after 5 wrong passwords:** wait 15 minutes.

### Nobody can sign in as super admin

On the server, in the code folder. The password is typed at a hidden prompt.

1. List the accounts:

   ```powershell
   .venv\Scripts\python manage.py shell -c "from accounts.models import AppUser; [print(u.email, 'active' if u.is_active else 'disabled', 'SUPER ADMIN' if u.is_super_admin else '') for u in AppUser.objects.all()]"
   ```

2. Set a new password for a super admin from that list. Replace the email address:

   ```powershell
   .venv\Scripts\python manage.py shell -c "import getpass; from accounts.models import AppUser; u = AppUser.objects.get(email='superadmin@aiintelekt.com'); u.set_password(getpass.getpass('New password: ')); u.is_active = True; u.save(); print('Password set for', u.email)"
   ```

If the list has no super admin at all, run `.venv\Scripts\python manage.py default_logins`. It creates the login `superadmin` when it
doesn't exist, with the starting password `superadmin`. **Sign in at once and change it.** The command also changes the login
`admin` to a limited admin.

## 7. The server

The commands below are for a Windows server. On the Docker server, put `sudo docker exec -it release-manager-app-1` in front and
use `python` instead of `.venv\Scripts\python`. The Docker commands for backup, update and logs are in
[STAGING_INTEGRATIONS_INFRA.md](STAGING_INTEGRATIONS_INFRA.md), section 5.

### Is it running?

Open `https://<host name>/api/health`. The answer must be `{"status":"ok","database":"ok"}`.

### Restart

- **Windows service:** `nssm restart ReleaseManager`
- **Docker:** after a change in the environment file, run `sudo docker compose up -d` in the folder with `docker-compose.yml`. A plain
  `docker restart` keeps the old values.

### Back up every day, and before every update

Back up all three. Without any one of them, a full restore is not possible.

1. **The database:**

   ```powershell
   & "C:\Program Files\MySQL\MySQL Server 5.5\bin\mysqldump.exe" -u<user> -p --single-transaction --result-file=D:\backups\release_manager_<date>.sql <DB_NAME>
   ```

2. **The uploads folder:** the folder that `UPLOAD_DIR` in `.env` points to.
3. **The `.env` file:** in the password manager, not beside the backups. It has the two secret keys.

### Update to a new version

1. Back up (above). Write down the running version: `git rev-parse HEAD`
2. Run in the code folder:

   ```powershell
   git pull
   .venv\Scripts\pip install -r requirements.txt
   cd frontend; npm ci; npm run build; cd ..
   .venv\Scripts\python manage.py setup
   .venv\Scripts\python manage.py collectstatic --noinput
   nssm restart ReleaseManager
   ```

3. Check the health address, sign in, and run **Refresh and test connections**.

The way back to the old version is in [STAGING_DEPLOYMENT.md](STAGING_DEPLOYMENT.md), "Rollback".

### Set it up on a new server

1. Install the app with [STAGING_DEPLOYMENT.md](STAGING_DEPLOYMENT.md), steps 1 to 4, but use the **old `.env` file**. Keep both secret keys, and
   change only the values that are different on the new server (host name, database, folders).
2. Create the empty database, and restore the database backup into it. Use `/` in the path:

   ```powershell
   & "C:\Program Files\MySQL\MySQL Server 5.5\bin\mysql.exe" -u<user> -p <DB_NAME> -e "source D:/backups/release_manager_<date>.sql"
   ```

3. Copy the uploads folder to the new `UPLOAD_DIR`.
4. Continue with steps 5 to 8 and step 10 of STAGING_DEPLOYMENT.md. Step 9 is already done: users, products and tokens come with the
   database.

### Never do this

- Change `APP_SECRET_KEY` or `DJANGO_SECRET_KEY`.
- Run more than one copy of the app on the same database.
- Edit or delete database tables by hand.
- Use `manage.py runserver` on a server. It is only for development.
- Put `.env` in Git, or send it by email or chat.

## 8. Handover checklist

- [ ] Jira, Bitbucket, GitHub and email use team accounts, not a person's
- [ ] Every connection shows connected, and a test email arrived
- [ ] The token list in section 3 is filled in, with calendar reminders
- [ ] Two active super admins who are staying have signed in
- [ ] The infra team can open the code on GitHub, and the organisation has two owners who are staying
- [ ] `.env`, the MySQL login and the super admin login are in the password manager
- [ ] Database and uploads are backed up daily, and a restore was tried once
- [ ] The leaving person's app account is disabled, and their old tokens are deleted

## Other guides

| Guide | For |
|---|---|
| [USER_GUIDE.md](USER_GUIDE.md) | Using the app: every page, release notes, emails, settings |
| [STAGING_DEPLOYMENT.md](STAGING_DEPLOYMENT.md) | First installation on a Windows server, step by step, and troubleshooting |
| [STAGING_INTEGRATIONS_INFRA.md](STAGING_INTEGRATIONS_INFRA.md) | The Docker staging server: containers and commands |
| [README](../README.md) | Every setting and how the app works inside |
