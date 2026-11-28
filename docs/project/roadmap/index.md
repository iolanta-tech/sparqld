---
"@context":
  schema: https://schema.org/
  name: schema:name
  title: schema:headline
  description: schema:description
  datePublished: schema:datePublished
"@id": ../project/roadmap.md
"@type": schema:TechArticle
name: sparqld roadmap
hide: [toc]
title: Roadmap
description: Achievable outcomes that advance sparqld's mission.
datePublished: 2026-11-13
---

# :material-map-marker-path: Roadmap

Arrows point from blockers to the outcomes they enable. Stadium-shaped nodes
mark prerequisite states. Arrows to the mission show contributions to an
enduring direction. Decision options sit beneath their issue heading. Fill color
marks status. Open bugs are red. Tasks are open by default.

{{ roadmap_mermaid('docs/queries/roadmap.rq', 'urn:sparqld:roadmap:mission') }}
