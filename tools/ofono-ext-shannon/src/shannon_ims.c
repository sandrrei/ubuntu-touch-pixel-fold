/*
 * IMS registration for ofono. The sequence is the one Android's ShannonIms
 * uses for its first registration:
 *
 *   IMS context up -> 138 stop -> 45 voice on -> 137 start -> 104 (x2) ->
 *   105 PDN info -> wait for 3012 "registered" -> 48 tell the RIL
 *
 * The stop comes first because a stack left registered (ofono restarted)
 * accepts the start but never reports its state again.
 *
 * Once registered, the extension keeps the registration by itself: it starts
 * again after flight mode, a lost or changed IMS context, a registration that
 * the modem can't recover and a restart of the RIL. The modem alone notices a
 * dead IMS context only minutes later.
 *
 * Wi-Fi: while a file exists (felix-wifi-calling on), the same messages go to
 * felix-vowifid instead of the modem. The operator keeps one registration per
 * phone, so the modem's stack and its IMS context are stopped first. When
 * Wi-Fi fails, the phone goes back to LTE and tries Wi-Fi again later, at once
 * when a second file says that Wi-Fi is back. Without that file LTE is left
 * alone. Nothing changes sides during a call.
 */
#include "shannon_ims.h"
#include "shannon_msg.h"
#include "shannon_pdn.h"
#include "shannon_wifi.h"

#include <binder_ext_ims_impl.h>

#include <ofono/log.h>
#include <ofono/watch.h>

#include <glib-unix.h>

#include <errno.h>
#include <string.h>
#include <sys/inotify.h>
#include <unistd.h>

#define RESPONSE_TIMEOUT_MS     10000
#define REGISTER_TIMEOUT_MS     30000
#define CLOSE_DELAY_MS          3000
#define SHUTDOWN_DELAY_US       300000
#define CHECK_DELAY_MS          2000    /* after a change of a context */
#define SUSPECT_DELAY_MS        1000    /* after a failed call */
#define REGAIN_TIMEOUT_MS       30000   /* for the modem to register again */
#define RETRY_DELAY_MS          5000
#define SWITCH_DELAY_MS         500
#define RETRY_MIN_MS            10000   /* after a failure, then doubled */
#define RETRY_MAX_MS            600000
#define WIFI_REGISTER_TIMEOUT_MS 100000 /* two ePDG addresses, 45 s each */
#define WIFI_CLOSE_TIMEOUT_MS   20000   /* for the service to de-register */
#define WIFI_MODEM_STOP_MS      2000    /* for the modem to de-register */
#define WIFI_RETRY_MS           60000   /* after a failure, then doubled */
#define WIFI_STABLE_US          (300 * G_TIME_SPAN_SECOND)
#define WIFI_BUSY_MS            5000    /* look again after a call */
#define DIAL_US                 (10 * G_TIME_SPAN_SECOND)
#define OFFERING (SHANNON_OFFER_VOICE | SHANNON_OFFER_SMS | \
    SHANNON_OFFER_CELLULAR)

typedef enum stage {
    STAGE_IDLE,         /* stack stopped */
    STAGE_PDN,          /* waiting for the IMS context */
    STAGE_STEPS,        /* sending the start-up messages */
    STAGE_WAIT,         /* waiting for the registration */
    STAGE_RUNNING       /* started; may lose and regain the registration */
} STAGE;

typedef struct step {
    int msg;
    GBytes* payload;    /* NULL once sent */
    gboolean may_fail;
} Step;

typedef struct shannon_ims {
    GObject parent;
    char* modem_path;
    char* flag_file;
    guint slot;
    guint step_ms;

    ShannonIndicationFunc listener;
    void* listener_data;

    BINDER_EXT_IMS_STATE state;
    STAGE stage;
    ShannonPdn* pdn;
    ShannonClient* client;
    ShannonPdnInfo pdn_info;
    GArray* steps;
    guint step;
    guint request_id;
    guint timer;
    guint close_timer;

    /* Keeping the registration */
    struct ofono_watch* watch;
    gulong watch_ids[2];
    ShannonPdnWatch* pdn_watch;
    gboolean wanted;        /* switched on */
    gboolean allowed;       /* by the switch, even without the flag file */
    ShannonPdn* check;
    guint check_timer;
    guint regain_timer;
    guint retry_timer;
    guint retry_ms;

    /* Wi-Fi */
    char* wifi_file;
    char* wifi_socket;
    char* wifi_ready_file;
    int inotify_fd;
    guint inotify_source;
    ShannonWifi* wifi;
    guint wifi_closing;     /* timer; the service is cleaning up */
    gboolean start_pending; /* start when it has finished */
    gboolean via_wifi;      /* the current stage is about Wi-Fi */
    gboolean wifi_on;       /* the file exists */
    gboolean wifi_ready;    /* the other one too */
    gboolean lte_wanted;    /* what "wanted" is without Wi-Fi */
    guint wifi_timer;
    guint wifi_retry_min;
    guint wifi_retry_ms;
    gint64 wifi_not_before;
    gint64 wifi_since;      /* registered since */
    guint calls;            /* bit mask of the ids */
    gint64 dialed;

    /* The set_registration call in progress */
    guint last_op_id;
    guint op_id;
    guint op_done_source;
    BINDER_EXT_IMS_RESULT op_result;
    BinderExtImsResultFunc op_complete;
    GDestroyNotify op_destroy;
    void* op_data;
} ShannonIms;

typedef GObjectClass ShannonImsClass;

GType shannon_ims_get_type(void);
static void shannon_ims_iface_init(BinderExtImsInterface* iface);

G_DEFINE_TYPE_WITH_CODE(ShannonIms, shannon_ims, G_TYPE_OBJECT,
G_IMPLEMENT_INTERFACE(BINDER_EXT_TYPE_IMS, shannon_ims_iface_init))

