#include <math.h>
#include <stdint.h>

static void filter_group(const uint8_t *values, int count, double gain, double *state,
                         double *low, double *out) {
    const double keep = 1.0 - gain;
    for (int i = 0; i < count; ++i) {
        state[i] = state[i] * keep + values[i] * gain;
        const double high = state[i] - low[i] * (1.0 / 2048.0);
        low[i] += high;
        if (out) out[i] = high;
    }
}

int joint_features(int bins, int spikes, int units, const uint8_t *raster, const uint8_t *activations,
                   double *state, double *low, double *output) {
    const int width = 2 * spikes + 3 * units;
    const double gain[] = {0.125, 0.03125, 1.0, 0.0625, 0.0078125};
    int selected = 0;
    for (int t = 0; t < bins; ++t) {
        double *row = t % 4 == 0 ? output + selected * width : 0;
        int offset = 0;
        for (int tap = 0; tap < 5; ++tap) {
            const int count = tap < 2 ? spikes : units;
            const uint8_t *input = tap < 2 ? raster + t * spikes : activations + t * units;
            filter_group(input, count, gain[tap], state + offset, low + offset, row ? row + offset : 0);
            offset += count;
        }
        selected += row != 0;
    }
    return selected;
}

void refine_codes(int width, int sweeps, const int32_t *order, const double *matrix,
                  const double *limits, double *codes, double *residual) {
    for (int sweep = 0; sweep < sweeps; ++sweep) {
        int moved = 0;
        for (int k = 0; k < width; ++k) {
            const int i = order[sweep * width + k];
            const double *row = matrix + i * width;
            const double diagonal = row[i];
            const double proposal = nearbyint(codes[i] - residual[i] / diagonal);
            const double value = fmax(-limits[i], fmin(limits[i], proposal));
            const double change = value - codes[i];
            if (change != 0.0 && change * residual[i] + 0.5 * change * change * diagonal < -1e-12 * diagonal) {
                codes[i] = value;
                for (int j = 0; j < width; ++j) residual[j] += row[j] * change;
                ++moved;
            }
        }
        if (!moved) break;
    }
}
