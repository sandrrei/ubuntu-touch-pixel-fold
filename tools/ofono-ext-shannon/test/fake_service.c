/* A stand-in for felix-vowifid, in the same main loop */
#include "fake.h"
#include <glib-unix.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <unistd.h>
Service svc;
static int lfd=-1, cfd=-1; static guint ls, cs, have;
typedef struct { guint32 kind, serial; gint32 msg, error; guint32 len; } H;
static void out(guint32 k,guint32 ser,int msg,int err,const void*d,guint32 n){ H h={k,ser,msg,err,n}; guint8 b[200]; guint i; if(cfd<0) return; memcpy(b,&h,20); if(n) memcpy(b+20,d,n);
  if(svc.split) for(i=0;i<20+n;i++) g_assert(write(cfd,b+i,1)==1); else g_assert(write(cfd,b,20+n)==(gssize)(20+n)); }
void service_indicate(int msg,const void*d,gsize n){ out(3,0,msg,0,d,n); }
void service_registered(gboolean on){ guint8 b[14]={on?2:1,3}; service_indicate(3012,b,14); }
void service_drop(void){ if(cs) g_source_remove(cs); cs=0; have=0; if(cfd>=0) close(cfd); cfd=-1; }
static guint32 stop_serial; static gboolean stopped(gpointer u){ out(2,stop_serial,138,0,NULL,0); return G_SOURCE_REMOVE; }
static gboolean reg(gpointer u){ service_registered(svc.reg); return G_SOURCE_REMOVE; }
static gboolean in(gint fd,GIOCondition c,gpointer u){ static guint8 b[4096]; gssize n=read(fd,b+have,sizeof(b)-have); if(n<=0){ svc.closed++; cs=0; have=0; close(cfd); cfd=-1; return G_SOURCE_REMOVE; } have+=n;
  while(have>=20){ H h; memcpy(&h,b,20); if(have<20+h.len) break; g_assert(h.kind==1); g_array_append_val(svc.got,h.msg); svc.last_len=h.len;
    if(h.msg==138){ if(svc.stop_ms>=0){ stop_serial=h.serial; g_timeout_add(svc.stop_ms,stopped,NULL);} } else { out(2,h.serial,h.msg,h.msg==svc.fail_msg,NULL,0); if(h.msg==137) g_timeout_add(20,reg,NULL); }
    have-=20+h.len; memmove(b,b+20+h.len,have); } return G_SOURCE_CONTINUE; }
static gboolean acc(gint fd,GIOCondition c,gpointer u){ g_assert(cfd<0); cfd=accept(fd,NULL,NULL); svc.clients++; cs=g_unix_fd_add(cfd,G_IO_IN|G_IO_HUP,in,NULL); return G_SOURCE_CONTINUE; }
void service_start(const char*path){ struct sockaddr_un a={AF_UNIX}; strcpy(a.sun_path,path); unlink(path); lfd=socket(AF_UNIX,SOCK_STREAM,0); g_assert(!bind(lfd,(void*)&a,sizeof(a))&&!listen(lfd,2)); ls=g_unix_fd_add(lfd,G_IO_IN,acc,NULL); if(svc.got) g_array_unref(svc.got); memset(&svc,0,sizeof(svc)); svc.got=g_array_new(0,0,sizeof(int)); svc.reg=1; svc.stop_ms=50; }
void service_stop(void){ service_drop(); if(ls) g_source_remove(ls); ls=0; if(lfd>=0) close(lfd); lfd=-1; }