#define THIS(obj) G_TYPE_CHECK_INSTANCE_CAST(obj, shannon_ims_get_type(), \
    ShannonIms)

enum { SIGNAL_STATE, SIGNAL_COUNT };
static guint shannon_ims_signals[SIGNAL_COUNT];

static void shannon_ims_next_step(ShannonIms* self);
static void shannon_ims_schedule_retry(ShannonIms* self, guint ms);
static void shannon_ims_pdn_ready(const ShannonPdnInfo* info, void* user_data);
static void shannon_ims_begin(ShannonIms* self);
static void shannon_ims_wifi_arm(ShannonIms* self, guint ms);

/*==========================================================================*
 * The operation
 *==========================================================================*/

static void shannon_ims_op_clear(ShannonIms* self)
{
    const GDestroyNotify destroy = self->op_destroy;
    void* data = self->op_data;

    if (self->op_done_source) {
        g_source_remove(self->op_done_source);
        self->op_done_source = 0;
    }
    self->op_id = 0;
    self->op_complete = NULL;
    self->op_destroy = NULL;
    self->op_data = NULL;
    if (destroy) destroy(data);
}

static gboolean shannon_ims_op_done_cb(gpointer user_data)
{
    ShannonIms* self = THIS(user_data);

    g_object_ref(self);
    self->op_done_source = 0;
    if (self->op_complete) {
        const BinderExtImsResultFunc complete = self->op_complete;

        self->op_complete = NULL;
        complete(BINDER_EXT_IMS(self), self->op_result, self->op_data);
    }
    shannon_ims_op_clear(self);
    g_object_unref(self);
    return G_SOURCE_REMOVE;
}

/* The callback is always invoked from the main loop */
static void shannon_ims_op_done(ShannonIms* self, BINDER_EXT_IMS_RESULT result)
{
    if (self->op_id && !self->op_done_source) {
        self->op_result = result;
        self->op_done_source = g_idle_add(shannon_ims_op_done_cb, self);
    }
}

/*==========================================================================*
 * State
 *==========================================================================*/

static void shannon_ims_set_state(ShannonIms* self, BINDER_EXT_IMS_STATE state)
{
    if (self->state != state) {
        self->state = state;
        g_signal_emit(self, shannon_ims_signals[SIGNAL_STATE], 0);
    }
}

static void shannon_ims_notify(ShannonIms* self, int msg, const guint8* data,
    gsize len)
{
    if (msg == SHANNON_RESET) {
        self->calls = 0;
        self->dialed = 0;
    }
    if (self->listener) self->listener(msg, data, len, self->listener_data);
}

static void shannon_ims_clear_timer(guint* timer)
{
    if (*timer) {
        g_source_remove(*timer);
        *timer = 0;
    }
}

static void shannon_ims_cancel_work(ShannonIms* self)
{
    guint i;

    shannon_ims_clear_timer(&self->check_timer);
    shannon_ims_clear_timer(&self->regain_timer);
    shannon_ims_clear_timer(&self->retry_timer);
    shannon_pdn_cancel(self->check);
    self->check = NULL;

    if (self->timer) {
        g_source_remove(self->timer);
        self->timer = 0;
    }
    shannon_pdn_cancel(self->pdn);
    self->pdn = NULL;
    if (self->via_wifi) {
        shannon_wifi_cancel(self->wifi, self->request_id);
    } else {
        shannon_client_cancel(self->client, self->request_id);
    }
    self->request_id = 0;
    self->start_pending = FALSE;
    for (i = 0; i < self->steps->len; i++) {
        GBytes* payload = g_array_index(self->steps, Step, i).payload;

        if (payload) g_bytes_unref(payload);
    }
    g_array_set_size(self->steps, 0);
    self->step = 0;
}

static void shannon_ims_close(ShannonIms* self)
{
    if (self->close_timer) {
        g_source_remove(self->close_timer);
        self->close_timer = 0;
    }
    shannon_client_free(self->client);
    self->client = NULL;
}

static gboolean shannon_ims_close_cb(gpointer user_data)
{
    ShannonIms* self = THIS(user_data);

    self->close_timer = 0;
    shannon_ims_close(self);
    return G_SOURCE_REMOVE;
}

static void shannon_ims_wifi_close(ShannonIms* self)
{
    shannon_ims_clear_timer(&self->wifi_closing);
    shannon_wifi_free(self->wifi);
    self->wifi = NULL;
    if (self->start_pending) {
        self->start_pending = FALSE;
        shannon_ims_begin(self);
    }
}

static void shannon_ims_wifi_stopped(int error, void* user_data)
{
    shannon_ims_wifi_close(THIS(user_data));
}

static gboolean shannon_ims_wifi_close_timeout(gpointer user_data)
{
    ShannonIms* self = THIS(user_data);

    ofono_warn("shannon: the Wi-Fi calling service doesn't stop");
    self->wifi_closing = 0;
    shannon_ims_wifi_close(self);
    return G_SOURCE_REMOVE;
}

/* The service answers when it has de-registered and closed its tunnel */
static void shannon_ims_wifi_stop(ShannonIms* self)
{
    if (self->wifi && !self->wifi_closing) {
        if (shannon_wifi_send(self->wifi, SHANNON_REQ_STACK_STOP,
            shannon_msg_stack(self->slot), shannon_ims_wifi_stopped, self)) {
            self->wifi_closing = g_timeout_add(WIFI_CLOSE_TIMEOUT_MS,
                shannon_ims_wifi_close_timeout, self);
        } else {
            shannon_wifi_free(self->wifi);
            self->wifi = NULL;
        }
    }
}

/*
 * Sent without waiting; the modem handles them in order. The connection is
 * closed a bit later: an idle client would still be woken up by the RIL.
 */
