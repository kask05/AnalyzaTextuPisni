import random
import time
import re
from collections import Counter
import spotipy
from spotipy.oauth2 import SpotifyClientCredentials
from supabase import create_client
import lyricsgenius
from langdetect import detect
from supabase import create_client, Client


SPOTIFY_CLIENT_ID = '' #here put in your Spotify Client ID
SPOTIFY_CLIENT_SECRET = '' #here put in your Spotify Client Secret
SUPABASE_URL = '' #here put in your Supabase URL
SUPABASE_KEY = '' #here put in your Supabase API key
TABLE_NAME = '' #here put in your Supabase table name
TARGET_COUNT = 1000
GENIUS_TOKEN = "" #here put in your Genius API token
genius = lyricsgenius.Genius(GENIUS_TOKEN, skip_non_songs=True, excluded_terms=["(Remix)", "(Live)"])

sp = spotipy.Spotify(auth_manager=SpotifyClientCredentials(
    client_id=SPOTIFY_CLIENT_ID,
    client_secret=SPOTIFY_CLIENT_SECRET
))

genius.timeout = 15 
supabase = create_client(SUPABASE_URL, SUPABASE_KEY)

def is_latin_alphabet(text):
    if re.search(r'[\u4e00-\u9fff\u0400-\u04ff\u0900-\u097f]', text):
        return False
    return True

def is_title_english(title, artist):
    combined = f"{title} {artist}"
    try:
        if len(title.split()) <= 2:
            return True
        return detect(combined) == 'en'
    except:
        return True

def is_english(text):
    try:
        return detect(text) == 'en'
    except:
        return False

allowed_parts = [
    "opening", "intro", "verse", "chorus", "outro",
    "bridge", "pre-chorus", "solo", "break", "pre-verse", "instrumental"
]

def clean_key(original_key):
    lower_key = original_key.lower()
    for part in allowed_parts:
        if part in lower_key:
            return part
    return None


def clean_song_title(title):
    title = re.sub(r'\([^)]*\)', '', title)
    title = re.sub(r'\[[^\]]*\]', '', title)
    
    garbage_keywords = [
        'remaster', 'edit', 'remix', 'live', 'deluxe', 'version', 
        'anniversary', 'slowed', 'reverb', 'sped up', 'lofi', 'acoustic'
    ]
    
    if ' - ' in title:
        parts = title.split(' - ')
        if any(word in parts[1].lower() for word in garbage_keywords):
            title = parts[0]
    
    for word in garbage_keywords:
        title = re.sub(f"(?i)\\b{word}\\b", "", title)
            
    return title.strip()

def get_random_song():
    search_type = random.choice(['char', 'year'])
    if search_type == 'char':
        q = random.choice("abcdefghijklmnopqrstuvwxyz")
    else:
        q = f"year:{random.randint(1960, 2026)}"

    offset = random.randint(0, 1000) 
    
    try:
        results = sp.search(q=q, type='track', limit=100, offset=offset, market='UK')
        tracks = results.get('tracks', {}).get('items', [])
        if not tracks:
            return None
        
        random.shuffle(tracks)
        
        for track in tracks:

            if "instrumental" not in track['name'].lower():
                artist_id = track['artists'][0]['id']
                artist_info = sp.artist(artist_id)
                genres = artist_info.get('genres', [])
                primary_genre = genres[0] if genres else "unknown"
                
                non_en_genres = [
                'reggaeton', 'k-pop', 'j-pop', 'j-rock', 'anime', 'mandopop', 'cantopop',
                'french hip hop', 'french pop', 'german', 'german pop', 'hindi', 'punjabi',
                'latin', 'latin pop', 'latin trap', 'latin hip hop', 'salsa', 'bachata',
                'flamenco', 'fado', 'afrobeats', 'afropop', 'turkish pop', 'arabic pop',
                'russian pop', 'italian pop', 'spanish pop', 'korean', 'thai pop',
                'c-pop', 'indonesian', 'vietnamese', 'portuguese']
                if any(neg in primary_genre.lower() for neg in non_en_genres):
                    continue
                    
                return {
                    'title': track['name'],
                    'artist': ', '.join([a['name'] for a in track['artists']]),
                    'genre': primary_genre,
                    'album': track['album']['name'],
                    'release_date': track['album']['release_date'],
                    'spotify_url': track['external_urls']['spotify'],
                    'track_id': track['id'],
                    'artist_followers': artist_info['followers']['total'],
                    'artist_popularity': artist_info['popularity'],
                    'track_popularity': track['popularity'],
                    'duration_ms': track['duration_ms'],
                    'explicit': track['explicit'],
                    'track_number': track['track_number'],
                    'available_markets_count': len(track.get('available_markets', []))
                }
    except Exception as e:
        print(f"Spotify search error: {e}")
    return None

