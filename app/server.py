"""Local V14 server. The UI only reads committed snapshots. Scans never run on HTTP threads."""
import contextlib,csv,datetime,http.server,io,json,os,secrets,shutil,sqlite3,subprocess,sys,threading,time,urllib.parse,re,collections
from pathlib import Path
from catalog import root,flags,kinds,dbpath,drives
assets={'style.css':'text/css','ui.js':'text/javascript','icons.js':'text/javascript',
        'drive.svg':'image/svg+xml','mark.svg':'image/svg+xml'}
prefs_path=root/'index'/'appearance.json'
prefs_lock=threading.Lock()

def appearance(data):
    if not isinstance(data,dict):return {}
    return {k:v for k,v in data.items() if k in ('dark','compact','narrow','hideOverview','quiet') and type(v)==bool}

def read_preferences():
    try:return appearance(json.loads(prefs_path.read_text(encoding='utf8')))
    except (OSError,ValueError):return {}

token=secrets.token_urlsafe(24)
last=time.monotonic()
poster_slots=threading.Semaphore(1)
def picture(path):
    # Load decoder lazily. Work on one local file at a time, excluding cloud placeholders.
    from PIL import Image,ImageOps
    with poster_slots,Image.open(path) as im:
        if im.width*im.height>64000000:raise ValueError('请查看原图')
        im.draft('RGB',(512,512))
        im.thumbnail((512,512))
        im=ImageOps.exif_transpose(im)
        out=io.BytesIO()
        if 'A' in im.getbands() or 'transparency' in im.info:
            im.convert('RGBA').save(out,'PNG',compress_level=1)
            return out.getvalue(),'image/png'
        im.convert('RGB').save(out,'JPEG',quality=83)
        return out.getvalue(),'image/jpeg'

lock=threading.Lock()
worker=None
progress={'busy':False,'count':0,'folders':0,'disk':'','msg':'','serial':0}
def snapshot():
    with lock:return dict(progress)

def run_scan(disk,quiet):
    global progress,worker
    with lock:
        if progress['busy']:return
        if disk not in drives():raise ValueError('磁盘不可用')
        args=[str(Path(sys.executable).with_name('python.exe')),'-E','-s','-B',str(root/'worker.py'),disk,'--pipe']
        if quiet:args.append('--quiet')
        child=subprocess.Popen(args,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
             creationflags=subprocess.CREATE_NO_WINDOW|subprocess.BELOW_NORMAL_PRIORITY_CLASS,cwd=root)
        worker=child
        progress={'busy':True,'serial':progress['serial']+1,'disk':disk,'stage':'启动扫描','count':0,'folders':0,'path':'','elapsed':0,'quiet':quiet,'paused':False,'request':''}
    def watch():
        global worker
        try:
            for line in child.stdout:
                obj=json.loads(line)
                with lock:
                    progress.update(obj)
                    if (obj.get('paused') and progress['request']=='pause') or (obj.get('paused')==False and progress['request']=='resume'):
                        progress['request']=''
        finally:
            child.stdin.close();child.stdout.close();child.wait()
            with lock:
                worker=None
                if not progress.get('result'):progress.update(result='error',msg='扫描进程未正常退出，原索引仍可使用。')
                progress.update(busy=False,paused=False,request='')
    threading.Thread(target=watch,daemon=True).start()

def control(cmd):
    with lock:
        if not worker or worker.poll()!=None or progress['request']=='stop':return
        try:
            worker.stdin.write({'pause':b'P','resume':b'R','stop':b'X'}[cmd]);worker.stdin.flush()
            progress['request']=cmd
        except (OSError,ValueError):pass

# Only a small number of simultaneous searches can run; superseded requests release
# SQLite promptly. Cache entries are immutable and keyed to the published snapshot.
slots=threading.BoundedSemaphore(2)
requests=collections.OrderedDict()
cache=collections.OrderedDict()
querylock=threading.Lock()
def cache_get(key):
    with querylock:
        v=cache.get(key)
        if v is not None:cache.move_to_end(key)
        return v
def cache_put(key,value):
    with querylock:
        cache[key]=value
        while len(cache)>64:cache.popitem(last=False)
    return value
class Superseded(Exception):pass
@contextlib.contextmanager
def connection(d,ver=None):
    p=dbpath(d)
    if not p.is_file():raise ValueError('请先扫描磁盘')
    with contextlib.closing(sqlite3.connect(p.as_uri()+'?mode=ro',uri=True)) as db:
        db.executescript('pragma query_only=on;pragma temp_store=memory;pragma cache_size=-4096;pragma mmap_size=134217728;')
        version=str(p.stat().st_mtime_ns)
        if ver and ver!=version:raise ValueError('索引已更新，请刷新。')
        yield db,version
