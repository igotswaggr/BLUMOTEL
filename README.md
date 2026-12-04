# BLUMOTEL

Windows 10/11 and macOS desktop app (Python + Tkinter) for preparing music clips for **@blumotel**.
Spotify supplies every caption detail; YouTube is only used to find and download the audio/video. The app never posts to X.

> **Source + installer kit - no prebuilt EXE.** It has not been run on Windows or with a real Tk window by the author;
> see "What was and was not tested" at the bottom.

## Put BLUMOTEL on GitHub (once) - every PC then updates itself
1. Create a **public** repository on GitHub, e.g. `BLUMOTEL` (public, so the app can download updates without a password).
2. The repository is already set to **github.com/igotswaggr/BLUMOTEL** in `update.json`, `BLUMOTEL.bat` and
   `BLUMOTEL.command`. If you use a different name, change it in those three files.
3. Upload everything in this folder to the repository's `main` branch (GitHub Desktop or `git push` keep the Mac script
   executable; the web uploader also works). Your `.env` is listed in `.gitignore` and is never uploaded - keep it that way,
   it holds your Spotify secret.

From then on, **whenever you push a change to `main`, every installed BLUMOTEL updates itself the next time it opens**:
it checks GitHub (one tiny request), downloads the new version if there is one, shows "Updating BLUMOTEL...", re-installs
Python packages if `requirements.txt` changed, and restarts. The status bar then says "BLUMOTEL was updated...". While the app
is open it also checks every 3 hours and says when a new version is waiting. No internet? It simply opens the installed version.
Updates never touch `.env`, the `.venv` Python environment, FFmpeg files in `ffmpeg/`, or your settings and exports.
To turn updates off on one PC, set `"enabled": false` in that PC's `update.json`.

## Install on Windows (double-click, no Terminal)
1. Download **`BLUMOTEL.bat`** from your GitHub repo (or the whole repo ZIP) and double-click it. Windows may warn about a
   downloaded file - choose **More info > Run anyway**.
2. First time it installs Python and FFmpeg with winget if missing, downloads BLUMOTEL into `%LOCALAPPDATA%\Programs\BLUMOTEL`,
   installs the Python packages into its own `.venv`, and creates Desktop + Start-menu shortcuts. No admin rights needed.
3. Credentials: put your `.env` (or `_env`) next to `BLUMOTEL.bat` before running it, or later into
   `%LOCALAPPDATA%\Programs\BLUMOTEL`. See `.env.example`.
4. After that, open **BLUMOTEL** from the Desktop/Start menu (or double-click `BLUMOTEL.bat` again - it just opens the app).

Optional: `build_windows.bat` builds a standalone `dist\BLUMOTEL.exe` (that build does **not** auto-update);
`run_blumotel_debug.bat` shows a console if something will not start (errors also go to `%APPDATA%\BLUMOTEL\error.log`).

## Install on a Mac (macOS 10.13+; Apple Silicon or Intel)
Easiest - paste this into **Terminal** (no download, no security prompts):

    bash -c "$(curl -fsSL https://raw.githubusercontent.com/igotswaggr/BLUMOTEL/main/BLUMOTEL.command)"

Or download the repo ZIP and double-click **`BLUMOTEL.command`** (first time: right-click > **Open**). If macOS says it
cannot be executed, run `bash ~/Downloads/BLUMOTEL-main/BLUMOTEL.command` in Terminal instead.
First time it uses **Homebrew** to install Python with Tk and **FFmpeg** if missing (it asks before installing Homebrew),
downloads BLUMOTEL into `~/Applications/BLUMOTEL`, installs its packages and creates **`~/Applications/BLUMOTEL.app`**
(plus a Desktop alias). Put your `.env` into `~/Applications/BLUMOTEL` (or next to `BLUMOTEL.command` before running it).
Open **BLUMOTEL.app** from then on - it updates itself like the Windows version.

