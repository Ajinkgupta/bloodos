# Agents

An agent is a program started by `bloodctl` from a configuration file, confined to its own
workspace by the kernel. There is no model access or task queue yet.

```
bloodctl agent create dev          # writes /config/agents/dev.toml
bloodctl agent start dev
bloodctl agent inspect dev
bloodctl agent logs dev            # prints /agents/dev/log
bloodctl agent stop dev            # also ends everything the agent started
```

Configuration is a strict subset of TOML. Unknown settings are refused, so a limit that cannot be
enforced is never silently ignored. The file is outside the workspace, so an agent cannot edit it.

| Setting | Default | Enforced by |
|---|---|---|
| `agent.name`, `role`, `program`, `args` | program `/system/bin/worker` | |
| `resources.memory_mb` | 4 | page quota; allocation fails |
| `resources.storage_kb` | 64 | workspace quota; writes fail |
| `resources.max_processes` | 0 | spawn fails |
| `resources.cpu_percent` | 25 | the process waits for the next 100 ms window |
| `resources.cpu_budget_ms` | 0 (unlimited) | the process is killed |
| `permissions.filesystem` | `"workspace-only"` | or `"none"` |
| `permissions.network` | `"none"` | `"all"` or a list like `"example.com:80"`, see [networking](network.md) |
| `permissions.console`, `ipc`, `spawn` | false | system call refused |

`examples/worker` shows checkpointing: it saves its progress after each step and continues from there
when started again. The kernel does not checkpoint for an agent.
With a disk attached, its workspace survives a reboot; the agent has to be started again.