static void shannon_ims_stop_stack(ShannonIms* self)
{
    shannon_ims_cancel_work(self);
    if (self->via_wifi) {
        const gboolean started = self->stage > STAGE_PDN;

        shannon_ims_wifi_stop(self);
        self->stage = STAGE_IDLE;
        if (started) shannon_ims_notify(self, SHANNON_RESET, NULL, 0);
        return;
    }
    if (self->client && !self->close_timer) {
        self->close_timer = g_timeout_add(CLOSE_DELAY_MS,
            shannon_ims_close_cb, self);
    }
    if (self->client && self->stage > STAGE_PDN) {
        shannon_client_send(self->client, SHANNON_REQ_SET_IMS_REG_STATE,
            shannon_msg_reg_state(FALSE), NULL, NULL);
        shannon_client_send(self->client, SHANNON_REQ_STACK_STOP,
            shannon_msg_stack(self->slot), NULL, NULL);
        shannon_client_send(self->client, SHANNON_REQ_SET_VOICE_OPERATION,
            shannon_msg_voice_operation(FALSE), NULL, NULL);
        self->stage = STAGE_IDLE;
        shannon_ims_notify(self, SHANNON_RESET, NULL, 0);
    }
    self->stage = STAGE_IDLE;
}

/* LTE for a while */
static void shannon_ims_wifi_failed(ShannonIms* self)
{
    const gint64 now = g_get_monotonic_time();

    if (self->wifi_since && now - self->wifi_since > WIFI_STABLE_US) {
        self->wifi_retry_ms = self->wifi_retry_min;
    }
    self->wifi_since = 0;
    self->wifi_not_before = now + self->wifi_retry_ms * (gint64) 1000;
    shannon_ims_wifi_arm(self, self->wifi_retry_ms);
    self->wifi_retry_ms = MIN(self->wifi_retry_ms * 2, RETRY_MAX_MS);
}

static void shannon_ims_fail(ShannonIms* self, const char* why)
{
    ofono_error("shannon: IMS registration%s failed: %s",
        self->via_wifi ? " over Wi-Fi" : "", why);
    shannon_ims_stop_stack(self);
    shannon_ims_op_done(self, BINDER_EXT_IMS_RESULT_ERROR);
    if (self->via_wifi) {
        shannon_ims_wifi_failed(self);
        shannon_ims_schedule_retry(self, SWITCH_DELAY_MS);
    } else {
        shannon_ims_schedule_retry(self, self->retry_ms);
        self->retry_ms = MIN(self->retry_ms * 2, RETRY_MAX_MS);
    }
    shannon_ims_set_state(self, BINDER_EXT_IMS_STATE_NOT_REGISTERED);
}

static gboolean shannon_ims_timeout(gpointer user_data)
{
    ShannonIms* self = THIS(user_data);

    self->timer = 0;
    shannon_ims_fail(self, "timeout");
    return G_SOURCE_REMOVE;
}

static void shannon_ims_set_timeout(ShannonIms* self, guint ms, GSourceFunc fn)
{
    if (self->timer) g_source_remove(self->timer);
    self->timer = g_timeout_add(ms, fn, self);
}

/*==========================================================================*
 * Keeping the registration
 *==========================================================================*/

/* ofono runs as the radio user and can't create the flag file itself */
static gboolean shannon_ims_permitted(ShannonIms* self)
{
    return !self->flag_file || self->allowed || !access(self->flag_file, F_OK);
}

static gboolean shannon_ims_radio_ok(ShannonIms* self)
{
    return self->watch->online &&
        self->watch->reg_tech >= OFONO_ACCESS_TECHNOLOGY_EUTRAN;
}

static gboolean shannon_ims_use_wifi(ShannonIms* self)
{
    return self->wifi_on && self->wifi_ready &&
        g_get_monotonic_time() >= self->wifi_not_before;
}

static gboolean shannon_ims_can_start(ShannonIms* self)
{
    return shannon_ims_radio_ok(self) ||
        (self->watch->online && shannon_ims_use_wifi(self));
}

static gboolean shannon_ims_busy(ShannonIms* self)
{
    return self->calls || (self->dialed &&
        g_get_monotonic_time() - self->dialed < DIAL_US);
}

static void shannon_ims_lost(ShannonIms* self, const char* why)
{
    ofono_warn("shannon: IMS registration%s lost: %s",
        self->via_wifi ? " over Wi-Fi" : "", why);
    shannon_ims_stop_stack(self);
    if (self->via_wifi) {
        shannon_ims_wifi_failed(self);
        shannon_ims_schedule_retry(self, SWITCH_DELAY_MS);
    } else {
        shannon_ims_schedule_retry(self, RETRY_DELAY_MS);
    }
    shannon_ims_set_state(self, BINDER_EXT_IMS_STATE_NOT_REGISTERED);
}

static void shannon_ims_check_done(const ShannonPdnInfo* info, void* user_data)
{
    ShannonIms* self = THIS(user_data);

    self->check = NULL;
    if (!info) {
        shannon_ims_lost(self, "IMS context down");
    } else if (!shannon_pdn_same_address(info, &self->pdn_info)) {
        shannon_ims_lost(self, "new IP address");
    }
}

static gboolean shannon_ims_check_cb(gpointer user_data)
{
    ShannonIms* self = THIS(user_data);

    self->check_timer = 0;
    shannon_pdn_cancel(self->check);
    self->check = shannon_pdn_query(self->modem_path, shannon_ims_check_done,
        self);
    return G_SOURCE_REMOVE;
}

static gboolean shannon_ims_suspect_cb(gpointer user_data)
{
    ShannonIms* self = THIS(user_data);

    self->check_timer = 0;
    shannon_ims_lost(self, "a call failed");
    return G_SOURCE_REMOVE;
}

static gboolean shannon_ims_regain_cb(gpointer user_data)
{
    ShannonIms* self = THIS(user_data);

    self->regain_timer = 0;
    shannon_ims_lost(self, "not regained by the modem");
    return G_SOURCE_REMOVE;
}

