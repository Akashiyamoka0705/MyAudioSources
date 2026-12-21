"""Live anonymous index-only qualification; print counts, never arbitrary URLs."""
import asyncio
import json
from audio_engine.openverse import OpenverseCatalog
from audio_engine.commons_index_leads import cc0_commons_leads
from audio_engine.core import SearchRequest
from audio_engine.wikimedia import WikimediaSourceAdapter

async def main():
    catalog = OpenverseCatalog()
    class CountedIndex:
        titles_count=0
        async def commons_titles(self,query):
            titles=await catalog.commons_titles(query)
            self.titles_count=len(titles)
            return titles
    index=CountedIndex()
    rows=await cc0_commons_leads(index,WikimediaSourceAdapter(),
                               SearchRequest("Goldberg Variations",browse=True,strict_identity=True))
    print(json.dumps({"query":"Goldberg Variations","commons_file_leads":index.titles_count,
                      "primary_cc0_flac":len(rows),"targeted_cc0_flac_query":True}),flush=True)
    await asyncio.sleep(15)
    leads = await catalog.leads("piano")
    assert all(row["playable"] is False and row["requiresPrimaryVerification"] and "url" not in row for row in leads)
    print(json.dumps({"query":"piano","metadata_only_leads":len(leads),
                      "sources":sorted({r["source"] for r in leads})}),flush=True)
    return 0 if leads else 1

if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
