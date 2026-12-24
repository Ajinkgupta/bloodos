# BloodOS x86_64 CPU layer: everything Blood cannot express.
#
# Contract with the Blood kernel:
#   * The kernel runs with interrupts off, on one stack, on one CPU.
#   * hal_enter(frame, cr3) runs a process until it traps and RETURNS the vector.
#     User state lives in `frame`; TSS.rsp0 points into it, so the CPU itself
#     writes the interrupt frame there and nothing is copied.
#   * Any exception taken while in ring 0 is a kernel bug: it records what
#     happened, switches to a fresh stack and re-enters blood_entry with
#     hal_panic_info(0) != 0, so the crash report is written in Blood too.
#
# Frame layout (u64 index):
#   0..14 r15 r14 r13 r12 r11 r10 r9 r8 rbp rdi rsi rdx rcx rbx rax
#   15 vector  16 error  17 rip  18 cs  19 rflags  20 rsp  21 ss
#   byte 512: 512-byte FXSAVE area
.set FRAME_TOP, 176
.set FX, 512
.set KCODE, 0x08
.set KDATA, 0x10
.set UDATA, 0x1b
.set UCODE, 0x23
.set VEC_SYSCALL, 256

.macro push_regs
    push %rax; push %rbx; push %rcx; push %rdx; push %rsi; push %rdi; push %rbp
    push %r8; push %r9; push %r10; push %r11; push %r12; push %r13; push %r14; push %r15
.endm
.macro pop_regs
    pop %r15; pop %r14; pop %r13; pop %r12; pop %r11; pop %r10; pop %r9; pop %r8
    pop %rbp; pop %rdi; pop %rsi; pop %rdx; pop %rcx; pop %rbx; pop %rax
.endm

.text
.global kernel_start
kernel_start:
    cli
    cld
    lea kernel_stack_top(%rip), %rsp
    xor %ebp, %ebp
    call cpu_init
    call blood_entry
1:  cli
    hlt
    jmp 1b

cpu_init:
    # TSS descriptor base, IST stacks
    lea tss(%rip), %rax
    lea gdt_tss(%rip), %rdi
    mov %ax, 2(%rdi)
    mov %rax, %rdx
    shr $16, %rdx
    mov %dl, 4(%rdi)
    mov %dh, 7(%rdi)
    shr $32, %rax
    mov %eax, 8(%rdi)
    lea fault_stack_top(%rip), %rax
    mov %rax, tss+36(%rip)
    movw $104, tss+102(%rip)    # no I/O bitmap: user mode gets no ports
    lgdt gdt_ptr(%rip)
    push $KCODE
    lea 1f(%rip), %rax
    push %rax
    lretq
1:  mov $KDATA, %eax
    mov %eax, %ss
    xor %eax, %eax
    mov %eax, %ds
    mov %eax, %es
    mov %eax, %fs
    mov %eax, %gs
    mov $0x28, %eax
    ltr %ax
    # IDT: 256 interrupt gates (IF off), DPL 0, so `int n` from user mode is #GP.
    lea idt(%rip), %rdi
    lea stubs(%rip), %rsi
    xor %ecx, %ecx
2:  mov %rsi, %rax
    mov %ax, (%rdi)
    movw $KCODE, 2(%rdi)
    movb $0, 4(%rdi)
    movb $0x8e, 5(%rdi)
    shr $16, %rax
    mov %ax, 6(%rdi)
    shr $16, %rax
    mov %eax, 8(%rdi)
    movl $0, 12(%rdi)
    add $16, %rdi
    add $16, %rsi
    inc %ecx
    cmp $256, %ecx
    jne 2b
    # NMI, double fault and machine check always run on the fault stack.
    movb $1, idt+2*16+4(%rip)
    movb $1, idt+8*16+4(%rip)
    movb $1, idt+18*16+4(%rip)
    lidt idt_ptr(%rip)
    # SSE on for user mode; kernel code is compiled without it.
    mov %cr0, %rax
    and $~0x0c, %rax            # clear EM, TS
    or $0x10022, %rax           # WP | NE | MP
    mov %rax, %cr0
    mov %cr4, %rax
    or $0x600, %rax             # OSFXSR | OSXMMEXCPT
    mov %rax, %r8
    xor %eax, %eax
    cpuid
    cmp $7, %eax
    jb 3f
    mov $7, %eax
    xor %ecx, %ecx
    cpuid
    bt $7, %ebx                 # SMEP: kernel can never execute user pages
    jnc 4f
    bts $20, %r8
