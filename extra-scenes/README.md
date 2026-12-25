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

All five are from Unsplash, used under the [Unsplash License](https://unsplash.com/license): free to use, change and
share, with no permission needed. It does not allow selling a photo without changing it significantly, or collecting
photos to build a service like Unsplash. Resized and cropped to 1920x1080 for the TV.

| File | Photo | Photographer | Licence | Source |
|---|---|---|---|---|
| scene-nyc.jpg | Lower Manhattan at dusk, New York | NIR HIMI | Unsplash License | https://unsplash.com/photos/a-view-of-a-city-at-night-from-across-the-water-xok1MFQjjAk |
| scene-dubai.jpg | Dubai skyline at sunset | Mohammed Nasim | Unsplash License | https://unsplash.com/photos/silhouette-of-city-buildings-during-sunset-mYBW4f27CU8 |
| scene-autumn.jpg | Autumn trees over a pond, Takasaki, Japan | Lucas Calloch | Unsplash License | https://unsplash.com/photos/red-and-green-trees-beside-river-during-daytime-P-yzuyWFEIk |
| scene-tahoe.jpg | Emerald Bay, Lake Tahoe, California | Fabian Quintero | Unsplash License | https://unsplash.com/photos/emerald-bay-state-park-aerial-view-UWQP2mh5YJI |
| scene-sea.jpg | Waves at sunset | Justin Campbell | Unsplash License | https://unsplash.com/photos/seaside-city-during-daytime-j47OsrPXqro |

`scene-<id>-fg.webp` (the cut-out drawn over the clock) and `scene-<id>-glass.jpg` (the blurred copy behind the clock's
glass) are made from the same photos, so the same credits and licence apply.
