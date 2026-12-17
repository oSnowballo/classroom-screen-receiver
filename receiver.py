"""课堂画面接收器 — 旧版 UDP 1989 局域网屏幕广播的实验接收器。

Python 3.10+, Pillow, numpy。只接收，不向网络发送任何数据。

协议分析、抓包、解码验证与调试：DeepSeek-V4.1-Flash-1214。
接收器代码拼装与界面实现：GPT-6.3 Astra。
"""
import socket, struct, time, zlib, threading, queue, sys
from pathlib import Path
from collections import deque
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from PIL import Image, ImageTk
import numpy as np

ROOT = Path(__file__).resolve().parent
PORT = 1989
def sample():
    with (ROOT/'demo.bin').open('rb') as f:
        while header := f.read(6):
            ms,n = struct.unpack('<IH',header)
            d=f.read(n)
            if len(d)!=n: raise ValueError('样本文件不完整')
            yield ms/1000,d

def header(d):
    if len(d)<12: return
    k,i,n,j=struct.unpack_from('<BHIH',d,1)
    if n!=len(d) or k not in (2,3,4) or not 1<=j<=16384: return
    if k==2:
        if n<=96 or j!=1 or d[72:76]!=b'zlib': return
        W,H=struct.unpack_from('<II',d,16)
        x,y,r,b=struct.unpack_from('<4I',d,28)
        w,h=struct.unpack_from('<II',d,60)
        size=struct.unpack_from('<I',d,76)[0]
        if not (0<=x<r<=W<=8192 and 0<=y<b<=H<=8192 and W*H<=10000000
                and (w,h)==(r-x,b-y) and n-96<=size<=22000000): return
        return k,i,j,(W,H,x,H-b,w,h,size)
    if j>1 and n>12: return k,i,j,None

class Patch:
    def __init__(self,i,meta,d,t):
        self.i,self.meta,self.t=i,meta,t
        self.parts={1:d[96:]}
        self.total=len(d)-96
        self.last=1 if self.total==meta[-1] else None
        self.bad=False

    def ready(self):
        return self.last and len(self.parts)==self.last and max(self.parts)==self.last