static void shannon_ims_context_changed(void* user_data)
{
    ShannonIms* self = THIS(user_data);

    if (self->stage == STAGE_RUNNING && !self->via_wifi) {
        shannon_ims_clear_timer(&self->check_timer);
        self->check_timer = g_timeout_add(CHECK_DELAY_MS,
            shannon_ims_check_cb, self);
    }
}

/* Flight mode, or a change between 2G, LTE, ... */
static void shannon_ims_radio_changed(struct ofono_watch* watch,
    void* user_data)
{
    ShannonIms* self = THIS(user_data);

    if (!self->wanted) return;
    if (!watch->online) {
        if (self->stage != STAGE_IDLE) shannon_ims_lost(self, "radio off");
    } else if (shannon_ims_can_start(self)) {
        if (self->stage == STAGE_IDLE) {
            self->retry_ms = RETRY_MIN_MS;
            shannon_ims_schedule_retry(self, RETRY_DELAY_MS);
        } else {
            shannon_ims_context_changed(self);
        }
    }
}

static void shannon_ims_wifi_ready(const ShannonPdnInfo* info, void* user_data);

static gboolean shannon_ims_wifi_begin(gpointer user_data)
{
    ShannonIms* self = THIS(user_data);

    self->timer = 0;
    self->pdn = shannon_pdn_deactivate(self->modem_path,
        shannon_ims_wifi_ready, self);
    return G_SOURCE_REMOVE;
}

/* The other side has been stopped */
static void shannon_ims_begin(ShannonIms* self)
{
    if (!self->via_wifi) {
        self->pdn = shannon_pdn_activate(self->modem_path,
            shannon_ims_pdn_ready, self);
    } else if (self->client) {
        shannon_ims_set_timeout(self, WIFI_MODEM_STOP_MS,
            shannon_ims_wifi_begin);
    } else {
        shannon_ims_wifi_begin(self);
    }
}

static void shannon_ims_start(ShannonIms* self)
{
    shannon_ims_stop_stack(self);
    self->via_wifi = shannon_ims_use_wifi(self);
    self->stage = STAGE_PDN;
    if (self->wifi_closing) {
        self->start_pending = TRUE;
    } else {
        shannon_ims_begin(self);
    }
    shannon_ims_set_state(self, BINDER_EXT_IMS_STATE_REGISTERING);
}

static gboolean shannon_ims_retry_cb(gpointer user_data)
{
    ShannonIms* self = THIS(user_data);

    self->retry_timer = 0;
    if (self->watch->online && shannon_ims_use_wifi(self)) {
        ofono_info("shannon: registering over Wi-Fi");
        shannon_ims_start(self);
    } else if (self->wifi_on && !(self->lte_wanted &&
        shannon_ims_permitted(self))) {
        ofono_info("shannon: VoLTE is off, waiting for Wi-Fi");
    } else if (!shannon_ims_permitted(self)) {
        ofono_info("shannon: no %s, staying off", self->flag_file);
        self->wanted = FALSE;
    } else if (shannon_ims_radio_ok(self)) {
        ofono_info("shannon: registering again");
        shannon_ims_start(self);
    } else {
        /* shannon_ims_radio_changed() takes over */
        ofono_info("shannon: waiting for LTE or 5G (online %d, technology %d)",
            self->watch->online, self->watch->reg_tech);
    }
    return G_SOURCE_REMOVE;
}

static void shannon_ims_schedule_retry(ShannonIms* self, guint ms)
{
    shannon_ims_clear_timer(&self->retry_timer);
    if (self->wanted) {
        self->retry_timer = g_timeout_add(ms, shannon_ims_retry_cb, self);
    }
}

/* Between LTE and Wi-Fi, never during a call */
static void shannon_ims_wifi_apply(ShannonIms* self)
{
    shannon_ims_clear_timer(&self->wifi_timer);
    if (self->wifi_on ? (self->via_wifi && self->stage != STAGE_IDLE) :
        !self->via_wifi) {
        return;
    }
    if (shannon_ims_busy(self)) {
        shannon_ims_wifi_arm(self, WIFI_BUSY_MS);
    } else if (self->wifi_on) {
        const gint64 wait = self->wifi_not_before - g_get_monotonic_time();

        if (!self->wifi_ready) {
            /* shannon_ims_wifi_file_event() takes over */
            ofono_info("shannon: waiting for Wi-Fi");
            return;
        }
        if (wait > 0) {
            shannon_ims_wifi_arm(self, wait / 1000 + 1);
            return;
        }
        self->wanted = TRUE;
        shannon_ims_notify(self, SHANNON_SWITCHED, NULL, 0);
        if (self->watch->online) {
            ofono_info("shannon: going to Wi-Fi");
            shannon_ims_start(self);
        }   /* else shannon_ims_radio_changed() takes over */
    } else {
        ofono_info("shannon: leaving Wi-Fi");
        shannon_ims_stop_stack(self);
        self->via_wifi = FALSE;
        self->wanted = self->lte_wanted && shannon_ims_permitted(self);
        shannon_ims_notify(self, SHANNON_SWITCHED, NULL, 0);
        shannon_ims_op_done(self, BINDER_EXT_IMS_RESULT_ERROR);
        shannon_ims_schedule_retry(self, SWITCH_DELAY_MS);
        shannon_ims_set_state(self, BINDER_EXT_IMS_STATE_NOT_REGISTERED);
    }
}

static gboolean shannon_ims_wifi_timer_cb(gpointer user_data)
{
    ShannonIms* self = THIS(user_data);

    self->wifi_timer = 0;
    shannon_ims_wifi_apply(self);
    return G_SOURCE_REMOVE;
}

static void shannon_ims_wifi_arm(ShannonIms* self, guint ms)
{
    shannon_ims_clear_timer(&self->wifi_timer);
    self->wifi_timer = g_timeout_add(ms, shannon_ims_wifi_timer_cb, self);
}

