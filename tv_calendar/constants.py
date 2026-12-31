"""
Static, non-secret constants: theme colours, layout metrics, asset URLs, icon
styles, franchise keyword tables and TMDB id maps.

Carved verbatim from the original ``config.py`` so every colour, pixel value and
asset URL is byte-identical. Credentials and tunables moved to ``settings.py``.
"""
from __future__ import annotations

# Locally generated icons — see branding.py for why these are not hotlinks.
from . import branding

# === Global Theme Colors ===

# One palette for the whole app (2026-12 redesign). The same values are the
# CSS variables in ui/assets_css.py (DESIGN_TOKENS_CSS): neutral slate
# surfaces, hairline borders and a single indigo accent, instead of the old
# pure white / light-blue / black-border look.

# Page backgrounds (behind the panels and the calendar)
COLOR_PAGE_LIGHT = "#EEF1F5"
COLOR_PAGE_DARK = "#0B0E14"

# Panel / card surfaces
COLOR_LIGHT_BG = "#FFFFFF"
COLOR_DARK_BG = COLOR_PAGE_DARK
COLOR_DARK_PANEL = "#131823"

# Calendar day tiles
COLOR_CALENDAR_LIGHT = "#FFFFFF"
COLOR_CALENDAR_DARK = "#131823"
COLOR_CALENDAR_TODAY_LIGHT = "#EEF0FF"   # faint indigo tint
COLOR_CALENDAR_TODAY_DARK = "#1B1E3A"

# Text
COLOR_TEXT_LIGHT = "#111827"
COLOR_TEXT_DARK = "#E6E9EF"

# Borders: hairlines, never black/white
COLOR_BORDER_LIGHT = "#E3E7ED"
COLOR_BORDER_DARK = "#252D3D"

# Inputs / Listboxes
COLOR_INPUT_DARK = "#1A2030"

# The one accent colour (buttons, today, focus rings, selected states)
COLOR_ACCENT = "#4F46E5"
COLOR_ACCENT_DARK = "#8B85FF"



light_theme = {
    'backgroundColor': COLOR_PAGE_LIGHT,
    'color': COLOR_TEXT_LIGHT,
    'minHeight': '100vh',
    'padding': '10px',
    # No colour fade: the page, panels and calendar switch theme in the same
    # frame (a 0.3s fade on the page alone made the switch look staggered).
    'transition': 'none'
}

dark_theme = {
    'backgroundColor': COLOR_DARK_BG,
    'color': COLOR_TEXT_DARK,
    'minHeight': '100vh',  
    'padding': '10px',
    # No colour fade: the page, panels and calendar switch theme in the same
    # frame (a 0.3s fade on the page alone made the switch look staggered).
    'transition': 'none'
}

# === Layout Style Variables ===
search_bar_width = '100%'         # Already set to 100%
search_bar_height = '40px'
search_droplist_width = '100%'    # Match input
search_droplist_height = '30vh'
search_container_width = '100%'    # New variable for the container width

# Search bar positions (in pixels or percentage)
tvshow_searchbar_x = '0'           # Changed from '10px' to '0' for full width
tvshow_searchbar_y = '10px'


# Define padding variables if needed
padding_inside_widget = '2px'  # Customize as required
gap_between_widgets = '2px'    # Customize as required

# === Left Panel Size Control ===
left_panel_width = '22%'          # Controls width of the left panel
left_panel_padding = '1px'       # Padding inside left panel

# === Right Panel Size Control ===
right_panel_width = f"calc(100% - {left_panel_width})"

# === Poster in box office size ===
poster_height = 170
poster_width = 0.6 * poster_height

poster_height = f"{poster_height}px"
poster_width = f"{poster_width}px"

check_box_font = '13px'


NETWORK_IDS = {
    'disney': 2739,       # Disney+
    'marvel': 420,        # Marvel Studios
    'hbo': 49,            # HBO / Max
    'hbomax': 3186,
    'max': 5304,
    'netflix': 213,       # Netflix
    'hulu': 453,          # Hulu
    'fx': 88,             # FX
    'amazon': 1024,       # Amazon Studios (Amazon Originals)
    'amazonprimevideo': 119,  # Amazon Prime Video
    'cw': 2,             # The CW is 71
    'amc': 174,           # AMC
    'apple': 2552,        # Apple TV+
    'history': 65         # History Channel
}

