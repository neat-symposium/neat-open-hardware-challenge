#include <math.h>
#include <stdint.h>
#include <stddef.h>
#include <string.h>

enum { BINS = 16, DIMENSIONS = 2, MAX_COLUMNS = 128 };

typedef struct {
    const uint8_t *x;
    const float *residual;
    const int16_t *features;
    int16_t *columns;
    uint8_t *thresholds;
    float *leaves;
    int width;
    int candidates;
    int depth;
    int minimum;
    float ridge;
} Tree;

static void fit_node(const Tree *t, int32_t *rows, int count,
                     int node, int level) {
    double total[DIMENSIONS] = {0., 0.};
    for (int k = 0; k < count; ++k) {
        const float *residual = t->residual + DIMENSIONS * (size_t)rows[k];
        total[0] += residual[0];
        total[1] += residual[1];
    }
    for (int axis = 0; axis < DIMENSIONS; ++axis) {
        t->leaves[node * DIMENSIONS + axis] = (float)(total[axis] / (count + t->ridge));
    }
    if (level == t->depth || count < 2 * t->minimum) return;

    const double parent = (total[0] * total[0] + total[1] * total[1]) / (count + t->ridge);
    double best = parent + 1e-9;
    int column = -1, threshold = 0;
    for (int j = 0; j < t->candidates; ++j) {
        const int feature = t->features[j];
        int counts[BINS] = {0};
        double sums[BINS][DIMENSIONS] = {{0.}};
        for (int k = 0; k < count; ++k) {
            const size_t row = (size_t)rows[k];
            const unsigned bin = t->x[row * (size_t)t->width + feature];
            ++counts[bin];
            sums[bin][0] += t->residual[row * DIMENSIONS];
            sums[bin][1] += t->residual[row * DIMENSIONS + 1];
        }
        int nl = 0;
        double ls[DIMENSIONS] = {0., 0.};
        for (int bin = 0; bin < BINS - 1; ++bin) {
            nl += counts[bin];
            ls[0] += sums[bin][0];
            ls[1] += sums[bin][1];
            const int nr = count - nl;
            if (nl < t->minimum || nr < t->minimum) continue;
            const double rs0 = total[0] - ls[0], rs1 = total[1] - ls[1];
            const double gain = (ls[0] * ls[0] + ls[1] * ls[1]) / (nl + t->ridge)
                              + (rs0 * rs0 + rs1 * rs1) / (nr + t->ridge);
            if (gain > best) {
                best = gain;
                column = feature;
                threshold = bin;
            }
        }
    }
    if (column < 0) return;

    int left = 0;
    for (int i = 0; i < count; ++i) {
        if (t->x[(size_t)rows[i] * t->width + column] <= threshold) {
            const int32_t row = rows[i];
            rows[i] = rows[left];
            rows[left++] = row;
        }
    }
    t->columns[node] = (int16_t)column;
    t->thresholds[node] = (uint8_t)threshold;
    fit_node(t, rows, left, node * 2 + 1, level + 1);
    fit_node(t, rows + left, count - left, node * 2 + 2, level + 1);
}

void grow_tree(const uint8_t *x, const float *residual, int32_t *rows,
               const int16_t *features, int16_t *columns, uint8_t *thresholds,
               float *leaves, int count, int width, int candidates,
               int depth, int minimum, float ridge) {
    const Tree config = {x, residual, features, columns, thresholds, leaves,
                         width, candidates, depth, minimum, ridge};
    fit_node(&config, rows, count, 0, 0);
}

void add_int_tree(const uint8_t *x, int width, int count, const int16_t *columns,
                  const uint8_t *thresholds, const int16_t *leaves, int32_t *out) {
    for (int k = 0; k < count; ++k) {
        const uint8_t *row = x + (size_t)k * width;
        int node = 0;
        while (columns[node] >= 0) {
            node = node * 2 + 1 + (row[columns[node]] > thresholds[node]);
        }
        out[k * DIMENSIONS] += leaves[node * DIMENSIONS];
        out[k * DIMENSIONS + 1] += leaves[node * DIMENSIONS + 1];
    }
}