static gboolean shannon_ims_wifi_is_ready(ShannonIms* self)
{
    return !self->wifi_ready_file || !access(self->wifi_ready_file, F_OK);
}

static gboolean shannon_ims_wifi_file_event(gint fd, GIOCondition cond,
    gpointer user_data)
{
    ShannonIms* self = THIS(user_data);
    char buf[4096];
    gboolean on, ready;

    while (read(fd, buf, sizeof(buf)) > 0);
    on = !access(self->wifi_file, F_OK);
    if (on != self->wifi_on) {
        ofono_info("shannon: Wi-Fi calling switched %s", on ? "on" : "off");
        self->wifi_on = on;
        self->wifi_not_before = 0;
        self->wifi_retry_ms = self->wifi_retry_min;
        shannon_ims_wifi_arm(self, SWITCH_DELAY_MS);
    }
    ready = shannon_ims_wifi_is_ready(self);
    if (ready != self->wifi_ready) {
        self->wifi_ready = ready;
        if (ready && self->wifi_on) {
            ofono_info("shannon: Wi-Fi is back");
            self->wifi_not_before = 0;
            self->wifi_retry_ms = self->wifi_retry_min;
            shannon_ims_wifi_arm(self, SWITCH_DELAY_MS);
        }
    }
    return G_SOURCE_CONTINUE;
}

static void shannon_ims_wifi_watch(ShannonIms* self)
{
    char* dir = g_path_get_dirname(self->wifi_file);

    self->inotify_fd = inotify_init1(IN_NONBLOCK | IN_CLOEXEC);
    if (self->inotify_fd >= 0 && inotify_add_watch(self->inotify_fd, dir,
        IN_CREATE | IN_DELETE | IN_MOVED_TO | IN_MOVED_FROM) >= 0) {
        self->inotify_source = g_unix_fd_add(self->inotify_fd, G_IO_IN,
            shannon_ims_wifi_file_event, self);
        self->wifi_on = !access(self->wifi_file, F_OK);
        self->wifi_ready = shannon_ims_wifi_is_ready(self);
        if (self->wifi_on) shannon_ims_wifi_arm(self, RETRY_DELAY_MS);
    } else {
        ofono_warn("shannon: can't watch %s (%s), no Wi-Fi calling", dir,
            strerror(errno));
    }
    g_free(dir);
}

/*
 * The switch in the settings. ofono doesn't tell the extension when it is
 * switched off while not registered, and its own attempt to register is
 * refused while the flag file doesn't exist.
 */
static void shannon_ims_switched(gboolean on, void* user_data)
{
    ShannonIms* self = THIS(user_data);

    ofono_info("shannon: VoLTE switched %s", on ? "on" : "off");
    self->lte_wanted = on;
    if (on) {
        self->allowed = TRUE;
        self->wanted = TRUE;
        if (self->stage == STAGE_IDLE) {
            self->retry_ms = RETRY_MIN_MS;
            shannon_ims_notify(self, SHANNON_SWITCHED, NULL, 0);
            shannon_ims_schedule_retry(self, SWITCH_DELAY_MS);
        }
    } else if (self->wifi_on && self->via_wifi) {
        self->allowed = FALSE;      /* the switch is only about LTE */
    } else {
        self->allowed = FALSE;
        self->wanted = self->wifi_on;
        shannon_ims_stop_stack(self);
        shannon_ims_op_done(self, BINDER_EXT_IMS_RESULT_ERROR);
        shannon_ims_set_state(self, BINDER_EXT_IMS_STATE_NOT_REGISTERED);
    }
}

/*==========================================================================*
 * Modem events
 *==========================================================================*/

static void shannon_ims_registration(ShannonIms* self,
    const ShannonRegistration* reg)
{
    const gboolean on = (reg->state == SHANNON_REG_REGISTERED);

    ofono_info("shannon: IMS registration%s state %u, feature %u, status %u",
        self->via_wifi ? " over Wi-Fi" : "", reg->state, reg->feature,
        reg->status);

    /* Reports caused by the initial stop are not interesting */
    if (self->stage < STAGE_WAIT) return;

    if (on) {
        self->wanted = TRUE;
        self->retry_ms = RETRY_MIN_MS;
        if (self->via_wifi) {
            if (!self->wifi_since) self->wifi_since = g_get_monotonic_time();
        } else {
            self->lte_wanted = TRUE;
        }
        shannon_ims_clear_timer(&self->regain_timer);
        if (self->stage == STAGE_WAIT) {
            g_source_remove(self->timer);
            self->timer = 0;
            self->stage = STAGE_RUNNING;
            shannon_ims_op_done(self, BINDER_EXT_IMS_RESULT_OK);
        }
        if (self->state != BINDER_EXT_IMS_STATE_REGISTERED &&
            !self->via_wifi) {
            shannon_client_send(self->client, SHANNON_REQ_SET_IMS_REG_STATE,
                shannon_msg_reg_state(TRUE), NULL, NULL);
        }
        shannon_ims_set_state(self, BINDER_EXT_IMS_STATE_REGISTERED);
    } else if (self->stage == STAGE_WAIT) {
        if (reg->status || self->via_wifi) shannon_ims_fail(self, "refused");
    } else if (self->via_wifi) {
        shannon_ims_lost(self, "reported by the service");
    } else if (self->state == BINDER_EXT_IMS_STATE_REGISTERED) {
        shannon_client_send(self->client, SHANNON_REQ_SET_IMS_REG_STATE,
            shannon_msg_reg_state(FALSE), NULL, NULL);
        shannon_ims_clear_timer(&self->regain_timer);
        self->regain_timer = g_timeout_add(REGAIN_TIMEOUT_MS,
            shannon_ims_regain_cb, self);
        shannon_ims_set_state(self, BINDER_EXT_IMS_STATE_NOT_REGISTERED);
    }
}

