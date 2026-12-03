// SPDX-License-Identifier: MIT
/*
 * APDU driver for Android devices with the AIDL radio HAL
 * (android.hardware.radio.sim.IRadioSim, Android 13+), for libhybris systems
 * such as Ubuntu Touch and Sailfish OS. Same approach as gbinder_hidl, which
 * only speaks the HIDL android.hardware.radio@1.x::IRadio:
 *
 *   setResponseFunctions(response, indication)
 *   iccOpenLogicalChannel(serial, aid, p2)            -> iccOpenLogicalChannelResponse
 *   iccTransmitApduLogicalChannel(serial, SimApdu)    -> iccTransmitApduLogicalChannelResponse
 *   iccCloseLogicalChannel(serial, channel)           -> iccCloseLogicalChannelResponse
 *   (iccCloseLogicalChannelWithSessionInfo on HALs that refuse the old call)
 *
 * The radio HAL accepts one set of response functions per slot, normally
 * registered by the telephony stack (oFono). Taking them over leaves that
 * stack without responses: stop it before running lpac and start it again
 * afterwards.
 *
 * Environment:
 *   LPAC_APDU_GBINDER_AIDL_SLOT    1 or 2 (default: try slot1, then slot2)
 *   LPAC_APDU_GBINDER_AIDL_DEVICE  binder device (default /dev/binder)
 *   LPAC_APDU_GBINDER_AIDL_DEBUG   1 to log APDUs and responses
 */
#include <driver.h>
#include <euicc/euicc.h>
#include <euicc/hexutil.h>
#include <euicc/interface.h>

#include <gbinder.h>
#include <signal.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define AIDL_DEVICE_DEFAULT "/dev/binder"
#define IFACE_SIM "android.hardware.radio.sim.IRadioSim"
#define IFACE_SIM_RESPONSE "android.hardware.radio.sim.IRadioSimResponse"
#define IFACE_SIM_INDICATION "android.hardware.radio.sim.IRadioSimIndication"

/* IRadioSim transaction codes (FIRST_CALL_TRANSACTION + method index) */
#define REQ_ICC_CLOSE_LOGICAL_CHANNEL 13
#define REQ_ICC_OPEN_LOGICAL_CHANNEL 15
#define REQ_ICC_TRANSMIT_APDU_LOGICAL_CHANNEL 17
#define REQ_SET_RESPONSE_FUNCTIONS 28
#define REQ_ICC_CLOSE_LOGICAL_CHANNEL_WITH_SESSION_INFO 37 /* IRadioSim v2 */

/* IRadioSimResponse transaction codes */
#define RESP_ICC_CLOSE_LOGICAL_CHANNEL 14
#define RESP_ICC_OPEN_LOGICAL_CHANNEL 16
#define RESP_ICC_TRANSMIT_APDU_LOGICAL_CHANNEL 18
#define RESP_ICC_CLOSE_LOGICAL_CHANNEL_WITH_SESSION_INFO 36 /* IRadioSimResponse v2 */

/* AIDL meta-transactions the HAL may send to our callback objects */
#define AIDL_GET_INTERFACE_VERSION 0x00ffffff
#define AIDL_GET_INTERFACE_HASH 0x00fffffe

#define RESPONSE_TIMEOUT_MS 10000

struct radio_response_info {
    int32_t type;
    int32_t serial;
    int32_t error;
};

static GBinderServiceManager *sm;
static GBinderRemoteObject *remote;
static GBinderClient *client;
static GBinderLocalObject *response_obj;
static GBinderLocalObject *indication_obj;
static GMainLoop *loop;

static bool debug;
static int32_t next_serial = 1000;
static int last_channel = -1;

/* What the response handler fills in */
static guint wait_code;
static int32_t wait_serial;
static bool got_response;
static int32_t resp_error;
static int32_t resp_channel;
static int32_t resp_sw1, resp_sw2;
static char *resp_data; /* hex string, owned */