4:  bt $20, %ebx                # SMAP: kernel can never touch user mappings
    jnc 5f
    bts $21, %r8
5:  bt $2, %ecx                 # UMIP: hides descriptor tables from user mode
    jnc 3f
    bts $11, %r8
3:  mov %r8, %cr4
    mov %r8, saved_cr4(%rip)
    fninit
    movl $0x1f80, -8(%rsp)
    ldmxcsr -8(%rsp)
    fxsave64 clean_fx(%rip)
    # syscall/sysret MSRs
    mov $0xc0000080, %ecx       # EFER: SCE | NXE
    rdmsr
    or $0x801, %eax
    wrmsr
    mov $0xc0000081, %ecx       # STAR
    xor %eax, %eax
    mov $(0x10 << 16 | KCODE), %edx
    wrmsr
    mov $0xc0000082, %ecx       # LSTAR
    lea syscall_entry(%rip), %rax
    mov %rax, %rdx
    shr $32, %rdx
    wrmsr
    mov $0xc0000084, %ecx       # SFMASK: clear every maskable flag
    mov $0x257fd5, %eax
    xor %edx, %edx
    wrmsr
    ret

# One 16-byte stub per vector.
.balign 16
stubs:
.set v, 0
.rept 256
    .balign 16
    .if !(v == 8 || (v >= 10 && v <= 14) || v == 17 || v == 21 || v == 29 || v == 30)
    push $0
    .endif
    push $v
    jmp trap_common
    .set v, v+1
.endr

trap_common:
    testb $3, 24(%rsp)          # saved CS
    jz trap_from_kernel
    cmpq $2, (%rsp)             # IST vectors are fatal wherever they came from
    je trap_fatal
    cmpq $8, (%rsp)
    je trap_fatal
    cmpq $18, (%rsp)
    je trap_fatal
    push_regs
leave_user:                     # rsp == frame
    cld
    fxsave64 FX(%rsp)
    mov 120(%rsp), %rax
    mov saved_rsp(%rip), %rsp
    pop %r15; pop %r14; pop %r13; pop %r12; pop %rbx; pop %rbp
    ret

.balign 16
syscall_entry:
    mov %rsp, user_rsp(%rip)
    mov tss+4(%rip), %rsp
    push $UDATA
    push user_rsp(%rip)
    push %r11
    push $UCODE
    push %rcx
    push $0
    push $VEC_SYSCALL
    push_regs
    jmp leave_user

# u64 hal_enter(frame, cr3)
.global hal_enter
hal_enter:
    push %rbp; push %rbx; push %r12; push %r13; push %r14; push %r15
    mov %rsp, saved_rsp(%rip)
    lea FRAME_TOP(%rdi), %rax
    mov %rax, tss+4(%rip)
    mov %cr3, %rax
    cmp %rax, %rsi
    je 1f
    mov %rsi, %cr3
1:  fxrstor64 FX(%rdi)
    mov %rdi, %rsp
    pop_regs
    add $16, %rsp
    iretq

# An IRQ in ring 0 can only arrive inside hal_idle: note it and return.
trap_from_kernel:
    cmpq $32, (%rsp)
    jb trap_fatal
    cmpq $47, (%rsp)
    ja trap_fatal
    push %rax
    push %rcx
    mov 16(%rsp), %rcx
    sub $32, %ecx
    mov $1, %eax
    shl %cl, %eax
    or %eax, pending_irqs(%rip)
    pop %rcx
    pop %rax
    add $16, %rsp
    iretq

