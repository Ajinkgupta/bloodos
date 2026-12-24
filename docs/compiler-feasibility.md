# Can Blood target bare metal?

Yes, with Blood 0.0.22 and no compiler changes, within the limits below.

"Blood" here is [anomalyco/blood](https://github.com/anomalyco/blood), which is pre-alpha. The
version is pinned in the `Makefile`; expect upgrades to break the build.

## What we found

| Question | Answer |
|---|---|
| Bare-metal target | None. `linux-x64` is the closest; the only freestanding target is `wasm32`. |
| Custom entry, own linker script | Not through `blood build`, but `--emit ir` writes the whole program as LLVM IR. |
| Runtime dependency | Heap-free code needs only its own `extern service` symbols, trap handlers and `memcpy`. |
| Heap (`Vec`, growing `str`) | Pulls in Blood's hosted allocator (`mmap`, `dlsym`, environment). Not usable in the kernel. |
| Raw memory | `std.ffi.Ptr` and `MutPtr` under `std.Unsafe`. |
| Port I/O, control registers, interrupt entry | Not expressible. Assembly, called through `extern service`. |
| Red zone, SSE in kernel code | Not configurable, so we rewrite the IR function attributes. |
| Thread-local storage | Used by the runtime. Rewritten to plain globals (one CPU). |

## The pipeline (`tools/image-builder/bloodc.py`)

1. `blood build X.main --emit ir`
2. Drop Blood's hosted runtime (kernel) or its trap handlers and constructors (user programs).
3. Set `noredzone` and disable SSE for the kernel; replace thread-local variables.
4. `llvm-link`, then `opt` with everything internal except the entry, then `llc` and `ld.lld`.
5. For the kernel, fail if any undefined symbol is not on a short allow-list. This is what enforces
   "no libc and no host system calls".

## Non-Blood code

| Part | Language | Why |
|---|---|---|
| `kernel/arch/x86_64/*.S` | assembly | CPU setup, trap entry and exit, port I/O, `memcpy` |
| `sdk/runtime/start.S` | assembly | `syscall` instruction, copying pixels to the screen |
| `tools/desk/font.blood` | data (BSD-2-Clause) | Spleen 8x16 font by Frederic Cambus |
| `third_party/tls` | Blood | TLS 1.3 client from the Blood 0.0.22 source, fetched by `make toolchain`. Unaudited |
| `third_party/ca.pem` | data | Mozilla root certificates from the curl project, pinned by SHA-256 |
| `sdk/runtime/rt.c` | C | `malloc` and the few symbols beneath Blood's own allocator, user programs only |
| `kernel/tests/host_hal.c` | C | Host stand-ins for unit tests, never in an image |
| `tools/`, `tests/boot/` | Python, sh | Build and test tooling |
| Limine 9 | third party (BSD-2-Clause) | Bootloader, fetched at a pinned commit |

## Risks

- The IR format and symbol names are compiler internals and may change in any release.
- Blood's ownership checker has known gaps, so it is not a security boundary here. Page tables are.
