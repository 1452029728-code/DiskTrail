import os,re,time,sqlite3,ctypes,datetime,collections,threading
from pathlib import Path
ext={'PDF':'pdf','PPT':'ppt pptx pptm pps ppsx ppsm pot potx potm dps dpt odp','Word':'doc docx docm dot dotx dotm wps wpt odt rtf','照片及图片':'jpg jpeg jpe jfif png apng heic heif hif avif webp gif bmp tif tiff jxl dng cr2 cr3 nef nrw arw raf rw2 orf pef srw raw srf sr2 3fr rwl x3f mpo','TXT':'txt','Markdown':'md markdown mdown mkd mkdn mdtxt mdtext'}
lookup={'.'+e:k for k,v in ext.items() for e in v.split()}
def area(p):
 x=p.lower()
 if '\\kingsoft\\office6\\backup\\' in x:return 'WPS 备份'
 if '\\temp\\' in x or '\\tmp\\' in x:return '临时目录'
 if '\\documents\\tencent files\\' in x or '\\xwechat_files\\' in x or '\\wechat files\\' in x:return '聊天资料'
 if '\\documents\\codex\\' in x:return 'Codex 项目'
 if re.match(r'c:\\users\\[^\\]+\\(desktop|pictures|downloads|documents|onedrive[^\\]*|videos|music|zotero|wps cloud[^\\]*|wpsdrive)\\',x) or x.count('\\')==3 and x.startswith('c:\\users\\'):return '个人常用目录'
 if '\\appdata\\' in x:return '应用数据'
 if x.startswith('c:\\users\\'):return '其他用户目录及开发工具'
 return '系统及其他目录' if x.startswith('c:') else '其他目录'
ext.update({'音频':'mp3 wav wave aac flac m4a m4b ogg oga opus wma amr aiff aif ape ac3 dts mid midi caf mp2 alac au wv silk mka','视频':'mp4 m4v mov avi mkv webm wmv flv f4v mpg mpeg m2ts mts 3gp 3g2 rm rmvb vob asf mxf ogv divx m2v hevc h264 h265'})
S='软件及其数据';C='缓存';T='临时文件'
cache=set('cache cache_data caches gpucache code_cache shadercache dxcache glcache d3dscache computecache grshadercache dawngraphitecache dawnwebgpucache graphitedawncache inetcachE cachestorage cache_storage downloadcache media_cache imagecache deriveddatacache component_crx_cache extensions_crx_cache crx_cache npm-cache pip-cache cachedextensionvsixs ipch htmlcache webcache blob_cache shader_cache httpcache cache2 localcache fontcache cacheddata'.lower().split())
def app(parts):
 a=parts[1].lower()
 if a in ('program files','program files (x86)','programdata','windowsapps','programs','software','软件') and len(parts)>3:return parts[2],True
 if a=='users' and len(parts)>4:
  f=parts[3].lower()
  if f=='appdata' and len(parts)>6:
   i=6 if parts[5].lower() in ('programs','packages') and len(parts)>7 else 5
   return parts[i],True
  if f.startswith('.') or f in ('stm32cube','workbuddy','doubao'):return parts[3],True
  if f=='documents' and len(parts)>5 and parts[4].lower() in ('tencent files','wechat files','xwechat_files','codex','wps cloud files','wpsdrive','solidworks','webview'):return parts[4],True
 if a=='windows':return 'Windows',False
 return ('个人文件' if a=='users' else parts[1] if len(parts)>2 else '根目录'),False
ext.update({
 '表格与数据':'xls xlsx xlsm xlsb xlt xltx csv tsv et ods parquet npy npz mat h5 hdf5',
 '电子书与笔记':'epub mobi azw azw3 djvu caj kdh one onetoc2 enex xmind mind emmx',
 '图纸与三维模型':'dwg dxf step stp iges igs stl objx sldprt sldasm slddrw catpart catproduct prt asm 3mf fbx gltf glb blend skp 3ds vsd vsdx vssx',
 '设计与字体':'psd ai eps cdr svg fig indd sketch ttf otf woff woff2',
 '代码与项目':'py pyw js jsx ts tsx c cpp cxx h hpp cs java go rs swift php sh ps1 bat cmd ipynb m slx mdl uvprojx uvoptx ioc sln csproj vcxproj html css vue sql r lua tex',
 '压缩包':'zip zipx rar 7z tar gz tgz bz2 xz zst cab jar lzh tarball',
 '安装与更新包':'msi msp msix msixbundle appx appxbundle apk aab deb rpm pkg dmg vsix nupkg',
 '数据库':'db sqlite sqlite3 mdb accdb mdf ldf db3 dbf sqlitedb',
 '虚拟磁盘与镜像':'vhd vhdx avhdx vmdk vdi qcow qcow2 iso wim esd img ova ovf',
 '模型与权重':'gguf onnx safetensors pth ckpt pt tflite mlmodel engine caffemodel',
 '备份与恢复':'bak backup old bkp asd wbk swp sav orig autosave',
 '日志与转储':'log etl evtx dmp mdmp hdmp xlog klog trace crash',
 '邮件与日历':'pst ost eml msg mbox ics vcf',
 '字幕与播放列表':'srt ass ssa vtt sub lrc m3u m3u8 pls'})