# u64 hal_idle(): sleep until at least one IRQ; returns a bit mask of IRQ lines.
.global hal_idle
hal_idle:
    sti
    hlt
    cli
    xor %eax, %eax
    xchg %eax, pending_irqs(%rip)
    ret

trap_fatal:                     # [vec, err, rip, cs, rflags, rsp, ss]
    pop %rdi
    pop %rsi
    pop %rdx
    mov 16(%rsp), %rcx
    mov %cr2, %r8
    xor %r9d, %r9d
    # fallthrough: panic(vec, err, rip, rsp, cr2, name)
panic_enter:
    cli
    cmpq $0, panic_info(%rip)
    jne 1f                      # panicked while panicking
    movq $1, panic_info(%rip)
    mov %rdi, panic_info+8(%rip)
    mov %rsi, panic_info+16(%rip)
    mov %rdx, panic_info+24(%rip)
    mov %rcx, panic_info+32(%rip)
    mov %r8, panic_info+40(%rip)
    mov %r9, panic_info+48(%rip)
    lea panic_stack_top(%rip), %rsp
    xor %ebp, %ebp
    cld
    call blood_entry
1:  cli
    hlt
    jmp 1b

.global hal_panic_info
hal_panic_info:
    lea panic_info(%rip), %rax
    mov (%rax,%rdi,8), %rax
    ret

# Blood's checked arithmetic, bounds and assertion failures land here.
# site = { i32 self-relative offset of the function name, i32 expression id }
.macro blood_trap name, code
.global __blood_trap_\name
__blood_trap_\name:
    mov $\code, %eax
    jmp blood_trap_common
.endm
blood_trap integer_overflow, 0x101
blood_trap division_by_zero, 0x102
blood_trap shift_out_of_bounds, 0x103
blood_trap bounds_check, 0x104
blood_trap bounds, 0x104
blood_trap assertion_failed, 0x105
blood_trap utf8_boundary, 0x106
blood_trap requires_violation, 0x107
blood_trap ensures_violation, 0x108
blood_trap overflow_among, 0x109
blood_trap empty_read, 0x10a
blood_trap use_after_free, 0x10b
blood_trap double_free, 0x10c
blood_trap change_under_view, 0x10d
.global __blood_rt_trap
__blood_rt_trap:
    lea unknown_site(%rip), %rdi
    mov $0x10f, %eax
blood_trap_common:
    movslq (%rdi), %r9
    add %rdi, %r9               # function name
    mov 4(%rdi), %esi           # expression id
    mov (%rsp), %rdx            # return address
    mov %rsp, %rcx
    xor %r8d, %r8d
    mov %eax, %edi
    jmp panic_enter

# Names the guilty side of a broken `requires`; the trap that follows already names the function.
.global __blood_blame
__blood_blame: ret

# Small primitives -----------------------------------------------------------
.global hal_outb, hal_outw, hal_inb, hal_rdtsc, hal_read_cr2, hal_read_cr3
.global hal_write_cr3, hal_invlpg, hal_copy, hal_zero, hal_halt, hal_frame_init
.global hal_reset, hal_features, hal_break_test, hal_inw, hal_inl, hal_outl, hal_pause, hal_random
hal_outb: mov %edi, %edx; mov %esi, %eax; out %al, %dx; ret
hal_outw: mov %edi, %edx; mov %esi, %eax; out %ax, %dx; ret
hal_outl: mov %edi, %edx; mov %esi, %eax; out %eax, %dx; ret
hal_inw:  mov %edi, %edx; xor %eax, %eax; in %dx, %ax; ret
hal_inl:  mov %edi, %edx; in %dx, %eax; ret
hal_pause: pause; ret           # an opaque call, so the compiler re-reads device memory
# u64 hal_random(): RDRAND, or 0 when the CPU has none or it keeps failing
hal_random:
    push %rbx
    mov $1, %eax
    xor %ecx, %ecx
    cpuid
    xor %eax, %eax
    bt $30, %ecx
    jnc 2f
    mov $16, %edx
