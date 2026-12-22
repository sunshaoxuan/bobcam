#include "signalsmith-stretch.h"

using Effect = signalsmith::stretch::SignalsmithStretch<float>;

#ifdef _WIN32
#define BOBCAM_EXPORT __declspec(dllexport)
#else
#define BOBCAM_EXPORT __attribute__((visibility("default")))
#endif

extern "C" {
BOBCAM_EXPORT Effect *pitch_create(int rate) {
    auto *effect = new Effect();
    effect->presetDefault(1, rate);
    return effect;
}
BOBCAM_EXPORT int pitch_delay(Effect *effect) {
    return effect->inputLatency() + effect->outputLatency();
}
BOBCAM_EXPORT void pitch_run(Effect *effect, float *in, float *out, int n, float pitch) {
    effect->setTransposeSemitones(pitch);
    effect->process(&in, n, &out, n);
}
BOBCAM_EXPORT void pitch_free(Effect *effect) {
    delete effect;
}
}
