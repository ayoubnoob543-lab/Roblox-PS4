#!/usr/bin/env python3
"""Patch the real Robdux PS4 input path (safe, backed-up, revision-checked)."""
from pathlib import Path
from datetime import datetime
import hashlib
import os
import shutil
import sys

PAD = Path("ports/orbis/runtime/pad_pointer.h")
PROBE = Path("ports/orbis/linker/client_probe.cpp")
BRANCH = "tools/robdux-controller-script"

# Full replacement based on the verified upstream OrbisPad bit layout.
PAD_HEADER = r'''#pragma once
#include <algorithm>
#include <cmath>
#include <cstdint>
namespace cordial {
// PS4 OrbisPad button bits: L3=0x2, R3=0x4, OPTIONS=0x8,
// D-pad=0x10..0x80, L2/R2=0x100/0x200, L1/R1=0x400/0x800,
// Triangle/Circle/Cross/Square=0x1000/0x2000/0x4000/0x8000,
// touchpad click=0x100000.
struct GameplayPad {
    unsigned held=0;
    template<class Send> bool keys(uint32_t buttons,uint8_t x,uint8_t y,Send send){
        // W A S D, Space, E, Q, Escape, F, R, Ctrl, Alt, LeftShift.
        const int codes[]={17,30,31,32,57,18,16,1,33,19,29,56,42};
        const bool pressed[]={
            y<80, x<80, y>176, x>176,
            (buttons&0x4000u)!=0,                         // Cross: jump
            (buttons&0x8000u)!=0,                         // Square: interact
            (buttons&0x1000u)!=0,                         // Triangle: Q/action
            (buttons&(0x2000u|0x0008u))!=0,               // Circle/OPTIONS: Escape
            (buttons&0x0400u)!=0,                         // L1: F
            (buttons&0x0800u)!=0,                         // R1: R
            (buttons&0x0100u)!=0,                         // L2: Ctrl (pressure-gated)
            (buttons&0x0200u)!=0,                         // R2: Alt (pressure-gated)
            (buttons&0x0002u)!=0                          // L3: sprint
        };
        for(unsigned i=0;i<sizeof(codes)/sizeof(codes[0]);++i){
            const unsigned bit=1u<<i;
            if(pressed[i]==bool(held&bit))continue;
            if(!send(pressed[i],codes[i]))return false;
            held^=bit;
        }
        return true;
    }
    static float look(uint8_t axis){
        const float v=(int(axis)-128)/127.f;
        return (v<-.2f || v>.2f) ? std::clamp(v,-1.f,1.f) : 0.f;
    }
};
// UI pointer adapter. Cross/touchpad click in menus; touchpad click in gameplay.
// Circle and OPTIONS both act as Back/Escape. D-pad and left stick navigate.
struct PadPointer {
    float x=640,y=397; bool click=false,back=false;
    struct Change {float x,y,dx,dy;bool moved,click_changed,click,back_changed,back;};
    Change update(bool connected,uint32_t buttons,uint8_t sx,uint8_t sy,float seconds,bool gameplay=false){
        const float oldx=x,oldy=y;bool oldclick=click,oldback=back;
        seconds=std::clamp(seconds,0.f,.1f);
        if(connected){
            float dx=axis(sx),dy=axis(sy);
            if(buttons&0x20u)dx=1;if(buttons&0x80u)dx=-1;
            if(buttons&0x40u)dy=1;if(buttons&0x10u)dy=-1;
            x=std::clamp(x+dx*500*seconds,0.f,1279.f);
            y=std::clamp(y+dy*500*seconds,0.f,719.f);
        }
        const uint32_t click_mask=gameplay?0x100000u:(0x4000u|0x100000u);
        click=connected&&(buttons&click_mask);
        back=connected&&(buttons&(0x2000u|0x0008u));
        return {x,y,x-oldx,y-oldy,x!=oldx||y!=oldy,click!=oldclick,click,back!=oldback,back};
    }
private:
    static float axis(uint8_t v){
        float a=(int(v)-128)/127.f;
        return (a>-.18f&&a<.18f)?0.f:std::clamp(a,-1.f,1.f);
    }
};
}
'''

# These anchors must match the upstream source exactly. If upstream changes,
# refuse the patch instead of editing the wrong code.
OLD_GAMEPLAY = '''                                    if(!gameplay.keys(active?data.buttons:0,active?data.leftStick.x:128,
                                                      active?data.leftStick.y:128,send_pad_key))return 1;'''
NEW_GAMEPLAY = '''                                    uint32_t gameplay_buttons=active?data.buttons:0;
                                    // Orbis exposes L2/R2 pressure separately from the digital button mask.
                                    if(active&&data.analogButtons.l2>30)gameplay_buttons|=0x0100u;
                                    if(active&&data.analogButtons.r2>30)gameplay_buttons|=0x0200u;
                                    if(!gameplay.keys(gameplay_buttons,active?data.leftStick.x:128,
                                                      active?data.leftStick.y:128,send_pad_key))return 1;'''
