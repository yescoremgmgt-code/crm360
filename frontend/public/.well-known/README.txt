Put the assetlinks.json file that PWABuilder gives you in this folder:

    frontend\public\.well-known\assetlinks.json

Then run "npm run build" and restart CoreTeam 360. Check it opens at:

    https://yescore.dpdns.org/.well-known/assetlinks.json

Without it the Android app still works, but shows a small browser address bar at the top.
