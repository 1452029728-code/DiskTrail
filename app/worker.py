"""V13 scanner. Runs independently of the local web service. No file bodies are read."""
import os,time,threading,sys,sqlite3,json,heapq,ctypes,collections,re
from pathlib import Path
from catalog import store,root,flags,kinds,describe,classify,drives,safe
import msvcrt

quiet='--quiet' in sys.argv
cancel=threading.Event()
resume=threading.Event()
resume.set()
begin=time.monotonic()
last_report=last_yield=0.0
stage='准备目录'
total=skipped=folders=0
current=''
def emit(**extra):
    msg=dict(stage=stage,count=total,folders=folders,skipped=skipped,path=current,
             elapsed=round(time.monotonic()-begin,2),cpu=round(time.process_time(),2))
    try:
        print(json.dumps({**msg,**extra}),flush=True)
    except (OSError,ValueError):
        cancel.set();resume.set()
def commands():
    try:
        # Raw single-byte pipe avoids a buffered stdin lock during interpreter shutdown.
        while True:
            cmd=os.read(0,1)
            if not cmd:break
            if cmd==b'P':resume.clear()
            if cmd==b'R':resume.set()
            if cmd==b'X':break
    finally:
        cancel.set();resume.set()
def check(push=False):
    global last_report,last_yield
    if not resume.is_set() and not cancel.is_set():
        emit(paused=True)
        resume.wait()
        push=True
    if cancel.is_set():return 1
    now=time.monotonic()
    if push or now-last_report>.32:
        emit(paused=False);last_report=now
    if now-last_yield>.055:
        time.sleep(.019 if quiet else .001);last_yield=now
    return 0
def checkpoint(push=False):
    if check(push):raise InterruptedError()
def setup():
    # Use the Windows background scheduler for the worker only. No elevated rights.
    try:
        k=ctypes.windll.kernel32
        k.SetPriorityClass(ctypes.c_void_p(-1),0x4000)
        import psutil
        psutil.Process().ionice(psutil.IOPRIO_LOW)
    except Exception:pass
    os.environ['TMP']=os.environ['TEMP']=str(store)
    os.environ['SQLITE_TMPDIR']=str(store)

class Summary:
    def __init__(self):
        self.agg={}
        self.head={}
    def add(self,ap,loc,hist):
        # Group metadata by exact mask so each file is counted once per category.
        for (m,e),(n,s) in hist.items():
            key=(m,ap,loc,e)
            if key in self.agg:
                a=self.agg[key];a[0]+=n;a[1]+=s
            else:self.agg[key]=[n,s]
    def write(self,con):
        global current,stage
        stage='整理分类';current='汇总大小、来源与扩展名';checkpoint(True)
        summary={b:[0,0,collections.Counter(),collections.Counter(),set(),[]] for b in flags.values()}
        for (mask,ap,loc,e),(n,s) in self.agg.items():
            while mask:
                bit=mask&-mask;mask-=bit
                a=summary[bit];a[0]+=n;a[1]+=s;a[2][ap]+=s;a[3][e]+=n;a[4].add(loc)
        for mask,items in self.head.items():
            while mask:
                bit=mask&-mask;mask-=bit
                summary[bit][-1].extend(items)
        for k,b in flags.items():
            checkpoint()
            n,s,apps,formats,areas,heads=summary[b]
            o=dict(apps=apps.most_common(),formats=formats.most_common(),areas=sorted(areas))
            top=[-rid for size,rid in heapq.nlargest(48,heads)]
            con.execute('insert into totals values(?,?,?)',(k,n,s))
            con.execute('insert into prepared values(?,?,?)',(k,json.dumps(o,ensure_ascii=False,separators=(',',':')),json.dumps(top)))

