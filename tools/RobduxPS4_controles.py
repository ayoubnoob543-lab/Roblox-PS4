#!/usr/bin/env python3
"""Patch Robdux's Orbis input loop to forward DualShock 4 events to Roblox NativeInputInterface."""
from pathlib import Path
import os, sys

REL = Path("ports/orbis/linker/client_probe.cpp")
def main():
    root = Path(os.environ.get("ROBDUX_ROOT", ".")).resolve()
    p = root / REL
    s = p.read_text(encoding="utf-8")
    if "struct NativeGamepadBridge" in s:
        print("Native gamepad bridge already present; verifying anchors.")
        if "NATIVE_GAMEPAD bridge connected" in s and "native_gamepad.update(data,out)" in s:
            return 0
        raise SystemExit("Partial native bridge detected; refusing to patch.")
    for inc in ("#include <algorithm>", "#include <cmath>", "#include <cstdint>"):
        if inc not in s:
            s=s.replace("#include <jnivm.h>", "#include <jnivm.h>\n"+inc, 1)
    helper = r'''
// Native DualShock 4 -> Roblox NativeInputInterface bridge.
// PlayStation gamepadType=1; button values are 1=down, 0=up.
// Axis payloads follow Cordial's measured Vector3 convention.
struct NativeGamepadBridge {
    JNIEnv* env=nullptr;
    jclass klass=nullptr;
    void* connect_fn=nullptr;
    void* disconnect_fn=nullptr;
    void* button_fn=nullptr;
    void* axis_fn=nullptr;
    void* key_fn=nullptr;
    void* motion_fn=nullptr;
    bool connected=false;
    bool attempted=false;
    uint32_t previous=0;
    float lx=999.f,ly=999.f,rx=999.f,ry=999.f,lt=-1.f,rt=-1.f;
    static constexpr jint ID=0;
    static constexpr jint TYPE_PLAYSTATION=1;
    static constexpr jint SOURCE_GAMEPAD_JOYSTICK=0x01000411;
    bool clear_exception(const char* stage,FILE* out){
        if(!env || !env->ExceptionCheck())return true;
        env->ExceptionClear();
        cordial::diagnostic_report(out,"NATIVE_GAMEPAD JNI exception at %s; native input disabled\n",stage);
        return false;
    }
    bool connect(JNIEnv* e,void* guest,FILE* out){
        if(connected)return true;
        attempted=true;
        env=e;
        const char* names[]={
          "Java_com_roblox_engine_jni_NativeInputInterface_nativeGamepadConnectEventWithGamepadType",
          "Java_com_roblox_engine_jni_NativeInputInterface_nativeGamepadDisconnectEvent",
          "Java_com_roblox_engine_jni_NativeInputInterface_nativeGamepadButtonEvent",
          "Java_com_roblox_engine_jni_NativeInputInterface_nativeGamepadAxisEvent",
          "Java_com_roblox_engine_jni_NativeInputInterface_nativeSetGamepadSupportedKeyWithGamepadType",
          "Java_com_roblox_engine_jni_NativeInputInterface_nativeSetGamepadSupportedMotionWithGamepadType"
        };
        void** slots[]={&connect_fn,&disconnect_fn,&button_fn,&axis_fn,&key_fn,&motion_fn};
        for(unsigned i=0;i<6;++i){
            *slots[i]=linker::dlsym(guest,names[i]);
            if(!*slots[i]){
                cordial::diagnostic_report(out,"NATIVE_GAMEPAD missing export %s; retaining legacy input\n",names[i]);
                return false;
            }
        }
        klass=env->FindClass("com/roblox/engine/jni/NativeInputInterface");
        if(!klass){
            clear_exception("FindClass",out);
            cordial::diagnostic_report(out,"NATIVE_GAMEPAD NativeInputInterface class unavailable\n");
            return false;
        }
        if(!clear_exception("FindClass",out))return false;
        using Connect=void(*)(JNIEnv*,jclass,jint,jint);
        reinterpret_cast<Connect>(connect_fn)(env,klass,ID,TYPE_PLAYSTATION);
        if(!clear_exception("connect",out))return false;
        connected=true;
        using SupportedKey=void(*)(JNIEnv*,jclass,jint,jint,jboolean,jint);
        const jint keys[]={96,97,99,100,102,103,104,105,106,107,108,109,19,20,21,22,188};
        for(jint key:keys){
            reinterpret_cast<SupportedKey>(key_fn)(env,klass,ID,key,JNI_TRUE,TYPE_PLAYSTATION);
            if(!clear_exception("supported-key",out)){disconnect(out);return false;}
        }
        using SupportedMotion=void(*)(JNIEnv*,jclass,jint,jint,jint,jboolean,jint);
        const jint axes[]={0,1,11,14,17,18};
        for(jint axis:axes){
            reinterpret_cast<SupportedMotion>(motion_fn)(env,klass,ID,axis,SOURCE_GAMEPAD_JOYSTICK,JNI_TRUE,TYPE_PLAYSTATION);
            if(!clear_exception("supported-motion",out)){disconnect(out);return false;}
        }
        cordial::diagnostic_report(out,"NATIVE_GAMEPAD bridge connected id=%d type=PlayStation(1) keys=%u axes=%u\n",ID,unsigned(sizeof(keys)/sizeof(keys[0])),unsigned(sizeof(axes)/sizeof(axes[0])));
        return true;
    }
    void disconnect(FILE* out){
        if(!connected){attempted=false;return;}
        using Button=void(*)(JNIEnv*,jclass,jint,jint,jint);
        const jint keys[]={96,97,99,100,102,103,104,105,106,107,108,109,19,20,21,22,188};
        for(jint key:keys){
            reinterpret_cast<Button>(button_fn)(env,klass,ID,key,0);
            if(!clear_exception("release-on-disconnect",out))break;
        }
        using Disconnect=void(*)(JNIEnv*,jclass,jint);
        reinterpret_cast<Disconnect>(disconnect_fn)(env,klass,ID);
        clear_exception("disconnect",out);
        connected=false;attempted=false;previous=0;lx=ly=rx=ry=999.f;lt=rt=-1.f;
        cordial::diagnostic_report(out,"NATIVE_GAMEPAD disconnected id=%d\n",ID);
    }
    bool send_button(jint key,bool down,FILE* out){
        using Button=void(*)(JNIEnv*,jclass,jint,jint,jint);
        reinterpret_cast<Button>(button_fn)(env,klass,ID,key,down?1:0);
        return clear_exception("button-event",out);
    }
    bool send_axis(jint axis,float x,float y,float z,FILE* out){
        using Axis=void(*)(JNIEnv*,jclass,jint,jint,jfloat,jfloat,jfloat);
        reinterpret_cast<Axis>(axis_fn)(env,klass,ID,axis,x,y,z);
        return clear_exception("axis-event",out);
    }
    template<class Pad>
    bool update(const Pad& d,FILE* out){
        if(!connected)return false;
        // OrbisPadData buttons: L3 0x2, R3 0x4, OPTIONS 0x8,
        // D-pad 0x10..0x80, L2/R2 0x100/0x200, L1/R1 0x400/0x800,
        // Triangle/Circle/Cross/Square 0x1000/0x2000/0x4000/0x8000,
        // touchpad click 0x100000.
        struct Mapping{uint32_t mask;jint key;};
        static constexpr Mapping map[]={
          {0x4000,96},{0x2000,97},{0x8000,99},{0x1000,100},
          {0x0400,102},{0x0800,103},{0x0100,104},{0x0200,105},
          {0x0002,106},{0x0004,107},{0x0008,108},
{0x0010,19},{0x0040,20},{0x0080,21},{0x0020,22},
          {0x100000,188}
        };
        uint32_t now=d.buttons;
        for(const auto& m:map){
            bool before=(previous&m.mask)!=0,after=(now&m.mask)!=0;
            if(before!=after&&!send_button(m.key,after,out))return false;
        }
        previous=now;
        auto norm=[](unsigned char v){return std::clamp((float(int(v)-128))/127.f,-1.f,1.f);};
        float n_lx=norm(d.leftStick.x),n_ly=-norm(d.leftStick.y);
        float n_rx=norm(d.rightStick.x),n_ry=-norm(d.rightStick.y);
        float n_lt=std::clamp(float(d.analogButtons.l2)/255.f,0.f,1.f);
        float n_rt=std::clamp(float(d.analogButtons.r2)/255.f,0.f,1.f);
        auto changed=[](float a,float b){return std::fabs(a-b)>0.004f;};
        if(changed(n_lx,lx)||changed(n_ly,ly)){
            if(!send_axis(0,n_lx,n_ly,0.f,out))return false;lx=n_lx;ly=n_ly;
        }
        if(changed(n_rx,rx)||changed(n_ry,ry)){
            if(!send_axis(11,n_rx,n_ry,0.f,out))return false;rx=n_rx;ry=n_ry;
        }
        if(changed(n_lt,lt)){if(!send_axis(17,0.f,0.f,n_lt,out))return false;lt=n_lt;}
        if(changed(n_rt,rt)){if(!send_axis(18,0.f,0.f,n_rt,out))return false;rt=n_rt;}
        return true;
    }
};
'''
    assert s.count("namespace {") >= 1
    s=s.replace("namespace {","namespace {"+chr(10)+helper,1)
    open_anchor='''                            cordial::diagnostic_report(out,"INPUT pad opened direct=%d; dpad=pointer cross=click circle=back\\n",direct_pad);'''
    assert s.count(open_anchor)==1,"pad-open anchor changed"
    s=s.replace(open_anchor,open_anchor+'''
                            if(direct_pad){
                                native_gamepad_ready=native_gamepad.connect(vm->GetJNIEnv(),guest,out);
                            }''',1)
    # Declare the bridge before pad setup so both setup and polling can use it.
    decl='''                    int pad_handle=-1;'''
    assert s.count(decl)==1
    s=s.replace(decl,decl+'''
                    NativeGamepadBridge native_gamepad;
                    bool native_gamepad_ready=false;''',1)
    # Reconnect on hotplug and deliver native state on every active poll.
    status_anchor='''                                if(status!=pad_status){cordial::diagnostic_report(out,"INPUT pad status read=%d connected=%u\\n",result,unsigned(data.connected));pad_status=status;}'''
    assert s.count(status_anchor)==1
    s=s.replace(status_anchor,status_anchor+'''
                                if(direct_pad){
                                    if(result>=0&&data.connected&&!native_gamepad.connected&&!native_gamepad.attempted)
                                        native_gamepad_ready=native_gamepad.connect(vm->GetJNIEnv(),guest,out);
                                    else if((result<0||!data.connected)&&native_gamepad.connected)
                                        native_gamepad.disconnect(out);
                                    if(native_gamepad.connected&&!native_gamepad.update(data,out)){
                                        cordial::diagnostic_report(out,"NATIVE_GAMEPAD event dispatch failed; disconnecting bridge\\n");
                                        native_gamepad.disconnect(out);native_gamepad_ready=false;
                                    }
                                }''',1)
    old='''                                if(in_gameplay){
                                    if(!gameplay.keys(active?data.buttons:0,active?data.leftStick.x:128,
                                                      active?data.leftStick.y:128,send_pad_key))return 1;
                                    data.leftStick.x=data.leftStick.y=128; // D-pad still moves the UI pointer.
                                    const float scale=500.f*std::clamp(dt,0.f,.1f);
                                    const float dx=active?cordial::GameplayPad::look(data.rightStick.x)*scale:0;
                                    const float dy=active?cordial::GameplayPad::look(data.rightStick.y)*scale:0;
                                    const bool turn=dx!=0 || dy!=0;
                                    if(turn || looking){
                                        if(!activity->pointer_input(input_exports,pointer.x,pointer.y,dx,dy,turn,-1,-1,
                                                                    turn==looking?-1:int(turn)))return 1;
                                        if(turn!=looking)cordial::diagnostic_report(out,"INPUT gameplay camera=%d\\n",turn);
                                        looking=turn;
                                    }else if(gameplay.held && pointer_sent){
                                        if(!activity->pointer_input(input_exports,pointer.x,pointer.y,0,0,true,-1,-1))return 1;
                                    }
                                }else{'''
    new='''                                if(in_gameplay){
                                    if(!native_gamepad_ready){
                                        if(!gameplay.keys(active?data.buttons:0,active?data.leftStick.x:128,
                                                          active?data.leftStick.y:128,send_pad_key))return 1;
                                        data.leftStick.x=data.leftStick.y=128;
                                        const float scale=500.f*std::clamp(dt,0.f,.1f);
                                        const float dx=active?cordial::GameplayPad::look(data.rightStick.x)*scale:0;
                                        const float dy=active?cordial::GameplayPad::look(data.rightStick.y)*scale:0;
                                        const bool turn=dx!=0 || dy!=0;
                                        if(turn || looking){
                                            if(!activity->pointer_input(input_exports,pointer.x,pointer.y,dx,dy,turn,-1,-1,
                                                                        turn==looking?-1:int(turn)))return 1;
                                            looking=turn;
                                        }
                                    }else if(!gameplay.keys(0,128,128,send_pad_key))return 1;
                                }else{'''
    assert s.count(old)==1,"gameplay input block changed"
    s=s.replace(old,new,1)
    r3_anchor='''                                if(r3 && !prev_r3){'''
    assert s.count(r3_anchor)==1,"R3 cursor override anchor changed"
    s=s.replace(r3_anchor,'''                                if(!native_gamepad_ready && r3 && !prev_r3){''',1)
    oldptr='''                            auto change=pointer.update(result>=0&&data.connected,data.buttons,data.leftStick.x,data.leftStick.y,dt);
                            if(!pointer_sent||change.moved||change.click_changed||change.back_changed){
                                if(!activity->pointer_input(input_exports,change.x,change.y,change.dx,change.dy,!pointer_sent||change.moved,change.click_changed?int(change.click):-1,change.back_changed?int(change.back):-1)){cordial::diagnostic_report(out,"FAIL input dispatch: %s\\n",activity->error());return 1;}
                                pointer_sent=true;control_pointer_known=true;control_pointer_x=change.x;control_pointer_y=change.y;++input_events;
                                cordial::diagnostic_report(out,"INPUT %s x=%.1f y=%.1f click=%d back=%d\\n",scripted_click?"synthetic-test":"scePad",change.x,change.y,change.click_changed?int(change.click):-1,change.back_changed?int(change.back):-1);
                            }'''
    newptr='''                            const bool native_gameplay=direct_pad&&native_gamepad_ready&&experience_started>0&&!cursor_mode;
                            if(!native_gameplay && (!native_gamepad_ready || cursor_mode)){
                                auto change=pointer.update(result>=0&&data.connected,data.buttons,data.leftStick.x,data.leftStick.y,dt);
                                if(!pointer_sent||change.moved||change.click_changed||change.back_changed){
                                    if(!activity->pointer_input(input_exports,change.x,change.y,change.dx,change.dy,!pointer_sent||change.moved,change.click_changed?int(change.click):-1,change.back_changed?int(change.back):-1)){cordial::diagnostic_report(out,"FAIL input dispatch: %s\\n",activity->error());return 1;}
                                    pointer_sent=true;control_pointer_known=true;control_pointer_x=change.x;control_pointer_y=change.y;++input_events;
                                    cordial::diagnostic_report(out,"INPUT %s x=%.1f y=%.1f click=%d back=%d\\n",scripted_click?"synthetic-test":"scePad",change.x,change.y,change.click_changed?int(change.click):-1,change.back_changed?int(change.back):-1);
                                }
                            }'''
    assert s.count(oldptr)==1,"pointer dispatch block changed"
    s=s.replace(oldptr,newptr,1)
    p.write_text(s,encoding="utf-8",newline="")
    check=p.read_text(encoding="utf-8")
    for marker in ["struct NativeGamepadBridge","NativeInputInterface_nativeGamepadConnectEventWithGamepadType",
                   "SOURCE_GAMEPAD_JOYSTICK","native_gamepad.update(data,out)","NATIVE_GAMEPAD bridge connected",
                   "const bool native_gameplay=direct_pad"]:
        assert marker in check, "post-patch check failed: "+marker
    print("PASS: native PS4 gamepad bridge inserted; six JNI exports, PlayStation type 1, buttons, sticks, triggers, hotplug and release paths.")
    return 0
if __name__=="__main__":
    raise SystemExit(main())
