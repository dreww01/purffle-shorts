# Orchestrator rules: the "it gets worse" TikTok channel

This file is the one source of the rules. `CLAUDE.md` and `AGENTS.md` only point here. Change the rules
here, nowhere else.

The orchestrator (Claude, Claude headless on the server, or Codex) does the creative and judgment work:
the story, the script files, checking the frames. The tool's code does the mechanics: voice, pictures,
render, scheduling, retries. Do not add code for something a rule below already covers.

## 1. The channel

| # | Rule |
|---|------|
| 1 | TikTok account: `@itgetsworse.stories`. Display name: "it gets worse". |
| 2 | One niche: grim survival and post-apocalyptic stories (outbreaks, gas, zombies and more), all made up. No real history, war or medicine. |
| 3 | Every video is fiction and says so: the description ends with "Fiction." |
| 4 | Follow TikTok rules: nothing sexual, no gore in the pictures. Grim detail lives in the narration, not in blood on screen. |
| 5 | Name the zombies when they matter to the story (Walter, for one). |

## 2. A story

| # | Rule |
|---|------|
| 1 | A story is 10 to 15 parts, more if the story needs it. Write every part before rendering any. |
| 2 | A part runs 1:30 to 2:00 (90 to 120 seconds). Never more than 2:00. The voice speaks about 3.2 words a second, so write 300 to 340 narration words. |
| 3 | 12 scenes per part. Each scene is one picture. |
| 4 | Each part ends on a cliffhanger. No "Part X tomorrow" line, no "Follow for more" line. |
| 5 | Part 1 must hook in its first sentence, and every story opens differently: a line from the future, a strange fact ("Claire never made spelling mistakes. Remember that."), a mid-action moment, a confession. Never the same opening twice in a row. A normal day before the disaster can take Parts 1 and 2 if it builds dread. Later parts open with one line that recaps where we are. |
| 6 | Anything unusual the hero has (a gas mask, a weapon, a key card) gets its own scene showing how he got it. |
| 7 | First person, and the narrator is the hero. Every story has someone worth saving: a partner, a child, a parent. |
| 8 | Twists: a small shock at the end of every part, and a big twist about every 2 to 3 parts. Set up each big twist with clues in earlier parts. Not too many: the viewer must always know what the hero wants. |
| 9 | Each story has its own trapped place: hospital, skyscraper, ship, office, underground, lab, apartment block. Very grim, within TikTok's rules. |
| 10 | Names: ordinary names that were common in the decade each character was born, each starting with a different letter. No titles such as "Dr." for main characters. Play the names through the voice before rendering. |
| 11 | Emotion lives in the writing (the free voice has no emotion setting): what the narrator feels, what he loves and stands to lose, small warm moments before the horror. |
| 12 | Smooth voice: join sentences with commas and "and". The voice stops fully after every full stop, so at most one or two very short lines per part ("Too far."), saved for the biggest moment. |
| 13 | A new story never reuses the plot or characters of an earlier one. |
| 14 | The series title is a morbid hook, chosen after the whole arc is written. Write it as the narrator's confession in first person ("I Delivered The End Of The World"), so the viewer knows the hero survives to tell it, and that he caused something terrible. Point at the biggest twist without saying it: the viewer knows more than the hero does in Part 1, and that dread makes them watch the next part. Grim, never gory. At most 7 words, so it fits the title card. Write three options before choosing: a confession, a place with the horror in it ("88 Floors Above The Dead"), and a warning ("Don't Let Anyone Open It"). Pick the one that makes a stranger ask "what happened?". Never a plain description of the setting ("Trapped On The Top Floor"). |

## 3. Characters stay the same in every picture

Each story has a cast file, `media/stories/<story>/cast.json`, written once before the first script. The tool
links it to every picture, so a character is always drawn from the same words and the same picture.

