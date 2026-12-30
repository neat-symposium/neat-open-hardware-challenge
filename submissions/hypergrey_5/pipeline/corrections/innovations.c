#include <stddef.h>
#include <stdint.h>

enum { CHANNELS = 96, CELLS = 160, PROJECTIONS = 32, FEATURES = 226 };

static inline int bound(int value, int low, int high) {
    return value < low ? low : (value > high ? high : value);
}

static inline void add_row(int16_t *voltage, const int8_t *weight) {
    for (int j = 0; j < CELLS; ++j) {
        voltage[j] = (int16_t)bound(voltage[j] + weight[j], -8192, 8191);
    }
}

/* Existing registered state only. Pending drives reset on a memory step. */
void capture_innovations(int n, int threshold_a, int threshold_b, const uint8_t *events,
                         const int8_t *win, const int8_t *rec, const int8_t *bias,
                         const int8_t *leaks, const int8_t *proj_a, const int8_t *proj_b,
                         int8_t *features, uint8_t *raster) {
    const int8_t *projection[2] = {proj_a, proj_b};
    const int threshold[2] = {threshold_a, threshold_b};
    int16_t membrane[CELLS] = {0};
    int pending[2][PROJECTIONS] = {{0}};
    int activity[2] = {0};
    for (int t = 0; t < n; ++t) {
        const uint8_t *row = events + (size_t)t * CHANNELS;
        int8_t *out = features + (size_t)t * FEATURES;
        uint8_t *spikes = raster + (size_t)t * CELLS;
        int count = 0;
        for (int i = 0; i < CHANNELS; ++i) {
            if (!row[i]) continue;
            ++count;
            add_row(membrane, win + i * CELLS);
            for (int bank = 0; bank < 2; ++bank) {
                for (int j = 0; j < PROJECTIONS; ++j) pending[bank][j] += projection[bank][i * PROJECTIONS + j];
            }
        }
        add_row(membrane, bias);
        for (int j = 0; j < CELLS; ++j) {
            int value = membrane[j] - (membrane[j] >> leaks[j]);
            spikes[j] = value >= 256;
            membrane[j] = spikes[j] ? 0 : (int16_t)value;
            // Reproduce this code from the post-leak register plus its latched spike bit.
            out[j] = (int8_t)(spikes[j] ? 31 : bound(value >> 3, -32, 31));
        }
        for (int j = 0; j < CELLS; ++j) {
            if (spikes[j]) add_row(membrane, rec + j * CELLS);
        }
        for (int bank = 0; bank < 2; ++bank) {
            activity[bank] = bound(activity[bank] + count, 0, 255);
            int step = activity[bank] >= threshold[bank];
            if (step) activity[bank] -= threshold[bank];
            for (int j = 0; j < PROJECTIONS; ++j) {
                pending[bank][j] = step ? 0 : pending[bank][j] + projection[bank][CHANNELS * PROJECTIONS + j];
                out[CELLS + bank * PROJECTIONS + j] = (int8_t)bound(pending[bank][j] >> 1, -64, 63);
            }
            out[CELLS + 2 * PROJECTIONS + bank] = (int8_t)bound(activity[bank], 0, 127);
        }
    }
}

/* Current state and two integer leaky views. Four fractional bits in each input. */
void innovation_features(int n, int width, int stride, const int8_t *input,
                         int16_t *features) {
    if (width > FEATURES) return;
    int32_t fast[FEATURES] = {0};
    int32_t slow[FEATURES] = {0};
    for (int t = 0; t < n; ++t) {
        const int8_t *row = input + (size_t)t * width;
        for (int j = 0; j < width; ++j) {
            int value = 16 * row[j];
            fast[j] += value - (fast[j] >> 2);
            slow[j] += value - (slow[j] >> 5);
        }
        if (t % stride == 0) {
            for (int j = 0; j < width; ++j) features[j] = 16 * row[j];
            for (int j = 0; j < width; ++j) features[width + j] = (int16_t)(fast[j] >> 2);
            for (int j = 0; j < width; ++j) features[2 * width + j] = (int16_t)(slow[j] >> 5);
            features += 3 * width;
        }
    }
}
