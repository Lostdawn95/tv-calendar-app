from __future__ import annotations

"""Presentational helpers: rating colour scales, ratings tables, box-office
cards and Rotten Tomatoes badge selection.

Component trees and style dicts are unchanged from ``func.py``.
"""

from bs4 import BeautifulSoup
from dash import dash_table, html

from .. import config
from ..api.tmdb import get_imdb_id
from ..infra import http
from ..infra.logging_setup import get_logger
from . import israel

log = get_logger(__name__)

def get_rating_color(rating):
    if isinstance(rating, str):
        return '#444'  # Default color for missing ratings
    if rating >= 9.0:
        return '#2e7d32'  # Dark green
    elif rating >= 8.0:
        return '#388e3c'  # Green
    elif rating >= 7.0:
        return '#fbc02d'  # Yellow
    elif rating >= 6.0:
        return '#fb8c00'  # Orange
    elif rating > 0.0:
        return '#e53935'  # Red
    else:
        return '#9e9e9e'  # Gray

def rating_color(r):
    if r is None:
        return 'transparent'  # Changed from grey to transparent
    if r >= 9.0:
        return '#005c00'
    elif r >= 8.5:
        return '#2e7d32'
    elif r >= 7.5:
        return '#fbc02d'
    elif r >= 6.5:
        return '#fb8c00'
    elif r >= 5.5:
        return '#e53935'
    else:
        return '#8e24aa'

def create_ratings_table(show_name):
    # Sample data to represent show seasons and episodes
    ratings_data = [
        {"season": 1, "episodes": [
            {"episode": 1, "rating": 9.1},
            {"episode": 2, "rating": 9.1},
            {"episode": 3, "rating": 8.1},
        ]},
        {"season": 2, "episodes": [
            {"episode": 1, "rating": 9.0},
            {"episode": 2, "rating": 8.3},
        ]}
    ]

    table = html.Table([
        html.Thead(html.Tr([html.Th("Season"), html.Th("Episode"), html.Th("Rating")])),
        html.Tbody([
            html.Tr([
                html.Td(f"S{season['season']}"),
                html.Td([f"E{ep['episode']}: {ep['rating']}" for ep in season['episodes']]),
                html.Td([get_rating_color(ep['rating']) for ep in season['episodes']])
            ]) for season in ratings_data
        ])
    ])

    return table

def fetch_seriesgraph_data(show_id):
    url = f'https://seriesgraph.com/show/{show_id}'
    response = http.get(url)
    soup = BeautifulSoup(response.content, 'html.parser')

    # Extract ratings data from the SeriesGraph page
    ratings_data = []
    # (Your logic to scrape and parse the ratings table)
    return ratings_data    

def build_ratings_table(episodes):
    if not episodes:
        return html.Div("No episodes available.", style={'color': '#ccc', 'padding': '10px'})

    # Group by season
    seasons = {}
    for ep in episodes:
        season = ep.get("Season", 0)
        if season not in seasons:
            seasons[season] = []
        seasons[season].append(ep)

    season_tables = []
    for season_num in sorted(seasons.keys()):
        eps = seasons[season_num]

        table = dash_table.DataTable(
            columns=[
                {"name": "Ep", "id": "Episode"},
                {"name": "Title", "id": "Title"},
                {"name": "Air Date", "id": "Air Date"},
                {"name": "Rating", "id": "Rating"},
            ],
            data=[{
                "Episode": ep.get("Episode", "?"),
                "Title": ep.get("Title", ""),
                "Air Date": ep.get("Air Date", ""),
                "Rating": f"{ep.get('Rating', 'N/A'):.1f}" if isinstance(ep.get('Rating'), (int, float)) else "N/A"
            } for ep in eps],
            style_table={'overflowX': 'auto'},
            style_cell={'textAlign': 'left', 'padding': '5px'},
            style_header={'backgroundColor': '#4CAF50', 'color': 'white', 'fontWeight': 'bold'},
            style_data={'backgroundColor': '#f9f9f9'},
            style_as_list_view=True
        )

        season_tables.append(html.Div([
            html.H4(f"Season {season_num}", style={'marginTop': '20px'}),
            table
        ]))

    return html.Div(season_tables, style={'padding': '20px'})

def get_tomatometer_icon(score):
    try:
        score = float(score)
        if score >= 80: return config.CERTIFIED_FRESH
        if score >= 60: return config.FRESH
        return config.ROTTEN
    except: return None

def get_popcornmeter_icon(score):
    try:
        score = float(score)
        if score >= 90: return config.VERIFIED_HOT
        if score >= 60: return config.HOT
        return config.STALE
    except: return None