1:  rdrand %rax
    jc 2f
    dec %edx
    jnz 1b
    xor %eax, %eax
2:  pop %rbx
    ret
hal_inb:  mov %edi, %edx; xor %eax, %eax; in %dx, %al; ret
hal_rdtsc: rdtsc; shl $32, %rdx; or %rdx, %rax; ret
hal_read_cr2: mov %cr2, %rax; ret
hal_read_cr3: mov %cr3, %rax; ret
hal_write_cr3: mov %rdi, %cr3; ret
hal_invlpg: invlpg (%rdi); ret
hal_features: mov saved_cr4(%rip), %rax; ret
hal_halt: cli; hlt; jmp hal_halt
hal_copy: mov %rdx, %rcx; rep movsb; ret
hal_zero: mov %rsi, %rcx; xor %eax, %eax; rep stosb; ret
# hal_frame_init(frame): clean FPU state so nothing leaks between processes
hal_frame_init:
    lea FX(%rdi), %rdi
    lea clean_fx(%rip), %rsi
    mov $512, %ecx
    rep movsb
    ret
# hal_break_test(addr): deliberate kernel page fault for the panic boot test
hal_break_test: mov (%rdi), %rax; ret
hal_reset:                      # triple fault
    cli
    lidt null_idt(%rip)
    int3
    jmp hal_halt

.global memcpy, memmove, memset, memcmp, bcmp
memcpy:
    mov %rdi, %rax
    mov %rdx, %rcx
    rep movsb
    ret
memmove:
    mov %rdi, %rax
    mov %rdx, %rcx
    mov %rdi, %r8
    sub %rsi, %r8
    cmp %rdx, %r8
    jb 1f
    rep movsb
    ret
1:  lea -1(%rdi,%rdx), %rdi
    lea -1(%rsi,%rdx), %rsi
    std
    rep movsb
    cld
    ret
memset:
    mov %rdi, %r8
    mov %esi, %eax
    mov %rdx, %rcx
    rep stosb
    mov %r8, %rax
    ret
memcmp:
bcmp:
    mov %rdx, %rcx
    xor %eax, %eax
    test %rcx, %rcx
    jz 1f
    repe cmpsb
    je 1f
    movzbl -1(%rdi), %eax
    movzbl -1(%rsi), %edx
    sub %edx, %eax
1:  ret

# Contract (`requires`) failures note who broke the contract here before trapping.
.section .rodata
.global .blame_caller, .blame_callee
.blame_caller: .asciz "caller"
.blame_callee: .asciz "callee"
unknown_name: .asciz "?"
    .balign 4
unknown_site: .long unknown_name - unknown_site, 0

.data
.balign 16
gdt:
    .quad 0
    .quad 0x00af9b000000ffff    # 08 kernel code
    .quad 0x00cf93000000ffff    # 10 kernel data
    .quad 0x00cff3000000ffff    # 18 user data
    .quad 0x00affb000000ffff    # 20 user code
gdt_tss:
    .quad 0x0000890000000067, 0 # 28 TSS
gdt_ptr:
    .word gdt_ptr - gdt - 1
    .quad gdt
idt_ptr:
    .word 256*16-1
    .quad idt
null_idt:
    .word 0
    .quad 0

.bss
.balign 16
idt: .skip 4096
clean_fx: .skip 512
    .balign 16
    .skip 12                    # tss+4 (rsp0) and tss+36 (ist1) are 8-aligned
tss: .skip 104
    .balign 8
saved_rsp: .skip 8
user_rsp: .skip 8
saved_cr4: .skip 8
panic_info: .skip 64
pending_irqs: .skip 8
    .balign 4096
    .skip 4096
fault_stack_top:
    .skip 262144                # blood_entry's frame holds the whole Kernel value
panic_stack_top:
    .skip 262144
kernel_stack_top:
.section .note.GNU-stack, "", @progbits
