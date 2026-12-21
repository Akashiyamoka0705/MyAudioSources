"""Independent Openverse index leads, hydrated only through native Commons metadata.

Used by the private maintenance job, not by the production stream registry.
Search-result metadata and URLs are never sufficient to authorize playback.
"""
from __future__ import annotations

from .openverse import valid_commons_title


async def cc0_commons_leads(catalog, commons, request):
    if commons.source_id != "wikimedia-commons" or request.isrc or request.album:
        return []
    titles = await catalog.commons_titles(request.query)
    if not isinstance(titles,list):
        raise ValueError("invalid_index_leads")
    titles = list(dict.fromkeys(title for title in titles[:2] if valid_commons_title(title)))
    if not titles:
        return []
    # Only exact native page titles can be hydrated; index media/landing URLs
    # are never requested. Reject unexpected pages even if they match a query.
    pages = await commons._pages({"titles":"|".join(titles)})
    selected = [page for page in pages if isinstance(page,dict) and page.get("title") in titles]
    return commons._eligible(selected,request)
