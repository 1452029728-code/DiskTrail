'use strict'
if(document.getElementById('boot')){
const $=id=>document.getElementById(id),node=(tag,text='',cls='')=>{let a=document.createElement(tag);a.textContent=text;a.className=cls;return a},val=id=>$(id).value,sz=s=>{let i=Math.min(4,Math.floor(Math.log2(Math.max(1,s))/10));return (s/1024**i).toFixed(i?2:0)+' '+['B','KiB','MiB','GiB','TiB'][i]},date=d=>[d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-'),stamp=s=>{let d=new Date(s*1000);return date(d)+' '+d.toTimeString().slice(0,8)},path=r=>r[2]+'\\'+r[1]

let k='全部文件',ver='',stats=[],bits={},rows=[],pg=0,idx=0,grid=false,seq=0,oid=0,busy=false,timer,activeDisk='C:',lastQuery,infoId=0
let facets=new Map(),client=crypto.randomUUID?.()||Array.from(crypto.getRandomValues(new Uint32Array(4))).join('-'),findController=null,optsController=null
function uri(cmd,params={}){return cmd+'?'+new URLSearchParams({disk:activeDisk,ver,...params})}
async function call(cmd,params={},post=false,signal=undefined,body=undefined){
 let r
 try{r=await fetch(uri(cmd,params),{signal,...(post?{method:'POST',body,headers:{'X-Local':'1'}}:{})})}
 catch(e){
  if(e.name==='AbortError')throw e
  throw Error('无法连接本机扫描服务。请关闭这个窗口，重新双击解压目录里的 DiskManager.exe。')
 }
 if(r.status===403||r.status===404)throw Error('当前窗口的连接已失效，请重新双击 DiskManager.exe。')
 let o=await r.json();if(o.error)throw Error(o.error);return o
}
function warn(e){$('warn').textContent=e.message||e;$('loading').textContent=''}
window.onunhandledrejection=e=>{if(e.reason?.name!='AbortError')warn(e.reason)}
function has(r,t){return !!(BigInt(r[6])&(bits[t]||0n))}
const boot=JSON.parse($('boot').textContent)
const prefs={dark:false,narrow:false,compact:false,hideOverview:false,quiet:false,...boot.preferences}
let criteria={},matched=0,anchor=-1,toastTimer,saveTimer,saveQueue=Promise.resolve()
const narrowScreen=matchMedia('(max-width:900px)')
const reduce=matchMedia('(prefers-reduced-motion:reduce)')
const title=(element,text)=>{element.title=text;element.setAttribute('aria-label',text)}
const pressed=(el,on)=>el.setAttribute('aria-pressed',String(!!on))
const all=(selector,base=document)=>[...base.querySelectorAll(selector)]
for(const el of all('[data-icon]')){
 el.prepend(icon(el.dataset.icon,el.tagName==='I'?14:18))
 if(el.title&&!el.textContent.trim())title(el,el.title)
}
function notify(message){
 const box=$('toast'),parent=document.querySelector('dialog[open]')||document.body
 if(parent!==box.parentElement)parent.append(box)
 clearTimeout(toastTimer);box.hidden=false;box.textContent=message
 toastTimer=setTimeout(()=>box.hidden=true,2400)
}
function appearance(save=false){
 document.documentElement.classList.toggle('dark',prefs.dark)
 for(let name of ['narrow','compact','hideOverview'])document.body.classList.toggle(name,!!prefs[name])
 $('theme').replaceChildren(icon(prefs.dark?'sun':'moon',20))
 title($('theme'),prefs.dark?'切换浅色模式':'切换深色模式')
 title($('overviewToggle'),prefs.hideOverview?'显示空间概览':'收起空间概览')
 title($('density'),prefs.compact?'恢复标准行高':'使用紧凑行高')
 pressed($('density'),prefs.compact);pressed($('overviewToggle'),!prefs.hideOverview)
 $('density').classList.toggle('active',prefs.compact)
 $('scanMode').value=prefs.quiet?'quiet':'normal'
 $('modeHint').textContent=prefs.quiet?'单路读取，减少扫描时的资源占用。':'最多同时读取 3 批目录，扫描时可暂停。'
 title($('modeLabel'),'当前为'+(prefs.quiet?'低占用扫描':'均衡扫描')+'，点击切换模式')
 if(save){
  clearTimeout(saveTimer)
  saveTimer=setTimeout(()=>{
   saveQueue=saveQueue.then(()=>call('appearance',{},true,undefined,JSON.stringify(prefs)))
    .catch(()=>notify('本次外观已生效，未能保存设置'))
  },180)
 }
}
appearance()
function drawer(open){
 document.body.classList.toggle('drawerOpen',open)
 $('shade').hidden=!open
}
$('shade').onclick=()=>drawer(false)
narrowScreen.onchange=()=>drawer(false)
$('toggleSide').onclick=()=>{
 if(narrowScreen.matches)return drawer(true)
 prefs.narrow=!prefs.narrow;appearance(true)
}
$('theme').onclick=()=>{prefs.dark=!prefs.dark;appearance(true)}
$('density').onclick=()=>{prefs.compact=!prefs.compact;appearance(true);drawer(false);if(grid)setMode(false)}
$('overviewToggle').onclick=()=>{prefs.hideOverview=!prefs.hideOverview;appearance(true)}
$('scanMode').onchange=()=>{prefs.quiet=val('scanMode')==='quiet';appearance(true);if(ver)notify('已切换为'+(prefs.quiet?'低占用扫描':'均衡扫描'))}
$('help').onclick=()=>{drawer(false);$('tips').showModal()}
for(let b of all('[data-close]'))b.onclick=()=>b.closest('dialog').close()
for(let w of all('dialog:not(#confirm)')){
 w.addEventListener('click',e=>{
  if(e.target!==w)return
  const r=w.getBoundingClientRect()
  if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)w.close()
 })
}

const categoryIcons=['files','large','export','chat','camera','cloud','pdf','screen','word','image','text','md',
 'audio','video','table','book','large','design','code','zip','install','db','drive','model','reset','log',
 'mail','subtitle','apps','cache','clock','shield','other','folder']
const groups=[
 ['快捷访问',[0,1,2,3,4,5]],['图片与影音',[9,13,12]],['文档与资料',[6,7,8,14,10,11,15,26,27]],
 ['软件与清理',[28,29,30,20,25,24,33]],['工程与存储',[16,17,18,19,21,22,23,31,32]]
]
const folded=new Set()
function initNav(){
 const nav=$('nav'),scroll=nav.scrollTop
 nav.replaceChildren();bits={};stats.forEach(([t],i)=>bits[t]=1n<<BigInt(i))
 for(const [name,items] of groups){
  const label=node('button',name,'group'),group=node('div')
  label.append(icon('down',14));nav.append(label,group)
  const fold=()=>{group.hidden=folded.has(name);label.setAttribute('aria-expanded',String(!group.hidden))}
  label.onclick=()=>{if(folded.has(name))folded.delete(name);else folded.add(name);fold()}
  fold()
  for(const i of items){
   const [t,n,s]=stats[i],b=node('button'),label=i===1?'大文件':t
   b.dataset.k=t;title(b,t+' · '+n.toLocaleString()+' 项 · '+sz(s))
   b.append(icon(categoryIcons[i]),node('span',label),node('small',n.toLocaleString()))
   b.onclick=()=>{
    drawer(false)
    if(k===t)return
    k=t;grid=['视频','照片及图片','屏幕截图'].includes(k)
    for(const field of ['app','ext','area'])delete criteria[field]
    selectKind()
   }
   group.append(b)
  }
 }
 nav.scrollTop=scroll
}
function landing(on){
 document.body.classList.toggle('blank',on)
 $(on?'startDisk':'driveSlot').append($('drive'))
 $(on?'startScan':'scanSlot').append($('scanner'))
 $('scanText').textContent=busy?(latest?.paused?'已暂停':'扫描中'):(on?'开始扫描':'重新扫描')
}
function space([total,used,free]){
 const percent=total?Math.min(100,100*used/total):0,[n,unit]=sz(free).split(' ')
 $('volumeName').textContent=activeDisk[0]+' 盘'
 $('free').replaceChildren(n,node('small',unit))
 $('usage').textContent='已用 '+percent.toFixed(1)+'%　共 '+sz(total)
 $('startCapacity').querySelector('small').textContent='可用 '+sz(free)+'　共 '+sz(total)
 for(let el of all('#bar,#startCapacity i')){
  el.style.width=percent+'%';el.parentNode.title='已用 '+sz(used)+' · 可用 '+sz(free)
 }
 $('bar').parentNode.setAttribute('aria-valuenow',percent.toFixed(1))
}
function abortUI(){
 hideTip()
 seq++;oid++;findController?.abort();optsController?.abort();clearTimeout(timer)
 hideMenu();resetFrames();picks.clear();rows=[];syncPicks()
 for(const id of ['view','ranking','filters','basket'])if($(id).open)$(id).close()
 $('grid').classList.remove('changing');$('grid').replaceChildren()
 $('pills').replaceChildren();$('segments').replaceChildren();$('export').removeAttribute('href')
 $('count').textContent='';$('warn').textContent=''
}
async function info(o=null,preserve=false){
 const my=++infoId
 if(!o)o=await call('info')
 if(my!==infoId)return
 abortUI();facets.clear();stats=o.stats;ver=o.version||''
 landing(!ver);space(o.space)
 $('info').replaceChildren();$('loading').textContent='';$('scan').disabled=busy
 if(!ver){
  $('nav').replaceChildren();$('pg').value=1;$('next').disabled=$('prev').disabled=true
  return
 }
 if(!preserve){criteria={};$('q').value='';$('sort').value='s'}
 const a=node('a',o.info[2].toLocaleString()+' 处未覆盖')
 a.href=uri('skip');a.title='导出未覆盖位置及原因'
 $('info').append(icon('clock',14),node('span','上次扫描 '+o.info[0]),a)
 facets.set('全部文件',o.facets)
 initNav()
 await selectKind(preserve?null:o.first)
}

// Sources are always calculated over the whole category, independently of table filters.
const palette=['#7660f5','#38bcbe','#5199ff','#ffb450','#ed80ae','#ced4e5']
let appRanking=[],rankMatches=[],rankLimit=0
const smallLegend=matchMedia('(max-width:1160px)')
smallLegend.onchange=()=>{if(ver&&facets.has(k))sourceOverview(facets.get(k))}
function showTip(target,name,size,total){
 const t=$('sourceTip'),r=target.getBoundingClientRect()
 t.replaceChildren(name,node('b',sz(size)+' · '+(total?100*size/total:0).toFixed(1)+'%'))
 t.hidden=false
 t.style.left=Math.max(8,Math.min(innerWidth-t.offsetWidth-10,r.left+(r.width-t.offsetWidth)/2))+'px'
 t.style.top=Math.max(8,r.top-t.offsetHeight-6)+'px'
}
function hideTip(){$('sourceTip').hidden=true}

function chooseSource(app){
 if(app&&criteria.app!==app)criteria.app=app
 else delete criteria.app
 if($('ranking').open)$('ranking').close()
 find()
}
function sourceOverview(data){
 appRanking=data.apps
 const total=appRanking.reduce((sum,[,s])=>sum+s,0)
 hideTip()
 const max=smallLegend.matches?4:6
 const visible=appRanking.slice(0,appRanking.length>max?max-1:max)
 const rest=appRanking.length-visible.length
 if(rest)visible.push(['其他来源',total-visible.reduce((sum,[,s])=>sum+s,0)])
 $('sourceScope').textContent=k
 $('showSources').disabled=!appRanking.length
 const bar=$('segments'),legend=$('pills')
 legend.replaceChildren();bar.replaceChildren()
 if(!visible.length){legend.append(node('small','此分类暂无文件'));return}
 visible.forEach(([name,size],i)=>{
  const other=!!rest&&i===max-1
  const btn=node('button'),seg=node('button')
  btn.append(node('i','','dot'),node('span',name,'crop'),node('b',sz(size)))
  legend.append(btn)
  if(size>0){seg.style.flexGrow=size/total;bar.append(seg)}
  for(const b of [btn,seg]){
   b.style.setProperty('--swatch',other?palette[5]:palette[i])
   if(!other)b.dataset.name=name
   b.setAttribute('aria-label',name+' · '+sz(size)+' · '+(total?size/total*100:0).toFixed(1)+'%'+(other?'，查看全部':'，点击筛选'))
   b.onclick=()=>{hideTip();other?openRanking():chooseSource(name)}
   b.onmouseenter=b.onfocus=()=>{showTip(b,name,size,total);for(let el of [btn,seg])el.classList.add('lit')}
   b.onmouseleave=b.onblur=()=>{hideTip();for(let el of [btn,seg])el.classList.remove('lit')}
  }
 })
 reflectSource()
}
function reflectSource(){
 for(const b of all('#sources [data-name]')){
  const on=b.dataset.name===criteria.app
  b.classList.toggle('chosen',on);pressed(b,on)
 }
}
function openRanking(){
 $('rankQuery').value='';$('rankScope').textContent=k+' · '+appRanking.length.toLocaleString()+' 个来源，点击一项筛选文件。'
 $('unfilterApp').disabled=!criteria.app
 $('ranking').showModal();rankSearch()
}
function rankSearch(){
 const query=val('rankQuery').trim().toLowerCase()
 rankMatches=query?appRanking.filter(([name])=>name.toLowerCase().includes(query)):appRanking
 $('rankList').replaceChildren();$('rankList').scrollTop=0;rankLimit=0
 if(!rankMatches.length)$('rankList').append(node('p','没有匹配的来源'))
 moreSources()
}
function moreSources(){
 const start=rankLimit;rankLimit=Math.min(start+80,rankMatches.length)
 const total=appRanking.reduce((sum,[,size])=>sum+size,0)
 for(let i=start;i<rankLimit;i++){
  const [name,size]=rankMatches[i],share=total?100*size/total:0
  const button=node('button'),row=node('div','','row'),track=node('div','','track'),fill=node('i')
  button.title=name;button.classList.toggle('chosen',criteria.app===name)
  row.append(node('span',name,'crop'),node('span','','spacer'),node('b',sz(size)),node('small',share.toFixed(1)+'%'))
  fill.style.width=share+'%';fill.style.setProperty('--swatch',palette[Math.min(i,4)])
  track.append(fill);button.append(row,track);button.onclick=()=>chooseSource(name)
  $('rankList').append(button)
 }
 $('moreSources').hidden=rankLimit>=rankMatches.length
}
$('moreSources').onclick=moreSources;$('rankQuery').oninput=rankSearch
$('showSources').onclick=openRanking;$('unfilterApp').onclick=()=>chooseSource('')

// Date and facet edits stay inside the drawer until Apply.
const dates=['c','t'],facetsFields=['app','area','ext']
for(const [id,text] of [['c','创建时间'],['t','修改时间']]){
 const box=node('div',text,'datePair'),steps=node('div','','steps'),range=node('div','','row')
 steps.id=id+'Steps'
 for(const [v,name] of [['','不限'],['1','今天'],['2','近 2 天'],['7','近 7 天'],['30','近 30 天'],['90','近 90 天']]){
  const b=node('button',name);b.type='button';b.dataset.value=v
  b.onclick=()=>{
   const d=new Date();$(id+2).value=v?date(d):'';d.setDate(d.getDate()-Number(v)+1);$(id+1).value=v?date(d):''
   markDates(id)
  }
  steps.append(b)
 }
 for(let j of [1,2]){
  const a=node('input');a.type='date';a.id=id+j;title(a,text+(j===1?'起始日':'结束日（含）'));a.oninput=()=>markDates(id)
  if(j===2)range.append('至')
  range.append(a)
 }
 box.append(steps,range);$('dates').append(box)
}
function markDates(id){
 const from=val(id+1),to=val(id+2)
 for(const b of $(id+'Steps').children){
  const d=new Date(),v=b.dataset.value,today=date(d)
  d.setDate(d.getDate()-Number(v)+1)
  pressed(b,v?(from===date(d)&&to===today):!from&&!to)
 }
 $('dateError').textContent=''
}
function markSize(){for(const b of $('sizeSteps').children)pressed(b,b.dataset.size===val('size'))}
for(const b of $('sizeSteps').children)b.onclick=()=>{$('size').value=b.dataset.size;markSize()}
$('size').oninput=markSize
function fillForm(current){
 for(const id of ['size','c1','c2','t1','t2'])$(id).value=current[id]||''
 dates.forEach(markDates);markSize()
 const data=facets.get(k)
 for(const [id,txt,options] of [
  ['app','全部来源',data.apps.map(([a,s])=>[a,a+' · '+sz(s)])],
  ['area','全部位置',data.areas.map(a=>[a,a])],
  ['ext','全部格式',data.formats.map(([e,n])=>[e,e+' ('+n+')'])]
 ]){
  const box=$(id)
  const populate=()=>{
   box.onfocus=box.onpointerdown=null
   const f=document.createDocumentFragment();f.append(new Option(txt,''))
   for(const [v,t] of options)f.append(new Option(t,v))
   box.replaceChildren(f);box.value=current[id]||''
  }
  if(options.length<=120||current[id])populate()
  else{box.replaceChildren(new Option(txt,''));box.onfocus=box.onpointerdown=populate}
 }
}
function openFilters(){
 if(!ver||!facets.has(k))return
 fillForm(criteria);$('filters').showModal();$('filters').querySelector('.scrollBody').scrollTop=0
}
$('filterBtn').onclick=openFilters
$('reset').onclick=()=>fillForm({})
$('filterForm').onsubmit=e=>{
 e.preventDefault()
 for(const d of dates)if(val(d+1)&&val(d+2)&&val(d+1)>val(d+2)){
  $('dateError').textContent='起始日期晚于结束日期，请调整。';$(d+2).focus();return
 }
 criteria={}
 for(const id of [...facetsFields,'size','c1','c2','t1','t2'])if(val(id))criteria[id]=val(id)
 $('filters').close();find()
}
function clearAll(){
 criteria={};$('q').value='';find()
}
function chips(){
 const box=$('chips');box.replaceChildren()
 function chip(label,...ids){
  const b=node('button');b.append(node('span',label,'crop'),icon('x',13));title(b,'移除 '+label)
  b.onclick=()=>{for(const key of ids)delete criteria[key];find()};box.append(b)
 }
 for(const id of facetsFields)if(criteria[id])chip(criteria[id],id)
 if(criteria.size)chip('≥ '+criteria.size+' MiB','size')
 for(const id of dates){
  const a=criteria[id+1],b=criteria[id+2]
  if(a||b)chip((id==='c'?'创建 ':'修改 ')+(a===b?a:(a||'不限')+' 至 '+(b||'不限')),id+1,id+2)
 }
 const count=box.children.length
 $('filterCount').textContent=count;$('filterCount').hidden=box.hidden=!count
 if(count){const b=node('button','清空筛选');b.onclick=()=>{criteria={};find()};box.append(b)}
 reflectSource()
}
async function selectKind(first=null){
 const my=++oid;optsController?.abort();optsController=new AbortController()
 for(const b of all('#nav [data-k]')){
  b.classList.toggle('active',b.dataset.k===k)
  if(b.dataset.k===k)b.setAttribute('aria-current','page');else b.removeAttribute('aria-current')
 }
 $('heading').textContent=k;$('heading').title=k==='迁移暂存'?'由迁移程序暂存的资料，请先核对迁移状态。':''
 $('pills').replaceChildren();$('segments').replaceChildren();$('sourceScope').textContent=k
 $('showSources').disabled=$('filterBtn').disabled=true
 const data=facets.get(k)||call('options',{k},false,optsController.signal)
 const wait=facetsFields.some(key=>criteria[key])
 if(!wait)find(0,first)
 const o=await data;if(my!==oid)return
 facets.set(k,o);sourceOverview(o);$('filterBtn').disabled=false
 if(wait){
  for(const [id,ok] of [['app',o.apps.some(([x])=>x===criteria.app)],['area',o.areas.includes(criteria.area)],['ext',o.formats.some(([x])=>x===criteria.ext)]]){
   if(!ok)delete criteria[id]
  }
  reflectSource();await find()
 }
}
const orders={name:['reverse','name'],s:['s','small'],c:['c','born'],t:['t','old']}
function reflectSort(){
 for(const b of all('[data-sort]')){
  const list=orders[b.dataset.sort],i=list.indexOf(val('sort'))
  b.classList.toggle('sorted',i>=0);b.querySelector('svg')?.remove()
  if(i>=0)b.append(icon(i||list.length===1?'upArrow':'downArrow',14))
 }
}
for(const b of all('[data-sort]'))b.onclick=()=>{
 const options=orders[b.dataset.sort],index=options.indexOf(val('sort'))
 $('sort').value=index===-1&&b.dataset.sort==='name'?'name':options[(index+1)%options.length];find()
}
$('sort').onchange=()=>find()
async function find(page=0,first=null){
 if(!ver)return
 clearTimeout(timer);findController?.abort();hideMenu()
 const my=++seq
 findController=new AbortController()
 $('warn').textContent='';$('export').removeAttribute('href')
 const q={k,pg:Math.max(0,page),q:val('q'),sort:val('sort'),...criteria}
 chips();reflectSort()
 $('loading').textContent='正在检索…';$('grid').classList.add('changing');haltFrames()
 let r
 try{r=first||await call('find',{...q,client,seq:my},false,findController.signal)}
 catch(e){
  if(my!==seq||e.name==='AbortError')return
  $('grid').classList.remove('changing')
  if(e.message.includes('索引已更新')){await info(null,true);return}
  warn(e);return
 }
 if(my!==seq||r.cancelled)return
 $('loading').textContent='';lastQuery=q;rows=r.rows;pg=r.pg;matched=r.count
 $('count').textContent=r.count.toLocaleString()+' 项  ·  '+sz(r.weight);$('export').href=uri('export',q)
 $('pg').value=pg+1;$('pg').max=Math.max(1,Math.ceil(r.count/48));$('pages').textContent='/ '+Number($('pg').max).toLocaleString()
 $('prev').disabled=!pg;$('next').disabled=pg+1>=+$('pg').max
 render()
}
// Only visible tiles enter the decoding queue. Revoking old frames limits memory.
const frames=new Map(),visible=new Set()
let running=null,delay=0
function paint(box,f){let im=new Image();im.decoding='async';im.alt='预览';im.src=f.src;box.replaceChildren(im);if(f.label)box.append(node('span',f.label,'dur'));box.dataset.loaded='1'}
function remember(box,blob,label){
 let id=box.dataset.src,src=URL.createObjectURL(blob),f={src,label}
 frames.set(id,f)
 if(frames.size>140){let old=frames.keys().next().value;URL.revokeObjectURL(frames.get(old).src);frames.delete(old)}
 paint(box,f)
}
function haltFrames(){clearTimeout(delay);if(running)running.abort()}
function resetFrames(){observer.disconnect();visible.clear();haltFrames()}
const observer=new IntersectionObserver(events=>{
 for(let e of events){
  let b=e.target
  if(e.isIntersecting&&b.isConnected){
   let cached=frames.get(b.dataset.src)
   if(cached){frames.delete(b.dataset.src);frames.set(b.dataset.src,cached);paint(b,cached);observer.unobserve(b)}
   else visible.add(b)
  }else{visible.delete(b);if(running?.box===b)running.abort()}
 }
 pump()
},{root:$('results'),rootMargin:'8px'})
function pump(){
 clearTimeout(delay)
 if(running||document.hidden||$('view').open||$('grid').classList.contains('changing'))return
 const box=[...visible].find(b=>b.isConnected&&!b.dataset.loaded)
 if(!box)return
 delay=setTimeout(async()=>{
  if(!visible.has(box)||running||!box.isConnected)return
  const job=new AbortController();job.box=box;running=job
  let timeout=setTimeout(()=>job.abort('timeout'),10000)
  try{
   let src=box.dataset.src
   if(box.dataset.video=='1'){
    try{
     const [blob,label]=await capture(src+'&preview=1',job.signal)
     if(!job.signal.aborted)remember(box,blob,label)
    }catch(e){
     if(job.signal.aborted)throw e
     const reply=await fetch(src.replace('media?','poster?'),{signal:job.signal})
     if(!reply.ok)throw Error()
     const blob=await reply.blob()
     if(!job.signal.aborted)remember(box,blob,'▶ 系统封面')
    }
   }else{
    let r=await fetch(src+'&preview=1',{signal:job.signal})
    if(!r.ok)throw Error()
    const blob=await r.blob()
    if(!job.signal.aborted)remember(box,blob,'')
   }
  }catch(e){
   if(!job.signal.aborted||job.signal.reason=='timeout'){box.title='未能生成预览，点击查看详情';box.dataset.loaded='1'}
  }finally{
   if(box.dataset.loaded){visible.delete(box);observer.unobserve(box)}
   clearTimeout(timeout);running=null;pump()
  }
 },busy?135:28)
}
function capture(src,signal){
 return new Promise((resolve,reject)=>{
  let v=document.createElement('video'),ended=false,attempt=0
  v.muted=true;v.preload='metadata';v.playsInline=true
  const stop=()=>finish()
  function finish(result){
   if(ended)return
   ended=true;clearTimeout(timer);signal.removeEventListener('abort',stop)
   v.onseeked=v.onerror=v.onloadedmetadata=v.onloadeddata=null
   v.removeAttribute('src');v.load();result?resolve(result):reject(Error('无法抽帧'))
  }
  const timer=setTimeout(stop,4000);signal.addEventListener('abort',stop,{once:true})
  function frame(){
   if(ended||v.seeking||!v.videoWidth||v.readyState<2)return
   try{
    let c=node('canvas'),ratio=Math.min(1,540/Math.max(v.videoWidth,v.videoHeight))
    c.width=Math.max(1,Math.round(v.videoWidth*ratio));c.height=Math.max(1,Math.round(v.videoHeight*ratio))
    let ctx=c.getContext('2d');ctx.drawImage(v,0,0,c.width,c.height)
    if(!attempt++&&v.duration>1){
     let sample=node('canvas');sample.width=12;sample.height=8
     let ctx2=sample.getContext('2d');ctx2.drawImage(c,0,0,12,8)
     let data=ctx2.getImageData(0,0,12,8).data,total=0
     for(let i=0;i<data.length;i+=4)total+=data[i]+data[i+1]+data[i+2]
     if(total<2304){v.currentTime=v.duration*.55;return}
    }
    let secs=Number.isFinite(v.duration)?Math.floor(v.duration):0
    v.onseeked=v.onloadeddata=null
    c.toBlob(b=>finish(b?[b,'▶ '+Math.floor(secs/60)+':'+String(secs%60).padStart(2,'0')]:null),'image/jpeg',.84)
   }catch{finish()}
  }
  v.onloadedmetadata=()=>{if(v.duration>.15&&Number.isFinite(v.duration))v.currentTime=Math.min(3,v.duration*.18);else v.preload='auto'}
  v.onseeked=v.onloadeddata=frame;v.onerror=stop;v.src=src
 })
}
document.addEventListener('visibilitychange',()=>{if(document.hidden)haltFrames();else pump()})
const dialogBox=$('confirm'),execute=$('execute'),phrase=$('phrase'),cancelAction=$('cancelAction')
cancelAction.onclick=()=>dialogBox.close()
dialogBox.oncancel=e=>{if(cancelAction.disabled)e.preventDefault()}
function report(title,detail,errors=[]){
 dialogBox.classList.remove('critical')
 $('question').textContent=title
 $('summary').textContent=detail
 $('files').replaceChildren(...errors.map(([p,msg])=>node('div',p+'\n'+msg)))
 phrase.hidden=execute.hidden=true
 cancelAction.disabled=false;cancelAction.textContent='关闭'
 if(!dialogBox.open)dialogBox.showModal()
 cancelAction.focus()
}
async function manage(mode,list){
 const disk=activeDisk,version=ver,hard=mode==='permanent',show=mode==='show'
 if(!list.length)return
 if(!show&&busy)return report('正在扫描','请等待扫描结束，重新核对文件。')
 if(!show&&list.length>2000)return report('选择过多','每次最多处理 2000 个文件，请分批选择。')
 const title=show?'打开所在位置':hard?'永久删除':'移入回收站'
 const total=list.length+' 个文件，共 '+sz(list.reduce((s,r)=>s+r[3],0))
 const check=()=>{if(disk!==activeDisk||version!==ver)throw Error('索引已变化，请重新选择文件。')}
 async function locate(r){
  try{
   check()
   const result=await call('reveal',{id:r[0]},true)
   if(!result.visible)notify('未确认定位窗口已前置，请在任务栏查看资源管理器。')
  }
  catch(e){report('无法定位文件',e.message)}
 }
 if(show&&list.length===1)return locate(list[0])
 report(title,total+(show?'。点击对应的按钮逐个定位。':hard?'。无法从回收站恢复，请输入“删除”确认。':'。确认后可在 Windows 回收站中还原。'))
 for(const r of list){
  let line=node('div',path(r)+'  ·  '+sz(r[3]))
  if(show){let b=node('button','定位');b.onclick=()=>locate(r);line.prepend(b)}
  $('files').append(line)
 }
 $('files').scrollTop=0
 if(show)return
 cancelAction.textContent='取消'
 phrase.hidden=!hard;phrase.value=''
 execute.hidden=false;execute.disabled=hard;dialogBox.classList.toggle('critical',hard);execute.className=hard?'danger':'primary'
 execute.textContent='确认'+title
 phrase.oninput=()=>execute.disabled=phrase.value!=='删除'
 execute.onclick=async()=>{
  if(execute.disabled||hard&&phrase.value!=='删除')return
  cancelAction.disabled=execute.disabled=true
  execute.textContent='处理中…'
  try{
   check()
   if($('view').open){stop();$('view').close()}
   const data=JSON.stringify({mode,confirm:hard?phrase.value:'recycle',items:list.map(r=>[r[0],path(r)])})
   let result=await call('remove',{},true,undefined,data)
   let message='成功 '+result.done+' 个，失败 '+result.failed.length+' 个。'+result.warning
   if(result.done)try{await info(null,true)}catch{message+='刷新失败，请重新扫描。'}
   report(title+'结果',message,result.failed)
  }catch(e){report('请核对文件状态',e.message)}
 }
}
$('showPicked').onclick=()=>manage('show',[...picks.values()])
$('recycle').onclick=()=>manage('recycle',[...picks.values()])
$('permanent').onclick=()=>manage('permanent',[...picks.values()])
$('oneRecycle').onclick=()=>manage('recycle',[rows[idx]])
$('onePermanent').onclick=()=>manage('permanent',[rows[idx]])

const picks=new Map()
function syncPicks(){
 $('picked').replaceChildren(picks.size?'已选 '+picks.size+' 项 · '+sz([...picks.values()].reduce((s,r)=>s+r[3],0)):'',icon('right',14))
 $('actions').hidden=!picks.size
 const n=rows.filter(r=>picks.has(r[0])).length
 $('all').disabled=$('pickPage').disabled=!rows.length
 $('all').checked=!!n&&n===rows.length
 $('all').indeterminate=!!n&&n<rows.length
 $('pickPage').textContent=$('all').checked?'取消本页':'选择本页'
 for(const c of all('.pick'))c.checked=picks.has(+c.value)
 if(rows[idx])pressed($('addPick'),picks.has(rows[idx][0]))
}
function pick(i,yes,range=false){
 const start=range&&anchor>=0?anchor:i
 for(let j=Math.min(start,i);j<=Math.max(start,i);j++){
  const r=rows[j]
  if(yes)picks.set(r[0],r);else picks.delete(r[0])
 }
 anchor=i;syncPicks()
}
function entirePage(on){
 for(const r of rows)if(on)picks.set(r[0],r);else picks.delete(r[0])
 anchor=-1;syncPicks()
}
$('pickPage').onclick=()=>entirePage(!$('all').checked)
$('all').onchange=()=>entirePage($('all').checked)
$('deselect').onclick=()=>{picks.clear();anchor=-1;syncPicks()}
$('addPick').onclick=()=>pick(idx,!picks.has(rows[idx][0]))
async function copyPaths(files){
 try{
  await navigator.clipboard.writeText(files.map(path).join('\r\n'))
  notify(files.length>1?'已复制 '+files.length+' 个路径':'已复制文件路径')
 }catch{notify('复制失败，请检查浏览器的剪贴板权限')}
}
$('copyAll').onclick=()=>copyPaths([...picks.values()])
// Review a cross-page selection without disturbing the current search or page.
let basketLimit=80
function review(){
 const list=$('basketList'),query=val('basketQuery').trim().toLowerCase()
 const files=[...picks.values()].filter(r=>!query||path(r).toLowerCase().includes(query))
 $('basketCount').textContent=$('picked').textContent+(query?'，匹配 '+files.length+' 项':'')
 const fragment=document.createDocumentFragment()
 if(!files.length)fragment.append(node('p',picks.size?'没有匹配的已选文件':'已取消全部选择'))
 for(const r of files.slice(0,basketLimit)){
  const row=node('div','','basketRow'),detail=node('div'),remove=node('button','','icon')
  detail.append(node('b',r[1]),node('small',r[2]),node('small',sz(r[3])))
  remove.append(icon('x',16));title(remove,'取消选择 '+r[1])
  remove.onclick=()=>{
   const pos=all('button',list).indexOf(remove)
   picks.delete(r[0]);anchor=-1;syncPicks();review()
   const remaining=all('button',list)
   ;(remaining[pos]||remaining.at(-1)||$('basketQuery')).focus({preventScroll:true})
  }
  row.append(fileIcon(r),detail,remove);fragment.append(row)
 }
 list.replaceChildren(fragment);$('basketMore').hidden=basketLimit>=files.length
}
$('basketQuery').oninput=()=>{basketLimit=80;review();$('basketList').scrollTop=0}
$('basketMore').onclick=()=>{basketLimit+=80;review()}
$('picked').onclick=()=>{
 $('basketQuery').value='';$('basket').showModal();$('basketQuery').oninput()
}
const types=[
 ['照片及图片','image','#18ad99'],['视频','video','#9961e8'],['音频','audio','#e768a1'],
 ['压缩包','zip','#ec9923'],['PDF','PDF','#eb5159'],['PPT','P','#ed6e39'],['Word','W','#4285ee'],
 ['表格与数据','table','#13ac76'],['代码与项目','code','#4383db'],['虚拟磁盘与镜像','drive','#5076e7'],
 ['模型与权重','model','#7364e9'],['数据库','db','#36a7cd'],['图纸与三维模型','large','#4ba8cf'],
 ['设计与字体','design','#e76d94'],['安装与更新包','install','#5593ef'],['Markdown','MD','#3b879d'],
 ['TXT','text','#5c9cea'],['电子书与笔记','book','#db854a'],['备份与恢复','reset','#328f90'],
 ['软件及其数据','apps','#6274c0'],['缓存','cache','#9a87c6'],['临时文件','clock','#7f8da5']
]
function fileIcon(r){
 const [,key,color]=types.find(([t])=>has(r,t))||['','text','#8f9eb9']
 const f=node('span','','sheetIcon')
 f.style.setProperty('--tone',color);f.setAttribute('aria-hidden','true')
 f.append(symbols[key]?icon(key):node('b',key))
 return f
}
function highlighted(tag,text,pattern){
 const el=node(tag)
 if(!pattern)el.textContent=text
 else text.split(pattern).forEach((part,i)=>el.append(i%2?node('mark',part):part))
 return el
}
function setMode(on){
 if(!ver||grid===on||$('grid').classList.contains('changing'))return
 grid=on;render()
}
function render(){
 const g=$('grid');g.classList.remove('changing');resetFrames();g.replaceChildren();g.classList.toggle('list',!grid)
 $('zoom').hidden=!grid;$('columns').hidden=grid
 pressed($('listMode'),!grid);pressed($('gridMode'),grid)
 $('results').scrollTop=0;anchor=-1
 if(!rows.length){
  const empty=node('div');empty.id='empty';empty.append(icon('search',36),node('h2','没有匹配的文件'))
  if(Object.keys(criteria).length||val('q')){
   const reset=node('button','清空搜索与筛选');reset.onclick=clearAll;empty.append(reset)
  }else empty.append('请切换分类或重新扫描磁盘。')
  g.append(empty)
 }
 const terms=(lastQuery?.q||'').trim().split(/\s+/).filter(Boolean).slice(0,12)
 const pattern=terms.length?new RegExp('('+terms.map(s=>s.replace(/[.*+?^$(){}|[\]\\]/g,'\\$&')).join('|')+')','gi'):null
 const nodes=document.createDocumentFragment()
 rows.forEach((r,i)=>{
  const wrap=node('div','','wrap'),card=node('button','','card'),box=node('span','','frame'),name=node('span','','filename')
  const check=node('input','','pick'),more=node('button','','more icon')
  check.type='checkbox';check.value=r[0];title(check,'选择 '+r[1]);check.onclick=e=>pick(i,check.checked,e.shiftKey)
  more.append(icon('more'));title(more,'更多操作 · '+r[1]);more.setAttribute('aria-haspopup','true')
  more.onclick=()=>{const b=more.getBoundingClientRect();openMenu(i,b.right-188,b.bottom+3,more)}
  wrap.oncontextmenu=e=>{e.preventDefault();openMenu(i,e.clientX,e.clientY,more)}
  box.append(fileIcon(r))
  const video=has(r,'视频')
  if(!has(r,'云端占位')&&(grid||['视频','照片及图片','屏幕截图'].includes(k))&&(video||has(r,'照片及图片'))){
   if(video)box.classList.add('film')
   box.dataset.src=uri('media',{id:r[0]});box.dataset.video=video?'1':'0';observer.observe(box)
  }
  const [num,unit]=sz(r[3]).split(' ')
  name.append(highlighted('b',r[1],pattern))
  if(grid){
   name.append(node('small',sz(r[3])+'　·　'+stamp(r[4]).slice(0,10)+'　·　'+r[8]))
   card.append(box,name)
  }else{
   const layout=node('span','','layout'),file=node('span','','file'),size=node('span',num,'size'),source=node('span',r[8],'sourceColumn')
   source.title=r[8];size.append(node('small',unit));name.append(highlighted('small',r[2],pattern));file.append(box,name)
   layout.append(file,size,source)
   for(const [j,cls] of [[5,'created'],[4,'modified']]){
    const time=node('time',stamp(r[j]).slice(0,10),cls)
    time.title=stamp(r[j]);layout.append(time)
   }
   card.append(layout)
  }
  card.title=path(r);card.onclick=e=>{
   if(e.ctrlKey||e.shiftKey)pick(i,!picks.has(r[0]),e.shiftKey)
   else openItem(i)
  }
  wrap.append(check,card,more);nodes.append(wrap)
 })
 g.append(nodes);syncPicks()
 if(!reduce.matches)g.animate([{opacity:.6,transform:'translateY(4px)'},{opacity:1,transform:'none'}],{duration:160,easing:'ease-out'})
}
let menuIndex=-1,menuOrigin
function hideMenu(focus=false){
 if(focus&&menuOrigin?.isConnected)menuOrigin.focus({preventScroll:true})
 $('menu').hidden=true;menuIndex=-1;menuOrigin=null
}
function openMenu(i,x,y,origin){
 const menu=$('menu')
 if(i===menuIndex)return hideMenu()
 menuIndex=i;menuOrigin=origin;menu.hidden=false
 menu.style.left=Math.max(6,Math.min(innerWidth-menu.offsetWidth-8,x))+'px'
 menu.style.top=Math.max(6,Math.min(innerHeight-menu.offsetHeight-8,y))+'px'
 menu.firstElementChild.focus({preventScroll:true})
}
for(const el of all('#menu button'))el.onclick=()=>{
 const i=menuIndex,r=rows[i],key=el.dataset.action;hideMenu(true)
 if(!r)return
 if(key==='view')openItem(i)
 else if(key==='copy')copyPaths([r])
 else manage(key,[r])
}
document.addEventListener('pointerdown',e=>{if(!e.target.closest('#menu,.more'))hideMenu()})
document.addEventListener('focusin',e=>{if(!e.target.closest('#menu,.more'))hideMenu()})
$('results').onscroll=()=>hideMenu()
window.addEventListener('resize',()=>{hideTip();hideMenu()})
function stop(){
 const v=$('stage').querySelector('audio,video')
 if(v){v.pause();v.removeAttribute('src');v.load()}
 $('stage').replaceChildren()
}
function openItem(i){
 if(!rows[i]||$('grid').classList.contains('changing'))return
 clearTimeout(timer);haltFrames();idx=i;stop()
 const r=rows[i],stage=$('stage')
 $('title').textContent=r[1];$('fileMark').replaceChildren(fileIcon(r));$('path').textContent=path(r)
 $('meta').replaceChildren()
 const categories=stats.slice(1).filter(a=>has(r,a[0])).map(a=>a[0]).join(' / ')
 for(const [key,value] of [['大小',sz(r[3])],['来源',r[8]],['创建时间',stamp(r[5])],['修改时间',stamp(r[4])],['分类',categories]]){
  const pair=node('div');pair.append(node('small',key),value);$('meta').append(pair)
 }
 const tag=has(r,'视频')?'video':has(r,'音频')?'audio':has(r,'照片及图片')?'img':''
 stage.hidden=!tag;$('view').classList.toggle('media',!!tag)
 if(tag&&!has(r,'云端占位')){
  const v=node(tag)
  if(tag==='img'){v.alt=r[1];v.onclick=()=>v.classList.toggle('full')}
  else{v.controls=true;v.preload='metadata'}
  v.onerror=()=>{if(v.parentNode===stage)stage.textContent='无法预览，请检查路径或使用本地播放器。'}
  stage.append(v);v.src=uri('media',{id:r[0]})
 }else if(tag)stage.textContent='云端文件未自动加载'
 $('back').disabled=!idx&&pg===0;$('forward').disabled=idx===rows.length-1&&$('next').disabled
 $('position').textContent=(pg*48+i+1).toLocaleString()+' / '+matched.toLocaleString()
 pressed($('addPick'),picks.has(r[0]))
 if(!$('view').open)$('view').showModal()
}
async function step(n){
 if(rows[idx+n])openItem(idx+n)
 else if(!$(n>0?'next':'prev').disabled){
  await find(pg+n)
  if($('view').open)openItem(n>0?0:rows.length-1)
 }
}
$('back').onclick=()=>step(-1);$('forward').onclick=()=>step(1)
$('view').onkeydown=e=>{
 if(!e.target.matches('audio,video')&&['ArrowLeft','ArrowRight'].includes(e.key)){
  e.preventDefault();step(e.key==='ArrowLeft'?-1:1)
 }
}
$('close').onclick=()=>$('view').close()
$('view').onclose=()=>{
 stop();pump()
 if(ver&&lastQuery&&lastQuery.q!==val('q'))find()
}
$('copy').onclick=()=>copyPaths([rows[idx]])
$('locate').onclick=()=>manage('show',[rows[idx]])
$('listMode').onclick=()=>setMode(false);$('gridMode').onclick=()=>setMode(true)
$('zoom').oninput=()=>$('grid').style.setProperty('--w',val('zoom')+'px')
$('prev').onclick=()=>find(pg-1);$('next').onclick=()=>find(pg+1)
$('pg').onchange=()=>find(Math.floor(+val('pg'))-1)
$('pg').onkeydown=e=>{if(e.key==='Enter')$('pg').blur()}
$('q').oninput=()=>{clearTimeout(timer);timer=setTimeout(()=>find(),230)}
$('q').onkeydown=e=>{if(e.key==='Enter'&&!e.isComposing)find()}
document.addEventListener('keydown',e=>{
 if(e.isComposing||document.querySelector('dialog[open]'))return
 if(!$('menu').hidden){
  if(e.key==='Escape'){hideMenu(true);return}
  if(['ArrowDown','ArrowUp'].includes(e.key)){
   e.preventDefault()
   const options=all('#menu button'),i=options.indexOf(document.activeElement)
   options[(i+(e.key==='ArrowDown'?1:-1)+options.length)%options.length].focus();return
  }
 }
 if(!ver)return
 const edit=e.target.matches('input:not([type=checkbox]),select')
 if((e.ctrlKey&&e.code==='KeyK')||(!edit&&e.key==='/')){
  e.preventDefault();$('q').focus();$('q').select()
 }else if(e.ctrlKey&&e.shiftKey&&e.code==='KeyF'){e.preventDefault();openFilters()}
 else if(e.key==='Escape'&&document.body.classList.contains('drawerOpen'))drawer(false)
 else if(e.ctrlKey&&e.code==='KeyA'&&!edit){e.preventDefault();entirePage(true)}
 else if(e.key==='Escape'&&!edit&&picks.size)$('deselect').click()
})
async function disks(){
 const a=await call('drives')
 if(!a.includes(activeDisk))a.unshift(activeDisk)
 $('disk').replaceChildren(...a.map(x=>new Option('本地磁盘 ('+x+')',x)));$('disk').value=activeDisk
}
$('disk').onchange=async()=>{
 infoId++;abortUI();ver='';activeDisk=val('disk');k='全部文件';grid=false;criteria={}
 $('q').value='';$('sort').value='s'
 $('scan').disabled=true;$('nav').replaceChildren();$('info').textContent='';$('showSources').disabled=$('filterBtn').disabled=true
 $('startCapacity').querySelector('small').textContent='正在读取磁盘…'
 $('startCapacity').querySelector('i').style.width='0'
 $('free').textContent='…';$('volumeName').textContent=activeDisk[0]+' 盘';$('usage').textContent=''
 $('bar').style.width='0'
 try{await info()}catch(e){landing(true);$('startCapacity').querySelector('small').textContent='无法读取磁盘，请切换盘符。';warn(e)}
}
let completed=0,pollTimer=0,pollId=0,latest
function drawStatus(s){
 busy=s.busy;latest=s
 $('scanText').textContent=busy?(s.paused?'已暂停':'扫描中'):(ver?'重新扫描':'开始扫描')
 $('scan').disabled=busy;$('scanMode').disabled=busy
 $('scanpanel').hidden=false
 $('pause').hidden=$('cancel').hidden=!busy;$('dismiss').hidden=busy
 $('scanpanel').classList.toggle('paused',!!s.paused);$('scanpanel').classList.toggle('error',s.result=='error')
 $('light').classList.toggle('sweep',busy&&!s.paused)
 const duration=Math.floor(s.elapsed||0)
 let detail=(s.count||0).toLocaleString()+' 个文件 · '+(s.folders||0).toLocaleString()+' 个目录 · '+duration+' 秒'
 if(busy){
  let action=({stop:'正在取消',pause:'正在暂停',resume:'正在继续'})[s.request]
  $('activity').textContent=s.disk+' '+(action||(s.paused?'已暂停':s.stage))+'　'+detail
  $('where').textContent=(s.quiet?'低占用':'均衡')+' · '+(s.disk==activeDisk&&ver?'仍可检索上次结果 · ':'')+(s.path||'准备中')
  $('where').title=s.path
  $('pause').textContent=s.paused?'继续':'暂停';$('pause').disabled=!!s.request;$('cancel').disabled=s.request=='stop'
 }else{
  $('activity').textContent=s.msg;$('where').title='';$('where').textContent=detail+' · 跳过 '+(s.skipped||0).toLocaleString()+' 处'
 }
}
function schedule(){clearTimeout(pollTimer);pollTimer=setTimeout(()=>poll(),busy?(document.hidden?2500:550):12000)}
async function poll(cmd='status'){
 let ticket=++pollId
 clearTimeout(pollTimer)
 try{
  let s=await call(cmd,{mode:val('scanMode')},cmd!=='status')
  if(ticket!=pollId)return
  if(s.busy||s.serial>completed){
   drawStatus(s)
   if(!s.busy){
    completed=s.serial
    if(s.disk===activeDisk&&s.result=='ok')await info(null,true)
   }
  }
 }catch(e){
  if(ticket==pollId){warn(e);$('scan').disabled=busy;if(!busy)$('scanText').textContent=ver?'重新扫描':'开始扫描'}
 }finally{if(ticket==pollId)schedule()}
}
$('dismiss').onclick=()=>$('scanpanel').hidden=true
$('scan').onclick=async()=>{
 if(busy)return
 $('scan').disabled=true;$('warn').textContent='';$('scanText').textContent='启动中…'
 await poll('scan')
}
$('pause').onclick=()=>poll(latest.paused?'resume':'pause')
$('cancel').onclick=()=>poll('stop')
async function launch(){
 landing(!boot.initial?.version)
 await info(boot.initial)
 if(boot.initial?.status?.busy)drawStatus(boot.initial.status)
 else completed=boot.initial?.status?.serial||0
 schedule();setTimeout(disks,100)
}
launch()
}
