## graphify

This project has a knowledge graph at graphify-out/ with god nodes, community structure, and cross-file relationships.

On Windows, run commands from the repository root using `.\graphify.cmd` in place of `graphify`. This wrapper uses the project-local Python environment; no global CLI installation is needed. Setup and supported coverage are documented in `docs/GRAPHIFY.md`. If the graph does not exist, create it with `.\graphify.cmd extract . --code-only --no-cluster --max-workers 1`, then `.\graphify.cmd cluster-only . --no-label`. Use local code-only extraction by default; semantic extraction of documents requires a separately configured model.

When the user types `/graphify`, use the installed graphify skill or instructions before doing anything else.

Rules:
- When graphify-out/graph.json exists, run `graphify query "<question>"` before your first grep, search or source-file read for a codebase question, and put this rule in every subagent prompt that explores code. Read raw files only for lines the graph or an earlier read already located. Use `graphify path "<A>" "<B>"` for relationships and `graphify explain "<concept>"` for focused concepts. These return a scoped subgraph, usually much smaller than GRAPH_REPORT.md or raw grep output.
- Dirty graphify-out/ files are expected after hooks or incremental updates; dirty graph files are not a reason to skip graphify. Only skip graphify if the task is about stale or incorrect graph output, or the user explicitly says not to use it.
- If graphify-out/wiki/index.md exists, use it for broad navigation instead of raw source browsing.
- Read graphify-out/GRAPH_REPORT.md only for broad architecture review or when query/path/explain do not surface enough context.
- After modifying code, run `graphify update .` to keep the graph current (AST-only, no API cost).
- A committed graphify-out/graph.json is rewritten whole on every build, so a large diff to it in a pull request is expected. Do not flag it as churn or suggest skipping the graph rebuild or its hooks.

For VisiAir technical architecture, vision pipeline, and API specifications, read [.agents/skills/visiair-spec/SKILL.md](.agents/skills/visiair-spec/SKILL.md). For VisiAir website UI changes, use [.agents/skills/visiair-website/SKILL.md](.agents/skills/visiair-website/SKILL.md).
