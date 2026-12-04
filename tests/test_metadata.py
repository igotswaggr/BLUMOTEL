import unittest
from blumotel.metadata import *

TID = "4uLU6hMCjMI75M1A2tKUQC"


def payload(name="Song", artists=("Main", "Guest"), album="Album", album_artists=None, date="1998-06-15"):
    return {"id": TID, "name": name, "artists": [{"name": a} for a in artists],
            "album": {"name": album, "release_date": date,
                      "artists": [{"name": a} for a in (album_artists or artists[:1])],
                      "images": [{"url": "small", "width": 64, "height": 64}, {"url": "big", "width": 640, "height": 640}]}}


class UrlTests(unittest.TestCase):
    def test_valid(self):
        for u in (f"https://open.spotify.com/track/{TID}", f"https://open.spotify.com/track/{TID}?si=abc",
                  f"https://open.spotify.com/intl-de/track/{TID}", f"spotify:track:{TID}", f"  open.spotify.com/track/{TID}  "):
            self.assertEqual(parse_spotify_track_id(u), TID, u)

    def test_invalid(self):
        for u in ("", "https://youtube.com/watch?v=abc", "https://open.spotify.com/track/short",
                  "https://open.spotify.com/album/" + TID, "hello", "spotify:album:" + TID):
            with self.assertRaises(ValueError, msg=u):
                parse_spotify_track_id(u)


class ExtractionTests(unittest.TestCase):
    def test_fields_and_year(self):
        m = extract_track_metadata(payload())
        self.assertEqual((m.title, m.album, m.year, m.release_date), ("Song", "Album", "1998", "1998-06-15"))
        self.assertEqual(m.cover_url, "big")
        self.assertEqual(m.artists, ["Main", "Guest"])

    def test_year_precisions(self):
        self.assertEqual(extract_year("1998"), "1998")
        self.assertEqual(extract_year("1998-06"), "1998")
        self.assertEqual(extract_year(""), "")
        self.assertEqual(extract_year("n/a"), "")

    def test_missing_name_raises(self):
        with self.assertRaises(ValueError):
            extract_track_metadata({})


class ArtistTests(unittest.TestCase):
    def test_featured_artists_follow_main_artist_with_a_comma_and_leave_the_title(self):
        m = extract_track_metadata(payload(name="Song (feat. Guest)"))
        self.assertEqual(m.title, "Song")                                           # no "feat." text left in the title
        self.assertEqual(m.caption_artist, "Main, Guest")                            # "Main Artist, Featured Artist"
        self.assertEqual(build_caption(m.title, m.caption_artist, m.year), "Song - Main, Guest (1998) \u2605")
        self.assertEqual(m.artists, ["Main", "Guest"]); self.assertEqual(m.artists_display, "Main, Guest")

    def test_all_spotify_artists_are_included_in_order(self):
        m = extract_track_metadata(payload(artists=("Main", "Other", "Third")))
        self.assertEqual(m.caption_artist, "Main, Other, Third")

    def test_names_credited_only_in_the_title_are_added_without_duplicates(self):
        m = extract_track_metadata(payload(name="Song (feat. A & B)", artists=("Main",)))
        self.assertEqual((m.title, m.caption_artist, m.artists), ("Song", "Main, A, B", ["Main", "A", "B"]))
        m = extract_track_metadata(payload(name="Song (ft. guest)", artists=("Main", "Guest")))        # already listed (any casing): not repeated
        self.assertEqual(m.caption_artist, "Main, Guest")

    def test_every_featuring_style_is_stripped_from_the_title(self):
        cases = {"Song (feat. X)": "Song", "Song [ft. X]": "Song", "Song (featuring X)": "Song", "Song (Feat. X)": "Song",
                 "Song - feat. X": "Song", "Song feat. X": "Song", "Song feat. X (Remastered 2011)": "Song",
                 "Song (feat. X) [2011 Remaster]": "Song", "Song (feat. X) - Remastered 2011": "Song", "Song (Radio Edit) (feat. X)": "Song (Radio Edit)"}
        for src, want in cases.items():
            m = extract_track_metadata(payload(name=src, artists=("Main", "X")))
            self.assertEqual(m.title, want, src); self.assertEqual(m.caption_artist, "Main, X", src)

    def test_titles_that_only_look_like_credits_are_left_alone(self):
        for src in ("Hold On (With Or Without You)", "Song (Skrillex Remix feat. X)", "Duet (with Stranger)", "Feat of Strength", "(feat. X)"):
            m = extract_track_metadata(payload(name=src, artists=("Main",)))
            self.assertEqual(m.title, src, src); self.assertEqual(m.caption_artist, "Main", src)
        m = extract_track_metadata(payload(name="Duet (with Lead)", artists=("Main", "Lead")))       # "with" counts when Lead really is an artist
        self.assertEqual((m.title, m.caption_artist), ("Duet", "Main, Lead"))

    def test_artist_names_containing_ampersand_stay_whole(self):
        m = extract_track_metadata(payload(name="Song (feat. Simon & Garfunkel)", artists=("Main", "Simon & Garfunkel")))
        self.assertEqual(m.caption_artist, "Main, Simon & Garfunkel")

    def test_first_letter_of_each_featured_artist_capitalised(self):
        m = extract_track_metadata(payload(name="song (feat. lil guest)", artists=("main man", "lil guest")))
        self.assertEqual((m.title, m.caption_artist), ("song", "Main man, Lil guest"))


