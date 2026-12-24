# Roadmap

| Phase | State |
|---|---|
| 0 Compiler research | Done: [docs/compiler-feasibility.md](docs/compiler-feasibility.md) |
| 1 Genesis kernel | Done: boots on BIOS and UEFI, serial console, exceptions, panic reports |
| 2 Kernel foundation | Done on one CPU: paging, page allocator, timer, preemption, isolated processes. Missing: multicore, priorities, kernel heap (deliberately none) |
| 3 Userspace | Done: system calls, ELF loading, IPC, files kept on disk, init, shell, desktop |
| 4 Network and security | Done for plain TCP: VirtIO disk and network, TCP/IP, allowlists, quotas. TLS 1.3 client, experimental. Missing: IPv6, UDP for programs |
| 5 Agent services | Started: agent configuration, lifecycle and limits in `bloodctl`. Missing: agent service, tasks, model gateway, kernel-assisted checkpoints |
| 6 Developer ecosystem | Not started |
| 7 Distributed computing | Not started |
| 8 High-performance computing | Not started |
