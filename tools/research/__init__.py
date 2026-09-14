"""
Research tool: evidence packs from Exa, hook drafting and judging via Claude
Code prompt files, Attio hook stamping (context/process/05-personalize.md).

Three stages, one judgment: collect (intake, discover, identify, tier) ->
write (angles, write) -> judge -> stamp. Model work for write/identify/judge
runs inside Claude Code subagents reading prompt files this tool prepares
and parses back in (`prepare` / `ingest`) — this package never holds a model
API key (Luka's constraint, tools/research/CLAUDE.md).

Everything is dry-run by default; `--apply` is the only thing that writes to
Attio. See `tools/research/CLAUDE.md` for the command table and module map.
"""
