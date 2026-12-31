# AI Radar
English public-source monitoring: release news, AI agents/tools, open/local models, research, safety/governance and industry applications. Malaysia AI appears only when automatically collected relevant dated references exist.

The collector uses permitted publisher RSS/Atom or HTML, checks robots.txt, refuses API-only endpoints, and skips unverifiable publication dates. It retains at most 250 publication references and 240 preprints in a rolling 30-day window. Duplicate links and arXiv cross-listings/versions are deduplicated. Research preprints are kept out of the overview news list. Access labels reflect source wording, not a license assessment or a guarantee of availability. No manual items, rankings or fabricated metrics.

`ai_collector.py` runs on the existing scheduled refresh independently; failures do not stop the other collectors. A published snapshot is the fallback. Production live reads use `public.ai_radar_snapshot` with the existing restricted collector and dashboard roles, and no changes to other database tables. Apply `db/ai_radar.sql` only after isolated branch testing and owner approval.
