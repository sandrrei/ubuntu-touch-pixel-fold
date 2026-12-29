# Waydroid standby battery: Doze and the active-apps list

## Why Waydroid drains the battery in standby

Waydroid's Android runs in a container and **never learns that the phone's
screen has turned off** — the display is managed by Ubuntu Touch, outside the
container. So Android never enters **Doze** (its normal standby mode) and every
installed app keeps running in the background, waking the phone through the
night. Measured early on at about **3 %/h** in standby, versus ~0.5–0.6 %/h with
Waydroid stopped.

## What handles it: felix-waydroid-power

`felix-waydroid-power.service` follows repowerd's `DisplayPowerStateChange`
signal and, when the screen turns off:

- sends the Android screen to sleep and puts it into **deep Doze**
  (`dumpsys deviceidle force-idle deep`);
- moves every third-party app **except the ones in the active list** into the
  restricted standby bucket, so they can't run in the background;
- turns off Android's location and the Wi-Fi/Bluetooth "scan always" settings.

When the screen turns on it releases Doze and restores everything. Android Auto
(while projecting) and an in-progress call are detected and kept awake.

With this running, Waydroid standby is about **1.6 %/h**. It does not reach the
~0.5–0.6 %/h of Ubuntu Touch alone: keeping the container alive so messages
still arrive has a fixed cost (modem paging, a couple of kernel wakeup sources).

## The active-apps list (which apps may wake the phone)

Apps that must keep receiving messages overnight are **exempt from Doze**. They
are listed, one package per line, in:

```
~/.config/felix/waydroid-active-apps
```

The default is `com.whatsapp`. High-priority push (FCM) still reaches apps on
this list, so messages arrive. Everything not on the list is restricted while
the screen is off.

### Setting your own apps

Use the menu tool (no need to edit the file by hand):

```
felix-waydroid-apps
```

- **Add / remove** apps, picking from what's installed.
- **Suggest messaging apps (push)** — scans the installed apps that can receive
  push notifications and lets you pick which to keep active.
- **Apply now** (otherwise the list takes effect at the next screen-off).

Command-line form: `felix-waydroid-apps list | add PKG | remove PKG | suggest | apply`.

### Keep the list short

Only add real messengers (WhatsApp, Telegram, Signal, …). Do **not** add
Facebook, Instagram, Waze, radio or games: exempt from Doze they wake the phone
all night. (Note that the Android category "social" includes Facebook, so you
cannot select "by category" safely — it is a per-app choice.)

Apps like Waze and Android Auto still work normally when the screen is on, and
Android Auto is detected on its own while driving, so they do not need to be on
the list.

A quick sign that an exempt app is waking the phone: with the device idle, look
for repeated `screen on` lines in the log —

```
journalctl -u felix-waydroid-power --since "1 hour ago" --no-pager | grep "screen on"
```

If the screen keeps turning on by itself (e.g. about once an hour), one of the
exempt apps is posting notifications; remove it from the list.

## Going lower than ~1.6 %/h

The only way below ~1.6 %/h is to **stop Waydroid while the screen is off**
(back to ~0.5–0.6 %/h), at the cost of not receiving Waydroid messages
overnight. That is a trade-off, not a bug: freezing the container instead was
measured worse (~2.4 %/h) and also stopped messages.
