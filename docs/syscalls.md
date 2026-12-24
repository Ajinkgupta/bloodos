# System call ABI, version 1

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
| 15 | send(pid, buf, len) up to 496 bytes | ipc at both ends |
| 16 | recv(buf, len), blocks; sender pid first | ipc |
| 17 | revoke(pid, mask), with descendants | own tree, or admin |
| 18 | proc_info(index, buf[320]) | own tree, or admin |
| 19 | info(buf[64]) | |
| 20 | power(0 off, 1 reboot) | power |
| 21 | clock() -> ms since boot | |
| 22 | args(buf, len) | |

Exit codes: 128 + vector after a CPU fault, 137 killed, 152 CPU budget spent, 101 failed Blood check.
