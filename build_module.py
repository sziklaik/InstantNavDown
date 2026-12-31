#!/usr/bin/env python3
import os, struct, hashlib, zlib, zipfile, subprocess, shutil
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / 'out'
OUT.mkdir(exist_ok=True)

PACKAGE = 'dev.instantnav.redmagic'
ENTRY_CLASS = 'dev.nav.Hook'
ENTRY_DESC = 'Ldev/nav/Hook;'
SYSTEMUI = 'com.android.systemui'
KEYBUTTON_CLASSES = (
    'com.android.systemui.navigationbar.buttons.KeyButtonView',
    'com.android.systemui.navigationbar.views.buttons.KeyButtonView',
    'com.android.systemui.statusbar.policy.KeyButtonView',
)
RECENTS_NAMES = (
    'recent_apps',
    'recent_apps_button',
    'recents',
    'recents_button',
    'recent_button',
    'nav_recent',
    'navigation_recent',
    'navigation_recent_apps',
)
VERSION_CODE = 2
VERSION_NAME = '1.1'

# -------------------------
# Helpers
# -------------------------
def uleb128(n: int) -> bytes:
    out = bytearray()
    while True:
        b = n & 0x7f
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            break
    return bytes(out)


def align_buf(buf: bytearray, alignment: int):
    while len(buf) % alignment:
        buf.append(0)


def p16(v): return struct.pack('<H', v & 0xffff)
def p32(v): return struct.pack('<I', v & 0xffffffff)

# -------------------------
# Tiny DEX assembler
# -------------------------
@dataclass(frozen=True)
class Proto:
    ret: str
    params: tuple

@dataclass(frozen=True)
class MethodRef:
    cls: str
    name: str
    proto: Proto

@dataclass(frozen=True)
class FieldRef:
    cls: str
    name: str
    typ: str

class Asm:
    def __init__(self):
        self.u = []
        self.labels = {}
        self.fixups = []

    def pos(self): return len(self.u)
    def label(self, name):
        if name in self.labels:
            raise ValueError('duplicate label '+name)
        self.labels[name] = self.pos()
    def emit(self, *units): self.u.extend(x & 0xffff for x in units)

    def return_void(self): self.emit(0x000e)
    def return_reg(self, a): self.emit(0x000f | (a << 8))
    def move_result(self, a): self.emit(0x000a | (a << 8))
    def move_result_object(self, a): self.emit(0x000c | (a << 8))

    def const4(self, a, lit):
        if not -8 <= lit <= 7: raise ValueError(('const4',lit))
        self.emit(0x12 | (a << 8) | ((lit & 0xf) << 12))
    def const16(self, a, lit):
        self.emit(0x13 | (a << 8), lit)
    def const32(self, a, lit):
        v = lit & 0xffffffff
        self.emit(0x14 | (a << 8), v & 0xffff, (v >> 16) & 0xffff)
    def const_string(self, a, idx): self.emit(0x1a | (a << 8), idx)
    def const_class(self, a, idx): self.emit(0x1c | (a << 8), idx)
    def check_cast(self, a, idx): self.emit(0x1f | (a << 8), idx)
    def new_array(self, a, b, type_idx): self.emit(0x23 | (a << 8) | (b << 12), type_idx)

    def aget_object(self, a,b,c): self.emit(0x46 | (a << 8), b | (c << 8))
    def aput_object(self, a,b,c): self.emit(0x4d | (a << 8), b | (c << 8))
    def iget_object(self, a,b,field_idx): self.emit(0x54 | (a << 8) | (b << 12), field_idx)

    def invoke(self, opcode, method_idx, regs):
        if len(regs) > 5 or any(r > 15 for r in regs):
            raise ValueError(('invoke regs', regs))
        rr = list(regs) + [0]*(5-len(regs))
        c,d,e,f,g = rr[0],rr[1],rr[2],rr[3],rr[4]
        self.emit(opcode | (g << 8) | (len(regs) << 12), method_idx,
                  c | (d << 4) | (e << 8) | (f << 12))
    def invoke_virtual(self, midx, regs): self.invoke(0x6e,midx,regs)
    def invoke_direct(self, midx, regs): self.invoke(0x70,midx,regs)
    def invoke_static(self, midx, regs): self.invoke(0x71,midx,regs)
    def invoke_interface(self, midx, regs): self.invoke(0x72,midx,regs)

    def if_eq(self,a,b,label):
        p=self.pos(); self.emit(0x32 | (a<<8) | (b<<12),0); self.fixups.append((p+1,p,label,16))
    def if_ne(self,a,b,label):
        p=self.pos(); self.emit(0x33 | (a<<8) | (b<<12),0); self.fixups.append((p+1,p,label,16))
    def if_eqz(self,a,label):
        p=self.pos(); self.emit(0x38 | (a<<8),0); self.fixups.append((p+1,p,label,16))
    def if_nez(self,a,label):
        p=self.pos(); self.emit(0x39 | (a<<8),0); self.fixups.append((p+1,p,label,16))
    def goto16(self,label):
        p=self.pos(); self.emit(0x29,0); self.fixups.append((p+1,p,label,16))

    def finish(self):
        for loc, origin, label, bits in self.fixups:
            target=self.labels[label]
            off=target-origin
            if bits==16:
                if not -32768 <= off <= 32767: raise ValueError('branch too far')
                self.u[loc]=off & 0xffff
        return self.u

