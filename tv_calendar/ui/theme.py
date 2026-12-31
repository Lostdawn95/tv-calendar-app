from __future__ import annotations

"""Style constants — carved verbatim from ``style.py``.

Every dict is byte-identical to the original: no colour, pixel value, font or
shadow has been touched. Imported as ``style`` by the layout and callbacks so
existing references keep resolving.
"""

from .. import config
# Add these to your existing style.py
EPISODE_CARD_STYLE = {'marginBottom': '2px'}
MOVIE_BOX_OFFICE_CARD_STYLE = {'marginBottom': '2px'}
UPCOMING_CARD_STYLE = {'marginBottom': config.gap_between_widgets}
TVSHOW_CARD_STYLE = {'marginBottom': config.gap_between_widgets}
GENRE_FILTER_CARD_STYLE = {'marginBottom': config.gap_between_widgets}

# # Also ensure these config-related variables are defined in config.py:
# gap_between_widgets = '10px'  # or your preferred value
# padding_inside_widget = '10px'  # or your preferred value

# Colors
COLOR_TEXT_DARK = '#ffffff'
COLOR_TEXT_LIGHT = '#000000'
COLOR_BORDER_DARK = '#444444'
COLOR_BORDER_LIGHT = '#dddddd'
COLOR_DARK_PANEL = '#2a2a2a'
COLOR_LIGHT_BG = '#f9f9f9'

TOGGLE_BUTTON_STYLE = {
    'background': 'none',
    'border': 'none',
    'width': '100%',
    'textAlign': 'left',
    'fontWeight': '650',
    'fontSize': '14px',
    'color': 'var(--tvc-text)',
    'cursor': 'pointer',
    'padding': config.padding_inside_widget
}

CARD_HEADER_STYLE = {'padding': '0'}

COLLAPSE_DIV_STYLE = {'height': '100%'}

#: For a card whose open content can genuinely be very tall and variable in
#: length (MCU Phases: up to 6 phase cards, 66+ chips) — COLLAPSE_DIV_STYLE's
#: bare `height: 100%` has no overflow handling, so content taller than
#: whatever height gets measured at the moment the collapse opens either
#: gets clipped with no way to scroll to it, or bleeds outside its box and
#: overlaps the cards above it. Bounded height + internal scroll instead:
#: the card itself stays a fixed, predictable size in the sidebar, and
#: everything long lives inside its own scrollbar.
TALL_COLLAPSE_DIV_STYLE = {
    'maxHeight': '65vh',
    'overflowY': 'auto',
    'overflowX': 'hidden',
}

#: Compact search rows: 32px boxes and buttons (were ~45px — with several
#: panels open the search rows took a large share of the sidebar).
SEARCH_ROW_HEIGHT = '32px'

SEARCH_INPUT_STYLE = {
    'width': '100%',
    'height': SEARCH_ROW_HEIGHT,
    'padding': '4px 12px',
    'fontSize': '14px',
    'border': '1px solid var(--tvc-border-strong)',
    'borderRadius': '8px',
    'backgroundColor': 'var(--tvc-surface)',
    'color': 'var(--tvc-text)',
    'marginRight': '10px'
}

ADD_BUTTON_STYLE = {
    'height': SEARCH_ROW_HEIGHT,
    'padding': '0 16px',
    'backgroundColor': 'var(--tvc-accent-solid)',
    'color': 'white',
    'border': 'none',
    'borderRadius': '8px',
    'cursor': 'pointer',
    'fontSize': '14px',
    'marginLeft': '10px'
}

RATING_BUTTON_STYLE = {
    'height': SEARCH_ROW_HEIGHT,
    'padding': '0 16px',
    'backgroundColor': 'var(--tvc-surface)',
    'color': 'var(--tvc-text)',
    'border': '1px solid var(--tvc-border-strong)',
    'borderRadius': '8px',
    'cursor': 'pointer',
    'fontSize': '14px',
    'marginLeft': '10px',
    'whiteSpace': 'nowrap',
    'flex': '0 0 auto',
}

