---
name: "coindcx-expert-picks-monitor"
description: "Project to get an email alert when a chosen coin appears in CoinDCX's Expert Picks section (mobile-app-only); script, README, GitHub Actions"
---

- Wants to be notified whenever a particular coin shows up in the "Expert Picks" section of CoinDCX, which changes frequently from one coin to another
- Expert Picks exists only in the CoinDCX mobile app, not on the website
- Chose email as the notification channel
- Unsure where to host it; asked for a recommendation (GitHub Actions was suggested)
- Asked about an alternative: an agent that opens the app and reads which coin is in the Expert Picks section
- Tried HTTP Toolkit on their phone to find the app's endpoint; it didn't work (removed it afterwards)
- Running an Android emulator is not feasible for them; has no spare phone
- Phone/laptop-based interception and screen-reading approaches are ruled out; looking for the simplest remaining way to know what's listed in Expert Picks
- The CoinDCX app has no notification/alert option for Expert Picks (checked in-app)
- Says checking the app only occasionally isn't enough: they would miss trades if they don't open the Expert Picks section for 2 hours, so needs alerts within roughly that window
- Only cares about two coins appearing in Expert Picks: INJ and PENDLE (doesn't want to know about every coin)
