#include <cstdint>

// @requires x >= 0
// @requires x <= 1000
// @ensures result == x * 2
int32_t double_safe(int32_t x) {
    return x * 2;
}

// @requires x >= 0
// @ensures result == x * 2
int32_t double_overflow_ub(int32_t x) {
    // UB: signed 32-bit integer overflow when x >= 1073741824
    return x * 2;
}

// @requires a >= 0
// @requires a <= 10000
// @requires b > 0
// @requires b <= 10000
// @ensures result >= a
int32_t safe_add(int32_t a, int32_t b) {
    return a + b;
}

// @requires a > 3000000000
// @ensures result == true
bool ucompare_high_bit(uint32_t a) {
    return a > 1000000000u;
}