class DexBuilder:
    def __init__(self):
        self.t_obj='Ljava/lang/Object;'
        self.t_str='Ljava/lang/String;'
        self.t_cls='Ljava/lang/Class;'
        self.t_cl='Ljava/lang/ClassLoader;'
        self.t_objarr='[Ljava/lang/Object;'
        self.t_void='V'; self.t_bool='Z'; self.t_int='I'
        self.t_motion='Landroid/view/MotionEvent;'
        self.t_view='Landroid/view/View;'
        self.t_resources='Landroid/content/res/Resources;'
        self.t_field='Ljava/lang/reflect/Field;'
        self.t_listener='Landroid/view/View$OnClickListener;'
        self.t_runnable='Ljava/lang/Runnable;'
        self.t_boolean='Ljava/lang/Boolean;'
        self.t_integer='Ljava/lang/Integer;'
        self.t_xhook='Lde/robv/android/xposed/XC_MethodHook;'
        self.t_xparam='Lde/robv/android/xposed/XC_MethodHook$MethodHookParam;'
        self.t_unhook='Lde/robv/android/xposed/XC_MethodHook$Unhook;'
        self.t_ixload='Lde/robv/android/xposed/IXposedHookLoadPackage;'
        self.t_loadparam='Lde/robv/android/xposed/callbacks/XC_LoadPackage$LoadPackageParam;'
        self.t_helpers='Lde/robv/android/xposed/XposedHelpers;'

        P=lambda r,*p: Proto(r,tuple(p))
        M=lambda c,n,r,*p: MethodRef(c,n,P(r,*p))
        F=lambda c,n,t: FieldRef(c,n,t)

        self.methods = [
            M(ENTRY_DESC,'<init>',self.t_void),
            M(ENTRY_DESC,'afterHookedMethod',self.t_void,self.t_xparam),
            M(ENTRY_DESC,'beforeHookedMethod',self.t_void,self.t_xparam),
            M(ENTRY_DESC,'cancelLongPress',self.t_void,self.t_view),
            M(ENTRY_DESC,'fireDown',self.t_void,self.t_view),
            M(ENTRY_DESC,'handleLoadPackage',self.t_void,self.t_loadparam),
            M(ENTRY_DESC,'hookClass',self.t_void,self.t_str,self.t_cl),
            M(ENTRY_DESC,'isRecents',self.t_bool,self.t_view),
            M(ENTRY_DESC,'isTarget',self.t_bool,self.t_view),
            M(self.t_xhook,'<init>',self.t_void),
            M(self.t_str,'equals',self.t_bool,self.t_obj),
            M(self.t_helpers,'findAndHookMethod',self.t_unhook,self.t_str,self.t_cl,self.t_str,self.t_objarr),
            M(self.t_helpers,'findAndHookMethod',self.t_unhook,self.t_cls,self.t_str,self.t_objarr),
            M(self.t_helpers,'findClassIfExists',self.t_cls,self.t_str,self.t_cl),
            M(self.t_helpers,'findFieldIfExists',self.t_field,self.t_cls,self.t_str),
            M(self.t_motion,'getActionMasked',self.t_int),
            M(self.t_helpers,'getIntField',self.t_int,self.t_obj,self.t_str),
            M(self.t_view,'getId',self.t_int),
            M(self.t_view,'getResources',self.t_resources),
            M(self.t_resources,'getIdentifier',self.t_int,self.t_str,self.t_str,self.t_str),
            M(self.t_view,'performClick',self.t_bool),
            M(self.t_view,'setPressed',self.t_void,self.t_bool),
            M(self.t_helpers,'getObjectField',self.t_obj,self.t_obj,self.t_str),
            M(self.t_view,'removeCallbacks',self.t_bool,self.t_runnable),
            M(self.t_xparam,'setResult',self.t_void,self.t_obj),
            M(self.t_boolean,'valueOf',self.t_boolean,self.t_bool),
            M(self.t_integer,'valueOf',self.t_integer,self.t_int),
            M(self.t_helpers,'callMethod',self.t_obj,self.t_obj,self.t_str,self.t_objarr),
            M(self.t_listener,'onClick',self.t_void,self.t_view),
            M(self.t_view,'sendAccessibilityEvent',self.t_void,self.t_int),
        ]
        self.fields = [
            F(self.t_loadparam,'packageName',self.t_str),
            F(self.t_loadparam,'classLoader',self.t_cl),
            F(self.t_xparam,'args',self.t_objarr),
            F(self.t_xparam,'thisObject',self.t_obj),
        ]
        self.const_strings = [
            SYSTEMUI, *KEYBUTTON_CLASSES, *RECENTS_NAMES, 'id', 'onTouchEvent', 'mCode',
            'mCheckLongPress', 'sendEvent', 'mOnClickListener'
        ]

        types={ENTRY_DESC,self.t_obj,self.t_str,self.t_cls,self.t_cl,self.t_objarr,self.t_void,self.t_bool,self.t_int,
               self.t_motion,self.t_view,self.t_resources,self.t_field,self.t_listener,self.t_runnable,self.t_boolean,self.t_integer,self.t_xhook,
               self.t_xparam,self.t_unhook,self.t_ixload,self.t_loadparam,self.t_helpers}
        for m in self.methods:
            types.add(m.cls); types.add(m.proto.ret); types.update(m.proto.params)
        for f in self.fields:
            types.add(f.cls); types.add(f.typ)
        self.types=sorted(types)

        protos={m.proto for m in self.methods}
        self.protos=list(protos)

        strings=set(self.types)
        strings.update(self.const_strings)
        strings.update(m.name for m in self.methods)
        strings.update(f.name for f in self.fields)
        for pr in self.protos:
            strings.add(self.shorty(pr))
        self.strings=sorted(strings)
        self.sidx={s:i for i,s in enumerate(self.strings)}
        self.types.sort(key=lambda s:self.sidx[s])
        self.tidx={s:i for i,s in enumerate(self.types)}

        self.protos.sort(key=lambda p:(self.tidx[p.ret],tuple(self.tidx[x] for x in p.params)))
        self.pidx={p:i for i,p in enumerate(self.protos)}
        self.fields.sort(key=lambda f:(self.tidx[f.cls],self.sidx[f.name],self.tidx[f.typ]))
        self.fidx={f:i for i,f in enumerate(self.fields)}
        self.methods.sort(key=lambda m:(self.tidx[m.cls],self.sidx[m.name],self.pidx[m.proto]))
        self.midx={m:i for i,m in enumerate(self.methods)}

        self.own={m.name:m for m in self.methods if m.cls==ENTRY_DESC}

    @staticmethod
    def shorty(pr):
        def c(t): return t if t in ('V','Z','B','S','C','I','J','F','D') else 'L'
        return c(pr.ret)+''.join(c(x) for x in pr.params)

    def M(self, cls,name,ret,*params): return self.midx[MethodRef(cls,name,Proto(ret,tuple(params)))]
    def F(self, cls,name,typ): return self.fidx[FieldRef(cls,name,typ)]

    def code_constructor(self):
        a=Asm(); p0=0
        a.invoke_direct(self.M(self.t_xhook,'<init>',self.t_void),[p0]); a.return_void()
        return 1,1,1,a.finish()

    def code_handle(self):
        # regs v0..v3 local, p0=v4 p1=v5
        a=Asm(); p0=4; p1=5
        a.iget_object(0,p1,self.F(self.t_loadparam,'packageName',self.t_str))
        a.const_string(1,self.sidx[SYSTEMUI])
        a.invoke_virtual(self.M(self.t_str,'equals',self.t_bool,self.t_obj),[1,0])
        a.move_result(0)
        a.if_eqz(0,'ret')
        a.iget_object(1,p1,self.F(self.t_loadparam,'classLoader',self.t_cl))
        for cls in KEYBUTTON_CLASSES:
            a.const_string(0,self.sidx[cls])
            a.invoke_direct(self.M(ENTRY_DESC,'hookClass',self.t_void,self.t_str,self.t_cl),[p0,0,1])
        a.label('ret'); a.return_void()
        return 6,2,3,a.finish()

    def code_hook_class(self):
        # locals v0..v5, p0=v6 p1=v7 p2=v8
        a=Asm(); p0=6; p1=7; p2=8
        a.invoke_static(self.M(self.t_helpers,'findClassIfExists',self.t_cls,self.t_str,self.t_cl),[p1,p2])
        a.move_result_object(0)
        a.if_eqz(0,'ret')
        a.const_string(1,self.sidx['mCode'])
        a.invoke_static(self.M(self.t_helpers,'findFieldIfExists',self.t_field,self.t_cls,self.t_str),[0,1])
        a.move_result_object(2)
        a.if_eqz(2,'ret')
        a.const_string(1,self.sidx['mCheckLongPress'])
        a.invoke_static(self.M(self.t_helpers,'findFieldIfExists',self.t_field,self.t_cls,self.t_str),[0,1])
        a.move_result_object(2)
        a.if_eqz(2,'ret')
        a.const_string(1,self.sidx['onTouchEvent'])
        a.const4(2,2)
        a.new_array(3,2,self.tidx[self.t_objarr])
        a.const4(4,0)
        a.const_class(5,self.tidx[self.t_motion])
        a.aput_object(5,3,4)
        a.const4(4,1)
        a.aput_object(p0,3,4)
        a.invoke_static(self.M(self.t_helpers,'findAndHookMethod',self.t_unhook,self.t_cls,self.t_str,self.t_objarr),[0,1,3])
        a.label('ret'); a.return_void()
        return 9,3,4,a.finish()

    def code_is_recents(self):
        # locals v0..v4, p0=v5 p1=v6
        a=Asm(); p1=6
        a.invoke_virtual(self.M(self.t_view,'getId',self.t_int),[p1]); a.move_result(0)
        a.if_eqz(0,'no')
        a.invoke_virtual(self.M(self.t_view,'getResources',self.t_resources),[p1]); a.move_result_object(1)
        for i,name in enumerate(RECENTS_NAMES):
            nxt=f'next_{i}'
            a.const_string(2,self.sidx[name])
            a.const_string(3,self.sidx['id'])
            a.const_string(4,self.sidx[SYSTEMUI])
            a.invoke_virtual(self.M(self.t_resources,'getIdentifier',self.t_int,self.t_str,self.t_str,self.t_str),[1,2,3,4])
            a.move_result(2)
            a.if_eqz(2,nxt)
            a.if_eq(0,2,'yes')
            a.label(nxt)
        a.label('no'); a.const4(0,0); a.return_reg(0)
        a.label('yes'); a.const4(0,1); a.return_reg(0)
        return 7,2,4,a.finish()


    def code_is_target(self):
        # regs v0,v1 local; p0=v2,p1=v3
        a=Asm(); p0=2; p1=3
        a.const_string(0,self.sidx['mCode'])
        a.invoke_static(self.M(self.t_helpers,'getIntField',self.t_int,self.t_obj,self.t_str),[p1,0])
        a.move_result(0)
        a.const4(1,3); a.if_eq(0,1,'yes')
        a.const4(1,4); a.if_eq(0,1,'yes')
        a.const16(1,187); a.if_eq(0,1,'yes')
        a.if_nez(0,'no')
        a.invoke_direct(self.M(ENTRY_DESC,'isRecents',self.t_bool,self.t_view),[p0,p1]); a.move_result(0)
        a.return_reg(0)
        a.label('yes'); a.const4(0,1); a.return_reg(0)
        a.label('no'); a.const4(0,0); a.return_reg(0)
        return 4,2,2,a.finish()

    def code_cancel(self):
        # v0 local; p0=v2 p1=v3 (leave v1 spare)
        a=Asm(); p1=3
        a.const_string(0,self.sidx['mCheckLongPress'])
        a.invoke_static(self.M(self.t_helpers,'getObjectField',self.t_obj,self.t_obj,self.t_str),[p1,0])
        a.move_result_object(0)
        a.check_cast(0,self.tidx[self.t_runnable])
        a.invoke_virtual(self.M(self.t_view,'removeCallbacks',self.t_bool,self.t_runnable),[p1,0])
        a.return_void()
        return 4,2,2,a.finish()

    def code_fire(self):
        # locals v0..v4; p0=v5,p1=v6
        a=Asm(); p1=6
        a.const_string(0,self.sidx['mCode'])
        a.invoke_static(self.M(self.t_helpers,'getIntField',self.t_int,self.t_obj,self.t_str),[p1,0])
        a.move_result(0)
        a.if_eqz(0,'recent')
        a.const4(1,3); a.if_eq(0,1,'key')
        a.const4(1,4); a.if_eq(0,1,'key')
        a.const16(1,187); a.if_ne(0,1,'ret')
        a.label('key')
        # Object[]{Integer.valueOf(KeyEvent.ACTION_UP=1), Integer.valueOf(0)}
        a.const4(0,2); a.new_array(1,0,self.tidx[self.t_objarr])
        a.const4(0,1); a.invoke_static(self.M(self.t_integer,'valueOf',self.t_integer,self.t_int),[0]); a.move_result_object(2)
        a.const4(3,0); a.aput_object(2,1,3)
        a.const4(0,0); a.invoke_static(self.M(self.t_integer,'valueOf',self.t_integer,self.t_int),[0]); a.move_result_object(2)
        a.const4(3,1); a.aput_object(2,1,3)
        a.const_string(0,self.sidx['sendEvent'])
        a.invoke_static(self.M(self.t_helpers,'callMethod',self.t_obj,self.t_obj,self.t_str,self.t_objarr),[p1,0,1])
        a.const4(0,1); a.invoke_virtual(self.M(self.t_view,'sendAccessibilityEvent',self.t_void,self.t_int),[p1,0])
        a.goto16('ret')
        a.label('recent')
        a.invoke_virtual(self.M(self.t_view,'performClick',self.t_bool),[p1])
        a.label('ret'); a.return_void()
        return 7,2,3,a.finish()

    def code_before(self):
        # locals v0..v3; p0=v5 p1=v6 (v4 spare)
        a=Asm(); p0=5; p1=6
        a.iget_object(0,p1,self.F(self.t_xparam,'args',self.t_objarr))
        a.const4(1,0); a.aget_object(0,0,1); a.check_cast(0,self.tidx[self.t_motion])
        a.invoke_virtual(self.M(self.t_motion,'getActionMasked',self.t_int),[0]); a.move_result(0)
        a.const4(1,1); a.if_eq(0,1,'release')
        a.const4(1,3); a.if_ne(0,1,'ret')
        a.label('release')
        a.iget_object(0,p1,self.F(self.t_xparam,'thisObject',self.t_obj)); a.check_cast(0,self.tidx[self.t_view])
        a.invoke_direct(self.M(ENTRY_DESC,'isTarget',self.t_bool,self.t_view),[p0,0]); a.move_result(1)
        a.if_eqz(1,'ret')
        a.const4(1,0); a.invoke_virtual(self.M(self.t_view,'setPressed',self.t_void,self.t_bool),[0,1])
        a.invoke_direct(self.M(ENTRY_DESC,'cancelLongPress',self.t_void,self.t_view),[p0,0])
        a.const4(0,1); a.invoke_static(self.M(self.t_boolean,'valueOf',self.t_boolean,self.t_bool),[0]); a.move_result_object(0)
        a.invoke_virtual(self.M(self.t_xparam,'setResult',self.t_void,self.t_obj),[p1,0])
        a.label('ret'); a.return_void()
        return 7,2,2,a.finish()

    def code_after(self):
        # locals v0..v2; p0=v4 p1=v5 (v3 spare)
        a=Asm(); p0=4; p1=5
        a.iget_object(0,p1,self.F(self.t_xparam,'args',self.t_objarr))
        a.const4(1,0); a.aget_object(0,0,1); a.check_cast(0,self.tidx[self.t_motion])
        a.invoke_virtual(self.M(self.t_motion,'getActionMasked',self.t_int),[0]); a.move_result(0)
        a.if_nez(0,'ret')
        a.iget_object(0,p1,self.F(self.t_xparam,'thisObject',self.t_obj)); a.check_cast(0,self.tidx[self.t_view])
        a.invoke_direct(self.M(ENTRY_DESC,'isTarget',self.t_bool,self.t_view),[p0,0]); a.move_result(1)
        a.if_eqz(1,'ret')
        a.invoke_direct(self.M(ENTRY_DESC,'cancelLongPress',self.t_void,self.t_view),[p0,0])
        a.invoke_direct(self.M(ENTRY_DESC,'fireDown',self.t_void,self.t_view),[p0,0])
        a.label('ret'); a.return_void()
        return 6,2,2,a.finish()

    def build(self):
        # section sizes/offsets
        header_size=0x70
        off=header_size
        string_ids_off=off; off += 4*len(self.strings)
        type_ids_off=off; off += 4*len(self.types)
        proto_ids_off=off; off += 12*len(self.protos)
        field_ids_off=off; off += 8*len(self.fields)
        method_ids_off=off; off += 8*len(self.methods)
        class_defs_off=off; off += 32
        if off % 4: off=(off+3)&~3
        data_off=off
        data=bytearray()
        abspos=lambda: data_off+len(data)

        # type lists (proto params + interfaces)
        needed=set(tuple(self.tidx[x] for x in p.params) for p in self.protos if p.params)
        iface_tuple=(self.tidx[self.t_ixload],)
        needed.add(iface_tuple)
        type_list_off={}
        type_list_first=None
        type_list_count=0
        for tup in sorted(needed):
            align_buf(data,4)
            if type_list_first is None: type_list_first=abspos()
            type_list_off[tup]=abspos(); type_list_count += 1
            data += p32(len(tup))
            for x in tup: data += p16(x)
            if len(tup)&1: data += p16(0)

        # string data
        string_data_off=[]
        string_first=None
        for s in self.strings:
            if string_first is None: string_first=abspos()
            string_data_off.append(abspos())
            enc=s.encode('utf-8')
            data += uleb128(len(s)) + enc + b'\x00'

        # code items
        code_generators={
            '<init>':self.code_constructor,
            'handleLoadPackage':self.code_handle,
            'hookClass':self.code_hook_class,
            'isRecents':self.code_is_recents,
            'isTarget':self.code_is_target,
            'cancelLongPress':self.code_cancel,
            'fireDown':self.code_fire,
            'beforeHookedMethod':self.code_before,
            'afterHookedMethod':self.code_after,
        }
        code_off={}
        code_first=None
        code_count=0
        for name in sorted(code_generators, key=lambda n:self.midx[self.own[n]]):
            regs,ins,outs,units=code_generators[name]()
            align_buf(data,4)
            if code_first is None: code_first=abspos()
            code_off[name]=abspos(); code_count+=1
            data += struct.pack('<HHHHII',regs,ins,outs,0,0,len(units))
            data += struct.pack('<'+'H'*len(units),*units)

        # class_data item
        class_data_off=abspos()
        direct_names=['<init>','cancelLongPress','fireDown','hookClass','isRecents','isTarget']
        virtual_names=['afterHookedMethod','beforeHookedMethod','handleLoadPackage']
        directs=sorted((self.midx[self.own[n]],n) for n in direct_names)
        virtuals=sorted((self.midx[self.own[n]],n) for n in virtual_names)
        data += uleb128(0)+uleb128(0)+uleb128(len(directs))+uleb128(len(virtuals))
        prev=0
        for idx,n in directs:
            flags=0x10001 if n=='<init>' else 0x2
            data += uleb128(idx-prev)+uleb128(flags)+uleb128(code_off[n]); prev=idx
        prev=0
        for idx,n in virtuals:
            flags=0x1 if n=='handleLoadPackage' else 0x4
            data += uleb128(idx-prev)+uleb128(flags)+uleb128(code_off[n]); prev=idx

        class_data_first=class_data_off
        # map list will be last
        align_buf(data,4)
        map_off=abspos()
        # map entries sorted by absolute offset
        map_entries=[
            (0x0000,1,0),
            (0x0001,len(self.strings),string_ids_off),
            (0x0002,len(self.types),type_ids_off),
            (0x0003,len(self.protos),proto_ids_off),
            (0x0004,len(self.fields),field_ids_off),
            (0x0005,len(self.methods),method_ids_off),
            (0x0006,1,class_defs_off),
            (0x1001,type_list_count,type_list_first),
            (0x2002,len(self.strings),string_first),
            (0x2001,code_count,code_first),
            (0x2000,1,class_data_first),
            (0x1000,1,map_off),
        ]
        map_entries=sorted(map_entries,key=lambda x:x[2])
        data += p32(len(map_entries))
        for typ,count,ofs in map_entries:
            data += struct.pack('<HHII',typ,0,count,ofs)

        file_size=data_off+len(data)
        data_size=len(data)

        # Header / ids
        out=bytearray(file_size)
        out[0:8]=b'dex\n035\x00'
        # checksum/signature later
        struct.pack_into('<20I',out,0x20,
            file_size,0x70,0x12345678,0,0,map_off,
            len(self.strings),string_ids_off,
            len(self.types),type_ids_off,
            len(self.protos),proto_ids_off,
            len(self.fields),field_ids_off,
            len(self.methods),method_ids_off,
            1,class_defs_off,
            data_size,data_off)
        for i,ofs in enumerate(string_data_off): struct.pack_into('<I',out,string_ids_off+4*i,ofs)
        for i,t in enumerate(self.types): struct.pack_into('<I',out,type_ids_off+4*i,self.sidx[t])
        for i,p in enumerate(self.protos):
            params=tuple(self.tidx[x] for x in p.params)
            poff=type_list_off.get(params,0)
            struct.pack_into('<III',out,proto_ids_off+12*i,self.sidx[self.shorty(p)],self.tidx[p.ret],poff)
        for i,f in enumerate(self.fields):
            struct.pack_into('<HHI',out,field_ids_off+8*i,self.tidx[f.cls],self.tidx[f.typ],self.sidx[f.name])
        for i,m in enumerate(self.methods):
            struct.pack_into('<HHI',out,method_ids_off+8*i,self.tidx[m.cls],self.pidx[m.proto],self.sidx[m.name])
        # class def
        struct.pack_into('<8I',out,class_defs_off,
            self.tidx[ENTRY_DESC],0x11,self.tidx[self.t_xhook],type_list_off[iface_tuple],
            0xffffffff,0,class_data_off,0)
        out[data_off:]=data
        sig=hashlib.sha1(out[32:]).digest(); out[12:32]=sig
        checksum=zlib.adler32(out[12:]) & 0xffffffff; struct.pack_into('<I',out,8,checksum)
        return bytes(out)

