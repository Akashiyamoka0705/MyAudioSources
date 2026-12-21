"""Live anonymous index-only qualification; print counts, never arbitrary URLs."""
import asyncio
import json
from audio_engine.openverse import OpenverseCatalog, commons_title
from audio_engine.wikimedia import WikimediaSourceAdapter, _record

async def main():
    catalog = OpenverseCatalog()
    rows = await catalog._search("Goldberg Variations")
    titles = list(dict.fromkeys(t for r in rows if (t := commons_title(r))))[:2]
    qualified = 0
    if titles:
        pages = await WikimediaSourceAdapter()._pages({"titles":"|".join(titles)})
        qualified = sum(_record(page) is not None for page in pages)
    print(json.dumps({"query":"Goldberg Variations","music_leads":len(rows),
                      "commons_file_leads":len(titles),"primary_cc0_flac":qualified}),flush=True)
    await asyncio.sleep(15)
    leads = await catalog.leads("piano")
    assert all(row["playable"] is False and row["requiresPrimaryVerification"] and "url" not in row for row in leads)
    print(json.dumps({"query":"piano","metadata_only_leads":len(leads),
                      "sources":sorted({r["source"] for r in leads})}),flush=True)
    return 0 if leads else 1

if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
