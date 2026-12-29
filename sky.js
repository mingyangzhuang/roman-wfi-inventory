(()=>{
 const svg=el('skySvg'),program=el('skyPid'),step=el('skyStep'),tip=el('skyTip'),list=el('skyList');
 const qty=(n,word)=>n+' '+word+(n===1?'':'s');
 const fields=[];
 for(const p of catalog){
   const valid=p.at(-1).filter(f=>f[1].includes('°'));
   if(valid.length)program.add(new Option(p[0],p[0]));
   for(const f of valid){
     const [ra,dec]=f[1].replaceAll('°','').split(',').map(Number);
     if(Number.isFinite(ra)&&Math.abs(dec)<=90)fields.push({pid:p[0],name:p[1],f,ra:(ra+360)%360,dec});
   }
 }
 function shape(tag,attrs,label){
   const n=document.createElementNS('http://www.w3.org/2000/svg',tag);
   for(const [k,v] of Object.entries(attrs))n.setAttribute(k,v);
   if(label!==undefined)n.textContent=label;
   svg.append(n);return n;
 }
 function project(ra,dec){
   const target=Math.PI*Math.sin(dec*Math.PI/180);
   let lo=-Math.PI/2,hi=Math.PI/2;
   for(let i=0;i<28;i++){
     const t=(lo+hi)/2;
     if(2*t+Math.sin(2*t)<target)lo=t;else hi=t;
   }
   const t=(lo+hi)/2;
   return [500+451*(180-ra)/180*Math.cos(t),258-225.5*Math.sin(t)];
 }
 function line(a,b,c,d){
   const n=Math.ceil(Math.max(Math.abs(d-b),Math.abs(c-a))/1);
   return Array.from({length:n+1},(_,i)=>project(a+(c-a)*i/n,b+(d-b)*i/n).map(x=>x.toFixed(2)).join(',')).join(' ');
 }
 function grid(){
   shape('ellipse',{cx:500,cy:258,rx:451,ry:225.5,fill:'#102842',stroke:'#7190a9'});
   for(let a=30;a<360;a+=30){
     shape('polyline',{points:line(a,-90,a,90),fill:'none',stroke:a===180?'#6888a3':'#31506b'});
     shape('text',{x:project(a,0)[0],y:507,'text-anchor':'middle'},a+'°');
   }
   for(let d=-60;d<=60;d+=30){
     const [x,y]=project(360,d);
     shape('line',{x1:x,x2:1000-x,y1:y,y2:y,stroke:d?'#31506b':'#7896b3'});
     shape('text',{x:x-6,y:y+5,'text-anchor':'end'},(d>0?'+':'')+d+'°');
   }
   shape('text',{x:500,y:23,'text-anchor':'middle'},'Dec +90°');
   shape('text',{x:500,y:528,'text-anchor':'middle'},'← Right ascension');
   shape('text',{x:951,y:507,'text-anchor':'middle'},'0°');
   shape('text',{x:49,y:507,'text-anchor':'middle'},'360°');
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
   svg.replaceChildren();tip.hidden=true;chosen=null;grid();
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
     qty(count,'PID')+' · '+qty(visible.length,'field')+' · '+qty(bins.size,'cell'));
   if(!program.value){
     list.append('Select a cell or choose a program. Use the PID and field buttons to open matching exposures.');
     const top=[...bins.values()].sort((x,y)=>new Set(y.items.map(i=>i.pid)).size-new Set(x.items.map(i=>i.pid)).size||y.items.length-x.items.length);
     for(const bin of top.slice(0,4)){
       const div=document.createElement('div');div.className='entry';
       action(div,'RA '+bin.a+'° · Dec '+bin.d+'°',()=>bin.select());
       div.append(new Set(bin.items.map(x=>x.pid)).size+' PIDs');list.append(div);
     }
   }
   for(const bin of bins.values()){
     const {a,d,items}=bin,b=a+size,e=d+size;
     const ids=[...new Set(items.map(x=>x.pid))];
     const range='RA '+a+'–'+b+'° · Dec '+d+' to '+e+'°';
     const label='PID '+ids.join(', ')+'\n'+range;
     const node=shape('polygon',{points:[line(a,d,b,d),line(b,d,b,e),line(b,e,a,e),line(a,e,a,d)].join(' '),
       fill:ids.length>1?'#ffc361':'#54dfd4',class:'tile',role:'button',tabindex:0,'aria-label':label});
     function show(){
       tip.textContent=label+(ids.length===1?'\n'+items[0].name:'');tip.hidden=false;
       const box=node.getBoundingClientRect(),frame=svg.parentElement.getBoundingClientRect();
       tip.style.left=Math.max(4,Math.min(box.right-frame.left+7,frame.width-tip.offsetWidth-5))+'px';
       tip.style.top=Math.max(4,box.top-frame.top-tip.offsetHeight-6)+'px';
     }
     node.onmouseenter=node.onfocus=show;
     node.onmouseleave=node.onblur=()=>tip.hidden=true;
     bin.select=node.onclick=()=>{
       chosen?.classList.remove('chosen');chosen=node;node.classList.add('chosen');tip.hidden=true;
       inspect(items,range,qty(ids.length,'PID')+' · '+qty(items.length,'field'));
     };
     node.onkeydown=ev=>{if(['Enter',' '].includes(ev.key)){ev.preventDefault();bin.select()}};
   }
 }
 program.onchange=step.onchange=renderMap;
 el('skyReset').onclick=()=>{program.value='';step.selectedIndex=1;renderMap()};
 renderMap();
})();