Settings live in `~/Library/Application Support/BLUMOTEL`; default output folder is `~/Movies/BLUMOTEL`.
`Play preview` (YouTube) needs `ffplay`, which Homebrew FFmpeg omits; **Preview clip** works without it (sound via Core Audio).
Optional standalone app: `build_mac.command` -> `dist/BLUMOTEL.app` (that build does not auto-update).

## Spotify setup (button in the Spotify section)
Credentials live in the `.env` file **in the BLUMOTEL folder** (not in AppData). **Spotify setup** shows which credentials were found,
explains what to do if any are missing, and opens the folder (creating a blank `.env` template if there is none). After saving the file
just click **Fetch Track** - BLUMOTEL re-reads it, no restart needed.
For **playlist links** (optional) add `http://127.0.0.1:8888/callback` as a Redirect URI in your Spotify app's settings. Playlists need a
one-time browser sign-in and Spotify only shares songs from playlists you own or collaborate on (Spotify's Feb 2026 rule); song links work as before.

## Use
1. Paste a Spotify **song link** or an optional **playlist link**, click **Fetch Track**. The song is **searched on YouTube automatically**
   (title + main artist). For playlists, a taller list appears with a **Search** box that matches the song title, any artist, or the album;
   clicking a song loads it and searches YouTube for it too.
2. Click a YouTube result for thumbnail/details, **Open in browser** / **Play preview**, then **Download source** (or **Use local file...**).
   Downloads always include the video (up to 1080p) so it can be shown while trimming; **Cover + audio** exports still use only its sound.
3. The video appears in the **Clip & Export** card. Moving the **Start** slider (or its arrow buttons/keys) shows the frame at the start;
   moving **End** shows the last frame of the clip. **Preview clip** plays start -> end right inside the card with sound (press **Stop preview**
   or move a slider to stop). Sound uses `ffplay` without a window; on a Mac whose FFmpeg has no ffplay it uses FFmpeg's Core Audio output.
   Audio-only files show the cover instead of a picture.
4. **Export MP4**. When it finishes the **caption is copied to your clipboard** automatically, a line is added to `captions.txt`, and the status
   bar confirms it. **Open folder** (next to Browse...) opens the export folder with the new video selected.

## Custom cover
By default exports use the Spotify album cover. In the **Caption & Cover** section click **Custom cover...** to use any picture from your computer
(PNG, JPG, WEBP, BMP, GIF; at least 64 px, rotated phone photos are straightened, transparency becomes black). The section shows which cover is active and
the preview updates. **Use Spotify cover** switches back, and loading a different song also goes back to that song's own album cover (so a custom image is never
used by accident). It applies to the **Cover + audio** output mode.

