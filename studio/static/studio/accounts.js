window.createFlymenAccounts = function(h){
 'use strict';
 const {esc,icon,button,heading,field,select,formModal,modal,save,confirmAction,money,dateText,search,filterSelect,matches,notify}=h;
 let categoryDraft=null,categoryEdit=null,typesOpen=false,typePicker=null,localityPicker=null,filterPicker=null;
 let pinController=null,pinTimer=null,lastAutoLocation=null,localities=[];
 const dialog=document.querySelector('#dialog');
 const typeOptions=()=>h.state().account_types.map(t=>({id:t.id,label:t.name,detail:t.id==='kind:staff'?'Created through Staff':''}));
 const phoneInput=value=>String(value||'').startsWith('+91')?String(value).slice(3):String(value||'');
 const combo=(name,label,value='',extras='')=>`<div class="search-select"><input name="${name}" id="field-${name}" value="${esc(value)}" role="combobox" aria-label="${label}" aria-autocomplete="list" aria-controls="${name}-options" aria-expanded="false" autocomplete="off" ${extras}><span class="select-chevron" aria-hidden="true">${icon('chevron')}</span><div class="select-options" id="${name}-options" role="listbox" aria-label="${label} options" hidden></div></div>`;
 function cancelPin(){clearTimeout(pinTimer);pinController?.abort();pinController=null;const control=document.querySelector('[data-action="lookup-pin"]');if(control){control.disabled=false;control.setAttribute('aria-busy','false');}}
 function disposeForm(){cancelPin();typePicker?.destroy();localityPicker?.destroy();typePicker=localityPicker=null;localities=[];lastAutoLocation=null;}
 dialog.addEventListener('close',disposeForm);
 dialog.addEventListener('cancel',event=>{if(typesOpen&&categoryDraft){event.preventDefault();backToAccount();}});
 const address=a=>[a.address,a.locality,a.district,a.state,a.pin_code].filter(Boolean).join(', ');
 function exportLinks(id=null){
   const f=h.filters(), params=new URLSearchParams();
   if(id)params.set('id',id);
   for(const key of id?['from','to']:['account_type','balance','sort']){
     if(f[key])params.set(key,f[key]);
   }
   if(f.search)params.set('q',f.search);
   const pdf=params.toString();
   params.set('format','csv');
   return `<div class="export-actions" role="group" aria-label="Export ${id?'account statement':'account list'}">
     <a class="button" download href="/export/accounts/${pdf?'?'+esc(pdf):''}">${icon('download')}Export PDF</a>
     <a class="button" download href="/export/accounts/?${esc(params.toString())}" aria-label="Export CSV">CSV</a>
   </div>`;
 }
 const balanceGroup=value=>Number(value)>0?'positive':Number(value)<0?'negative':'zero';
 function accountRow(a){
   const place=[a.locality,a.district].filter(Boolean).join(', ');
   return `<a class="account-list-row" href="#accounts/${a.id}" aria-label="Open ${esc(a.name)}">
     <span class="account-list-identity">
       <span class="account-letter" aria-hidden="true">${esc(a.name.trim().charAt(0).toUpperCase())}</span>
       <span><strong>${esc(a.name)}</strong><small><span class="compact-type">${esc(a.type_name)}${place?' · ':''}</span>${esc(place)}</small></span>
     </span>
     <span class="account-list-type">${esc(a.type_name)}</span>
     <span class="account-list-contact">${esc(a.phone||a.email||'—')}</span>
     <span class="account-list-balance"><strong class="balance-${balanceGroup(a.balance)}">${money(a.balance)}</strong>${icon('chevron')}</span>
   </a>`;
 }
 function list(){
   const state=h.state(), f=h.filters();
   const accounts=state.accounts.filter(a=>!a.archived&&(!f.account_type||a.type_key===f.account_type)&&
     matches(a,['name','phone','email','type_name','pin_code','address','locality','district','state']));
   const groups=[['','All'],['positive','Above zero'],['negative','Below zero'],['zero','Zero']];
   const inGroup=key=>accounts.filter(a=>!key||balanceGroup(a.balance)===key);
   const rows=inGroup(f.balance);
   rows.sort((a,b)=>f.sort==='balance-desc'?Number(b.balance)-Number(a.balance):
     f.sort==='balance-asc'?Number(a.balance)-Number(b.balance):
     f.sort==='name-desc'?b.name.localeCompare(a.name):a.name.localeCompare(b.name));
   return heading('Accounts','',exportLinks()+button('Types','manage-categories')+button('Add account','new-account','',true,'plus'))+
     `<section class="panel account-directory">
       <div class="register-tools">
         <div class="order-groups" role="group" aria-label="Filter balance">
           ${groups.map(([key,label])=>`<button type="button" data-action="account-balance" data-balance="${key}" aria-pressed="${(f.balance||'')===key}">${label}<span>${inGroup(key).length}</span></button>`).join('')}
         </div>
         <div class="register-search">
           ${search('Search name, phone or address…')}
           ${combo('filter_account_type','Filter type',state.account_types.find(t=>t.id===f.account_type)?.name||'All types')}
           ${filterSelect('sort',[['','Name A–Z'],['name-desc','Name Z–A'],['balance-desc','Balance high–low'],['balance-asc','Balance low–high']])}
         </div>
       </div>
       <div class="account-list-head"><span>Account</span><span>Type</span><span>Contact</span><span class="numeric">Balance</span></div>
       ${rows.map(accountRow).join('')||'<p class="quiet-empty account-book-note">No matching accounts.</p>'}
       <div class="table-footer"><span>${rows.length} account${rows.length===1?'':'s'}</span><span>INR</span></div>
     </section>`;
 }
 function form(id,draft=null){
   disposeForm();typesOpen=false;
   const a=draft||(id?h.state().accounts.find(a=>a.id===Number(id)):{});if(!a)return;
   const selected=draft?.account_type||a.type_key||'kind:other',typeName=typeOptions().find(t=>t.id===selected)?.label||'Others';
   formModal(a.id?'Edit account':'Add account','account.save',
    '<section class="account-form-section" aria-label="Account details"><div class="account-field-grid">'+field('name','Account name','text',a.name,'required maxlength="120"')+
    `<div class="field"><div class="field-heading"><label for="field-account_type_name">Type</label><button type="button" class="text-link" data-action="account-categories">Add / edit</button></div>${combo('account_type_name','Type',typeName,'required placeholder="Search by first letter"')}<input type="hidden" name="account_type" value="${esc(selected)}"></div>`+
    `<div class="field"><label for="field-phone">Phone</label><div class="prefix-input"><span>+91</span><input id="field-phone" name="phone" type="tel" inputmode="numeric" maxlength="20" autocomplete="tel-national" value="${esc(phoneInput(a.phone))}" placeholder="Phone number"></div></div>`+
    field('email','Email','email',a.email)+'</div></section><section class="account-form-section" aria-labelledby="opening-heading"><h3 id="opening-heading">Opening balance</h3><div class="account-field-grid balance-field-grid">'+
    field('opening_balance','Amount (₹)','number',a.opening_balance||'0.00','required step="0.01"')+
    field('opening_description','Description','text',a.opening_description,'maxlength="500"')+
    (a.id?field('balance_reason','Reason for balance change','text',a.balance_reason,'maxlength="500"'):'')+
    `</div></section><section class="account-form-section" aria-labelledby="address-heading"><h3 id="address-heading">Address</h3><div class="account-field-grid"><div class="field"><label for="field-pin_code">PIN code</label><div class="input-action"><input name="pin_code" id="field-pin_code" value="${esc(a.pin_code||'')}" maxlength="6" pattern="[1-9][0-9]{5}" inputmode="numeric" autocomplete="postal-code" placeholder="6-digit PIN"><button type="button" class="icon-button" data-action="lookup-pin" aria-label="Find address from PIN code" title="Find address">${icon('search')}</button></div></div>`+
    `<div class="field"><label for="field-locality">Locality</label>${combo('locality','Locality',a.locality,'maxlength="120" placeholder="Select or enter locality"')}</div>`+
    `<p class="help-text span-2" id="pin-status" role="status">Enter a PIN to find locations, or fill the address manually.</p>`+
    field('district','District','text',a.district,'maxlength="120" autocomplete="address-level2"')+
    field('state','State','text',a.state,'maxlength="120" autocomplete="address-level1"')+
    field('address','Street / building','textarea',a.address,'maxlength="1000" rows="2" autocomplete="street-address"')+'</div></section><details class="account-extra"'+(a.notes?' open':'')+'><summary>Notes</summary>'+field('notes','Notes','textarea',a.notes,'maxlength="2000" rows="2"')+'</details>',a);
   dialog.dataset.editor='account';
   const submit=document.querySelector('#record-form button[type=submit]');submit.textContent=a.id?'Save account':'Create account';
   const el=document.querySelector('#record-form'),type=el.elements.account_type_name,bal=el.elements.opening_balance;el.dataset.accountId=a.id||'';
   const validateType=()=>{const match=typeOptions().find(t=>t.label.toLocaleLowerCase()===type.value.trim().toLocaleLowerCase());type.setCustomValidity(match?'':'Select an existing type or use Add / edit.');el.elements.account_type.value=match?.id||'';};
   typePicker=window.FlymenCombobox(type,document.querySelector('#account_type_name-options'),typeOptions,validateType);type.addEventListener('input',validateType);validateType();
   localityPicker=window.FlymenCombobox(el.elements.locality,document.querySelector('#locality-options'),()=>localities.map((l,i)=>({id:i,label:l.locality,detail:l.district+' · '+l.state})),item=>fillLocation(el,localities[item.id]));
   el.elements.phone.addEventListener('input',event=>{let value=event.target.value.replace(/[\s()-]/g,'');if(value.startsWith('+91'))value=value.slice(3);event.target.value=value;});
   const validateBalance=()=>{el.elements.opening_description.required=Number(bal.value)!==0;if(el.elements.balance_reason)el.elements.balance_reason.required=Number(bal.value)!==Number(h.state().accounts.find(r=>r.id===a.id)?.opening_balance||0);};bal.addEventListener('input',validateBalance);validateBalance();
   el.elements.pin_code.addEventListener('input',()=>{cancelPin();localities=[];localityPicker?.close();if(lastAutoLocation)for(const key of ['locality','district','state']){if(el.elements[key].value===lastAutoLocation[key])el.elements[key].value='';}lastAutoLocation=null;document.querySelector('#pin-status').textContent='Enter a PIN to find locations, or fill the address manually.';if(/^[1-9][0-9]{5}$/.test(el.elements.pin_code.value))pinTimer=setTimeout(lookupPin,450);});
 }
 function fillLocation(form,item){if(!item)return;for(const key of ['locality','district','state'])form.elements[key].value=item[key];lastAutoLocation=item;document.querySelector('#pin-status').textContent='Location filled · You can edit any address field.';}
 async function lookupPin(){
   cancelPin();const form=document.querySelector('#record-form');if(!form?.elements.pin_code)return;
   const pin=form.elements.pin_code.value.trim(),status=document.querySelector('#pin-status'),control=document.querySelector('[data-action="lookup-pin"]');
   if(!/^[1-9][0-9]{5}$/.test(pin)){status.textContent='Enter a six-digit PIN, or leave it blank for a manual address.';return;}
   const controller=new AbortController();pinController=controller;const timeout=setTimeout(()=>controller.abort(),11000);control.disabled=true;control.setAttribute('aria-busy','true');status.textContent='Finding locations…';
   try{const response=await fetch('/api/pincode/?pin='+pin,{signal:controller.signal}),data=await response.json();if(!response.ok)throw new Error(data.error||'Lookup unavailable. Enter the address manually.');if(pinController!==controller||!form.isConnected||form.elements.pin_code.value.trim()!==pin)return;localities=data.localities;status.textContent=localities.length+' locations found · Select a locality or enter one.';if(localities.length===1&&['locality','district','state'].every(key=>!form.elements[key].value.trim()))fillLocation(form,localities[0]);localityPicker?.refresh();}
   catch(error){if(pinController===controller&&form.isConnected)status.textContent=error.name==='AbortError'||error instanceof TypeError||error instanceof SyntaxError?'Lookup unavailable. Enter the address manually or try again.':error.message;}
   finally{clearTimeout(timeout);if(pinController===controller){pinController=null;control.disabled=false;control.setAttribute('aria-busy','false');}}
 }
 function categories(){
   disposeForm();typesOpen=true;
   modal('Types',`<form id="category-form"><div class="category-toolbar"><input name="name" aria-label="Type name" placeholder="New type" maxlength="60" required value="${esc(categoryEdit?.name||'')}"><button class="button primary" type="submit">${categoryEdit?'Save':'Add'}</button>${categoryEdit?button('Cancel','cancel-category'):''}</div><p class="form-error hidden" role="alert"></p></form><div class="category-list">${h.state().account_types.filter(t=>t.builtin).map(t=>`<div class="setting-row"><span>${esc(t.name)}</span><small class="muted">Built-in</small></div>`).join('')}${h.state().categories.map(c=>`<div class="setting-row"><span>${esc(c.name)}</span><div class="heading-actions">${button('Edit','edit-category',`data-id="${c.id}"`)}${button('Delete','delete-category',`data-id="${c.id}"`)}</div></div>`).join('')}</div><p class="chart-note">Removing a custom type restores the account’s default type.</p><div class="form-actions">${button(categoryDraft?'Back to account':'Done','close-categories')}</div>`);
   const el=document.querySelector('#category-form'),requestId=crypto.randomUUID();el.addEventListener('submit',async event=>{event.preventDefault();const btn=el.querySelector('[type="submit"]'),name=el.elements.name.value.trim();btn.disabled=true;try{await save('category.save',{name,...(categoryEdit?{id:categoryEdit.id}:{})},requestId);if(categoryDraft){const created=h.state().categories.find(c=>c.name===name);if(created&&(!categoryEdit||categoryDraft.account_type==='category:'+created.id))categoryDraft.account_type='category:'+created.id;}categoryEdit=null;categories();}catch(error){const message=el.querySelector('.form-error');message.textContent=error.message;message.classList.remove('hidden');}finally{btn.disabled=false;}});
 }
 function backToAccount(){typesOpen=false;if(categoryDraft){const draft=categoryDraft;categoryDraft=null;form(draft.id,draft);}else dialog.close();}
 function deleteCategory(id){const item=h.state().categories.find(c=>c.id===Number(id));modal('Delete type?',`<p class="confirmation-copy">Remove ${esc(item.name)}? Its accounts keep their balances and return to their default type.</p><p class="form-error hidden" role="alert"></p><div class="form-actions">${button('Cancel','cancel-category-delete')}<button class="button primary" id="confirm-type-delete">Delete type</button></div>`);const key=crypto.randomUUID();document.querySelector('#confirm-type-delete').addEventListener('click',async event=>{event.currentTarget.disabled=true;try{await save('category.delete',{id},key);if(categoryDraft?.account_type==='category:'+id){const original=h.state().accounts.find(a=>a.id===categoryDraft.id);categoryDraft.account_type=original?.type_key||'kind:other';}categoryEdit=null;categories();}catch(error){const message=document.querySelector('#dialog .form-error');message.textContent=error.message;message.classList.remove('hidden');document.querySelector('#confirm-type-delete').disabled=false;}});}
 function mount(){filterPicker?.destroy();const input=document.querySelector('#field-filter_account_type');if(input)filterPicker=window.FlymenCombobox(input,document.querySelector('#filter_account_type-options'),()=>[{id:'',label:'All types'},...typeOptions()],item=>{h.filters().account_type=item.id;h.render();});}
 function page(id){
   const a=h.state().accounts.find(a=>a.id===Number(id)), f=h.filters();
   if(!a)return heading('Account unavailable','',`<a class="button" href="#accounts">Accounts</a>`);
   const rows=a.ledger.filter(r=>(!f.from||r.date>=f.from)&&(!f.to||r.date<=f.to)&&matches(r,['description','actor','kind']));
   const dataId=`data-id="${a.id}"`;
   const staff=h.state().staff.find(s=>s.account===a.id&&!s.archived);
   return `<div class="order-path"><a href="#accounts">${icon('prev')}Accounts</a><span>${esc(a.type_name)}</span></div>`+
     heading(esc(a.name),'',(staff?`<a class="button" href="#staff/${staff.id}">Staff details</a>`:'')+
       button('Edit','edit-account',dataId)+button('Add transaction','account-transaction',dataId,true,'plus'))+
     `${a.sales?`<section class="panel customer-sales">
         <div class="panel-head"><h2>Customer activity</h2><span>${dateText(h.state().today,{day:undefined,month:'long',year:'numeric'})}</span></div>
         <div class="report-metrics">
           <div><small>Billed orders</small><strong>${a.sales.orders}</strong></div>
           <div><small>Pieces billed · All time</small><strong>${a.sales.pieces}</strong></div>
           <div><small>Pieces billed · This month</small><strong>${a.sales.monthly}</strong></div>
           <div><small>In production</small><strong>${a.sales.in_work||0}</strong></div>
         </div></section>`:''}
     <div class="account-overview">
       <section class="panel account-balances">
         <div class="detail-stats">
           <div><small>Current balance</small><strong class="balance-${balanceGroup(a.balance)}">${money(a.balance)}</strong></div>
           <div><small>Opening balance</small><strong>${money(a.opening_balance)}</strong></div>
         </div>
         ${a.opening_description?`<p class="detail-note">${esc(a.opening_description)}</p>`:''}
         <dl class="profile-details">
           ${[['Phone',a.phone],['Email',a.email]].map(([k,v])=>`<div><dt>${k}</dt><dd>${esc(v||'—')}</dd></div>`).join('')}
         </dl>
       </section>
       <section class="panel account-contact">
         <h2>Address</h2>
         <p class="detail-note staff-notes">${esc(address(a)||'No address added.')}</p>
         ${a.notes?`<p class="detail-note">${esc(a.notes)}</p>`:''}
         <div class="account-audit"><span class="record-by">Updated by ${esc(a.updated_by||'Earlier record')}</span>${button('Move to bin','trash-account',dataId)}</div>
       </section>
     </div>
     <section class="panel account-statement">
       <div class="panel-head"><h2>Account daybook <small>${rows.length}</small></h2>${exportLinks(a.id)}</div>
       <div class="toolbar account-book-note">
         ${search('Search account entries…')}
         <input type="date" data-filter="from" value="${esc(f.from||'')}" aria-label="From date">
         <input type="date" data-filter="to" value="${esc(f.to||'')}" aria-label="To date">
       </div>
       <div class="table-wrap account-ledger">
         <table>
           <thead><tr><th>Date / particulars</th><th class="numeric">Receipt</th><th class="numeric">Payment</th><th class="numeric">Balance</th></tr></thead>
           <tbody>${rows.map(r=>`<tr class="${r.void?'reversed':''}">
             <td class="ledger-particulars"><span>${dateText(r.date,{year:'numeric'})}</span><div>${esc(r.description)}</div>
               <div class="secondary">${esc(r.kind)}${r.cash?'':' · Non-cash'} · ${esc(r.actor||'Earlier record')}</div>
             </td>
             <td class="numeric" data-label="Receipt">${Number(r.receipt)?money(r.receipt):'—'}</td>
             <td class="numeric" data-label="Payment">${Number(r.payment)?money(r.payment):'—'}</td>
             <td class="numeric" data-label="Balance">${money(r.balance)}</td>
           </tr>`).join('')||'<tr><td colspan="4">No entries.</td></tr>'}</tbody>
         </table>
       </div>
       <p class="account-book-note">Receipts increase ${esc(a.name)}’s balance. Payments decrease it. Running balances include entries outside these filters.</p>
     </section>`;
 }
 const openingRows=()=>h.state().opening_entries.map(r=>({...r,id:'opening-'+r.id,entry_id:r.id,number:'OB-'+r.id,date:r.date,kind:r.before==='0.00'?'opening':'balance_change',category:r.description,from_name:r.account_name,to_name:'Non-cash',reference:'',non_cash:true,void:false,order_number:''}));
 function opening(id){const r=openingRows().find(r=>r.id===id);if(!r)return;modal('Opening balance',`<div class="detail-stats"><div><small>Change</small><strong>${money(r.amount)}</strong></div><div><small>Before</small><strong>${money(r.before)}</strong></div><div><small>After</small><strong>${money(r.after)}</strong></div></div><p class="detail-note">${esc(r.description)}</p><p class="record-by">${esc(r.actor)} · ${dateText(r.date,{year:'numeric'})} · Non-cash</p><div class="form-actions"><a class="button" href="#accounts/${r.account}">View account</a></div>`,r.account_name);}
 const actions={
   'account-balance':t=>{h.filters().balance=t.dataset.balance;h.render();},
   'new-account':()=>{categoryDraft=null;form();},'edit-account':t=>{categoryDraft=null;form(t.dataset.id);},
   'view-account':t=>{location.hash='accounts/'+t.dataset.id;},'view-opening':t=>opening(t.dataset.id),'lookup-pin':lookupPin,
   'manage-categories':()=>{categoryDraft=null;categoryEdit=null;categories();},
   'account-categories':()=>{const el=document.querySelector('#record-form');categoryDraft={...Object.fromEntries(new FormData(el)),id:el.dataset.accountId?Number(el.dataset.accountId):undefined};categoryEdit=null;categories();},
   'edit-category':t=>{categoryEdit=h.state().categories.find(c=>c.id===Number(t.dataset.id));categories();},
   'cancel-category':()=>{categoryEdit=null;categories();},'delete-category':t=>deleteCategory(t.dataset.id),
   'cancel-category-delete':categories,'close-categories':backToAccount,
   'close-dialog':()=>{if(typesOpen&&categoryDraft)backToAccount();else{typesOpen=false;dialog.close();}},
 };
 return {list,page,form,actions,openingRows,mount};
};
