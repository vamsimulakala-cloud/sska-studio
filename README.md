# SSKA Studio - Created by Mulakaala Veeranjaneya Swamy
Original standalone app + website. Muse Space kadhu, Muse header ledhu.

## Files
- `frontend/` — website (Cloudflare Pages ki upload cheyandi): index.html, config.js, robots.txt, sitemap.xml
- `backend/` — API server (Render free Docker): app.py, Dockerfile, requirements.txt
- `render.yaml` — Render blueprint
- `SSKA-Studio-v2-original.apk` — Android app, frontend APK lone bundle ayindi (blank/Muse header rakunda, offline client tools pani chestayi)
- `apk/` — APK source + build-apk.sh (URL marchalante frontend/config.js lo API_BASE marchi rebuild)
- `test-proof/` — local test outputs

## Features (anni)
Subtitles (voice vini auto, 22 languages, SRT + subtitled MP4), Dubbing (vere language voice MP3 + dubbing video MP4),
Video+Audio Mix (replace/mix, volumes), Edit (trim, 9:16 Short, text overlay → MP4), Thumbnail JPG,
Caption+hashtags, Audio separate MP3, Mute video MP4, anni downloads MP4/JPG/MP3 (gallery lo kanipistayi).

## Free publish steps (user taps matrame)
1. Render.com free account (Google login tap) → New → Blueprint/Web Service → ee folder GitHub nunchi leda Docker deploy → URL vastundi (https://sska-studio-api.onrender.com lanti).
2. `frontend/config.js` lo API_BASE aa Render URL ki marchandi.
3. Cloudflare free account → Pages → Upload assets → `frontend/` folder upload → https://sska-studio.pages.dev vastundi.
4. Google Search Console free → property add (pages.dev URL) → verify → sitemap.xml submit → Request Indexing.
5. APK v2 install chesi first screen screenshot pampandi.

## Honest limits
- Render free: 15 min idle ayithe sleep, first request ki ~1 min wake, slow CPU, 512MB RAM.
  Long video subtitles/dubbing slow ga avuthayi; chinna videos best. Whisper tiny model (fast, konchem errors ravochu).
- Dubbing voices: English/Hindi Piper natural voice; Telugu ki espeak-ng voice (robotic ga untundi, Piper Telugu voice ledhu).
- Translation Argos offline free; anni language pairs perfect kadhu.
- AdMob real ads: mee AdMob App ID + banner unit ID kavali (invent cheyamu), APK v3 lo SDK tho pedatham. Income guarantee ledhu.
- Play Store: developer account paid, ippudu sideload APK matrame.
- Google indexing instant/guaranteed kadhu: days to weeks.
