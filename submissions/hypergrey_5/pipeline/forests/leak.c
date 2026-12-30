#include <stddef.h>
#include <stdint.h>

/* The raw drive and four causal views at the end of each sampled bin. */
void leak_features(const int16_t *drive, int16_t *out, size_t bins,
                   size_t channels, size_t stride) {
    const int shifts[] = {2, 4, 6, 8};
    int32_t memory[4][96] = {{0}};
    for (size_t t = 0; t < bins; ++t) {
        for (size_t c = 0; c < channels; ++c) {
            int32_t value = drive[t * channels + c];
            if (t % stride == 0) out[c] = value;
            for (size_t k = 0; k < 4; ++k) {
                memory[k][c] += value - (memory[k][c] >> shifts[k]);
                if (t % stride == 0) out[(k + 1) * channels + c] = memory[k][c] >> shifts[k];
            }
        }
        if (t % stride == 0) out += 5 * channels;
    }
}
