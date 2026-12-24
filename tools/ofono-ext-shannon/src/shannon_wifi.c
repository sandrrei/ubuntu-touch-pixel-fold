#include "shannon_wifi.h"

#include <glib-unix.h>

#include <ofono/log.h>

#include <errno.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <unistd.h>

#define MAX_PAYLOAD 65536

enum { KIND_REQUEST = 1, KIND_RESPONSE = 2, KIND_INDICATION = 3 };

/* Little endian, like the payloads */
typedef struct frame_header {
    guint32 kind;
    guint32 serial;
    gint32 msg;
    gint32 error;
    guint32 length;
} FrameHeader;

typedef struct pending {
    ShannonResponseFunc func;
    void* user_data;
} Pending;

struct shannon_wifi {
    int refs;
    int fd;             /* -1 once freed */
    guint source;
    ShannonIndicationFunc ind;
    ShannonLostFunc lost;
    void* user_data;
    GByteArray* in;
    guint last_serial;
    GHashTable* pending;
};

static void shannon_wifi_unref(ShannonWifi* self)
{
    if (!--self->refs) {
        g_byte_array_free(self->in, TRUE);
        g_hash_table_destroy(self->pending);
        g_free(self);
    }
}

static void shannon_wifi_frame(ShannonWifi* self, const FrameHeader* h,
    const guint8* data)
{
    if (h->kind == KIND_INDICATION) {
        self->ind(h->msg, data, h->length, self->user_data);
    } else if (h->kind == KIND_RESPONSE) {
        gpointer key = GUINT_TO_POINTER(h->serial);
        Pending* p = g_hash_table_lookup(self->pending, key);

        if (p) {
            const Pending copy = *p;

            g_hash_table_remove(self->pending, key);
            copy.func(h->error, copy.user_data);
        }
    }
}

/* FALSE if the stream makes no sense */
static gboolean shannon_wifi_parse(ShannonWifi* self)
{
    while (self->fd >= 0 && self->in->len >= sizeof(FrameHeader)) {
        FrameHeader h;
        guint8* data;

        memcpy(&h, self->in->data, sizeof(h));
        if (h.length > MAX_PAYLOAD || h.kind < KIND_REQUEST ||
            h.kind > KIND_INDICATION) {
            return FALSE;
        }
        if (self->in->len < sizeof(h) + h.length) break;
        data = g_malloc(h.length + 1);
        memcpy(data, self->in->data + sizeof(h), h.length);
        g_byte_array_remove_range(self->in, 0, sizeof(h) + h.length);
        shannon_wifi_frame(self, &h, data);     /* may free self */
        g_free(data);
    }
    return TRUE;
}

static gboolean shannon_wifi_readable(gint fd, GIOCondition cond,
    gpointer user_data)
{
    ShannonWifi* self = user_data;
    guint8 buf[4096];
    const gssize n = recv(fd, buf, sizeof(buf), 0);
    gboolean ok = n > 0 || (n < 0 && (errno == EAGAIN || errno == EINTR));
    gboolean more;

    self->refs++;
    if (n > 0) {
        g_byte_array_append(self->in, buf, n);
        ok = shannon_wifi_parse(self);
    }
    if (!ok && self->fd >= 0) {
        ofono_error("shannon: the Wi-Fi calling service is gone");
        self->source = 0;
        self->lost(self->user_data);            /* frees self */
        shannon_wifi_unref(self);
        return G_SOURCE_REMOVE;
    }
    more = self->fd >= 0;
    shannon_wifi_unref(self);
    return more ? G_SOURCE_CONTINUE : G_SOURCE_REMOVE;
}

ShannonWifi* shannon_wifi_new(const char* path, ShannonIndicationFunc ind,
    ShannonLostFunc lost, void* user_data)
{
    ShannonWifi* self;
    struct sockaddr_un addr;
    const int fd = socket(AF_UNIX, SOCK_STREAM | SOCK_NONBLOCK | SOCK_CLOEXEC,
        0);

    if (fd < 0) return NULL;
    memset(&addr, 0, sizeof(addr));
    addr.sun_family = AF_UNIX;
    g_strlcpy(addr.sun_path, path, sizeof(addr.sun_path));
    if (connect(fd, (struct sockaddr*) &addr, sizeof(addr)) < 0) {
        ofono_error("shannon: %s: %s", path, strerror(errno));
        close(fd);
        return NULL;
    }

    self = g_new0(ShannonWifi, 1);
    self->refs = 1;
    self->fd = fd;
    self->ind = ind;
    self->lost = lost;
    self->user_data = user_data;
    self->in = g_byte_array_new();
    self->pending = g_hash_table_new_full(g_direct_hash, g_direct_equal, NULL,
        g_free);
    self->source = g_unix_fd_add(fd, G_IO_IN | G_IO_HUP | G_IO_ERR,
        shannon_wifi_readable, self);
    return self;
}

void shannon_wifi_free(ShannonWifi* self)
{
    if (!self || self->fd < 0) return;
    if (self->source) g_source_remove(self->source);
    self->source = 0;
    close(self->fd);
    self->fd = -1;
    g_hash_table_remove_all(self->pending);
    shannon_wifi_unref(self);
}

guint shannon_wifi_send(ShannonWifi* self, int msg, GBytes* payload,
    ShannonResponseFunc response, void* user_data)
{
    FrameHeader h = { KIND_REQUEST, 0, msg, 0, 0 };
    gsize len = 0;
    const void* data = g_bytes_get_data(payload, &len);
    GByteArray* out = g_byte_array_new();
    gssize sent;

    if (++self->last_serial > G_MAXINT32) self->last_serial = 1;
    h.serial = self->last_serial;
    h.length = len;
    g_byte_array_append(out, (const guint8*) &h, sizeof(h));
    if (len) g_byte_array_append(out, data, len);
    sent = send(self->fd, out->data, out->len, MSG_NOSIGNAL);
    len = out->len;
    g_byte_array_free(out, TRUE);
    g_bytes_unref(payload);
    if (sent != (gssize) len) {
        ofono_error("shannon: sending msg %d to the Wi-Fi service failed", msg);
        /* The stream may be cut in the middle: ends in shannon_wifi_readable */
        shutdown(self->fd, SHUT_RDWR);
        return 0;
    }
    if (response) {
        Pending* p = g_new(Pending, 1);

        p->func = response;
        p->user_data = user_data;
        g_hash_table_replace(self->pending, GUINT_TO_POINTER(h.serial), p);
    }
    return h.serial;
}

void shannon_wifi_cancel(ShannonWifi* self, guint id)
{
    if (self && id) g_hash_table_remove(self->pending, GUINT_TO_POINTER(id));
}
