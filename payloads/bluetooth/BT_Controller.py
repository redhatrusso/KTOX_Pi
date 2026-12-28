#!/usr/bin/env python3
"""
KTOx Payload – Controller Pairing Tool
--------------------------------------
Pair Bluetooth controllers (8BitDo, Xbox, etc.) using LCD + buttons.

Controls:
  UP/DOWN  = scroll devices
  OK       = pair/connect
  KEY1     = refresh scan
  KEY3     = exit
"""

import os
import time
import shutil
import subprocess
import RPi.GPIO as GPIO
import LCD_1in44
from PIL import Image, ImageDraw, ImageFont

# ── CONFIG ─────────────────────────────
PINS = {
    "UP":6, "DOWN":19, "LEFT":5, "RIGHT":26,
    "OK":13, "KEY1":21, "KEY2":20, "KEY3":16
}

GPIO.setmode(GPIO.BCM)
for p in PINS.values():
    GPIO.setup(p, GPIO.IN, pull_up_down=GPIO.PUD_UP)

LCD = LCD_1in44.LCD()
LCD.LCD_Init(LCD_1in44.SCAN_DIR_DFT)
WIDTH, HEIGHT = LCD.width, LCD.height

img = Image.new("RGB",(WIDTH,HEIGHT))
draw = ImageDraw.Draw(img)
font = ImageFont.load_default()

running = True

# ── HELPERS ────────────────────────────
def draw_screen(lines, title="PAIRING"):
    draw.rectangle((0,0,WIDTH,HEIGHT), fill=(10, 0, 0))
    draw.text((2,2), title, fill="#00FFAA", font=font)

    y = 16
    for line in lines[:8]:
        draw.text((2,y), line[:20], fill=(242, 243, 244), font=font)
        y += 12

    draw.text((2,HEIGHT-10),"OK=Select K3=Exit", fill=(113, 125, 126), font=font)
    LCD.LCD_ShowImage(img,0,0)

def get_button():
    for name,pin in PINS.items():
        if GPIO.input(pin)==0:
            time.sleep(0.15)
            return name
    return None

# ── BLUETOOTH ─────────────────────────

_agent_proc = None
def _ensure_agent():
    """Persistent Just-Works pairing agent (one-shot agent cmds unregister)."""
    global _agent_proc
    if _agent_proc and _agent_proc.poll() is None:
        return
    if subprocess.run(["pgrep", "-x", "bt-agent"], capture_output=True).returncode == 0:
        return
    if shutil.which("bt-agent"):
        _agent_proc = subprocess.Popen(["bt-agent", "-c", "NoInputNoOutput"],
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        _agent_proc = subprocess.Popen(
            "bluetoothctl --agent NoInputNoOutput",
            shell=True, stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(0.5)

def _info_flags(mac):
    out = subprocess.run(["bluetoothctl", "info", mac], capture_output=True, text=True, timeout=10).stdout
    return ("Paired: yes" in out, "Connected: yes" in out, out)

def _pair_trust_connect(mac):
    """Returns (ok, detail). Only claims success BlueZ confirms."""
    _ensure_agent()
    subprocess.run(["bluetoothctl", "pairable", "on"], capture_output=True, timeout=5)
    paired, connected, _ = _info_flags(mac)
    if not paired:
        r = subprocess.run(["bluetoothctl", "--timeout", "45", "pair", mac],
                           capture_output=True, text=True, timeout=55)
        paired, connected, _ = _info_flags(mac)
        if not paired:
            lines = [l for l in (r.stdout + r.stderr).splitlines() if l.strip()]
            return False, (lines[-1][:40] if lines else "pair failed")
    subprocess.run(["bluetoothctl", "trust", mac], capture_output=True, timeout=10)
    if not connected:
        subprocess.run(["bluetoothctl", "--timeout", "20", "connect", mac],
                       capture_output=True, text=True, timeout=30)
        paired, connected, _ = _info_flags(mac)
    return connected, ("paired+connected" if connected else "paired, not connected")

_scan_proc = None
def bt_cmd(cmd):
    return subprocess.getoutput(f"bluetoothctl {cmd}")

def start_scan():
    global _scan_proc
    bt_cmd("power on")
    _ensure_agent()
    bt_cmd("pairable on")
    if not _scan_proc or _scan_proc.poll() is not None:
        _scan_proc = subprocess.Popen(["bluetoothctl"], stdin=subprocess.PIPE,
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, text=True)
        _scan_proc.stdin.write("scan on\n"); _scan_proc.stdin.flush()

def get_devices():
    out = bt_cmd("devices")
    devices = []
    for line in out.splitlines():
        parts = line.split(" ",2)
        if len(parts) >= 3:
            mac = parts[1]
            name = parts[2]
            devices.append((mac,name))
    return devices

def pair_device(mac):
    draw_screen(["Pairing...", mac, "Confirm on device"])
    ok, detail = _pair_trust_connect(mac)
    draw_screen(["Connected!" if ok else "Failed", mac, detail])
    time.sleep(2)

# ── MAIN LOOP ─────────────────────────
def main():
    cursor = 0

    draw_screen(["Starting Bluetooth..."])
    start_scan()
    time.sleep(2)

    while running:
        devices = get_devices()

        if not devices:
            draw_screen([
                "No devices found",
                "",
                "Put controller",
                "in pairing mode",
                "",
                "KEY1 = refresh"
            ])
        else:
            lines = []
            for i,(mac,name) in enumerate(devices[:8]):
                prefix = ">" if i==cursor else " "
                lines.append(f"{prefix}{name[:16]}")
            draw_screen(lines)

        btn = get_button()

        if btn == "KEY3":
            break

        elif btn == "UP":
            cursor = max(0, cursor-1)

        elif btn == "DOWN":
            cursor = min(len(devices)-1, cursor+1)

        elif btn == "KEY1":
            draw_screen(["Refreshing..."])
            start_scan()
            time.sleep(1)

        elif btn == "OK" and devices:
            mac,name = devices[cursor]
            pair_device(mac)

    bt_cmd("scan off")
    bt_cmd("discoverable off")
    bt_cmd("pairable off")
    LCD.LCD_Clear()
    pass  # GPIO shared with KTOX menu

if __name__ == "__main__":
    main()
