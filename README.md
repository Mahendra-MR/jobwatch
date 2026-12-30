# jobwatch

Get an email when a new job that matches your profile opens at the companies you care about. It runs for free on GitHub Actions, checks every 15 minutes (GitHub often runs it less often), and never emails you the same job twice.

You do not need a server. Everyone runs their own copy (a fork), so your profile and email stay private to you.

## Set it up (about 10 minutes)

### 1. Fork this repo
Click **Fork** at the top right of this page. Everything below happens in your fork.

### 2. Write your profile with Claude
Open Claude, attach your resume, and paste this:

> Read my resume and write a `profile.yml` for jobwatch, following the format of `profile.example.yml` below. Fill in `cities` (where I want to work), `search_terms` (the job titles I would search for), `include` (regex words that must appear in a title), `exclude` (regex words that rule a title out, such as senior, lead, manager and roles I do not do), and `max_years_required` (my years of experience plus 1 or 2). Only use skills and roles that are in my resume. Then paste the finished file back to me.
>
> (paste the contents of `profile.example.yml` here)

Review what Claude gives you. It should only contain roles you would really apply for.

### 3. Create a Gmail app password (sends the email)
This lets the script send mail from your own Gmail. It is free.
1. Turn on 2-step verification on your Google account.
2. Go to https://myaccount.google.com/apppasswords and create an app password named `jobwatch`.
3. Copy the 16 character password. Keep it secret.

Any other email provider that offers SMTP works too. Add an `SMTP_HOST` secret for it (default is `smtp.gmail.com`).

### 4. Add four secrets to your fork
In your fork go to **Settings > Secrets and variables > Actions > New repository secret** and add:

| Secret | Value |
|---|---|
| `PROFILE_YAML` | the whole profile Claude wrote (as text) |
| `SMTP_USER` | your Gmail address |
| `SMTP_PASSWORD` | the 16 character app password |
| `NOTIFY_EMAIL` | where to send alerts (can be the same Gmail) |

Secrets are private even though the repo is public. Never put your email, password or profile in a file in the repo.

### 5. Turn it on
1. Open the **Actions** tab of your fork and click **I understand my workflows, enable them**.
2. Open the **jobwatch** workflow and click **Run workflow**.

The first run only records the jobs that are already open, so you do not get a flood of old jobs. After that you get one email per run that finds new matching jobs. Each job is sent once.

## Choose your companies
`companies.yml` lists the companies that are watched. Delete lines you do not want, or add a line for a new company.

- **Workday sites** (Wells Fargo, Barclays, HPE and many more): the careers URL looks like `https://<host>/<site>`. Copy a Workday line and change the name, host, tenant and site. The tenant is the first part of the host (for example `barclays` in `barclays.wd3.myworkdayjobs.com`).
- **Oracle sites** (Honeywell, JPMorgan): copy an Oracle line and change host and site.
- Google, Apple, Deloitte and Goldman Sachs have their own built in checks. Google, Apple and Deloitte only work for Bengaluru right now.

Not sure about a company? Ask Claude: "Here is the careers page of company X. Add it to `companies.yml` for jobwatch."

To limit which companies get checked for you, add `companies: [Barclays, HPE]` to your profile.

## Get new companies from this repo
New companies are added here regularly. To get them in your fork, open your fork on GitHub and click **Sync fork > Update branch**. Your secrets and your seen jobs are not touched.

## Good to know
- It is scheduled every 15 minutes, but GitHub delays or skips scheduled runs when it is busy, so in practice it can run only every few hours. For steadier timing, trigger the workflow from an external timer such as cron-job.org.
- GitHub turns off scheduled workflows after 60 days with no activity in a repo. The bot commit that saves your seen jobs usually keeps it active. If alerts stop, open the Actions tab and click **Enable workflow**.
- Some Workday sites (Wells Fargo and Barclays in my tests) often answer GitHub's servers with "429 Too Many Requests". They work on some runs and fail on others, and a job is never lost when a run fails, it is picked up on the next good run. If a company keeps failing, the run log in the Actions tab shows an error for it. The other companies still work.
- Only job titles are matched. Years of experience are checked for Google and Deloitte only. Read the job page before you apply.
- This only reads public job listings and never applies for you. Keep your runs polite: do not schedule it faster than every 15 minutes, because career sites rate limit (Workday returns 429).

## Run it on your own computer
```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp profile.example.yml profile.yml        # then edit it
.venv/bin/python jobwatch.py              # prints matches if email is not configured
.venv/bin/python -m unittest discover -s tests
```
Set `SMTP_USER`, `SMTP_PASSWORD` and `NOTIFY_EMAIL` as environment variables to send real email.
