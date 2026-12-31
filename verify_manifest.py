#!/usr/bin/env python3
import struct,sys,zipfile
D=zipfile.ZipFile(sys.argv[1]).read('AndroidManifest.xml')
def u16(o):return struct.unpack_from('<H',D,o)[0]
def u32(o):return struct.unpack_from('<I',D,o)[0]
def len8(o):
 b=D[o];o+=1
 if b&0x80:return ((b&0x7f)<<8)|D[o],o+1
 return b,o
assert u16(0)==3
strings=[]; res=[]; o=8
while o<len(D):
 t=u16(o); hs=u16(o+2); sz=u32(o+4)
 if t==1:
  n=u32(o+8); flags=u32(o+16); st=u32(o+20)
  offs=[u32(o+hs+4*i) for i in range(n)]
  for off in offs:
   q=o+st+off
   if flags&0x100:
    _,q=len8(q); l,q=len8(q); strings.append(D[q:q+l].decode())
   else: raise RuntimeError('utf16 not handled')
 elif t==0x180:
  res=[u32(o+hs+4*i) for i in range((sz-hs)//4)]
 elif t==0x102:
  ns=u32(o+16); name=u32(o+20); astart=u16(o+24); asize=u16(o+26); acount=u16(o+28)
  tag=strings[name]
  attrs=[]; a=o+16+astart
  for i in range(acount):
   ans,aname,raw=struct.unpack_from('<III',D,a); vsize,res0,typ=struct.unpack_from('<HBB',D,a+12); data=u32(a+16)
   n=strings[aname]
   rv=None if raw==0xffffffff else strings[raw]
   if typ==3: val=strings[data]
   elif typ==0x12: val=bool(data)
   elif typ==0x10: val=data
   else: val=(typ,data)
   attrs.append((n,rv,val,hex(res[aname]) if aname<len(res) and res[aname] else None))
   a+=asize
  print('<'+tag+'>',attrs)
 o+=sz
