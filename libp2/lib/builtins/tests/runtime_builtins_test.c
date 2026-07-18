//===-- runtime_builtins_test.c - P2 runtime builtin tests ----------------===//
//
// Part of the LLVM Project, under the Apache License v2.0 with LLVM Exceptions.
// See https://llvm.org/LICENSE.txt for license information.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

#include <float.h>
#include <inttypes.h>
#include <limits.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

float p2_test_truncdfsf2(double value);
int64_t p2_test_fixdfdi(double value);
double p2_test_floatdidf(int64_t value);

static uint64_t random_state = UINT64_C(0x4d595df4d0f33173);

static uint64_t next_random(void) {
  uint64_t value = random_state;
  value ^= value >> 12;
  value ^= value << 25;
  value ^= value >> 27;
  random_state = value;
  return value * UINT64_C(0x2545f4914f6cdd1d);
}

static double double_from_bits(uint64_t bits) {
  double value;
  memcpy(&value, &bits, sizeof(value));
  return value;
}

static uint64_t double_to_bits(double value) {
  uint64_t bits;
  memcpy(&bits, &value, sizeof(bits));
  return bits;
}

static uint32_t float_to_bits(float value) {
  uint32_t bits;
  memcpy(&bits, &value, sizeof(bits));
  return bits;
}

static uint32_t expected_trunc_nan(uint64_t input) {
  const uint32_t sign = (uint32_t)(input >> 32) & UINT32_C(0x80000000);
  const uint64_t payload = input & UINT64_C(0x0007ffffffffffff);
  return sign | UINT32_C(0x7fc00000) |
         (uint32_t)((payload >> 29) & UINT64_C(0x003fffff));
}

static int check_trunc(uint64_t input) {
  volatile double source = double_from_bits(input);
  const uint64_t absolute = input & UINT64_C(0x7fffffffffffffff);
  const uint32_t got = float_to_bits(p2_test_truncdfsf2(source));
  uint32_t expected;

  if (absolute > UINT64_C(0x7ff0000000000000))
    expected = expected_trunc_nan(input);
  else
    expected = float_to_bits((float)source);

  if (got == expected)
    return 0;

  fprintf(stderr,
          "__truncdfsf2(0x%016" PRIx64 ") = 0x%08" PRIx32
          ", expected 0x%08" PRIx32 "\n",
          input, got, expected);
  return 1;
}

static int check_fix(uint64_t input) {
  volatile double source = double_from_bits(input);
  int64_t expected;
  int64_t got;

  if (!isfinite(source) || source < -0x1p63 || source >= 0x1p63)
    return 0;

  expected = (int64_t)source;
  got = p2_test_fixdfdi(source);
  if (got == expected)
    return 0;

  fprintf(stderr,
          "__fixdfdi(0x%016" PRIx64 ") = 0x%016" PRIx64
          ", expected 0x%016" PRIx64 "\n",
          input, (uint64_t)got, (uint64_t)expected);
  return 1;
}

static int check_float(int64_t input) {
  volatile int64_t source = input;
  const uint64_t got = double_to_bits(p2_test_floatdidf(source));
  const uint64_t expected = double_to_bits((double)source);

  if (got == expected)
    return 0;

  fprintf(stderr,
          "__floatdidf(0x%016" PRIx64 ") = 0x%016" PRIx64
          ", expected 0x%016" PRIx64 "\n",
          (uint64_t)input, got, expected);
  return 1;
}

int main(void) {
  static const uint64_t trunc_edges[] = {
      UINT64_C(0x0000000000000000), UINT64_C(0x8000000000000000),
      UINT64_C(0x0000000000000001), UINT64_C(0x8000000000000001),
      UINT64_C(0x36a0000000000000), UINT64_C(0x36b0000000000000),
      UINT64_C(0x36b8000000000000), UINT64_C(0x380fffffc8000000),
      UINT64_C(0x380fffffe8000000), UINT64_C(0x380ffffff0000000),
      UINT64_C(0x3810000000000000), UINT64_C(0x3ff0000010000000),
      UINT64_C(0x3ff0000018000000), UINT64_C(0x47efffffe0000000),
      UINT64_C(0x47effffff0000000), UINT64_C(0x47f0000000000000),
      UINT64_C(0x7ff0000000000000), UINT64_C(0xfff0000000000000),
      UINT64_C(0x7ff0000000000001), UINT64_C(0x7ff8000000000000),
      UINT64_C(0xfff753b1887bcf03), UINT64_C(0xfff911d3c0abfdda),
  };
  static const uint64_t fix_edges[] = {
      UINT64_C(0x0000000000000000), UINT64_C(0x8000000000000000),
      UINT64_C(0x3fefffffffffffff), UINT64_C(0xbfefffffffffffff),
      UINT64_C(0x3ff0000000000000), UINT64_C(0xbff0000000000000),
      UINT64_C(0x400fffffffffffff), UINT64_C(0xc00fffffffffffff),
      UINT64_C(0x41efffffffe00000), UINT64_C(0xc1f0000000040000),
      UINT64_C(0x43dfffffffffffff), UINT64_C(0xc3e0000000000000),
  };
  static const int64_t float_edges[] = {
      INT64_C(0),
      INT64_C(1),
      -INT64_C(1),
      INT64_C(0x001fffffffffffff),
      INT64_C(0x0020000000000000),
      INT64_C(0x0020000000000001),
      INT64_C(0x0020000000000002),
      INT64_C(0x023479fd0e092da1),
      INT64_C(0x023479fd0e092db0),
      INT64_C(0x023479fd0e092dd1),
      INT64_MAX,
      INT64_MIN,
      INT64_MIN + INT64_C(1),
  };
  unsigned int index;
  unsigned int failures = 0;

  if (sizeof(double) * CHAR_BIT != 64 || sizeof(float) * CHAR_BIT != 32 ||
      DBL_MANT_DIG != 53) {
    fprintf(stderr, "host does not use IEEE binary32/binary64\n");
    return 77;
  }

  for (index = 0; index < sizeof(trunc_edges) / sizeof(trunc_edges[0]); index++)
    failures += check_trunc(trunc_edges[index]);
  for (index = 0; index < sizeof(fix_edges) / sizeof(fix_edges[0]); index++)
    failures += check_fix(fix_edges[index]);
  for (index = 0; index < sizeof(float_edges) / sizeof(float_edges[0]); index++)
    failures += check_float(float_edges[index]);

  for (index = 0; index < 250000; index++) {
    const uint64_t bits = next_random();
    failures += check_trunc(bits);
    failures += check_fix(bits);
    failures += check_float((int64_t)next_random());
    if (failures != 0)
      return 1;
  }

  puts("PASS: runtime builtin edge and randomized vectors");
  return failures != 0;
}
