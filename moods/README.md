# Mood music

One folder per mood. A scene in a script names a mood (`"mood": "love"`), and the music under the voice
follows it: scenes in a row with the same mood share one track, and when the mood changes the old track
fades out while the new one fades in (2 seconds). A scene with no mood keeps the mood before it. If no
scene names a mood, the tool uses `MUSIC_DIR` as before.

| # | Mood | Use it for | Tracks |
|---|------|------------|--------|
| 1 | `calm` | an ordinary day, before anything goes wrong; a short rest | Infinite Peace, River Meditation, Slice of Life |
| 2 | `love` | the person worth saving, a memory, a warm moment (piano) | Lovely Piano Song, Nostalgic Piano, Piano Magic Motive |
| 3 | `unease` | something is a little wrong: a smell, a silence, an odd detail | Hidden Truth, Deep Tones, Mysterious Lights |
| 4 | `tension` | danger is near, sneaking, waiting, a door about to open | Horror Suspense, Driving Concern, Dark Hallway |
| 5 | `action` | running, fighting, a chase, the adrenaline rush | Action Strike, Night Attack, Guerilla Tactics |
| 6 | `horror` | the worst is seen: the outbreak, the bodies, the thing in the dark | Dawn of the Apocalypse, The Land of the Dead, Creepy Hallow |
| 7 | `grief` | someone is lost, a goodbye, guilt | After the End, Painful Disorientation, Go On Without Me |
| 8 | `hope` | a way out, a light, a reunion | Finally See The Light, Cornfield Chase, Elevate Inspirate |
| 9 | `mystery` | a clue, a secret, a twist being set up, a hook line | Footsteps in the Attic, Satin Danger, The Drama |
| 10 | `resolve` | the hero decides to go back, to fight, to save them | Heroic Adventure, Final Step |
| 11 | `silence` | no music at all, for the biggest moment (no folder) | |

## Adding a track

Put it in the mood's folder. The tool picks one track from the folder at random for each run of scenes.
Keep every track at the same loudness, so a mood change never jumps in volume. This command cuts the
silence at the start, keeps at most 150 seconds, fades the end and sets -23 LUFS:

```bash
ffmpeg -i in.mp3 -vn -af "silenceremove=start_periods=1:start_threshold=-45dB,atrim=0:150,loudnorm=I=-23:TP=-2" \
  -map_metadata -1 -c:a libopus -b:a 64k moods/<mood>/<name>.ogg
```

Only add music you may share in a public repository (CC0 or public domain). Mixkit and Pixabay tracks
may not be shared this way: keep those in `MUSIC_DIR`, outside the repository.

## Source and licence

All tracks come from FreePD (freepd.com, now closed), through its mirror at
https://a.ocv.me/pub/stuff/music/freepd/ whose README copies FreePD's legal note: "This music is all
licensed CC0 1.0 Universal Public Domain Dedication" (https://creativecommons.org/publicdomain/zero/1.0/).
No credit is required. The files here were cut to at most 150 seconds, levelled to -23 LUFS and saved as Opus.
