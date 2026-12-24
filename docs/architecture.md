# Kernel architecture

## One loop, no globals

`kernel.main` owns a `Kernel` value and loops: pick a process, `Hal.enter` it, handle the event that
comes back (timer, system call, fault). `hal_enter` looks like a function call that returns when the
process traps. The kernel runs with interrupts off on one stack, so there are no locks and no
half-updated state, and Blood's ownership checks cover all kernel data.

An exception inside the kernel switches to a separate stack and re-enters `main`, which sees a panic
record and prints a report. A failed Blood check (overflow, bounds) takes the same path.

## Memory

- Physical pages: a bitmap, self-tested at every boot. Pages are cleared before use.
- One address space per process. The upper half is the kernel and is never user-accessible.
- W^X everywhere: no mapping is both writable and executable. SMEP, SMAP and UMIP are used if present.
- The kernel has no heap. Tables are fixed: 32 processes, 64 files of up to 128 KiB.

## Isolation

- Capabilities are a mask only the kernel can write. A child cannot hold a bit its parent lacks.
  Revoking a bit removes it from the whole subtree.
- File access is confined to the process workspace unless it holds `fs.host`.
- Memory, process count and CPU share are lent by the parent and come back when it reaps the child.
  A CPU budget (total milliseconds) is spent and does not come back.
- Killing a process kills its descendants.

## Known limits of 0.0.2

One CPU. No networking, no disk (files are lost at power-off), no GPU, no model access. No priorities.
No protection from speculative-execution attacks. Legacy PIC and PIT only. Not independently
reviewed: do not run untrusted code on it in production.
