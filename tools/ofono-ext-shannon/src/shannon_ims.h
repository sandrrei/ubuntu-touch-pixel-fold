#ifndef SHANNON_IMS_H
#define SHANNON_IMS_H

#include "shannon_client.h"

#include <binder_ext_ims.h>

typedef struct shannon_ims_config {
    const char* modem_path; /* e.g. /ril_0 */
    guint slot;
    const char* flag_file;  /* registration is refused without this file */
    guint step_ms;          /* pause between the start-up messages */
    const char* wifi_file;  /* calls go over Wi-Fi while this file exists */
    const char* wifi_socket;
    const char* wifi_ready; /* made by the service while the operator can be
                             * reached over Wi-Fi; NULL: don't care */
    guint wifi_retry_ms;    /* after a failure over Wi-Fi; 0: default */
} ShannonImsConfig;

/*
 * Receives the call and SMS indications while the stack is running, and
 * SHANNON_RESET when all calls and requests are gone.
 */
#define SHANNON_RESET (-1)
/* ofono asked for the registration to be switched on or off */
#define SHANNON_SWITCHED (-2)

BinderExtIms* shannon_ims_new(const ShannonImsConfig* config);

void shannon_ims_set_listener(BinderExtIms* ims, ShannonIndicationFunc func,
    void* user_data);

/* Like shannon_client_send(); fails if the stack isn't running */
guint shannon_ims_send(BinderExtIms* ims, int msg, GBytes* payload,
    ShannonResponseFunc response, void* user_data);
void shannon_ims_cancel_request(BinderExtIms* ims, guint id);

/* FALSE while the phone isn't on LTE or 5G, nor registered over Wi-Fi */
gboolean shannon_ims_can_call(BinderExtIms* ims);

/* A call failed in an unusual way: register again */
void shannon_ims_suspect(BinderExtIms* ims);

/* Stops the modem's IMS stack. No callbacks after this. */
void shannon_ims_shutdown(BinderExtIms* ims);

#endif
