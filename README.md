# Job Agent

A job search assistant that runs on your own computer. It reads your resume, finds and scores jobs, saves hiring contacts that posts share, and drafts application emails for you to approve. An Android app lets you do the reviewing from your phone.

<p>
  <img src="store/phone-1-matches.png" width="30%" alt="List of matching jobs, each with a score and the skills you have">
  <img src="store/phone-2-job.png" width="30%" alt="One job, with its contact and resume suggestions">
  <img src="store/phone-3-email.png" width="30%" alt="A drafted application email, ready to edit and approve">
</p>

Screenshots use the app's sample mode, so the people and companies are made up.

## What it does

- **Finds jobs** from Hacker News, Remotive, Remote OK, and company boards on Greenhouse, Lever and Ashby.
- **Scores them without an AI model.** Skills count for 60 points, role for 25 and location for 15, minus a gap in experience. Every score shows its reasons.
- **Drafts emails** from facts in your resume. A small local model (through Ollama) can add a line about the company.
- **Fills in application forms** and leaves the final Submit to you.
- **Tracks applications**, with follow-up reminders.
- **Keeps your data on your computer.** There is no account and no Job Agent server. Messages between phone and computer are encrypted with a key shared by QR code.

## How it's built

| Part | Built with |
|---|---|
| App and API | Python 3.12, FastAPI, SQLite |
| Screens | Plain JavaScript and CSS, no build step |
| Android app | React Native, Expo, TypeScript |
| Phone link | NaCl secret-key encryption (PyNaCl and TweetNaCl) |
| Email | Gmail API with send-only permission |

There are 158 Python tests and 8 for the phone app.

## Start it