INPUT_BUTTON_ROW_STYLE = {
    'display': 'flex',
    'alignItems': 'center',
    'marginBottom': '2px'
}

CHECKBOX_LABEL_STYLE = {
    'display': 'inline-flex',
    'alignItems': 'center',
    'marginRight': '15px',
    'fontSize': config.check_box_font,
    'verticalAlign': 'middle'
}

CHECKBOX_INPUT_STYLE = {
    'marginRight': '8px',
    'verticalAlign': 'middle'  # ← Add this from original
}

SEARCH_RESULTS_STYLE = {
    'height': '100%',
    'overflowY': 'auto'
}

CARD_BODY_STYLE = {
    'height': '100%',
    'padding': '10px'
}

SEARCH_CARD_STYLE = {'marginBottom': '2px'}

EPISODE_SEARCH_INPUT_STYLE = {
    'width': '100%',
    'height': SEARCH_ROW_HEIGHT,
    'padding': '4px 12px',
    'fontSize': '14px',
    'borderRadius': '8px',
    'border': '1px solid var(--tvc-border-strong)',
    'backgroundColor': 'var(--tvc-surface)',
    'color': 'var(--tvc-text)',
    'marginRight': '10px'
}

EPISODE_SEARCH_BUTTON_STYLE = {
    'height': SEARCH_ROW_HEIGHT,
    'padding': '0 16px',
    'backgroundColor': 'var(--tvc-accent-solid)',
    'color': 'white',
    'border': 'none',
    'borderRadius': '8px',
    'cursor': 'pointer',
    'fontSize': '14px',
    'marginLeft': '10px'
}

EPISODE_DETAILS_CONTAINER_STYLE = {
    'height': '100%',
    'overflowY': 'auto'
}

MOVIE_SEARCH_INPUT_STYLE = EPISODE_SEARCH_INPUT_STYLE
MOVIE_SEARCH_BUTTON_STYLE = EPISODE_SEARCH_BUTTON_STYLE

MOVIE_BOX_OFFICE_CONTAINER_STYLE = {
    'overflowY': 'auto',
    'border': '1px solid var(--tvc-border)',
    'borderRadius': '10px',
    'padding': '10px',
    'backgroundColor': 'var(--tvc-surface-2)'
}

UPCOMING_MEDIA_ROW_STYLE = {
    'display': 'flex',
    'justifyContent': 'flex-start',
    'alignItems': 'center',
    'marginLeft': '10px',
    'marginBottom': '5px'
}

LINKS_LABEL_STYLE = {
    'fontSize': '14px',
    'fontWeight': 'bold',
    'marginRight': '10px',
    'verticalAlign': 'middle'
}

UPCOMING_LINK_ROW_STYLE = {
    'display': 'flex',
    'alignItems': 'center',
    'marginLeft': '10px'
}

UPCOMING_FILTER_WRAPPER_STYLE = {
    'display': 'flex',
    'flexDirection': 'column',
    'alignItems': 'flex-start',
    'width': '100%',
    'minHeight': '60px'
}

UPCOMING_RELEASES_CONTAINER_STYLE = {
    'height': '100%',
    'overflowY': 'auto'
}

TVSHOW_SEARCH_INPUT_STYLE = EPISODE_SEARCH_INPUT_STYLE
TVSHOW_SEARCH_BUTTON_STYLE = EPISODE_SEARCH_BUTTON_STYLE

TVSHOW_CHECKLIST_STYLE = {
    'display': 'flex',
    'flexWrap': 'wrap',
    'gap': '4px'
}

TVSHOW_RESULTS_CONTAINER_STYLE = {
    'overflowY': 'auto',
    'border': '1px solid var(--tvc-border)',
    'borderRadius': '10px',
    'padding': '10px',
    'marginTop': '10px',
    'backgroundColor': 'var(--tvc-surface-2)'
}