/* Which calls exist */
static void shannon_ims_count(ShannonIms* self, int msg, const guint8* data,
    gsize len)
{
    ShannonCallStatus status;
    char* number = NULL;
    guint id;

    if (msg == SHANNON_IND_CALL_RING &&
        shannon_msg_parse_ring(data, len, &id, &number)) {
        self->calls |= 1u << (id & 31);
        g_free(number);
    } else if (msg == SHANNON_IND_CALL_STATUS &&
        shannon_msg_parse_call_status(data, len, &status)) {
        self->dialed = 0;
        if (status.state == SHANNON_CALL_RELEASED) {
            self->calls &= ~(1u << (status.id & 31));
        } else {
            self->calls |= 1u << (status.id & 31);
        }
    }
}

static void shannon_ims_event(ShannonIms* self, int msg, const guint8* data,
    gsize len)
{
    ShannonRegistration reg;

    switch (msg) {
    case SHANNON_IND_REGISTRATION:
        if (shannon_msg_parse_registration(data, len, &reg)) {
            g_object_ref(self);
            shannon_ims_registration(self, &reg);
            g_object_unref(self);
        }
        break;
    case SHANNON_IND_RINGBACK:
    case SHANNON_IND_CALL_RING:
    case SHANNON_IND_CALL_STATUS:
    case SHANNON_IND_NEW_SMS:
    case SHANNON_IND_SMS_REPORT:
    case SHANNON_IND_VOICE_QUALITY:
    case SHANNON_IND_CODEC:
        if (self->stage == STAGE_RUNNING) {
            g_object_ref(self);
            shannon_ims_count(self, msg, data, len);
            shannon_ims_notify(self, msg, data, len);
            g_object_unref(self);
        }
        break;
    }
}

static void shannon_ims_indication(int msg, const guint8* data, gsize len,
    void* user_data)
{
    ShannonIms* self = THIS(user_data);

    if (!self->via_wifi) shannon_ims_event(self, msg, data, len);
}

static void shannon_ims_wifi_indication(int msg, const guint8* data, gsize len,
    void* user_data)
{
    ShannonIms* self = THIS(user_data);

    if (self->via_wifi && !self->wifi_closing) {
        shannon_ims_event(self, msg, data, len);
    }
}

/* The service has ended or crashed */
static void shannon_ims_wifi_lost(void* user_data)
{
    ShannonIms* self = THIS(user_data);

    g_object_ref(self);
    if (self->wifi_closing) {
        shannon_ims_wifi_close(self);
    } else {
        shannon_wifi_free(self->wifi);
        self->wifi = NULL;
        self->request_id = 0;
        shannon_ims_op_done(self, BINDER_EXT_IMS_RESULT_ERROR);
        shannon_ims_lost(self, "service gone");
    }
    g_object_unref(self);
}

static void shannon_ims_client_lost(void* user_data)
{
    ShannonIms* self = THIS(user_data);

    if (self->via_wifi) {
        shannon_ims_close(self);
        return;
    }
    g_object_ref(self);
    shannon_ims_cancel_work(self);
    self->stage = STAGE_IDLE;
    shannon_ims_notify(self, SHANNON_RESET, NULL, 0);
    shannon_ims_close(self);
    shannon_ims_op_done(self, BINDER_EXT_IMS_RESULT_ERROR);
    shannon_ims_schedule_retry(self, RETRY_MIN_MS);
    shannon_ims_set_state(self, BINDER_EXT_IMS_STATE_NOT_REGISTERED);
    g_object_unref(self);
}

/*==========================================================================*
 * Start-up sequence
 *==========================================================================*/

static void shannon_ims_add_step(ShannonIms* self, int msg, GBytes* payload,
    gboolean may_fail)
{
    const Step step = { msg, payload, may_fail };

    g_array_append_val(self->steps, step);
}

static gboolean shannon_ims_step_timer(gpointer user_data)
{
    ShannonIms* self = THIS(user_data);

    self->timer = 0;
    shannon_ims_next_step(self);
    return G_SOURCE_REMOVE;
}

static void shannon_ims_step_done(int error, void* user_data)
{
    ShannonIms* self = THIS(user_data);
    const Step* step = &g_array_index(self->steps, Step, self->step);

    self->request_id = 0;
    if (error && !step->may_fail) {
        char* why = g_strdup_printf("msg %d, error %d", step->msg, error);

        shannon_ims_fail(self, why);
        g_free(why);
        return;
    }

    if (++self->step < self->steps->len) {
        shannon_ims_set_timeout(self, self->step_ms, shannon_ims_step_timer);
    }
    /* After the last one, shannon_ims_registration() takes over */
}

static void shannon_ims_next_step(ShannonIms* self)
{
    Step* step = &g_array_index(self->steps, Step, self->step);
    GBytes* payload = step->payload;

    step->payload = NULL;
    if (self->step + 1 == self->steps->len) {
        /* The registration can be reported right with the last response */
        self->stage = STAGE_WAIT;
        shannon_ims_set_timeout(self, self->via_wifi ?
            WIFI_REGISTER_TIMEOUT_MS : REGISTER_TIMEOUT_MS,
            shannon_ims_timeout);
    } else {
        shannon_ims_set_timeout(self, RESPONSE_TIMEOUT_MS,
            shannon_ims_timeout);
    }
    self->request_id = self->via_wifi ?
        shannon_wifi_send(self->wifi, step->msg, payload,
            shannon_ims_step_done, self) :
        shannon_client_send(self->client, step->msg, payload,
            shannon_ims_step_done, self);
    if (!self->request_id) {
        shannon_ims_fail(self, self->via_wifi ? "can't reach the service" :
            "can't reach the RIL");
    }
}

