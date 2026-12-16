"""Private desktop companion. Only displays local, rendered frames, never sends game input."""
from __future__ import annotations

import base64
import ctypes as c
from ctypes import wintypes as w
from pathlib import Path
import struct
import sys
import time

import cv2
import numpy as np
from maapetit.agent.file_io import read_json, write_json


def unpack(frame):
    encoded = base64.b64decode(frame["image"], validate=True)
    image = cv2.imdecode(np.frombuffer(encoded, np.uint8), cv2.IMREAD_COLOR)
    if image is None or max(image.shape) > 2560:
        raise ValueError("Invalid preview image")
    pixels = cv2.cvtColor(image,cv2.COLOR_BGR2BGRA)
    height,width = image.shape[:2]
    header = struct.pack("<IiiHHIIiiII",40,width,-height,1,32,0,0,0,0,0,0)
    return pixels,header,width,height


def run(kind, key):
    assert kind in ("preview","stats")
    preview = kind == "preview"
    folder = Path.cwd()/"debug"/"fish-personal"
    source = folder/(kind+"-window.json")
    status = folder/(kind+"-status.json")
    position = folder/(kind+"-position.json")
    win = getattr(c,"WinDLL")
    u,g,k = (win(d,use_last_error=True) for d in ("user32","gdi32","kernel32"))
    p,i,s,t = c.c_void_p,c.c_int,c.c_ssize_t,c.c_wchar_p
    def bind(lib,name,ret,*args):
        f=getattr(lib,name)
        f.restype,f.argtypes=ret,list(args)
        return f
    callback=getattr(c,"WINFUNCTYPE")(s,p,w.UINT,c.c_size_t,s)
    class WndClass(c.Structure):
        _fields_=[("style",w.UINT),("proc",callback),("extra",i),("winextra",i),
                  ("instance",p),("icon",p),("cursor",p),("background",p),("menu",t),("name",t)]
    instance=bind(k,"GetModuleHandleW",p,t)(None)
    default=bind(u,"DefWindowProcW",s,p,w.UINT,c.c_size_t,s)
    send=bind(u,"SendMessageW",s,p,w.UINT,c.c_size_t,s)
    client=bind(u,"GetClientRect",i,p,p)
    outer=bind(u,"GetWindowRect",i,p,p)
    place=bind(u,"SetWindowPos",i,p,p,i,i,i,i,w.UINT)
    show=bind(u,"ShowWindow",i,p,i)
    close=bind(u,"DestroyWindow",i,p)
    style=bind(u,"SetWindowLongW",i,p,i,i)
    redraw=bind(u,"InvalidateRect",i,p,p,i)
    validate=bind(u,"ValidateRect",i,p,p)
    dc=bind(u,"GetDC",p,p)
    release=bind(u,"ReleaseDC",i,p,p)
    draw=bind(g,"StretchDIBits",i,p,i,i,i,i,i,i,i,i,p,p,i,w.DWORD)
    alpha=bind(u,"SetLayeredWindowAttributes",i,p,w.DWORD,w.BYTE,w.DWORD)
    affinity=bind(u,"SetWindowDisplayAffinity",i,p,w.DWORD)
    base_style=0x80 if preview else 0x8080080  # tool window, no activation, layered
    bounds=read_json(position,{})
    bitmap=None
    previous=None
    shown=False
    last=time.monotonic()
    report=0.
    def tick(hwnd):
        nonlocal bitmap,previous,shown,last,report
        now=time.monotonic()
        if now-last>12:
            close(hwnd)
            return
        packet=read_json(source)
        if not isinstance(packet,dict):
            return
        if packet.get("key")!=key or packet.get("stop"):
            close(hwnd)
            return
        if abs(time.time()*1000-packet['stamp'])>9000:
            return
        last=now
        if bitmap is None or packet['stamp']!=previous:
            bitmap=unpack(packet)
            previous=packet['stamp']
            if not preview:
                alpha(hwnd,0,int(255*max(.35,min(1,packet["opacity"]))),2)
                affinity(hwnd,0 if packet.get("capture",True) else 17)
                style(hwnd,-20,base_style | (32 if packet.get("locked") else 0))
            place(hwnd,-1 if packet.get("pin",True) else -2,0,0,bitmap[2],bitmap[3],0x12 | int(preview))
            if not shown:
                show(hwnd,4)
                shown=True
            redraw(hwnd,None,0)
        if now-report>1.2:
            write_json(status,{"key":key,"stamp":int(time.time()*1000)})
            report=now
    def handler(hwnd,msg,wp,lp):
        if msg==0x113:  # WM_TIMER
            try:
                tick(hwnd)
            except Exception as exc:
                write_json(status,{"key":key,"error":str(exc)[:180]})
                close(hwnd)
            return 0
        if msg==15:
            validate(hwnd,None)
            if bitmap is not None:
                rect=w.RECT()
                client(hwnd,c.byref(rect))
                hdc=dc(hwnd)
                pixels,head,width,height=bitmap
                scale=min(rect.right/width,rect.bottom/height)
                x,y=round(width*scale),round(height*scale)
                if preview:
                    bind(u,"FillRect",i,p,p,p)(hdc,c.byref(rect),bind(g,"GetStockObject",p,i)(4))
                draw(hdc,(rect.right-x)//2,(rect.bottom-y)//2,x,y,0,0,width,height,
                     pixels.ctypes.data,head,0,0xCC0020)
                release(hwnd,hdc)
            return 0
        if msg==0x201 and not preview and bitmap is not None:
            if (lp&65535)>=bitmap[2]-48 and ((lp>>16)&65535)<42:
                send(hwnd,16,0,0)
            else:
                u.ReleaseCapture()
                send(hwnd,0xa1,2,0)
            return 0
        if msg==0x232:
            rect=w.RECT()
            outer(hwnd,c.byref(rect))
            write_json(position,dict(x=rect.left,y=rect.top,width=rect.right-rect.left,height=rect.bottom-rect.top))
        if msg==16:
            write_json(status,{"key":key,"closed":True})
            close(hwnd)
            return 0
        if msg==2:
            u.PostQuitMessage(0)
            return 0
        return default(hwnd,msg,wp,lp)
    u.SetProcessDPIAware()
    name="MaaPetitPersonal"+kind
    wc=WndClass(3,callback(handler),0,0,instance,None,bind(u,"LoadCursorW",p,p,p)(None,32512),None,None,name)
    if not bind(u,"RegisterClassW",w.ATOM,p)(c.byref(wc)):
        raise OSError("RegisterClass")
    x,y=bounds.get("x",40),bounds.get("y",80)
    if not bind(u,"MonitorFromRect",p,p,w.DWORD)(c.byref(w.RECT(x,y,x+45,y+30)),0):
        x,y=40,80
    create=bind(u,"CreateWindowExW",p,w.DWORD,t,t,w.DWORD,i,i,i,i,p,p,p,p)
    hwnd=create(base_style,name,"MaaPetit · 实时检测预览" if preview else "MaaPetit · 钓鱼统计",
                0xcf0000 if preview else 0x80000000,x,y,bounds.get("width",896),bounds.get("height",546),
                None,None,instance,None)
    if not hwnd:
        raise OSError("CreateWindow")
    bind(u,"SetTimer",c.c_size_t,p,c.c_size_t,w.UINT,p)(hwnd,1,140 if preview else 320,None)
    msg=w.MSG()
    dispatch=bind(u,"DispatchMessageW",s,p)
    while u.GetMessageW(c.byref(msg),None,0,0)>0:
        u.TranslateMessage(c.byref(msg))
        dispatch(c.byref(msg))


if __name__=="__main__":
    run(sys.argv[1],sys.argv[2])
