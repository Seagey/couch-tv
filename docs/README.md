# couch-tv documentation

Every couch-tv guide in one place, grouped by what you want to do.

## Start here

| Guide | What it is for |
|---|---|
| [START-HERE.md](START-HERE.md) | First time? One step at a time for Google TV with a phone, Android TV with a phone, and Samsung with a computer |
| [SETUP.md](SETUP.md) | Every setup step, from developer mode to the TV home, and how to undo it |
| [Get it on your TV](https://couchtv.joshuaseage.com/get/) | Set it up the easy way: the TV remote and your phone, the free Setup app, or your AI agent. It also checks whether your TV will work |
| [README](../README.md) | The front page: what couch-tv is and the three options |
| [AGENTS.md](../AGENTS.md) | Instructions for the AI agent setting couch-tv up for someone who is not technical |
| [PLATFORMS.md](PLATFORMS.md) | What works on each kind of TV, in full |
| [TV-COMPATIBILITY.md](TV-COMPATIBILITY.md) | Which TVs work, per platform and per option (A, B and C) |
| [TV-BRANDS.md](TV-BRANDS.md) | Brands that sell more than one kind of TV, and how to tell which one you have |
| [PERFORMANCE.md](PERFORMANCE.md) | Measure how the home runs on your TV (frames, memory, cold start) and compare with others |
| [TROUBLESHOOTING.md](TROUBLESHOOTING.md) | Fixes for problems seen on real TVs, starting with a TV that loops after a restart |
| [UNINSTALL.md](UNINSTALL.md) | Take couch-tv off your TV and switch everything back on |

## Using couch-tv

| Guide | What it is for |
|---|---|
| [TV-HOME.md](TV-HOME.md) | Every feature of the TV home and the Home settings |
| [LOOP.md](LOOP.md) | The Loop look: a fourth look with a looping video background graded for four times of day (option B) |
| [MAKE-A-SCENE.md](MAKE-A-SCENE.md) | Make your own home scene, with its own glass clock, from any picture |
| [EDITOR-READY.md](EDITOR-READY.md) | Designing with your own AI: the rules a design meets to be sold or kept in your account, and every widget the editor has |
| [OWN-WIDGETS.md](OWN-WIDGETS.md) | Make a widget of your own for your TV, and submit it so it can be sold |
| [REMOTE.md](REMOTE.md) | The phone remote: how it is hosted and how to install it |
| [REMOTES.md](REMOTES.md) | TV remotes, game controllers and keyboards: which keys do what |
| [ASK-AI.md](ASK-AI.md) | Ask AI on the TV home: ask questions by voice or typing using your own AI key or plan |
| [ASK-PROVIDERS.md](ASK-PROVIDERS.md) | Which AI services on-TV mode can use to answer "put on Bluey", and how to set one up |
| [AI-AGENT.md](AI-AGENT.md) | Connect your own AI agent (MCP or HTTP) to show messages, send designs, and drive the TV |
| [HOME-ASSISTANT-ASSIST.md](HOME-ASSISTANT-ASSIST.md) | Let the phone's Ask use a Home Assistant conversation agent, and the instructions to give that agent |
| [MATTER.md](MATTER.md) | Show and control Matter smart devices from Google Home, Apple Home, SmartThings or Alexa (option B) |
| [PRIVACY.md](PRIVACY.md) | Privacy clean: opt-in step in `apply.sh` to switch off known tracking and ad apps |
| [IMPORT.md](../bridge/IMPORT.md) | Bring in your past Netflix and YouTube history so the picks start smart (option B) |
| [SYNC.md](SYNC.md) | Two TVs, one show: play the same show on two TVs in step |
| [MOVE.md](MOVE.md) | Move what is playing to another TV from the phone remote, and its limits (option B, new) |
| [UPDATES.md](UPDATES.md) | The full update history, release by release |

## Configuration and running

| Guide | What it is for |
|---|---|
| [CONFIG.md](CONFIG.md) | `config.json`, every setting |
| [DOCKER.md](DOCKER.md) | Run the bridge in Docker on a NAS or any other always-on machine |
| [HOME-ASSISTANT.md](HOME-ASSISTANT.md) | Run the bridge as a Home Assistant app |
| [on-tv/README.md](../on-tv/README.md) | On-TV mode (option C): the bridge inside an app on the TV, the remote with no computer |
| [NO-BRIDGE.md](../NO-BRIDGE.md) | No always-on computer? The two options that need none |

## Per TV

| TV | Guide | First test |
|---|---|---|
| Samsung (Tizen) | [SAMSUNG.md](SAMSUNG.md) | |
| LG (webOS) | [LG.md](LG.md) | |
| Roku | [ROKU.md](ROKU.md) | |
| Fire TV Stick (Fire OS) | [FIRE-TV-STICK.md](FIRE-TV-STICK.md) | |
| Fire TV on Vega OS | [FIRE-VEGA.md](FIRE-VEGA.md) | [FIRE-VEGA-TESTING.md](FIRE-VEGA-TESTING.md) |
| Hisense VIDAA | [VIDAA.md](VIDAA.md) | [VIDAA-TESTING.md](VIDAA-TESTING.md) |
| Philips with Titan OS | [PHILIPS-TITAN.md](PHILIPS-TITAN.md) | [PHILIPS-TITAN-TESTING.md](PHILIPS-TITAN-TESTING.md) |
| Older Philips (Saphi) | [PHILIPS-SAPHI.md](PHILIPS-SAPHI.md) | [PHILIPS-SAPHI-TESTING.md](PHILIPS-SAPHI-TESTING.md) |
| Panasonic Viera | [PANASONIC.md](PANASONIC.md) | [PANASONIC-TESTING.md](PANASONIC-TESTING.md) |
| VIZIO (SmartCast and VIZIO OS) | [VIZIO.md](VIZIO.md) | [VIZIO-TESTING.md](VIZIO-TESTING.md) |
| Apple TV | [APPLE-TV.md](APPLE-TV.md) | [APPLE-TV-TESTING.md](APPLE-TV-TESTING.md) |
| TiVo OS (JVC, Telefunken and other Vestel built sets) | [TIVO.md](TIVO.md) | `scripts/tivo-check.py` (read only, in TIVO.md) |
| Epson LS projectors | [EPSON.md](EPSON.md) | |

## For developers

| Guide | What it is for |
|---|---|
| [TEST-LAB.md](TEST-LAB.md) | Repeatable software/emulator checks, local compatibility reports, and what still needs a real TV |
| [MATTER-TESTING.md](MATTER-TESTING.md) | Test a Matter controller with virtual devices and `tests/matter_contract.py` |
| [WIDGET-SETTINGS-CONTRACT.md](WIDGET-SETTINGS-CONTRACT.md) | Contract for declaring per-widget settings in `tv-home/web/widget-caps.js` |
| [HOW-IT-WORKS.md](HOW-IT-WORKS.md) | How the parts fit together, privacy and safety, and the limits |
| [bridge/API.md](../bridge/API.md) | The TV bridge API: the contract for the phone remote and the TV home |
| [bridge/DEEPLINKS.md](../bridge/DEEPLINKS.md) | How the bridge opens a show on a Google TV, and what was tested on one TV |
| [on-tv/REAL-TV-TEST.md](../on-tv/REAL-TV-TEST.md) | The first test of on-TV mode on a real TV, for whoever runs it |
| [sync/README.md](../sync/README.md) | The tester's notes for two TVs, one show: how it works inside and every measurement |
| [tests/fake-player/README.md](../tests/fake-player/README.md) | A tiny Android app for the Keep watching simulation (tests only, never shipped) |
| [tv-home/web/backgrounds/CREDITS.md](../tv-home/web/backgrounds/CREDITS.md) | The background photos: place, photographer, licence and source |