static GBinderLocalReply *response_transact(GBinderLocalObject *obj, GBinderRemoteRequest *req, guint code,
                                            guint flags, int *status, void *user_data) {
    GBinderReader reader;
    gsize size = 0;
    const struct radio_response_info *info;

    *status = GBINDER_STATUS_OK;
    if (code == AIDL_GET_INTERFACE_VERSION || code == AIDL_GET_INTERFACE_HASH)
        return NULL;
    if (code != wait_code)
        return NULL; /* acknowledgeRequest and anything we did not ask for */

    gbinder_remote_request_init_reader(req, &reader);
    info = gbinder_reader_read_parcelable(&reader, &size);
    if (!info || size < sizeof(*info)) {
        fprintf(stderr, "gbinder_aidl: malformed RadioResponseInfo (code %u)\n", code);
        return NULL;
    }
    if (info->serial != wait_serial)
        return NULL;

    resp_error = info->error;
    if (resp_error == 0) {
        if (code == RESP_ICC_OPEN_LOGICAL_CHANNEL) {
            gbinder_reader_read_int32(&reader, &resp_channel);
        } else if (code == RESP_ICC_TRANSMIT_APDU_LOGICAL_CHANNEL) {
            /* IccIoResult: non-null flag, size, sw1, sw2, String simResponse */
            int32_t present = 0, psize = 0;
            gbinder_reader_read_int32(&reader, &present);
            if (present) {
                gbinder_reader_read_int32(&reader, &psize);
                gbinder_reader_read_int32(&reader, &resp_sw1);
                gbinder_reader_read_int32(&reader, &resp_sw2);
                g_free(resp_data);
                resp_data = gbinder_reader_read_string16(&reader);
            }
        }
    }
    got_response = true;
    g_main_loop_quit(loop);
    return NULL;
}

static GBinderLocalReply *indication_transact(GBinderLocalObject *obj, GBinderRemoteRequest *req, guint code,
                                              guint flags, int *status, void *user_data) {
    *status = GBINDER_STATUS_OK;
    return NULL;
}

static gboolean response_timeout(gpointer data) {
    g_main_loop_quit(loop);
    return G_SOURCE_REMOVE;
}

/* Send a oneway request and wait for its response. Returns the radio error, or -1 on timeout/failure. */
static int call_and_wait(guint req_code, guint resp_code, int32_t serial, GBinderLocalRequest *req) {
    int status;
    guint timer;

    wait_code = resp_code;
    wait_serial = serial;
    got_response = false;
    resp_error = -1;

    status = gbinder_client_transact_sync_oneway(client, req_code, req);
    if (status < 0) {
        fprintf(stderr, "gbinder_aidl: transaction %u failed: %d\n", req_code, status);
        return -1;
    }
    timer = g_timeout_add(RESPONSE_TIMEOUT_MS, response_timeout, NULL);
    g_main_loop_run(loop);
    if (!got_response) {
        fprintf(stderr, "gbinder_aidl: no response to transaction %u\n", req_code);
        return -1;
    }
    g_source_remove(timer);
    return resp_error;
}

static void disconnect_slot(void) {
    if (response_obj) {
        gbinder_local_object_drop(response_obj);
        response_obj = NULL;
    }
    if (indication_obj) {
        gbinder_local_object_drop(indication_obj);
        indication_obj = NULL;
    }
    gbinder_client_unref(client);
    client = NULL;
    gbinder_remote_object_unref(remote);
    remote = NULL;
    gbinder_servicemanager_unref(sm);
    sm = NULL;
}

static int connect_slot(int slot) {
    const char *dev = getenv("LPAC_APDU_GBINDER_AIDL_DEVICE");
    char name[128];
    int status = 0;
    GBinderLocalRequest *req;
    GBinderWriter writer;

    snprintf(name, sizeof(name), "%s/slot%d", IFACE_SIM, slot);
    if (debug)
        fprintf(stderr, "gbinder_aidl: connecting to %s\n", name);

    sm = gbinder_servicemanager_new(dev && *dev ? dev : AIDL_DEVICE_DEFAULT);
    if (!sm) {
        fprintf(stderr, "gbinder_aidl: no service manager on %s\n", dev && *dev ? dev : AIDL_DEVICE_DEFAULT);
        return -1;
    }
    remote = gbinder_remote_object_ref(gbinder_servicemanager_get_service_sync(sm, name, &status));
    if (!remote) {
        fprintf(stderr, "gbinder_aidl: %s not found\n", name);
        disconnect_slot();
        return -1;
    }
    client = gbinder_client_new(remote, IFACE_SIM);
    response_obj = gbinder_servicemanager_new_local_object(sm, IFACE_SIM_RESPONSE, response_transact, NULL);
    indication_obj = gbinder_servicemanager_new_local_object(sm, IFACE_SIM_INDICATION, indication_transact, NULL);
    if (!client || !response_obj || !indication_obj) {
        disconnect_slot();
        return -1;
    }
    /* AIDL HALs only call back binders with VINTF stability */
    gbinder_local_object_set_stability(response_obj, GBINDER_STABILITY_VINTF);
    gbinder_local_object_set_stability(indication_obj, GBINDER_STABILITY_VINTF);

    req = gbinder_client_new_request(client);
    gbinder_local_request_init_writer(req, &writer);
    gbinder_writer_append_local_object(&writer, response_obj);
    gbinder_writer_append_local_object(&writer, indication_obj);
    status = gbinder_client_transact_sync_oneway(client, REQ_SET_RESPONSE_FUNCTIONS, req);
    gbinder_local_request_unref(req);
    if (status < 0) {
        fprintf(stderr, "gbinder_aidl: setResponseFunctions failed: %d\n", status);
        disconnect_slot();
        return -1;
    }
    return 0;
}

