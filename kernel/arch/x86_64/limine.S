# Limine boot protocol requests (base revision 3).
# hal_boot_info(i) returns response pointer i, or 0 if the bootloader did not answer.
.macro request name, a, b
    .balign 8
\name:
    .quad 0xc7b1dd30df4c8b88, 0x0a82e883a194f07b, \a, \b
    .quad 0
\name\()_response:
    .quad 0
.endm

.section .limine_requests, "aw"
    .balign 8
    .quad 0xf6b8f4b39de7d1ae, 0xfab91a6940fcb9cf, 0x785c6ed015d3e316, 0x181e920a7852b9d9
base_revision:
    .quad 0xf9562b2d5c95a6c8, 0x6a7b384944536bdc, 3
request req_hhdm,    0x48dcf1cb8ad2b852, 0x63984e959a98244b
request req_memmap,  0x67cf3d9d378a806f, 0xe304acdfc50c3c62
request req_modules, 0x3e7e279702be32af, 0xca1c4f3bd1280cee
    .quad 0, 0
request req_cmdline, 0x4b161536e598651e, 0xb390ad4a2f1f303a
request req_screen,  0x9d5827dcd881dd75, 0xa3148604f6fab11b
    .balign 8
    .quad 0xadc0e0531bb10d03, 0x9572709f31764c62

.text
.global hal_boot_info
hal_boot_info:
    cmp $5, %rdi
    ja 9f
    lea 1f(%rip), %rax
    movslq (%rax,%rdi,4), %rdx
    mov (%rax,%rdx), %rax
    ret
9:  xor %eax, %eax
    ret
.section .rodata
    .balign 4
1:  .long req_hhdm_response - 1b
    .long req_memmap_response - 1b
    .long req_modules_response - 1b
    .long req_cmdline_response - 1b
    .long base_revision + 16 - 1b
    .long req_screen_response - 1b
.section .note.GNU-stack, "", @progbits