def csv_time(seconds):
    try:
        return datetime.datetime.fromtimestamp(seconds).isoformat(sep=' ')
    except (OSError, ValueError, OverflowError):
        # Windows may reject pre-1970 dates. Keep the original instant explicit.
        try:
            utc=datetime.datetime(1970,1,1)+datetime.timedelta(seconds=seconds)
            return utc.isoformat(sep=' ')+' UTC'
        except OverflowError:
            return str(seconds)+' (Unix seconds)'

def day_start(day):
    try:
        return int(day.timestamp())
    except (OSError, ValueError, OverflowError):
        # Use the local UTC offset when the Windows CRT cannot represent the date.
        zone=datetime.datetime.now().astimezone().tzinfo
        return int(day.replace(tzinfo=zone).timestamp())

def search(db,q,export=False):
    k=q.get('k',kinds[0]);bit=flags[k]
    simple=not any(q.get(x) for x in ('area','app','ext','size','c1','c2','t1','t2','q'))
    pg=max(0,int(q.get('pg',0)))
    columns='select f.rowid,n,p,s,t,c,m,e,ap,loc from f join dirs on dirs.rowid=f.d '
    if simple and not export:
        count,weight=db.execute('select n,s from totals where k=?',(k,)).fetchone()
        if not count:return dict(rows=[],count=0,weight=0,pg=0)
        if pg==0 and q.get('sort','s')=='s':
            ids=json.loads(db.execute('select head from prepared where k=?',(k,)).fetchone()[0])
            refs=','.join('?' for _ in ids)
            rows=db.execute(columns+'where f.rowid in ('+refs+') order by s desc,f.rowid',ids).fetchall()
            return dict(rows=rows,count=count,weight=weight,pg=0)
    cond=[];arg=[]
    def add(s,v):cond.append(s);arg.append(v)
    if bit!=1:add('(f.m & ?) != 0',bit)
    for key,col in [('area','loc'),('app','ap'),('ext','e')]:
        if q.get(key):add(col+'=?',q[key])
    if q.get('size'):add('s>=?',int(float(q['size'])*1048576))
    for col in ['c','t']:
        for tail,op in [('1','>='),('2','<')]:
            if q.get(col+tail):
                date=datetime.datetime.strptime(q[col+tail],'%Y-%m-%d')+datetime.timedelta(days=int(tail=='2'))
                add(col+op+'?',day_start(date))
    # Search the directory text once per folder, not once per file.
    for w in q.get('q','').split()[:12]:
        if '\\' in w:add('instr(lower(p||char(92)||n),lower(?))>0',w)
        else:
            cond.append('(f.d in (select rowid from dirs where instr(lower(p),lower(?))>0) or instr(lower(n),lower(?))>0)')
            arg.extend([w,w])
    order={'s':'s desc','t':'t desc','c':'c desc','old':'t','born':'c','name':'n collate nocase','reverse':'n collate nocase desc','small':'s'}[q.get('sort','s')]
    where=(' where '+' and '.join(cond) if cond else '')
    if not simple and not export:
        needdir=q.get('app') or q.get('area') or '\\' in q.get('q','')
        src=' from f join dirs on dirs.rowid=f.d' if needdir else ' from f'
        count,weight=db.execute('select count(*),coalesce(sum(s),0)'+src+where,arg).fetchone()
        if not count:return dict(rows=[],count=0,weight=0,pg=0)
    if not export and count<30000 and order[0] in 'stc':order='+'+order
    sql=columns+where+' order by '+order+',f.rowid'
    if export:return db.execute(sql,arg)
    pg=min(pg,max(0,(count-1)//48))
    rows=db.execute(sql+' limit 48 offset ?',arg+[pg*48]).fetchall()
    return dict(rows=rows,count=count,weight=weight,pg=pg)

def options(db,k):
    return json.loads(db.execute('select opts from prepared where k=?',(k,)).fetchone()[0])

def fetch(d,cmd,q):
    key=(d,cmd,tuple(sorted((k,v) for k,v in q.items() if k not in ('client','seq'))))
    ticket=q.get('client','')[:48]
    seq=int(q.get('seq',0))
    if ticket:
        with querylock:
            if requests.get(ticket,0)>seq:raise Superseded()
            requests[ticket]=seq;requests.move_to_end(ticket)
            if len(requests)>32:requests.popitem(last=False)
    def stale():return bool(ticket and requests.get(ticket,seq)>seq)
    def interrupted():return int(stale())
    if str(dbpath(d).stat().st_mtime_ns)!=q.get('ver'):raise ValueError('索引已更新，请刷新。')
    cached=cache_get(key)
    if cached is not None:return cached
    with slots:
        if stale():raise Superseded()
        with connection(d,q.get('ver')) as (db,_):
            db.set_progress_handler(interrupted,8000)
            try:
                r=search(db,q) if cmd=='find' else options(db,q['k'])
            except sqlite3.OperationalError:
                if stale():raise Superseded()
                raise
    return cache_put(key,r)

def info(d,initial=False):
    o=dict(space=shutil.disk_usage(d+'\\'),stats=[],info=None,status=snapshot())
    if dbpath(d).is_file():
        with connection(d) as (db,version):
            o.update(info=db.execute('select * from info').fetchone(),stats=db.execute('select * from totals order by rowid').fetchall(),version=version)
            if initial:
                o.update(first=search(db,{}),facets=options(db,kinds[0]))
    return o
def verify(d,p):
    if not p.startswith(d+'\\') or os.path.normcase(os.path.realpath(p))!=os.path.normcase(p) or not os.path.isfile(p):
        raise ValueError('原文件已移动或为链接')
class Server(http.server.ThreadingHTTPServer):
    request_queue_size=64
    def handle_error(self,*a):pass
class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self,*a):pass
    def reply(self,v,typ='application/json',code=200):
        if not isinstance(v,bytes):v=json.dumps(v,ensure_ascii=False,separators=(',',':')).encode()
        self.send_response(code);self.send_header('Content-Type',typ);self.send_header('Content-Length',str(len(v)));self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.send_header('Referrer-Policy','no-referrer');self.send_header('Content-Security-Policy',"default-src 'self'; frame-ancestors 'none'; img-src 'self' blob: data:; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'none'");self.end_headers();self.wfile.write(v)
    def do_POST(self):self.do_GET()
    def do_GET(self):
        global last
        try:
            url=urllib.parse.urlsplit(self.path)
            if self.headers.get('Host')!=host or not url.path.startswith('/'+token+'/') or self.headers.get('Sec-Fetch-Site','none') not in ('same-origin','none'):return self.send_error(403)
            last=time.monotonic()
            cmd=url.path.split('/')[-1];q={k:v[-1] for k,v in urllib.parse.parse_qs(url.query).items()}
            if cmd in ('scan','stop','pause','resume','reveal','remove','appearance') and (self.command!='POST' or self.headers.get('X-Local')!='1' or self.headers.get('Origin')!='http://'+host):return self.send_error(403)
            if cmd in assets:
                return self.reply((root/cmd).read_bytes(),assets[cmd]+'; charset=utf-8')
            if cmd=='appearance':
                length=int(self.headers.get('Content-Length','0'))
                if not 0<length<=512:raise ValueError('外观设置过长')
                data=appearance(json.loads(self.rfile.read(length)))
                with prefs_lock:
                    tmp=prefs_path.with_suffix('.tmp')
                    tmp.write_text(json.dumps(data),encoding='utf8')
                    os.replace(tmp,prefs_path)
                return self.reply(True)
            if cmd=='':
                try:boot=info('C:',True)
                except (OSError,sqlite3.Error):boot=None
                preload=json.dumps(dict(initial=boot,preferences=read_preferences()),ensure_ascii=False,separators=(',',':')).replace('<','\\u003c').encode()
                return self.reply((root/'ui.html').read_bytes().replace(b'__BOOT__',preload),'text/html; charset=utf-8')
            if cmd=='status':return self.reply(snapshot())
            if cmd=='drives':return self.reply(drives())
            d=q.get('disk','C:')
            if not re.fullmatch('[A-Z]:',d):raise ValueError('无效磁盘')
            if cmd=='remove':
                from actions import remove
                length=int(self.headers.get('Content-Length','0'))
                if not 0<length<=4194304:raise ValueError('请选择较少的文件')
                body=json.loads(self.rfile.read(length))
                with lock:
                    if progress['busy']:raise ValueError('请等待扫描结束后再删除')
                    result=remove(d,q.get('ver'),body)
                return self.reply(result)
            if cmd=='scan':
                run_scan(d,q.get('mode')=='quiet');return self.reply(snapshot())
            if cmd in ('stop','pause','resume'):
                control(cmd);return self.reply(snapshot())
            if cmd=='info':return self.reply(info(d,True))
            if cmd in ('find','options'):return self.reply(fetch(d,cmd,q))
            with connection(d,q.get('ver')) as (db,_):
                if cmd in ('export','skip'):
                    self.send_response(200);self.send_header('Content-Type','text/csv; charset=utf-8');self.send_header('Content-Disposition','attachment; filename="Disk-'+d[0]+'-'+cmd+'-V14.csv"');self.send_header('Cache-Control','no-store');self.end_headers()
                    out=io.StringIO();out.write('\ufeff');w=csv.writer(out);w.writerow(['路径','原因'] if cmd=='skip' else ['完整路径','字节','创建时间','修改时间','分类'])
                    for r in (db.execute('select * from err') if cmd=='skip' else search(db,q,True)):
                        if cmd=='skip':w.writerow(r)
                        else:w.writerow([r[2]+'\\'+r[1],r[3],csv_time(r[5]),csv_time(r[4]),' / '.join(k for k,b in flags.items() if k!=kinds[0] and r[6]&b)])
                        if out.tell()>65536:self.wfile.write(out.getvalue().encode());out.seek(0);out.truncate()
                    self.wfile.write(out.getvalue().encode());return
                if cmd not in ('reveal','media','poster'):return self.send_error(404)
                n,p,m,e=db.execute('select n,p,m,e from f join dirs on dirs.rowid=f.d where f.rowid=?',(int(q['id']),)).fetchone()
            p=p+'\\'+n;verify(d,p)
            if cmd=='reveal':
                try:
                    result=subprocess.run([sys.executable,'-E','-s','-B',str(root/'reveal.py'),p],timeout=7,creationflags=subprocess.CREATE_NO_WINDOW)
                except subprocess.TimeoutExpired:
                    raise ValueError('资源管理器响应超时，请稍后再试。')
                if result.returncode==1:raise ValueError('无法打开文件所在位置，请确认文件仍存在。')
                return self.reply(dict(visible=result.returncode==0))
            if not m&(flags['照片及图片']|flags['音频']|flags['视频']) or m&flags['云端占位']:return self.send_error(403)
            if cmd=='poster':
                if not m&flags['视频']:return self.send_error(403)
                try:
                    with poster_slots:
                        run=subprocess.run([str(root/'thumb.exe'),p],capture_output=True,timeout=7,creationflags=subprocess.CREATE_NO_WINDOW|subprocess.BELOW_NORMAL_PRIORITY_CLASS)
                    if run.returncode==0 and run.stdout.startswith(bytes([255,216])):return self.reply(run.stdout,'image/jpeg')
                except (OSError,subprocess.TimeoutExpired):pass
                return self.send_error(404)
            if 'preview' in q and m&flags['照片及图片']:
                try:
                    data,fmt=picture(p)
                    return self.reply(data,fmt)
                except (ImportError,ValueError,OSError):
                    if os.path.getsize(p)>8*1024*1024:return self.send_error(415)
            typ={'.ts':'video/mp2t','.mkv':'video/x-matroska','.m4a':'audio/mp4','.mov':'video/quicktime'}.get(e) or __import__('mimetypes').guess_type(n)[0] or 'application/octet-stream'
            if typ.split('/')[0] not in ('image','audio','video'):typ='application/octet-stream'
            with open(p,'rb') as f:
                length=os.fstat(f.fileno()).st_size;lo=0;hi=length-1
                match=re.fullmatch(r'bytes=(\d+)-(\d*)',self.headers.get('Range',''))
                if match:
                    lo=int(match[1]);hi=min(hi,int(match[2] or hi))
                    if 'preview' in q:hi=min(hi,lo+524287)
                if lo>hi:return self.send_error(416)
                self.send_response(206 if match else 200)
                if match:self.send_header('Content-Range',f'bytes {lo}-{hi}/{length}')
                self.send_header('Accept-Ranges','bytes');self.send_header('Content-Length',str(hi-lo+1));self.send_header('Content-Type',typ);self.send_header('X-Content-Type-Options','nosniff');self.send_header('Cache-Control','private, no-store');self.send_header('Content-Security-Policy',"default-src 'none'; sandbox");self.end_headers()
                f.seek(lo)
                while lo<=hi:
                    chunk=f.read(min(128*1024,hi-lo+1))
                    if not chunk:break
                    self.wfile.write(chunk);lo+=len(chunk)
        except Superseded:self.reply({'cancelled':True})
        except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError):pass
        except Exception as ex:self.reply({'error':str(ex)},code=400)
if __name__=='__main__':
    server=Server(('127.0.0.1',0),Handler)
    host='127.0.0.1:'+str(server.server_port)
    url='http://'+host+'/'+token+'/'
    server.timeout=2
    if '--test' in sys.argv:print(url,flush=True)
    else:
        browser=next((str(Path(os.environ[key])/rel) for key in ('ProgramFiles','ProgramFiles(x86)','LOCALAPPDATA') if key in os.environ for rel in ('Google/Chrome/Application/chrome.exe','Microsoft/Edge/Application/msedge.exe') if (Path(os.environ[key])/rel).is_file()),None)
        if browser:subprocess.Popen([browser,'--app='+url,'--window-size=1440,920'])
        else:__import__('webbrowser').open(url)
    while time.monotonic()-last<180 or progress['busy']:
        if progress['busy'] and progress.get('paused') and time.monotonic()-last>=180:
            control('stop')
        server.handle_request()
    server.server_close()