GENRE_UPCOMING_CONTAINER_STYLE = {
    'height': '100%',
    'overflowY': 'auto'
}

LEFT_PANEL_STYLE = {
    'width': config.left_panel_width,
    'height': '95vh',
    'display': 'flex',
    'flexDirection': 'column',
    'padding': '3px',
    'gap': '1px',
    'overflow': 'hidden'
}

OVERLAY_DIV_STYLE = {
    'position': 'fixed',
    'top': '0',
    'left': '0',
    'width': '100%',
    'height': '100%',
    'backgroundColor': 'rgba(0, 0, 0, 0.5)',
    'zIndex': '900',
    'display': 'none',
    'transition': 'opacity 0.4s ease'
}

CLOSE_RATINGS_BUTTON_STYLE = {
    'position': 'absolute',
    'top': '5px',
    'right': '5px',
    'background': 'none',
    'border': 'none',
    'color': 'white',
    'cursor': 'pointer',
    'fontSize': '16px'
}

RATINGS_CONTENT_WRAPPER_STYLE = {
    'position': 'relative',
    'padding': '20px'
}

RATINGS_PANEL_STYLE = {
    'width': '200px',  # ← Keep fixed width
    # Shortened by the offset so the panel still ends at the same place on screen
    # instead of running off the bottom.
    'height': f'calc(95vh - {config.RATINGS_PANEL_TOP_OFFSET})',
    'overflowY': 'auto',
    'backgroundColor': config.COLOR_DARK_PANEL,
    'position': 'fixed',
    # Starts below the floating button row rather than behind it.
    'top': config.RATINGS_PANEL_TOP_OFFSET,
    'left': f'calc({config.left_panel_width} + 30px)',
    'transition': 'all 0.3s ease',
    'zIndex': '1000',
    'borderLeft': f'1px solid {config.COLOR_BORDER_DARK}',
    'visibility': 'hidden'
}

NAV_BUTTON_STYLE = {
    'padding': '10px 20px',
    'fontSize': '16px',
    'flexShrink': '0'
}

MONTH_TITLE_STYLE = {
    'margin': '0 20px',
    'fontSize': '24px',
    'minWidth': '180px',
    'textAlign': 'center',
    'flexShrink': '0'
}

MONTH_NAV_CONTAINER_STYLE = {
    'display': 'flex',
    'alignItems': 'center',
    'flex': '1',
    'justifyContent': 'center'
}

THEME_TOGGLE_CHECKLIST_STYLE = {
    'position': 'relative',
    'display': 'inline-block',
    'width': '46px',
    'height': '24px',
    'verticalAlign': 'middle',
    'margin': '0'
}

THEME_TOGGLE_LABEL_STYLE = {
    'fontSize': '13px',
    'fontWeight': '600',
    'letterSpacing': '0.02em',
    'color': 'inherit',
    'opacity': '0.85',
    'userSelect': 'none',
    'whiteSpace': 'nowrap'
}

THEME_TOGGLE_CONTAINER_STYLE = {
    'display': 'flex',
    'alignItems': 'center',
    'gap': '8px',
    'padding': '4px 14px 4px 14px',
    'borderRadius': '999px',
    'border': '1px solid var(--tvc-border)',
    'backgroundColor': 'var(--tvc-surface)',
    'boxShadow': 'var(--tvc-shadow-sm)',
    'flexShrink': '0'
}

HEADER_ROW_STYLE = {
    'width': '100%',                # Use full width for alignment consistency
    'margin': '0 auto',             # No extra top margin, just center horizontally
    'display': 'flex',
    'alignItems': 'center',
    'justifyContent': 'space-between'   # Space between for left/right
}

CALENDAR_GRID_STYLE = {
    'margin': '0',
    'marginTop': '0px',
    'padding': '0',
    'paddingTop': '0px',
    'borderCollapse': 'collapse',
    'tableLayout': 'auto',
    'width': '100%'
}

