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
- The kernel has no heap. Tables are fixed: 32 processes, 128 files of up to 128 KiB, 96 of them writable.

## Isolation

- Capabilities are a mask only the kernel can write. A child cannot hold a bit its parent lacks.
  Revoking a bit removes it from the whole subtree.
- File access is confined to the process workspace unless it holds `fs.host`.
- Memory, process count and CPU share are lent by the parent and come back when it reaps the child.
  A CPU budget (total milliseconds) is spent and does not come back.
- Killing a process kills its descendants.

## Devices

VirtIO disk and network cards, found through PCI ports, legacy interface. Disk requests are synchronous.
Numbers a device returns are range-checked, but there is no IOMMU: the devices are trusted.
See [storage](storage.md) and [networking](network.md).

## Screen

The kernel does not draw. It maps the bootloader's framebuffer into the one process that asks with the
`screen` capability, and passes it raw keyboard and mouse bytes; nobody else sees keystrokes. That process
is `tools/desk`. It opens terminals, which are byte queues in the kernel, and starts shells in them. A
program's output goes to the terminal it was started in. Terminal numbers are never reused, so a program
left from a closed window cannot reach a new one. Device pages are never charged, freed or reachable
through system calls. If the desktop dies, init starts it again; its windows are lost.

Only the desktop itself has windows so far: other programs run inside a terminal.

## Known limits of 0.2.0

One CPU. No GPU, no model access. No priorities.
No protection from speculative-execution attacks. Legacy PIC and PIT only. Not independently
reviewed: do not run untrusted code on it in production.
