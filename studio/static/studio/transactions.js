/* House of HR daybook flow, adapted to Flymen orders and its compact theme. */
window.createFlymenTransactions = function(h){
 'use strict';
 const {esc,icon,heading,button,field,select,money,dateText,save,formModal,modal}=h;
 let filtersOpen=false,filters={month:''},selected=new Set(),pickers=[],draft=null,preset={};
 const inlineField=(...args)=>field(...args).replaceAll('id="field-','id="transaction-field-').replaceAll('for="field-','for="transaction-field-');
 const inlineSelect=(...args)=>select(...args).replaceAll('id="field-','id="transaction-field-').replaceAll('for="field-','for="transaction-field-');
 const state=()=>h.state();
 const path=()=>location.hash.split('/');
 const dispose=()=>{pickers.forEach(p=>p.destroy());pickers=[];};
 const paise=value=>{const [whole,part='']=String(value||0).split('.');return BigInt(whole||0)*100n+BigInt((part+'00').slice(0,2))*(String(value).startsWith('-')?-1n:1n);};
 const decimal=value=>(value<0n?'-':'')+(value<0n?-value:value)/100n+'.'+String((value<0n?-value:value)%100n).padStart(2,'0');
 const rules=[['normal','Both balances change'],['skip-sender','Sender unchanged'],['skip-receiver','Receiver unchanged'],['skip-both','Both unchanged']];
 const combo=(name,label,value='',required=false)=>`<div class="field"><label for="${name}">${label}</label><div class="search-select"><input id="${name}" name="${name}" value="${esc(value)}" ${required?'required':''} role="combobox" aria-label="${label}" aria-autocomplete="list" aria-controls="${name}-options" aria-expanded="false" autocomplete="off" placeholder="Search and select"><div class="select-options" id="${name}-options" role="listbox" hidden></div></div></div>`;
 const tags=t=>(t.tags||[]).map(name=>`<span class="badge">${esc(name)}</span>`).join(' ');
 function visible(ignoreKind=false){return (state().daybook||[]).filter(r=>{const d=String(r.date),time=String(r.time||'00:00').slice(0,5),q=(filters.q||'').trim().toLocaleLowerCase();return (!filters.month||d.startsWith(filters.month))&&(!filters.from||d>=filters.from)&&(!filters.to||d<=filters.to)&&(!filters.time_from||time>=filters.time_from)&&(!filters.time_to||time<=filters.time_to)&&(ignoreKind||!filters.kind||r.kind===filters.kind)&&(!filters.status||r.void===(filters.status==='void'))&&(!filters.account||r.account_ids.map(String).includes(String(filters.account)))&&(!filters.tag||(r.tags||[]).includes(filters.tag))&&(!q||['number','from_name','to_name','category','notes','reference','actor','order_number'].map(k=>r[k]||'').join(' ').toLocaleLowerCase().includes(q));});}
 function filterInput(name,label,type='text'){return `<label>${label}<input data-db-filter="${name}" aria-label="${label}" type="${type}" value="${esc(filters[name]||'')}"></label>`;}
 function filterSelect(name,label,options){return `<label>${label}<select data-db-filter="${name}" aria-label="${label}"><option value="">All</option>${options.map(([v,l])=>`<option value="${esc(v)}" ${String(filters[name])===String(v)?'selected':''}>${esc(l)}</option>`).join('')}</select></label>`;}
 function daybookEntry(r){
   const tone={receipt:'success',payment:'danger',credit:'warning'}[r.kind]||'info';
   const amount=(label,colour,show)=>`<td class="numeric ${show?'tone-'+colour:'no-value'}" data-label="${label}">${show?money(r.amount):'—'}</td>`;
   return `<tr class="daybook-row ${r.void?'reversed':''}" data-action="db-open" data-url="${esc(r.url)}">
     <td><input type="checkbox" data-db-select="${esc(r.key)}" aria-label="Select ${esc(r.number)}" ${selected.has(r.key)?'checked':''}></td>
     <td>
       <div class="daybook-row-meta"><span class="badge tone-${tone}">${esc(r.kind)}</span>
         ${r.kind==='payment'?'<span>Cash</span>':''}
         <span>${esc(r.number)}</span>${r.time?`<span>${esc(String(r.time).slice(0,5))}</span>`:''}
         ${r.void?'<span>Reversed</span>':''}
       </div>
       <a href="${esc(r.url)}"><strong>${r.kind==='credit'?'':esc(r.from_name||'')+' → '}${esc(r.to_name||'')}</strong></a>
       <p>${esc(r.notes||r.category||'')}</p><div>${tags(r)}</div>
       <small>${esc([r.actor,r.order_number,r.non_cash?'Non-cash':''].filter(Boolean).join(' · '))}</small>
       ${r.posting_balances?.from?`<div class="posting-caption">From ${money(r.posting_balances.from.before)} → ${money(r.posting_balances.from.after)} · To ${money(r.posting_balances.to.before)} → ${money(r.posting_balances.to.after)}</div>`:''}
     </td>
     ${amount('Receipt','success',r.kind==='receipt')}
     ${amount('Payment','danger',r.kind==='payment')}
     ${amount(r.kind==='credit'?'Credit':'Other',tone,!['receipt','payment'].includes(r.kind))}
   </tr>`;
 }
 function list(){
   draft=null;
   const rows=visible(), pool=visible(true), sums={receipt:0n,payment:0n,credit:0n};
   rows.filter(r=>!r.void).forEach(r=>{if(r.kind in sums)sums[r.kind]+=paise(r.amount);});
   const query=new URLSearchParams(Object.entries(filters).filter(([,v])=>v));
   const count=Object.keys(filters).filter(k=>!['q','kind'].includes(k)&&filters[k]).length;
   const kinds=[['receipt','Receipt'],['payment','Payment'],['credit','Credit'],['transfer','Transfer'],['opening','Opening'],['bill','Bill'],['commission','Commission'],['adjustment','Bill adjustment']];
   const groups=[['','All'],['receipt','Receipts'],['payment','Payments'],['credit','Credit']];
   const checked=rows.filter(r=>selected.has(r.key)).length;
   const card=(label,amount,tone='')=>`<div><small>${label}</small><strong class="${tone}">${money(decimal(amount))}</strong></div>`;
   let last='';
   return heading('Transactions','',button('Tags','db-tags')+`<div class="export-actions" role="group" aria-label="Export daybook">
      <a class="button" href="/export/daybook/?${query}">${icon('download')}Export PDF</a><a class="button" href="/export/daybook/?${query}&amp;format=csv" aria-label="Export CSV">CSV</a></div>
      <a class="button" href="#transactions/new/credit">Credit</a>
      <a class="button" href="#transactions/new/payment">Payment</a>
      <a class="button primary" href="#transactions/new/receipt">${icon('plus')}Receipt</a>`)+
    `<div class="daybook-totals">
      ${card('Receipts',sums.receipt)}${card('Payments',sums.payment)}
      ${card('Credit',sums.credit,'tone-warning')}${card('Net cash',sums.receipt-sums.payment)}
    </div>
    <section class="daybook-layout">
     <section class="panel daybook-main">
       <div class="register-tools">
         <div class="order-groups" role="group" aria-label="Filter transaction type">
          ${groups.map(([key,label])=>`<button type="button" data-action="db-kind" data-kind="${key}" aria-pressed="${(filters.kind||'')===key}">${label}<span>${pool.filter(r=>!key||r.kind===key).length}</span></button>`).join('')}
         </div>
         <div class="register-search">
           <div class="search-box">${icon('search')}<input type="text" data-db-filter="q" aria-label="Search" placeholder="Search transactions…" value="${esc(filters.q||'')}"></div>
           <button class="button" data-action="db-filters" aria-expanded="${filtersOpen}" aria-controls="advanced-filters">Filters${count?' · '+count:''}</button>
         </div>
       </div>
       <div class="daybook-filters" id="advanced-filters" ${filtersOpen?'':'hidden'}>
         <div class="daybook-filter-grid">
           ${filterSelect('kind','Type',kinds)}
           ${combo('db-account-filter','Account',state().accounts.find(a=>String(a.id)===String(filters.account))?.name||'')}
           ${filterSelect('tag','Tag',state().transaction_tags.map(t=>[t.name,t.name]))}
           ${filterSelect('status','Status',[['posted','Posted'],['void','Reversed']])}
           ${filterInput('month','Month','month')}${filterInput('from','From date','date')}${filterInput('to','To date','date')}
           ${filterInput('time_from','From time','time')}${filterInput('time_to','To time','time')}
         </div>
         <div class="daybook-filter-footer"><small>Times in IST</small>${button('Clear filters','db-reset')}</div>
       </div>
       <div class="panel-head"><h2>Daybook <small>${rows.length}${filters.kind?' · '+esc(filters.kind):''}</small></h2>
         ${button('Clear selected'+(checked?' · '+checked:''),'db-clear','id="clear-daybook"'+(checked?'':' disabled'))}
       </div>
       <div class="table-wrap"><table class="daybook-table">
          <thead><tr><th><input type="checkbox" id="db-select-all" aria-label="Select all visible entries" ${rows.length&&rows.length===checked?'checked':''}></th><th>Particulars</th><th class="numeric">Receipt</th><th class="numeric">Payment</th><th class="numeric">Other</th></tr></thead>
          <tbody>${rows.map(r=>{
            let date='';
            if(r.date!==last){last=r.date;date=`<tr class="daybook-date"><th colspan="5">${dateText(r.date,{year:'numeric'})}</th></tr>`;}
            return date+daybookEntry(r);
          }).join('')||'<tr><td colspan="5"><p class="quiet-empty">No entries for these filters.</p></td></tr>'}</tbody>
       </table></div>
     </section>
     <aside class="panel daybook-balances"><div class="panel-head"><h2>Account balances</h2></div>${state().accounts.filter(a=>a.kind==='company'&&!a.archived).map(a=>`<a class="balance-line" href="#accounts/${a.id}"><span>${esc(a.name)}</span><strong>${money(a.balance)}</strong></a>`).join('')}<p class="record-by">Current balances · all dates</p></aside></section>`;
 }
 function entry(){
  const parts=path(),old=parts[1]!=='new'?state().transactions.find(t=>t.id===Number(parts[1])):null,key=location.hash;
  if(old&&(old.order_deleted||state().orders.some(o=>o.id===old.order&&(o.archived||o.production_closed&&old.kind!=='receipt'))))return detail(old.id);
  if(parts[1]!=='new'&&!old)return heading('Transaction unavailable','',`<a class="button" href="#transactions">Daybook</a>`);
  if(old&&(old.void||!state().daybook.some(r=>r.key==='transaction:'+old.id)))return detail(old.id);
  if(!draft||draft.key!==key){const now=new Date();draft={key,...(old||{kind:parts[2]||'receipt',date:state().today,time:now.toLocaleTimeString('en-GB',{timeZone:'Asia/Kolkata',hour12:false}),amount:'',category:'General',reference:'',notes:'',order:'',from_account:'',to_account:'',tags:[],...preset})};draft.tags=[...draft.tags];preset={};}
  const orders=state().orders.filter(o=>!o.archived&&!['draft','cancelled'].includes(o.status)&&
    (!o.production_closed||draft.kind==='receipt'&&!o.production.bill.closed&&(Number(o.production.bill.pending)>0||old?.order===o.id)));
  return heading(old?'Edit '+old.number:draft.kind==='credit'?'Credit':draft.kind==='payment'?'Payment':draft.kind==='transfer'?'Transfer':'Receipt','',`<a class="button" href="#transactions">Daybook</a>`)+`<section class="panel editor-panel"><form id="transaction-entry-form"><div class="form-error hidden" role="alert"></div><div class="form-grid">${inlineSelect('kind','Type',[['receipt','Receipt'],['payment','Payment'],['credit','Credit'],['transfer','Transfer']],draft.kind)}${inlineField('amount','Amount (₹)','number',draft.amount,'required min="0.01" step="0.01"')}${inlineField('date','Date','date',draft.date,'required')}${inlineField('time','Time · IST','time',String(draft.time||'').slice(0,5),'required')}${draft.kind==='credit'?'':combo('from-search','From account',state().accounts.find(a=>a.id===Number(draft.from_account))?.name||'',true)}${combo('to-search','To account',state().accounts.find(a=>a.id===Number(draft.to_account))?.name||'',true)}<input type="hidden" name="from_account" value="${esc(draft.from_account||'')}"><input type="hidden" name="to_account" value="${esc(draft.to_account||'')}"><div class="span-2 posting-preview" id="posting-preview"></div>${draft.kind==='credit'?'<p class="form-hint span-2">Money owed to the selected account. No cash or bank movement.</p>':''}${inlineSelect('order','Order / bill',[['','No linked order'],...orders.map(o=>[o.id,o.number+' · '+o.title+(o.production.bill?' · '+o.production.bill.number:'')])],draft.order||'',false)}${inlineField('category','Category','text',draft.category,'required maxlength="80"')}${combo('tag-search','Tags')}<div class="field color-add-control">${button('Add tag','db-new-tag')}</div><div class="span-2 tag-selection" id="entry-tags"></div>${inlineField('notes','Description','textarea',draft.notes,'maxlength="2000" rows="2"')}</div><div class="form-actions"><a class="button" href="#transactions">Cancel</a><button class="button primary" type="submit">Save transaction</button></div></form></section>`;
 }
 function detail(id){const t=state().transactions.find(t=>t.id===Number(id));if(!t)return heading('Transaction unavailable','',`<a class="button" href="#transactions">Daybook</a>`);const visible=state().daybook.some(r=>r.key==='transaction:'+t.id),deletedOrder=state().orders.find(o=>o.id===t.order&&o.archived);
  return heading(t.number,'',`<a class="button" href="#transactions">Daybook</a>`+(!t.void&&visible&&!deletedOrder&&!t.order_deleted?(t.kind!=='receipt'&&state().orders.some(o=>o.id===t.order&&o.production_closed)?'':`<a class="button" href="#transactions/${t.id}/edit">Edit</a>`)+button('Reverse','db-void',`data-id="${t.id}"`):''))+`<section class="panel transaction-detail"><div class="detail-stats"><div><small>${esc(t.kind)}</small><strong>${money(t.amount)}</strong></div><div><small>${dateText(t.date,{year:'numeric'})}</small><strong>${esc(String(t.time||'').slice(0,5))} IST</strong></div><div><small>Status</small><strong>${t.void?'Reversed':visible?'Posted':'Cleared'}</strong></div></div><div class="posting-preview">${(t.kind==='credit'?['to']:['from','to']).map(side=>{const a=state().accounts.find(a=>a.id===t[side+'_account']),b=t.posting_balances?.[side];return `<div><small>${side==='from'?'From':'To'}</small><a href="#accounts/${a.id}">${esc(a.name)}</a><strong>${b?money(b.before)+' → '+money(b.after):'No saved posting preview'}</strong><small>Current ${money(a.balance)}${!t['affect_'+side]?' · Balance unchanged by tag':''}</small></div>`;}).join('')}</div><dl class="profile-details">${['payment','credit'].includes(t.kind)?`<div><dt>Mode</dt><dd class="${t.payment_mode==='credit'?'tone-warning':'tone-info'}">${t.payment_mode==='credit'?'Credit':'Cash'}</dd></div>`:''}<div><dt>Category</dt><dd>${esc(t.category)}</dd></div><div><dt>Order</dt><dd>${t.order?`<a href="#orders/${t.order}">${esc(t.order_number)}</a>`:t.order_deleted?esc(t.order_number)+' · Deleted':'—'}</dd></div><div><dt>Recorded by</dt><dd>${esc(t.created_by)}</dd></div><div><dt>Updated by</dt><dd>${esc(t.updated_by)}</dd></div></dl><p class="detail-note">${esc(t.notes)}</p><div>${tags(t)}</div>${t.void?`<p class="form-hint">${esc(t.void_reason)}</p>`:''}${(t.revisions||[]).length?`<details class="transaction-history"><summary>Edit history · ${t.revisions.length}</summary>${t.revisions.map(r=>`<p>${esc(r.actor)} · ${dateText(String(r.changed_at).slice(0,10))}<br>Previous amount ${money(r.snapshot.amount)} · ${esc(r.snapshot.date)} · ${esc(r.snapshot.notes||r.snapshot.category)}${r.snapshot.migration_note?`<br>${esc(r.snapshot.migration_note)}<br>Original From: ${esc(state().accounts.find(a=>a.id===r.snapshot.from_account)?.name||'—')} · To: ${esc(state().accounts.find(a=>a.id===r.snapshot.to_account)?.name||'—')}`:''}</p>`).join('')}</details>`:''}${deletedOrder?`<p class="form-hint">This order is in the recycle bin. <a href="#orders/${t.order}">Restore order</a> before changing this entry.</p>`:''}${visible?`<div class="form-actions">${button('Clear from daybook','db-clear-one',`data-id="${t.id}"`)}</div>`:''}</section>`;
 }
 function closePage(){const id=Number(path()[2]),o=state().orders.find(o=>o.production.bill?.id===id),b=o?.production.bill;if(o?.archived)return heading('Restore order first','',`<a class="button" href="#orders/${o.id}">View order</a>`);if(!b)return heading('Bill unavailable','',`<a href="#transactions">Daybook</a>`);return heading(b.closed?'Reopen bill':'Close bill',esc(b.number+' · '+o.number),`<a class="button" href="#orders/${o.id}">Order</a>`)+`<section class="panel editor-panel"><form id="transaction-close-form" data-id="${b.id}" data-closed="${b.closed}"><div class="form-error hidden" role="alert"></div><div class="detail-stats"><div><small>Pending</small><strong>${money(b.pending)}</strong></div><div><small>Written off</small><strong>${money(b.write_off)}</strong></div></div>${!b.closed?`<label class="checkbox-label"><input type="checkbox" name="write_off"> Write off the remaining ${money(b.pending)}</label><p class="form-hint">Closing without a write-off keeps the customer balance. Reopening restores any written-off amount.</p>`:'<p class="form-hint">Reopening restores any written-off balance and allows receipts again.</p>'}${inlineField('reason','Reason','textarea','','required maxlength="500" rows="2"')}<div class="form-actions"><button class="button primary" type="submit">${b.closed?'Reopen bill':'Close bill'}</button></div></form></section>`;}
 function capture(){const f=document.querySelector('#transaction-entry-form');if(!f||!draft)return;for(const k of ['kind','amount','date','time','from_account','to_account','order','category','notes'])draft[k]=f.elements[k].value;draft.payment_mode=draft.kind==='credit'?'credit':'cash';if(draft.kind==='credit')draft.from_account='';}
 function mount(){
  dispose();const f=document.querySelector('#transaction-entry-form');
  if(f){let requestId=crypto.randomUUID();const original=draft.id?state().transactions.find(t=>t.id===draft.id):null;if(original)f.elements.order.disabled=true;
   function effects(){if(draft.kind==='credit')return [false,true];if(original&&original.kind!=='credit'&&JSON.stringify([...original.tags].sort())===JSON.stringify([...draft.tags].sort()))return [original.affect_from,original.affect_to];const selectedTags=state().transaction_tags.filter(t=>draft.tags.includes(t.name));return [!selectedTags.some(t=>['skip-sender','skip-both'].includes(t.balance_rule)),!selectedTags.some(t=>['skip-receiver','skip-both'].includes(t.balance_rule))];}
   function preview(){capture();const flags=effects();let amount;try{amount=paise(draft.amount);}catch{return;}document.querySelector('#posting-preview').innerHTML=(draft.kind==='credit'?['to']:['from','to']).map((side)=>{const i=side==='to'?1:0;return ((side,i)=>{const a=state().accounts.find(a=>a.id===Number(draft[side+'_account']));if(!a)return '<div><small>Select an account</small></div>';let before=paise(a.balance);if(original){if(original.affect_from&&a.id===original.from_account)before+=paise(original.amount);if(original.affect_to&&a.id===original.to_account)before-=(original.kind==='credit'?-1n:1n)*paise(original.amount);}const after=before+(flags[i]?amount*(draft.kind==='credit'?-1n:i?1n:-1n):0n);return `<div><small>${esc(a.name)}</small><strong>${money(decimal(before))} → ${money(decimal(after))}</strong><small>${flags[i]?'After posting':'Balance unchanged by tag'}</small></div>`;})(side,i);}).join('');}
   for(const side of ['from','to']){const input=f.elements[side+'-search'];if(!input)continue;function choose(item){draft[side+'_account']=item?.id||'';f.elements[side+'_account'].value=draft[side+'_account'];input.setCustomValidity(item?'':'Select an existing account.');preview();}pickers.push(window.FlymenCombobox(input,document.querySelector('#'+side+'-search-options'),()=>state().accounts.filter(a=>!a.archived&&(draft.kind!=='credit'||a.kind!=='company')).map(a=>({id:a.id,label:a.name,detail:a.type_name})),choose));input.addEventListener('input',()=>choose(state().accounts.find(a=>!a.archived&&a.name.toLocaleLowerCase()===input.value.trim().toLocaleLowerCase())));}
   function chips(){document.querySelector('#entry-tags').innerHTML=draft.tags.map(t=>`<span class="selection-chip">${esc(t)}<button type="button" data-remove-tag="${esc(t)}" aria-label="Remove ${esc(t)}">×</button></span>`).join('');preview();}
   pickers.push(window.FlymenCombobox(document.querySelector('#tag-search'),document.querySelector('#tag-search-options'),()=>state().transaction_tags.filter(t=>!draft.tags.includes(t.name)).map(t=>({label:t.name,detail:rules.find(r=>r[0]===t.balance_rule)?.[1]})),t=>{draft.tags.push(t.label);document.querySelector('#tag-search').value='';chips();}));chips();
   f.addEventListener('click',e=>{const t=e.target.closest('[data-remove-tag]');if(t){draft.tags=draft.tags.filter(n=>n!==t.dataset.removeTag);chips();}});
   f.elements.kind.addEventListener('change',()=>{capture();h.render();});
   f.addEventListener('input',()=>{capture();preview();requestId=crypto.randomUUID();});
   f.elements.order.addEventListener('change',()=>{if(f.elements.kind.value==='receipt'){const o=state().orders.find(o=>o.id===Number(f.elements.order.value));if(o){f.elements.from_account.value=o.customer;f.elements['from-search'].value=o.customer_name;f.elements['from-search'].setCustomValidity('');}}preview();});
   f.addEventListener('submit',async e=>{e.preventDefault();capture();const submit=f.querySelector('[type=submit]');submit.disabled=true;try{const result=await save('transaction.save',draft,requestId),id=draft.id||Math.max(...result.state.transactions.map(t=>t.id));draft=null;location.hash='transactions/'+id;}catch(err){const error=document.querySelector('#transaction-entry-form .form-error');error.textContent=err.message;error.classList.remove('hidden');}finally{submit.disabled=false;}});return;
  }
  const close=document.querySelector('#transaction-close-form');if(close){const key=crypto.randomUUID();close.addEventListener('submit',async e=>{e.preventDefault();const b=close.querySelector('[type=submit]');b.disabled=true;try{await save(close.dataset.closed==='true'?'bill.reopen':'bill.close',{id:close.dataset.id,reason:close.elements.reason.value,write_off:!!close.elements.write_off?.checked},key);location.hash='transactions';}catch(err){const error=document.querySelector('#transaction-close-form .form-error');error.textContent=err.message;error.classList.remove('hidden');}finally{b.disabled=false;}});return;}
  document.querySelectorAll('[data-db-filter]').forEach(input=>input.addEventListener(input.type==='text'?'input':'change',()=>{filters[input.dataset.dbFilter]=input.value;const key=input.dataset.dbFilter,pos=input.selectionStart;h.render();const fresh=document.querySelector(`[data-db-filter="${key}"]`);fresh.focus();if(input.type==='text')fresh.setSelectionRange(pos,pos);}));
  const account=document.querySelector('#db-account-filter');if(account){pickers.push(window.FlymenCombobox(account,document.querySelector('#db-account-filter-options'),()=>state().accounts.map(a=>({id:a.id,label:a.name})),a=>{filters.account=a.id;h.render();}));account.addEventListener('input',()=>{if(!account.value){filters.account='';h.render();}});}
  document.querySelectorAll('[data-db-select],#db-select-all').forEach(c=>{c.addEventListener('click',e=>e.stopPropagation());c.addEventListener('change',()=>{const keys=c.id==='db-select-all'?visible().map(r=>r.key):[c.dataset.dbSelect];keys.forEach(k=>c.checked?selected.add(k):selected.delete(k));h.render();});});
 }
 function tagForm(id){capture();const t=state().transaction_tags.find(t=>t.id===Number(id))||{};formModal(t.id?'Edit tag':'Add tag','transaction_tag.save',field('name','Tag name','text',t.name,'required maxlength="40"')+select('balance_rule','Balance rule',rules,t.balance_rule||'normal'),t,'Rule changes apply to new postings. Existing balance effects stay unchanged.',()=>{if(draft&&!t.id){const tag=state().transaction_tags.reduce((a,b)=>a.id>b.id?a:b);draft.tags.push(tag.name);h.render();}else if(!draft)tagManager();});}
 function tagManager(){modal('Transaction tags',state().transaction_tags.map(t=>`<div class="setting-row"><div><strong>${esc(t.name)}</strong><small>${esc(rules.find(r=>r[0]===t.balance_rule)?.[1])}</small></div><div class="heading-actions">${button('Edit','db-edit-tag',`data-id="${t.id}"`)}${button('Delete','db-delete-tag',`data-id="${t.id}"`)}</div></div>`).join('')+`<div class="form-actions">${button('Add tag','db-new-tag','',true)}</div>`);}
 const clear=keys=>{if(!keys.length){h.notify('Select entries first.');return;}h.confirmAction('Clear daybook history?',`${keys.length} entries will be hidden. Balances, order expenses and payments stay recorded. Cleared entries cannot be edited or reversed.`,'daybook.clear',{keys});};
 const actions={
   'db-kind':t=>{filters.kind=t.dataset.kind;h.render();},
   'db-filters':()=>{filtersOpen=!filtersOpen;h.render();document.querySelector('[data-action=db-filters]')?.focus({preventScroll:true});},
   'db-open':t=>{location.hash=t.dataset.url;},'db-reset':()=>{filters={};h.render();},'db-tags':tagManager,'db-new-tag':()=>tagForm(),'db-edit-tag':t=>tagForm(t.dataset.id),'db-delete-tag':t=>h.confirmAction('Delete tag?','Remove the tag label. Existing posting balance rules stay unchanged.','transaction_tag.delete',{id:t.dataset.id}),'db-clear':()=>clear(visible().filter(r=>selected.has(r.key)).map(r=>r.key)),'db-clear-one':t=>clear(['transaction:'+t.dataset.id]),'db-void':t=>formModal('Reverse transaction','transaction.void',field('reason','Reason','textarea','','required minlength="3" maxlength="240"'),{id:t.dataset.id})};
 return {page:()=>{dispose();const p=path();return p[1]==='new'||p[2]==='edit'?entry():p[1]==='close'?closePage():p[1]?detail(p[1]):list();},mount,actions,newEntry:values=>{preset=values||{};draft=null;const target='#transactions/new/'+(preset.kind||'receipt');if(location.hash===target)h.render();else location.hash=target;}};
};