# -------------------------
# Binary AndroidManifest.xml (AXML)
# -------------------------
RES_XML_TYPE=0x0003
RES_STRING_POOL_TYPE=0x0001
RES_XML_RESOURCE_MAP_TYPE=0x0180
RES_XML_START_NAMESPACE_TYPE=0x0100
RES_XML_END_NAMESPACE_TYPE=0x0101
RES_XML_START_ELEMENT_TYPE=0x0102
RES_XML_END_ELEMENT_TYPE=0x0103
TYPE_STRING=0x03
TYPE_INT_DEC=0x10
TYPE_INT_BOOLEAN=0x12
NO_INDEX=0xffffffff
ANDROID_URI='http://schemas.android.com/apk/res/android'
ANDROID_PREFIX='android'

ATTR_RES={
    'label':0x01010001,
    'name':0x01010003,
    'value':0x01010024,
    'minSdkVersion':0x0101020c,
    'versionCode':0x0101021b,
    'versionName':0x0101021c,
    'targetSdkVersion':0x01010270,
}

def enc_len8(n):
    if n>0x7fff: raise ValueError('too long')
    return bytes([(n>>8)|0x80,n&0xff]) if n>0x7f else bytes([n])

def string_pool(strings):
    # Keep insertion order; AXML doesn't require sorted strings.
    offsets=[]; blob=bytearray()
    for s in strings:
        offsets.append(len(blob))
        b=s.encode('utf-8')
        blob += enc_len8(len(s)) + enc_len8(len(b)) + b + b'\x00'
    while len(blob)%4: blob.append(0)
    header_size=28; strings_start=header_size+4*len(strings)
    size=strings_start+len(blob)
    out=bytearray(struct.pack('<HHI5I',RES_STRING_POOL_TYPE,header_size,size,len(strings),0,0x100,strings_start,0))
    out += b''.join(p32(x) for x in offsets)+blob
    return bytes(out)

