# Take and share a picture of the TV

A computer can **request a screenshot of the TV**. This does not take a picture of the computer's desktop.

Screenshots use Couch TV's existing, authorized connection to an Android TV or Google TV. The computer bridge and the GitHub on-TV app can provide them. The Google Play on-TV build deliberately leaves screenshots out. Other TV systems currently do not provide this feature through Couch TV.

Some apps protect their picture, so video or an entire screen can be blank. A very dark picture is not necessarily protected. Couch TV does not work around these restrictions.

## From your phone or computer

Open the usual Couch TV phone remote, choose the TV, open **TV**, then **TV screenshot**. You can also open `/capture` on the same Couch TV address.

Choose **Capture now**. The preview is a snapshot, not a live feed. Asking from a phone, computer or agent does not bring another screen to the front of the TV.

- **Download PNG** saves the image on the requesting device.
- **Open image** opens it at full size; on a phone, you can use the browser's Save image command.
- **Share image** and **Copy image** appear only when that browser actually supports them. Ordinary home-network HTTP pages often cannot use these browser features. Download/Open still works.

Couch TV never uploads a screenshot to an image-hosting site. Once you have the image, you can send it using your own email, messaging or other apps. A link pointing at your TV or home computer will not work outside your home Wi-Fi.

## With the TV controller

On a supported TV, **Screenshot** appears in More apps. Hold OK to add it to the home, or use Home settings, Apps to move it above the More apps line. Its icon is a small image inside four capture corners.

The TV entry needs a TV app build that includes the native screenshot viewer. Updating only the
computer bridge does not add that viewer to an older TV app; phone and agent capture can still use
the existing authorized connection.

- **Capture now** takes the picture before opening the preview. It does not photograph the screenshot menu.
- **Capture another app** arms capture. Return to the app you want, then use your chosen controller shortcut or press Capture from the phone/computer. Arming cancels after 2 minutes.
- **Capture in 10 seconds** gives you time to reach another screen. The host keeps the timer even after you leave the home page.

After a controller capture, the TV shows the preview and an image-only QR code. Scan it with a phone on your home Wi-Fi. You do not have to pair that phone as a TV remote: this link grants access to that image only, not control of the TV or future screenshots.

The TV preview uses the available screen height without cropping the image. The QR and deletion details sit in a compact footer, with Done centered. Details wrap on smaller screens or when a translation needs more room; the phone layout stays separate.

This does not change the bridge's normal Wi-Fi security. If the bridge has no pairing password,
people on that Wi-Fi already have access to its remote. The image link never includes that password.

Without a pairing password, screenshot requests from `Origin: null` pages are refused; normal home-network pages and agent requests still work. This minimum browser restriction does not stop another device on your Wi-Fi from using capture. Set `bridge.pairing_key` if you want password-protected access.

Back closes the preview without deleting the pending image, so you can still retrieve it on your phone.

The QR uses the host's configured home-network address, even if you opened the page through another local name or address. If the browser restores an image-only receiver page from memory, it restores the still-valid picture too. A full reload may require scanning the QR again; the image credential is not saved to device storage.

### Choose a shortcut

Open **Set up controller shortcut** on the TV's screenshot page. Follow the on-TV steps to choose and test a reported button gesture. Supported gestures include a single press, a double press, a hold and a short sequence. A simultaneous combination is offered only if the remote reports its buttons separately.

Shortcuts work only during an armed capture session by default. Always-available mode is an explicit choice after testing. No button changes merely because you install this feature.

Configured keys can briefly wait while Couch TV distinguishes a tap from another gesture. Incomplete gestures release their normal action. Power, Home and Back remain escape routes; an unsafe or unreported gesture is rejected. Another button-mapping or accessibility app can affect key delivery. Couch TV does not switch that app off.

Cross-app shortcuts need the existing Couch TV key watcher. The plain GitHub on-TV APK intentionally has no accessibility service; use the compatible watch installation or the computer-bridge home watcher if you want this option. Phone/agent capture and countdown do not require a controller shortcut. Fire OS versions that block the on-TV app's own debugging connection also block its capture; a computer bridge may still be able to capture.

## Sharing and deletion

Each TV has **one pending screenshot**, held in memory for up to **15 minutes**. You are asked before replacing it. The old picture remains if the new capture fails.

**Delete from Couch TV when I press Done** starts checked. Download or share the image, then press **Done**. Opening or canceling a Share menu does not delete anything: browsers cannot reliably tell whether a message was delivered.

Done is centered and shares the phone remote's primary pill-button stylesheet. It honors the page's `--solid` and
`--on-solid` theme variables when present. This separate screenshot page does not automatically inherit
a Couch TV Studio home design; it uses the standard project appearance otherwise.

Uncheck the box to keep the temporary image until its original expiry. There is no permanent screenshot gallery. Deletion, replacement, expiry or restarting the host makes the old QR link stop working.

Deletion removes only Couch TV's copy. It cannot remove a downloaded file, an image already received by an agent, an image open in another application or a copy you sent elsewhere. Treat a screenshot of names, account pages or a pairing code as private.

## Ask an agent on your computer

Connect your image-capable agent to the project's stdio MCP module using [Connect your own AI agent](AI-AGENT.md). The computer or TV host must already be authorized. Do not enable debugging, pair a device or install an app merely to answer a screenshot request.

For example:

> Take a screenshot of the living-room TV and show it here.

The existing `screenshot` tool returns an image to the agent. The temporary capture workflow additionally provides retrieval and explicit finishing. Ask the agent to keep the temporary image until you are finished, or to delete Couch TV's temporary copy when you say Done. An image sent to an agent is processed by the provider you chose; deleting Couch TV's copy cannot remove the agent's copy.

The Home Assistant HTTP MCP tool set intentionally has no image screenshot tools. Use an image-capable stdio MCP client or the phone/computer page instead.

The reusable [TV screenshot agent skill](../.github/skills/tv-screenshot/SKILL.md) explains choosing the TV, reusing an existing connection, previewing/retrieving and deletion without treating this as a fresh TV installation.

## Existing command: save the TV image onto this computer

This route does not need a bridge left running, but it does need an already authorized ADB connection, Python and the project's Python requirements. See [Setup](SETUP.md) for those prerequisites; stop for permission if they are missing.

From the repository folder in Windows PowerShell:

```powershell
New-Item -ItemType Directory -Force .\.local\screenshots | Out-Null
$env:TV_IP = '<TV address>'
& .\.venv\Scripts\python.exe .\tv-home\tools\tvadb.py shot .\.local\screenshots\tv.png
```

On macOS or Linux:

```sh
mkdir -p .local/screenshots
TV_IP='<TV address>' .venv/bin/python tv-home/tools/tvadb.py shot .local/screenshots/tv.png
```

The command prints the output path on success and exits nonzero on failure. The `.local` output folder is ignored by Git. This command **intentionally saves a file**; it is not the memory-only sharing workflow. Delete the local file yourself when finished.

For a connection you already paired using Wireless debugging, set `TV_ADB_BINARY` to Google's adb executable and `ADB_PORT` to the current **connection** port, not the pairing port. The tool reuses that existing transport without opening port 5555. See [the paired connection instructions](SETUP.md#step-1-developer-mode-on-the-tv-every-option).

## Turn it off

Cancel an armed capture, finish/delete the pending image, remove the learned shortcut and unpin the icon. Disabling screenshot shortcuts leaves the key watcher's existing Home/gear behavior intact. No system home or streaming app is removed.
