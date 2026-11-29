"""Print TMDB's watch providers for the configured region, plus what each
provider group in config.yml currently resolves to.

    python -m ingest.list_providers
    python -m ingest.list_providers --grep peacock
"""
from __future__ import annotations

import argparse

from .config import load_config, resolve_provider_ids
from .tmdb_client import TMDBClient


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--grep", help="case-insensitive filter on provider name")
    args = ap.parse_args()

    cfg = load_config()
    client = TMDBClient()
    seen: dict[int, str] = {}
    for media in ("movie", "tv"):
        data = client.get(f"/watch/providers/{media}", watch_region=cfg["region"])
        for p in data["results"]:
            seen[p["provider_id"]] = p["provider_name"]

    for pid, name in sorted(seen.items(), key=lambda kv: kv[1].lower()):
        if args.grep and args.grep.lower() not in name.lower():
            continue
        print(f"{pid:>6}  {name}")

    print("\nResolved groups:")
    for group, matches in resolve_provider_ids(client, cfg).items():
        print(f"  {group}: " + ", ".join(f"{m['provider_name']} ({m['provider_id']})" for m in matches))


if __name__ == "__main__":
    main()
