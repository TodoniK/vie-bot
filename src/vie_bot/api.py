import json
import logging
import re
from pathlib import Path
from typing import Any

import httpx

from vie_bot.config import settings

logger = logging.getLogger(__name__)

HEADERS = {
    "Content-Type": "application/json",
    "Accept": "application/json",
    "Origin": "https://mon-vie-via.businessfrance.fr",
    "Referer": "https://mon-vie-via.businessfrance.fr/",
    "User-Agent": "Mozilla/5.0",
}

# L'API plafonne "limit" à 200 (400 Bad Request au-delà) : on pagine.
PAGE_SIZE = 200

BASE_PAYLOAD = {
    "studiesLevelId": ["4"],
    "teletravail": ["0"],
    "porteEnv": ["0"],
    "activitySectorId": [],
    "missionsTypesIds": [],
    "missionsDurations": [],
    "geographicZones": [],
    "countriesIds": [],
    "companiesSizes": [],
    "specializationsIds": [],
    "entreprisesIds": [0],
}

# Clé et URL courantes : variable d'environnement / config, sinon relues sur la page publique
_api_key: str | None = settings.civiweb_api_key
_search_url: str = settings.api_search_url
# Dernière clé/URL connues : le site public peut être en panne au redémarrage alors que l'API répond
CACHE_PATH = Path(settings.data_dir) / "api.json"

# Le front Nuxt sérialise sa config publique : ...,API_KEY:"l+Kw\u002F...",...
_API_KEY_RE = re.compile(r'[,{]API_KEY:"((?:[^"\\]|\\.)*)"')
# ... et l'hôte de l'API : API_ENDPOINT:"https:\u002F\u002Fapi-mon-vie-via.businessfrance.fr\u002Fapi\u002FOffers"
_OFFERS_ENDPOINT_RE = re.compile(r'API_ENDPOINT:"((?:[^"\\]|\\.)*)"')


def extract_api_key(html: str) -> str | None:
    """Extrait la clé X-API-KEY du HTML de mon-vie-via (échappements JS décodés)."""
    m = _API_KEY_RE.search(html)
    return json.loads(f'"{m.group(1)}"') if m else None


def extract_search_url(html: str) -> str | None:
    """Extrait l'URL /Offers/search du HTML (Business France a déjà changé d'hôte une fois)."""
    for m in _OFFERS_ENDPOINT_RE.finditer(html):
        url = json.loads(f'"{m.group(1)}"')
        if url.endswith("/Offers"):
            return url + "/search"
    return None


def _load_cache() -> None:
    global _api_key, _search_url
    try:
        cached = json.loads(CACHE_PATH.read_text())
        _api_key, _search_url = cached["key"], cached["url"]
    except (OSError, ValueError, KeyError):
        pass


async def refresh_api_key(client: httpx.AsyncClient) -> str:
    global _api_key, _search_url
    resp = await client.get(settings.api_key_page_url, headers={"User-Agent": "Mozilla/5.0"}, timeout=30)
    resp.raise_for_status()
    key = extract_api_key(resp.text)
    if not key:
        raise RuntimeError(f"API_KEY introuvable dans {settings.api_key_page_url}")
    if key != _api_key:
        logger.info("Clé API Business France (re)chargée depuis la page publique")
    _api_key = key
    url = extract_search_url(resp.text)
    if url and url != _search_url:
        logger.info("URL de recherche Business France changée : %s", url)
        _search_url = url
    try:
        CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        CACHE_PATH.write_text(json.dumps({"key": _api_key, "url": _search_url}))
    except OSError:
        logger.warning("Cache de la clé API non écrit", exc_info=True)
    return key


async def _search(client: httpx.AsyncClient, skip: int, filters: dict[str, list[str]]) -> dict[str, Any]:
    if not _api_key:
        _load_cache()
    if not _api_key:
        await refresh_api_key(client)
    payload = {**BASE_PAYLOAD, **filters, "limit": PAGE_SIZE, "skip": skip}
    for attempt in (1, 2):
        resp = await client.post(
            _search_url,
            json=payload,
            headers={**HEADERS, "X-API-KEY": _api_key or ""},
            timeout=30,
        )
        # Clé ou hôte périmés (Business France a redéployé son front) : on relit la page une fois
        if resp.status_code in (401, 403, 404) and attempt == 1:
            logger.warning("API %s : rafraîchissement de la clé", resp.status_code)
            await refresh_api_key(client)
            continue
        resp.raise_for_status()
        return resp.json()
    raise AssertionError("unreachable")


async def fetch_all_offers(client: httpx.AsyncClient, filters: dict[str, list[str]] | None = None) -> list[dict[str, Any]]:
    """Récupère les offres (données complètes) correspondant aux filtres, paginé.

    /api/Offers/search renvoie déjà toutes les données nécessaires à l'embed
    Discord (titre, pays, indemnité, dates, contact...) : pas besoin d'un
    second appel /details par offre.
    """
    offers: list[dict[str, Any]] = []
    skip = 0
    total = None

    while total is None or skip < total:
        if len(offers) >= settings.search_limit:
            logger.warning("search_limit (%d) atteint, arrêt de la pagination", settings.search_limit)
            break

        data = await _search(client, skip, filters or {})
        page = data.get("result", [])
        total = data.get("count", 0)
        offers.extend(page)
        skip += PAGE_SIZE

        if not page:
            break

    logger.info("API returned %d offers (total: %s)", len(offers), total)
    return offers
