"""Small Windows front end for automatic Spotify shorts and exact local excerpts."""
import os
from datetime import datetime
from pathlib import Path
import queue
import re
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import webbrowser

ROOT = Path(__file__).resolve().parent
AUTO, MANUAL, LIB = 'Tự chọn đoạn', 'Cắt theo mốc', 'Kho có sẵn'
NAVY, INK, SUB = '#122935','#193946','#4c6774'
TEAL, BG, EDGE = '#086958','#f3f7f7','#c9d9d9'


def stamp(value):
    parts=value.strip().split(':')
    if not 1<=len(parts)<=3 or not all(re.fullmatch(r'\d+',s) for s in parts[:-1]) or not re.fullmatch(r'\d+(?:[.,]\d+)?',parts[-1]):
        raise ValueError('Nhập giây hoặc phút:giây, ví dụ 01:25.')
    parts=[float(x.replace(',','.')) for x in parts]
    if any(x>=60 for x in parts[1:]):raise ValueError('Giây hoặc phút vượt quá 59.')
    return sum(n*60**i for i,n in enumerate(reversed(parts)))


def command(mode,source,folder,left,right,title,style,bleep,sample):
    src=source.strip().strip('"')
    if not src:raise ValueError('Hãy chọn nguồn trước khi dựng.')
    root=Path(folder).expanduser().resolve()
    if root.exists() and not root.is_dir():raise ValueError('Hãy chọn thư mục lưu.')
    base=[sys.executable,'-u']
    if mode==MANUAL:
        path=Path(src).expanduser()
        if not path.is_file() or path.suffix.casefold()!='.mp4':
            raise ValueError('Cắt theo mốc dùng file MP4 trên máy.')
        start,duration=stamp(left),stamp(right)
        if not duration:raise ValueError('Thời lượng phải lớn hơn 0.')
        name=path.stem[:64]+datetime.now().strftime(' - %Y%m%d-%H%M%S-%f.mp4')
        target=root/name
        cmd=base+['studio.py',str(path.resolve()),'--portrait','--start',str(start),
                  '--duration',str(duration),'-o',str(target)]
        if style=='Nhanh':cmd+=['--no-ai','--framing','center']
        if style=='SPAN 2×':cmd+=['--span']
        return cmd,target
    cmd=base+['shorts.py','--output',str(root)]
    if mode==LIB:
        if not re.fullmatch(r'K\d{2}(?:-[1-6])?',src.upper()):raise ValueError('Ví dụ mã kho K27-6 hoặc K27.')
        if sample and '-' not in src:raise ValueError('Chọn một mã clip để thử, ví dụ K27-6.')
        cmd+=['--library','--only',src.upper()]
    else:
        if not re.fullmatch(r'https://open\.spotify\.com/(?:intl-[\w-]+/|embed/)?(?:episode|show)/[A-Za-z0-9]{22}(?:/video)?/?(?:[?#].*)?',src):
            video=Path(src).expanduser()
            if video.suffix.lower()!='.mp4' or not video.is_file():
                raise ValueError('Dán link Spotify đầy đủ hoặc chọn tệp MP4.')
            src=str(video.resolve())
        if not left.isdigit() or not 1<=int(left)<=20:raise ValueError('Chọn từ 1 đến 20 clip.')
        if sample and int(left)!=1:raise ValueError('Bỏ chọn “Dựng thử” để xuất nhiều clip.')
        if title.strip() and int(left)!=1:raise ValueError('Để trống headline khi dựng nhiều clip.')
        cmd += [src,'--count',str(int(left))]
        if right.strip():cmd+=['--topic',right.strip()]
    if title.strip():cmd+=['--headline',title.strip()]
    if sample:cmd+=['--sample']
    if style=='Nhanh':cmd+=['--no-grade']
    if style=='SPAN 2×':cmd+=['--span']
    cmd+=['--bleep','beep' if bleep else 'off']
    return cmd,None


