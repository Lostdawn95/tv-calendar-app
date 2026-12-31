from __future__ import annotations

"""Box Office Mojo scraping and TMDB financial enrichment."""

import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import pandas as pd
from bs4 import BeautifulSoup

from .. import config
from ..infra import http
from ..infra.logging_setup import get_logger
from .tmdb import cached_israeli_release_date, get_imdb_id, get_tmdb_matches

log = get_logger(__name__)

def fetch_box_office(imdb_id):
    url = f"https://www.boxofficemojo.com/title/{imdb_id}/"
    headers = {'User-Agent': 'Mozilla/5.0'}
    data = {
        "budget": "N/A",
        "domestic": "N/A",
        "domestic_opening": "N/A",
        "international": "N/A",
        "worldwide": "N/A",
        "profit": "N/A"
    }

    try:
        response = http.get(url, headers=headers, timeout=10)
        if response.status_code == 200:
            soup = BeautifulSoup(response.text, 'html.parser')
            
            # Box Office Mojo scraping logic
            performance_div = soup.find('div', class_='mojo-performance-summary-table')
            if performance_div:
                sections = performance_div.find_all('div', class_='a-section a-spacing-none')
                for section in sections:
                    label_tag = section.find('span', class_='a-size-small')
                    if not label_tag:
                        continue
                    label_text = label_tag.get_text(strip=True)
                    money_tag = section.find('span', class_='money')
                    if not money_tag:
                        continue
                    value = money_tag.get_text(strip=True)

                    if "Domestic" in label_text:
                        percent = section.find('span', class_='percent').get_text(strip=True)
                        data["domestic"] = f"{value} ({percent})"
                    elif "International" in label_text:
                        percent = section.find('span', class_='percent').get_text(strip=True)
                        data["international"] = f"{value} ({percent})"
                    elif "Worldwide" in label_text:
                        data["worldwide"] = value

            # Budget & opening
            info_sections = soup.find_all('div', class_='a-section a-spacing-none')
            for section in info_sections:
                label_tag = section.find('span')
                if not label_tag:
                    continue
                label = label_tag.get_text(strip=True)
                if label == "Domestic Opening":
                    value = section.find('span', class_='money').get_text(strip=True)
                    data["domestic_opening"] = value
                elif label == "Budget":
                    value = section.find('span', class_='money').get_text(strip=True)
                    data["budget"] = value

            # TMDB fallback for missing data
            if data["budget"] == "N/A" or data["worldwide"] == "N/A":
                tmdb_url = f"{config.TMDB_API_BASE}/find/{imdb_id}"
                params = {"api_key": config.TMDB_API_KEY, "external_source": "imdb_id"}
                tmdb_response = http.get(tmdb_url, params=params).json()
                movie_results = tmdb_response.get("movie_results", [])
                if movie_results:
                    tmdb_id = movie_results[0].get("id")
                    if tmdb_id:
                        detail_url = f"{config.TMDB_API_BASE}/movie/{tmdb_id}"
                        detail_params = {"api_key": config.TMDB_API_KEY}
                        detail_response = http.get(detail_url, params=detail_params).json()
                        data["budget"] = detail_response.get("budget", 0)
                        data["worldwide"] = detail_response.get("revenue", 0)

            # Calculate numeric profit
            try:
                budget_num = int(str(data["budget"]).replace('$', '').replace(',', '')) 
                revenue_num = int(str(data["worldwide"]).replace('$', '').replace(',', ''))
                data["profit"] = revenue_num - budget_num
            except Exception as e:
                log.error(f"Profit calculation error: {e}")
                data["profit"] = "N/A"

            # Final validation (MUST BE INSIDE THE TRY BLOCK)
            if data["budget"] in [0, "0", "N/A"] or data["worldwide"] in [0, "0", "N/A"]:
                data["budget"] = "N/A"
                data["worldwide"] = "N/A"

    except Exception as e:
        log.error(f"Box office fetch error: {e}")

    return data   