/* Nothing is left on LTE: only one step, the service does the rest */
static void shannon_ims_wifi_ready(const ShannonPdnInfo* info, void* user_data)
{
    ShannonIms* self = THIS(user_data);

    self->pdn = NULL;
    self->wifi = shannon_wifi_new(self->wifi_socket,
        shannon_ims_wifi_indication, shannon_ims_wifi_lost, self);
    if (!self->wifi) {
        shannon_ims_fail(self, "the service isn't running");
        return;
    }
    self->stage = STAGE_STEPS;
    shannon_ims_add_step(self, SHANNON_REQ_STACK_START,
        shannon_msg_stack(self->slot), FALSE);
    shannon_ims_next_step(self);
}

static void shannon_ims_pdn_ready(const ShannonPdnInfo* info, void* user_data)
{
    ShannonIms* self = THIS(user_data);

    self->pdn = NULL;
    if (!info) {
        shannon_ims_fail(self, "no IMS context");
        return;
    }
    if (self->close_timer) {
        g_source_remove(self->close_timer);
        self->close_timer = 0;
    }
    if (!self->client) {
        self->client = shannon_client_new(self->slot, shannon_ims_indication,
            shannon_ims_client_lost, self);
        if (!self->client) {
            shannon_ims_fail(self, "can't connect to the RIL");
            return;
        }
    }

    self->pdn_info = *info;
    self->stage = STAGE_STEPS;
    shannon_ims_add_step(self, SHANNON_REQ_STACK_STOP,
        shannon_msg_stack(self->slot), TRUE);
    shannon_ims_add_step(self, SHANNON_REQ_SET_VOICE_OPERATION,
        shannon_msg_voice_operation(TRUE), FALSE);
    shannon_ims_add_step(self, SHANNON_REQ_STACK_START,
        shannon_msg_stack(self->slot), FALSE);
    shannon_ims_add_step(self, SHANNON_REQ_HIDDEN_MENU,
        shannon_msg_hidden_menu_ua(), FALSE);
    shannon_ims_add_step(self, SHANNON_REQ_HIDDEN_MENU,
        shannon_msg_hidden_menu_media(), FALSE);
    shannon_ims_add_step(self, SHANNON_REQ_ADD_PDN_INFO,
        shannon_msg_add_pdn(&self->pdn_info, OFFERING), FALSE);
    shannon_ims_next_step(self);
}

/*==========================================================================*
 * BinderExtIms
 *==========================================================================*/

static BINDER_EXT_IMS_STATE shannon_ims_get_state(BinderExtIms* ext)
{
    return THIS(ext)->state;
}

static guint shannon_ims_set_registration(BinderExtIms* ext,
    BINDER_EXT_IMS_REGISTRATION registration, BinderExtImsResultFunc complete,
    GDestroyNotify destroy, void* user_data)
{
    ShannonIms* self = THIS(ext);
    const gboolean on = (registration == BINDER_EXT_IMS_REGISTRATION_ON);
    guint id;

    /* ofono registers by itself by default, hence this safety catch */
    if (on && !shannon_ims_permitted(self) && !self->wifi_on) {
        DBG("no %s, not registering", self->flag_file);
        return 0;
    }
    if (self->op_id) return 0;

    if (!++self->last_op_id) ++self->last_op_id;
    id = self->op_id = self->last_op_id;
    self->op_complete = complete;
    self->op_destroy = destroy;
    self->op_data = user_data;

    self->lte_wanted = on;
    if (!on && self->wifi_on && self->via_wifi) {
        DBG("only about LTE");
        shannon_ims_op_done(self, BINDER_EXT_IMS_RESULT_OK);
        return id;
    }
    if (on && self->via_wifi && self->stage != STAGE_IDLE &&
        self->state != BINDER_EXT_IMS_STATE_REGISTERED) {
        return id;      /* on its way, ends with that attempt */
    }
    shannon_ims_notify(self, SHANNON_SWITCHED, NULL, 0);
    if (!on) {
        ofono_info("shannon: IMS off");
        self->wanted = FALSE;
        shannon_ims_stop_stack(self);
        shannon_ims_op_done(self, BINDER_EXT_IMS_RESULT_OK);
        shannon_ims_set_state(self, BINDER_EXT_IMS_STATE_NOT_REGISTERED);
    } else if (self->state == BINDER_EXT_IMS_STATE_REGISTERED) {
        shannon_ims_op_done(self, BINDER_EXT_IMS_RESULT_OK);
    } else if (!shannon_ims_use_wifi(self) && !shannon_ims_permitted(self)) {
        shannon_ims_op_done(self, BINDER_EXT_IMS_RESULT_ERROR);
    } else {
        ofono_info("shannon: IMS on");
        self->wanted = TRUE;
        shannon_ims_start(self);
    }
    return id;
}

static void shannon_ims_cancel(BinderExtIms* ext, guint id)
{
    ShannonIms* self = THIS(ext);

    if (id && id == self->op_id) {
        const gboolean starting = self->stage > STAGE_IDLE &&
            self->stage < STAGE_RUNNING && !self->via_wifi;

        shannon_ims_op_clear(self);
        if (starting) {
            shannon_ims_stop_stack(self);
            shannon_ims_schedule_retry(self, RETRY_DELAY_MS);
            shannon_ims_set_state(self, BINDER_EXT_IMS_STATE_NOT_REGISTERED);
        }
    }
}

static gulong shannon_ims_add_state_handler(BinderExtIms* ext,
    BinderExtImsFunc handler, void* user_data)
{
    return g_signal_connect(ext, "shannon-ims-state", G_CALLBACK(handler),
        user_data);
}

static void shannon_ims_iface_init(BinderExtImsInterface* iface)
{
    iface->flags = BINDER_EXT_IMS_INTERFACE_FLAG_VOICE_SUPPORT |
        BINDER_EXT_IMS_INTERFACE_FLAG_SMS_SUPPORT;
    iface->version = BINDER_EXT_IMS_INTERFACE_VERSION;
    iface->get_state = shannon_ims_get_state;
    iface->set_registration = shannon_ims_set_registration;
    iface->cancel = shannon_ims_cancel;
    iface->add_state_handler = shannon_ims_add_state_handler;
    /* The default remove_handler disconnects the signal */
}

