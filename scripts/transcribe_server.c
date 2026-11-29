/*
 * transcribe_server: keeps the Canary speech model loaded and transcribes clips on request.
 *
 * Built against the transcribe.cpp C API by scripts/build_transcribe_server.sh. Loading the model is
 * the slow part (a 3.9 GB file on this Mac), so the voice service starts this once and sends each command
 * as one line on stdin:
 *
 *     <language>\t<path to a 16 kHz mono 16-bit WAV>\n
 *
 * The answer is one line on stdout: "OK <text>" or "ERR <message>". The first line printed is "READY"
 * once the model is loaded. The program exits when stdin closes.
 *
 * Only 16 kHz mono 16-bit PCM WAV files are accepted; the voice service sends those and falls back to
 * transcribe-cli for anything else.
 */
#include "transcribe.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static unsigned int le32(const unsigned char * p) {
    return (unsigned int) p[0] | ((unsigned int) p[1] << 8) | ((unsigned int) p[2] << 16) | ((unsigned int) p[3] << 24);
}

static unsigned int le16(const unsigned char * p) {
    return (unsigned int) p[0] | ((unsigned int) p[1] << 8);
}

/* Reads a 16 kHz mono 16-bit PCM WAV into float samples in [-1, 1). Returns NULL and sets *err on failure. */
static float * load_pcm16_wav(const char * path, int * out_n, const char ** err) {
    FILE * f = fopen(path, "rb");
    if (!f) {
        *err = "cannot open WAV";
        return NULL;
    }
    fseek(f, 0, SEEK_END);
    long size = ftell(f);
    fseek(f, 0, SEEK_SET);
    if (size < 44) {
        fclose(f);
        *err = "WAV too short";
        return NULL;
    }
    unsigned char * buf = (unsigned char *) malloc((size_t) size);
    if (!buf || fread(buf, 1, (size_t) size, f) != (size_t) size) {
        free(buf);
        fclose(f);
        *err = "cannot read WAV";
        return NULL;
    }
    fclose(f);

    int have_fmt = 0;
    const unsigned char * data = NULL;
    unsigned int data_len = 0;
    if (memcmp(buf, "RIFF", 4) != 0 || memcmp(buf + 8, "WAVE", 4) != 0) {
        free(buf);
        *err = "not a WAV file";
        return NULL;
    }
    size_t pos = 12;
    while (pos + 8 <= (size_t) size) {
        unsigned int chunk_len = le32(buf + pos + 4);
        const unsigned char * body = buf + pos + 8;
        if (memcmp(buf + pos, "fmt ", 4) == 0 && pos + 8 + 16 <= (size_t) size) {
            unsigned int format = le16(body), channels = le16(body + 2), rate = le32(body + 4), bits = le16(body + 14);
            if (format != 1 || channels != 1 || rate != 16000 || bits != 16) {
                free(buf);
                *err = "WAV must be 16 kHz mono 16-bit PCM";
                return NULL;
            }
            have_fmt = 1;
        } else if (memcmp(buf + pos, "data", 4) == 0) {
            data = body;
            data_len = chunk_len;
            if (pos + 8 + (size_t) data_len > (size_t) size) {
                data_len = (unsigned int) ((size_t) size - (pos + 8));
            }
            break;
        }
        pos += 8 + (size_t) chunk_len + (chunk_len & 1u);
    }
    if (!have_fmt || !data) {
        free(buf);
        *err = "WAV is missing its format or data chunk";
        return NULL;
    }
    int n = (int) (data_len / 2);
    float * pcm = (float *) malloc((size_t) (n > 0 ? n : 1) * sizeof(float));
    if (!pcm) {
        free(buf);
        *err = "out of memory";
        return NULL;
    }
    for (int i = 0; i < n; ++i) {
        short s = (short) le16(data + 2 * i);
        pcm[i] = (float) s / 32768.0f;
    }
    free(buf);
    *out_n = n;
    return pcm;
}

/* Replaces line breaks so one answer always fits on one line. */
static void flatten(char * text) {
    for (char * p = text; *p; ++p) {
        if (*p == '\n' || *p == '\r' || *p == '\t') {
            *p = ' ';
        }
    }
}

int main(int argc, char ** argv) {
    if (argc != 2) {
        fprintf(stderr, "usage: %s model.gguf\n", argv[0]);
        return 2;
    }
    struct transcribe_session * session = NULL;
    transcribe_status st = transcribe_open(argv[1], NULL, NULL, &session);
    if (st != TRANSCRIBE_OK) {
        fprintf(stderr, "error: transcribe_open: %s\n", transcribe_status_string(st));
        return 1;
    }
    printf("READY\n");
    fflush(stdout);

    char line[4096];
    while (fgets(line, sizeof line, stdin)) {
        size_t len = strlen(line);
        while (len > 0 && (line[len - 1] == '\n' || line[len - 1] == '\r')) {
            line[--len] = '\0';
        }
        char * tab = strchr(line, '\t');
        if (!tab) {
            printf("ERR bad request\n");
            fflush(stdout);
            continue;
        }
        *tab = '\0';
        const char * language = line;
        const char * wav = tab + 1;

        int n = 0;
        const char * err = NULL;
        float * pcm = load_pcm16_wav(wav, &n, &err);
        if (!pcm) {
            printf("ERR %s\n", err);
            fflush(stdout);
            continue;
        }
        struct transcribe_run_params rp;
        transcribe_run_params_init(&rp);
        if (language[0]) {
            rp.language = language;
        }
        st = transcribe_run(session, pcm, n, &rp);
        free(pcm);
        if (st != TRANSCRIBE_OK) {
            printf("ERR transcribe_run: %s\n", transcribe_status_string(st));
            fflush(stdout);
            continue;
        }
        char text[8192];
        strncpy(text, transcribe_full_text(session), sizeof text - 1);
        text[sizeof text - 1] = '\0';
        flatten(text);
        printf("OK %s\n", text);
        fflush(stdout);
    }
    transcribe_close(session);
    return 0;
}