def get_franchise_movies_df(franchise):
    franchise = franchise.lower()
    urls = {
        "star wars": ["https://www.boxofficemojo.com/franchise/fr3125251845/"],
        "avp": [
            "https://www.boxofficemojo.com/franchise/fr2403831557/",
            "https://www.boxofficemojo.com/franchise/fr3225915141/"
        ],
        "dc universe": ["https://www.boxofficemojo.com/franchise/fr340233989/"],
        "mcu": ["https://www.boxofficemojo.com/franchise/fr541495045/"],
        "jurassic park": ["https://www.boxofficemojo.com/franchise/fr2571603717/"],
        "middle earth": ["https://www.boxofficemojo.com/franchise/fr793218821/"]
        }

    if franchise not in urls:
        log.info(f"Franchise '{franchise}' not supported.")
        return pd.DataFrame()

    # Step 1: Scrape movie names from Box Office Mojo
    movie_names = []
    for url in urls[franchise]:
        response = http.get(url, headers={"User-Agent": "Mozilla/5.0"})
        if response.status_code != 200:
            log.error(f"Failed to fetch {url}")
            continue
        soup = BeautifulSoup(response.text, 'html.parser')
        table = soup.find('table')
        if not table:
            continue
        rows = table.find_all('tr')[1:]
        for row in rows:
            cols = row.find_all('td')
            if len(cols) > 1:
                title = cols[1].text.strip()
                if title not in movie_names:
                    movie_names.append(title)

    # --- Exclude titles containing "Re-release", "anniversary", or "Director's Cut" ---
    filtered_movie_names = []

    for title in movie_names:
        lower_title = title.lower().replace("-", "")  # Normalize for dashless match
        if any(keyword.replace("-", "") in lower_title for keyword in config.exclusion_keywords):
            continue
        filtered_movie_names.append(title)
    # (Was indented inside the loop: with every title excluded, the unfiltered
    # list survived.)
    movie_names = filtered_movie_names

    # Step 2: TMDB data for each movie — in parallel. This ran one film at a
    # time with a 0.3 s pause each (~10 s for Star Wars / DC); TMDB's limit is
    # ~50 requests/s, far above 8 workers x 2 requests per film.
    with ThreadPoolExecutor(max_workers=8) as pool:
        found = list(pool.map(_franchise_record, movie_names))
    records = [r for r in found if r]

    df = pd.DataFrame(records)
    return df


def _franchise_record(name):
    """TMDB search + details for one Box Office Mojo title, or None."""
    try:
        search_resp = http.get(f"{config.TMDB_API_BASE}/search/movie", params={
            "api_key": config.TMDB_API_KEY,
            "query": name,
            "include_adult": False,
            "language": "en-US",
            "page": 1,
        })
        if search_resp.status_code != 200:
            log.error(f"TMDb search failed for {name}")
            return None
        results = search_resp.json().get("results", [])
        if not results:
            log.warning(f"No TMDb results for {name}")
            return None

        # Exact title match (case-insensitive), else the first result.
        name_lower = name.lower()
        movie_id = next((r['id'] for r in results if r.get("title", "").lower() == name_lower),
                        results[0]['id'])

        detail_resp = http.get(f"{config.TMDB_API_BASE}/movie/{movie_id}",
                               params={"api_key": config.TMDB_API_KEY, "language": "en-US"})
        if detail_resp.status_code != 200:
            log.error(f"TMDb details fetch failed for movie ID {movie_id}")
            return None
        details = detail_resp.json()
    except Exception as exc:
        log.error(f"TMDb lookup failed for {name}: {exc}")
        return None

    budget = details.get("budget") or None
    revenue = details.get("revenue") or None
    release_date = details.get("release_date") or None
    poster_path = details.get("poster_path")
    poster_url = f"{config.TMDB_IMAGE_BASE}{poster_path}" if poster_path else None
    profit = revenue - budget if budget is not None and revenue is not None else None
    tmdb_url = f"https://www.themoviedb.org/movie/{movie_id}"

    return {
        "Name": name,
        "Date": release_date,
        "Budget": budget,
        "Worldwide Gross": revenue,
        "Profit": profit,
        "Poster URL": poster_url,
        "TMDb URL": tmdb_url,
        # Add clickable HTML link column
        "Name (Link)": f'<a href="{tmdb_url}" target="_blank">{name}</a>'
    }

def search_movie_box_office(movie_name, max_results=8):
    results = get_tmdb_matches(movie_name, max_results)
    output = []

    for movie in results[:max_results]:
        release_date_str = movie.get("release_date", "")
        try:
            release_date = datetime.strptime(release_date_str, "%Y-%m-%d") if release_date_str else None
        except ValueError:
            release_date = None
        
        year = release_date.year if release_date else (release_date_str[:4] if release_date_str else "N/A")

        # Get Israeli release date - MODIFIED SECTION
        tmdb_id = movie.get('id')
        il_release_date = cached_israeli_release_date(tmdb_id)
        formatted_il_date = "N/A"
        raw_release_date = ""  # Store raw date for fallback
        if il_release_date:
            try:
                il_date_obj = datetime.strptime(il_release_date, "%Y-%m-%d")
                formatted_il_date = il_date_obj.strftime("%d/%m/%Y") + " (IL)"
                raw_release_date = il_release_date  # Store original format
            except Exception as e:
                log.error(f"Error formatting IL date: {e}")
                formatted_il_date = "N/A"
                raw_release_date = il_release_date

        output.append({
            "title": f"{movie.get('title', 'Unknown')} ({year})",
            "poster_url": f"https://image.tmdb.org/t/p/w154{movie.get('poster_path')}" if movie.get('poster_path') else None,
            "release_date": release_date,
            "raw_release_date": raw_release_date,  # Added raw date storage
            "il_release_date": formatted_il_date,
            "tmdb_id": tmdb_id,
            **fetch_box_office(get_imdb_id(movie.get('id')))
        })
    
    output.sort(key=lambda x: x["release_date"] or datetime.min, reverse=True)
    return output