class CapitalisationTests(unittest.TestCase):
    def test_only_first_letter(self):
        self.assertEqual(capitalize_first("the weeknd"), "The weeknd")
        self.assertEqual(capitalize_first("tame Impala"), "Tame Impala")
        self.assertEqual(capitalize_first(""), "")

    def test_artist_album_capitalised_title_untouched(self):
        m = extract_track_metadata(payload(name="song in lowercase", artists=("lowercase artist",),
                                           album="lower album", album_artists=("lowercase artist",)))
        self.assertEqual(m.caption_artist, "Lowercase artist")
        self.assertEqual(m.album, "Lower album")
        self.assertEqual(m.title, "song in lowercase")


class CleanerTests(unittest.TestCase):
    def test_removed(self):
        cases = {
            "Hey Jude - Remastered 2015": "Hey Jude", "Abbey Road (Remastered)": "Abbey Road",
            "Song [2011 Remaster]": "Song", "Rumours (Super Deluxe)": "Rumours",
            "Sgt. Pepper (Deluxe Edition) [Remastered 2017]": "Sgt. Pepper",
            "Born to Run (30th Anniversary Edition)": "Born to Run", "Blue (Bonus Track)": "Blue",
            "Album (Expanded Edition)": "Album", "Album (Special Edition)": "Album", "Song (Reissue)": "Song",
            "Hello (2011 Version)": "Hello", "Song - Single Version": "Song", "Abbey Road Remastered": "Abbey Road",
            "Thriller 25 Super Deluxe Edition": "Thriller 25", "Song (feat. X) [2011 Remaster]": "Song (feat. X)",
        }
        for src, want in cases.items():
            self.assertEqual(clean_version_text(src), want, src)

    def test_kept(self):
        for s in ("Song (Skrillex Remix)", "Song (2009 Remastered Remix)", "Love Version", "Hotel Deluxe",
                  "Fearless (Taylor's Version)", "Creep (Radio Edit)", "Song - Live Version", "1999", "Remastered",
                  "Song (Acoustic)", "Blue (Live at Wembley)", "Song (2011)"):
            self.assertEqual(clean_version_text(s), s, s)

    def test_remix_kept_while_remaster_removed(self):
        self.assertEqual(clean_version_text("Song (Remix) [Remastered 2011]"), "Song (Remix)")

    def test_album_cleaned_in_extraction(self):
        m = extract_track_metadata(payload(album="abbey Road (Remastered)"))
        self.assertEqual(m.album, "Abbey Road")


class CaptionTests(unittest.TestCase):
    def test_default_format_exact(self):
        self.assertEqual(build_caption("Song", "Artist", "1998"), "Song - Artist (1998) \u2605")

    def test_suffix_replaces(self):
        self.assertEqual(build_caption("Song", "Artist", "1998", "\U0001F525"), "Song - Artist (1998) \U0001F525")
        self.assertNotIn("\u2605", build_caption("Song", "Artist", "1998", "!!"))

    def test_empty_suffix_means_none(self):
        for s in ("", "   ", None):
            self.assertEqual(build_caption("Song", "Artist", "1998", s), "Song - Artist (1998)")

    def test_missing_parts(self):
        self.assertEqual(build_caption("", "A", "1998"), "")
        self.assertEqual(build_caption("S", "A", ""), "")


if __name__ == "__main__":
    unittest.main()
