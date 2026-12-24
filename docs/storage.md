# Storage

Files are served from memory and saved to a VirtIO disk within a second of changing, on `sync`, and at
shutdown. Without a disk they last until power-off. `/tmp` is never saved.

- A blank disk of at least 25 MiB is formatted at boot. A disk holding anything else is never written.
- Up to 96 files of 128 KiB.
- Each file has two places on disk. A save goes to the older one: data, flush, header, flush, with
  checksums over both. A power cut leaves the previous version or the new one, never a mixture.
- `rename` replaces the target in one step, and the SDK's `write_file` uses it.
- Saves of different files are independent: after a power cut one may be newer than another.

`boot_test.py crash` stops the machine at random moments while it saves and checks these claims. It
kills QEMU, so it does not cover a disk that ignores flush commands.

The second place holds the previous state, not a mirror. If the disk damages a saved file later, the
checksum catches it, and the file comes back older or is missing, with a warning at boot. Checksums
detect damage, not tampering, and nothing is encrypted.