def xml_node_header(typ,size,line=1):
    return struct.pack('<HHIII',typ,16,size,line,NO_INDEX)

def start_ns(prefix_idx,uri_idx,line=1):
    return xml_node_header(RES_XML_START_NAMESPACE_TYPE,24,line)+struct.pack('<II',prefix_idx,uri_idx)

def end_ns(prefix_idx,uri_idx,line=1):
    return xml_node_header(RES_XML_END_NAMESPACE_TYPE,24,line)+struct.pack('<II',prefix_idx,uri_idx)

def start_elem(ns_idx,name_idx,attrs,line=1):
    # attrs: (ns,name,raw,type,data)
    size=36+20*len(attrs)
    out=bytearray(xml_node_header(RES_XML_START_ELEMENT_TYPE,size,line))
    out += struct.pack('<IIHHHHHH',ns_idx,name_idx,20,20,len(attrs),0,0,0)
    for ans,aname,raw,typ,data in attrs:
        out += struct.pack('<IIIHBBI',ans,aname,raw,8,0,typ,data)
    return bytes(out)

def end_elem(ns_idx,name_idx,line=1):
    return xml_node_header(RES_XML_END_ELEMENT_TYPE,24,line)+struct.pack('<II',ns_idx,name_idx)

def build_manifest():
    vals=[
        ANDROID_PREFIX,ANDROID_URI,
        'manifest','package','uses-sdk','application','meta-data',
        'versionCode','versionName','minSdkVersion','targetSdkVersion','label','name','value',
        PACKAGE,str(VERSION_CODE),VERSION_NAME,'23','28','Instant Nav Down',
        'xposedmodule','true',
        'xposeddescription','Universal 3-button navigation: Home, Back and Recents activate on touch-down.',
        'xposedminversion','82',
        'xposedscope',SYSTEMUI,
    ]
    # unique preserving order
    strings=[]
    for s in vals:
        if s not in strings: strings.append(s)
    idx={s:i for i,s in enumerate(strings)}
    sp=string_pool(strings)
    # Resource map covers all strings, 0 for non-framework attribute names.
    rmap=[0]*len(strings)
    for name,resid in ATTR_RES.items(): rmap[idx[name]]=resid
    rm=struct.pack('<HHI',RES_XML_RESOURCE_MAP_TYPE,8,8+4*len(rmap))+b''.join(p32(x) for x in rmap)
    auri=idx[ANDROID_URI]
    def A(name,raw=None,typ=TYPE_STRING,data=None):
        if raw is None: raw=''
        rawidx=idx[raw] if raw in idx else NO_INDEX
        if data is None:
            data=idx[raw] if typ==TYPE_STRING else 0
        return (auri,idx[name],rawidx,typ,data)
    def U(name,raw): return (NO_INDEX,idx[name],idx[raw],TYPE_STRING,idx[raw])
    chunks=[]; line=1
    chunks.append(start_ns(idx[ANDROID_PREFIX],auri,line)); line+=1
    chunks.append(start_elem(NO_INDEX,idx['manifest'],[
        U('package',PACKAGE),
        A('versionCode',str(VERSION_CODE),TYPE_INT_DEC,VERSION_CODE),
        A('versionName',VERSION_NAME,TYPE_STRING,idx[VERSION_NAME]),
    ],line)); line+=1
    chunks.append(start_elem(NO_INDEX,idx['uses-sdk'],[
        A('minSdkVersion','23',TYPE_INT_DEC,23),
        A('targetSdkVersion','28',TYPE_INT_DEC,28),
    ],line)); chunks.append(end_elem(NO_INDEX,idx['uses-sdk'],line)); line+=1
    chunks.append(start_elem(NO_INDEX,idx['application'],[
        A('label','Instant Nav Down',TYPE_STRING,idx['Instant Nav Down']),
    ],line)); line+=1
    metas=[
        ('xposedmodule','true',TYPE_INT_BOOLEAN,1),
        ('xposeddescription','Universal 3-button navigation: Home, Back and Recents activate on touch-down.',TYPE_STRING,idx['Universal 3-button navigation: Home, Back and Recents activate on touch-down.']),
        ('xposedminversion','82',TYPE_INT_DEC,82),
        ('xposedscope',SYSTEMUI,TYPE_STRING,idx[SYSTEMUI]),
    ]
    for n,v,t,d in metas:
        chunks.append(start_elem(NO_INDEX,idx['meta-data'],[
            A('name',n,TYPE_STRING,idx[n]),
            A('value',v,t,d),
        ],line)); chunks.append(end_elem(NO_INDEX,idx['meta-data'],line)); line+=1
    chunks.append(end_elem(NO_INDEX,idx['application'],line)); line+=1
    chunks.append(end_elem(NO_INDEX,idx['manifest'],line)); line+=1
    chunks.append(end_ns(idx[ANDROID_PREFIX],auri,line))
    body=sp+rm+b''.join(chunks)
    return struct.pack('<HHI',RES_XML_TYPE,8,8+len(body))+body

