"""What was dragged from the rest of SciQLop, as names for the chat."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Dict, List

from PySide6.QtCore import QMimeData

from SciQLop.core.mime import decode_mime
from SciQLop.core.mime.types import (CATALOG_LIST_MIME_TYPE, EVENT_LIST_MIME_TYPE, PRODUCT_LIST_MIME_TYPE,
                                     TIME_RANGE_MIME_TYPE)

from .suggestions import Suggestion, catalogue_suggestion, event_suggestion, product_suggestion, time_range_suggestion


def _products(paths: List[List[str]]) -> List[Suggestion]:
    return [product_suggestion(path) for path in paths]


def _events(payload) -> List[Suggestion]:
    from SciQLop.components.catalogs.backend.registry import CatalogRegistry
    provider = CatalogRegistry.instance().provider_by_name(payload.provider)
    catalog = next((c for c in provider.catalogs() if c.uuid == payload.catalog_uuid), None) if provider else None
    return events_of(catalog, payload.event_uuids) if catalog is not None else []


def events_of(catalog, uuids: List[str]) -> List[Suggestion]:
    wanted = set(uuids)
    found = sorted((e for e in catalog.provider.events(catalog) if e.uuid in wanted), key=lambda e: e.start)
    return [event_suggestion(e.start, e.stop, catalog.name, e.uuid) for e in found]


def catalogues(catalogs: list) -> List[Suggestion]:
    from SciQLop.user_api.catalogs._service import path_of
    return [catalogue_suggestion(path_of(catalog)) for catalog in catalogs]


def _time_range(time_range) -> List[Suggestion]:
    start, stop = (datetime.fromtimestamp(t, timezone.utc) for t in (time_range.start(), time_range.stop()))
    return [time_range_suggestion(start, stop)]


# The first one a drag holds counts: events also come with the time range they cover.
_READERS: Dict[str, object] = {EVENT_LIST_MIME_TYPE: _events, CATALOG_LIST_MIME_TYPE: catalogues,
                               PRODUCT_LIST_MIME_TYPE: _products, TIME_RANGE_MIME_TYPE: _time_range}


def is_from_sciqlop(mime: QMimeData) -> bool:
    return any(map(mime.hasFormat, _READERS))


def dropped(mime: QMimeData) -> List[Suggestion]:
    kind = next(filter(mime.hasFormat, _READERS))
    held = decode_mime(mime, [kind])
    return _READERS[kind](held) if held else []
