# LinkedIn video

`trailer.json` is the storyboard for `deliverables/4-linkedin-video.mp4` (54 s, 1080p), made with the
app-trailer skill's engine from the real screenshots in `assets/screenshots/`. Every number in it is
from the data: performance ratio 1.69 / 1.46 / 1.14 (Q8), 101 of 5,832 hours quarantined (1.73 %),
137 tests.

    node <app-trailer>/engine/render.mjs trailer.json --sheet          # preview
    node <app-trailer>/engine/render.mjs trailer.json --out trailer.mp4
    ffmpeg -i trailer.mp4 -c:v libx264 -crf 23 -preset slow -pix_fmt yuv420p -movflags +faststart \
           -c:a aac -b:a 160k ../../deliverables/4-linkedin-video.mp4