# Pre-Marvel-Studios Marvel films, included alongside the Marvel Studios
# catalogue by the 🎬 Movie Box Office panel's "Marvel" filter
# (api/tmdb.fetch_marvel_movies_tmdb_only). RESTORED: this and that function
# were removed as "dead code", but callbacks/boxoffice.py still called the
# function, so ticking Marvel there raised AttributeError. Restored verbatim
# from the "2. TV Calendar post xlsx" archive. Box office deliberately wants
# ALL Marvel films incl. Fox/Sony ones — unlike the 🧤 MCU Phases widget,
# which must use get_mcu_lineup()'s curated keyword filter.
PRE_MCU_MOVIE_IDS = {
    "Blade": 36647,
    "Blade II": 36586,
    "Blade: Trinity": 36648,
    "X-Men": 36657,
    "X2": 36658,
    "X-Men: The Last Stand": 36668,
    "X-Men Origins: Wolverine": 2080,
    "X-Men: First Class": 49538,
    "Spider-Man": 557,
    "Spider-Man 2": 558,
    "Spider-Man 3": 559,
    "The Amazing Spider-Man": 1930,
    "The Amazing Spider-Man 2": 102382,
    "Fantastic Four": 9738,
    "Fantastic Four: Rise of the Silver Surfer": 1979,
    "Ghost Rider": 1250,
    "Ghost Rider: Spirit of Vengeance": 71676,
    "Daredevil": 9480,
    "Elektra": 9947,
    "Hulk": 1927,
    "The Punisher": 7220,
    "Punisher: War Zone": 13056
}

# DC Validation Lists
DC_BLACKLIST = [
    "The Monkey", "Steel", "Catwoman", "Jonah Hex",
    "Superman IV: The Quest for Peace", "Superman III"
]

DC_WHITELIST = [
    "Aquaman and the Lost Kingdom", "The Batman",
    "Joker: Folie à Deux", "Blue Beetle", "Black Adam"
]

exclusion_keywords = [
    "re-release", "rerelease",
    "imax release", "imaxrelease",
    "special edition", "specialedition",
    "3d release", "3drelease",
    "anniversary",
    "director's cut", "directors cut"
]
    

# Genre mapping from TMDB IDs to names
GENRE_MAPPING = {
    28: "Action",
    12: "Adventure",
    16: "Animation",
    35: "Comedy",
    80: "Crime",
    99: "Documentary",
    18: "Drama",
    10751: "Family",
    14: "Fantasy",
    36: "History",
    27: "Horror",
    10402: "Music",
    9648: "Mystery",
    10749: "Romance",
    878: "Science Fiction",
    10770: "TV Movie",
    53: "Thriller",
    10752: "War",
    37: "Western",
    10759: "Action & Adventure",
    10762: "Kids",
    10763: "News",
    10764: "Reality",
    10765: "Sci-Fi & Fantasy",
    10766: "Soap",
    10767: "Talk",
    10768: "War & Politics"
}

GENRE_COLORS = [
    '#e74c3c',  # Action
    '#3498db',  # Adventure
    '#2ecc71',  # Animation
    '#9b59b6',  # Comedy
    '#f1c40f',  # Crime
    '#e67e22',  # Documentary
    '#1abc9c',  # Drama
    '#e84393',  # Family
    '#6c5ce7',  # Fantasy
    '#d63031',  # History
    '#fdcb6e',  # Horror
    '#00cec9',  # Music
    '#ff7675',  # Mystery
    '#74b9ff',  # Romance
    '#a29bfe',  # Science Fiction
    '#fab1a0',  # Thriller
    '#636e72',  # War
    '#b2bec3',  # Western
]

# === Network Image URLs ===
MarvelImage = branding.MARVEL
DCUImage = branding.DC
DisneyImage = branding.DISNEY
NetflixImage = branding.NETFLIX
HBOImage = branding.HBO
HuluImage = branding.HULU
FXImage = branding.FX
AmazonImage = branding.AMAZON
CWImage = branding.CW
AMCImage = branding.AMC
AppleImage = branding.APPLE
HistoryImage = branding.HISTORY
RottenTomato = branding.ROTTEN_TOMATO
TMDB = branding.TMDB
MALImage = branding.MAL
YOUTUBE = branding.YOUTUBE
ISRAEL = "https://flagcdn.com/w40/il.png"
StarWarsImage = branding.STAR_WARS
AvPImage = branding.AVP
MiddleEarthImage = branding.MIDDLE_EARTH
JurassicImage = branding.JURASSIC
AvatarImage = 'https://1000logos.net/wp-content/uploads/2022/11/Avatar-Logo-2009.png'
UpcomingMoviesImage = branding.UPCOMING

