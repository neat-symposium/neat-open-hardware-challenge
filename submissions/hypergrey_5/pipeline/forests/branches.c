#include <stdint.h>
#include <stddef.h>

/* Five source proxies are reconstructed from the physical dot taps and the
   SNN contribution. The baseline still uses its original fused rounding. */
void branch_state(size_t n, const int64_t *dot, const int64_t *snn,
                  int32_t *whole, int32_t *fast, int32_t *slow, uint8_t *age)
{
    int64_t pole4[8] = {0}, pole7[8] = {0}, dc[8] = {0};
    int64_t trace2[10] = {0}, trace5[10] = {0};
    uint8_t counter[4] = {0};
    for (size_t t = 0; t < n; ++t) {
        for (size_t bank = 0; bank < 5; ++bank) {
            const size_t j = bank * 6;
            if (bank < 4) {
                int seen = t == 0;
                for (size_t k = 0; k < 6 && !seen; ++k)
                    seen = dot[24*t+j+k] != dot[24*(t-1)+j+k];
                if (seen) counter[bank] = 0;
                else if (counter[bank] < 31) ++counter[bank];
                age[4*t+bank] = counter[bank];
            }
            for (size_t axis = 0; axis < 2; ++axis) {
                const size_t out = 2 * bank + axis;
                int64_t value;
                if (bank == 4) {
                    value = snn[2*t+axis];
                } else {
                    pole4[out] += dot[24*t+j+2+axis] - (pole4[out] >> 4);
                    pole7[out] += dot[24*t+j+4+axis] - (pole7[out] >> 7);
                    value = dot[24*t+j+axis] + (pole4[out] >> 2) + (pole7[out] >> 4) - (dc[out] >> 11);
                    dc[out] += value;
                }
                trace2[out] += value - (trace2[out] >> 2);
                trace5[out] += value - (trace5[out] >> 5);
                whole[10*t+out] = (int32_t)value;
                fast[10*t+out] = (int32_t)(trace2[out] >> 2);
                slow[10*t+out] = (int32_t)(trace5[out] >> 5);
            }
        }
    }
}
