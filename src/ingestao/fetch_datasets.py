"""Downloads the yearly sinistros CSVs (2015-2024) from the Recife CKAN portal into data/raw/.

Only the acidentes-de-transito-com-e-sem-vitimas dataset, and only its CSV resources
(ARCHITECTURE.md, section 2.1). Uses ckan_client + manifest for provenance and re-run skipping.
"""
import argparse
import logging
import re
import time
from pathlib import Path

import requests

from src.ingestao import ckan_client
from src.ingestao import manifest as manifest_mod

RAW_DIR = manifest_mod.ROOT / "data" / "raw"

SLUG = "acidentes-de-transito-com-e-sem-vitimas"

# Download de cada CSV: (conexão, leitura) em segundos, e a espera antes de cada nova tentativa
# (backoff exponencial, base 5 e fator 3). O portal às vezes passa do timeout de leitura num arquivo.
TIMEOUT_S = (10, 120)
ESPERAS_S = (5, 15, 45)

log = logging.getLogger(__name__)


def baixar(url: str, timeout: tuple[float, float] = TIMEOUT_S, esperas: tuple[float, ...] = ESPERAS_S) -> bytes:
    """Conteúdo de url, tentando de novo após cada espera de `esperas` se a requisição falhar.

    Loga cada tentativa; se a última falhar, levanta RuntimeError com a URL.
    """
    tentativas = len(esperas) + 1
    for tentativa in range(1, tentativas + 1):
        log.info("baixando %s (tentativa %d de %d)", url, tentativa, tentativas)
        try:
            response = requests.get(url, timeout=timeout, allow_redirects=True)
            response.raise_for_status()
            return response.content
        except requests.RequestException as erro:
            if tentativa == tentativas:
                raise RuntimeError(f"falha ao baixar {url} depois de {tentativas} tentativas: {erro}") from erro
            espera = esperas[tentativa - 1]
            log.warning("tentativa %d de %d falhou (%s: %s); nova tentativa em %s s",
                        tentativa, tentativas, type(erro).__name__, erro, espera)
            time.sleep(espera)


def _safe_filename(name: str, fmt: str) -> str:
    slug = re.sub(r"[^\w\-]+", "_", name.strip()).strip("_").lower()
    ext = (fmt or "").lower() or "bin"
    return f"{slug}.{ext}"


def fetch_dataset(slug: str, org_dir: str, force: bool = False) -> list[Path]:
    """Download the CSV resources of one CKAN dataset into data/raw/<org_dir>/<slug>/."""
    package = ckan_client.package_show(slug)
    dest_dir = RAW_DIR / org_dir / slug
    dest_dir.mkdir(parents=True, exist_ok=True)

    entries = manifest_mod.load()
    downloaded = []
    for resource in package["resources"]:
        # The dataset also ships a JSON data dictionary; only the yearly CSVs are data.
        if (resource.get("format") or "").upper() != "CSV":
            continue
        if not manifest_mod.needs_download(entries, resource, force=force):
            continue
        local_path = dest_dir / _safe_filename(resource.get("name") or resource["id"], resource.get("format", ""))
        # resource["url"] is the stable dados.recife.pe.gov.br link; it 302s to a
        # signed URL that expires in ~1h -- resolved fresh on every request, never cached.
        local_path.write_bytes(baixar(resource["url"]))
        manifest_mod.record(
            manifest_mod.DEFAULT_PATH,
            dataset_slug=slug,
            resource=resource,
            source_url=resource["url"],
            local_path=local_path,
            package_metadata_snapshot={
                "license_title": package.get("license_title"),
                "notes": package.get("notes"),
            },
        )
        downloaded.append(local_path)
        print(f"  {local_path}")
    return downloaded


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true", help="re-download even if unchanged")
    args = parser.parse_args()
    print(f"{SLUG}:")
    fetch_dataset(SLUG, org_dir="cttu", force=args.force)
