//===-- floatdidf.c - Implement __floatdidf -------------------------------===//
//
// Part of the LLVM Project, under the Apache License v2.0 with LLVM Exceptions.
// See https://llvm.org/LICENSE.txt for license information.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//
//
// This file implements __floatdidf for the compiler_rt library.
//
//===----------------------------------------------------------------------===//

#include "int_lib.h"

// Returns: convert a to a double, rounding toward even.

// Assumption: double is a IEEE 64 bit floating point type
//             di_int is a 64 bit integral type

// seee eeee eeee mmmm mmmm mmmm mmmm mmmm | mmmm mmmm mmmm mmmm mmmm mmmm mmmm
// mmmm

static NOINLINE double p2_floatdidf_impl(di_int a) {
  volatile dwords input;
  volatile double_bits result;
  input.all = a;
  su_int low = input.s.low;
  su_int high = (su_int)input.s.high;
  const su_int sign = high >> 31;
  const su_int sign_mask = (su_int)0 - sign;
  su_int magnitude_low;
  su_int magnitude_high;
  su_int significand_low;
  su_int significand_high;
  int exponent;

  /*
   * Keep this conversion entirely in 32-bit words.  On P2, variable shifts
   * and multiplication of a 64-bit C value call other compiler-rt routines.
   * A compiler-rt conversion routine must not depend on that nested LUT call
   * chain merely to handle zero or construct an IEEE-754 representation.
   */
  if ((low | high) == 0) {
    result.u.s.low = 0;
    result.u.s.high = 0;
    return result.f;
  }

  low ^= sign_mask;
  high ^= sign_mask;
  magnitude_low = low + sign;
  magnitude_high = high + (magnitude_low < low);

  /*
   * Inline the target-proven uint32 conversion rather than nesting another
   * runtime call inside __floatdidf.  The zero case above guarantees that a
   * low-word magnitude is nonzero here.
   */
  if (__builtin_expect(magnitude_high == 0, 1)) {
    const unsigned int word_exponent =
        31U - (unsigned int)clzsi(magnitude_low | 1U);
    const unsigned int shift = 52U - word_exponent;

    if (shift < 32) {
      significand_low = magnitude_low << shift;
      significand_high = magnitude_low >> (32 - shift);
    } else {
      significand_low = 0;
      significand_high = magnitude_low << (shift - 32);
    }
    result.u.s.low = significand_low;
    result.u.s.high = (sign << 31) | ((word_exponent + 1023U) << 20) |
                      (significand_high & UINT32_C(0x000fffff));
    return result.f;
  }

  /* The remaining magnitude has a nonzero high word and 33 to 64 bits. */
  {
    volatile su_int scan = magnitude_high;
    exponent = 31;
    do {
      scan >>= 1;
      ++exponent;
    } while (scan != 0);
  }

  if (exponent <= 52) {
    const unsigned int shift = 52U - (unsigned int)exponent;

    if (shift == 0) {
      significand_low = magnitude_low;
      significand_high = magnitude_high;
    } else if (shift < 32) {
      significand_low = magnitude_low << shift;
      significand_high =
          (magnitude_high << shift) | (magnitude_low >> (32 - shift));
    } else {
      significand_low = 0;
      significand_high = magnitude_low << (shift - 32);
    }
  } else {
    /* A signed 64-bit input needs at most eleven discarded bits. */
    const unsigned int shift = (unsigned int)exponent - 52U;
    const su_int round_bit = (su_int)1 << (shift - 1);
    const su_int sticky_mask = round_bit - 1;
    const bool round_up =
        (magnitude_low & round_bit) != 0 &&
        ((magnitude_low & sticky_mask) != 0 ||
         ((magnitude_low >> shift) & 1U) != 0);

    significand_low =
        (magnitude_low >> shift) | (magnitude_high << (32 - shift));
    significand_high = magnitude_high >> shift;
    if (round_up) {
      ++significand_low;
      if (significand_low == 0)
        ++significand_high;
    }

    /* Rounding can carry a 53-bit significand into a 54th bit. */
    if ((significand_high & UINT32_C(0x00200000)) != 0) {
      significand_low =
          (significand_low >> 1) | (significand_high << 31);
      significand_high >>= 1;
      ++exponent;
    }
  }

  result.u.s.low = significand_low;
  result.u.s.high = (sign << 31) | ((su_int)(exponent + 1023) << 20) |
                    (significand_high & UINT32_C(0x000fffff));
  return result.f;
}

COMPILER_RT_ABI double __floatdidf(di_int a) { return p2_floatdidf_impl(a); }
