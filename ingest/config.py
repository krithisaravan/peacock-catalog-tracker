from __future__ import annotations

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent


def load_config(path: Path | None = None) -> dict:
    with open(path or ROOT / "config.yml") as f:
        return yaml.safe_load(f)


def resolve_provider_ids(client, cfg: dict) -> dict[str, list[dict]]:
    """Map each provider group to the TMDB provider entries whose names match.

    Looks at both the movie and TV provider lists, since a service can appear
    in one list and not the other.
    """
    region = cfg["region"]
    providers: dict[int, str] = {}
    for media in ("movie", "tv"):
        data = client.get(f"/watch/providers/{media}", watch_region=region)
        for p in data.get("results", []):
            providers[p["provider_id"]] = p["provider_name"]

    excludes = [re.compile(p, re.IGNORECASE) for p in cfg.get("exclude_patterns", [])]
    resolved: dict[str, list[dict]] = {}
    for group, spec in cfg["provider_groups"].items():
        pats = [re.compile(p, re.IGNORECASE) for p in spec["name_patterns"]]
        matches = [
            {"provider_id": pid, "provider_name": name}
            for pid, name in sorted(providers.items())
            if any(p.search(name) for p in pats)
            and not any(x.search(name) for x in excludes)
        ]
        if not matches:
            raise RuntimeError(
                f"No TMDB providers in {region} matched {spec['name_patterns']} "
                f"for group '{group}'. Run `python -m ingest.list_providers`."
            )
        resolved[group] = matches
    return resolved
