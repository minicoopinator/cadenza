"""Shared metadata field registry for Cadenza.

The catalog, tag writer, editor and UI all need to agree on what a field means,
which library types it belongs to, and how it maps to each container.  Keeping
that definition here avoids the old situation where a field could be read but
never written or shown.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

MUSIC = "music"
AUDIOBOOK = "audiobook"
BOTH = (MUSIC, AUDIOBOOK)

GROUP_ORDER = (
    "identity", "people", "album", "numbers", "identifiers", "credits",
    "content", "spoken", "technical", "replaygain",
)

GROUP_LABELS = {
    "identity": "Identity",
    "people": "People",
    "album": "Album & release",
    "numbers": "Numbers & dates",
    "identifiers": "Identifiers",
    "credits": "Credits",
    "content": "Content",
    "spoken": "Spoken word",
    "technical": "Technical",
    "replaygain": "ReplayGain",
}


@dataclass(frozen=True)
class FieldDef:
    name: str
    label: str
    group: str
    kinds: tuple[str, ...] = BOTH
    multi: bool = False
    numeric: bool = False
    writable: bool = True
    read_only_reason: str = ""


def _field(name, label, group, kinds=BOTH, multi=False, numeric=False,
           writable=True, reason=""):
    return FieldDef(name, label, group, kinds, multi, numeric, writable, reason)


FIELDS: dict[str, FieldDef] = {
    # Identity
    "title": _field("title", "Title", "identity", multi=True),
    "subtitle": _field("subtitle", "Subtitle", "identity", multi=True),
    "artist": _field("artist", "Artist", "identity", multi=True),
    "artists": _field("artists", "All artists", "identity", multi=True),
    "albumartist": _field("albumartist", "Album artist", "identity", multi=True),
    "album": _field("album", "Album", "identity", multi=True),
    "discsubtitle": _field("discsubtitle", "Disc subtitle", "album", multi=True),
    "grouping": _field("grouping", "Grouping", "album", multi=True),
    "work": _field("work", "Work", "album", multi=True),
    "genre": _field("genre", "Genre", "identity", multi=True),

    # Album and release
    "label": _field("label", "Label", "album", multi=True),
    "publisher": _field("publisher", "Publisher", "album", multi=True),
    "copyright": _field("copyright", "Copyright", "album"),
    "license": _field("license", "License", "album"),
    "releasecountry": _field("releasecountry", "Release country", "album"),
    "releasestatus": _field("releasestatus", "Release status", "album"),
    "releasetype": _field("releasetype", "Release type", "album", multi=True),
    "media": _field("media", "Media", "album"),
    "compilation": _field("compilation", "Compilation", "album", numeric=True),

    # Numbers and dates
    "date": _field("date", "Release date", "numbers"),
    "originaldate": _field("originaldate", "Original date", "numbers"),
    "originalyear": _field("originalyear", "Original year", "numbers", numeric=True),
    "year": _field("year", "Year", "numbers", numeric=True, writable=False,
                   reason="derived from date"),
    "tracknumber": _field("tracknumber", "Track", "numbers", numeric=True),
    "tracktotal": _field("tracktotal", "Total tracks", "numbers", numeric=True),
    "discnumber": _field("discnumber", "Disc", "numbers", numeric=True),
    "disctotal": _field("disctotal", "Total discs", "numbers", numeric=True),
    "bpm": _field("bpm", "BPM", "numbers", numeric=True),
    "key": _field("key", "Initial key", "numbers"),
    "mood": _field("mood", "Mood", "numbers", multi=True),
    "language": _field("language", "Language", "numbers"),
    "rating": _field("rating", "Rating (0–5)", "numbers", numeric=True),
    "playcount": _field("playcount", "Play count", "numbers", numeric=True,
                        writable=False, reason="catalog feedback only"),

    # People and credits
    "composer": _field("composer", "Composer", "people", multi=True),
    "composersort": _field("composersort", "Composer sort", "people", multi=True),
    "conductor": _field("conductor", "Conductor", "people", multi=True),
    "lyricist": _field("lyricist", "Lyricist", "people", multi=True),
    "writer": _field("writer", "Writer", "people", multi=True),
    "producer": _field("producer", "Producer", "credits", multi=True),
    "engineer": _field("engineer", "Engineer", "credits", multi=True),
    "mixer": _field("mixer", "Mixer", "credits", multi=True),
    "remixer": _field("remixer", "Remixer", "credits", multi=True),
    "djmixer": _field("djmixer", "DJ mix", "credits", multi=True),
    "arranger": _field("arranger", "Arranger", "credits", multi=True),
    "performer": _field("performer", "Performer", "credits", multi=True),
    "orchestra": _field("orchestra", "Orchestra", "credits", multi=True),
    "ensemble": _field("ensemble", "Ensemble", "credits", multi=True),
    "originalartist": _field("originalartist", "Original artist", "credits", multi=True),

    # Sort names
    "titlesort": _field("titlesort", "Title sort", "identity"),
    "artistsort": _field("artistsort", "Artist sort", "identity"),
    "albumartistsort": _field("albumartistsort", "Album artist sort", "identity"),
    "albumsort": _field("albumsort", "Album sort", "identity"),

    # Identifiers
    "isrc": _field("isrc", "ISRC", "identifiers", multi=True),
    "barcode": _field("barcode", "Barcode", "identifiers"),
    "catalognumber": _field("catalognumber", "Catalog number", "identifiers", multi=True),
    "mb_artist_id": _field("mb_artist_id", "MusicBrainz artist ID", "identifiers"),
    "mb_albumartist_id": _field("mb_albumartist_id", "MusicBrainz album artist ID", "identifiers"),
    "mb_release_id": _field("mb_release_id", "MusicBrainz release ID", "identifiers"),
    "mb_releasegroup_id": _field("mb_releasegroup_id", "MusicBrainz release group ID", "identifiers"),
    "mb_releasetrack_id": _field("mb_releasetrack_id", "MusicBrainz release track ID", "identifiers"),
    "mb_recording_id": _field("mb_recording_id", "MusicBrainz recording ID", "identifiers"),
    "mb_work_id": _field("mb_work_id", "MusicBrainz work ID", "identifiers"),
    "mb_disc_id": _field("mb_disc_id", "MusicBrainz disc ID", "identifiers"),
    "acoustid_id": _field("acoustid_id", "AcoustID", "identifiers"),
    "acoustid_fingerprint": _field("acoustid_fingerprint", "AcoustID fingerprint", "identifiers"),

    # Spoken word and podcast
    "narrator": _field("narrator", "Narrator", "spoken", (AUDIOBOOK,), multi=True),
    "author": _field("author", "Author", "spoken", (AUDIOBOOK,), multi=True),
    "series": _field("series", "Series", "spoken", (AUDIOBOOK,), multi=True),
    "series_part": _field("series_part", "Series part", "spoken", (AUDIOBOOK,), numeric=True),
    "volume": _field("volume", "Volume", "spoken", (AUDIOBOOK,), numeric=True),
    "movement": _field("movement", "Movement / chapter", "spoken", (AUDIOBOOK,), numeric=True),
    "movementtotal": _field("movementtotal", "Total movements", "spoken", (AUDIOBOOK,), numeric=True),
    "show": _field("show", "Show", "spoken", (AUDIOBOOK,)),
    "showsort": _field("showsort", "Show sort", "spoken", (AUDIOBOOK,)),
    "showmovement": _field("showmovement", "Show movement", "spoken", (AUDIOBOOK,)),
    "director": _field("director", "Director", "spoken", (AUDIOBOOK,), multi=True),
    "podcast": _field("podcast", "Podcast", "spoken", (AUDIOBOOK,), numeric=True),
    "podcastcategory": _field("podcastcategory", "Podcast category", "spoken", (AUDIOBOOK,), multi=True),
    "podcastdescription": _field("podcastdescription", "Podcast description", "spoken", (AUDIOBOOK,)),
    "podcastepisodeguid": _field("podcastepisodeguid", "Episode GUID", "spoken", (AUDIOBOOK,)),
    "podcastkeywords": _field("podcastkeywords", "Podcast keywords", "spoken", (AUDIOBOOK,), multi=True),
    "podcasturl": _field("podcasturl", "Podcast URL", "spoken", (AUDIOBOOK,)),
    # Lyrics are read by the scanner (has_lyrics), fetched by the Lyrics panel and
    # written by the dedicated lyrics engine.  Hide them from generic tag edits so
    # a bulk "clear field" cannot wipe a sidecar-backed lyric.
    "lyrics": _field("lyrics", "Lyrics", "content", multi=True, writable=False,
                     reason="use the Lyrics panel"),
    "description": _field("description", "Description", "content", multi=True),
    "comment": _field("comment", "Comment", "content", multi=True),

    # ReplayGain is read for playback; writing it is opt-in like any other tag.
    "replaygain_track_gain": _field("replaygain_track_gain", "Track gain", "replaygain"),
    "replaygain_track_peak": _field("replaygain_track_peak", "Track peak", "replaygain"),
    "replaygain_album_gain": _field("replaygain_album_gain", "Album gain", "replaygain"),
    "replaygain_album_peak": _field("replaygain_album_peak", "Album peak", "replaygain"),
    "replaygain_reference_loudness": _field("replaygain_reference_loudness", "Reference loudness", "replaygain"),
    "encodedby": _field("encodedby", "Encoded by", "technical"),
    "encodersettings": _field("encodersettings", "Encoder settings", "technical"),
}

FIELD_NAMES = tuple(FIELDS)
WRITE_FIELDS = tuple(name for name, definition in FIELDS.items() if definition.writable)
FIELD_LABELS = {name: definition.label for name, definition in FIELDS.items()}


def fields_for(kind: str) -> Iterable[FieldDef]:
    """Fields visible in a library of ``kind``."""
    return [definition for definition in FIELDS.values() if kind in definition.kinds]


def grouped_fields(kind: str) -> list[tuple[str, str, list[FieldDef]]]:
    """Fields grouped in display order for a library type."""
    by_group: dict[str, list[FieldDef]] = {group: [] for group in GROUP_ORDER}
    for definition in fields_for(kind):
        by_group[definition.group].append(definition)
    return [(group, GROUP_LABELS[group], by_group[group])
            for group in GROUP_ORDER if by_group[group]]


# Canonical field -> Vorbis comment / generic text key.  Vorbis is the closest
# thing to a universal spelling, so it is also the fallback for APE and ASF.
VORBIS_KEYS = {
    "title": "TITLE", "subtitle": "SUBTITLE", "artist": "ARTIST", "artists": "ARTISTS",
    "albumartist": "ALBUMARTIST", "album": "ALBUM", "discsubtitle": "DISCSUBTITLE",
    "grouping": "GROUPING", "work": "WORK", "genre": "GENRE", "label": "LABEL",
    "publisher": "PUBLISHER", "copyright": "COPYRIGHT", "license": "LICENSE",
    "releasecountry": "RELEASECOUNTRY", "releasestatus": "RELEASESTATUS",
    "releasetype": "RELEASETYPE", "media": "MEDIA", "compilation": "COMPILATION",
    "date": "DATE", "originaldate": "ORIGINALDATE", "originalyear": "ORIGINALYEAR",
    "year": "YEAR", "tracknumber": "TRACKNUMBER", "tracktotal": "TRACKTOTAL",
    "discnumber": "DISCNUMBER", "disctotal": "DISCTOTAL", "bpm": "BPM", "key": "KEY",
    "mood": "MOOD", "language": "LANGUAGE", "rating": "RATING", "playcount": "PLAYCOUNT",
    "composer": "COMPOSER", "composersort": "COMPOSERSORT", "conductor": "CONDUCTOR",
    "lyricist": "LYRICIST", "writer": "WRITER", "producer": "PRODUCER",
    "engineer": "ENGINEER", "mixer": "MIXER", "remixer": "REMIXER", "djmixer": "DJMIXER",
    "arranger": "ARRANGER", "performer": "PERFORMER", "orchestra": "ORCHESTRA",
    "ensemble": "ENSEMBLE", "originalartist": "ORIGINALARTIST", "titlesort": "TITLESORT",
    "artistsort": "ARTISTSORT", "albumartistsort": "ALBUMARTISTSORT",
    "albumsort": "ALBUMSORT", "isrc": "ISRC", "barcode": "BARCODE",
    "catalognumber": "CATALOGNUMBER", "mb_artist_id": "MUSICBRAINZ_ARTISTID",
    "mb_albumartist_id": "MUSICBRAINZ_ALBUMARTISTID", "mb_release_id": "MUSICBRAINZ_ALBUMID",
    "mb_releasegroup_id": "MUSICBRAINZ_RELEASEGROUPID",
    "mb_releasetrack_id": "MUSICBRAINZ_RELEASETRACKID",
    "mb_recording_id": "MUSICBRAINZ_TRACKID", "mb_work_id": "MUSICBRAINZ_WORKID",
    "mb_disc_id": "MUSICBRAINZ_DISCID", "acoustid_id": "ACOUSTID_ID",
    "acoustid_fingerprint": "ACOUSTID_FINGERPRINT", "narrator": "NARRATOR",
    "author": "AUTHOR", "series": "SERIES", "series_part": "SERIESPART",
    "volume": "VOLUME", "movement": "MOVEMENT", "movementtotal": "MOVEMENTTOTAL",
    "show": "SHOW", "showsort": "SHOWSORT", "showmovement": "SHOWMOVEMENT",
    "director": "DIRECTOR", "podcast": "PODCAST", "podcastcategory": "PODCASTCATEGORY",
    "podcastdescription": "PODCASTDESCRIPTION", "podcastepisodeguid": "PODCASTEPISODEGUID",
    "podcastkeywords": "PODCASTKEYWORDS", "podcasturl": "PODCASTURL",
    "description": "DESCRIPTION", "comment": "COMMENT", "lyrics": "LYRICS",
    "encodedby": "ENCODEDBY", "encodersettings": "ENCODERSETTINGS",
    "replaygain_track_gain": "REPLAYGAIN_TRACK_GAIN",
    "replaygain_track_peak": "REPLAYGAIN_TRACK_PEAK",
    "replaygain_album_gain": "REPLAYGAIN_ALBUM_GAIN",
    "replaygain_album_peak": "REPLAYGAIN_ALBUM_PEAK",
    "replaygain_reference_loudness": "REPLAYGAIN_REFERENCE_LOUDNESS",
}

# Direct ID3v2.4 frames.  Fields not listed here use TXXX with VORBIS_KEYS.
ID3_FRAMES = {
    "title": "TIT2", "subtitle": "TIT3", "artist": "TPE1", "albumartist": "TPE2",
    "album": "TALB", "genre": "TCON", "date": "TDRC", "originaldate": "TDOR",
    "tracknumber": "TRCK", "tracktotal": "TRCK", "discnumber": "TPOS",
    "disctotal": "TPOS", "composer": "TCOM", "conductor": "TPE3", "lyricist": "TEXT",
    "remixer": "TPE4", "copyright": "TCOP", "publisher": "TPUB", "bpm": "TBPM",
    "key": "TKEY", "mood": "TMOO", "language": "TLAN", "isrc": "TSRC",
    "compilation": "TCMP", "titlesort": "TSOT", "artistsort": "TSOP",
    "albumartistsort": "TSO2", "albumsort": "TSOA", "series": "MVNM",
    "series_part": "MVIN", "originalartist": "TOPE", "encodedby": "TENC",
    "encodersettings": "TSSE", "grouping": "TIT1",
}

ID3_TXXX_OVERRIDES = {
    "releasecountry": "MusicBrainz Album Release Country",
    "releasestatus": "MusicBrainz Album Status",
    "releasetype": "MusicBrainz Album Type",
    "mb_artist_id": "MusicBrainz Artist Id",
    "mb_albumartist_id": "MusicBrainz Album Artist Id",
    "mb_release_id": "MusicBrainz Album Id",
    "mb_releasegroup_id": "MusicBrainz Release Group Id",
    "mb_releasetrack_id": "MusicBrainz Release Track Id",
    "mb_work_id": "MusicBrainz Work Id",
    "mb_disc_id": "MusicBrainz Disc Id",
    "acoustid_id": "Acoustid Id",
    "acoustid_fingerprint": "Acoustid Fingerprint",
    "show": "SHOW", "showsort": "SHOW SORT", "showmovement": "SHOWMOVEMENT",
    "author": "Author", "narrator": "Narrator", "director": "Director",
    "podcast": "Podcast", "podcastcategory": "Podcast Category",
    "podcastdescription": "Podcast Description",
    "podcastepisodeguid": "Podcast Episode GUID",
    "podcastkeywords": "Podcast Keywords", "podcasturl": "Podcast URL",
    "volume": "Volume", "rating": "rating", "playcount": "playcount",
}

# MP4 atoms.  Anything absent uses a freeform ----:com.apple.iTunes: atom.
MP4_ATOMS = {
    "title": "\xa9nam", "artist": "\xa9ART", "artists": "\xa9ART",
    "albumartist": "aART", "album": "\xa9alb", "genre": "\xa9gen", "date": "\xa9day",
    "tracknumber": "trkn", "tracktotal": "trkn", "discnumber": "disk", "disctotal": "disk",
    "composer": "\xa9wrt", "conductor": "----:com.apple.iTunes:CONDUCTOR",
    "comment": "\xa9cmt", "lyrics": "\xa9lyr", "grouping": "\xa9grp", "work": "\xa9wrk",
    "copyright": "cprt", "compilation": "cpil", "bpm": "tmpo", "titlesort": "sonm",
    "artistsort": "soar", "albumsort": "soal", "albumartistsort": "soaa",
    "composersort": "soco", "narrator": "----:com.apple.iTunes:NARRATOR",
    "series": "\xa9mvn", "series_part": "\xa9mvi", "movementtotal": "\xa9mvc",
    "volume": "volm", "show": "tvsh",
    "showsort": "sosn", "showmovement": "shwm", "podcast": "pcst",
    "podcastcategory": "catg", "podcastdescription": "ldes",
    "podcastepisodeguid": "egid", "podcastkeywords": "keyw", "podcasturl": "purl",
    "director": "\xa9dir", "encodedby": "\xa9too",
}

MP4_FREEFORM_NAMES = {
    "mb_artist_id": "MusicBrainz Artist Id",
    "mb_albumartist_id": "MusicBrainz Album Artist Id",
    "mb_release_id": "MusicBrainz Album Id",
    "mb_releasegroup_id": "MusicBrainz Release Group Id",
    "mb_releasetrack_id": "MusicBrainz Release Track Id",
    "mb_recording_id": "MusicBrainz Track Id",
    "mb_work_id": "MusicBrainz Work Id",
    "mb_disc_id": "MusicBrainz Disc Id",
    "acoustid_id": "Acoustid Id", "acoustid_fingerprint": "Acoustid Fingerprint",
    "releasecountry": "MusicBrainz Album Release Country",
    "releasestatus": "MusicBrainz Album Status",
    "releasetype": "MusicBrainz Album Type",
    "initialkey": "initialkey", "rating": "rating",
    "replaygain_track_gain": "REPLAYGAIN_TRACK_GAIN",
    "replaygain_track_peak": "REPLAYGAIN_TRACK_PEAK",
    "replaygain_album_gain": "REPLAYGAIN_ALBUM_GAIN",
    "replaygain_album_peak": "REPLAYGAIN_ALBUM_PEAK",
}

APE_OVERRIDES = {
    "albumartist": "Album Artist", "tracknumber": "Track", "tracktotal": "Track",
    "discnumber": "Disc", "disctotal": "Disc", "series": "MovementName",
    "series_part": "Movement", "volume": "Volume", "rating": "Rating",
}

ASF_OVERRIDES = {
    "title": "Title", "artist": "Author", "albumartist": "WM/AlbumArtist",
    "album": "WM/AlbumTitle", "genre": "WM/Genre", "date": "WM/Year",
    "tracknumber": "WM/TrackNumber", "discnumber": "WM/PartOfSet",
    "composer": "WM/Composer", "narrator": "Narrator", "series": "WM/Series",
    "series_part": "WM/SeriesPart", "volume": "WM/Volume", "rating": "Rating",
}


def write_key(field: str, fmt: str) -> str:
    """Return the native key/atom/TXXX description for ``field`` and format."""
    if fmt == "vorbis":
        return VORBIS_KEYS.get(field, field.upper())
    if fmt == "id3":
        if field in ID3_FRAMES:
            return ID3_FRAMES[field]
        return ID3_TXXX_OVERRIDES.get(field, VORBIS_KEYS.get(field, field.upper()))
    if fmt == "mp4":
        if field in MP4_ATOMS:
            return MP4_ATOMS[field]
        name = MP4_FREEFORM_NAMES.get(field, VORBIS_KEYS.get(field, field.upper()))
        return f"----:com.apple.iTunes:{name}"
    if fmt == "ape":
        return APE_OVERRIDES.get(field, VORBIS_KEYS.get(field, field.title()))
    if fmt == "asf":
        return ASF_OVERRIDES.get(field, VORBIS_KEYS.get(field, field.title()))
    raise ValueError(f"unknown tag format: {fmt}")
