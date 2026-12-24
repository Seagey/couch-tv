# Extra scenes

Five ready-made scenes for the Night look, each with its clock already placed. They are not built into the app, so
they add nothing to its size: take the ones you like.

| New York dusk (`nyc`) | Dubai sunset (`dubai`) | Autumn garden (`autumn`) |
|---|---|---|
| ![New York skyline at dusk](scene-nyc.jpg) | ![Dubai skyline at sunset](scene-dubai.jpg) | ![Red maples over a pond](scene-autumn.jpg) |

| Lake Tahoe (`tahoe`) | Sunset sea (`sea`) |
|---|---|
| ![Lake Tahoe from above](scene-tahoe.jpg) | ![Waves at sunset](scene-sea.jpg) |

## Use them

1. Copy the scene's files (`scene-<id>*`) into `tv-home/web/backgrounds/mine/`.
2. Add its entry to `home.my_scenes` in `config.json`. All five:

```json
"my_scenes": [
  {"id": "nyc", "name": "New York dusk", "cutout": true, "clock": {"y": 0.2, "size": 0.42, "font": "inter", "weight": 600}},
  {"id": "dubai", "name": "Dubai sunset", "cutout": true, "clock": {"y": 0.18, "size": 0.42, "font": "inter", "weight": 600}},
  {"id": "autumn", "name": "Autumn garden", "clock": {"y": 0.14, "size": 0.42, "font": "inter", "weight": 600}},
  {"id": "tahoe", "name": "Lake Tahoe", "cutout": true, "clock": {"y": 0.13, "size": 0.42, "font": "inter", "weight": 600}},
  {"id": "sea", "name": "Sunset sea", "cutout": true, "clock": {"y": 0.16, "size": 0.42, "font": "inter", "weight": 600}}
]
```

3. Put it on the TV as in [Make your own home scene](../docs/MAKE-A-SCENE.md).

## Where the photos come from

Given by a contributor (syedhabibtirmizi), who says they are royalty free. The photographers and the pages they came
from were not recorded, so they are not credited here. If one is yours, open an issue and it will be credited or
taken out.
