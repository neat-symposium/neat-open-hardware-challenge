#include <stddef.h>
#include <stdint.h>

static int clamp(int x, int a, int b) {
    return x < a ? a : (x > b ? b : x);
}

static int shrink(int value, unsigned shift) {
    return value < 0 ? -((-value) >> shift) : value >> shift;
}

void causal_observer(const int8_t *inputs, size_t bins, size_t stride,
                     int mode, int16_t *result, uint64_t *counts) {
    int prev[8] = {0}, fast[8] = {0}, slow[8] = {0};
    int age[8] = {0};
    for (size_t t = 0; t < bins; ++t) {
        for (size_t i = 0; i < 8; ++i) {
            int x = inputs[t * 8 + i];
            int step = x - prev[i];
            if (step != 0 && t < 5000)
                ++counts[i];
            int qfast, qslow;
            if (mode == 0) {
                qfast = 2 * step;
                qslow = x - inputs[t * 8 + (i + 2) % 8];
            } else if (mode == 1) {
                fast[i] = clamp(fast[i] - shrink(fast[i], 2) + 2 * step, -255, 255);
                slow[i] = clamp(slow[i] - shrink(slow[i], 5) + step, -255, 255);
                qfast = fast[i];
                qslow = slow[i];
            } else {
                const unsigned q0 = (age[i] >= 2) + (age[i] >= 6) + (age[i] >= 14) + (age[i] >= 28);
                const unsigned q1 = (age[i] >= 6) + (age[i] >= 16) + (age[i] >= 32) + (age[i] >= 48);
                qfast = age[i] >= 48 ? 0 : shrink(fast[i], q0);
                qslow = age[i] >= 63 ? 0 : shrink(slow[i], q1);
                if (step) {
                    fast[i] = clamp(shrink(qfast, 1) + 2 * step, -255, 255);
                    slow[i] = clamp(qslow - shrink(qslow, 2) + step, -255, 255);
                    age[i] = 0;
                    qfast = fast[i];
                    qslow = slow[i];
                } else if (age[i] < 63) {
                    ++age[i];
                }
            }
            prev[i] = x;
            if (t % stride == 0) {
                size_t row = (t / stride) * 24;
                result[row + i] = (int16_t)x;
                result[row + 8 + i] = (int16_t)qfast;
                result[row + 16 + i] = (int16_t)qslow;
            }
        }
    }
}