static int open_channel(const uint8_t *aid, uint8_t aid_len) {
    char aid_hex[2 * 32 + 1] = {0};
    GBinderLocalRequest *req;
    GBinderWriter writer;
    int32_t serial = next_serial++;
    int err;

    if (euicc_hexutil_bin2hex(aid_hex, sizeof(aid_hex), aid, aid_len) < 0)
        return -1;

    req = gbinder_client_new_request(client);
    gbinder_local_request_init_writer(req, &writer);
    gbinder_writer_append_int32(&writer, serial);
    gbinder_writer_append_string16(&writer, aid_hex);
    gbinder_writer_append_int32(&writer, 0); /* p2 */
    resp_channel = -1;
    err = call_and_wait(REQ_ICC_OPEN_LOGICAL_CHANNEL, RESP_ICC_OPEN_LOGICAL_CHANNEL, serial, req);
    gbinder_local_request_unref(req);
    if (err != 0) {
        fprintf(stderr, "gbinder_aidl: iccOpenLogicalChannel failed: radio error %d\n", err);
        return -1;
    }
    if (debug)
        fprintf(stderr, "gbinder_aidl: logical channel %d opened\n", resp_channel);
    return resp_channel;
}

static void close_channel(int channel) {
    GBinderLocalRequest *req;
    GBinderWriter writer;
    int32_t serial = next_serial++;
    int err;

    if (!client)
        return;
    req = gbinder_client_new_request(client);
    gbinder_local_request_init_writer(req, &writer);
    gbinder_writer_append_int32(&writer, serial);
    gbinder_writer_append_int32(&writer, channel);
    err = call_and_wait(REQ_ICC_CLOSE_LOGICAL_CHANNEL, RESP_ICC_CLOSE_LOGICAL_CHANNEL, serial, req);
    gbinder_local_request_unref(req);
    if (err == 0)
        return;

    /* IRadioSim v2+: iccCloseLogicalChannelWithSessionInfo(serial, SessionInfo{sessionId, isEs10}) */
    serial = next_serial++;
    req = gbinder_client_new_request(client);
    gbinder_local_request_init_writer(req, &writer);
    gbinder_writer_append_int32(&writer, serial);
    gbinder_writer_append_int32(&writer, 1);  /* non-null parcelable */
    gbinder_writer_append_int32(&writer, 12); /* size: size field + 2 fields */
    gbinder_writer_append_int32(&writer, channel);
    gbinder_writer_append_int32(&writer, 1); /* isEs10 */
    err = call_and_wait(REQ_ICC_CLOSE_LOGICAL_CHANNEL_WITH_SESSION_INFO,
                        RESP_ICC_CLOSE_LOGICAL_CHANNEL_WITH_SESSION_INFO, serial, req);
    gbinder_local_request_unref(req);
    if (err != 0)
        fprintf(stderr, "gbinder_aidl: closing logical channel %d failed: radio error %d\n", channel, err);
}

static void cleanup(void) {
    if (last_channel >= 0) {
        fprintf(stderr, "gbinder_aidl: closing leaked logical channel %d\n", last_channel);
        close_channel(last_channel);
        last_channel = -1;
    }
}

static void sighandler(int sig) { exit(0); /* runs the atexit() cleanup */ }

static int apdu_interface_connect(struct euicc_ctx *ctx) { return 0; }

static void apdu_interface_disconnect(struct euicc_ctx *ctx) {
    cleanup();
    if (client)
        disconnect_slot();
}

static int apdu_interface_logic_channel_open(struct euicc_ctx *ctx, const uint8_t *aid, uint8_t aid_len) {
    const char *env = getenv("LPAC_APDU_GBINDER_AIDL_SLOT");
    int slots[2] = {1, 2}, nslots = 2;
    int i, channel = -1;

    if (env && *env) {
        slots[0] = atoi(env);
        nslots = 1;
    }
    for (i = 0; i < nslots && channel < 0; i++) {
        if (client)
            disconnect_slot();
        if (connect_slot(slots[i]) < 0)
            continue;
        channel = open_channel(aid, aid_len);
        if (channel < 0)
            disconnect_slot();
        else if (debug)
            fprintf(stderr, "gbinder_aidl: using slot%d\n", slots[i]);
    }
    if (channel >= 0)
        last_channel = channel;
    return channel;
}

