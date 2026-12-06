# El Faris El Abyad - video template (self-serve)

Config-driven motion graphics for the channel's formats: history episodes, match
previews, and the daily «رياضة العالم» / news Reels. Style approved by Ahmed Dec 3, 2026.

## Output spec (what the page agent needs)

MP4, H.264 video + AAC audio, 1080x1920 vertical, 24 fps, 25-30 s, about 4-5 MB.
Reference that uploaded fine to the page: the Dec 6 world Reel, 28.6 s, 4.2 MB.

## Files

```
render.py            engine: one JSON config -> one video
build.py             runner: chunked frame render + encode (use this)
configs/             one JSON per video; e10-v2.json is the worked example
assets/logo_circle.png   Ahmed's logo, transparent circle (watermark + end card)
assets/tifo1.jpg, tifo2.jpg   public-domain Zamalek crowd photos (Wikimedia Commons)
```

## Recipe: render one Reel

```bash
# 0) deps (already on the box): python3 + Pillow (with raqm), ffmpeg, Noto fonts,
#    and edge-tts for the voiceover:  pip install --user edge-tts
export PATH=$PATH:$HOME/.local/bin

# 1) voiceover (Egyptian Arabic, ~15-17 s of speech for a 25 s Reel)
edge-tts --voice ar-EG-ShakirNeural --rate=-4% --text "نص التعليق هنا" --write-media /tmp/vo.mp3
ffprobe -v error -show_entries format=duration -of default=nw=1 /tmp/vo.mp3

# 2) write configs/<name>.json (shape below), captions dur = voiceover dur + 0.5

# 3) render frames in chunks (about 300 frames per 2-minute call)
python3 build.py frames configs/<name>.json /tmp/frames_<name> 0 300
python3 build.py frames configs/<name>.json /tmp/frames_<name> 300 900

# 4) encode
python3 build.py encode configs/<name>.json /tmp/frames_<name> /tmp/<name>-silent.mp4

# 5) mux the voiceover: intro is 1.5 s, so delay the audio by 1500 ms and pad
ffmpeg -y -i /tmp/<name>-silent.mp4 -i /tmp/vo.mp3 \
  -filter_complex "[1:a]adelay=1500|1500,apad[a]" -map 0:v -map "[a]" \
  -c:v copy -c:a aac -b:a 128k -shortest /downloads/<name>.mp4
```

Caption: a UTF-8 .txt next to the mp4, max 2 hashtags, no source lines, no outlet names.

## Arabic text: already shaped correctly

The engine draws every string with Pillow + libraqm (`direction="rtl"`,
`language="ar"`), which joins letters and applies bidi before pixels are written.
Do NOT use ffmpeg `drawtext` for Arabic - it does not join or shape. If you ever
render text with libass instead, an .ass file shapes Arabic too. Verified: the
E10 sample frames show joined, right-to-left Arabic on every card.

## Config shape

```json
{
  "out": "/downloads/my-reel.mp4",
  "photos": ["assets/tifo1.jpg", "assets/tifo2.jpg"],
  "scenes": [
    {"type": "intro",    "dur": 1.5},
    {"type": "hook",     "dur": 2.5, "photo": 0, "dx": -0.28,
     "kicker": "الحلقة ١٠ - الأخيرة", "text": "١٥ دوري و٥ أفريقيا"},
    {"type": "captions", "dur": 17.4, "photo": 1, "dx": -0.28,
     "lines": ["سطر أول", "سطر تاني", "سطر تالت"]},
    {"type": "endcard",  "dur": 3.5, "question": "إيه رأيك؟", "cta": "اكتب في الكومنتات"}
  ]
}
```

Scene types: `intro` (1.5 s white logo flash), `hook` (photo + kicker + huge
pop-in line), `titlecard` (hook + `sub`), `matchcard` (`comp`, `team_a`,
`team_b`, `time`, `sub`), `panels` (`header` + numbered `items`), `newscards`
(`header` + items with `title`, `sub`, `tag` - the news-Reel workhorse),
`captions` (`lines`, one at a time, with a progress bar), `endcard` (white,
logo halo, `question` + `cta`). `dx`/`dy` pan the photo; `zoom: [z0,z1]` sets
the Ken Burns move.

For a news Reel: intro 1.5 -> newscards 3-4 items (about 6 s each) -> endcard 3.5.
For a history ep: intro 1.5 -> hook 2.5 -> captions = voiceover + 0.5 -> endcard 3.5.

## Hard rules (do not change)

- No broadcast footage, no recorded ultras chants, no official club crest.
- No source lines, outlet names or credits in the video or the caption.
- Logo watermark top-left on every scene; white-background logo intro on history
  eps and the world/news Reels.
- Egyptian Arabic only in on-screen text; use Arabic-Indic digits (٠١٢٣٤٥٦٧٨٩)
  and a plain hyphen, never a bullet - the Noto Arabic fonts lack some symbols.
