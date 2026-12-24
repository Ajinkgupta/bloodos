# BloodOS Core: engineering directive

BloodOS is an independent, open-source, AI-native operating system written primarily in Blood.

## Rules

- BloodOS has its own kernel. Never substitute Linux, BSD or another kernel.
- Use Blood wherever it is feasible. Assembly or C only for what Blood cannot express, and say why.
- Document every non-Blood dependency (docs/compiler-feasibility.md).
- Priorities: correctness, security, performance, reproducibility.
- Keep the kernel small. Agent orchestration and model access belong in userspace.
- Do not invent APIs, compiler features, benchmark numbers or test output.
- A feature is implemented when it builds and its tests pass, not before.
- Never weaken a protection to make a test pass.
- Original code is MIT.

## Working here

- `make test` = `blood check`, unit and property tests, and four QEMU boots. All must pass.
- The kernel has no heap: `Vec`, growing `str` and string interpolation do not link there.
  `tools/image-builder/bloodc.py` rejects any new external symbol.
- Arithmetic is checked, and an overflow in the kernel is a panic. Range-check user values first.
- The kernel reaches user memory only through `copy_in`, `copy_out` and `user_pa`.
- A blocked system call is re-run from its frame, so it must change nothing before it blocks.
- For each subsystem: specify, define invariants, build the smallest version, test, document.
