"""In-memory stand-in for TMDB's discover endpoint, for tests."""
import datetime as dt
import math


class FakeTMDB:
    def __init__(self, catalogs: dict[int, list[dict]], page_size: int = 20):
        # catalogs: provider_id -> list of {"id", "title", "release_date"}
        self.catalogs = catalogs
        self.page_size = page_size
        self.calls = 0

    def get(self, path, **params):
        self.calls += 1
        media = path.rsplit("/", 1)[-1]
        field = "primary_release_date" if media == "movie" else "first_air_date"
        date_key = "release_date" if media == "movie" else "first_air_date"
        ids = [int(x) for x in params["with_watch_providers"].split("|")]
        seen, items = set(), []
        for pid in ids:
            for t in self.catalogs.get(pid, []):
                if t["id"] not in seen:
                    seen.add(t["id"])
                    items.append(t)
        gte, lte = params.get(f"{field}.gte"), params.get(f"{field}.lte")
        if gte or lte:
            items = [t for t in items if t.get(date_key)
                     and (not gte or t[date_key] >= gte) and (not lte or t[date_key] <= lte)]
        items.sort(key=lambda t: (t.get("original_title") or t.get("original_name") or "", t["id"]))
        page = params.get("page", 1)
        start = (page - 1) * self.page_size
        return {
            "page": page,
            "total_results": len(items),
            "total_pages": max(1, math.ceil(len(items) / self.page_size)),
            "results": items[start:start + self.page_size],
        }


def make_titles(n, media="movie", start_id=1, undated_every=0):
    base = dt.date(1990, 1, 1)
    out = []
    for i in range(n):
        tid = start_id + i
        d = (base + dt.timedelta(days=(i * 37) % 12000)).isoformat()
        if undated_every and i % undated_every == 0:
            d = None
        if media == "movie":
            out.append({"id": tid, "title": f"Movie {tid}", "original_title": f"Movie {tid}",
                        "release_date": d, "genre_ids": [18], "original_language": "en",
                        "popularity": 1.0, "vote_count": 10, "vote_average": 7.0})
        else:
            out.append({"id": tid, "name": f"Show {tid}", "original_name": f"Show {tid}",
                        "first_air_date": d, "genre_ids": [18], "original_language": "en",
                        "popularity": 1.0, "vote_count": 10, "vote_average": 7.0})
    return out
