# BloodOS

An independent operating system for autonomous agents, written in [Blood](https://github.com/anomalyco/blood).
*Built for agents. Owned by everyone.*

BloodOS is not a Linux distribution. It has its own x86_64 kernel (about 130 KB) that boots on BIOS and
UEFI, runs isolated processes under capabilities and quotas, and gives you a desktop with terminals, plus a
shell on the serial console.

> **Version 0.2.0 is a research milestone.** Its https support is experimental and unaudited, it has no GPU or AI model access yet, and it has
> had no independent security review. See [ROADMAP.md](ROADMAP.md) for what works.

## Try it

Ubuntu 24.04, x86-64 with AVX2:

```sh
sudo apt-get install -y clang llvm lld make git curl python3 xorriso qemu-system-x86 ovmf
make toolchain     # pinned Blood compiler and Limine bootloader
make -j2 image     # build/bloodos.iso
make run           # shell in this terminal; Ctrl-A X quits QEMU
make gui           # the desktop in a window
make web           # the desktop in a browser, http://localhost:8080
make test          # unit tests and QEMU boots, including power cuts
```

At the prompt, try `help`, `status`, `ps`, `hello a b`, `spin &`, and `attack all`, which starts
programs that try to escape and shows the kernel stopping each one. Files are kept in `build/disk.img`,
and `net get http://example.com/` fetches a page. `net serve 8080` runs a web server you can open from
the host at http://localhost:8088 (with `make run`). To run an agent with its own
workspace and limits, see [docs/agents.md](docs/agents.md).

## Layout

| Path | Contents |
|---|---|
| `kernel/` | The kernel. Blood, with assembly in `kernel/arch/x86_64` |
| `sdk/` | `bloodos` package and runtime for user programs |
| `services/init`, `services/netd` | First process, network service |
| `tools/desk`, `tools/sh`, `tools/bloodctl` | Desktop, shell, agent management |
| `tools/net`, `tools/scrape`, `tools/hash` | Network, web pages as text, fingerprints |
| `examples/worker` | An agent that checkpoints and resumes |
| `tools/image-builder/` | Freestanding Blood build and ISO creation |
| `tests/` | Isolation attacks and boot tests; unit tests are in `kernel/tests` |
| `docs/` | [Architecture](docs/architecture.md), [system calls](docs/syscalls.md), [storage](docs/storage.md), [networking](docs/network.md), [compiler findings](docs/compiler-feasibility.md) |

MIT licensed. Third-party components keep their own licences.