NoImageFound = branding.NO_IMAGE

# === RottenTomato icons ===
# Audience Score / Popcornmeter
STALE = branding.STALE         # 0–59%
HOT = branding.HOT           # 60–89%
VERIFIED_HOT = branding.VERIFIED_HOT                        # 90–100%

# Reviewers Score / Tomatometer
ROTTEN = branding.ROTTEN                   # 0–59%
FRESH = branding.FRESH                            # 60–79%
CERTIFIED_FRESH = branding.CERTIFIED_FRESH                 # 80–100%

# My Upcoming Releases
ONGOING = 'https://cdn.textstudio.com/output/sample/normal/2/4/7/5/ongoing-logo-860-15742.png'
TVSHOWS = 'https://cdn-icons-png.freepik.com/512/5988/5988394.png'
MOVIES = 'https://cdn-icons-png.flaticon.com/512/2798/2798007.png'
RottenTomato = branding.ROTTEN_TOMATO
MALImage = branding.MAL
TMDB = branding.TMDB

TVSHOWSStyleIcon = {'height': '30px', 'verticalAlign': 'middle', 'marginBottom': '6px'}
MOVIESStyleIcon = {'height': '30px', 'verticalAlign': 'middle', 'marginBottom': '6px'}
ONGOINGStyleIcon= {'height': '30px', 'verticalAlign': 'middle', 'marginBottom': '6px'}
TMDBStyleIcon = {'height': '30px', 'verticalAlign': 'middle', 'marginBottom': '6px'}
RottenTomatoStyleIcon = {'height': '30px', 'verticalAlign': 'middle', 'marginBottom': '6px'}
MALImageStyleIcon = {'height': '30px', 'verticalAlign': 'middle', 'marginBottom': '6px'}

networks = [
    'Marvel', 'HBO', 'Amazon', 'Disney', 'AMC', 'Netflix',
    'Hulu', 'Apple', 'CW', 'FX', 'MAL', 'History'
]

