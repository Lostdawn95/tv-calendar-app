from __future__ import annotations

"""OMDb access (IMDb ratings)."""

from .. import config
from ..infra import http
from ..infra.logging_setup import get_logger

log = get_logger(__name__)

def get_imdb_rating(tmdb_id, title):
    api_key = config.OMDB_API_KEY  # was a hardcoded 'YOUR_OMDB_API_KEY' placeholder
    url = f"http://www.omdbapi.com/?t={title}&apikey={api_key}"
    response = http.get(url)
    data = response.json()
    
    if data.get("Response") == "True":
        return data.get("imdbRating", "N/A")
    return "N/A"  # Default in case IMDb rating is not found
