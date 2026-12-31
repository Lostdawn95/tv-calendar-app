from __future__ import annotations

"""Trakt anticipated-movies scraping, grouped by franchise universe."""

import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime

import pandas as pd
from bs4 import BeautifulSoup

from .. import config
from ..infra import http
from ..infra.logging_setup import get_logger
from .tmdb import get_tmdb_poster_url

log = get_logger(__name__)

#: Module-level cache of the scraped frame (preserved from ``func.going_cache``).
going_cache = None

def fetch_and_group_anticipated_movies(universe_filter=None, force_refresh=False):
    global going_cache

    # Only fetch if cache is empty or refresh requested
    if force_refresh or going_cache is None:
        log.info("Fetching from Trakt (Excel skipped)...")
        max_threads = config.THREADS_FROM_TRAKT
        max_pages = config.MAX_PAGES_FROM_TRAKT

        def get_session():
            # Was a per-thread bare Session; now the process-wide pooled+retrying
            # session, so Trakt fan-out reuses connections instead of
            # re-handshaking per worker.
            return http.get_session()

        def identify_universe(title):
            tl = title.lower()
            for kw in config.marvel_keywords:
                if kw in tl:
                    return 'Marvel Universe'
            for kw in config.dc_keywords:
                if kw in tl:
                    return 'DC Universe'
            for kw in config.star_wars_keywords:
                if kw in tl:
                    return 'Star Wars Universe'
            for kw in config.jurassic_park_keywords:
                if kw in tl:
                    return 'Jurassic Park Universe'
            for kw in config.lotr_keywords:
                if kw in tl:
                    return 'Lord of the Rings / Middle-earth Universe'
            for kw in config.alien_predator_keywords:
                if kw in tl:
                    return 'Alien/Predator Universe'
            for kw in config.avatar_keywords:
                if kw in tl:
                    return 'Avatar Universe'
            return 'Other'

        def get_poster_and_genres(url, title):
            sess = get_session()
            try:
                r = sess.get(url, timeout=10)
                r.raise_for_status()
                soup = BeautifulSoup(r.text, 'html.parser')

                # This function calls get_tmdb_poster_url(title),
                # which already returns config.NoImageFound if nothing is found.
                poster = get_tmdb_poster_url(title)

                # Extract all genres from the Trakt page
                genres = [g.get_text(strip=True) for g in soup.select('span[itemprop="genre"]')]

                return poster, genres
            except Exception:
                # If anything goes wrong (network error, parsing error, etc.),
                # we return (None, []) and let poster fallback happen later.
                return None, []

        def fetch_page(page):
            sess = get_session()
            try:
                r = sess.get(
                    f"https://trakt.tv/movies/anticipated?page={page}",
                    headers={"User-Agent": "Mozilla/5.0"},
                    timeout=10
                )
                r.raise_for_status()
            except Exception as e:
                log.error(f"⚠️ Skipping page {page} due to error: {e}")
                return []   # <-- DO NOT CRASH. Just skip this page.
        
            soup = BeautifulSoup(r.text, 'html.parser')
            out = []
        
            for itm in soup.select("div.grid-item[data-type='movie']"):
                title_tag = itm.select_one("a.titles-link h3")
                title = title_tag.text.strip() if title_tag else 'Unknown'
        
                url = 'https://trakt.tv' + itm['data-url']
        
                ds = itm.select_one('span.format-date')
                date = None
                if ds and ds.has_attr('data-date'):
                    try:
                        dt = datetime.strptime(ds['data-date'][:10], '%Y-%m-%d')
                        date = dt.strftime('%d/%m/%Y')
                    except:
                        pass
        
                rt = itm.get('data-runtime')
                runtime = int(rt) if rt and rt.isdigit() else None
        
                clean = re.sub(r"\s*\(\d{4}\)", "", title).strip()
        
                out.append({
                    'title': clean,
                    'exact_release_date': date,
                    'runtime_min': runtime,
                    'url': url
                })
        
            return out


        movies = []
        details = {}  # key = Trakt‐URL, value = (poster_url, [genre1, genre2, ...])

        # 1) Fetch all pages in parallel
        with ThreadPoolExecutor(max_workers=max_threads) as ex:
            page_futures = {ex.submit(fetch_page, p): p for p in range(1, max_pages + 1)}
            poster_futures = {}

            # 2) As each page completes, schedule poster+genre fetching
            for fut in as_completed(page_futures):
                page_movies = fut.result() or []   # <-- avoids None crash
                for m in page_movies:
                    movies.append(m)
                    poster_futures[ex.submit(get_poster_and_genres, m['url'], m['title'])] = m['url']


            # 3) As each poster+genre job completes, store into details{}
            for fut in as_completed(poster_futures):
                details[poster_futures[fut]] = fut.result()

        # Build DataFrame from the raw movie list
        df = pd.DataFrame(movies)
        # If nothing was scraped due to 403 → return an empty but valid DataFrame
        if df.empty:
            log.warning("⚠️ No data fetched from Trakt (all pages forbidden). Returning empty DataFrame.")
        
            going_cache = pd.DataFrame({
                'Title': [],
                'Date': [],
                'Runtime': [],
                'URL': [],
                'poster_url': [],
                'genres': [],
                'universe': []
            })
        
            return going_cache

        
        df['universe'] = df['title'].apply(identify_universe)

        # ----- THIS IS THE ONLY LINE CHANGED: -----
        # If details.get(u)[0] is None, or details has no key, fallback to config.NoImageFound
        df['poster_url'] = df['url'].map(
            lambda u: (details.get(u, (None, []))[0] or config.NoImageFound)
        )
        # ---------------------------------------------

        df['genres'] = df['url'].map(lambda u: ", ".join(details.get(u, (None, []))[1]))

        df.rename(columns={
            'title': 'Title',
            'exact_release_date': 'Date',
            'runtime_min': 'Runtime',
            'url': 'URL'
        }, inplace=True)

        # Convert "Date" into datetime (where possible), sort, then re‐format back to dd/mm/YYYY
        df['Date'] = pd.to_datetime(df['Date'], format='%d/%m/%Y', errors='coerce')
        df.sort_values('Date', inplace=True)
        df['Date'] = df['Date'].dt.strftime('%d/%m/%Y').fillna('Unknown')

        log.info("Fetched from Trakt (no Excel).")
        going_cache = df

    # Always filter from RAM (going_cache)
    out_df = going_cache.copy()
    if universe_filter:
        uf = [k.strip().lower() for k in universe_filter.split(',')]
        alias_map = {
            'marvel': 'Marvel Universe',
            'dc': 'DC Universe',
            'dceu': 'DC Universe',
            'star wars': 'Star Wars Universe',
            'starwars': 'Star Wars Universe',
            'jurassic': 'Jurassic Park Universe',
            'lotr': 'Lord of the Rings / Middle-earth Universe',
            'middle-earth': 'Lord of the Rings / Middle-earth Universe',
            'alien': 'Alien/Predator Universe',
            'predator': 'Alien/Predator Universe',
            'avp': 'Alien/Predator Universe',
            'avatar': 'Avatar Universe',
            'other': 'Other'
        }
        selected = {alias_map[k] for k in uf if k in alias_map}
        if selected:
            out_df = out_df[out_df['universe'].isin(selected)].reset_index(drop=True)
        else:
            out_df = out_df.iloc[0:0]

    return out_df