# -------------------------
# Build APK + source docs
# -------------------------
def write_sources():
    src=ROOT/'src'
    src.mkdir(exist_ok=True)
    (src/'xposed_init').write_text(ENTRY_CLASS+'\n',encoding='ascii')
    (ROOT/'README.txt').write_text(f'''Instant Nav Down 1.1

Purpose
  Makes the classic 3-button SystemUI navigation react on touch-down instead of finger release.

LSPosed scope
  {SYSTEMUI}

Behavior
  Home (KEYCODE_HOME / mCode 3): completes the key press immediately on ACTION_DOWN.
  Back (KEYCODE_BACK / mCode 4): same.
  Recents: resolves common SystemUI recents resource names at runtime and invokes performClick() on ACTION_DOWN.
  KEYCODE_APP_SWITCH / mCode 187 is also supported when an OEM uses it for Recents.
  ACTION_UP/ACTION_CANCEL are swallowed for matched navigation buttons.
  The long-press callback is removed immediately.

Compatibility strategy
  Tries these known AOSP KeyButtonView class locations:
    - com.android.systemui.navigationbar.buttons.KeyButtonView
    - com.android.systemui.navigationbar.views.buttons.KeyButtonView
    - com.android.systemui.statusbar.policy.KeyButtonView
  It only hooks a found class if mCode and mCheckLongPress are present.
  Recents IDs are resolved dynamically by resource name; no device-specific numeric resource ID is embedded.

Tested
  Red Magic 9 Pro / Android 14 / RedMagic OS SystemUI supplied by the user.

Install
  1. Install InstantNavDown-1.1.apk over 1.0 (same package/signing key).
  2. Enable it in LSPosed.
  3. Scope it ONLY to System UI / {SYSTEMUI}.
  4. Restart SystemUI or reboot.

Recovery
  If SystemUI behaves incorrectly, disable the module in LSPosed and reboot.

Notes
  This is compatibility-oriented, not a guarantee for every OEM ROM. OEMs that replace KeyButtonView entirely or rename the Recents resource beyond the included aliases will not be hooked correctly.
''',encoding='utf-8')

