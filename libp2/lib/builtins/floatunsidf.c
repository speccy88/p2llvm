//===-- lib/floatunsidf.c - uint -> double-precision conversion ---*- C -*-===//
//
// Part of the LLVM Project, under the Apache License v2.0 with LLVM Exceptions.
// See https://llvm.org/LICENSE.txt for license information.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//
//
// This file implements unsigned integer to double-precision conversion for the
// compiler-rt library in the IEEE-754 default round-to-nearest, ties-to-even
// mode.
//
//===----------------------------------------------------------------------===//

#define DOUBLE_PRECISION
#include "fp_lib.h"

#include "int_lib.h"

fp_t __attribute__((noinline)) ___floatunsidf(su_int a) {
  volatile double_bits result;
  su_int significand_low;
  su_int significand_high;
  unsigned int shift;
  int exponent;

  /* All uint32_t values are exactly representable in binary64. */
  if (a == 0) {
    result.u.s.low = 0;
    result.u.s.high = 0;
    return result.f;
  }

  exponent = 31 - clzsi(a);
  shift = 52U - (unsigned int)exponent;
  if (shift < 32) {
    significand_low = a << shift;
    significand_high = a >> (32 - shift);
  } else {
    significand_low = 0;
    significand_high = a << (shift - 32);
  }

  result.u.s.low = significand_low;
  result.u.s.high = ((su_int)(exponent + exponentBias) << 20) |
                    (significand_high & UINT32_C(0x000fffff));
  return result.f;
}

COMPILER_RT_ABI fp_t __floatunsidf(unsigned int a) {
  return ___floatunsidf(a);
}
