# User program entry and system call stubs. Arguments follow the C ABI; the kernel takes the
# fourth in r10 because `syscall` overwrites rcx. Slices arrive as (pointer, length) pairs.
.section .text.start, "ax"
.global _start
_start:
    xor %ebp, %ebp
    call blood_entry
    xor %edi, %edi
    mov $1, %eax
    syscall
    ud2
.macro sys name, nr
.section .text.\name, "ax"
.global \name
\name:
    mov %rcx, %r10
    mov $\nr, %eax
    syscall
    ret
.endm
sys sys_abi, 0
sys sys_exit, 1
sys sys_write, 2
sys sys_read, 3
sys sys_spawn, 4
sys sys_wait, 5
sys sys_kill, 6
sys sys_yield, 7
sys sys_sleep, 8
sys sys_getpid, 9
sys sys_mem, 10
sys sys_file_read, 11
sys sys_file_write, 12
sys sys_file_remove, 13
sys sys_file_list, 14
sys sys_send, 15
sys sys_recv, 16
sys sys_revoke, 17
sys sys_proc_info, 18
sys sys_info, 19
sys sys_power, 20
sys sys_clock, 21
sys sys_args, 22
sys sys_event, 23
sys sys_frame_send, 24
sys sys_frame_recv, 25
sys sys_mac, 26
sys sys_random, 27
sys sys_time, 28
sys sys_rename, 29
sys sys_sync, 30
sys sys_service_set, 31
sys sys_service_get, 32
sys sys_policy, 33
sys sys_screen, 34
sys sys_input, 35
sys sys_tty_open, 36
sys sys_tty_read, 37
sys sys_tty_write, 38
sys sys_tty_close, 39

# blit(to, pixels, count): the screen is device memory, which Blood's safe code cannot write
.global sys_blit
sys_blit:
    mov %rdx, %rcx
    rep movsl
    ret
.section .text.sys_rdtsc, "ax"
.global sys_rdtsc
sys_rdtsc: rdtsc; shl $32, %rdx; or %rdx, %rax; ret
# Test hooks: touch an address, execute an address, use a privileged instruction.
.section .text.sys_test, "ax"
.global sys_peek, sys_poke, sys_jump, sys_cli
sys_peek: mov (%rdi), %rax; ret
sys_poke: mov %rsi, (%rdi); ret
sys_jump: jmp *%rdi
sys_cli: cli; ret
.section .note.GNU-stack, "", @progbits