static void apdu_interface_logic_channel_close(struct euicc_ctx *ctx, uint8_t channel) {
    close_channel(channel);
    if (last_channel == channel)
        last_channel = -1;
}

static int apdu_interface_transmit(struct euicc_ctx *ctx, uint8_t **rx, uint32_t *rx_len, const uint8_t *tx,
                                   uint32_t tx_len) {
    GBinderLocalRequest *req;
    GBinderWriter writer;
    int32_t serial = next_serial++;
    uint32_t data_len = tx_len > 5 ? tx_len - 5 : 0;
    char *tx_hex;
    size_t str_len, str16_size;
    int err;

    if (tx_len < 4 || last_channel < 0)
        return -1;

    tx_hex = calloc(2 * data_len + 1, 1);
    if (!tx_hex)
        return -1;
    if (data_len)
        euicc_hexutil_bin2hex(tx_hex, 2 * data_len + 1, &tx[5], data_len);
    if (debug)
        fprintf(stderr, "gbinder_aidl: APDU %02X %02X %02X %02X %02X %s\n", tx[0], tx[1], tx[2], tx[3],
                tx_len > 4 ? tx[4] : 0, tx_hex);

    /* SimApdu {sessionId, cla, instruction, p1, p2, p3, String data, boolean isEs10 (v2)} */
    str_len = strlen(tx_hex);
    str16_size = 4 + (((str_len + 1) * 2 + 3) & ~(size_t)3);

    req = gbinder_client_new_request(client);
    gbinder_local_request_init_writer(req, &writer);
    gbinder_writer_append_int32(&writer, serial);
    gbinder_writer_append_int32(&writer, 1); /* non-null parcelable */
    gbinder_writer_append_int32(&writer, (int32_t)(4 + 6 * 4 + str16_size + 4));
    gbinder_writer_append_int32(&writer, last_channel);
    gbinder_writer_append_int32(&writer, tx[0]);
    gbinder_writer_append_int32(&writer, tx[1]);
    gbinder_writer_append_int32(&writer, tx[2]);
    gbinder_writer_append_int32(&writer, tx[3]);
    gbinder_writer_append_int32(&writer, tx_len > 4 ? tx[4] : 0);
    gbinder_writer_append_string16(&writer, tx_hex);
    gbinder_writer_append_int32(&writer, 1); /* isEs10: ignored by v1 HALs */
    free(tx_hex);

    resp_sw1 = resp_sw2 = 0;
    err = call_and_wait(REQ_ICC_TRANSMIT_APDU_LOGICAL_CHANNEL, RESP_ICC_TRANSMIT_APDU_LOGICAL_CHANNEL, serial, req);
    gbinder_local_request_unref(req);
    if (err != 0) {
        fprintf(stderr, "gbinder_aidl: iccTransmitApduLogicalChannel failed: radio error %d\n", err);
        return -1;
    }

    str_len = resp_data ? strlen(resp_data) : 0;
    if (debug)
        fprintf(stderr, "gbinder_aidl: response %02X%02X %s\n", resp_sw1 & 0xff, resp_sw2 & 0xff,
                resp_data ? resp_data : "");

    *rx_len = str_len / 2 + 2;
    *rx = calloc(*rx_len, 1);
    if (!*rx)
        return -1;
    if (str_len)
        euicc_hexutil_hex2bin_r(*rx, *rx_len, resp_data, str_len);
    (*rx)[*rx_len - 2] = resp_sw1 & 0xff;
    (*rx)[*rx_len - 1] = resp_sw2 & 0xff;
    g_free(resp_data);
    resp_data = NULL;
    return 0;
}

static int libapduinterface_init(struct euicc_apdu_interface *ifstruct) {
    const char *env = getenv("LPAC_APDU_GBINDER_AIDL_DEBUG");

    debug = env && *env && strcmp(env, "0") != 0;

    ifstruct->connect = apdu_interface_connect;
    ifstruct->disconnect = apdu_interface_disconnect;
    ifstruct->logic_channel_open = apdu_interface_logic_channel_open;
    ifstruct->logic_channel_close = apdu_interface_logic_channel_close;
    ifstruct->transmit = apdu_interface_transmit;

    atexit(cleanup);
    signal(SIGINT, sighandler);
    signal(SIGTERM, sighandler);

    loop = g_main_loop_new(NULL, FALSE);
    return 0;
}

DRIVER_INTERFACE = {
    .type = DRIVER_APDU,
    .name = "gbinder_aidl",
    .init = (int (*)(void *))libapduinterface_init,
    .main = NULL,
    .fini = NULL,
};
