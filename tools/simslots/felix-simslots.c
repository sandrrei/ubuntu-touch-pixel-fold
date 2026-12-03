// SPDX-License-Identifier: MIT
/*
 * felix-simslots: show and change the SIM slot mapping of an Android radio HAL
 * (AIDL android.hardware.radio.config.IRadioConfig) from a libhybris system.
 *
 * Android's telephony maps the physical SIM slots (SIM tray, eUICC) to the
 * modem's logical slots; on Ubuntu Touch nobody does, so the eSIM may not be
 * reachable on any logical slot (IRadioSim answers SIM_ABSENT).
 *
 *   felix-simslots status          live modems and every physical slot
 *   felix-simslots map P0 P1       logical slot 0 -> physical P0, 1 -> P1 (port 0)
 *   felix-simslots modems N        setNumOfLiveModems(N)
 *
 * It takes over IRadioConfig's response functions: restart oFono afterwards.
 * EIDs and ICCIDs are printed masked.
 */
#include <gbinder.h>
#include <glib.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define DEVICE "/dev/binder"
#define SERVICE "android.hardware.radio.config.IRadioConfig/default"
#define IFACE "android.hardware.radio.config.IRadioConfig"
#define IFACE_RESPONSE "android.hardware.radio.config.IRadioConfigResponse"
#define IFACE_INDICATION "android.hardware.radio.config.IRadioConfigIndication"

#define REQ_GET_NUM_OF_LIVE_MODEMS 2
#define REQ_GET_SIM_SLOTS_STATUS 4
#define REQ_SET_NUM_OF_LIVE_MODEMS 5
#define REQ_SET_RESPONSE_FUNCTIONS 7
#define REQ_SET_SIM_SLOTS_MAPPING 8

#define RESP_GET_NUM_OF_LIVE_MODEMS 2
#define RESP_GET_SIM_SLOTS_STATUS 4
#define RESP_SET_NUM_OF_LIVE_MODEMS 5
#define RESP_SET_SIM_SLOTS_MAPPING 7

struct radio_response_info {
    int32_t type, serial, error;
};

static GBinderClient *client;
static GMainLoop *loop;
static guint wait_code;
static int32_t wait_serial;
static bool got;
static int32_t resp_error;
static int32_t resp_int;
static uint8_t *resp_buf; /* copy of the rest of the response parcel */
static gsize resp_len;

static const char *radio_error(int e) {
    switch (e) {
    case 0: return "NONE";
    case 1: return "RADIO_NOT_AVAILABLE";
    case 2: return "GENERIC_FAILURE";
    case 6: return "REQUEST_NOT_SUPPORTED";
    case 11: return "SIM_ABSENT";
    case 44: return "INVALID_ARGUMENTS";
    case 61: return "INTERNAL_ERR";
    default: return "?";
    }
}

static bool dbg;

static GBinderLocalReply *on_response(GBinderLocalObject *obj, GBinderRemoteRequest *req, guint code, guint flags,
                                      int *status, void *user) {
    GBinderReader r;
    gsize size = 0;
    const struct radio_response_info *info;

    *status = GBINDER_STATUS_OK;
    if (dbg)
        fprintf(stderr, "[dbg] response object: code 0x%x flags 0x%x iface %s\n", code, flags,
                gbinder_remote_request_interface(req) ? gbinder_remote_request_interface(req) : "?");
    if (code != wait_code)
        return NULL;
    gbinder_remote_request_init_reader(req, &r);
    info = gbinder_reader_read_parcelable(&r, &size);
    if (dbg && info)
        fprintf(stderr, "[dbg]   info size %zu type %d serial %d error %d\n", (size_t)size, info->type, info->serial,
                info->error);
    if (!info || size < sizeof(*info) || info->serial != wait_serial)
        return NULL;
    resp_error = info->error;
    if (code == RESP_GET_NUM_OF_LIVE_MODEMS) {
        gbinder_reader_read_int32(&r, &resp_int);
    } else if (code == RESP_GET_SIM_SLOTS_STATUS) {
        /* Copy the raw remainder of the parcel; print_slots() parses it. */
        /* get_data() covers the whole parcel (interface header included):
         * the unread part is its last bytes_remaining() bytes. */
        gsize total = 0, left = gbinder_reader_bytes_remaining(&r);
        const uint8_t *data = gbinder_reader_get_data(&r, &total);
        gsize done = (data && total >= left) ? total - left : 0;
        resp_len = data ? left : 0;
        if (dbg)
            fprintf(stderr, "[dbg]   slot status: %zu bytes from offset %zu of %zu\n", (size_t)left, (size_t)done,
                    (size_t)total);
        g_free(resp_buf);
        resp_buf = g_malloc(resp_len ? resp_len : 1);
        if (resp_len)
            memcpy(resp_buf, data + done, resp_len);
    }
    got = true;
    g_main_loop_quit(loop);
    return NULL;
}

