"""The clientside (browser) callbacks in callbacks/panels.py must behave
exactly like the Python callbacks they replaced.

Each JS twin is executed in Node over a matrix of inputs, including the
awkward ones (None selections, empty-dict styles, None states), and compared
with its ``py_*`` reference — the original Python body, kept verbatim.
"Prevented" means: the Python raised (PreventUpdate, or a TypeError that made
Dash drop the update) and the JS threw dash_clientside.PreventUpdate.

Skipped when Node isn't installed.
"""
from __future__ import annotations

import copy
import itertools
import json
import shutil
import subprocess

import dash
import pytest

from tv_calendar import config
from tv_calendar.callbacks import panels

NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js not installed")


def _cases():
    cases = []
    add = lambda name, *args: cases.append((name, list(args)))

    for n, is_open in itertools.product([None, 0, 1, 2], [True, False, None]):
        add("toggle_collapse", n, is_open)
    for n, collapsed in itertools.product([None, 0, 1, 3], [True, False, None]):
        add("toggle_right_header", n, collapsed)
    for theme in ([], ["dark"], None, ["light", "dark"]):
        add("update_theme", theme)

    nets = [n.lower() for n in config.networks]
    studios = [n.lower() for n in config.anime_studios]
    styled = lambda names: [getattr(config, f"{n}StyleIcon").copy() for n in names]
    for sel in ([], nets[:1], nets[1:3], nets, ["mal"], None):
        add("update_network_icon_styles", sel, *[None] * len(nets))
        add("update_network_icon_styles", sel, *styled(config.networks))
        add("update_network_icon_styles", sel, *[{}] * len(nets))
    for sel in ([], studios[:1], studios, None):
        add("update_studio_icon_styles", sel, *[None] * len(studios))
        add("update_studio_icon_styles", sel, *styled(config.anime_studios))
        add("update_studio_icon_styles", sel, *[{}] * len(studios))

    base = {"height": "30px", "cursor": "pointer"}
    for sel in ([], ["marvel"], ["dc", "starwars", "middleearth"], list(panels.BOX_OFFICE_ICONS), None):
        add("update_box_office_icons", sel, *[dict(base, n=i) for i in range(6)])
    add("update_box_office_icons", ["dc"], None, *[dict(base) for _ in range(5)])
    n_genre = len(panels.GENRE_ICONS)
    for sel in ([], ["marvel"], ["anticipated", "dc"], ["avatar", "other"], list(panels.GENRE_ICONS), None):
        add("update_genre_icons", sel, *[dict(base, n=i) for i in range(n_genre)])
    add("update_genre_icons", ["dc"], *[dict(base) for _ in range(n_genre - 1)], None)
    n_home = len(panels.HOME_ICONS)
    for sel in ([], ["upcoming"], ["recent", "physical"], list(panels.HOME_ICONS), None):
        add("update_home_icons", sel, *[dict(base, n=i) for i in range(n_home)])
    add("update_home_icons", ["digital"], *[dict(base) for _ in range(n_home - 1)], None)

    for combo in itertools.product([False, True], repeat=7):
        for theme in ([], ["dark"]):
            add("dynamic_widget_heights", *combo, theme)
    add("dynamic_widget_heights", None, True, True, False, False, False, False, [])
    add("dynamic_widget_heights", True, True, True, True, True, True, True, None)
    return cases


_PY = {
    "toggle_collapse": panels.py_toggle_collapse,
    "toggle_right_header": panels.py_toggle_right_header,
    "update_theme": panels.py_update_theme,
    "update_network_icon_styles": panels.py_update_network_icon_styles,
    "update_studio_icon_styles": panels.py_update_studio_icon_styles,
    "update_box_office_icons": panels.py_update_box_office_icons,
    "update_genre_icons": panels.py_update_genre_icons,
    "update_home_icons": panels.py_update_home_icons,
    "dynamic_widget_heights": panels.py_dynamic_widget_heights,
}


def _run_python(name, args):
    try:
        out = _PY[name](*copy.deepcopy(args))
    except (dash.exceptions.PreventUpdate, TypeError, KeyError, AttributeError):
        return {"prevent": True}
    if isinstance(out, tuple):
        out = list(out)
    return {"ok": json.loads(json.dumps(out))}


_HARNESS = r"""
const PREVENT = {prevent: true};
global.window = {dash_clientside: {PreventUpdate: PREVENT, no_update: {no_update: true}}};
const input = JSON.parse(require('fs').readFileSync(0, 'utf8'));
const fns = {};
for (const [name, src] of Object.entries(input.js)) fns[name] = eval('(' + src + ')');
const out = input.cases.map(([name, args]) => {
  try { return {ok: fns[name].apply(null, JSON.parse(JSON.stringify(args)))}; }
  catch (e) { return e === PREVENT ? {prevent: true} : {error: String(e)}; }
});
process.stdout.write(JSON.stringify(out));
"""


@pytest.fixture(scope="module")
def js_results():
    app = dash.Dash(__name__)
    panels.CLIENTSIDE_JS.clear()
    panels.register(app)
    js = dict(panels.CLIENTSIDE_JS)
    js["toggle_collapse"] = js["toggle_search"]     # all eight share one body
    payload = json.dumps({"js": js, "cases": _cases()})
    proc = subprocess.run([NODE, "-e", _HARNESS], input=payload, capture_output=True,
                          text=True, encoding="utf-8", timeout=60)
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


def test_every_js_twin_matches_its_python_reference(js_results):
    mismatches = []
    for (name, args), got in zip(_cases(), js_results):
        want = _run_python(name, args)
        if got != want:
            mismatches.append((name, args, want, got))
    assert not mismatches, mismatches[:3]


def test_every_original_panel_callback_is_still_registered():
    """Same outputs as before: nothing was dropped in the move."""
    app = dash.Dash(__name__)
    panels.register(app)
    outputs = " ".join(app.callback_map.keys())
    for _, _, collapse_id in panels.COLLAPSE_TOGGLES:
        assert f"{collapse_id}.is_open" in outputs
    for expected in ("right-header-panel.style", "themed-content.style", "left-panel.style",
                     "collapse-tvshows.style", "marvel-icon-genre.style",
                     "middleearth-icon-box-office.style", "network-icon-netflix.style",
                     "collapse-home-releases.style", "physical-icon-home.style"):
        assert expected in outputs, expected
    assert len(app.callback_map) == 23      # + Home Releases toggle/highlights, + 🎮 Steam, + 🔔 Updates, + 🍿 Planner, + 🍥 Filler, + 💾 Downloads, + 🎁 Deals toggles