def build_apk():
    dex=DexBuilder().build()
    manifest=build_manifest()
    (OUT/'classes.dex').write_bytes(dex)
    (OUT/'AndroidManifest.xml').write_bytes(manifest)
    unsigned=OUT/'InstantNavDown-1.1-unsigned.apk'
    with zipfile.ZipFile(unsigned,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=9) as z:
        z.writestr('AndroidManifest.xml',manifest)
        z.writestr('classes.dex',dex)
        z.writestr('assets/xposed_init',ENTRY_CLASS+'\n')
    ks=ROOT/'instantnav-debug.jks'
    if not ks.exists():
        subprocess.run(['keytool','-genkeypair','-noprompt','-keystore',str(ks),'-storepass','android','-keypass','android',
                        '-alias','instantnav','-keyalg','RSA','-keysize','2048','-validity','10000',
                        '-dname','CN=InstantNavDown,O=Local,C=HU'],check=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
    signed=OUT/'InstantNavDown-1.1.apk'
    shutil.copy2(unsigned,signed)
    subprocess.run(['jarsigner','-keystore',str(ks),'-storepass','android','-keypass','android',
                    '-sigalg','SHA256withRSA','-digestalg','SHA-256',str(signed),'instantnav'],check=True,
                   stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
    return signed

if __name__=='__main__':
    write_sources()
    apk=build_apk()
    print(apk)
    print('sha256',hashlib.sha256(apk.read_bytes()).hexdigest())