class Decoder:
    def __init__(self,preview=False):
        self.preview=preview
        self.pending=deque()
        self.image=None
        self.ok=self.lost=self.partial=self.version=0
        self.full=False

    def feed(self,d,t):
        h=header(d)
        if not h: return
        k,i,j,meta=h
        if k==2:
            self.pending.append(Patch(i,meta,d,t))
        else:
            choices=[p for p in self.pending if p.i==i and not p.bad and not p.ready()
                     and (not p.last or j<=p.last)]
            if len(choices)!=1:
                for p in choices: p.bad=True
                if not choices: self.lost+=1
            else:
                p=choices[0]
                if j in p.parts:
                    if p.parts[j]!=d[12:]: p.bad=True
                else:
                    p.parts[j]=d[12:]
                    p.total+=len(d)-12
                    if k==4: p.last=j
                    if p.total>p.meta[-1]: p.bad=True
        self.flush(t)

    def flush(self,t):
        # Commit in FIRST order, even if later patches finish earlier.
        while self.pending:
            p=self.pending[0]
            if not (p.bad or p.ready() or t-p.t>=1.2 or len(self.pending)>96): break
            self.pending.popleft()
            try:
                self.draw(p)
            except (ValueError,zlib.error):
                self.lost+=1
                self.full=False
                if p.meta[:2]==p.meta[4:6]:
                    self.image=None
                    self.version+=1

    def draw(self,p):
        W,H,x,top,w,h,size=p.meta
        complete=p.ready() and p.total==size
        if p.bad or not (complete or (self.preview and (w,h)==(W,H))): raise ValueError
        pieces=[]
        for j in range(1,len(p.parts)+1):
            if j not in p.parts: break
            pieces.append(p.parts[j])
        z=zlib.decompressobj()
        raw=z.decompress(b''.join(pieces),2*w*h+1)
        if len(raw)>2*w*h or z.unused_data or z.unconsumed_tail: raise ValueError
        if complete and (not z.eof or len(raw)!=2*w*h): raise ValueError
        rows=len(raw)//(2*w)
        if not rows: raise ValueError
        # Both the rectangle coordinates and its pixels start at the bottom.
        a=np.frombuffer(raw,'<u2',count=w*rows).reshape(rows,w)[::-1]
        rgb=np.stack([((a>>s)&31)*255//31 for s in (10,5,0)],axis=2).astype('uint8')
        if self.image is None or self.image.size!=(W,H) or (w,h)==(W,H):
            self.image=Image.new('RGBA',(W,H))
            self.full=bool(complete and (w,h)==(W,H))
        self.image.paste(Image.fromarray(rgb),(x,top+h-rows))
        if complete: self.ok+=1
        else: self.partial+=1
        self.version+=1

def receive(stop,events,replay,teacher):
    sock=None
    try:
        if replay:
            start=time.monotonic()
            for delay,d in sample():
                if stop.wait(max(0,start+delay-time.monotonic())): return
                events.put((delay,d))
            events.put('回放结束')
        else:
            sock=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
            sock.setsockopt(socket.SOL_SOCKET,socket.SO_RCVBUF,4*1024*1024)
            sock.bind(('127.0.0.1' if teacher=='127.0.0.1' else '',PORT))
            sock.settimeout(.25)
            events.put('等待老师广播')
            source=None
            while not stop.is_set():
                try: d,addr=sock.recvfrom(65535)
                except socket.timeout: continue
                if teacher and addr[0]!=teacher: continue
                if source is None:
                    if not header(d) or d[1]!=2: continue
                    source=addr
                    events.put('正在接收 '+addr[0])
                if addr==source: events.put((time.monotonic(),d))
    except Exception as e:
        events.put('无法启动或接收：'+str(e))
    finally:
        if sock: sock.close()

class Window:
    def __init__(self,root):
        self.root=root
        root.title('课堂画面接收器')
        root.geometry('1050x690')
        bar=ttk.Frame(root,padding=8);bar.pack(fill='x')
        ttk.Label(bar,text='教师 IP（留空自动选择）').pack(side='left')
        self.ip=ttk.Entry(bar,width=17);self.ip.pack(side='left')
        self.ip.insert(0,'')
        for name,fn in [('实时接收',lambda:self.start(False)),('离线回放',lambda:self.start(True)),('停止',self.stop),('保存原图',self.save)]:
            ttk.Button(bar,text=name,command=fn).pack(side='left',padx=5)
        self.status=ttk.Label(root,padding=7);self.status.pack(side='bottom',fill='x')
        self.screen=tk.Canvas(root,bg='#151c28',highlightthickness=0)
        self.screen.pack(fill='both',expand=True)
        self.worker=None
        self.stop()
        self.decoder=Decoder()
        self.key=None
        self.tick()
        root.protocol('WM_DELETE_WINDOW',self.close)

    def stop(self):
        if self.worker:
            self.signal.set()
            self.worker.join(.5)
        self.worker=None
        self.events=queue.SimpleQueue()
        self.state='已停止'
        self.live=False

    def close(self):
        self.stop()
        self.root.destroy()

    def start(self,replay):
        self.stop()
        self.decoder=Decoder(replay)
        self.key=None
        self.live=not replay
        self.state='离线回放' if replay else '启动中'
        self.signal=threading.Event()
        self.worker=threading.Thread(target=receive,args=(self.signal,self.events,replay,self.ip.get().strip()),daemon=True)
        self.worker.start()

    def save(self):
        if self.decoder.image is None:
            messagebox.showinfo('保存','还没有画面')
            return
        name=filedialog.asksaveasfilename(defaultextension='.png',filetypes=[('PNG','*.png')])
        if name: self.decoder.image.save(name)

    def tick(self):
        dec=self.decoder
        for _ in range(500):
            try: item=self.events.get_nowait()
            except queue.Empty: break
            if isinstance(item,str):
                self.state=item
                if item=='回放结束': dec.flush(float('inf'))
            else:
                t,d=item
                dec.feed(d,t)
        if self.live and self.events.empty(): dec.flush(time.monotonic())
        quality='已有完整底图' if dec.full else '底图不完整，灰色为缺失区域'
        self.status.config(text=f'{self.state}    完整更新 {dec.ok}    部分恢复 {dec.partial}    丢弃 {dec.lost}    等待 {len(dec.pending)}    {quality}')
        c=self.screen
        w,h=c.winfo_width(),c.winfo_height()
        key=(w,h,dec.version)
        if key!=self.key and min(w,h)>2:
            c.delete('all')
            if dec.image is None:
                c.create_text(w//2,h//2,text='等待画面   ·   可点击「离线回放」测试',fill='white',font=('Microsoft YaHei',15))
            else:
                im=dec.image
                scale=min(w/im.width,h/im.height)
                view=im.resize((max(1,int(im.width*scale)),max(1,int(im.height*scale))),Image.Resampling.BILINEAR)
                self.photo=ImageTk.PhotoImage(view)
                c.create_rectangle((w-view.width)//2,(h-view.height)//2,(w+view.width)//2,(h+view.height)//2,fill='#596573')
                c.create_image(w//2,h//2,image=self.photo)
            self.key=key
        self.root.after(40,self.tick)

if __name__=='__main__':
    if '--test' in sys.argv:
        dec=Decoder(True)
        for t,d in sample(): dec.feed(d,t)
        dec.flush(float('inf'))
        assert (dec.ok, dec.partial, dec.lost) == (14, 0, 0) and dec.full
        assert dec.image.getbbox() == (0, 0, 1920, 1080)
        print(f'PASS: {dec.ok} complete synthetic updates, full 1920x1080 base recovered')
    else:
        root=tk.Tk()
        Window(root)
        root.mainloop()
