/* Minimal C runtime under Blood's own runtime for BloodOS user programs.
 *
 * Blood's Vec/str allocator (std.rt) expects a few libc entry points. This file provides them on
 * BloodOS system calls; anything that has no meaning here fails the way the caller handles.
 * C is used because these symbols sit below the Blood runtime itself. */
#include <stddef.h>
#include <stdint.h>

int64_t sys_write(const void *p, size_t n);
int64_t sys_mem(uint64_t pages);
int64_t sys_getpid(void);
int64_t sys_yield(void);
_Noreturn void sys_exit(uint64_t code);

void *memcpy(void *restrict d, const void *restrict s, size_t n) {
    void *r = d;
    __asm__ volatile("rep movsb" : "+D"(d), "+S"(s), "+c"(n) : : "memory");
    return r;
}
void *memset(void *d, int c, size_t n) {
    void *r = d;
    __asm__ volatile("rep stosb" : "+D"(d), "+c"(n) : "a"(c) : "memory");
    return r;
}
void *memmove(void *d, const void *s, size_t n) {
    unsigned char *a = d;
    const unsigned char *b = s;
    if ((uintptr_t)a - (uintptr_t)b >= n) return memcpy(d, s, n);
    while (n--) { a[n] = b[n]; __asm__ volatile("" : : : "memory"); }
    return d;
}
int memcmp(const void *x, const void *y, size_t n) {
    const unsigned char *a = x, *b = y;
    for (size_t i = 0; i < n; i++) if (a[i] != b[i]) return a[i] - b[i];
    return 0;
}
int bcmp(const void *x, const void *y, size_t n) { return memcmp(x, y, n); }
void *memchr(const void *x, int c, size_t n) {
    const unsigned char *a = x;
    for (size_t i = 0; i < n; i++) if (a[i] == (unsigned char)c) return (void *)(a + i);
    return 0;
}
size_t strlen(const char *s) { size_t n = 0; while (s[n]) { n++; __asm__ volatile(""); } return n; }

/* First-fit free list, address ordered, coalescing. Header 16 bytes, blocks 16-byte aligned. */
typedef struct block { size_t size; struct block *next; } block;
static block *free_list;

static void give(block *b) {
    block **p = &free_list;
    while (*p && *p < b) p = &(*p)->next;
    b->next = *p;
    *p = b;
    if (b->next && (char *)b + b->size == (char *)b->next) { b->size += b->next->size; b->next = b->next->next; }
    if (p != &free_list) {
        block *q = (block *)((char *)p - offsetof(block, next));
        if ((char *)q + q->size == (char *)b) { q->size += b->size; q->next = b->next; }
    }
}
void *malloc(size_t n) {
    if (n > (1u << 30)) return 0;
    size_t need = (n + 16 + 15) & ~(size_t)15;
    if (need < 32) need = 32;
    for (int tries = 0; tries < 2; tries++) {
        for (block **p = &free_list; *p; p = &(*p)->next) {
            block *b = *p;
            if (b->size < need) continue;
            if (b->size - need >= 32) {
                block *rest = (block *)((char *)b + need);
                rest->size = b->size - need;
                rest->next = b->next;
                *p = rest;
                b->size = need;
            } else {
                *p = b->next;
            }
            return (char *)b + 16;
        }
        uint64_t pages = (need + 4095) / 4096;
        if (pages < 16) pages = 16;
        int64_t at = sys_mem(pages);
        if (at < 0 && pages > (need + 4095) / 4096) at = sys_mem(pages = (need + 4095) / 4096);
        if (at < 0) return 0;
        block *b = (block *)at;
        b->size = pages * 4096;
        give(b);
    }
    return 0;
}
/* Aligned blocks hide the real start just below the pointer, marked by an odd size word. */
void free(void *p) {
    if (!p) return;
    block *b = (block *)((char *)p - 16);
    if (b->size & 1) b = (block *)((char *)p - (b->size & ~(size_t)1) - 16);
    give(b);
}
void *calloc(size_t a, size_t b) {
    size_t n;
    if (__builtin_mul_overflow(a, b, &n)) return 0;
    void *p = malloc(n);
    return p ? memset(p, 0, n) : 0;
}
int posix_memalign(void **out, size_t align, size_t n) {
    if (n > (1u << 30) || align > (1u << 20)) return 12;
    char *raw = malloc(n + align + 16);
    if (!raw) return 12;
    char *p = (char *)(((uintptr_t)raw + align - 1) & ~(uintptr_t)(align - 1));
    if (p != raw) {
        if (align < 32) p = raw; /* malloc already gives 16 */
        else ((block *)(p - 16))->size = (size_t)(p - raw) | 1;
    }
    *out = p;
    return 0;
}
static size_t room(void *p) {
    block *b = (block *)((char *)p - 16);
    if (b->size & 1) {
        size_t off = b->size & ~(size_t)1;
        return ((block *)((char *)p - off - 16))->size - 16 - off;
    }
    return b->size - 16;
}
void *realloc(void *p, size_t n) {
    if (!p) return malloc(n);
    size_t have = room(p);
    if (have >= n) return p;
    void *q = malloc(n);
    if (!q) return 0;
    memcpy(q, p, have);
    free(p);
    return q;
}
size_t malloc_usable_size(void *p) { return p ? room(p) : 0; }

/* Anonymous mappings are page ranges without a header, taken from the free list or the kernel.
 * munmap may give back any part of one: Blood's allocator maps too much and trims both ends. */
