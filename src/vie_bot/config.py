from pydantic_settings import BaseSettings


def csv(value: str) -> list[str]:
    """"a, b ,c" -> ["a", "b", "c"] (variables d'environnement lisibles dans Dokploy)."""
    return [v.strip() for v in value.split(",") if v.strip()]


class Settings(BaseSettings):
    discord_webhook_url: str
    check_interval: int = 60
    search_limit: int = 5000
    data_dir: str = "/app/data"
    log_level: str = "INFO"

    # API Business France (ancien hôte civiweb-api-prd.azurewebsites.net : 403 Ip Forbidden depuis fin 11/2026)
    api_base_url: str = "https://api-mon-vie-via.businessfrance.fr/api"
    # Page publique dont le HTML embarque la clé X-API-KEY (API_KEY:"...")
    api_key_page_url: str = "https://mon-vie-via.businessfrance.fr/offres/recherche"
    # Facultatif : sans valeur (ou si la clé est refusée), le bot la relit sur api_key_page_url
    civiweb_api_key: str | None = None

    # Critères = filtres de recherche du site (listes séparées par des virgules).
    # Spécialités : 24 = Systèmes et logiciels informatiques, 212 = Informatique scientifique
    # et industrielle, 100 = Ressources humaines. Zones : 2 = Amérique du Nord, 4 = Asie et Pacifique.
    it_specializations: str = "24,212"
    it_zones: str = "2,4"
    hr_specializations: str = "100"
    hr_zones: str = ""  # vide = toutes les zones

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8"}

    @property
    def api_search_url(self) -> str:
        return f"{self.api_base_url}/Offers/search"


settings = Settings()