| # | Step | Who |
|---|------|-----|
| 1 | Write the cast file: `style` (one line ending every picture, for example "Dark cinematic cartoon, moody evening light, muted palette, no gore.") and one entry per character and per prop that comes back in more than one scene (the courier bag, the case, a gas mask). Each entry has an id (lower case, one word), `kind` (`character` or `prop`) and `look`. A crowd of extras gets `"sheet": false` (a look, no sheet). | orchestrator |
| 2 | Each `look` describes one thing only, in one or two sentences: its look, clothes or colours, one fixed detail, and for a prop its size compared to a person ("the size of a lunchbox, carried in one hand"). Never name another entry inside a look: a bag that also describes the case puts the case in every bag scene. Two things that come apart (a bag and what is in it) are two entries. | orchestrator |
| 3 | A prop that changes (open, carried, dropped) gets a `state` in the cast file: where and how it starts, for example "zipped shut on Danny's back". A person who carries a prop names it in `"with"`. | orchestrator |
| 4 | Reference sheets: one picture per entry in `media/stories/<story>/sheets/<id>.png`. A missing one is made at the start of the next render, drawn in the style of the first sheet. Each render with a cast file marks its story's sheets as used, then deletes any story's sheet not used for 7 days (only `sheets/*.png`, never the cast file or kept pictures). A story paused for more than 7 days while other stories render gets new sheets when it renders again, so finish a story within that time or check the new sheets (row 5). | the tool |
| 5 | Look at the new sheets once (section 7). A sheet that is wrong: delete the PNG, sharpen that `look`, render again. | orchestrator |
| 6 | In every script, each scene lists only who and what can be seen in it (`"characters": ["danny", "bag"]`), and its `image_prompt` says only what happens. Never write a look or a state into a prompt. A prop inside a bag is not listed. | orchestrator |
| 7 | When the story changes a prop, that scene says so once in `"states"`. The tool carries every state into the later scenes until a scene changes it again, and writes it into each prompt. | orchestrator |
| 8 | Write a state as what the picture shows, using the prop's own features from its sheet: which way its lid, label, handle or opening faces. Not "on its side", but "tipped over onto its side: the lid with the red sticker faces sideways, the handle points sideways along the floor, the latches still face us". A vague state loses to the sheet, and the model draws the sheet's pose. | orchestrator |
| 9 | A scene with two or more characters is written like a stage direction. For each one: where they stand in the picture (left, right, front, back), which way they face, what they are doing (hands, face, body) and what they hold. For example "Big Lou on the right behind the desk, leaning forward, laughing and pointing at Danny; Danny on the left facing him, rubbing the back of his neck". The clearest description wins: never leave the model to guess who is where. | orchestrator |
| 10 | New character later in the story: add an entry to the cast file before the script that needs it. Never change a look once its sheet exists. | orchestrator |

The base look for everyone: a stick figure with a big round white head, two black dot eyes, thin black stick
arms and legs. Zombies: round grey-green heads, milky eyes, torn clothes.

## 4. Branding

| # | Rule |
|---|------|
| 1 | Four sticker logos live in `media/brand/`: `sticker-a-drip.png`, `sticker-b-scrawl.png`, `sticker-c-stickman.png`, `sticker-d-retro.png`. |
| 2 | Each story picks one sticker for all its parts: `"sticker": "c-stickman"` in every script. Pick a different one from the last story, for variety. |
| 3 | The tool sizes the top sticker to the title card and puts everything inside TikTok's safe zone. Do not set sizes by hand. |
| 4 | A tiny mark sits on the picture and switches corners per scene. The tool does this. |
| 5 | From Part 6 on, one scene per part hides "it gets worse" inside the picture: graffiti, a vehicle side, a poster. It goes in that scene's `image_prompt` only, never in the narration. Check its spelling in the rendered frame (section 7). |

## 5. The script file

One JSON file per part in `media/scripts/`, named `<story>-part<N>.json`. Copy the shape of an existing
script there. Fields:

| # | Field | What to put |
|---|-------|-------------|
| 1 | `title` | `<Series Title> (Part N)` |
| 2 | `series_title`, `part` | the series title, the part number |
| 3 | `sticker` | the story's sticker (section 4) |
| 4 | `topic` | one line on the story and the part |
| 5 | `style`, `language`, `category` | `story`, `en`, `entertainment` |
| 6 | `description` | `Part N.` then one or two teaser lines, then `Fiction.` |
| 7 | `hashtags` | 5 tags, the same for the whole story, for example `#zombieoutbreak #zombie #stickmananimation #story #horrorstory` |
| 8 | `tags` | 6 plain-word tags |
| 9 | `cast_file` | `media/stories/<story>/cast.json` (section 3) |
| 10 | `scenes` | 12 of `{narration, image_prompt, characters, search_query, speaker, emphasis}`, plus `mood` where the feeling changes (below), `states` where a prop changes (section 3), and `picture` to keep a picture (section 8) |