static int err;
char *environ_none[1];
char **environ = environ_none;
int *__errno_location(void) { return &err; }
void *mmap(void *a, size_t n, int prot, int flags, int fd, long off) {
    (void)a; (void)prot; (void)flags; (void)off;
    if (fd >= 0 || n == 0 || n > (1u << 30)) { err = 12; return (void *)-1; }
    n = (n + 4095) & ~(size_t)4095;
    for (block **p = &free_list; *p; p = &(*p)->next) {
        block *b = *p;
        uintptr_t start = (uintptr_t)b, end = start + b->size, at = (start + 4095) & ~(uintptr_t)4095;
        if (at != start && at - start < 32) at += 4096;
        if (at + n > end || (at + n < end && end - at - n < 32)) continue;
        *p = b->next;
        if (at + n < end) { block *t = (block *)(at + n); t->size = end - at - n; give(t); }
        if (at > start) { b->size = at - start; give(b); }
        return memset((void *)at, 0, n);
    }
    int64_t at = sys_mem(n / 4096);
    if (at < 0) { err = 12; return (void *)-1; }
    return (void *)at;
}
int munmap(void *a, size_t n) {
    n = (n + 4095) & ~(size_t)4095;
    if ((uintptr_t)a & 4095) { err = 22; return -1; }
    if (n) { ((block *)a)->size = n; give(a); }
    return 0;
}
int mprotect(void *a, size_t n, int p) { (void)a; (void)n; (void)p; return 0; }
int madvise(void *a, size_t n, int p) {
    if (p == 4) memset(a, 0, n); /* MADV_DONTNEED promises zeros afterwards */
    return 0;
}
int getpagesize(void) { return 4096; }
int getpid(void) { return (int)sys_getpid(); }
int getppid(void) { return 1; }
int sched_yield(void) { sys_yield(); return 0; }
uint64_t pthread_self(void) { return 1; }
int pthread_atfork(void *a, void *b, void *c) { (void)a; (void)b; (void)c; return 0; }
/* One thread: a key is one slot. Its destructor would run when a thread ends, which never happens. */
static const void *slots[32];
static unsigned slot_count;
int pthread_key_create(unsigned *k, void (*f)(void *)) { (void)f; if (slot_count == 32) return 11; *k = slot_count++; return 0; }
int pthread_setspecific(unsigned k, const void *v) { if (k >= slot_count) return 22; slots[k] = v; return 0; }
void *pthread_getspecific(unsigned k) { return k < slot_count ? (void *)slots[k] : 0; }
int atexit(void *f) { (void)f; return 0; }
unsigned long getauxval(unsigned long k) { (void)k; return 0; }
void *dlsym(void *h, const char *n) { (void)h; (void)n; return 0; }
char *dlerror(void) { return 0; }
long syscall(long n, ...) { (void)n; err = 38; return -1; }
int open(const char *p, int f, ...) { (void)p; (void)f; err = 2; return -1; }
int close(int fd) { (void)fd; return 0; }
int fcntl(int fd, int c, ...) { (void)fd; (void)c; return -1; }
long read(int fd, void *p, size_t n) { (void)fd; (void)p; (void)n; return 0; }
long write(int fd, const void *p, size_t n) { (void)fd; return sys_write(p, n); }
void blood_rt_run_job(uint64_t a, uint64_t b) { (void)a; (void)b; __builtin_trap(); }

/* A failed Blood check ends the program: say what and where, exit 101. */
static _Noreturn void die(const char *what, const int32_t *site) {
    char buf[200];
    size_t n = 0;
    const char *parts[] = { "blood trap: ", what, " in ", site ? (const char *)site + *site : "runtime", "\n" };
    for (int i = 0; i < 5; i++) for (const char *s = parts[i]; *s && n < sizeof buf - 1; s++) buf[n++] = *s;
    sys_write(buf, n);
    sys_exit(101);
}
#define TRAP(name, text) _Noreturn void __blood_trap_##name(const int32_t *s) { die(text, s); }
TRAP(integer_overflow, "integer overflow")
TRAP(division_by_zero, "division by zero")
TRAP(shift_out_of_bounds, "shift out of bounds")
TRAP(bounds_check, "index out of bounds")
TRAP(bounds, "index out of bounds")
TRAP(assertion_failed, "assertion failed")
TRAP(utf8_boundary, "bad UTF-8 boundary")
TRAP(requires_violation, "requires violated")
TRAP(ensures_violation, "ensures violated")
TRAP(arena_out_of_memory, "out of memory")
TRAP(step_budget_exceeded, "step budget exceeded")
TRAP(heap_budget_exceeded, "heap budget exceeded")
TRAP(buffer_copy_budget_exceeded, "copy budget exceeded")
TRAP(callback_off_thread, "callback off thread")
TRAP(host_memory_limit, "out of memory")
TRAP(host_depth_limit, "depth limit")
TRAP(host_step_limit, "step limit")
TRAP(empty_read, "empty read")
TRAP(use_after_free, "use after free")
TRAP(double_free, "double free")
TRAP(change_under_view, "changed under a view")
TRAP(deadlock, "deadlock")
TRAP(overflow_among, "integer overflow")
void __blood_blame(const char *side, const char *fn, int32_t id) { (void)side; (void)fn; (void)id; }
_Noreturn void __blood_rt_trap(uint8_t kind, uint64_t site) {
    (void)site;
    char what[] = "runtime trap 000";
    what[13] = '0' + kind / 100; what[14] = '0' + kind / 10 % 10; what[15] = '0' + kind % 10;
    die(what, 0);
}