static GBinderLocalReply *on_indication(GBinderLocalObject *obj, GBinderRemoteRequest *req, guint code,
                                        guint flags, int *status, void *user) {
    *status = GBINDER_STATUS_OK;
    if (dbg)
        fprintf(stderr, "[dbg] indication object: code 0x%x\n", code);
    return NULL;
}

static gboolean on_timeout(gpointer d) {
    g_main_loop_quit(loop);
    return G_SOURCE_REMOVE;
}

static int call(guint req_code, guint resp_code, int32_t serial, GBinderLocalRequest *req) {
    guint t;
    wait_code = resp_code;
    wait_serial = serial;
    got = false;
    resp_error = -1;
    {
        int st = gbinder_client_transact_sync_oneway(client, req_code, req);
        if (dbg)
            fprintf(stderr, "[dbg] sent transaction %u (serial %d): status %d\n", req_code, serial, st);
        if (st < 0) {
            fprintf(stderr, "transaction %u failed\n", req_code);
            return -1;
        }
    }
    t = g_timeout_add(5000, on_timeout, NULL);
    g_main_loop_run(loop);
    if (!got) {
        fprintf(stderr, "no response to transaction %u\n", req_code);
        return -1;
    }
    g_source_remove(t);
    return resp_error;
}

/* ---- minimal parser for the raw SimSlotStatus[] parcel data ---- */
struct cur {
    const uint8_t *p;
    size_t n, off;
};

static bool rd32(struct cur *c, int32_t *v) {
    if (c->off + 4 > c->n)
        return false;
    memcpy(v, c->p + c->off, 4);
    c->off += 4;
    return true;
}

/* String16: int32 length (-1 = null), UTF-16 chars + NUL, padded to 4. ASCII only. */
static bool rdstr16(struct cur *c, char *out, size_t outlen) {
    int32_t len;
    size_t bytes, i;
    out[0] = 0;
    if (!rd32(c, &len))
        return false;
    if (len < 0)
        return true;
    bytes = ((size_t)(len + 1) * 2 + 3) & ~(size_t)3;
    if (c->off + bytes > c->n)
        return false;
    for (i = 0; i < (size_t)len && i + 1 < outlen; i++)
        out[i] = (char)c->p[c->off + 2 * i];
    out[i] = 0;
    c->off += bytes;
    return true;
}

static void masked(const char *s, char *out, size_t outlen) {
    size_t l = strlen(s);
    if (l <= 6)
        snprintf(out, outlen, "%s", l ? "****" : "(none)");
    else
        snprintf(out, outlen, "%.4s...%s (%zu digits)", s, s + l - 2, l);
}

static const char *card_state(int s) {
    switch (s) {
    case 0: return "ABSENT";
    case 1: return "PRESENT";
    case 2: return "ERROR";
    case 3: return "RESTRICTED";
    default: return "?";
    }
}

static void print_slots(void) {
    struct cur c = {resp_buf, resp_len, 0};
    int32_t count, i;

    if (!rd32(&c, &count) || count < 0) {
        printf("could not parse the slot list\n");
        return;
    }
    printf("physical slots: %d\n", count);
    for (i = 0; i < count; i++) {
        int32_t present, size, state, nports, j;
        size_t start, end;
        char atr[256], eid[64], m[96];

        if (!rd32(&c, &present) || !present || !rd32(&c, &size))
            break;
        start = c.off - 4;
        end = start + (size_t)size;
        rd32(&c, &state);
        rdstr16(&c, atr, sizeof(atr));
        rdstr16(&c, eid, sizeof(eid));
        masked(eid, m, sizeof(m));
        printf("  physical slot %d: card %s, eUICC %s, EID %s\n", i, card_state(state), *eid ? "yes" : "no", m);
        printf("    ATR %s\n", *atr ? atr : "(none)");
        if (!rd32(&c, &nports))
            break;
        for (j = 0; j < nports; j++) {
            int32_t pp, psize, logical = -1, active = 0;
            size_t pstart;
            char iccid[64], mi[96];
            if (!rd32(&c, &pp) || !pp || !rd32(&c, &psize))
                break;
            pstart = c.off - 4;
            rdstr16(&c, iccid, sizeof(iccid));
            rd32(&c, &logical);
            rd32(&c, &active);
            masked(iccid, mi, sizeof(mi));
            printf("    port %d: %s, logical slot %d, ICCID %s\n", j, active ? "ACTIVE" : "inactive", logical, mi);
            c.off = pstart + (size_t)psize;
        }
        if (c.off + 4 <= end) {
            int32_t mep;
            rd32(&c, &mep);
            printf("    supported MEP mode %d\n", mep);
        }
        c.off = end;
    }
}