Needs [uv](https://docs.astral.sh/uv/). Run these in this folder:

```bash
uv venv --python 3.12 .venv && uv pip install -r requirements.txt
```
```bash
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8765
```

Open http://127.0.0.1:8765. Keep the address as 127.0.0.1: the app has no login, so it must not be put on the internet as it is.

## Start when you log in

On a Mac, a login item can start the app when you log in and restart it if it crashes. These commands expect one at `~/Library/LaunchAgents/local.job-agent.plist` (it isn't part of this repository), and it only works while this folder stays where it is. The log is `data/app.log`.

Stop it, until you next log in:

```bash
launchctl bootout gui/$(id -u)/local.job-agent
```

Start it again:

```bash
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/local.job-agent.plist
```

Restart it, for example after changing the code or `.env`:

```bash
launchctl kickstart -k gui/$(id -u)/local.job-agent
```

To stop it starting at login for good, stop it and then delete that plist file.

## Connect Gmail

Do these steps yourself in [Google Cloud Console](https://console.cloud.google.com/):

1. Create a project and enable the **Gmail API**.
2. Set up the OAuth consent screen as **External**, leave it in **Testing**, and add your own Gmail address as a test user.
3. Add the scope `https://www.googleapis.com/auth/gmail.send`.
4. Create an OAuth client of type **Desktop app** and choose **Download JSON**. Google shows the secret only once.
5. In the app, choose Setup > **Choose key file** and pick that file. (Or put the ID and secret in `.env` and restart.)
6. Choose **Connect Gmail** and sign in. You can then delete the downloaded file.

While the Google project is in Testing, Google signs you out about every 7 days. Just connect again.

## Daily sending

Turn it on in Setup > **Daily sending** and choose a time. Then, in **To review**, check an email and choose **Schedule**. The app sends scheduled emails from that time, about a minute apart, within your 24-hour limit.

- Unless you turn on automatic sending, it only sends emails you scheduled, with the text you saw. Editing one takes it out of the queue until you schedule it again.
- Emails scheduled after today's time go out on the next sending day.
- The computer must be awake with Job agent running. If it wakes late, sending catches up for 6 hours, then waits for the next day.
- If Google signs you out or refuses an email, sending pauses and To review says why. An email that may already have gone out is never sent again by itself.

## Change the writing model

The default is `granite4:micro`, which anyone may use for anything (Apache 2.0). Setup has a button to download it once [Ollama](https://ollama.com/download) is installed. To use another, set `LLM_BASE_URL`, `LLM_MODEL` and `LLM_API_KEY` in `.env` (examples are in `.env.example`). With a hosted model, resume text is sent to that company. With no model at all, the app still works and leaves out the line about the company.

## Android app

The app in `mobile/` shows your matches, lets you review and approve emails, updates the tracker, saves jobs you share from other apps, and notifies you about new strong matches, drafts and follow-ups. Your computer does the work, so it must be awake with Job agent running, and both must be on the same Wi-Fi.

**Build it.** Needs Node 22.13 or newer. `npm install` in `mobile/`, then one of these:

- Expo's cloud build (free account, no Android tools needed): `npx eas-cli@latest login`, then `npm run build:apk`. It uploads the code in `mobile/`, never your resume or `data/`.
- On this computer (needs Android Studio): `npx expo prebuild -p android`, then `cd android && ./gradlew assembleRelease`.

Open the finished APK on your phone to install it.

**Connect it.** Install the app on the phone first: the phone's own camera or another scanner only shows the code as text. On the computer choose Setup > Connect a phone, then scan the code in the app. The code works once and lasts 5 minutes. If macOS asks about incoming connections, choose Allow. Remove a lost phone in Setup and it can't connect any more.

**How it's protected.** The main app still answers only this computer. While a phone is connected, a second listener on port 8767 (`PHONE_PORT` changes it) accepts only messages encrypted with that phone's key. A phone can't change your resume, Gmail connection or settings.

**Notifications.** Android decides when to check: every 15 minutes at best, often later, and only while the computer is in reach. Some brands stop background checks; allow Job agent to run in the background in the phone's battery settings if none arrive.

## Applying on Naukri, LinkedIn and other sites

- **Add a job** takes a link and pasted description. **Import job alert** reads an alert email you saved or pasted.
- **Prepare application** gives resume tips, screening answers, a Naukri headline and LinkedIn text to copy.
- Save your notice period, CTC and years per skill once in Setup. Questions the app can't answer truthfully are left to you.
- You apply and send yourself. The app never opens, fills in or clicks anything on those sites.
- **Tracker** holds every job you applied to or wrote about, with stages, notes and a reminder after 7 days.

## Delete your data

**Setup > About > Delete everything** removes your resume, jobs, drafts, tracker, phones and Gmail sign-in, and tells Google to cancel the app's permission. **Disconnect** under Gmail does only the Google part. Emails you sent stay in Gmail.

## Giving it to other people

`docs/LAUNCH.md` lists the steps in order. `packaging/` builds the Mac app and the website, `site/` has the website's pages, and `store/` has the Play Store texts and pictures. The phone app has a sample mode, so it can be tried without a computer.

## Automatic sending (your own copy only)

With `AUTO_SEND=1` in `.env`, **Setup > Daily sending** gets **Pick and send the best matches for me**. After each daily job check it picks jobs that list an email, score 50 or more, are open to people where you live, and were posted in the last month. Strong, recent matches with a real person's address go first. Picks wait in **To review** for at least an hour, then go out from your daily time, about four minutes apart.

- Posts that ask for something extra (a note, a certain subject line, a project link) become drafts for you to finish. If the post only asks for GitHub or a portfolio, the link saved in Setup is added.
- The order is a rule of thumb, not a measured chance of reply. The app can't read your inbox, so it can't see replies or bounces: mark replies in **Tracker**, and use **Never contact** for addresses that bounce.
- The downloadable app doesn't have this. Its privacy policy and Google's review say that every email is approved by the person.

## Your skills, with proof

The **Skills** tab brings together three sources and shows what backs up each skill:

- **Resume:** read when you upload it.
- **LinkedIn:** LinkedIn blocks apps from reading profiles, so open your own skills page, select everything, copy it and paste it once. LinkedIn's data export (ZIP) or your profile as a PDF also work.
- **GitHub:** the app reads your public projects once a week from the link saved in Setup. Projects without a README, forks and empty ones are ignored.

Emails and form answers use the project that fits the job best. The tab also counts which missing skills would turn the most open jobs into strong matches.

## Apply to your best matches

On **Jobs**, choose **Start**. The app opens the first form in Chrome, attaches your resume, fills in what it knows and drafts "Why us?" and "Something you built?" from facts it has checked. You read it and press Submit. It then adds the job to the tracker and opens the next form.

- Green fields are filled in, blue ones are drafts to read, orange ones need you.
- What you type into general questions is reused for the same question next time. Visa, gender, salary and "why us?" answers are not.
- If a post asks for no AI-written answers, nothing is drafted.
- It uses Greenhouse, Lever and Ashby forms, one job per company, and skips companies you applied to in the last month.

## Application forms

Open a job, choose **Prepare application**, then **Fill in the form**.

- **Google Forms** open in your own browser with the answers already in place.
- **Company websites** (Greenhouse, Lever, Ashby and similar) open in a separate Chrome window with your resume attached. Green fields are filled; orange ones still need you. If the site opens on a job page first, click through to the form and choose **Fill this page**.
- You check everything and press Submit. Then choose **I submitted it** to add it to the tracker.
- Save your city, notice period, CTC and links once in **Setup > Screening answers** to fill in more each time.
- Naukri, LinkedIn and Indeed are never opened this way, because their rules forbid it.

## Rules built in

- One LinkedIn message recorded per recruiter, with a warning if you try again.
- One email per address, plus one follow-up after 5 days. "Never contact" is permanent.
- Up to five drafts are written after each daily check, for new matches of 70 or more that list an email. Turn this off in Setup. A draft you discard isn't written again.
- 10 emails per 24 hours by default, 20 at most. `MAX_DAILY_LIMIT` in `.env` raises the most you can choose in your own copy. No send-all.
- Application forms are filled in, never submitted. Visa, gender, health, consent and similar questions are always left to you.
- Naukri, LinkedIn and Work at a Startup are not scraped, because their rules forbid it. Use **Add a job** for those.
- Email addresses that posts disguise ("name [at] site") are flagged, not collected.
- Remotive and Remote OK ask for a link back and credit; keep those if you change the screens.

## Where things are

`app/sources.py` job sources · `app/contacts.py` contact finder · `app/match.py` scoring · `app/drafts.py` email text · `app/kit.py` Naukri and LinkedIn text · `app/alerts.py` alert emails · `app/tracker.py` tracker · `app/gmail.py` sending · `app/phone.py` link to the phone · `mobile/` Android app · `static/` screens · `desktop.py` starts the downloadable app · `app/vault.py` seals its Gmail sign-in · `data/` your resume, jobs and Gmail sign-in (private)

Tests: `.venv/bin/python -m pytest -q`, and in `mobile/`: `npm test` and `npm run typecheck`
