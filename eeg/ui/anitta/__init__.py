"""Anitta inside GIOVA: her process, her page in one web view, and the bridge between that page and the window.

    setup      where her code, models and node are (giova.local.json); no Qt
    pipelines  a pipeline that comes from her page: checked, its recordings found in the project; no Qt
    service    starts and ends her process, and says how it stands
    web        the web view, its profile and `window.giova`; the only module that loads QtWebEngine
    places     the side panel, the main page, and the one box that moves between them

The window imports `places` alone. The rest is loaded when Anitta is opened for the first time, because a web
engine is heavy and because GIOVA has to start without it.
"""
