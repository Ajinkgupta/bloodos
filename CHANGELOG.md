# Changelog

## 0.2.0

- A desktop: windows, terminals, file and system views, keyboard and mouse. `make gui`, or `make web` in a browser.
- System call ABI 3: screen, input and terminals. Program arguments may be 1024 bytes long.

- `https`, experimental: `net get` and the new `scrape` command, with certificate checks that cannot be turned off.
- `hash`: SHA-256 and BLAKE3 of files.
- Fixed: the program runtime could hand out memory twice when a program used large buffers.

## 0.1.0

- Files are kept on a VirtIO disk, with saves that survive a power cut.
- Networking: VirtIO driver, DHCP, DNS, ping and TCP in a userspace service, closed by default with a
  per-process allowlist that children can only narrow.
- `net` (status, ping, get, serve), `cp`, `mv`, `sync`, `date`; agents get `permissions.network`.
- System call ABI 2: timed and filtered receive, events, random, time, rename. Programs need rebuilding.

## 0.0.2

- `bloodctl`: create, start, stop, inspect and list agents, with strict configuration files.
- Example agent that checkpoints and resumes.
- `make benchmark`: system call, message and process creation costs.

## 0.0.1

- First bootable version: kernel, isolated processes, capabilities, quotas, IPC, RAM filesystem, shell.
