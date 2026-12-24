# Roadmap

| Phase | State |
|---|---|
| 0 Compiler research | Done: [docs/compiler-feasibility.md](docs/compiler-feasibility.md) |
| 1 Genesis kernel | Done: boots on BIOS and UEFI, serial console, exceptions, panic reports |
| 2 Kernel foundation | Done on one CPU: paging, page allocator, timer, preemption, isolated processes. Missing: multicore, priorities, kernel heap (deliberately none) |
| 3 Userspace | Done: system calls, ELF loading, IPC, RAM filesystem, init, shell. Missing: persistent storage |
| 4 Network and security | Partly: capabilities, quotas, workspaces. Missing: VirtIO, TCP/IP, network policy |
| 5 Agent services | Started: agent configuration, lifecycle and limits in `bloodctl`. Missing: agent service, tasks, model gateway, kernel-assisted checkpoints |
| 6 Developer ecosystem | Not started |
| 7 Distributed computing | Not started |
| 8 High-performance computing | Not started |
