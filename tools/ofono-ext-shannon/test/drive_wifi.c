/* The extension's registration and calls on a terminal, for a test together
 * with the real felix-vowifid: drive_wifi FLAGFILE SOCKET [READYFILE], commands on stdin */
#include "shannon_call.h"
#include "shannon_ims.h"
#include "fake.h"
#include <glib-unix.h>
#include <stdarg.h>
#include <stdio.h>
#include <string.h>
static void say(const char*p,const char*f,va_list v){ printf("%s",p); vprintf(f,v); putchar('\n'); fflush(stdout); }
#define L(n) void n(const char*f,...){ va_list v; va_start(v,f); say("log ",f,v); va_end(v); }
L(ofono_info) L(ofono_warn) L(ofono_error) void ofono_dbg(const void*d,const char*f,...){}
static BinderExtIms* ims; static BinderExtCall* calls; static GMainLoop* loop;
static void ind(int m,const guint8*d,gsize n,void*u){ shannon_call_indication(calls,m,d,n); }
static void state(BinderExtIms*i,void*u){ printf("state %d\n",binder_ext_ims_get_state(i)); fflush(stdout); }
static void changed(BinderExtCall*c,void*u){ const BinderExtCallInfo*const*p=binder_ext_call_get_calls(c); if(!p||!*p) puts("calls none"); else for(;*p;p++) printf("call %u state %d %s %s\n",(*p)->call_id,(*p)->state,((*p)->flags&BINDER_EXT_CALL_FLAG_INCOMING)?"in":"out",(*p)->number?(*p)->number:"-"); fflush(stdout); }
static void disc(BinderExtCall*c,guint id,BINDER_EXT_CALL_DISCONNECT_REASON r,void*u){ printf("end %u reason %d\n",id,r); fflush(stdout); }
static void done(BinderExtCall*c,BINDER_EXT_CALL_RESULT r,void*u){ printf("result %d\n",r); fflush(stdout); }
static gboolean in(gint fd,GIOCondition c,gpointer u){ char b[100]; guint ok=1; if(!fgets(b,100,stdin)||*b=='q'){ g_main_loop_quit(loop); return G_SOURCE_REMOVE; } g_strchomp(b);
  if(*b=='d') ok=binder_ext_call_dial(calls,b+2,129,0,0,done,NULL,NULL); else if(*b=='a') ok=binder_ext_call_answer(calls,0,done,NULL,NULL); else if(*b=='h') ok=binder_ext_call_hangup(calls,g_ascii_strtoull(b+2,0,10),0,0,done,NULL,NULL); else if(*b=='t') ok=binder_ext_call_send_dtmf(calls,b+2,done,NULL,NULL);
  if(!ok){ puts("no"); fflush(stdout);} return G_SOURCE_CONTINUE; }
int main(int c,char**v){ ShannonImsConfig cfg={"/ril_0",0,NULL,1}; setvbuf(stdin,NULL,_IONBF,0); fake.sent=g_array_new(0,0,sizeof(int)); fake.payloads=g_ptr_array_new_with_free_func((GDestroyNotify)g_bytes_unref); cfg.wifi_file=v[1]; cfg.wifi_socket=v[2]; cfg.wifi_ready=c>3?v[3]:NULL; cfg.wifi_retry_ms=3000; loop=g_main_loop_new(NULL,0);
  ims=shannon_ims_new(&cfg); calls=shannon_call_new(ims); shannon_ims_set_listener(ims,ind,NULL); binder_ext_ims_add_state_handler(ims,state,NULL); binder_ext_call_add_calls_changed_handler(calls,changed,NULL); binder_ext_call_add_disconnect_handler(calls,disc,NULL);
  binder_ext_ims_set_registration(ims,1,NULL,NULL,NULL); g_unix_fd_add(0,G_IO_IN|G_IO_HUP,in,NULL); g_main_loop_run(loop); shannon_ims_shutdown(ims); return 0; }
