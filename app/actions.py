"""Windows x64 file actions. Resolve every target from the current local index."""
import ctypes as c
import json, msvcrt, os, sqlite3, stat, uuid
from contextlib import closing
from catalog import dbpath, drives, flags, root, store

P = c.c_void_p
HRESULT = c.c_long
ole = c.windll.ole32
shell = c.windll.shell32

def guid(value):
    return c.create_string_buffer(uuid.UUID(value).bytes_le)

def check(hr):
    if hr < 0:
        raise OSError(f'Windows 操作失败 (0x{hr & 0xffffffff:08X})')

def invoke(obj, slot, types=(), *args):
    table = c.cast(obj, c.POINTER(c.POINTER(P))).contents
    fn = c.WINFUNCTYPE(HRESULT, P, *types)(table[slot])
    check(fn(obj, *args))

def recycle(path):
    # IFileOperation with per-item progress sink. Veto permanent deletion in PreDeleteItem.
    if c.windll.kernel32.GetDriveTypeW(path[:3]) != 3:
        raise ValueError('仅本地固定磁盘支持移入回收站')
    check(ole.CoInitializeEx(None, 2))
    op, item = P(), P()
    try:
        check(ole.CoCreateInstance(guid('3ad05575-8857-4850-9277-11b85bdb8e09'), None, 1,
                                   guid('947aab5f-0a5c-4c13-b4d6-4bf7836fc9f8'), c.byref(op)))
        check(shell.SHCreateItemFromParsingName(path, None, guid('43826d1e-e718-42ee-bc55-a1e261c37bfe'), c.byref(item)))
        def query(this, iid, out):
            if uuid.UUID(bytes_le=c.string_at(iid, 16)).hex in (
                    '0000000000000000c000000000000046','04b0f1a7949044bc96e14296a31252e2'):
                out[0] = this
                return 0
            out[0] = None
            return -2147467262
        # Windows x64 uses a unified calling convention. Keep callbacks alive through Release.
        qi = c.WINFUNCTYPE(HRESULT, P, P, c.POINTER(P))(query)
        ref = c.WINFUNCTYPE(HRESULT, P)(lambda _: 1)
        ok = c.WINFUNCTYPE(HRESULT, P)(lambda _: 0)
        pre = c.WINFUNCTYPE(HRESULT, P, c.c_uint, P)(
            lambda _, mode, obj: 0 if mode & 0x80 else -2147467260)
        methods = [qi, ref, ref] + [ok]*8 + [pre] + [ok]*7
        table = (P*len(methods))(*(c.cast(fn, P) for fn in methods))
        sink = c.cast(table, P)
        invoke(op, 5, (c.c_uint,), 0x80000 | 0x100000 | 0x2000 | 0x1000 | 0x400 | 0x10 | 4)
        invoke(op, 18, (P, P), item, c.byref(sink))
        invoke(op, 21)
        aborted = c.c_int()
        invoke(op, 22, (P,), c.byref(aborted))
        if aborted.value or os.path.lexists(path):
            raise ValueError('Windows 未能移入回收站')
    finally:
        if op: invoke(op, 2)
        if item: invoke(item, 2)
        ole.CoUninitialize()

def update_index(db, removed):
    db.executemany('delete from f where rowid=?', [(i,) for i in removed])
    db.execute('update info set total=total-?', (len(removed),))
    for k, bit in flags.items():
        batch = [row for row in removed.values() if row[2] & bit]
        if not batch: continue
        db.execute('update totals set n=n-?,s=s-? where k=?',
                   (len(batch), sum(row[1] for row in batch), k))
        opts, head = map(json.loads, db.execute('select opts,head from prepared where k=?',(k,)).fetchone())
        apps, formats = dict(opts['apps']), dict(opts['formats'])
        for _, size, _, ext, app, area, *_ in batch:
            apps[app] -= size
            formats[ext] -= 1
        for field, values in [('ap', {r[4] for r in batch if not apps[r[4]]}),
                              ('loc', {r[5] for r in batch})]:
            for value in values:
                if not db.execute(f'select 1 from dirs cross join f on f.d=dirs.rowid where {field}=? and m&? limit 1',
                                  (value,bit)).fetchone():
                    if field=='ap': apps.pop(value)
                    else: opts['areas'].remove(value)
        opts['apps'] = sorted(apps.items(), key=lambda r:-r[1])
        opts['formats'] = sorted(((e,n) for e,n in formats.items() if n), key=lambda r:-r[1])
        if removed.keys() & set(head):
            count = db.execute('select n from totals where k=?',(k,)).fetchone()[0]
            order = '+s' if count<30000 else 's'
            head = [r[0] for r in db.execute(f'select rowid from f where m&? order by {order} desc,rowid limit 48',(bit,))]
        db.execute('update prepared set opts=?,head=? where k=?',(json.dumps(opts),json.dumps(head),k))

def remove(d, version, body):
    mode = body.get('mode')
    items = body.get('items')
    if d not in drives() or not version or mode not in ('recycle','permanent'):
        raise ValueError('磁盘、版本或操作无效')
    if body.get('confirm') != ('删除' if mode=='permanent' else 'recycle'):
        raise ValueError('请确认删除方式')
    if not isinstance(items,list) or not 1 <= len(items) <= 2000:
        raise ValueError('一次请选择 1 至 2000 个文件')
    removed, failed, targets = {}, [], {}
    with open(store/'scan.lock','a+b') as lock:
        lock.seek(0)
        try: msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        except OSError: raise ValueError('扫描或文件操作进行中，请稍后重试')
        p = dbpath(d)
        with closing(sqlite3.connect(p.as_uri()+'?mode=rw',uri=True)) as db, db:
            db.execute('begin immediate')
            if version != str(p.stat().st_mtime_ns): raise ValueError('索引已更新，请刷新后重新选择')
            for i, expected in items:
                if type(i)!=int or i in targets: raise ValueError('文件选择无效')
                row = db.execute(r"""select p||'\'||n,s,m,e,ap,loc,mt_ns,ct_ns
                                     from f join dirs on f.d=dirs.rowid where f.rowid=?""",(i,)).fetchone()
                if not row or row[0]!=expected: raise ValueError('文件列表已变化，请重新扫描')
                targets[i]=row
            for i, row in targets.items():
                path, size, mask, _, _, _, mt, ct = row
                try:
                    norm = os.path.normcase(path)
                    if (not path.startswith(d+'\\') or ':' in path[2:] or
                        mask & (flags['系统目录'] | flags['云端占位']) or
                        norm.startswith(os.path.normcase(str(root.parent))+'\\') or
                        '\\$recycle.bin\\' in norm or os.path.normcase(os.path.realpath(path,strict=True))!=norm):
                        raise ValueError('受保护的路径、云端占位文件或链接')
                    st = os.lstat(path)
                    if not stat.S_ISREG(st.st_mode) or st.st_file_attributes & (4|1024|4096):
                        raise ValueError('系统文件、链接或离线文件')
                    if (st.st_size,st.st_mtime_ns,st.st_birthtime_ns)!=(size,int(mt),int(ct)):
                        raise ValueError('文件已变化，请重新扫描')
                    if mode=='recycle': recycle(path)
                    else: os.remove(path)
                    removed[i]=row
                except (OSError,ValueError) as e:
                    failed.append([path,str(e)])
            warning=''
            if removed:
                try:
                    update_index(db,removed)
                    db.commit()
                except Exception:
                    db.rollback()
                    warning='索引更新失败，请重新扫描。'
    return dict(done=len(removed),failed=failed,warning=warning)
