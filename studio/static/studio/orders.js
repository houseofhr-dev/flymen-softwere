/* Order setup and stage workspace. Stage-specific production rules can grow independently. */
window.createFlymenOrders=function(h){
 'use strict';
 const {esc,icon,button,heading,field,select,formModal,modal,save,confirmAction,dateText,money,search,filterSelect,matches}=h;
 const production=window.createFlymenProduction(h);
 const cutting=window.createFlymenCutting(h);
 const selectedStages=new Map();let pickers=[],uploading=false;
 const label=value=>String(value||'').replaceAll('_',' ').replace(/^./,c=>c.toUpperCase());
 const combo=(name,title,value='',extras='')=>`<div class="field"><label for="field-${name}">${title}</label><div class="search-select"><input name="${name}" id="field-${name}" value="${esc(value)}" role="combobox" aria-label="${title}" aria-autocomplete="list" aria-controls="${name}-options" aria-expanded="false" autocomplete="off" ${extras}><span class="select-chevron" aria-hidden="true">${icon('chevron')}</span><div class="select-options" id="${name}-options" role="listbox" aria-label="${title} options" hidden></div></div></div>`;
 function dispose(){pickers.forEach(p=>p.destroy());pickers=[];}
 document.querySelector('#dialog').addEventListener('close',dispose);
 function table(rows){return rows.length?`<div class="order-list"><div class="order-list-head"><span>Order / customer</span><span>Follow-up</span><span>Expected finish</span><span>Status</span></div>${rows.map(o=>`<a class="order-list-row" href="#orders/${o.id}" aria-label="Open ${esc(o.number)}"><span class="order-list-title"><small>${esc(o.number)}</small><strong>${esc(o.title)}</strong><span>${esc(o.customer_name)}</span></span><span class="order-followup">${esc((o.assigned_names||[]).join(', ')||'—')}</span><span class="order-due"><small>Expected finish</small>${dateText(o.due_on,{year:'numeric'})}<small>${o.production_closed?'Complete':production.deadline(o)+' · '+(o.production?.progress||0)+'%'}</small></span><span class="badge ${['ready','delivered'].includes(o.status)?'tone-success':o.status==='cancelled'?'tone-danger':'tone-info'}">${esc(o.stage_name||label(o.status))}</span></a>`).join('')}</div>`:'<div class="empty-state"><h3>No orders yet</h3><p>Your production orders appear here.</p></div>';}
 function listRow(o){
  const p=o.production, cover=o.files.find(f=>f.kind==='cover'&&f.preview);
  const bill=p.bill, due=bill&&Number(bill.pending)>0;
  const finished=o.production_closed||['ready','delivered'].includes(o.status);
  const stageTone=due?bill.overdue_days?'danger':'warning':finished?'success':o.status==='cancelled'?'danger':'info';
  const dueTone=finished?'success':['cancelled','draft'].includes(o.status)?'muted':p.days_left<0?'danger':p.days_left<=3?'warning':'muted';
  const pieces=bill?bill.quantity:p.books.length?p.final:o.quantity;
  const deadline=o.status==='ready'?'Ready':o.status==='draft'?'Draft':production.deadline(o);
  return `<a class="order-list-row order-entry" href="#orders/${o.id}" aria-label="Open ${esc(o.number)}">
    <span class="entry-order">
      <span class="entry-cover">${cover?`<img src="${cover.preview}" loading="lazy" alt="">`:icon('orders')}</span>
      <span class="entry-pair"><strong>${esc(o.title)}</strong><small>${esc(o.number)}</small></span>
    </span>
    <span class="entry-pair entry-customer"><strong>${esc(o.customer_name)}</strong><small>${esc(o.assigned_names?.join(', ')||'Unassigned')}</small></span>
    <span class="entry-stage"><span class="badge tone-${stageTone}">${esc(o.stage_name||label(o.status))}</span>
      ${!o.production_closed&&p.stage_count?`<span class="entry-progress"><progress value="${p.done_count}" max="${p.stage_count}" aria-label="Completed stages"></progress>${p.progress}%</span>`:''}</span>
    <span class="entry-pair entry-pieces"><strong>${pieces??'—'}</strong><small>${p.books.length?p.expected+' expected':'Pieces'}</small></span>
    <span class="entry-pair entry-expenses"><small>Expenses</small><strong>${money(p.expense_total)}</strong></span>
    <span class="entry-pair entry-deadline">${bill?`<strong>${money(bill.pending)}</strong><small class="tone-${stageTone}">${due?(bill.overdue_days?bill.overdue_days+'d overdue':'Balance due'):esc(bill.status)}</small>`:
        o.production_closed?'<strong>Complete</strong>':`<strong>${dateText(o.due_on,{year:'numeric'})}</strong><small class="tone-${dueTone}">${deadline}</small>`}</span>
    <span class="entry-open">${icon('chevron')}</span>
  </a>`;
 }

 function list(){
  const statuses=h.staff?['confirmed','cutting','ready','delivered']:['confirmed','cutting','costing','billing','ready','delivered','cancelled','draft'];
  const all=h.state().orders.filter(o=>!o.archived);
  const searched=all.filter(o=>matches({...o,team:o.assigned_names?.join(' ')},['title','number','customer_name','team','stage_name']));
  const current=h.filters().status||'';
  const active=o=>!o.production_closed&&!['draft','cancelled','ready','delivered'].includes(o.status);
  const groups=[['','All orders'],['active','In production'],['overdue','Overdue'],['ready','Ready'],
    ...(h.staff?[]:[['due','Payment due']]),['closed',h.staff?'Complete':'Closed']];
  const inGroup=(o,key)=>{
    if(!key)return true;
    if(o.production_closed){
      if(h.staff)return key==='closed';
      const bill=o.production.bill;
      return key===(bill.fully_paid?'closed':Number(bill.pending)>0?'due':'written-off');
    }
    return key==='active'?active(o):key==='overdue'?active(o)&&o.production.days_left<0:o.status===key;
  };
  const rows=searched.filter(o=>inGroup(o,current));
  const options=[['','All statuses'],...groups.slice(1).filter(([key])=>key!=='ready'),...statuses.map(v=>[v,label(v)])];
  if(!h.staff)options.push(['written-off','Written off']);
  const filters=groups.map(([key,title])=>`<button type="button" data-action="filter-orders" data-status="${key}" aria-pressed="${current===key}">
    ${title}<span>${searched.filter(o=>inGroup(o,key)).length}</span></button>`).join('');
  return `<div class="orders-page">
    ${heading('Orders','',h.staff?'':button('Create order','new-order','',true,'plus'))}
    <section class="panel order-register">
      <div class="register-tools"><div class="order-groups" role="group" aria-label="Filter orders">${filters}</div>
        <div class="register-search">${search('Search orders…')}${filterSelect('status',options)}</div>
      </div>
      ${rows.length?`<div class="order-columns"><span>Order</span><span>Customer / Follow-up</span><span>Status</span><span>Pieces</span><span>Expenses</span><span>${h.staff?'Finish':'Finish / Due'}</span><span></span></div>
        ${rows.map(listRow).join('')}`:`<div class="empty-state"><h3>${all.length?'No matching orders':h.staff?'No assigned orders':'No orders yet'}</h3>
          ${all.length?button('Clear filters','clear-order-filters'):''}</div>`}
    </section>
  </div>`;
 }
 function form(id){
  if(h.staff)return;dispose();const o=id?h.state().orders.find(o=>o.id===Number(id)):{};if(!o)return;
  const customers=h.state().accounts.filter(a=>!a.archived&&!['company','staff'].includes(a.kind));
  if(!customers.length){modal('Add a customer',`<p class="detail-note">Create a customer account before adding an order.</p><div class="form-actions">${button('Add account','new-account','',true)}</div>`);return;}
  const team=h.state().staff.filter(s=>!s.archived),selected=new Set((o.assigned_staff||[]).filter(id=>team.some(s=>s.id===id)));
  formModal(o.id?'Edit order':'Create order','order.save',field('code','Order ID','text',o.number,'maxlength="40" placeholder="Auto-generated"')+field('title','Order name','text',o.title,'required maxlength="160"')+combo('customer_search','Customer',o.customer_name,'required placeholder="Search customers"')+`<input type="hidden" name="customer" value="${esc(o.customer||'')}">`+combo('staff_search','Follow-up staff','','placeholder="Search staff"')+`<div class="staff-selection span-2" id="followup-selection"></div>`+field('placed_on','Created date','date',o.placed_on||h.state().today,'required')+field('due_on','Expected finishing date','date',o.due_on,'required')+(o.id?select('status','Order status',[...new Set(['draft','confirmed',o.status,'ready','delivered','cancelled'])].map(v=>[v,label(v)]),o.status):'')+field('notes','Note','textarea',o.notes,'maxlength="3000" rows="3"'),o,'',result=>{location.hash='orders/'+(o.id||result.state.orders[0].id);});
  document.querySelector('#dialog').dataset.editor='order';
  const el=document.querySelector('#record-form'),customer=el.elements.customer_search;
  const validateCustomer=()=>{const found=customers.find(a=>a.name.toLocaleLowerCase()===customer.value.trim().toLocaleLowerCase());customer.setCustomValidity(found?'':'Select an existing customer.');el.elements.customer.value=found?.id||'';};
  pickers.push(window.FlymenCombobox(customer,document.querySelector('#customer_search-options'),()=>customers.map(a=>({id:a.id,label:a.name,detail:a.phone||a.type_name})),validateCustomer));customer.addEventListener('input',validateCustomer);
  const chips=()=>{document.querySelector('#followup-selection').innerHTML='<input type="hidden" name="assigned_staff" value="">'+[...selected].map(id=>{const person=team.find(s=>s.id===id);return `<span class="selection-chip"><input type="hidden" name="assigned_staff" value="${id}">${esc(person.name)}<button type="button" data-remove-staff="${id}" aria-label="Remove ${esc(person.name)}">${icon('close')}</button></span>`;}).join('');};chips();
  const staffPicker=window.FlymenCombobox(el.elements.staff_search,document.querySelector('#staff_search-options'),()=>team.filter(s=>!selected.has(s.id)).map(s=>({id:s.id,label:s.name,detail:s.role})),item=>{selected.add(item.id);el.elements.staff_search.value='';chips();});pickers.push(staffPicker);
  document.querySelector('#followup-selection').addEventListener('click',event=>{const control=event.target.closest('[data-remove-staff]');if(control){selected.delete(Number(control.dataset.removeStaff));chips();}});
  el.elements.staff_search.addEventListener('keydown',event=>{if(event.key==='Enter')event.preventDefault();});
 }
 const size=bytes=>bytes>=1048576?(bytes/1048576).toFixed(1)+' MB':Math.max(1,Math.ceil(bytes/1024))+' KB';
 function deleteForm(id,permanent=false){
  if(h.staff)return;
  const o=h.state().orders.find(o=>o.id===Number(id));if(!o)return;
  const item=h.state().recycle_bin.find(r=>r.kind==='order'&&r.id===o.id);
  if(permanent&&!item?.can_delete){h.notify(item?.reason||'Move this order to the recycle bin first.');return;}
  if(!permanent&&!o.production_closed&&!Number(o.total)){
   if(o.production.books.length){
    modal('Delete the cutting book first',`<p class="detail-note">${esc(o.number)} has ${o.production.books.length} products. Review and delete its cutting book before moving the order to the recycle bin.</p>
      <div class="form-actions"><a class="button primary" href="#orders/${o.id}/cutting">Open cutting book</a></div>`);
    return;
   }
   const entries=h.state().daybook.filter(r=>r.order===o.id&&!r.void&&r.key.startsWith('transaction:'));
   if(entries.length){
    modal('Review order transactions',`<p class="detail-note">Clear or reverse these entries before deleting the order. Clearing keeps balances unchanged.</p>
      ${entries.map(r=>`<a class="report-entry" href="#transactions/${r.id}"><span>${esc(r.number)} · ${esc(r.kind)}</span><strong>${money(r.amount)}</strong></a>`).join('')}`);
    return;
   }
  }
  const hint=permanent?'The order, production details and files will be permanently removed. Bills, transactions and commissions stay in the ledger. This cannot be undone.':'Move this order to the recycle bin. Bills, payments, commissions and balances stay unchanged. You can restore it later.';
  formModal(permanent?'Delete permanently?':'Delete order?',permanent?'order.delete':'order.trash',
   `<p class="span-2 detail-note"><strong>${esc(o.number)} · ${esc(o.title)}</strong><br>${o.stages.length} stages · ${o.files.length} files · ${o.production.books.length} products</p>`+
   field('confirm_number','Type order ID','text','','required maxlength="40" autocomplete="off"')+
   field('reason','Reason','textarea','','required minlength="3" maxlength="300" rows="2"'),o,hint,()=>{location.hash=permanent?'recycle-bin':'orders';});
  const f=document.querySelector('#record-form'),confirm=f.elements.confirm_number;
  const validate=()=>confirm.setCustomValidity(confirm.value.trim()===o.number?'':'Type '+o.number+' to confirm.');
  confirm.addEventListener('input',validate);validate();
  const submit=f.querySelector('[type=submit]');submit.textContent=permanent?'Delete permanently':'Move to recycle bin';submit.classList.add('danger');
 }
 function archivedDetail(o){
  const bill=o.production.bill;
  const item=h.state().recycle_bin.find(r=>r.kind==='order'&&r.id===o.id);
  return heading(esc(o.title),'',`<a class="text-link" href="#recycle-bin">Recycle bin</a>`+button('Restore order','restore',`data-collection="order" data-id="${o.id}"`))+
   `<section class="panel transaction-detail"><span class="badge tone-danger">In recycle bin</span><dl class="profile-details"><div><dt>Order ID</dt><dd>${esc(o.number)}</dd></div><div><dt>Customer</dt><dd>${esc(o.customer_name)}</dd></div><div><dt>Deleted by</dt><dd>${esc(o.deleted_by)}</dd></div><div><dt>Deleted on</dt><dd>${dateText(String(o.deleted_at).slice(0,10),{year:'numeric'})}</dd></div><div><dt>Reason</dt><dd>${esc(o.deletion_reason)}</dd></div></dl><p class="form-hint">Financial records and balances are unchanged. Restore this order to continue work or record payments.</p><div class="form-actions">${item?.can_delete?button('Delete permanently','delete-record',`data-collection="order" data-id="${o.id}"`):esc(item?.reason||'')}${bill?`<a class="button" href="/export/orders/${o.id}/report/">Export report</a>`:''}${o.production.books.length?`<a class="button" href="/export/orders/${o.id}/cutting/">Cutting book PDF</a>`:''}${bill?`<a class="button" href="/export/bills/${bill.id}/">Bill PDF</a>`:''}</div>${o.files.length?`<h2>Saved files</h2>${o.files.map(f=>`<p><a href="${f.url}">${esc(f.name)}</a> <small>${size(f.size)}</small></p>`).join('')}`:''}</section>`;
 }
 function detail(id){const o=h.state().orders.find(o=>o.id===Number(id));if(!o)return heading('Order unavailable','',`<a class="button" href="#orders">Orders</a>`);
  if(o.archived)return archivedDetail(o);
  if(o.production_closed)return production.report(o);
  if(location.hash.split('/')[2]==='cutting')return cutting.page(o);
  if(location.hash.split('/')[2]==='expense')return production.expensePage(o,location.hash.split('/')[3]);
  const cover=o.files.find(f=>f.kind==='cover'),stages=o.stages||[],chosen=stages.find(s=>s.id===selectedStages.get(o.id))||stages.find(s=>s.state==='active')||stages[0];
  const uploader=(kind,text,multiple=false)=>`<label class="button ${kind==='cover'?'':'small'} ${uploading?'disabled':''}">${icon('plus')}${text}<input class="upload-input" type="file" data-order-upload="${kind}" data-order="${o.id}" ${multiple?'multiple':''} ${kind==='cover'?'accept="image/jpeg,image/png,image/webp"':''} ${uploading?'disabled':''}></label>`;
  const statusTone=['ready','delivered'].includes(o.status)?'tone-success':o.status==='cancelled'?'tone-danger':'tone-info';
  const thumbnail=cover?`<a href="${cover.url}" class="order-thumbnail"><img src="${cover.preview}" alt="Cover for ${esc(o.title)}"></a>`:'';
  const coverControl=h.staff?'':uploader('cover',cover?'Change cover':'Add cover');
  const coverBox=thumbnail||coverControl?`<div class="order-photo">${thumbnail}${coverControl}</div>`:'';
  const stageTabs=stages.map(s=>`<button type="button" role="tab" aria-selected="${chosen?.id===s.id}" aria-controls="stage-content" data-state="${s.state}" data-action="select-order-stage" data-order="${o.id}" data-id="${s.id}">
    <span>${s.position}. ${esc(s.name)}</span><small>${s.state==='done'?'Complete':s.state==='active'?'In progress':'Pending'}</small></button>`).join('');
  return `<div class="order-detail">
   <header class="order-top">
    <div class="order-identity"><div class="order-path"><a href="#orders">${icon('prev')}Orders</a><span>${esc(o.number)}</span></div>
     <div class="order-title"><h1>${esc(o.title)}</h1><span class="badge ${statusTone}">${esc(o.stage_name||label(o.status))}</span></div>
    </div>
    ${!h.staff?`<div class="heading-actions">${button('Edit order','edit-order',`data-id="${o.id}"`,false,'edit')}${button('Delete order','delete-order',`data-id="${o.id}"`,false,'trash')}</div>`:''}
   </header>
   ${production.summary(o,coverBox)}
   ${stages.length||!h.staff?`<section class="panel order-stages">
     <div class="panel-head"><h2>Stages</h2>${!h.staff?`<div class="heading-actions">${button('Manage','manage-stages',`data-order="${o.id}"`)}${button('Add stage','add-order-stage',`data-id="${o.id}"`,false,'plus')}</div>`:''}</div>
     ${stageTabs?`<div class="stage-tabs" role="tablist" aria-label="Order stages">${stageTabs}</div>`:''}
     <div class="stage-content" id="stage-content" role="tabpanel" aria-label="${esc(chosen?.name||'Stage')}">${production.stage(o,chosen)}</div>
   </section>`:'<section class="panel no-order-stages">No production stages assigned.</section>'}
   <section class="panel order-media"><div class="panel-head"><div><h2>Files & mockups</h2><p>Up to 25 MB per file</p></div>${!h.staff?`<div class="heading-actions">${uploader('mockup','Add mockup',true)}${uploader('media','Add files',true)}</div>`:''}</div><p id="upload-status" class="upload-status" role="status">${uploading?'Uploading…':''}</p><div class="order-files">${o.files.map(f=>`<article class="order-file">${f.preview?`<a class="file-thumbnail" href="${f.url}"><img src="${f.preview}" alt="${esc(f.name)}" loading="lazy"></a>`:`<a class="file-thumbnail file-symbol" href="${f.url}" aria-label="Download ${esc(f.name)}">${icon('orders')}</a>`}<div class="file-info"><a href="${f.url}">${esc(f.name)}</a><small>${label(f.kind)} · ${size(f.size)}</small><p class="record-by">${esc(f.uploaded_by)}</p></div><div class="file-actions"><a class="icon-button" href="${f.url}" aria-label="Download ${esc(f.name)}">${icon('download')}</a>${!h.staff?`<button class="icon-button" data-action="delete-order-file" data-id="${f.id}" aria-label="Remove ${esc(f.name)}">${icon('trash')}</button>`:''}</div></article>`).join('')||'<p class="quiet-empty">No files added.</p>'}</div></section></div>`;
 }
 function stageManager(orderId){dispose();const o=h.state().orders.find(o=>o.id===Number(orderId));if(!o)return;modal('Order stages',`<p class="record-by">${esc(o.number)} · Changes apply only to this order</p><div class="stage-catalogue">${o.stages.map(s=>`<div class="setting-row"><div><strong>${s.position}. ${esc(s.name)}</strong><small>${s.code?'Built-in · '+label(s.code):'Custom'} · ${label(s.state)}</small></div><div class="heading-actions">${button('Edit','edit-stage',`data-id="${s.id}" data-order="${o.id}"`)}${button('Remove','remove-order-stage',`data-id="${s.id}" data-order="${o.id}"`)}</div></div>`).join('')}</div><div class="form-actions">${button('Add stage','add-order-stage',`data-id="${o.id}"`,true,'plus')}</div>`);}
 function stageForm(orderId,id){const o=h.state().orders.find(o=>o.id===Number(orderId)),s=o.stages.find(s=>s.id===Number(id))||{};const available=[['','Custom'],...['cutting','costing','billing'].filter(code=>!o.stages.some(s=>s.code===code)).map(code=>[code,label(code)])];formModal(s.id?'Edit stage':'Add stage',s.id?'order_stage.configure':'order_stage.add',`<input type="hidden" name="order" value="${o.id}">`+(!s.id?select('code','Function',available,'',false):`<p class="span-2 record-by">${s.code?'Built-in '+esc(s.code):'Custom stage'} · This order only</p>`)+field('name','Stage name','text',s.name,'required maxlength="80"')+field('position','Position','number',s.position??Math.max(1,o.stages.length-1),`required min="1" max="${o.stages.length+(s.id?0:1)}" step="1"`),s,'',()=>stageManager(o.id));const f=document.querySelector('#record-form');f.elements.code?.addEventListener('change',()=>{if(f.elements.code.value)f.elements.name.value=label(f.elements.code.value);});}
 function addStage(id){stageForm(id);}
 async function upload(input){if(uploading)return;const files=[...input.files],kind=input.dataset.orderUpload,order=input.dataset.order;if(!files.length)return;uploading=true;h.render();try{for(const file of files){if(file.size>25*1024*1024)throw new Error(file.name+' exceeds 25 MB.');const form=new FormData();form.set('file',file);form.set('kind',kind);form.set('revision',h.state().revision);form.set('request_id',crypto.randomUUID());const response=await fetch(`/api/orders/${order}/files/`,{method:'POST',headers:{'X-CSRFToken':h.csrf()},body:form});if(response.status===401){location.href='/login/';return;}const data=await response.json();if(!response.ok){if(data.conflict)await h.refresh();throw new Error(data.error||'Upload failed. Try again.');}await h.refresh();}h.notify('Files uploaded');}catch(error){h.notify(error.message);}finally{uploading=false;h.render();}}
 document.addEventListener('change',event=>{if(event.target.matches('[data-order-upload]')&&!h.staff)upload(event.target);});
 const actions={
  'filter-orders':t=>{
   h.filters().status=t.dataset.status;
   h.render();
   document.querySelector('.order-groups [aria-pressed="true"]')?.focus({preventScroll:true});
  },
  'clear-order-filters':()=>{Object.assign(h.filters(),{search:'',status:''});h.render();},
  'new-order':()=>form(),'delete-order':t=>deleteForm(t.dataset.id),'edit-order':t=>form(t.dataset.id),'view-order':t=>{location.hash='orders/'+t.dataset.id;},'manage-stages':t=>stageManager(t.dataset.order),'edit-stage':t=>stageForm(t.dataset.order,t.dataset.id),'add-order-stage':t=>addStage(t.dataset.id),'select-order-stage':t=>{
  selectedStages.set(Number(t.dataset.order),Number(t.dataset.id));
  h.render();
  document.querySelector('.stage-tabs [aria-selected="true"]')?.focus({preventScroll:true});
 },'remove-order-stage':t=>confirmAction('Remove stage?','Remove this unused stage from this order? Other orders are unchanged.','order_stage.delete',{id:t.dataset.id}),'delete-order-file':t=>confirmAction('Remove file?','Remove this file from the order permanently?','order_file.delete',{id:t.dataset.id})};
 return {table,list,detail,form,deleteForm,mount:()=>{
  cutting.mount();production.mount();
  const tab=document.querySelector('.stage-tabs [aria-selected="true"]');
  if(tab){
   const tabs=tab.parentElement;
   tabs.scrollLeft=tab.offsetLeft-(tabs.clientWidth-tab.offsetWidth)/2;
  }
 },actions:{...actions,...production.actions,...cutting.actions}};
};