## Palettes
Ten pastel palettes, **Rainbow**, and your own. In Rainbow the title letters wave in moving rainbow colours, other text drifts through the rainbow, and
buttons are pastel rainbow with dark text; backgrounds stay plain light/dark. **+** creates a palette: click any colour square for a visual picker
(colour area + hue slider + hex box) or type a hex code; the preview updates live; Light and Dark colours are set separately. **Edit**/**Delete** manage your palettes.

## Look & feel
A soft, rounded "bubbly" style: cards are large-radius bubbles with a gentle drop shadow; section titles sit next to a round numbered badge;
buttons are squishy pills with a soft 3-D lip that lift on hover and sink when pressed (Exo SemiBold labels); text fields and drop-downs are
pill-shaped with a rounded chevron and a soft glow when focused; lists sit in rounded wells with pill scrollbars; sliders have a round knob on
a thin track; the progress bar is a pill; album covers and YouTube thumbnails have rounded corners. The rounded controls are anti-aliased images
drawn with Pillow (`blumotel/bubbles.py`), recoloured live for every palette and Light/Dark, and scaled for high-DPI screens. If they can't be
created the app falls back to the previous flat style automatically.

## Logo and icon
The B monogram (`assets/logo_black.png`, `assets/logo_white.png`) follows your computer's appearance: while BLUMOTEL is open
its window/taskbar icon is the white B on a dark taskbar and the black B on a light one (Windows reads the taskbar setting,
"Windows mode", which can differ from "app mode"); on a Mac the Dock shows a dark or light tile. It re-checks every 3 seconds,
so switching dark mode on or off updates the icon without restarting. The file icon (`icon.ico` / `icon.icns`, used for the
desktop shortcut and the .exe/.app) cannot change with the theme, so it is the dark tile, which reads on both.

## Responsive layout
The three lower cards sit side by side, in two columns, or stacked, depending on the window size, and the window can never be made
smaller than the content needs. Inside every card the controls form a small flow grid: rows of buttons and text boxes wrap onto a new
line when the card is narrow, and long text wraps to the space available, so nothing is cut off at any window size.
If the screen is too short for the cards, the card area scrolls (mouse wheel or the scrollbar that appears) instead of hiding
the bottom - e.g. the Preview clip / Export MP4 buttons stay reachable.
Run `python -m unittest tests.test_ui_real` on your PC to check this with a real window.

## Animations
The interface has no outlines - boxes, fields and buttons are borderless fills (a focused text box tints; keyboard focus on buttons still shows a ring). Start-up: logo fades in, fades out, then the app slides up and fades in. Changing **palette** cross-fades (Light/Dark switches are instant); drop-down lists fade in; buttons ease on hover;
the playlist list slides open; the logo zooms slightly on hover (click = x.com/blumotel). To switch all motion off set `"animations": false` in
`%APPDATA%\BLUMOTEL\preferences.json`.

## Caption rules
`Song Title - Main Artist, Featured Artist (Year) ★` - year from Spotify's album release date. All of the song's artists go in the artist section, main artist first,
separated by commas (first letter of each capitalised). Any "(feat. X)", "[ft. X]", "(featuring X)", "- feat. X" or trailing "feat. X" is removed from the title, and X is added to the
artists if Spotify did not already list them. ("(with X)" counts only when X really is an artist on the track, and a title like "(With Or Without You)" is never touched.)
Title and album are also cleaned of Remaster/Deluxe/Edition/Bonus Track/Reissue/year-version descriptors (Remix text kept). **Add suffix** replaces the star (empty = none).
Edited fields are marked and can be reset. YouTube searches use the title plus the main artist. Fonts: Exo Black (headings), Noto Sans Wancho (body; it lacks the star/arrow glyphs, Windows substitutes them).

## What was and was not tested
Environment: Linux sandbox, Python 3.12, FFmpeg 6.1.1, no Tk, no yt-dlp, not Windows. Run: `python -m unittest discover -s tests -t .` (206 tests: 205 pass, 1 skipped).

**Run and passing:** all logic (links, metadata, cleaner, captions.txt, timeline, preferences, custom palettes, contrast of every built-in theme and of the Rainbow text/button
colours at 360 phases, colour-picker maths and gradient images, playlist search, setup text, blend/fade maths, splash/slide plan); Spotify client incl. playlist paging (mock HTTP);
PKCE sign-in with a real loopback round-trip; YouTube paths (fake yt-dlp); real FFmpeg export/probe/failure paths; image/installer/spec checks; and the UI **against a recording fake Tk only**
(construction, theming, palette editor + picker, playlist search, Rainbow ticks, theme fade, hover tween, splash slide, setup button).

**NOT tested:** anything needing real Tk, Windows or a Mac - including every macOS-specific piece (Dark/Light detection via `defaults`, CoreText font loading, Homebrew steps, the .command scripts, the app bundle, PyInstaller on Mac; only their logic/text was checked) - how it actually looks, animation smoothness/speed (especially the cross-fade and Rainbow on slower PCs), whether the picker/drop-down fade
behave on Windows, layout fit on your screen, taskbar icon, installer/winget steps, Inno script, PyInstaller, real Spotify/YouTube, ffplay. `tests/test_ui_real.py` runs real-Tk checks on your machine.
