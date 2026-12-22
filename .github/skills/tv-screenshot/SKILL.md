---
name: tv-screenshot
description: Capture the TV screen when an agent request comes from a computer or phone. Use for TV screenshots, screenshot previews, local QR retrieval, downloading/sharing a TV image, and finishing/deleting a temporary capture. Distinguish the TV being photographed from the computer making the request.
---

# TV screenshot

Read [the screenshot guide](../../../docs/SCREENSHOTS.md) for the supported paths and commands, and [the agent guide](../../../docs/AI-AGENT.md) for existing MCP connection settings.

1. Establish which TV the person means. Reuse an already connected, authorized project MCP or HTTP host. The requester's computer is not the screen to photograph.
2. Check capture capability. A missing tool/connection is not permission to discover TVs, enable debugging, pair, show a debugging prompt, install an APK or change a home screen. Explain the missing prerequisite and ask before any setup action.
3. Use the existing screenshot tool for an image in the conversation. Use the temporary capture workflow when the person needs preview/retrieval/sharing; respect the selected TV and ask before replacing a pending image.
4. Keep phone/agent capture quiet on the TV unless the person explicitly wants TV preview. Never navigate to a preview before capturing the desired screen.
5. Return the image or its image-only home-Wi-Fi retrieval link and expiry. Do not expose a TV pairing key, Wi-Fi name, address from private configuration, credentials or debugging keys. Do not upload the image to an outside host without a separate explicit request.
6. Explain that Delete from Couch TV starts checked, but deletion occurs on explicit Done, not when a Share window opens. Finish only the identified image when requested. A failed or canceled share keeps the image available until Done or its original expiry.
7. Explain unsupported/protected/blank results honestly. Do not defeat protected video or silently return an old screenshot after a failed capture.

For an authorized TV without a connected host, the existing `tvadb.py shot` command is a local-file alternative. Use the guide's platform-specific command and ignored output folder. Do not install dependencies or create a new debugging authorization without permission.

Temporary images expire after 15 minutes or host restart; downloaded files and an agent's received image are separate copies which Couch TV cannot recall. Do not commit any screenshot or private settings.

Examples:

- "Take a screenshot of the lounge TV from this computer" means photograph the lounge TV and return its image, not run the computer's desktop snipping tool.
- "Screenshot the TV; it is not paired yet" means explain/ask about authorization, not start pairing.
- "I sent it; delete it" means identify and finish that temporary capture, not delete other files or a newer replacement.
