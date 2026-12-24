# System call ABI, version 3

`rax` = number, arguments in `rdi rsi rdx r10 r8`, result in `rax`. `rcx` and `r11` are overwritten.
Strings and buffers are a pointer and a length. Negative results are errors:
-1 permission, -2 not found, -3 invalid, -4 quota, -5 try again, -6 bad address, -7 no such process,
-8 no such call, -9 not executable. Blood programs use the `bloodos` package in `sdk/blood`.

| # | Call | Needs |
|---|---|---|
| 0 | abi_version() | |
| 1 | exit(code) | |
| 2 | write(buf, len) | console |
| 3 | read(buf, len), blocks | console |
| 4 | spawn(spec, len) | spawn |
| 5 | wait(pid or 0, nohang) -> pid << 32 \| code | |
| 6 | kill(pid), with descendants | own tree, or admin |
| 7 | yield() | |
| 8 | sleep(ms) | |
| 9 | getpid() | |
| 10 | mem(pages) -> address | page quota |
| 11 | file_read(path, len, offset, buf, len) | fs.read |
| 12 | file_write(path, len, offset, buf, len); offset -1 replaces the file | fs.write |
| 13 | file_remove(path, len) | fs.write |
| 14 | file_list(index, buf[112]) | fs.read |
| 15 | send(pid, buf, len) up to 4064 bytes | ipc at both ends; net to reach the network service |
| 16 | recv(buf, len, from pid or 0, ms); sender pid first | ipc, net or net.raw |
| 17 | revoke(pid, mask), with descendants | own tree, or admin |
| 18 | proc_info(index, buf[320]) | own tree, or admin |
| 19 | info(buf[64]) | |
| 20 | power(0 off, 1 reboot) | power |
| 21 | clock() -> ms since boot | |
| 22 | args(buf, len) | |
| 23 | event(ms) -> 1 message waiting, 2 frame waiting, 0 time over | |
| 24 | frame_send(buf, len) | net.raw |
| 25 | frame_recv(buf, len) | net.raw |
| 26 | mac() | |
| 27 | random(buf, len) up to 4096 bytes; 1 if the CPU has no generator | |
| 28 | time() -> seconds since 1970, UTC | |
| 29 | rename(from, len, to, len), replaces the target | fs.write |
| 30 | sync() -> 1 when there is no disk | |
| 31 | service_set(number, pid) | admin |
| 32 | service_get(number) -> pid | |
| 33 | policy(pid, buf[112]): capabilities and network list | services |
| 34 | screen(buf, len): maps the screen; address, width, height, pitch. Below 32 bytes it only asks | screen |
| 35 | input(buf, len): pairs of a raw PS/2 byte and 1 for the mouse | holder of the screen |
| 36 | tty_open() -> number | screen |
| 37 | tty_read(number, buf, len): what programs printed | its owner |
| 38 | tty_write(number, buf, len): keys for them | its owner |
| 39 | tty_close(number) | its owner |

event also reports 4 for input and 8 for terminal output. Arguments of a program are at most 1024 bytes.

A time limit of all ones means none.

Exit codes: 128 + vector after a CPU fault, 137 killed, 152 CPU budget spent, 101 failed Blood check.
