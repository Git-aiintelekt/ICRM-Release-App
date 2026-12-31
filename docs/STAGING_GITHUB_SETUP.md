# Release Manager on staging: GitHub repositories (only if needed)

Only for a product or client whose code is on GitHub (e.g. C360 – Rona). Done in the app as an admin, after Jira and
Bitbucket are connected ([STAGING_APP_SETUP.md](STAGING_APP_SETUP.md)). Bitbucket and GitHub work side by side: a
product can have repositories on both.

**Never write a token in this file.** It goes only into the app's form, where it is stored encrypted.

---

## 1. Create a GitHub token

- **Fine-grained token (recommended):** GitHub → your picture → **Settings → Developer settings → Personal access
  tokens → Fine-grained tokens → Generate new token**.
  - Name: `release-manager-staging`; expiry: the longest allowed (note the date).
  - **Resource owner:** the organization that owns the repositories (e.g. `Git-aiintelekt`). If the organization
    must approve tokens, an organization owner approves it.
  - **Repository access:** *Only select repositories* → the release repositories.
  - **Permissions (Repository):** **Contents: Read-only**, **Metadata: Read-only**, **Pull requests: Read-only**.
- **Classic token (if fine-grained isn't allowed):** **Tokens (classic) → Generate new token (classic)** → scope
  **`repo`**. It can read every repository the account can, so prefer the fine-grained one.
- Copy the token (`github_pat_…` or `ghp_…`): GitHub shows it only once.

## 2. Enter it in the app

**Settings → Integrations → GitHub accounts** → the repository's address and the token → **Connect** →
**Refresh and test connections**. GitHub must show **Connected** (with the account name).

## 3. Add the repository to the product or client

**Settings → Products**, on the client's card (e.g. C360 – Rona) → add the repository as **`owner/name`**, e.g.
`Git-aiintelekt/ICRM-Release-App`. A name with `/` is a GitHub repository; without `/` it is a Bitbucket one.

## 4. Add its release branch

Pick the client in the menu → **Settings → Integrations → What the screens show → Branches** → add the release
branch, e.g. `release/icrm_release_1_0_0_18122026`. The branch must already exist on GitHub.

## 5. Check

- **Repositories** lists it; **Commits & Pull Requests** shows its commits.
- **Import / Export → Draft from a release branch** → **Draft release notes**, with that client picked: GitHub commits become changes (a Jira key in a commit's
  first line links the Jira issue; commits without one are listed from their message).

## Differences from Bitbucket

Without a branch picked, Commits shows the repository's default branch; pull requests
are Open, Merged or Declined (closed without merging). For GitHub Enterprise Server, `GITHUB_API_URL` must be set on
the server (infra).

## Repositories to add

| Product or client | GitHub repository (`owner/name`) | Release branch |
|---|---|---|
| _(fill in, e.g. C360 – Rona)_ | _(e.g. `Git-aiintelekt/ICRM-Release-App`)_ | _(e.g. `release/icrm_release_1_0_0_18122026`)_ |
| | | |
