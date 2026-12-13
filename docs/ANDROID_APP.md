# Yes Print CRM 360 (CoreTeam 360) Android app

CoreTeam 360 v1.3 is a *Progressive Web App*: it has an app icon, opens full screen without the browser bar, and shows an offline page when there is no internet. There are two free ways to put it on the team's phones. Neither needs the Play Store or a credit card.

| | Option A: Install from Chrome | Option B: Android APK |
|---|---|---|
| Effort | 1 minute per phone | About 20 minutes once, then 2 minutes per phone |
| What you get | App icon on the home screen, full screen | A real `.apk` app, listed in the phone's app list |
| Updates | Automatic | Automatic for screens and features (the APK only loads the website). Rebuild only to change the icon or name |
| Needs | Chrome on the phone | Chrome on the phone; "Install unknown apps" allowed once |

Both options show the same live CoreTeam 360. The office PC must be on and online, as it is for the website.

---

## Easiest: send everyone the install page (v2.2.1)

Send this link on WhatsApp: **https://yescore.dpdns.org/install**

The page doesn't need a login. It checks which phone and browser the person is using, and shows the right steps:
- **Chrome on Android:** a big **Install app** button. If Chrome doesn't offer it, it shows the ⋮ menu steps.
- **Opened inside WhatsApp, Instagram or Facebook:** these can't install apps. The page shows **Open in Chrome**, which opens the same page in Chrome.
- **Samsung Internet, Mi browser, Opera:** steps for that browser, or **Open in Chrome**.
- **iPhone:** Safari → Share → Add to Home Screen. Other iPhone browsers are told to use Safari.
- **Already installed:** it says so.

At the bottom, **Still not working? Phone check** lists what the phone supports. Ask the person to send a screenshot of it.

**One-tap Android install (v2.8.2):**
1. Copy the PWABuilder APK to `frontend\public\app\YesPrintCRM360.apk`. The older name `CoreTeam360.apk` also works.
2. Run `npm run build` and restart. Next.js only serves files that were in `public` at build time.

On Android phones, the install page then shows a big **Download & install app** button at the top. The phone downloads the app and installs it, without depending on Chrome's install offer.

## Option A: Install from Chrome (start with this)