class App:
    def __init__(self,win):
        self.win=win
        win.title('Peggy Dọc V2  •  Spotify Shorts')
        win.configure(bg=BG)
        win.minsize(710,665)
        win.option_add('*Font','{Segoe UI} 10')
        win.protocol('WM_DELETE_WINDOW',self.quit)
        self.events=queue.Queue()
        self.running=False
        self.batch=self.video=None
        self.target=None
        self.mode=tk.StringVar(value=AUTO)
        self.source=tk.StringVar()
        self.left=tk.StringVar(value='1')
        self.right=tk.StringVar()
        self.title=tk.StringVar()
        self.output=tk.StringVar(value=str(ROOT/'Ket qua'))
        self.look=tk.StringVar(value='Peggy')
        self.bleep=tk.BooleanVar(value=True)
        self.sample=tk.BooleanVar(value=True)
        bar=tk.Frame(win,bg=NAVY,padx=26,pady=18)
        bar.pack(fill='x')
        tk.Label(bar,text='Peggy Dọc V2',font=('Segoe UI',20,'bold'),bg=NAVY,fg='white').pack(side='left')
        tk.Label(bar,text='9:16     /     1080 × 1920',font=('Segoe UI',11,'bold'),bg=NAVY,fg='#8eead4').pack(side='right')
        body=tk.Frame(win,bg=BG,padx=26,pady=14)
        body.pack(fill='both',expand=True)
        body.columnconfigure(0,weight=1)
        body.columnconfigure(1,weight=2)
        body.columnconfigure(2,weight=1)
        body.rowconfigure(11,weight=1)
        def label(row,col,text,span=1):
            x=tk.Label(body,text=text,bg=BG,fg=INK,font=('Segoe UI',10,'bold'))
            x.grid(row=row,column=col,columnspan=span,sticky='w',pady=(10,3))
            return x
        def entry(row,col,var,span=1):
            x=tk.Entry(body,textvariable=var,bg='white',fg=INK,relief='flat',width=14,
                       highlightthickness=1,highlightbackground=EDGE,highlightcolor=TEAL)
            x.grid(row=row,column=col,columnspan=span,sticky='ew',ipady=7,padx=(0,9))
            return x
        def button(text,func,row,col,primary=False):
            x=tk.Button(body,text=text,command=func,bg=TEAL if primary else '#deeeeb',
                        fg='white' if primary else TEAL,font=('Segoe UI',10,'bold'),bd=0,
                        activebackground='#b9dbd4',cursor='hand2',padx=10,pady=7)
            x.grid(row=row,column=col,sticky='ew',padx=(0,6))
            return x
        modes=[AUTO,MANUAL]
        if (ROOT/'catalog-36.json').exists():modes.append(LIB)
        self.modes=[]
        for i,mode in enumerate(modes):
            rb=tk.Radiobutton(body,text=mode,value=mode,variable=self.mode,command=self.swap,
                              fg=TEAL,bg=BG,activebackground=BG,font=('Segoe UI',11,'bold'))
            rb.grid(row=0,column=i,sticky='w')
            self.modes.append(rb)
        self.src_label=label(1,0,'Link tập, kênh Spotify hoặc MP4 có SRT',3)
        self.src=entry(2,0,self.source,2)
        self.choose=button('Chọn MP4',self.browse,2,2)
        self.l1=label(3,0,'Số clip')
        self.l2=label(3,1,'Từ khóa ưu tiên')
        label(3,2,'Chế độ hình')
        self.one=entry(4,0,self.left)
        self.two=entry(4,1,self.right)
        self.combo=ttk.Combobox(body,values=['Peggy','Nhanh','SPAN 2×'],textvariable=self.look,state='readonly',width=13)
        self.combo.grid(row=4,column=2,sticky='ew',ipady=4,padx=(0,6))
        self.hlabel=label(5,0,'Headline cho một clip   ·   Để trống để tự chọn',3)
        self.headline=entry(6,0,self.title,3)
        label(7,0,'Lưu kết quả',3)
        self.destination=entry(8,0,self.output,2)
        self.folder=button('Đổi thư mục',self.change,8,2)
        checks=tk.Frame(body,bg=BG)
        checks.grid(row=9,column=0,columnspan=3,sticky='w',pady=9)
        def check(text,var):
            widget=tk.Checkbutton(checks,text=text,variable=var,bg=BG,fg=INK,activebackground=BG)
            widget.pack(side='left',padx=(0,16))
            return widget
        self.check1=check('Dựng thử 1 clip, không ghi lịch',self.sample)
        self.check2=check('Bíp và che từ tục tiếng Anh',self.bleep)
        self.hint=tk.Label(body,text='',fg=SUB,bg=BG,anchor='w',justify='left',wraplength=635)
        self.hint.grid(row=10,column=0,columnspan=3,sticky='ew')
        self.console=tk.Text(body,height=5,bg=NAVY,fg='#d2efe9',font=('Consolas',10),padx=12,pady=10,
                             relief='flat',width=64,wrap='word',state='disabled')
        self.console.grid(row=11,column=0,columnspan=3,sticky='nsew',pady=(9,12))
        self.go=button('Dựng video',self.start,12,0,True)
        self.play=button('Xem video',self.open_video,12,1)
        self.reveal=button('Mở kết quả',self.open_folder,12,2)
        self.play.configure(state='disabled')
        self.reveal.configure(state='disabled')
        self.swap()
        self.log('Sẵn sàng  •  Giữ nguyên file gốc')
        win.after(180,self.drain)

    def swap(self):
        m=self.mode.get()
        man=m==MANUAL
        lib=m==LIB
        self.src_label.configure(text='Mã clip hoặc mã kênh' if lib else 'MP4 gốc trên máy' if man else 'Link tập, kênh Spotify hoặc MP4 có SRT')
        self.l1.configure(text='Bắt đầu' if man else 'Số clip')
        self.l2.configure(text='Thời lượng' if man else 'Từ khóa ưu tiên')
        self.one.configure(state='disabled' if lib else 'normal')
        self.two.configure(state='disabled' if lib else 'normal')
        self.choose.configure(state='disabled' if lib else 'normal')
        self.left.set('00:00' if man else 'Theo mã' if lib else '1')
        self.right.set('01:15' if man else 'Theo kho gốc' if lib else '')
        self.source.set('')
        self.title.set('')
        for x in (self.hlabel,self.headline,self.check1,self.check2):
            x.configure(state='disabled' if man else 'normal')
        self.hint.configure(text=('Nhập phút:giây. Chế độ này giữ nguyên tiếng và lời, không bíp hay thêm headline. Nhanh dùng khung giữa.' if man else
            'Nhập mã như K27-6. Peggy nguyên bản · Cold Open bắt buộc. Cần video ngang trong kho.' if lib else
            '61–89 giây · Phụ đề Peggy nguyên bản · Cold Open bắt buộc 2–10 giây. Bỏ chọn Dựng thử để xuất nhiều clip.'))

    def browse(self):
        f=filedialog.askopenfilename(filetypes=[('Video MP4','*.mp4')])
        if f:self.source.set(f)

    def change(self):
        d=filedialog.askdirectory()
        if d:self.output.set(d)

    def log(self,s):
        self.console.configure(state='normal')
        self.console.insert('end',s+'\n')
        self.console.see('end')
        self.console.configure(state='disabled')

    def start(self):
        if self.running:return
        try:
            if not self.output.get().strip():raise ValueError('Chọn thư mục lưu kết quả.')
            cmd,self.target=command(self.mode.get(),self.source.get(),self.output.get(),self.left.get(),
                                    self.right.get(),self.title.get(),self.look.get(),self.bleep.get(),self.sample.get())
        except (ValueError,OSError) as e:
            messagebox.showerror('Kiểm tra thông tin',str(e))
            return
        self.running=True
        self.batch=self.video=None
        self.parent=Path(self.output.get()).expanduser().resolve()
        self.go.configure(state='disabled',text='Đang dựng…')
        for option in self.modes:option.configure(state='disabled')
        self.play.configure(state='disabled')
        self.reveal.configure(state='disabled')
        self.log('Đang đọc nguồn…')
        def work():
            try:
                with subprocess.Popen(cmd,cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                           text=True,encoding='utf8',errors='replace',stdin=subprocess.DEVNULL,
                           env=dict(os.environ,PYTHONUTF8='1',OPENCV_LOG_LEVEL='ERROR'),
                           creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)) as proc:
                    for line in proc.stdout:self.events.put(line.strip())
                    self.events.put(proc.wait())
            except OSError as exc:
                self.events.put(str(exc))
                self.events.put(1)
        threading.Thread(target=work,daemon=True).start()

    def drain(self):
        while not self.events.empty():
            msg=self.events.get()
            if isinstance(msg,str):
                if msg.startswith(str(self.parent)):
                    path=Path(msg)
                    if path.parent==self.parent and path.is_dir():self.batch=path
                self.log(msg)
                continue
            self.running=False
            for option in self.modes:option.configure(state='normal')
            self.go.configure(state='normal',text='Dựng video')
            if self.target and msg==0 and self.target.is_file():
                self.video=self.target
                self.batch=self.target.parent
            if self.batch:
                self.reveal.configure(state='normal')
                if not self.target:self.video=next(self.batch.rglob('*.mp4'),None)
            if self.video:self.play.configure(state='normal')
            self.log('Có lỗi. Kiểm tra thông báo phía trên.' if msg else
                     'Đã dựng xong. Chọn Xem video.' if self.video else 'Chưa xuất MP4. Mở kết quả để xem lý do.')
        self.win.after(180,self.drain)

    def open_folder(self):
        if self.batch:webbrowser.open(self.batch.as_uri())

    def open_video(self):
        if self.video:
            if os.name=='nt':os.startfile(self.video)
            else:webbrowser.open(self.video.as_uri())

    def quit(self):
        if self.running:
            messagebox.showinfo('Đang dựng','Có thể thu nhỏ cửa sổ. Hãy đợi quá trình xuất hoàn tất trước khi đóng.')
        else:self.win.destroy()


if __name__=='__main__':
    win=tk.Tk()
    App(win)
    win.mainloop()