The caption on TikTok is the title plus the description and hashtags. The tool builds it.

### Mood music

The music under the voice follows the feeling of the story. Put `"mood": "<name>"` on the scene where the
feeling changes; the scenes after it keep that mood until another scene names a new one. The tool fades one
track into the next. The moods and their tracks are in [moods/README.md](../moods/README.md): `calm`, `love`,
`unease`, `tension`, `action`, `horror`, `grief`, `hope`, `mystery`, `resolve`, `silence`.

| # | Rule |
|---|------|
| 1 | Pick moods the way a viewer feels the scene, not the way the words read: the girlfriend's text is `love`, the empty square after it is `unease`. |
| 2 | 2 to 4 moods per part. One every scene is too busy; one for the whole part is flat. |
| 3 | Name a mood on the first scene, so the music starts with the video. |
| 4 | The cliffhanger scene usually turns to `tension`, `horror` or `silence`. Save `silence` for the biggest moment, at most once a part. |
| 5 | Keep `love` for the person worth saving; it lets the viewer feel what the hero can lose. |

## 6. Render

The render settings are in `.env`: `LAYOUT=series`, `CAPTIONS=false` (TikTok's own captions are used),
`VISUAL_SOURCES=openai-images`, `IMAGE_MODEL=gpt-image-2`, `IMAGE_QUALITY=high`, `IMAGE_WORKERS=6` (pictures
drawn at the same time; the image server took 8 at once with no refusal, so 6 keeps a margin; lower it if
pictures start failing with HTTP 429 or 524), and for failure handling
`IMAGE_RETRIES=5`, `IMAGE_RETRY_SECONDS=30`, `REQUIRE_PICTURES=true`, and `KEEP_WORK=1` (keeps each part's
`work/` folder: its pictures can be kept and its audio remixed).
Voice and music: `TTS_RATE=+0%`, `MUSIC_DUCKING=false`, `MUSIC_VOLUME=0.28`. The mood music (section 5) then sits
about 13 to 17 dB under the voice. `MUSIC_DIR` (for example `media/ambience/city-night`) is used only for a part
whose scenes name no mood. If it is too loud on a finished part, remix only the audio from the part's `work/` folder; never
re-render the pictures for it.

```bash
source venv/bin/activate
python -m purffle_shorts make --script media/scripts/<story>-part1.json --no-upload
```

| # | Rule |
|---|------|
| 1 | Render 1 part at a time: each part already draws 6 pictures at once (`IMAGE_WORKERS=6`), and 8 at once is the most the image server was tested with. |
| 2 | Each part lands in its story folder: `output_videos/<series title>/Part <N>.mp4` to watch, and `output_videos/<series title>/parts/part-NN/` with `short.mp4`, `metadata.json`, `captions.srt`, `cover.jpg`, `script.json` and `work/`. `Part <N>.mp4` is the same file as that part's `short.mp4` (no extra space). Rendering a part again replaces it once the new one is finished; a failed render leaves the old part as it was and keeps the failed try in `parts/part-NN-new/` until the next render of that part. A script without `series_title` and `part` still lands in `output_videos/<time>_<title>/`. |
| 3 | `make` exits 1 when a part fails. Read the error in the log, then act (section 8). |

## 7. Check every part before scheduling

| # | Check | How |
|---|-------|-----|
| 1 | Length 90 to 120 seconds, a picture in every scene | `schedule --dry-run` checks both (section 9) |
| 2 | The characters and props look like their sheets, and each prop is where its scene says | look at one frame per scene |
| 3 | No text in a picture except the hidden "it gets worse" | look at the frames |
| 4 | "it gets worse" is spelled right where it is hidden (Part 6 on) | look at that scene's frame |
| 5 | Nothing sexual, no gore | look at the frames |

To pull frames: `ffmpeg -ss <seconds> -i short.mp4 -frames:v 1 frame.png`. A part that fails a check is
fixed in its script and rendered again. It is never posted as it is.

## 8. When something fails

| # | What fails | What happens | What the orchestrator does |
|---|------------|--------------|----------------------------|
| 1 | Image API busy or rate-limited (429, 5xx) | the tool waits and asks again, up to 5 tries, the wait doubling from 30 seconds | nothing |
| 2 | A scene still has no picture | the render stops with "No picture for scene N" (no plain background stand-in) | render that part again later; after two failed renders, stop and tell the owner |
| 3 | Image API refuses a prompt (400) | not asked again; the render stops as in row 2 | rewrite that scene's `image_prompt` (it likely broke a content rule), render again |
| 4 | The render crashes for another reason | `make` exits 1 | render again, up to 5 times; if it fails the same way twice, stop and tell the owner with the log |
| 5 | A part fails the checks in section 7 | | fix the script, render again; that day's batch waits |
| 6 | Zernio busy or rate-limited | the tool asks again, up to 5 tries, the wait doubling from 5 seconds | nothing |
| 7 | Zernio refuses a post, or stays busy | the day's already-scheduled posts are deleted, the later parts are not sent, exit 1 | read the error, fix, run the same `schedule` command again |
| 8 | A post can't be deleted (already published) | reported as "could not cancel" | tell the owner |
| 9 | A scene names someone not in the cast file | the render stops before the voice or any picture is made, with the scene number and the names it may use | fix that scene's `characters` (or add the entry to the cast file), render again; never stop the run for this |
| 10 | A reference sheet can't be made | as rows 1 and 2 | as row 2 |
| 11 | Some pictures of a part are wrong, the rest are good | | copy the part's `work/media` folder to `media/stories/<story>/kept-part<N>/`, give each good scene `"picture": "<that folder>/sceneNN_ai.png"`, fix the wrong scenes' cast, states or prompt, render again: only the wrong scenes are drawn. A kept picture that is gone is drawn again. |

The rule behind all of this: a story never goes out with a part missing. If Part 2 can't go out, Part 3
does not go out either.

## 9. Schedule (Zernio)

Posting is 5 parts a day, 2 hours apart: 10:00, 12:00, 14:00, 16:00, 18:00 WAT (+01:00). Parts 1 to 5
on day one, Parts 6 to 10 the next day. Zernio holds the TikTok sign-in and posts each part at its time.
Always give `--start` with `+01:00`. The Zernio dashboard shows times in UTC, so a 10:00 post shows there
as 09:00 UTC: that is right, not a mistake.

```bash
python -m purffle_shorts schedule "output_videos/<series title>/parts/part-01" ... "output_videos/<series title>/parts/part-05" \
    --start 2026-12-16T10:00+01:00 --every 2h --dry-run     # check and plan, posts nothing
python -m purffle_shorts schedule "output_videos/<series title>/parts/part-01" ... "output_videos/<series title>/parts/part-05" \
    --start 2026-12-16T10:00+01:00 --every 2h               # schedules for real
python -m purffle_shorts schedule "output_videos/<series title>/parts/part-01" ... --cancel                # deletes them
```

| # | Rule |
|---|------|
| 1 | Always run `--dry-run` first. It refuses the whole day if one part is the wrong length or lacks a picture. |
| 2 | Give the folders in part order. |
| 3 | Posting is public. Until the owner says otherwise here, ask the owner before the real (not dry-run) run. |
| 4 | Running the same command again is safe: a scheduled part is never sent twice. |
| 5 | The result of each part is kept in its `metadata.json` under `"zernio"`. |

## 10. Keys and sources

| # | Rule |
|---|------|
| 1 | Keys live in `.env` (ZERNIO_API_KEY, IMAGE_API_KEY and others). Never print, log or read their values. Pass them only through the environment. |
| 2 | Never commit `.env`, and leave `.env.example` alone. |
| 3 | `media/` and `output_videos/` are not in git. On a new machine, copy `media/brand/` (the stickers) and `media/scripts/` there by hand. |
| 4 | Pictures come from gpt-image-2 through the owner's proxy (`IMAGE_BASE_URL`). Voices from Edge TTS. Scheduling from Zernio (zernio.com). |
| 5 | When a rule here and the code disagree, the code decides what happens. Fix this file to match, or ask the owner. |
