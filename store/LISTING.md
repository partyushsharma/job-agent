# Google Play: what to paste where

## Main store listing

**App name** (30 characters at most)
Job Agent: match and apply

**Short description** (80 at most)
See your job matches and approve application emails. Works with your computer.

**Full description** (4,000 at most)
Job Agent helps you apply to jobs that fit you. It runs on your own computer, and this app puts it in your pocket.

YOU NEED THE COMPUTER APP
This app works with Job Agent for your computer, which is free from our website. No computer nearby? Choose "Try it with sample jobs" to look around.

WHAT YOU CAN DO
• See jobs scored against your resume, with the skills you have and the ones you don't
• Read, edit and approve each application email before it is sent from your own Gmail
• Share a job from LinkedIn, Naukri or a browser to save it
• Get resume tips and answers for screening questions
• Track every application, with reminders to follow up

YOUR INFORMATION STAYS WITH YOU
There is no account and no Job Agent server. The app talks only to your own computer over your Wi-Fi, and every message is encrypted. No ads and no tracking.

WHAT IT WON'T DO
It won't send an email you haven't approved, and it won't click or type on LinkedIn or Naukri for you.

Your phone and computer must be on the same Wi-Fi. Job Agent isn't connected with LinkedIn, Naukri or Google.

**Graphics**, all in this folder: `icon-512.png`, `feature-graphic.png`, `phone-1-matches.png` to `phone-5-settings.png`. They come from sample mode in a browser. Replace the phone pictures with ones from a real phone when you can.

**Category** Business. **Contact** your support email and website. **Privacy policy** `https://YOUR-SITE/privacy.html`

## App content

**App access**: "All or some functionality is restricted". Instructions to paste:
> No account is needed. On the first screen, tap "Try it with sample jobs". Every screen then works with made-up data: Jobs, Review (open an email and tap Approve and send), Tracker and Settings. No email is really sent. The normal mode pairs with the user's own computer over local Wi-Fi by scanning a QR code, using the free computer app from our website.

**Ads** No. **Target age** 18 and over. **News, health, finance, government** No.

**Data safety**
- Does your app collect or share any of the required user data types? **No.** The app sends data only to the user's own computer, encrypted end to end with a key that only those two devices hold. Google doesn't count that as collection: https://support.google.com/googleplay/android-developer/answer/10787469
- Account creation: **My app does not allow users to create an account.**
- If Play asks for a deletion link anyway: `https://YOUR-SITE/delete.html`

**Content rating**: Utility or productivity category. Answer No to violence, sexual content, gambling and users talking to each other.

**AI-generated content**: Google's policy leaves out productivity apps with "AI-suggested email drafts": https://support.google.com/googleplay/android-developer/answer/14094294. Each draft still has a "Report this text" button.

**Permissions**, if asked: Camera scans the pairing code. Notifications show new matches, drafts and follow-ups.

# Google sign-in: verification answers

**App name** Job Agent. **User type** External. **Scope** `https://www.googleapis.com/auth/gmail.send` only.

**Why the scope is needed**
> Job Agent is a desktop app that helps a person apply for jobs. It drafts an application email from the person's own resume. The person reads and edits each draft and then approves or schedules that one email. The app uses gmail.send to send it from the person's own Gmail account with their resume attached. There is no send-all button, and the app limits each user to 20 emails in 24 hours, one email plus one follow-up per address.
>
> No narrower scope can send an email. The app does not request any scope that reads mail. Tokens are stored encrypted on the user's own computer, with the key in the operating system's password store. We run no server, and no Google user data reaches us.

**Demo video** (unlisted on YouTube, about 2 minutes)
1. Show the website's home page and its privacy policy link.
2. Open Job Agent. In Setup, choose Connect Gmail.
3. On Google's page, show the address bar with the client ID in it, the app name and the permission text. Allow it.
4. Back in the app, open To review. Read a draft, edit a word, and send it to an address you own.
5. Show the email in that inbox, with the resume attached.
6. In Setup, choose Disconnect.