num_columns = max(5, (len(networks) + 1) // 2)

#: Anime studios — a second filter row beneath the networks, same UX. Five
#: on purpose, to sit as one tidy row matching the request that prompted it.
anime_studios = ['MAPPA', 'Toei', 'Bones', 'Madhouse', 'Ufotable']
studio_columns = len(anime_studios)

# Style Configs

DCUStyleIcon          = {'height': '20px', 'verticalAlign': 'middle', 'marginBottom': '6px'}
MarvelStyleIcon       = {'height': '20px', 'verticalAlign': 'middle', 'marginBottom': '6px'}
DisneyStyleIcon       = {'height': '20px', 'verticalAlign': 'middle', 'marginBottom': '6px'}
NetflixStyleIcon      = {'height': '20px', 'verticalAlign': 'middle', 'marginBottom': '6px'}
HBOStyleIcon          = {'height': '20px', 'verticalAlign': 'middle', 'marginBottom': '6px'}
HuluStyleIcon         = {'height': '20px', 'verticalAlign': 'middle', 'marginBottom': '6px'}
FXStyleIcon           = {'height': '20px', 'verticalAlign': 'middle', 'marginBottom': '6px'}
AmazonStyleIcon       = {'height': '20px', 'verticalAlign': 'middle', 'marginBottom': '6px'}
CWStyleIcon           = {'height': '20px', 'verticalAlign': 'middle', 'marginBottom': '6px'}
AMCStyleIcon          = {'height': '20px', 'verticalAlign': 'middle', 'marginBottom': '6px'}
AppleStyleIcon        = {'height': '20px', 'verticalAlign': 'middle', 'marginBottom': '6px'}
HistoryStyleIcon      = {'height': '20px', 'width': 'auto', 'marginRight': '4px'}

# Anime studio row — same getattr(config, f"{name}Image"/"{name}StyleIcon")
# convention the network row uses, so the two rows share one rendering path.
MAPPAImage      = branding.MAPPA
ToeiImage       = branding.TOEI
BonesImage      = branding.BONES
MadhouseImage   = branding.MADHOUSE
UfotableImage   = branding.UFOTABLE

MAPPAStyleIcon      = {'height': '20px', 'verticalAlign': 'middle', 'marginBottom': '6px'}
ToeiStyleIcon       = {'height': '20px', 'verticalAlign': 'middle', 'marginBottom': '6px'}
BonesStyleIcon      = {'height': '20px', 'verticalAlign': 'middle', 'marginBottom': '6px'}
MadhouseStyleIcon   = {'height': '20px', 'verticalAlign': 'middle', 'marginBottom': '6px'}
UfotableStyleIcon   = {'height': '20px', 'verticalAlign': 'middle', 'marginBottom': '6px'}
MALStyleIcon          = {'height': '30px', 'marginRight':'5px'}
StarWarsStyleIcon     = {'height': '20px', 'verticalAlign': 'middle', 'marginBottom': '0px'}
AvPStyleIcon          = {'height': '20px', 'verticalAlign': 'middle', 'marginBottom': '0px'}
MiddleEarthStyleIcon  = {'height': '20px', 'verticalAlign': 'middle', 'marginBottom': '0px'}
JurassicStyleIcon     = {'height': '20px', 'verticalAlign': 'middle', 'marginBottom': '0px'}
AvatarStyleIcon       = {'height': '20px', 'verticalAlign': 'middle', 'marginBottom': '0px'}
OtherStyleIcon        = {'height': '20px', 'verticalAlign': 'middle', 'marginBottom': '0px'}



marvel_keywords = [
    'marvel', 'mcu', 'avengers', 'iron man', 'tony stark', 'captain america', 'steve rogers',
    'thor', 'loki', 'black widow', 'natasha romanoff', 'hawkeye', 'clint barton',
    'hulk', 'bruce banner', 'spider-man', 'peter parker', 'black panther', 'wakanda',
    'doctor strange', 'stephen strange', 'ant-man', 'scott lang', 'wasp', 'hope van dyne',
    'guardians of the galaxy', 'groot', 'rocket raccoon', 'star-lord', 'gamora', 'drax',
    'shang-chi', 'eternals', 'deadpool', 'x-men', 'wolverine', 'logan', 'magneto', 'professor x',
    'fantastic four', 'silver surfer', 'blade', 'venom', 'carnage'
]

dc_keywords = [
    'dc', 'dceu', 'batman', 'bruce wayne', 'superman', 'clark kent', 'wonder woman', 'diana prince',
    'aquaman', 'arthur curry', 'flash', 'barry allen', 'justice league', 'cyborg', 'green lantern',
    'shazam', 'black adam', 'joker', 'harley quinn', 'suicide squad', 'peacemaker', 'the batman', 'supergirl'
]

star_wars_keywords = [
    'star wars', 'the mandalorian', 'grogu', 'baby yoda', 'the clone wars', 'the bad batch',
    'andor', 'rogue one', 'solo', 'obi-wan kenobi', 'ahsoka', 'anakin skywalker',
    'darth vader', 'luke skywalker', 'leia organa', 'han solo', 'padmé amidala',
    'the rise of skywalker', 'the last jedi', 'the force awakens', 'revenge of the sith',
    'attack of the clones', 'phantom menace', 'empire strikes back', 'return of the jedi',
    'rebels', 'resistance','mandalorian'
]

jurassic_park_keywords = [
    'jurassic park', 'jurassic world', 'dominion', 'fallen kingdom', 'the lost world',
    'dr. alan grant', 'ellie sattler', 'ian malcolm', 'blue the raptor'
]

lotr_keywords = [
    'lord of the rings', 'middle-earth', 'middle earth', 'the hobbit', 'frodo', 'gollum',
    'gandalf', 'aragorn', 'legolas', 'sauron', 'rings of power', 'elrond', 'galadriel',
    'bilbo baggins', 'samwise gamgee'
]

alien_predator_keywords = [
    'alien', 'aliens', 'prometheus', 'alien: covenant', 'ripley', 'predator',
    'prey', 'avp', 'alien vs predator', 'xenomorph', 'yautja'
]

avatar_keywords = [
    'avatar', 'pandora', 'jake sully', 'neytiri', 'eywa', 'avatar: the way of water'
]

universe_aliases = {
    'marvel': 'Marvel Universe',
    'dc': 'DC Universe',
    'dceu': 'DC Universe',
    'star wars': 'Star Wars Universe',
    'starwars': 'Star Wars Universe',
    'jurassic': 'Jurassic Park Universe',
    'lotr': 'Lord of the Rings / Middle-earth Universe',
    'alien': 'Alien/Predator Universe',
    'predator': 'Alien/Predator Universe',
    'avatar': 'Avatar Universe'
}

# Width of the "what released on this day" popup (was a module constant in main.py)
DAILY_POP_UP_WINDOW_WIDTH = "950px"

