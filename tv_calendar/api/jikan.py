from __future__ import annotations

"""MyAnimeList access via the Jikan API and MAL page scraping."""

import urllib.parse
from functools import lru_cache

import requests
from bs4 import BeautifulSoup

from ..infra import http
from ..infra.logging_setup import get_logger

log = get_logger(__name__)

@lru_cache(maxsize=1000)
def get_mal_anime_url(show_name):
    try:
        url = f"https://api.jikan.moe/v4/anime?q={urllib.parse.quote(show_name)}&limit=3&type=tv"
        r = http.get(url, timeout=5)
        if r.ok:
            results = r.json().get("data", [])
            for item in results:
                if item.get("title", "").lower() == show_name.lower():
                    return item["url"]
            if results:
                return results[0]["url"]
    except Exception as e:
        log.error(f"❌ Jikan MAL lookup failed for '{show_name}': {e}")
    return f"https://myanimelist.net/search/all?q={urllib.parse.quote(show_name)}"

def extract_anime_info(url):
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/58.0.3029.110 Safari/537.3'
    }
    
    try:
        response = http.get(url, headers=headers)
        response.raise_for_status()
    except requests.exceptions.RequestException as e:
        return None, None, None, None, None, None, f"Failed to retrieve page: {str(e)}"

    soup = BeautifulSoup(response.text, 'html.parser')
    
    # Extract poster URL
    img_tag = soup.find('img', {'itemprop': 'image'})
    poster_url = img_tag.get('data-src') or img_tag.get('src') if img_tag else ''

    # Helper function to extract fields
    def extract_field(field_name):
        span = soup.find('span', class_='dark_text', string=f"{field_name}:")
        if span:
            return span.parent.get_text(strip=True).replace(f'{field_name}:', '').strip()
        return 'N/A'

    type_ = extract_field('Type')
    episodes = extract_field('Episodes')
    status = extract_field('Status')
    aired = extract_field('Aired')
    premiered = extract_field('Premiered')

    return poster_url, type_, episodes, status, aired, premiered
