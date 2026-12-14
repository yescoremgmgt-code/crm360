# Chat bubble and notifications (v2.62)

## Chat bubble
A round **Groups** button sits in the bottom-right corner of every CRM page.
- **Drag** it anywhere. Its place is remembered on that phone or PC.
- The **red badge** shows how many group messages are unread. It pulses when a **High** priority group has unread messages.
- **Tap** it to see your groups:
  - High priority groups come first, then the most recent;
  - each shows its last message, or "Confidential group";
  - each shows its unread count.
- **Tap a group** to open its full chat, where photos, files and replies work as usual.
- The bubble is hidden on the group chat pages themselves, and for people who are in no group.

## Sound and pop-up while the CRM is open
- When a group message arrives, a short **ding** plays and a small **pop-up** shows the group and the message. Tap the pop-up to open that group.
- High priority groups and **@mentions** ding twice.
- **Low** and **Muted** groups stay silent, unless you are @mentioned.
- **Confidential** groups show only "New message" in the pop-up.
- Each person can turn the sound **off or on** with the speaker icon in the bubble's panel. The setting is per device.

## Phone and Windows notifications (when the CRM is closed or minimised)
- These are the same push notifications as before. Android rings with the phone's notification sound.
- On **Windows (Chrome/Edge)**, the top of the CRM now offers *"Get Windows pop-up notifications on this computer"*. Tap **Turn on**, then **Allow**.
- **Not now** hides the offer for 7 days, then asks again.
- **Test:** go to Settings / My Profile → Phone notifications → **Send test**.
- **If nothing arrives on Windows:** check Windows **Settings → System → Notifications**. Notifications and Chrome/Edge must be **On**, and **Do not disturb** must be **Off**.

## Update script
`scripts\vps\update-vps.ps1` no longer removes these files, which are added by hand and are not in update zips:
- `*.apk` (the Android app in `frontend\public\app\`)
- `assetlinks.json` (`frontend\public\.well-known\`)