1. On the Android phone, open **Chrome** and go to **https://yescore.dpdns.org**.
2. Log in.
3. Tap the **download icon (Install app)** at the top of CoreTeam 360. If it isn't there, open Chrome's **⋮ menu → Install app** (on some phones it's called *Add to Home screen*).
4. Tap **Install**. The **CoreTeam 360** icon appears on the home screen.

On an iPhone, use Safari: **Share → Add to Home Screen**.

---

## Option B: Make a real Android APK with PWABuilder (free)

PWABuilder is a free Microsoft tool. It turns CoreTeam 360 into an Android app (a "Trusted Web Activity") without any coding or Android Studio.

### Step 1: Make sure v1.3 is live
Open https://yescore.dpdns.org/manifest.webmanifest on any device. You should see text that begins with `{"id":"/","name":"CoreTeam 360"…`.

### Step 2: Build the app
1. On your computer, go to **https://www.pwabuilder.com**.
2. Enter `https://yescore.dpdns.org` and click **Start**. It checks the site. Warnings about "screenshots" or "description" are optional and can be ignored.
3. Click **Package For Stores**, then under **Android** click **Generate Package**.
4. Fill in these fields:
   - **Package ID:** `com.yceindustries.coreteam360`
   - **App name:** `CoreTeam 360`, and **Short name:** `CoreTeam 360`
   - **Version:** `1.0.0`, and **Version code:** `1`
   - **Signing key:** *Create new*. Fill in your name and organisation (YCE Industries). Choose a strong **key password** and **store password**, and write them down.
5. Click **Download**. You get a zip file containing these files:
   - `CoreTeam 360.apk`: the app to install on phones
   - `CoreTeam 360.aab`: only needed for the Play Store
   - `signing.keystore` and `signing-key-info.txt`: **your app's signing key**
   - `assetlinks.json`

> **Keep `signing.keystore` and its passwords safe forever.** Store them with the `backend\.env` copy, for example on a USB drive and in Google Drive. Without them you can never publish an update to the same app. You would have to uninstall and reinstall on every phone.

### Step 3: Link the app to your domain (removes the address bar)
1. Copy `assetlinks.json` from the PWABuilder zip into
   `frontend\public\.well-known\assetlinks.json` in the project.
2. Rebuild the frontend and restart CoreTeam 360:
   ```
   cd frontend
   npm run build
   cd ..
   powershell -ExecutionPolicy Bypass -File scripts\start-coreteam.ps1
   ```
3. Check that https://yescore.dpdns.org/.well-known/assetlinks.json shows the file.

If you skip this step the app still works, but it shows a thin browser bar with the address at the top.

### Step 4: Install on each phone
1. Send `CoreTeam 360.apk` to the phone, by WhatsApp to yourself, Google Drive or a USB cable.
2. Tap the file. Android asks whether to allow installing from this source (WhatsApp, Files or Drive). Turn on **Allow from this source**.
3. Tap **Install**. If Play Protect warns about an unknown developer, tap **More details → Install anyway**. It warns because the app isn't from the Play Store, not because something is wrong with it.
4. Open **CoreTeam 360** and log in.

### Updating
- **New features and screens:** no action needed. The app always shows the latest CoreTeam 360 from your PC.
- **New icon or name:** rebuild in PWABuilder with the **same signing key** (choose *Use mine* and upload `signing.keystore`). Increase the **version code** (2, 3, …) and install the new APK over the old one.

### Play Store (optional, later)
Publishing on Google Play needs a Google Play developer account, which costs a one-time US$25 paid by card. Then upload the `.aab` file. A private internal app for 7 people does not need the Play Store.

---

## Good to know
- **Phone notifications (v1.4):** each person taps **Turn on** (banner at the top, or *My Profile* / *Settings* → *Phone notifications*). The phone then rings for new tasks, messages, review decisions, deadline reminders and announcements, even when the app is closed. It's free: it uses the phone's own push service. If the APK app never rings, rebuild it in PWABuilder with **Notification delegation** turned on and the **same signing key**, then install it over the old one.
- **Voice typing** in chats works in the app, because it uses Chrome underneath.
- **Login** is shared with Chrome on that phone. Logging out in one logs out in the other.
- **Security:** the app only shows https://yescore.dpdns.org. All logins, permissions and data rules are the same as on the website.


## Rebuilding the APK as "Yes Print CRM 360" (v2.8.2)

1. Check that v2.7.1 or later is live: https://yescore.dpdns.org/manifest.webmanifest shows `"name":"Yes Print CRM 360"`.
2. Go to https://www.pwabuilder.com, enter `https://yescore.dpdns.org`, then **Package For Stores → Android → Generate Package**. Fill in:
   - **App name:** `Yes Print CRM 360`, and **Short name:** `Yes Print CRM`.
   - **Package ID** if an APK was made before: keep `com.yceindustries.coreteam360`, choose **Signing key → Use mine**, upload the old `signing.keystore` with its passwords, and increase **Version code** (for example 2). Phones then update over the old app.
   - **Package ID** if no APK was made before: `com.yceindustries.yesprintcrm`, with **Signing key → Create new**. Keep the keystore and passwords safe.
   - **Notification delegation:** turn on, so the phone rings for notifications.
3. From the downloaded zip:
   - copy the `.apk` to `frontend\public\app\YesPrintCRM360.apk`;
   - copy `assetlinks.json` to `frontend\public\.well-known\assetlinks.json`.
4. Run `npm run build` and restart.
5. Send everyone https://yescore.dpdns.org/install. On Android they tap **Download & install app**.
