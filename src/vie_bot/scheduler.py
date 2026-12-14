import logging

import httpx

from vie_bot.api import fetch_all_offers
from vie_bot.config import csv, settings
from vie_bot.discord import send_error_alert, send_offers
from vie_bot.storage import count_seen, get_seen_ids, mark_as_seen, touch_heartbeat

logger = logging.getLogger(__name__)


async def fetch_matching(client: httpx.AsyncClient) -> list[tuple[dict, str]]:
    """Offres IT puis RH, filtrées côté serveur comme sur le site (une offre IT reste IT)."""
    criteria = [
        ("it", settings.it_specializations, settings.it_zones),
        ("hr", settings.hr_specializations, settings.hr_zones),
    ]
    found: dict[int, tuple[dict, str]] = {}
    for category, specs, zones in criteria:
        filters = {"specializationsIds": csv(specs), "geographicZones": csv(zones)}
        offers = await fetch_all_offers(client, filters)
        # Un filtre qui ne renvoie rien = identifiants de spécialité ou de zone renommés, pas un calme plat
        if not offers:
            raise RuntimeError(f"Critère {category} : 0 offre (identifiants {specs} / zones {zones or 'toutes'} périmés ?)")
        for o in offers:
            found.setdefault(o["id"], (o, category))
    return list(found.values())


async def check_new_offers() -> None:
    """Vérifie les nouvelles offres et envoie les notifications (IT/RH uniquement)."""
    async with httpx.AsyncClient() as client:
        matching = await fetch_matching(client)

        # Base vide (premier démarrage, volume neuf) : on mémorise l'existant sans rien poster
        if count_seen() == 0:
            mark_as_seen([o["id"] for o, _ in matching])
            logger.info("Initial sync: %d offers memorized, nothing posted", len(matching))
            await send_error_alert(
                "🟢 Bot VIE démarré",
                f"Base initialisée avec {len(matching)} offres IT/RH existantes, non postées. "
                "Seules les nouvelles offres seront notifiées.",
                color=0x3498DB,
            )
            touch_heartbeat()
            return

        seen_ids = get_seen_ids()
        to_notify = [(o, c) for o, c in matching if o["id"] not in seen_ids]
        if not to_notify:
            logger.info("No new offers")
            touch_heartbeat()
            return

        to_notify.sort(key=lambda oc: oc[0].get("creationDate", ""))
        logger.info("%d new IT/HR offer(s)", len(to_notify))

        # Envoyer (par lots) puis mémoriser les envoyées (pas les échecs d'envoi)
        sent_ids = await send_offers(client, to_notify)
        mark_as_seen(sent_ids)
        logger.info("Done: %d/%d notification(s) sent", len(sent_ids), len(to_notify))
        touch_heartbeat()