def format_box_office_results(results):
    output = []
    for res in results:
        try:
            # ===== 1. Extract values with fallbacks =====
            raw_budget = res.get('budget', 0)
            raw_revenue = res.get('worldwide', res.get('revenue', 0))
            raw_profit = res.get('profit', 0)
            explicit_url = res.get('url')

            # ===== 2. Skip invalid entries =====
            if raw_budget in ["N/A", 0, "0", None]:
                continue

            # ===== 3. Format monetary values =====
            base_style = {
                'fontFamily': 'Arial, sans-serif',
                'color': '#000000',
                'fontWeight': 'bold'
            }

            # Budget formatting
            budget_str = f"${raw_budget:,.0f}" if isinstance(raw_budget, (int, float)) else "N/A"
            
            # Revenue formatting
            revenue_str = f"${raw_revenue:,.0f}" if isinstance(raw_revenue, (int, float)) else "N/A"

            # Profit formatting and styling
            if isinstance(raw_profit, (int, float)):
                profit_str = f"${raw_profit:,.0f}"
                profit_color = '#2e7d32' if raw_profit >= 0 else '#e53935'
            else:
                profit_str = "N/A"
                profit_color = 'inherit'

            # ===== 4. URL Handling =====
            # Rows that already carry the IMDb id skip a TMDB call per card
            # (it was ~0.7 s of every Marvel render); rows with no TMDB id
            # used to request /movie/None.
            imdb_id = res.get('imdb_id') or (get_imdb_id(res['tmdb_id']) if res.get('tmdb_id') else None)
            bom_url = f"https://www.boxofficemojo.com/title/{imdb_id}/" if imdb_id else None
            tmdb_url = f"https://www.themoviedb.org/movie/{res['tmdb_id']}" if 'tmdb_id' in res else "#"
            link_url = explicit_url or bom_url or tmdb_url

            # ===== 5. Israeli release date =====
            # Planet's date first (what Israeli cinemas actually show), else TMDB's IL date.
            il_date = res.get('il_release_date')
            raw_year = str(res.get('raw_release_date') or res.get('release_date') or "")[:4]
            planet_chip = israel.chip_for(res.get('title') or "", int(raw_year) if raw_year.isdigit() else None)
            il_display = html.Div(planet_chip, style={'margin': '2px 0 4px'}) if planet_chip is not None else html.Div([
                html.Img(
                    src="https://flagcdn.com/w20/il.png",
                    style={'height': '14px', 'marginRight': '5px'}
                ),
                html.Span(il_date, style={'color': '#2196F3', 'fontWeight': 'bold'})
            ]) if il_date and il_date != "N/A" else None

            # ===== 6. Poster handling =====
            poster_url = res.get('poster_url') or (
                f"https://image.tmdb.org/t/p/w154{res['poster_path']}" 
                if res.get('poster_path') 
                else 'https://via.placeholder.com/154x231?text=No+Poster'
            )


            # ===== 7. Build components =====
            card_style = {
                'display': 'flex',
                'padding': '15px',
                'backgroundColor': '#fafafa',
                'borderRadius': '8px',
                'marginBottom': '15px',
                'boxShadow': '0 2px 4px rgba(0,0,0,0.1)',
                'transition': 'all 0.2s ease'
            }

            output.append(html.Div([
                html.Div([
                    # Poster image
                    html.A(
                        html.Img(
                            src=poster_url,
                            style={
                                'height': '170px',
                                'width': '102px',
                                'marginRight': '15px',
                                'objectFit': 'cover',
                                'borderRadius': '4px'
                            }
                        ),
                        href=link_url,
                        target='_blank',
                        title="View details"
                    ),
                    
                    # Text content
                    html.Div([
                        # Title
                        html.A(
                            res.get('title', 'Untitled'),
                            href=link_url,
                            target='_blank',
                            style={
                                **base_style,
                                'fontSize': '18px',
                                'textDecoration': 'none',
                                'marginBottom': '8px',
                                'display': 'block'
                            }
                        ),
                        
                        # Israeli date
                        il_display,
                        
                        # Financial metrics
                        html.Div([
                            html.Div(
                                f"💰 Budget: {budget_str}",
                                style={**base_style, 'fontSize': '15px', 'marginTop': '12px'}
                            ),
                            html.Div(
                                f"🌍 Revenue: {revenue_str}",
                                style={**base_style, 'fontSize': '15px', 'marginTop': '6px'}
                            ),
                            html.Div(
                                f"📈 Profit: {profit_str}",
                                style={
                                    **base_style,
                                    'color': profit_color,
                                    'fontSize': '16px',  # 1px larger than others
                                    'marginTop': '8px'
                                }
                            )
                        ])
                    ])
                ], style=card_style)
            ]))

        except Exception as e:
            log.error(f"Error formatting movie entry: {e}")
            continue

    return output if output else html.Div(
        "No results found",
        style={'color': '#888', 'padding': '20px', 'textAlign': 'center'}
    )