/*==========================================================================*
 * API
 *==========================================================================*/

BinderExtIms* shannon_ims_new(const ShannonImsConfig* config)
{
    ShannonIms* self = g_object_new(shannon_ims_get_type(), NULL);

    self->modem_path = g_strdup(config->modem_path);
    self->flag_file = g_strdup(config->flag_file);
    self->slot = config->slot;
    self->step_ms = config->step_ms;
    self->watch = ofono_watch_new(self->modem_path);
    self->watch_ids[0] = ofono_watch_add_online_changed_handler(self->watch,
        shannon_ims_radio_changed, self);
    self->watch_ids[1] = ofono_watch_add_reg_tech_changed_handler(self->watch,
        shannon_ims_radio_changed, self);
    self->pdn_watch = shannon_pdn_watch_new(self->modem_path,
        shannon_ims_context_changed, shannon_ims_switched, self);
    self->wifi_retry_min = config->wifi_retry_ms ? config->wifi_retry_ms :
        WIFI_RETRY_MS;
    self->wifi_retry_ms = self->wifi_retry_min;
    if (config->wifi_file && config->wifi_socket) {
        self->wifi_file = g_strdup(config->wifi_file);
        self->wifi_socket = g_strdup(config->wifi_socket);
        self->wifi_ready_file = g_strdup(config->wifi_ready);
        shannon_ims_wifi_watch(self);
    }
    return BINDER_EXT_IMS(self);
}

void shannon_ims_set_listener(BinderExtIms* ims, ShannonIndicationFunc func,
    void* user_data)
{
    ShannonIms* self = THIS(ims);

    self->listener = func;
    self->listener_data = user_data;
}

guint shannon_ims_send(BinderExtIms* ims, int msg, GBytes* payload,
    ShannonResponseFunc response, void* user_data)
{
    ShannonIms* self = THIS(ims);

    if (self->stage == STAGE_RUNNING && msg == SHANNON_REQ_DIAL) {
        self->dialed = g_get_monotonic_time();
    }
    if (self->via_wifi) {
        if (self->wifi && self->stage == STAGE_RUNNING) {
            return shannon_wifi_send(self->wifi, msg, payload, response,
                user_data);
        }
    } else if (self->client && self->stage == STAGE_RUNNING) {
        return shannon_client_send(self->client, msg, payload, response,
            user_data);
    }
    g_bytes_unref(payload);
    return 0;
}

void shannon_ims_cancel_request(BinderExtIms* ims, guint id)
{
    ShannonIms* self = THIS(ims);

    if (self->via_wifi) {
        shannon_wifi_cancel(self->wifi, id);
    } else {
        shannon_client_cancel(self->client, id);
    }
}

gboolean shannon_ims_can_call(BinderExtIms* ims)
{
    ShannonIms* self = THIS(ims);

    return self->via_wifi ? self->watch->online : shannon_ims_radio_ok(self);
}

/* Later, because the caller is in the middle of something */
void shannon_ims_suspect(BinderExtIms* ims)
{
    ShannonIms* self = THIS(ims);

    if (self->stage == STAGE_RUNNING) {
        shannon_ims_clear_timer(&self->check_timer);
        self->check_timer = g_timeout_add(SUSPECT_DELAY_MS,
            shannon_ims_suspect_cb, self);
    }
}

void shannon_ims_shutdown(BinderExtIms* ims)
{
    ShannonIms* self = THIS(ims);
    const gboolean started = self->client && self->stage > STAGE_PDN &&
        !self->via_wifi;

    self->wanted = FALSE;
    shannon_ims_clear_timer(&self->wifi_timer);
    if (self->inotify_source) {
        g_source_remove(self->inotify_source);
        self->inotify_source = 0;
    }
    shannon_ims_stop_stack(self);
    shannon_ims_wifi_close(self);   /* the service goes on by itself */
    /*
     * A stack left registered without ofono swallows incoming calls until
     * the phone is rebooted. Let the RIL take the stop request before the
     * client goes away.
     */
    if (started) g_usleep(SHUTDOWN_DELAY_US);
    shannon_ims_close(self);
    self->state = BINDER_EXT_IMS_STATE_NOT_REGISTERED;
    shannon_ims_op_clear(self);
}

static void shannon_ims_init(ShannonIms* self)
{
    self->state = BINDER_EXT_IMS_STATE_NOT_REGISTERED;
    self->steps = g_array_new(FALSE, FALSE, sizeof(Step));
    self->retry_ms = RETRY_MIN_MS;
    self->inotify_fd = -1;
}

static void shannon_ims_finalize(GObject* object)
{
    ShannonIms* self = THIS(object);

    shannon_ims_shutdown(BINDER_EXT_IMS(self));
    shannon_pdn_watch_free(self->pdn_watch);
    ofono_watch_remove_all_handlers(self->watch, self->watch_ids);
    ofono_watch_unref(self->watch);
    g_array_free(self->steps, TRUE);
    g_free(self->modem_path);
    g_free(self->flag_file);
    if (self->inotify_fd >= 0) close(self->inotify_fd);
    g_free(self->wifi_file);
    g_free(self->wifi_socket);
    g_free(self->wifi_ready_file);
    G_OBJECT_CLASS(shannon_ims_parent_class)->finalize(object);
}

static void shannon_ims_class_init(ShannonImsClass* klass)
{
    G_OBJECT_CLASS(klass)->finalize = shannon_ims_finalize;
    shannon_ims_signals[SIGNAL_STATE] = g_signal_new("shannon-ims-state",
        G_OBJECT_CLASS_TYPE(klass), G_SIGNAL_RUN_FIRST, 0, NULL, NULL, NULL,
        G_TYPE_NONE, 0);
}
