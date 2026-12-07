## Couch TV 0.13.35: Couch TV Setup gets its downloads even when GitHub is busy or a VPN is in the way

### Couch TV Setup and the Helper
- Couch TV Setup no longer says "Is this computer online?" when GitHub is busy or a VPN blocks it. It downloads straight from the release instead.
- GitHub's list of releases allows only 60 looks an hour for one address, and a VPN or a shared network counts everyone together. When that list says no, Setup says "GitHub is busy right now. Trying the direct download..." and gets the same files from the release's own links. Every file is still checked against the release's SHA256SUMS.txt before it goes near the TV.
- Honest errors. A certificate problem now says "A VPN, antivirus or work network is blocking GitHub's secure connection. Switch the VPN off or try another network." Only a computer that really has no internet says it could not reach GitHub.
- One Setup run asks GitHub for the newest release once (kept ten minutes), however many TVs or files it sets up, so one person cannot use up the hourly limit alone.
- The Helper's update check backs off while GitHub is busy instead of asking again and again, and the Setup home screen waits five minutes after a failed look.

### Mac
- The Mac app is signed with our Apple Developer ID and notarised by Apple, so it opens like any other Mac app. There is no Open Anyway step.
