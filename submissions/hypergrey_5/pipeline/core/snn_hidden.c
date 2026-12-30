#include <stdint.h>
#include <stddef.h>

enum { CHANNELS = 96, NEURONS = 160 };

static inline void add_weight_row(int16_t *membrane, const int8_t *weights) {
    for (int unit = 0; unit < NEURONS; ++unit) {
        int value = membrane[unit] + weights[unit];
        if (value < -8192) value = -8192;
        if (value > 8191) value = 8191;
        membrane[unit] = (int16_t)value;
    }
}

/* Fixed-point replay of Nahata's spiking path. Each call starts from reset. */
void snn_hidden(int bins, const uint8_t *events, const int8_t *win96x160,
                const int8_t *wr160x160, const int8_t *bias160,
                const int8_t *leak160, uint8_t *spikes160) {
    int16_t membrane[NEURONS] = {0};

    for (int t = 0; t < bins; ++t) {
        const uint8_t *input = events + (size_t)t * CHANNELS;
        uint8_t *raster = spikes160 + (size_t)t * NEURONS;
        for (int channel = 0; channel < CHANNELS; ++channel) {
            if (input[channel]) add_weight_row(membrane, win96x160 + channel * NEURONS);
        }
        add_weight_row(membrane, bias160);
        for (int unit = 0; unit < NEURONS; ++unit) {
            int value = membrane[unit] - (membrane[unit] >> leak160[unit]);
            raster[unit] = value >= 256;
            membrane[unit] = raster[unit] ? 0 : (int16_t)value;
        }
        for (int unit = 0; unit < NEURONS; ++unit) {
            if (raster[unit]) add_weight_row(membrane, wr160x160 + unit * NEURONS);
        }
    }
}