kinds=['全部文件','大文件 ≥100 MiB','下载目录','聊天资料','屏幕截图','云端占位',*ext,S,C,T,'系统目录','其他文件','迁移暂存']
flags={k:1<<i for i,k in enumerate(kinds)}
types={'.'+e:flags[k] for k,v in ext.items() for e in v.split()}
root=Path(__file__).resolve().parent
store=root/'index'
store.mkdir(exist_ok=True)
def drives():
 mask=ctypes.windll.kernel32.GetLogicalDrives()
 return [chr(i+65)+':' for i in range(26) if mask&(1<<i) and ctypes.windll.kernel32.GetDriveTypeW(chr(i+65)+':\\') in (2,3)]
def dbpath(d):return store/(d[0]+'.db')
def describe(d):
 staged='-迁移暂存-' in d
 if staged:d=re.sub(r'-迁移暂存-[vV][\d.]+(?=\\|$)','',d)
 parts=d.split('\\')+['file']
 ap,soft=app(parts);x=d.lower()
 for j,part in enumerate(parts[1:-1],1):
  if part.lower()=='appdata' and len(parts)>j+3:
   i=j+3 if parts[j+2].lower() in ('programs','packages') and len(parts)>j+4 else j+2
   ap,soft=parts[i],True
   break
  if part.lower() in ('tencent files','wechat files','xwechat_files','stm32cube','program files','program files (x86)','programdata'):
   ap,soft=part if part.lower() not in ('program files','program files (x86)','programdata') else parts[min(j+1,len(parts)-2)],True
   break
 bits={v.lower().replace(' ','_') for v in parts[1:-1]}
 loc=area(d+'\\file')
 mask=1
 if staged:mask|=flags["迁移暂存"]
 if soft:mask|=flags[S]
 if bits&cache or any(v.startswith('webcache_') for v in bits) or ('jetbrains' in bits and 'index' in bits):mask|=flags[C]
 if bits&{'temp','tmp','temporary_internet_files','tempstate','onetemp','onedrivetemp'}:mask|=flags[T]
 if bits&{'downloads','download','下载','filerecv'}:mask|=flags['下载目录']
 if loc=='聊天资料':mask|=flags[loc]
 if bits&{'screenshots','屏幕截图','截屏','screenshot'}:mask|=flags['屏幕截图']
 if bits&{'backup','backups','autorecover','备份'} or loc=='WPS 备份':mask|=flags['备份与恢复']
 if bits&{'logs','log','crashdumps'}:mask|=flags['日志与转储']
 if parts[1].lower() in ('windows','recovery','system volume information'):mask|=flags['系统目录']
 return ap,loc,mask
def classify(n,s,a,mask,d):
 point=n.rfind('.')
 e=n[point:].lower() if point>0 else ''
 if e=='.ts' and s>1048576 and not n.lower().endswith('.d.ts') and any(q in d.lower() for q in ('video','movie','视频','download','m3u8')):mask|=flags['视频']
 else:mask|=types.get(e,0)
 if e=='.exe':
  if not mask&flags['系统目录']:mask|=flags[S]
  if re.search('setup|install|安装|update',n,re.I) and 'uninst' not in n.lower():mask|=flags['安装与更新包']
 if e in ('.msi','.msix','.appx','.msixbundle','.appxbundle','.msp'):mask|=flags[S]
 if e=='.cache' or (n[0] in 'TtIi' and n.lower().startswith(('thumbcache_','iconcache_'))):mask|=flags[C]
 if e in ('.tmp','.temp','.crdownload','.part','.download') or n.startswith('~$'):mask|=flags[T]
 if s>=104857600:mask|=2
 if a&4723712:mask|=flags['云端占位']
 if not mask&~3:mask|=flags['其他文件']
 return mask,normal_ext(e)
def safe(x):return x if x.isascii() else x.encode('utf8','replace').decode()

from functools import lru_cache
@lru_cache(4096)
def normal_ext(e):
 return e if e and len(e)<20 and re.fullmatch(r'\.[\w+-]+',e) else '无常规扩展名'

