## Couch TV 0.13.20: add your smart home without setting up a TV again, a music screen for the local card, safer taps

### Do this after updating

- **Option C (the on-TV app):** Home settings, Updates, Update to. Your settings stay. 0.13.20 carries the same key as 0.13.19.
- **Every other Android TV:** Home settings, Updates, check now, or install `couch-tv-home.apk` over the old one.
- **Couch TV Setup and the Helper:** a Helper updates itself when you press Update ready, restart. Otherwise download Couch TV Setup again from the Releases page.

### What changed

- **Smart home link in Setup:** `couchtv://smart` opens Couch TV Setup straight at Smart home, so you can add air con, lights, a pool or Home Assistant without setting up a TV again. Add `?kind=ha`, `airtouch`, `hue`, `pool` or `matter` to open that card first. Setup looks for no TV and installs nothing. If Setup is signed out, it asks you to sign in and then comes back to Smart home. When Home Assistant already gives you air con, the step says so and does not ask for AirTouch.
- **Music screen:** the TV's own music card can open a full screen music view, with a Full screen button on the card. It opens for a new song that is playing, only from the home, and closes when the song goes. Previous, play or pause and next work from it, and the time now reads correctly (thanks to StartappzDev for the pull request).
- **Spotify row:** the row layout only comes in while its card is on screen (thanks to francissalvamante for the pull request). The clock keeps its place beside the card, and the music card stays when rows hide while the TV is idle (thanks to StartappzDev for the pull request).
- **Spotify card:** it follows the new cover when the title arrives first (thanks to StartappzDev for the pull request).
- **Safer taps:** a tap never presses a button that resets, erases or removes something on the TV, such as a factory reset, clear data, uninstall, disable or developer options (thanks to vpatel9202 for the pull request). A tap by position gets the same refusals, because the point is matched to the smallest labelled item on screen (thanks to vpatel9202 for the pull request).
- **Arabic-Indic digits:** a new `home.digits` option shows Arabic-Indic digits. Guest Wi-Fi and house guide words stay as you typed them (thanks to ekagra-codes for the pull request).
- **Korean:** leftover and duplicate Korean text keys are removed (thanks to ekagra-codes for the pull request).
- **Roku:** the sideload signs in before it uploads, so a real Roku no longer cuts the upload with a broken pipe (thanks to abishek-oss for the pull request). A second real Roku TV has now run the channel.
- **Help:** Troubleshooting now explains Android 14 restricted settings switching the home watch off.
- **Build and tests:** each kind of app has its own requirements file with a test that keeps them in step (thanks to ekagra-codes for the pull request), and a test for the owner wording uses the new Studio address (thanks to ekagra-codes for the pull request).
