"""Spotify metadata handling: URL parsing, field extraction, cleaning, captions.

Everything in this module is pure (no network, no GUI) so it can be unit tested.
Spotify is the only source of caption metadata; nothing here ever looks at YouTube.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Iterable, List, Optional

DEFAULT_SUFFIX = "\u2605"  # the star character
MAX_SUFFIX_LEN = 16


# --------------------------------------------------------------------------- URL
_TRACK_URL = re.compile(
    r"^(?:https?://)?(?:open\.)?spotify\.com/(?:intl-[a-z]{2,5}(?:-[a-z]{2,5})?/)?"
    r"(?:embed/)?track/([A-Za-z0-9]{22})(?:[/?#].*)?$",
    re.I,
)
_TRACK_URI = re.compile(r"^spotify:track:([A-Za-z0-9]{22})$", re.I)


def parse_spotify_track_id(url: str) -> str:
    """Return the 22-char track id from a Spotify track URL/URI or raise ValueError."""
    text = (url or "").strip().strip("<>")
    if not text:
        raise ValueError("Paste a Spotify track link first (open.spotify.com/track/...).")
    m = _TRACK_URL.match(text) or _TRACK_URI.match(text)
    if not m:
        if re.search(r"spotify\.com/(album|playlist|artist|show|episode)/", text, re.I):
            raise ValueError("That is not a track link. Open the song in Spotify and copy the track link.")
        raise ValueError("Enter a valid Spotify track link (open.spotify.com/track/...).")
    return m.group(1)


_PLAYLIST_URL = re.compile(
    r"^(?:https?://)?(?:open\.)?spotify\.com/(?:intl-[a-z]{2,5}(?:-[a-z]{2,5})?/)?(?:embed/)?playlist/([A-Za-z0-9]{22})(?:[/?#].*)?$",
    re.I,
)
_PLAYLIST_URI = re.compile(r"^spotify:playlist:([A-Za-z0-9]{22})$", re.I)


def parse_spotify_link(url: str):
    """('track'|'playlist', id) for a Spotify track or playlist link/URI; ValueError otherwise."""
    text = (url or "").strip().strip("<>")
    m = _PLAYLIST_URL.match(text) or _PLAYLIST_URI.match(text)
    if m:
        return "playlist", m.group(1)
    if not text:
        raise ValueError("Paste a Spotify song or playlist link first.")
    try:
        return "track", parse_spotify_track_id(text)
    except ValueError:
        raise ValueError("Enter a Spotify song link or playlist link (open.spotify.com/track/... or /playlist/...).")


# ------------------------------------------------------------------- capitalise
def capitalize_first(value: str) -> str:
    """Upper-case only the first character; leave the rest exactly as given."""
    value = (value or "").strip()
    return value[:1].upper() + value[1:] if value else value


# ----------------------------------------------------------------- version cleaner
# A bracketed / dash-separated segment is removed only if it
#   (a) contains at least one "trigger" word and
#   (b) every word in it belongs to a small descriptor vocabulary.
# So "(Remastered 2011)" goes, but "(Taylor's Version)", "(Live Version)",
# "(Radio Edit)" and anything containing "remix" stay.
_STRONG = {"remaster", "remastered", "remastering", "deluxe", "expanded", "anniversary",
           "reissue", "reissued", "bonus", "special"}
_VOCAB = _STRONG | {
    "edition", "version", "track", "tracks", "super", "digital", "mono", "stereo", "single",
    "album", "original", "the", "and", "with", "collector's", "collectors", "limited",
    "legacy", "complete", "extended", "disc", "cd",
}
_YEAR = re.compile(r"^(?:19|20)\d{2}$")
_ORDINAL = re.compile(r"^\d{1,3}(?:st|nd|rd|th)$", re.I)
_BRACKET = re.compile(r"\s*[\(\[]([^()\[\]]*)[\)\]]")
_TAIL_WORDS = {"edition", "version", "remaster", "remastered", "reissue", "track", "tracks"}


def _tokens(segment: str) -> List[str]:
    return [t for t in re.split(r"[\s/,&+\-]+", segment.lower()) if t]


def is_version_descriptor(segment: str, *, bare_tail: bool = False) -> bool:
    """True if ``segment`` is purely a remaster/edition/version descriptor."""
    seg = segment.strip()
    if not seg or "remix" in seg.lower():
        return False
    toks = _tokens(seg)
    if not toks:
        return False
    has_strong = any(t in _STRONG for t in toks)
    has_year = any(_YEAR.match(t) for t in toks)
    has_version_word = any(t in ("version", "edition") for t in toks)
    for t in toks:
        if not (t in _VOCAB or _YEAR.match(t) or _ORDINAL.match(t)):
            return False
    if bare_tail:
        # Without brackets/dash be extra careful: "Love Version" must survive.
        return has_strong or (has_year and has_version_word)
    return has_strong or has_version_word


def clean_version_text(text: str) -> str:
    """Conservatively strip remaster/deluxe/edition/version descriptors.

    Never returns an empty string (falls back to the original text).
    """
    original = (text or "").strip()
    cur = original
    for _ in range(8):  # iterate until stable
        prev = cur

        def _drop(m: "re.Match[str]") -> str:
            return "" if is_version_descriptor(m.group(1)) else m.group(0)

        cur = _BRACKET.sub(_drop, cur).strip()

        # " - Remastered 2011" style suffix (only the last dash segment).
        parts = re.split(r"\s+[-\u2013\u2014]\s+", cur)
        if len(parts) > 1 and is_version_descriptor(parts[-1]):
            cur = " - ".join(parts[:-1]).strip()

        # Bare trailing words: "Abbey Road Remastered", "Foo Super Deluxe Edition".
        words = cur.split()
        if len(words) > 1 and words[-1].lower().strip(".,") in _TAIL_WORDS:
            for k in range(min(6, len(words) - 1), 0, -1):
                tail = " ".join(words[-k:])
                if is_version_descriptor(tail, bare_tail=True):
                    cur = " ".join(words[:-k]).rstrip(" -\u2013\u2014,:")
                    break
        cur = re.sub(r"\s{2,}", " ", cur).strip()
        if cur == prev:
            break
    return cur or original


# ----------------------------------------------------------- featured artists in titles
# "(feat. X)", "[ft. X]", "(featuring X)", "- feat. X" and a trailing "feat. X" are removed from the title and the
# names are added to the artist list instead. "(with X)" is only treated as a credit when X really is a Spotify artist
# of the track (so a title like "(With Or Without You)" is never touched). Anything that does not START with one of
# these words - e.g. "(Skrillex Remix feat. X)" - is left alone.
_FEAT_BRACKET = re.compile(r"\s*[\(\[]\s*(feat\.?|featuring|ft\.?|with)\s+([^\)\]]+?)\s*[\)\]]", re.I)
_FEAT_DASH = re.compile(r"\s+[-\u2013\u2014]\s+(feat\.?|featuring|ft\.?)\s+(.+?)\s*$", re.I)
_FEAT_TAIL = re.compile(r"\s+(feat\.?|featuring|ft\.)\s+([^\(\[]+?)(?=\s*[\(\[]|\s*$)", re.I)


def _split_credit(blob: str, known: List[str]) -> List[str]:
    """Split "A, B & C" into names, keeping names that Spotify lists intact (e.g. "Simon & Garfunkel")."""
    names: List[str] = []
    rest = blob
    for a in sorted((k for k in known if k), key=len, reverse=True):
        m = re.search(re.escape(a), rest, re.I)
        if m:
            names.append(a)
            rest = rest[:m.start()] + "," + rest[m.end():]
    for chunk in re.split(r",|&|\band\b|\+|;", rest):
        c = chunk.strip(" .-")
        if c:
            names.append(c)
    return names


def strip_featured(title: str, known_artists: Optional[List[str]] = None):
    """Return (title without the "featuring ..." credit, [credited names])."""
    known = [a for a in (known_artists or []) if a]
    known_low = {a.lower() for a in known}
    found: List[str] = []

    def bracket(m):
        kw, blob = m.group(1).lower(), m.group(2)
        names = _split_credit(blob, known)
        if kw == "with" and not (names and all(n.lower() in known_low for n in names)):
            return m.group(0)                      # "(With Or Without You)" and similar stay in the title
        found.extend(names)
        return ""

    out = _FEAT_BRACKET.sub(bracket, title or "")
    def tail(m):
        prefix = m.string[:m.start()]
        if prefix.count("(") > prefix.count(")") or prefix.count("[") > prefix.count("]"):
            return m.group(0)                      # inside "(... Remix feat. X)": not a plain credit, leave it
        found.extend(_split_credit(m.group(2), known))
        return ""

    out = _FEAT_DASH.sub(tail, out)
    out = _FEAT_TAIL.sub(tail, out)
    out = re.sub(r"\s{2,}", " ", out).strip(" -\u2013\u2014")
    if not out:                                    # the whole title was a credit: change nothing
        return (title or "").strip(), []
    return out, found


def merge_artists(spotify_artists: List[str], extra: List[str]) -> List[str]:
    """Spotify's list first (main artist first), then credited names from the title that Spotify did not list."""
    out: List[str] = []
    seen = set()
    for n in list(spotify_artists) + list(extra):
        n = (n or "").strip()
        if n and n.lower() not in seen:
            seen.add(n.lower())
            out.append(n)
    return out


