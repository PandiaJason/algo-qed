package mathops

// @requires x >= 0
// @requires x <= 1000
// @ensures result == x * 2
func DoubleSafe(x int32) int32 {
	return x * 2
}

// @requires x >= 0
// @ensures result == x * 2
func DoubleOverflowBug(x int32) int32 {
	// BUG: For large int32 x (e.g. x > 1073741823), x * 2 overflows signed int32!
	return x * 2
}

// @requires a >= 0
// @requires a <= 10000
// @requires b > 0
// @requires b <= 10000
// @ensures result >= 0
func SafeAdd(a int32, b int32) int32 {
	return a + b
}

// @requires b != 0
// @ensures result >= 0
func DivUnsafe(a int32, b int32) int32 {
	// Division by zero is guarded by b != 0, but negative results violate result >= 0
	return a / b
}
