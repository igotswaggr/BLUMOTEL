# BLUMOTEL

A desktop app for making **@blumotel** music clips, for Windows and Mac.

Paste a Spotify link, and BLUMOTEL fills in the song's title, artist, year and cover, finds the song on YouTube, lets you trim it with a live video preview, and exports an MP4 with a ready-to-post caption. It never posts anything for you.

---

## Install

### Windows
1. Download **`BLUMOTEL.bat`** and double-click it. If Windows warns you, click **More info → Run anyway**.
2. The first time, it installs everything BLUMOTEL needs (Python, FFmpeg and the app itself) and adds a **BLUMOTEL** shortcut to your Desktop and Start menu. No admin rights needed.
3. After that, just open BLUMOTEL from the shortcut.

### Mac
Paste this into **Terminal** and press Return:

```
bash -c "$(curl -fsSL https://raw.githubusercontent.com/igotswaggr/BLUMOTEL/main/BLUMOTEL.command)"
```

It installs everything (using Homebrew; it asks first) and creates **BLUMOTEL.app** in `~/Applications`, plus a Desktop shortcut.

---

## Spotify keys

BLUMOTEL needs a free Spotify developer key, kept in a file called **`.env`**.

1. Create an app at [developer.spotify.com/dashboard](https://developer.spotify.com/dashboard) and copy its **Client ID** and **Client Secret**.
2. Click **Spotify setup** in the ⚙ menu. It shows which keys are found, creates a blank `.env` for you, and has a button to open the BLUMOTEL folder.
3. Fill it in like `.env.example`, save it, and click **Fetch**. No restart needed.

**Playlists (optional):** in your Spotify app's settings, add `http://127.0.0.1:8888/callback` as a Redirect URI. BLUMOTEL asks you to sign in once. Spotify only shares songs from playlists you own or collaborate on.

> Never share or upload your `.env`. It holds your Spotify secret.

---

## How to use

1. **Track:** paste a Spotify song or playlist link at the top and click **Fetch**. The whole app takes on the album cover's colours, and BLUMOTEL searches YouTube for the song automatically.
2. **Source:** pick the right YouTube result (each one shows its thumbnail). Under **Download as**, choose **Video** (to trim or crop the video) or **Audio (MP3)** (just the sound, with the Spotify cover as the picture), then click **Download** (or double-click the result). You can also click the empty video screen to use a file of your own.
3. **Cut:** drag the two handles on the filmstrip. The video jumps to that spot so you can see where you are; the round ‹ › buttons fine-tune by the chosen step. Click the video, **Preview cut** or press Space to watch and hear it. Picture and sound play in sync.
4. **Export:** click **Export MP4**. A chime plays, the caption is copied to your clipboard, and **Show in folder** takes you to the video.

The numbered steps along the top tick themselves off as you go. **Edit details** lets you change the title, artist, album or year.

The caption looks like this:

```
Song Title - Main Artist, Featured Artist (Year) ★
```

Featured artists are moved out of the title, and labels like "Remastered" or "Deluxe Edition" are removed. You can edit any field, and change or remove the ★ at the end.

---

## Features

- **Caption library:** every exported caption is saved in the **Library** tab, newest first. Search it, click one to copy it, or right-click to show its video or delete it. Captions from an old `captions.txt` are brought in automatically the first time, and **Import captions.txt…** adds others.
- **Colours from the cover:** each song's album cover sets the app's colours. The sun / moon button switches Night and Day; the ⚙ menu also has **Match computer**.
- **Sound sync:** if the preview's sound ever seems early or late on your computer, nudge it in ⚙ → Sound sync. Exported videos are not affected.
- **Crop:** on the Cut page, click **Crop** and pick a shape (9:16, 4:5, 1:1, 16:9, Free or Full). Drag the box to move it and drag a corner to resize it, then click **Done**. The preview shows the cropped picture, and the export uses it. Your last shape is remembered; each new video starts uncropped.
- **Custom cover:** use your own picture instead of the Spotify album cover.
- **Playlists:** filter the list by **Clipped** / **Not clipped** to see which songs you've already made.
- **Fits any window:** on smaller windows the caption column slides in from the side.
- **Any language:** song titles with accents or other alphabets work fine.
- **Updates itself:** see below.

---

## Updates

BLUMOTEL checks this GitHub page every time it opens. When there's a new version, it shows **"Updating BLUMOTEL…"**, installs it and restarts, so you always have the latest version. No internet? It just opens normally.

Your `.env`, settings, caption library and exported videos are never touched by updates.

**For the owner:** anything pushed to the `main` branch reaches every installed copy the next time it opens.

---

## Troubleshooting

- **"FFmpeg was not found":** run `BLUMOTEL.bat` (Windows) or the Mac install command again.
- **Spotify errors:** click **Spotify setup** to see which keys are missing.
- **BLUMOTEL won't start:** the error is saved in `%APPDATA%\BLUMOTEL\error.log` (Windows) or `~/Library/Application Support/BLUMOTEL/error.log` (Mac).
- **Turn off the export chime:** use the switch in the ⚙ menu.
- **Where are my videos?** In `Videos\BLUMOTEL` (Windows) or `Movies/BLUMOTEL` (Mac), unless you chose another folder.