def join_artists(names: Iterable[str]) -> str:
    """"Main Artist, Featured Artist, Another" - plain commas, first letter of each name upper-cased."""
    return ", ".join(capitalize_first(n) for n in names if n and n.strip())


# -------------------------------------------------------------------- year
def extract_year(release_date: str) -> str:
    m = re.match(r"^\s*(\d{4})", release_date or "")
    return m.group(1) if m else ""


# -------------------------------------------------------------------- model
@dataclass
class TrackMetadata:
    """Metadata exactly as supplied by Spotify (after the documented cleaning)."""
    track_id: str
    title: str                 # cleaned title
    raw_title: str             # Spotify title untouched
    artists: List[str]         # FULL list: main artist first, then featured artists
    caption_artist: str        # all artists joined with commas, first letter of each upper-cased
    album: str                 # cleaned album, first letter upper-cased
    raw_album: str
    release_date: str
    year: str
    cover_url: str = ""
    spotify_url: str = ""
    cover_urls: List[str] = field(default_factory=list)

    @property
    def artists_display(self) -> str:
        return ", ".join(capitalize_first(a) for a in self.artists)


def extract_track_metadata(data: dict) -> TrackMetadata:
    """Convert a Spotify ``GET /v1/tracks/{id}`` JSON payload into TrackMetadata."""
    if not isinstance(data, dict) or not data.get("name"):
        raise ValueError("Spotify returned no track data for this link.")
    album = data.get("album") or {}
    raw_title = str(data.get("name", "")).strip()
    raw_album = str(album.get("name", "")).strip()
    artists = [a.get("name", "").strip() for a in (data.get("artists") or []) if a.get("name")]
    release = str(album.get("release_date") or "")
    images = [i for i in (album.get("images") or []) if i.get("url")]
    images.sort(key=lambda i: (i.get("width") or 0) * (i.get("height") or 0), reverse=True)
    stripped, credited = strip_featured(raw_title, artists)
    title = clean_version_text(stripped)
    artists = merge_artists(artists, credited)          # full list: Spotify's artists + anyone credited only in the title
    return TrackMetadata(
        track_id=str(data.get("id", "")),
        title=title,
        raw_title=raw_title,
        artists=artists,
        caption_artist=join_artists(artists),     # "Main Artist, Featured Artist" - featured names are part of the artist section
        album=capitalize_first(clean_version_text(raw_album)) if raw_album else "",
        raw_album=raw_album,
        release_date=release,
        year=extract_year(release),
        cover_url=images[0]["url"] if images else "",
        cover_urls=[i["url"] for i in images],
        spotify_url=(data.get("external_urls") or {}).get("spotify", ""),
    )


