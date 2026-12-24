/*
 * Client of felix-vowifid, the Wi-Fi calling service. It speaks the messages
 * of the modem's IMS stack over a Unix socket, so this has the same interface
 * as shannon_client.h.
 */
#ifndef SHANNON_WIFI_H
#define SHANNON_WIFI_H

#include "shannon_client.h"

typedef struct shannon_wifi ShannonWifi;

/* NULL if the service isn't running */
ShannonWifi* shannon_wifi_new(const char* path, ShannonIndicationFunc ind,
    ShannonLostFunc lost, void* user_data);

/* Allowed in any callback. The service ends its registration by itself. */
void shannon_wifi_free(ShannonWifi* wifi);

guint shannon_wifi_send(ShannonWifi* wifi, int msg, GBytes* payload,
    ShannonResponseFunc response, void* user_data);
void shannon_wifi_cancel(ShannonWifi* wifi, guint id);

#endif
