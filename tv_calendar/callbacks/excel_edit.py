"""Pencil (✏️) modal: edit, save and delete workbook rows."""
from __future__ import annotations

import calendar
import json
import os
import re
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta
from functools import lru_cache
from urllib.parse import quote_plus

import dash
import dash_bootstrap_components as dbc
import pandas as pd
from bs4 import BeautifulSoup
from dash import ALL, Dash, Input, Output, State, callback_context as ctx
from dash import dash_table, dcc, exceptions, html, no_update
from dash.exceptions import PreventUpdate

from .. import config, func
from ..constants import DAILY_POP_UP_WINDOW_WIDTH
from ..domain.episodes import (
    fetch_tmdb_releases_by_date,
    fetch_upcoming_or_returning_shows,
    get_show_air_dates_by_id,
    get_show_episode_details,
    infer_season_numbers,
)
from ..domain.schedule import build_tv_and_movie_dicts_by_day_show
from ..excel.repository import repository
from ..excel.service import add_show_to_excel, load_current_data, update_excel_with_air_dates
from ..infra import http
from ..infra.http import session
from ..infra.logging_setup import get_logger
from ..state import state
from ..ui import components, options, theme as style
from ..ui.calendar_view import (
    create_calendar_grid,
    generate_calendar_from_dicts,
    get_checkbox_id,
    shifted_weekdays,
)

log = get_logger(__name__)





def register(app: Dash) -> None:
    """Attach this module's callbacks to ``app``."""
    @app.callback(
        Output('edit-row-dropdown', 'options'),
        Input('edit-excel-btn', 'n_clicks'),
        prevent_initial_call=True
    )
    def update_edit_dropdown_options(n_clicks):

        try:
            df = load_current_data()
        except Exception:
            return []
        options = [
            {"label": f"{row['Name']} ({row['Type']})", "value": idx}
            for idx, row in df.iterrows()
            if pd.notna(row.get('Name')) and pd.notna(row.get('Type'))
        ]
        return options

    @app.callback(
        Output('edit-modal', 'style'),
        [
            Input('edit-excel-btn', 'n_clicks'),
            Input('edit-save-btn', 'n_clicks'),
            Input('edit-cancel-btn', 'n_clicks'),
            Input('edit-delete-btn', 'n_clicks')       # ─── ADDED HERE
        ],
        [State('edit-modal', 'style')],
        prevent_initial_call=True
    )
    def toggle_edit_modal(open_btn, save_btn, cancel_btn, delete_btn, current_style):
        triggered = ctx.triggered_id
        # If pencil was clicked, show modal; otherwise hide (including save/cancel/delete)
        if triggered == 'edit-excel-btn':
            return {**current_style, 'display': 'flex'}
        return {**current_style, 'display': 'none'}

    @app.callback(
        [Output('edit-url', 'value'), 
         Output('edit-start-date', 'value'), 
         Output('edit-end-date', 'value'), 
         Output('edit-updatable', 'value'),
         Output('edit-offset', 'value')],
        Input('edit-row-dropdown', 'value'),
        prevent_initial_call=True
    )
    def populate_edit_fields(idx):
        if idx is None:
            return "", "", "", "", ""
    
        # LOAD FRESH DATA
        df = load_current_data()
    
        # Safety check in case the file is empty or index is out of bounds
        if df.empty or idx >= len(df):
            return "", "", "", "", ""

        row = df.iloc[idx]
    
        # Get existing offset, default to 0 (Relative Mode)
        val = row.get('ShiftOffset')
        if pd.isna(val) or val == "":
            val = 0
            
        return row.get('Link', ''), row.get('Start date', ''), row.get('End date', ''), row.get('Updatable', ''), val

    @app.callback(
        [Output('edit-modal-dummy-output', 'children'),
         Output('edit-action', 'data')],
        [
            Input('edit-save-btn', 'n_clicks'),
            Input('edit-delete-btn', 'n_clicks')
        ],
        [
            State('edit-row-dropdown', 'value'),
            State('edit-url', 'value'),
            State('edit-start-date', 'value'),
            State('edit-end-date', 'value'),
            State('edit-updatable', 'value'),
            State('edit-offset', 'value'),   # <--- New State
            State('edit-action', 'data')
        ],
        prevent_initial_call=True
    )
    def edit_modal_action(save_clicks, delete_clicks, idx, url, start, end, updatable, offset_val, current_val):
        import pandas as pd
        from datetime import datetime
        triggered = ctx.triggered_id

        if triggered == 'edit-save-btn' and save_clicks and idx is not None:
            df = load_current_data()

            df.at[idx, 'Link'] = url
            df.at[idx, 'Start date'] = start
            df.at[idx, 'End date'] = end
            df.at[idx, 'ShiftOffset'] = offset_val # <--- Save the offset

            try:
                parsed_date = datetime.strptime(start, "%d/%m/%Y").date()
                df.at[idx, 'Day'] = parsed_date.strftime("%A")
            except:
                pass

            media_type = str(df.at[idx, 'Type']).strip().lower()
            if media_type == 'movie':
                df.at[idx, 'Updatable'] = 'no'
            else:
                df.at[idx, 'Updatable'] = updatable

            repository.write_frame(df)
            return html.Div("Saved!", style={'color': '#4CAF50'}), current_val + 1

        if triggered == 'edit-delete-btn' and delete_clicks and idx is not None:
            df = load_current_data()
            if 0 <= idx < len(df):
                df = df.drop(idx).reset_index(drop=True)
                repository.write_frame(df)
            return html.Div("Deleted", style={'color': '#f44336'}), current_val + 1

        return dash.no_update, dash.no_update