# -------------------------------------------------------------------- caption
def normalize_suffix(value: Optional[str]) -> str:
    """Suffix replaces the default star. Empty/whitespace means *no* suffix."""
    return (value or "").strip()[:MAX_SUFFIX_LEN]


def build_caption(title: str, artist: str, year: str, suffix: Optional[str] = DEFAULT_SUFFIX) -> str:
    """``Song Title - Primary Artist (Year) <suffix>``; '' if a required part is missing."""
    title, artist, year = (title or "").strip(), (artist or "").strip(), (year or "").strip()
    if not (title and artist and year):
        return ""
    base = f"{title} - {artist} ({year})"
    suf = normalize_suffix(suffix)
    return f"{base} {suf}" if suf else base


def filter_tracks(tracks, query: str):
    """Indexes of tracks matching ``query`` in the song title, ANY artist, or the album (case/accent-insensitive).

    Every word of the query must match somewhere, so "orbital radiccio" finds artist + album together.
    """
    import unicodedata

    def norm(t: str) -> str:
        return "".join(c for c in unicodedata.normalize("NFKD", t or "") if not unicodedata.combining(c)).casefold()

    words = norm(query).split()
    if not words:
        return list(range(len(tracks)))
    out = []
    for i, t in enumerate(tracks):
        hay = norm(" ".join([t.title, t.raw_title, " ".join(t.artists), t.caption_artist, t.album, t.raw_album]))
        if all(w in hay for w in words):
            out.append(i)
    return out
