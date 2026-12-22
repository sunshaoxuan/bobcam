// Small ABI boundary for the VCClient 3.0.2 native CPU engine on Intel Macs.
#include <rvcn/rvcn.h>
#ifdef _WIN32
#define API extern "C" __declspec(dllexport)
#else
#define API extern "C" __attribute__((visibility("default")))
#endif

API rvcn_stream *voice_open(const char *model, const char *hubert, const char *rmvpe,
                            int rate, int samples, int *f0, double *delay) {
    rvcn_stream_config cfg;
    rvcn_stream_config_init(&cfg);
    cfg.backend = RVCN_BACKEND_CPU;
    cfg.synth_path = model;
    cfg.hubert_path = hubert;
    cfg.rmvpe_path = rmvpe;
    cfg.in_sample_rate = cfg.out_sample_rate = rate;
    cfg.chunk_sec = double(samples) / rate;
    cfg.context_sec = 0.12;
    cfg.threads = 4;
    rvcn_stream *stream = nullptr;
    if (rvcn_stream_create(&cfg, &stream) != RVCN_OK) return nullptr;
    rvcn_stream_info info{};
    if (rvcn_stream_get_info(stream, &info) != RVCN_OK ||
        info.chunk_in_samples != samples || info.chunk_out_samples != samples) {
        rvcn_stream_destroy(stream);
        return nullptr;
    }
    *f0 = info.has_f0;
    *delay = info.latency_sec;
    return stream;
}

API int voice_process(rvcn_stream *s, const float *input, float *output, int count, float pitch) {
    int32_t written = 0;
    if (rvcn_stream_set_pitch_shift(s, pitch) != RVCN_OK) return -1;
    if (rvcn_stream_process(s, input, count, output, count, &written) != RVCN_OK) return -1;
    return written;
}

API const char *voice_error() { return rvcn_last_error(nullptr); }
API void voice_close(rvcn_stream *s) { rvcn_stream_destroy(s); }
