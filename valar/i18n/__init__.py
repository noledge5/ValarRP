"""German versions of the game's pages and outputs, one table per part of the code (decision 307)."""

from valar.i18n import engine_room, insight, outputs, web, webview

DE: dict[str, str] = {**insight.DE, **outputs.DE, **engine_room.DE, **web.DE, **webview.DE}