import concurrent.futures as cf
from queue import Queue,Empty
def walk(disk):
    """Batch directory work; limit active readers and queued metadata. Never open file contents."""
    global current,folders
    exclude=os.path.normcase(str(root.parent))
    desktop=os.path.normcase(os.path.join(os.environ['USERPROFILE'],'Desktop'))
    desktop_pat=re.compile(r'[a-z]:\\users\\[^\\]+\\desktop',re.I)
    stream=Queue(10)
    abort=threading.Event()
    def stopped():
        if abort.is_set() or cancel.is_set():return True
        resume.wait()
        return abort.is_set() or cancel.is_set()
    def send(rec):
        from queue import Full
        while not stopped():
            try:stream.put(rec,timeout=.1);break
            except Full:continue
    def reader(batch):
        children=[];results=[];bad=[]
        try:
            for fol in batch:
                if stopped():return
                d=fol[:-1]
                if os.path.normcase(d) in (exclude,desktop) or desktop_pat.fullmatch(d):continue
                full='\\\\?\\'+fol
                entries=[]
                try:
                    # Recheck shallow paths susceptible to live changes. Nested entries
                    # already carry reparse tags and attributes from the directory listing.
                    if len(d)>2 and d.count('\\')<=4:
                        t=os.lstat(full[:-1])
                        if t.st_file_attributes&1024 and (t.st_reparse_tag&0xffff0fff)!=0x9000001a:
                            bad.append((d,'路径重定向'));continue
                    with os.scandir(full) as it:
                        for entry in it:
                            n=entry.name
                            try:st=entry.stat(follow_symlinks=False)
                            except OSError as ex:bad.append((fol+n,ex.winerror));continue
                            a=st.st_file_attributes
                            if a&1024 and (st.st_reparse_tag&0xffff0fff)!=0x9000001a:
                                bad.append((fol+n,'跳过链接'));continue
                            if a&16:
                                children.append(fol+n+'\\')
                                if len(children)%1024==0 and stopped():return
                            else:
                                entries.append((n,st.st_size,a,st.st_mtime_ns,st.st_birthtime_ns))
                                if len(entries)>=4096:
                                    results.append((d,entries));entries=[]
                                    send((0,[],results,bad,None));results=[];bad=[]
                                    if stopped():return
                except OSError as ex:bad.append((fol,ex.winerror))
                if entries:results.append((d,entries))
                if len(results)>=8:send((0,[],results,bad,None));results=[];bad=[]
            send((len(batch),children,results,bad,None))
        except Exception as exc:send((len(batch),[],[],[],exc))
    readers=1 if quiet else (3 if (os.cpu_count() or 1)>=6 else 2)
    # Limit submissions. No recursive task fan-out, even for very large directory trees.
    pending=0;stack=[disk+'\\']
    with cf.ThreadPoolExecutor(max_workers=readers,thread_name_prefix='catalog') as pool:
        try:
            while stack or pending:
                checkpoint()
                while stack and pending<readers*2:
                    take=16 if len(stack)>48 else max(1,len(stack)//readers)
                    batch=stack[-take:];del stack[-take:]
                    pool.submit(reader,batch);pending+=1
                try:num,children,results,bad,exc=stream.get(timeout=.12)
                except Empty:continue
                if exc:raise exc
                if num:
                    pending-=1;folders+=num
                    if children:stack.extend(children)
                if results:current=results[-1][0]
                elif children:current=children[-1][:-1]
                elif stack:current=stack[-1][:-1]
                yield results,bad
        finally:
            abort.set();resume.set()

def index_ns(value):
    # NTFS dates extend beyond SQLite's signed 64-bit nanosecond range.
    # A BLOB avoids SQLite coercing out-of-range decimal text to a lossy REAL.
    return value if -2**63 <= value < 2**63 else str(value).encode('ascii')

def build(con,disk):
    global folders,total,skipped,stage,current
    con.executescript('''pragma journal_mode=off;pragma synchronous=off;pragma temp_store=file;
    pragma cache_size=-12288;pragma threads=0;
    create table dirs(p text,ap text,loc text);
    create table f(d integer,n text,s integer,t integer,c integer,m integer,e text,mt_ns integer,ct_ns integer);
    create table err(p text,reason text);
    create table info(scanned text,total integer,skipped integer);
    create table totals(k text,n integer,s integer);
    create table prepared(k text primary key,opts text,head text) without rowid;''')
    def error(p,reason):
        global skipped
        skipped+=1;con.execute('insert into err values(?,?)',(safe(p),str(reason)))
    total=skipped=folders=0
    rows=[];hist=collections.defaultdict(lambda:[0,0]);summary=Summary()
    stage='扫描文件';checkpoint(True)
    for listing,bad in walk(disk):
        for p,reason in bad:error(p,reason)
        for d,entries in listing:
            ap,loc,base=describe(d);ap=safe(ap)
            did=con.execute('insert into dirs values(?,?,?)',(safe(d),ap,loc)).lastrowid
            for n,s,a,t,c in entries:
                m,e=classify(n,s,a,base,d)
                total+=1
                rows.append((did,safe(n),s,t//1000000000,c//1000000000,m,e,index_ns(t),index_ns(c)))
                agg=hist[m,e];agg[0]+=1;agg[1]+=s
                h=summary.head.get(m)
                if h is None:h=summary.head[m]=[]
                if len(h)<48:heapq.heappush(h,(s,-total))
                elif s>h[0][0]:heapq.heapreplace(h,(s,-total))
                if len(rows)>=4096:
                    checkpoint()
                    con.executemany('insert into f values(?,?,?,?,?,?,?,?,?)',rows);rows.clear()
            summary.add(ap,loc,hist);hist.clear()
    if rows:con.executemany('insert into f values(?,?,?,?,?,?,?,?,?)',rows)
    if not total:raise ValueError('未读取到文件，保留原有索引')
    summary.write(con)
    con.set_progress_handler(check,16000)
    for step,(key,col) in enumerate([('bydir','d'),('bysize','s desc'),('bymod','t desc'),('bycreate','c desc')],1):
        stage='建立索引 '+str(step)+'/4';current='目录 大小 修改时间 创建时间'.split()[step-1];checkpoint(True)
        con.execute(f'create index {key} on f({col})')
    con.execute('insert into info values(?,?,?)',(time.strftime('%Y-%m-%d %H:%M:%S'),total,skipped))
    con.commit()
    if con.execute('select count(*) from f').fetchone()[0]!=total:raise RuntimeError('索引条目数不一致')

def main():
    global stage,current
    setup()
    disk=sys.argv[1]
    if disk not in drives():raise ValueError('未检测到该磁盘')
    target=store/(disk[0]+'.db')
    # A process lock prevents simultaneous instances from sharing a staging file.
    with open(store/'scan.lock','a+b') as lock:
        lock.seek(0)
        try:msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:raise ValueError('另一个 V13 窗口正在扫描，请稍后再试')
        if '--pipe' in sys.argv:
            threading.Thread(target=commands,daemon=True).start()
        temp=target.with_suffix('.building')
        temp.unlink(missing_ok=True)
        try:
            con=sqlite3.connect(temp)
            try:build(con,disk)
            finally:con.close()
            stage='发布新索引';current='等待正在读取的请求完成';checkpoint(True)
            for attempt in range(300):
                checkpoint()
                try:os.replace(temp,target);break
                except PermissionError:
                    if attempt==119:raise RuntimeError('索引被占用，请在导出结束后重试')
                    time.sleep(.1)
        finally:temp.unlink(missing_ok=True)
    emit(result='ok',msg=disk+' 扫描完成')
if __name__=='__main__':
    try:main()
    except Exception as e:
        stopped=cancel.is_set() or isinstance(e,InterruptedError)
        emit(result='cancelled' if stopped else 'error',msg='已取消，保留原索引' if stopped else '扫描失败 · '+str(e))
        sys.exit(1)