def get_lyrics_from_spotify_id(track_id, retries=2):
    for attempt in range(retries):
        try:
            track = sp.track(track_id)
            original_title = track['name']
            artist = track['artists'][0]['name']
            
            clean_title = clean_song_title(original_title)
            print(f"Looking for lyrics: {clean_title} - {artist}")
            
            genius_song = genius.search_song(clean_title, artist)
            
            # Fix: check it's actually a Song object, not a dict
            if genius_song and not isinstance(genius_song, dict) and genius_song.lyrics:
                return genius_song.lyrics
                
            if ' - ' in clean_title:
                simple_title = clean_title.split(' - ')[0].strip()
                print(f"Retry with simpler title: {simple_title}")
                genius_song = genius.search_song(simple_title, artist)
                if genius_song and not isinstance(genius_song, dict) and genius_song.lyrics:
                    return genius_song.lyrics
                    
        except Exception as e:
            print(f"Attempt {attempt+1} failed for track {track_id}: {e}")
            time.sleep(2)
    return None

def clean_lyrics_and_extract_contributors(raw_lyrics):
    match = re.search(r"(\d+)\s+Contributor", raw_lyrics, re.IGNORECASE)
    contributors = int(match.group(1)) if match else None
    
    lyrics_only = re.sub(r'^.*?Lyrics', '', raw_lyrics, flags=re.IGNORECASE | re.DOTALL).strip()
    
    lyrics_only = re.sub(r'\[.*?\]', '', lyrics_only)
    lyrics_only = re.sub(r'\s+', ' ', lyrics_only).strip()
    
    return contributors, lyrics_only

def analyze_lyrics_structure(lyrics):
    sections = re.findall(r'\[(.*?)\]', lyrics)
    simplified = [re.sub(r'\s*\d+', '', s).strip().lower() for s in sections]
    structure_count = Counter(simplified)
    return dict(structure_count)


def main():
    added = 0
    seen_ids = set()
    print(f"Starting data collection. Target: {TARGET_COUNT} songs.")
    
    while added < TARGET_COUNT:
        try:
            song = get_random_song()
            
            if not song or song['track_id'] in seen_ids or song['genre'] == "unknown":
                continue
            
            if not is_latin_alphabet(song['title']):
                print(f"Skipping (Non-Latin alphabet): {song['title']}")
                continue


            seen_ids.add(song['track_id'])

            existing = supabase.table(TABLE_NAME).select("track_id").eq("track_id", song["track_id"]).execute()
            if existing.data:
                continue

            lyrics = get_lyrics_from_spotify_id(song['track_id'])
            if not lyrics:
                continue

            if not is_english(lyrics):
                print(f"Skipping non-English content: {song['title']} - {song['artist']}")
                continue

            contributors, clean_lyrics = clean_lyrics_and_extract_contributors(lyrics)
            raw_structure = analyze_lyrics_structure(lyrics)
            
            cleaned_structure = {}
            for key, value in raw_structure.items():
                new_key = clean_key(key)
                if new_key:
                    cleaned_structure[new_key] = cleaned_structure.get(new_key, 0) + value

            song['lyrics'] = clean_lyrics
            song['lyrics_structure'] = cleaned_structure
            song['contributors'] = contributors

            supabase.table(TABLE_NAME).insert(song).execute()
            added += 1
            print(f"{added}/{TARGET_COUNT}: {song['title']} - {song['artist']}")

        except Exception as e:
            print(f"Error processing loop: {e}")
            time.sleep(2)
            continue

        time.sleep(1.5)

if __name__ == '__main__':
    main()