OLD_POINTER = '''                            auto change=pointer.update(result>=0&&data.connected,data.buttons,data.leftStick.x,data.leftStick.y,dt);'''
NEW_POINTER = '''                            const bool pointer_gameplay=direct_pad&&(experience_started>0)&&!cursor_mode;
                            auto change=pointer.update(result>=0&&data.connected,data.buttons,
                                                       data.leftStick.x,data.leftStick.y,dt,pointer_gameplay);'''

def locate():
    env_root=os.environ.get("ROBDUX_ROOT")
    home=Path.home()
    candidates=[Path(env_root)] if env_root else []
    candidates += [Path.cwd(),home/"Downloads/RobduxPS4-source/RobduxPs4-main",
                   home/"Downloads/RobduxPs4-main",home/"source/RobduxPs4"]
    for start in candidates:
        if not start.exists(): continue
        for root in (start,*start.parents):
            if (root/".git").exists() and (root/PAD).is_file() and (root/PROBE).is_file():
                return root.resolve()
    for base in (home/"Downloads",home/"Documents"):
        if base.exists():
            try:
                for f in base.glob("**/ports/orbis/runtime/pad_pointer.h"):
                    root=f.parents[3]
                    if (root/".git").exists() and (root/PROBE).is_file(): return root.resolve()
            except (OSError,PermissionError):
                pass
    return None

def save_backup(path,folder):
    folder.mkdir(parents=True,exist_ok=True)
    target=folder/(path.name+"."+datetime.now().strftime("%Y%m%d-%H%M%S-%f")+".bak")
    shutil.copy2(path,target)
    return target

def main():
    root=locate()
    if not root:
        print("ERROR: no encuentro el checkout completo de RobduxPs4.")
        print("Descomprime el repo y ejecuta este .py, o define ROBDUX_ROOT.")
        return 2
    pad=root/PAD; probe=root/PROBE
    old_pad=pad.read_text(encoding="utf-8")
    old_probe=probe.read_text(encoding="utf-8")
    if OLD_GAMEPLAY not in old_probe or OLD_POINTER not in old_probe:
        print("ERROR: client_probe.cpp no coincide con los anclajes verificados.")
        print("No se ha modificado ningún archivo. Actualiza el script para esta revisión.")
        return 3

    new_probe=old_probe.replace(OLD_GAMEPLAY,NEW_GAMEPLAY,1).replace(OLD_POINTER,NEW_POINTER,1)
    if new_probe==old_probe or new_probe.count("pointer_gameplay=direct_pad")!=1:
        print("ERROR: validación de transformación fallida; no se ha escrito nada.")
        return 4

    backup_dir=root/"RobduxPS4-backups"
    b1=save_backup(pad,backup_dir); b2=save_backup(probe,backup_dir)
    try:
        pad.write_text(PAD_HEADER,encoding="utf-8",newline="")
        probe.write_text(new_probe,encoding="utf-8",newline="")
        if pad.read_text(encoding="utf-8")!=PAD_HEADER or NEW_GAMEPLAY not in probe.read_text(encoding="utf-8") or NEW_POINTER not in probe.read_text(encoding="utf-8"):
            raise RuntimeError("read-back validation failed")
    except Exception as exc:
        shutil.copy2(b1,pad);shutil.copy2(b2,probe)
        print("ERROR:",exc,"; restored both backups.")
        return 5

    report=[
        "Robdux PS4 full exposed-controller mapping",
        "Repository: "+str(root),
        "pad_pointer.h SHA256: "+hashlib.sha256(pad.read_bytes()).hexdigest(),
        "client_probe.cpp SHA256: "+hashlib.sha256(probe.read_bytes()).hexdigest(),
        "",
        "MAPPING:",
        "Left stick: W/A/S/D movement; right stick: camera.",
        "D-pad: menu pointer/navigation.",
        "Cross: Space/jump.",
        "Square: E/interact.",
        "Triangle: Q/action.",
        "Circle + OPTIONS: Escape/back/menu.",
        "L1: F; R1: R; L2 pressure: Ctrl; R2 pressure: Alt; L3: Shift/sprint.",
        "R3: existing cursor-mode toggle.",
        "Touchpad click: mouse click in gameplay; Cross or touchpad click in menus.",
        "",
        "LIMITS:",
        "Share/Create and PS button are not exposed by the documented OrbisPadData.buttons bitmask.",
        "Touch surface finger coordinates/swipes are not mapped; only physical touchpad click is.",
        "This is keyboard/mouse event emulation through the existing NativeGLInterface callback, not Roblox's native gamepad API.",
        "Rebuild and install a new PKG before testing. Backups: "+str(backup_dir),
        "No README, looper.cpp or idle_backoff changes."
    ]
    report_path=root/"RobduxPS4-control-audit.txt"
    report_path.write_text("\\n".join(report)+"\\n",encoding="utf-8")
    print("OK: patched both production input files.")
    print("Cross=jump | Square=interact | Triangle=Q | Circle/OPTIONS=Escape")
    print("L1/R1/L2/R2/L3 mapped; R3 cursor toggle kept; touchpad click enabled.")
    print("Report:",report_path)
    print("Backups:",b1,b2)
    print("NOTE: Share/PS button and touch-surface swipes are not exposed/mapped.")
    print("Recompile and install the PKG to apply the runtime changes.")
    return 0

if __name__=="__main__":
    raise SystemExit(main())
