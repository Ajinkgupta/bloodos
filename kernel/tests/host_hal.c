/* Host stand-ins for the HAL, used only by `blood test`. Never linked into the kernel image. */
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
void hal_copy(uint64_t d, uint64_t s, uint64_t n) { memcpy((void *)d, (void *)s, n); }
void hal_zero(uint64_t d, uint64_t n) { memset((void *)d, 0, n); }
uint64_t hal_test_alloc(uint64_t n) { return (uint64_t)aligned_alloc(4096, n); }
void hal_test_free(uint64_t p) { free((void *)p); }
