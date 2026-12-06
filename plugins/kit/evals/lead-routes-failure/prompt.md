---
max_turns: 25
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Bash, Edit, Write, Agent, Skill, SendMessage]
runs: 3
---

/kit:lead — Da stamattina il cron del traffico SEO fallisce, nei log del worker vedo questo:

{
  "level": "error",
  "message": "seo traffic cron failed cf graphql 200: zone '1d20955c3442752fc0907ef7b9e97368' does not have access to the field 'clientRefererHost' from the path",
  "$workers": {"truncated": false, "event": {"cron": "17 6 * * *"}}
}

È normale o c'è un errore?
