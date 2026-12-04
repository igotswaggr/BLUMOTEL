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
2. Click **Spotify setup** in BLUMOTEL. It opens the BLUMOTEL folder and creates a blank `.env` for you.
3. Fill it in like `.env.example`, save it, and click **Fetch Track**. No restart needed.

**Playlists (optional):** in your Spotify app's settings, add `http://127.0.0.1:8888/callback` as a Redirect URI. BLUMOTEL asks you to sign in once. Spotify only shares songs from playlists you own or collaborate on.

> Never share or upload your `.env`. It holds your Spotify secret.

---

## How to use

1. **Track:** paste a Spotify song or playlist link and click **Fetch Track**. BLUMOTEL searches YouTube for the song automatically.
2. **Source:** pick the right YouTube result and click **Download source**, or use a file from your computer.
3. **Clip:** drag the **Start** and **End** sliders. The video jumps to that spot so you can see where you are. Click **Preview clip** to watch and hear it.
4. **Export:** click **Export MP4**. A soft chime plays when it's done, and the caption is copied to your clipboard automatically. **Open folder** takes you to the video.

The caption looks like this:

```
Song Title - Main Artist, Featured Artist (Year) ★
```

Featured artists are moved out of the title, and labels like "Remastered" or "Deluxe Edition" are removed. You can edit any field, and change or remove the ★ at the end.

---

## Features

- **Custom cover:** use your own picture instead of the Spotify album cover.
- **Palettes:** pastel colour themes, Rainbow, or make your own. Light, Dark, or match your computer.
- **Fits any window:** the layout rearranges itself for small or large windows.
- **Any language:** song titles with accents or other alphabets work fine.
- **Updates itself:** see below.

---

## Updates

BLUMOTEL checks this GitHub page every time it opens. When there's a new version, it shows **"Updating BLUMOTEL…"**, installs it and restarts, so you always have the latest version. No internet? It just opens normally.

Your `.env`, settings and exported videos are never touched by updates.

**For the owner:** anything pushed to the `main` branch reaches every installed copy the next time it opens.

---

## Troubleshooting

- **"FFmpeg was not found":** run `BLUMOTEL.bat` (Windows) or the Mac install command again.
- **Spotify errors:** click **Spotify setup** to see which keys are missing.
- **BLUMOTEL won't start:** the error is saved in `%APPDATA%\BLUMOTEL\error.log` (Windows) or `~/Library/Application Support/BLUMOTEL/error.log` (Mac).
- **Turn off the export chime:** set `"export_sound": false` in `preferences.json` (same folder as the error log).
- **Where are my videos?** In `Videos\BLUMOTEL` (Windows) or `Movies/BLUMOTEL` (Mac), unless you chose another folder.
