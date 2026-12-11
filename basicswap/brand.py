# -*- coding: utf-8 -*-

# Copyright (c) 2026 PeerLabX
# Distributed under the MIT software license, see the accompanying
# file LICENSE or http://www.opensource.org/licenses/mit-license.php.

"""PeerSwap logo for pages served outside the main web UI (the first-run
setup page and the holding page during Coin Manager jobs), which can't load
files from basicswap/static.  Same artwork as static/images/logos/peerswap-*.svg.
"""

import base64

_MARK = (
    '<g fill="none" stroke="#0073FF" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round">'
    '<path d="M8.5 10.5 C12 4.5 21 4.5 24.5 10.5"/><path d="M21.2 9.6 L24.5 10.5 L25.4 7.2"/>'
    '<path d="M24.5 21.5 C21 27.5 12 27.5 8.5 21.5"/><path d="M11.8 22.4 L8.5 21.5 L7.6 24.8"/></g>'
    '<circle cx="6.5" cy="16" r="3.6" fill="#0073FF"/><circle cx="26.5" cy="16" r="3.6" fill="#0073FF"/>'
)

# "Peer" takes the page's text colour, so it works on light and dark pages.
LOGO_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 124 32" height="32" role="img" aria-label="PeerSwap">'
    + _MARK
    + "<text x=\"36\" y=\"22.2\" font-family=\"Inter, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif\" "
    'font-size="17" font-weight="700" letter-spacing="-0.2" fill="currentColor">'
    'Peer<tspan fill="#0073FF">Swap</tspan></text></svg>'
)

_ICON_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0.5 0 32 32">' + _MARK + "</svg>"
)

# <link rel="icon"> value: the mark as an inline data URI.
FAVICON_DATA_URI = "data:image/svg+xml;base64," + base64.b64encode(
    _ICON_SVG.encode()
).decode()

FAVICON_LINK = f'<link rel="icon" type="image/svg+xml" href="{FAVICON_DATA_URI}">'