CALENDAR_CONTAINER_STYLE = {
    'overflowX': 'auto',
    'width': '99%',
    'margin': '0 auto',
    'marginTop': '0px',
    'padding': '0',
    'paddingTop': '52px' # this changes the calender location from the top (clears the toolbar)
}

NOTIFICATION_OUTPUT_STYLE = {
    "height": "0",
    "minHeight": "0",
    "margin": "0",
    "padding": "0"
}


RIGHT_PANEL_STYLE = {
    'width': config.right_panel_width,
    'height': 'calc(100vh - 10px)',
    'overflow': 'auto',
    'padding': '0px',
    'boxSizing': 'border-box'
}

MAIN_CONTAINER_STYLE = {
    'display': 'flex',
    'height': '95vh',
    'width': '100%'
}

THEMED_CONTENT_STYLE = {
    'height': '95vh',
    'overflow': 'hidden'
}

MAIN_DIV_STYLE = {
    'height': '100vh',
    'margin': '0',
    'padding': '0',
    'overflow': 'hidden'
}

MOVIE_FILTER_CONTAINER_STYLE = {
    'display': 'grid',
    'gridTemplateColumns': 'repeat(6, 1fr)',  # Changed from 2 to 4 columns
    'gap': '2px',
    'padding': '0px',
    'justifyItems': 'center'
}
MOVIE_FILTER_LABEL_STYLE = {
    **CHECKBOX_LABEL_STYLE,  # Inherit base checkbox styles
    'display': 'flex',
    'gap': '8px',
    'justifyContent': 'flex-start',
    'margin': '0'
}

MOVIE_FILTER_INPUT_STYLE = {
    **CHECKBOX_INPUT_STYLE,  # Inherit base checkbox styles
    'display': 'inline-block',
    'width': '16px',
    'height': '16px'
}

# Then modify your existing checklist style to use these:
TVSHOW_CHECKLIST_STYLE = {
    'display': 'flex',
    'flexWrap': 'wrap',
    'gap': '4px',
    'justifyContent': 'flex-start'  # Added for consistency
}

UNIFORM_ICON_STYLE = {
    'filter': 'grayscale(100%) opacity(0.5)',
    'cursor': 'pointer',
    'transition': 'filter 0.3s ease',
    'height': '25px',
    'width': 'auto',
    'objectFit': 'contain',
    'marginTop': '4px',
    'marginBottom': '4px'
}

DAY_INPUT_CONTAINER = {
    'display': 'flex',
    'gap': '10px',
    'alignItems': 'center',
    'marginRight': '20px'
}

DAY_INPUT_STYLE = {
    'width': '70px',
    'padding': '4px 8px',
    'borderRadius': '8px',
    'border': '1px solid var(--tvc-border-strong)',
    'textAlign': 'center'
}

DAY_LABEL_STYLE = {
    'fontSize': '13px',
    'color': 'var(--tvc-text-2)',
    'whiteSpace': 'nowrap'
}

# In your style definitions
MARVEL_FILTER_ICON_STYLE = {**config.MarvelStyleIcon, **UNIFORM_ICON_STYLE}
DC_FILTER_ICON_STYLE = {**config.DCUStyleIcon, **UNIFORM_ICON_STYLE}
STAR_WARS_FILTER_ICON_STYLE = {**config.StarWarsStyleIcon, **UNIFORM_ICON_STYLE}
JURASSIC_FILTER_ICON_STYLE = {**config.JurassicStyleIcon, **UNIFORM_ICON_STYLE}
AVP_FILTER_ICON_STYLE = {**config.AvPStyleIcon, **UNIFORM_ICON_STYLE}
MIDDLE_EARTH_FILTER_ICON_STYLE = {**config.MiddleEarthStyleIcon, **UNIFORM_ICON_STYLE}
AVATAR_FILTER_ICON_STYLE = {**config.AvatarStyleIcon, **UNIFORM_ICON_STYLE}
OTHER_FILTER_ICON_STYLE = {**config.OtherStyleIcon, **UNIFORM_ICON_STYLE}
