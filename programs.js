const catalog=JSON.parse(el('catalog').textContent);
let group=null;
const cell=(tr,value)=>{const td=tr.insertCell();td.textContent=value;return td};
let skyMatch=null;
function pick(k,id=null,match=null,description=''){
  skyMatch=match;
  el('event').value='';el('latest').checked=false;
  pid=k;group=id;el('order').value=id?'obs':'time';el('q').value='';el('category').value='';el('guide').value='';
  el('selection').textContent=id?(id.includes('-F')?'Field ':'Group ')+id:k?'PID '+k:'All programs';
  if(match)el('selection').textContent+=' · '+description;
  page=0;draw();el('selection').scrollIntoView({block:'center'});
}
function action(td,title,onClick){
 const b=document.createElement('button');b.type='button';b.textContent=title;b.onclick=onClick;td.append(b);return b;
}
el('clear').onclick=()=>pick(null);
for(const [k,name,pos,category,visits,exposures,days,full,elements,first,last,dates,groups] of catalog){
 const tr=el('programs').insertRow();
 action(tr.insertCell(),k,()=>pick(k));
 cell(tr,name);const td=tr.insertCell();
 const toggle=action(td,groups.length+' '+(groups.length===1?'field':'fields')+' ▾',()=>{
   extra.hidden=!extra.hidden;toggle.setAttribute('aria-expanded',String(!extra.hidden));
   toggle.textContent=toggle.textContent.slice(0,-1)+(extra.hidden?'▾':'▴');
 });
 toggle.setAttribute('aria-expanded','false');
 td.append(document.createElement('br'),pos);if(k===1043)td.append(document.createElement('br'),'Kepler · NGC 6811 vicinity');if(k===1006)td.append(document.createElement('br'),'LMC bar');
 for(const x of [category,visits,exposures,days,first+' – '+last,elements])cell(tr,x);
 const extra=el('programs').insertRow();extra.hidden=true;
 const panel=extra.insertCell();panel.colSpan=9;panel.className='panel';
 const wrap=document.createElement('div');wrap.style.cssText='max-height:38vh;overflow:auto';panel.append(wrap);const t=document.createElement('table');wrap.append(t);
 const h=t.createTHead().insertRow();
 for(const s of ['Field / 3′ group','Center · RA, Dec','Visits','Exposures','Days','8-filter days','UTC dates','Optical elements']){const th=document.createElement('th');th.textContent=s;h.append(th)}
 const body=t.createTBody();
 function addRow([id,center,n,m,d,f,opt,start,end,fd,members]){
  const r=body.insertRow(),firstCell=r.insertCell();
  action(firstCell,id,()=>pick(k,id));
  for(const x of [center,n,m,d])cell(r,x);
  const c=cell(r,f);
  if(fd){const details=document.createElement('details'),s=document.createElement('summary');s.textContent=f;details.append(s,fd);c.replaceChildren(details)}
  cell(r,start===end?start:start+' – '+end);cell(r,opt);
  if(members){
   const children=members.map(addRow);
   const btn=action(firstCell,'▸ '+members.length+' groups',()=>{
     const open=children[0].hidden;
     for(const row of children)row.hidden=!open;
     btn.textContent=(open?'▾ ':'▸ ')+members.length+' groups';
     btn.setAttribute('aria-expanded',String(open));
   });
   btn.setAttribute('aria-expanded','false');
  }else{r.hidden=true;firstCell.style.paddingLeft='28px'}
  return r;
 }
 groups.forEach(addRow);
}
el('findProgram').oninput=()=>{
 const q=el('findProgram').value.toLowerCase().trim();
 const rows=el('programs').rows;
 for(let i=0;i<rows.length;i+=2){
  const hide=!rows[i].textContent.toLowerCase().includes(q);
  rows[i].hidden=hide;rows[i+1].hidden=hide||rows[i].querySelector('[aria-expanded]').getAttribute('aria-expanded')==='false';
 }
};

for(const b of document.querySelectorAll('[data-kind]'))b.onclick=()=>{
  pick(null);el('event').value=b.dataset.kind;el('latest').checked=true;el('order').value='file';draw();
};
