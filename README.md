# AI Configs

Shared skills and configuration for coding agents.

## Setup

Run the linking script to symlink components to the appropriate directories:

```bash
./link-all.sh
```

This links skills into `~/.claude/skills/` and `~/.agents/skills/` and copies them into `~/.codex/skills/`.

The script is idempotent and can be run multiple times safely.

## Amp Plugins

| Plugin | Description |
|--------|-------------|
| `monitors` | Runs event-driven shell monitors whose stdout wakes the owning Amp thread |
| `safety-net` | Prompts for confirmation before dangerous shell commands (rm -rf, git reset --hard, etc.) |
| `tmux-context-notifications` | Sends Amp completion notifications with tmux session/window/pane context via Ghostty/macOS alerts |

Plugins are symlinked to `~/.config/amp/plugins/` by `link-all.sh`. Run Amp with `PLUGINS=all amp` to enable.

## Skills

| Skill | Description |
|-------|-------------|
| `coordinating-worker-threads` | Coordinate long-running Amp worker threads |
| `finding-implicit-state-machines` | Find and verify implicit state machines in Rust |
| `prompt-engineering` | Review and refine LLM prompts |
| `ui` | Build and refine Tailwind CSS interfaces |
| `writing-clear-prose` | Write and revise prose for readability |

### From Others
Front-end Design skill from: https://www.justinwetch.com/blog/improvingclaudefrontend

## Prompts

The `prompts/reviewers/` directory contains type-specific review prompt templates used by the [Cerberus plugin](https://github.com/your-org/cerberus) for multi-model code reviews.
