(()=>{
 const svg=el('skySvg'),program=el('skyPid'),step=el('skyStep'),tip=el('skyTip'),list=el('skyList');
 const qty=(n,word)=>n.toLocaleString('en-US')+' '+word+(n===1?'':'s');
 const fields=[];
 for(const p of catalog){
   const valid=p.at(-1).filter(f=>f[1].includes('°'));
   if(valid.length)program.add(new Option(p[0],p[0]));
   for(const f of valid){
     const [ra,dec]=f[1].replaceAll('°','').split(',').map(Number);
     if(Number.isFinite(ra)&&Math.abs(dec)<=90)fields.push({pid:p[0],name:p[1],f,ra:ra>=0&&ra<360?ra:(ra+360)%360,dec});
   }
 }
 function shape(tag,attrs,label){
   const n=document.createElementNS('http://www.w3.org/2000/svg',tag);
   for(const [k,v] of Object.entries(attrs))n.setAttribute(k,v);
   if(label!==undefined)n.textContent=label;
   svg.append(n);return n;
 }
 const total=items=>items.reduce((sum,x)=>sum+x.f[3],0);
 const stops=[[72,127,219],[25,184,213],[75,222,160],[205,231,92],[255,227,75]];
 // A common scale across both grid sizes and all PID selections.
 const coarse=new Map();
 for(const item of fields){
   const id=Math.floor(item.ra/10)+','+Math.min(8,Math.floor(item.dec/10));
   coarse.set(id,(coarse.get(id)||0)+item.f[3]);
 }
 const decades=Math.max(1,Math.ceil(Math.log10(Math.max(1,...coarse.values()))));
 function color(n){
   const t=4*Math.log10(Math.max(1,n))/decades,i=Math.min(3,Math.floor(t));
   return 'rgb('+stops[i].map((v,j)=>Math.round(v+(stops[i+1][j]-v)*(t-i))).join(',')+')';
 }
 for(let i=0;i<=decades;i++){
   const tick=document.createElement('span');
   tick.style.cssText='position:absolute;top:12px;transform:translateX(-50%);left:'+100*i/decades+'%';
   tick.textContent=i>=3?10**(i-3)+'k':10**i;el('skyScale').append(tick);
 }
 function project(ra,dec){return [49+(360-ra)*2.5,31+(90-dec)*2.5]}
 function grid(){
   shape('rect',{x:49,y:31,width:900,height:450,fill:'#102842'});
   for(let a=0;a<=360;a+=30){
     const x=project(a,0)[0];
     shape('line',{x1:x,x2:x,y1:31,y2:481,stroke:a%180?'#34516c':'#7792a9'});
     shape('text',{x,y:504,'text-anchor':'middle'},a+'°');
   }
   for(let d=-90;d<=90;d+=30){
     const y=project(0,d)[1];
     shape('line',{x1:49,x2:949,y1:y,y2:y,stroke:d%90?'#34516c':'#7792a9'});
     shape('text',{x:44,y:y+5,'text-anchor':'end'},(d>0?'+':'')+d+'°');
   }
   shape('text',{x:49,y:21},'Dec');
   shape('text',{x:500,y:528,'text-anchor':'middle'},'← Right ascension');
 }
 // Rotate J2000 ecliptic vectors around the vernal equinox, splitting at the RA seam.
 function eclipticGrid(){
   const rad=Math.PI/180,eps=23.4392911*rad;
   function xy(l,b){
     const x=Math.cos(l*rad)*Math.cos(b*rad),y=Math.sin(l*rad)*Math.cos(b*rad),z=Math.sin(b*rad);
     const ra=(Math.atan2(y*Math.cos(eps)-z*Math.sin(eps),x)/rad+360)%360;
     return project(ra,Math.asin(y*Math.sin(eps)+z*Math.cos(eps))/rad);
   }
   const ink='#ff91d9',style={'pointer-events':'none',class:'latitude'};
   function curve(points,alpha,width){
     let d='',last;
     for(const [x,y] of points){
       d+=(last===undefined||Math.abs(x-last)>450?'M':'L')+x.toFixed(2)+' '+y.toFixed(2);
       last=x;
     }
     shape('path',{...style,d,fill:'none',stroke:ink,opacity:alpha,'stroke-width':width,'stroke-dasharray':'6 5'});
   }
   function label(l,b,text,dy){
     const [x,y]=xy(l,b);
     shape('text',{...style,x:x+6,y:y+dy,style:'fill:'+ink+';font:bold 14px system-ui;paint-order:stroke;stroke:#081a2e;stroke-width:3px'},text);
   }
   for(let b=-60;b<=60;b+=30){
     curve(Array.from({length:1441},(_,i)=>xy(i/4,b)),b?.74:1,b?1.3:2.2);
     label(180,b,'β '+(b>0?'+':'')+b+'°',-5);
   }
 }
 function poles(){
   const ink='#ff91d9',style={'pointer-events':'none',class:'latitude'};
   for(const b of [90,-90]){
     const [cx,cy]=project(b>0?270:90,Math.sign(b)*(90-23.4392911));
     const x=cx-21,y=cy+(b>0?-25:24);
     shape('line',{...style,x1:cx,y1:cy,x2:x,y2:y,stroke:ink,'stroke-width':1.3});
     shape('circle',{...style,cx,cy,r:4,stroke:ink,fill:'#081a2e','stroke-width':2});
     shape('text',{...style,x:x-4,y:y+4,'text-anchor':'end',style:'fill:'+ink+';font:bold 14px system-ui;paint-order:stroke;stroke:#081a2e;stroke-width:3px'},b>0?'NEP +90°':'SEP −90°');
   }
 }
 let chosen;
 function inspect(items,title,summary){
   el('skyTitle').textContent=title;el('skyStats').textContent=summary;
   list.replaceChildren();
   for(const {pid,name,f} of items){
     const div=document.createElement('div');div.className='entry';
     action(div,'PID '+pid,()=>pick(pid));
     action(div,f[0],()=>pick(pid,f[0]));
     div.append(document.createElement('br'),name,document.createElement('br'),f[1],document.createElement('br'),qty(f[2],'visit')+' · '+qty(f[3],'exposure'),document.createElement('br'),f[6]);
     list.append(div);
   }
   list.scrollTop=0;
 }
 function renderMap(){
   svg.replaceChildren();tip.hidden=true;chosen=null;grid();el('skyBack').hidden=true;eclipticGrid();toggleLatitude();
   const size=parseInt(step.value,10),bins=new Map();
   const visible=fields.filter(x=>!program.value||x.pid===Number(program.value));
   for(const item of visible){
     const a=Math.floor(item.ra/size)*size,d=Math.min(90-size,Math.floor(item.dec/size)*size);
     const id=a+','+d;
     if(!bins.has(id))bins.set(id,{a,d,items:[]});
     bins.get(id).items.push(item);
   }
   const count=new Set(visible.map(x=>x.pid)).size;
   inspect(program.value?visible:[],program.value?'PID '+program.value:'Field explorer',
     qty(count,'PID')+' · '+qty(visible.length,'field')+' · '+qty(bins.size,'cell')+' · '+qty(total(visible),'exposure'));
   if(!program.value){
     list.append('Select a cell or choose a program. Use the PID and field buttons to open matching exposures.');
     const heading=document.createElement('h4');heading.textContent='Most exposures by cell';heading.style.margin='14px 0 6px';list.append(heading);
     const top=[...bins.values()].sort((x,y)=>total(y.items)-total(x.items));
     for(const bin of top.slice(0,4)){
       const div=document.createElement('div');div.className='entry';
       div.classList.add('hot');
       action(div,'RA '+bin.a+'–'+(bin.a+size)+'° · Dec '+bin.d+' to '+(bin.d+size)+'°',()=>bin.select());
       const count=document.createElement('strong');count.textContent=total(bin.items).toLocaleString('en-US');div.append(count);list.append(div);
     }
   }
   for(const bin of bins.values()){
     const {a,d,items}=bin,b=a+size,e=d+size;
     const ids=[...new Set(items.map(x=>x.pid))];
     const range='RA '+a+'–'+b+'° · Dec '+d+' to '+e+'°';
     const label=qty(total(items),'exposure')+' · PID '+ids.join(', ')+'\n'+range;
     const [x,y]=project(b,e);
     const node=shape('rect',{x,y,width:size*2.5,height:size*2.5,fill:color(total(items)),class:'tile',role:'button',tabindex:0,'aria-label':label});
     function show(){
       const breakdown=ids.map(id=>[id,total(items.filter(x=>x.pid===id))]).sort((a,b)=>b[1]-a[1]);
       tip.textContent=ids.length===1?label+'\n'+items[0].name:
         range+'\n'+qty(total(items),'exposure')+' · '+qty(ids.length,'PID')+'\n'+
         breakdown.slice(0,8).map(([id,n])=>'PID '+id+' · '+n.toLocaleString('en-US')).join('\n')+
         (ids.length>8?'\nClick for all programs':'');
       tip.hidden=false;
       const box=node.getBoundingClientRect(),frame=svg.parentElement.getBoundingClientRect();
       tip.style.left=Math.max(4,Math.min(box.right-frame.left+7,frame.width-tip.offsetWidth-5))+'px';
       tip.style.top=Math.max(4,box.top-frame.top-tip.offsetHeight-6)+'px';
     }
     node.onmouseenter=node.onfocus=show;
     node.onmouseleave=node.onblur=()=>tip.hidden=true;
     bin.select=node.onclick=()=>{
       chosen?.classList.remove('chosen');chosen=node;node.classList.add('chosen');tip.hidden=true;
       el('skyBack').hidden=false;
       inspect([...items].sort((a,b)=>b.f[3]-a.f[3]),range,qty(ids.length,'PID')+' · '+qty(items.length,'field')+' · '+qty(total(items),'exposure'));
     };
     node.onkeydown=ev=>{if(['Enter',' '].includes(ev.key)){ev.preventDefault();bin.select()}};
   }
   poles();
 }
 function toggleLatitude(){
   const hide=!el('ecliptic').checked;
   svg.classList.toggle('no-lat',hide);
   el('skyLatKey').hidden=hide;
 }
 el('skyBack').onclick=renderMap;
 el('ecliptic').onchange=toggleLatitude;
 program.onchange=step.onchange=renderMap;
 el('skyReset').onclick=()=>{program.value='';step.selectedIndex=0;el('ecliptic').checked=true;renderMap()};
 renderMap();
})();
