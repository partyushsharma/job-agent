# Launching Job Agent to other people

The code, website, store pictures and texts are ready. The steps below need your name, money or sign-in, so only you can do them. Do them in this order, because each one uses the one before.

| | Cost | Waiting time |
|---|---|---|
| Domain name and web hosting | Usually a small yearly fee for the domain; simple hosting can be free | Same day |
| Google sign-in check | Free | About 10 working days |
| Apple Developer Program | $99 a year | Varies |
| Google Play account | $25 once | ID check, then a 14-day test with at least 12 people, then up to 7 days of review |

There is no server to pay for: everyone runs the app on their own computer.

## 1. Choose your public details

- **A domain you own.** Google checks that you own the site, and a free address such as `name.github.io` probably won't pass.
- **A support email** that isn't your personal one. It will be public.
- **Your name** as it should appear in the privacy policy, and your city.

Copy the example file and fill in the first four lines:

```bash
cp packaging/release.example.json packaging/release.json
```

## 2. Put the website online

```bash
.venv/bin/python packaging/pages.py
```

This writes the site to `dist/site/` and puts your address into the phone app. Upload the contents of `dist/site/` to your host. Read `privacy.html` and `terms.html` first, since you are the one promising what they say. A short review by a lawyer is worth paying for.

## 3. Google sign-in for everyone

Use a new project, not the one you use yourself. Your own app then keeps working whatever happens here.

1. In [Google Search Console](https://search.google.com/search-console), add your domain and prove you own it.
2. In [Google Cloud Console](https://console.cloud.google.com/), create a project called Job Agent and turn on the **Gmail API**.
3. Under Google Auth Platform, fill in the branding: app name, support email, home page, privacy policy, terms and your domain. Choose **External**.
4. Under Data Access, add only `https://www.googleapis.com/auth/gmail.send`.
5. Under Clients, create a **Desktop app** client. Put its ID and secret in `packaging/release.json`. That file is never uploaded with the code. Google expects desktop apps to carry this pair inside them.
6. Build the app (step 4), record the short video, choose **Publish app**, then submit for verification. The answers and the video script are in `store/LISTING.md`.

Until Google approves it, people see an "unverified app" warning and at most 100 people can connect.

## 4. The Mac app

Without Apple's approval, other Macs block the download. Join the [Apple Developer Program](https://developer.apple.com/programs/enroll/), create a **Developer ID Application** certificate, and save a notarisation profile called `job-agent` with `xcrun notarytool store-credentials`.

```bash
uv venv --python 3.12 packaging/.venv && uv pip install --python packaging/.venv/bin/python -r packaging/requirements.txt
```
```bash
SIGN_AS="Developer ID Application: YOUR NAME (TEAMID)" NOTARY=job-agent packaging/.venv/bin/python packaging/build.py
```

The build runs the finished app and tests it before making the download. Then run step 2 again, so the site offers the file.

To try it without any accounts, add `--test`. That copy has no Google sign-in built in:

```bash
packaging/.venv/bin/python packaging/build.py --test
```

**What this covers.** Macs with an Apple chip. An Intel Mac needs its own build on an Intel Mac. **Windows has not been built or tested**: the code has the Windows parts, but it needs a Windows computer to run `packaging/build.py` and fix whatever comes up.

## 5. The phone app on Google Play

1. Open a [Play Console](https://play.google.com/console/signup) account. Google checks your ID, and Play shows your name publicly.
2. Build the file Play needs. This signs in to your Expo account and uploads the code in `mobile/`, never your resume or `data/`:

```bash
cd mobile && npx eas-cli@latest login && npx eas-cli@latest init && npm run build:play
```

3. Create the app in Play Console and paste in the texts from `store/LISTING.md`. The package name `in.jobagent.app` can never change after the first upload, so change it in `mobile/app.json` now if you want another.
4. Install it on your own phone from an **internal test** and link it to your computer. This app has never run on a real phone, so expect to fix something.
5. Start a **closed test**. Invite 15 to 20 people, because at least 12 must stay in for 14 days in a row.
6. Apply for production access and answer Google's questions about the test.
7. Once it is live, build the site again with the store link:

```bash
.venv/bin/python packaging/pages.py --on-play
```

## Each new version

Raise `VERSION` in `app/config.py` and `version` in `mobile/app.json`. The Play build raises `versionCode` by itself. Then build again. People install the new version over the old one and keep their data. The app doesn't tell them about updates yet.