int main(int argc, char **argv) {
    GBinderServiceManager *sm;
    GBinderRemoteObject *remote;
    GBinderLocalObject *resp_obj, *ind_obj;
    GBinderLocalRequest *req;
    GBinderWriter w;
    int status = 0, err, ret = 0;
    int32_t serial = 100;
    const char *cmd = argc > 1 ? argv[1] : "status";

    dbg = getenv("FELIX_DEBUG") != NULL;
    loop = g_main_loop_new(NULL, FALSE);
    sm = gbinder_servicemanager_new(DEVICE);
    remote = sm ? gbinder_servicemanager_get_service_sync(sm, SERVICE, &status) : NULL;
    if (!remote) {
        fprintf(stderr, "%s not found\n", SERVICE);
        return 1;
    }
    client = gbinder_client_new(remote, IFACE);
    resp_obj = gbinder_servicemanager_new_local_object(sm, IFACE_RESPONSE, on_response, NULL);
    ind_obj = gbinder_servicemanager_new_local_object(sm, IFACE_INDICATION, on_indication, NULL);
    /* AIDL HALs only call back binders with VINTF stability (as libgbinder-radio does) */
    gbinder_local_object_set_stability(resp_obj, GBINDER_STABILITY_VINTF);
    gbinder_local_object_set_stability(ind_obj, GBINDER_STABILITY_VINTF);

    req = gbinder_client_new_request(client);
    gbinder_local_request_init_writer(req, &w);
    gbinder_writer_append_local_object(&w, resp_obj);
    gbinder_writer_append_local_object(&w, ind_obj);
    status = gbinder_client_transact_sync_oneway(client, REQ_SET_RESPONSE_FUNCTIONS, req);
    gbinder_local_request_unref(req);
    if (dbg)
        fprintf(stderr, "[dbg] service %p, response object %p, indication object %p, setResponseFunctions: %d\n",
                (void *)remote, (void *)resp_obj, (void *)ind_obj, status);

    if (!strcmp(cmd, "status")) {
        req = gbinder_client_new_request(client);
        gbinder_local_request_init_writer(req, &w);
        gbinder_writer_append_int32(&w, ++serial);
        err = call(REQ_GET_NUM_OF_LIVE_MODEMS, RESP_GET_NUM_OF_LIVE_MODEMS, serial, req);
        gbinder_local_request_unref(req);
        if (err == 0)
            printf("live modems: %d\n", resp_int);
        else
            printf("getNumOfLiveModems: error %d %s\n", err, radio_error(err));

        req = gbinder_client_new_request(client);
        gbinder_local_request_init_writer(req, &w);
        gbinder_writer_append_int32(&w, ++serial);
        err = call(REQ_GET_SIM_SLOTS_STATUS, RESP_GET_SIM_SLOTS_STATUS, serial, req);
        gbinder_local_request_unref(req);
        if (err == 0)
            print_slots();
        else {
            printf("getSimSlotsStatus: error %d %s\n", err, radio_error(err));
            ret = 1;
        }
    } else if (!strcmp(cmd, "map") && argc == 4) {
        int32_t p0 = atoi(argv[2]), p1 = atoi(argv[3]);
        req = gbinder_client_new_request(client);
        gbinder_local_request_init_writer(req, &w);
        gbinder_writer_append_int32(&w, ++serial);
        gbinder_writer_append_int32(&w, 2); /* SlotPortMapping[2], index = logical slot */
        gbinder_writer_append_int32(&w, 1); gbinder_writer_append_int32(&w, 12);
        gbinder_writer_append_int32(&w, p0); gbinder_writer_append_int32(&w, 0);
        gbinder_writer_append_int32(&w, 1); gbinder_writer_append_int32(&w, 12);
        gbinder_writer_append_int32(&w, p1); gbinder_writer_append_int32(&w, 0);
        err = call(REQ_SET_SIM_SLOTS_MAPPING, RESP_SET_SIM_SLOTS_MAPPING, serial, req);
        gbinder_local_request_unref(req);
        printf("setSimSlotsMapping(logical 0 -> physical %d, logical 1 -> physical %d): %s\n", p0, p1,
               err == 0 ? "OK" : radio_error(err));
        ret = err != 0;
    } else if (!strcmp(cmd, "modems") && argc == 3) {
        req = gbinder_client_new_request(client);
        gbinder_local_request_init_writer(req, &w);
        gbinder_writer_append_int32(&w, ++serial);
        gbinder_writer_append_int32(&w, atoi(argv[2])); /* byte */
        err = call(REQ_SET_NUM_OF_LIVE_MODEMS, RESP_SET_NUM_OF_LIVE_MODEMS, serial, req);
        gbinder_local_request_unref(req);
        printf("setNumOfLiveModems(%s): %s\n", argv[2], err == 0 ? "OK" : radio_error(err));
        ret = err != 0;
    } else {
        fprintf(stderr, "usage: %s status | map P0 P1 | modems N\n", argv[0]);
        ret = 2;
    }
    printf("(restart oFono now: sudo systemctl restart ofono)\n");
    return ret;
}
