/* Flymen workspace. Money is calculated by Django; the browser only formats it. */
(() => {
  'use strict';
  const $ = (s, root = document) => root.querySelector(s);
  const $$ = (s, root = document) => [...root.querySelectorAll(s)];
  const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const icons = {
    dashboard:'<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',
    accounts:'<path d="M3 8h18M5 8v11m5-11v11m4-11v11m5-11v11M3 21h18M2 6l10-4 10 4"/>',
    transactions:'<path d="M4 7h15m-4-4 4 4-4 4M20 17H5m4-4-4 4 4 4"/>',
    orders:'<rect x="4" y="5" width="16" height="16" rx="2"/><path d="M8 5V3h8v2M8 10h8m-8 4h8m-8 4h4"/>',
    staff:'<circle cx="9" cy="8" r="3"/><path d="M3 21v-3a6 6 0 0 1 12 0v3M16 5a3 3 0 0 1 0 6m2 3a5 5 0 0 1 3 4v3"/>',
    calendar:'<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M7 3v4m10-4v4M3 11h18m-13 4h1m4 0h1m4 0h1M8 18h1m4 0h1"/>',
    settings:'<path d="m9 3-1 3-3 1-2 4 2 2v4l3 2 3-1 3 2 4-2v-3l3-2-1-4-3-1-1-3Z"/><circle cx="12" cy="12" r="3"/>',
    plus:'<path d="M12 5v14M5 12h14"/>', close:'<path d="m6 6 12 12M6 18 18 6"/>',
    search:'<circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 5 5"/>',
    wallet:'<path d="M20 8V5H5a2 2 0 0 0 0 4h16v11H5a2 2 0 0 1-2-2V7"/><path d="M21 12h-5v5h5"/>',
    receipt:'<path d="M6 3h12v18l-3-2-3 2-3-2-3 2Z"/><path d="M9 7h6M9 11h6m-6 4h3"/>',
    download:'<path d="M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5"/>',
    chevron:'<path d="m9 5 7 7-7 7"/>',prev:'<path d="m15 5-7 7 7 7"/>',
    menu:'<path d="M4 6h16M4 12h16M4 18h16"/>',check:'<path d="m5 12 4 4L19 6"/>',
    dots:'<circle cx="5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/>',
    edit:'<path d="m15 4 5 5-11 11H4v-5ZM13 6l5 5"/>',
    trash:'<path d="M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7m4-7v7"/>',
    archive:'<rect x="3" y="3" width="18" height="5" rx="1"/><path d="M5 8v13h14V8M9 12h6"/>',
  };
  const icon = name => `<i data-icon="${name}"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${icons[name] || icons.orders}</svg></i>`;
  function hydrateIcons(){ $$('i[data-icon]').filter(e => !e.firstChild).forEach(e => e.innerHTML = icon(e.dataset.icon).replace(/^.*?<svg/,'<svg').replace(/<\/i>$/,'')); }
  const money = value => new Intl.NumberFormat('en-IN',{style:'currency',currency:'INR',minimumFractionDigits:2,maximumFractionDigits:2}).format(Number(value || 0));
  const dateText = (value, options = {}) => new Date(`${value}T12:00:00`).toLocaleDateString('en-IN',{day:'2-digit',month:'short',...options});
  const monthText = value => dateText(`${value}-01`,{day:undefined,month:'long',year:'numeric'});
  const label = value => String(value || '').replaceAll('_',' ').replace(/^./,c=>c.toUpperCase());
  const initial = value => String(value || '').trim().split(/\s+/).slice(0,2).map(v=>v[0]).join('').toUpperCase();
  const csrf = () => $('input[name="csrfmiddlewaretoken"]').value;
  let state, selectedMonth = document.body.dataset.today.slice(0,7), selectedDay = document.body.dataset.today;
  let currentPage = 'dashboard', filters = {}, toastTimer;
  const main = $('#main'), dialog = $('#dialog');
  const find = (collection,id) => state[collection].find(row => row.id === Number(id));
  const button = (text, action, extras = '', primary = false, symbol = '') => `<button type="button" class="button ${primary ? 'primary' : ''}" data-action="${action}" ${extras}>${symbol ? icon(symbol) : ''}${text}</button>`;
  function notify(message){ const t=$('#toast'); t.textContent=message;t.classList.add('visible');clearTimeout(toastTimer);toastTimer=setTimeout(()=>t.classList.remove('visible'),5000); }
  function empty(title, copy, action='', text='', symbol='orders') { return `<div class="empty-state"><div class="empty-icon">${icon(symbol)}</div><h3>${title}</h3><p>${copy}</p>${action ? button(text,action,'',true,'plus') : ''}</div>`; }
  function heading(title,subtitle,actions=''){return `<div class="page-heading"><div><h1>${title}</h1></div><div class="heading-actions">${actions}</div></div>`;}
  const monthInput = () => `<input type="month" class="month-picker" value="${selectedMonth}" min="1900-01" max="9998-12" aria-label="Reporting month">`;
  const search = placeholder => `<div class="search-box">${icon('search')}<input type="search" data-filter="search" value="${esc(filters.search || '')}" placeholder="${placeholder}" aria-label="${placeholder}"></div>`;
  const filterSelect = (name, choices) => `<select data-filter="${name}" aria-label="Filter ${name}">${choices.map(([v,t])=>`<option value="${v}" ${filters[name]===v?'selected':''}>${t}</option>`).join('')}</select>`;
  function matches(row, names){const term=(filters.search||'').toLowerCase();return !term||names.some(n=>String(row[n]||'').toLowerCase().includes(term));}
  function stat(title,value,note,symbol){return `<div class="stat"><div class="stat-label">${title}${icon(symbol)}</div><div class="stat-value ${symbol==='receipt'?'tone-success':symbol==='transactions'?'tone-info':''}">${esc(value)}</div><div class="stat-note">${note}</div></div>`;}

  function paymentsTable(rows){
    if(!rows.length)return empty('No payments yet','Your recorded payments appear here.','','','transactions');
    return `<div class="table-wrap staff-payments"><table><thead><tr><th>Payment</th><th>Date</th><th>Status</th><th class="numeric">Amount</th></tr></thead><tbody>${rows.map(t=>`<tr><td><button class="table-title" data-action="view-transaction" data-id="${t.id}">${esc(t.category)}</button><div class="secondary">${esc(t.number)}</div></td><td>${dateText(t.date)}</td><td><span class="badge">${t.void?'Reversed':label(t.direction)}</span></td><td class="numeric ${t.void?'reversed':''}">${t.direction==='received'?'+':'−'}${money(t.amount)}</td></tr>`).join('')}</tbody></table></div>`;
  }
  function ordersTable(rows){return orderUI.table(rows);}
  function dashboard(){
    const s=state.summary;
    return heading('Dashboard','',monthInput())+`<section class="stats" aria-label="Your overview">${stat('Received',money(s.received),monthText(selectedMonth),'transactions')}${stat('Monthly salary',money(s.salary),'Reference','wallet')}${stat('Assigned orders',s.active_orders,'In production','orders')}${stat('Reminders',s.events,'This month','calendar')}</section><section class="panel staff-section"><div class="panel-head"><h2>Your orders</h2><a class="text-link" href="#orders">View all</a></div>${ordersTable(state.orders.filter(o=>!o.production_closed&&o.status!=='delivered').slice(0,5))}</section><section class="panel"><div class="panel-head"><h2>Recent payments</h2><a class="text-link" href="#transactions">View all</a></div>${paymentsTable(state.transactions.slice(0,5))}</section>`;
  }
  function ordersPage(){const id=location.hash.split('/')[1];return id?orderUI.detail(id):orderUI.list();}
  function transactionsPage(){const commissions=(state.commissions||[]).filter(c=>c.date.startsWith(selectedMonth));return heading('Transactions','',monthInput())+`<div class="toolbar">${search('Search your payments…')}</div><section class="panel">${paymentsTable(state.transactions.filter(t=>t.date.startsWith(selectedMonth)&&matches(t,['number','category','reference','order_number'])))}</section>${commissions.length?`<section class="panel staff-section"><div class="panel-head"><h2>Commission earned</h2></div><div class="table-wrap"><table><thead><tr><th>Product / order</th><th>Pieces</th><th class="numeric">Commission</th></tr></thead><tbody>${commissions.map(c=>`<tr class="${c.void?'reversed':''}"><td>${esc(c.product)}<div class="secondary">${esc(c.order)}${c.void?' · Reversed':''}</div></td><td>${c.quantity} × ${money(c.rate)}</td><td class="numeric">${money(c.amount)}</td></tr>`).join('')}</tbody></table></div><p class="account-book-note">Earned commission is payable to you. Cash payments appear separately above.</p></section>`:''}`;}

  function profilePage(){
    const p=state.profile,pref=state.preferences;
    const choice=(key,values)=>`<div class="segmented" role="group" aria-label="${key==='theme'?'Theme':'Interface size'}">${values.map(v=>`<button type="button" data-action="appearance" data-key="${key}" data-value="${v}" aria-pressed="${pref[key]===v}">${label(v)}</button>`).join('')}</div>`;
    return heading('Profile','',`<a class="button" href="/export/staff/">${icon('download')}Export PDF</a>`)+`<div class="staff-profile-layout"><section class="panel profile-card"><div class="profile-heading"><span class="staff-avatar">${esc(initial(p.name))}</span><div><h2>${esc(p.name)}</h2><p class="muted">${esc(p.role)}</p></div></div><dl class="profile-details">${[['Username',p.username],['Phone',p.phone||'—'],['Email',p.email||'—'],['Joined',dateText(p.joined_on,{year:'numeric'})],['Monthly salary',money(p.salary)]].map(([k,v])=>`<div><dt>${k}</dt><dd>${esc(v)}</dd></div>`).join('')}</dl><div class="profile-actions">${button('Edit profile','edit-profile')}<a class="button" href="/password/">Change password</a></div></section><section class="settings-section"><div class="section-title"><h2>Appearance</h2></div><div class="preference-row"><span>Theme</span>${choice('theme',['light','dark'])}</div><div class="preference-row"><span>Colour</span><div class="theme-swatches" role="group" aria-label="Colour theme">${['blue','emerald','violet','amber','rose','neutral'].map(c=>`<button type="button" data-action="appearance" data-key="accent" data-value="${c}" data-swatch="${c}" aria-label="${label(c)} theme" aria-pressed="${pref.accent===c}" title="${label(c)}"><span></span>${label(c)}</button>`).join('')}</div></div><div class="preference-row"><span>Size</span>${choice('interface_size',['small','standard','large'])}</div><form action="/logout/" method="post" class="settings-signout"><input type="hidden" name="csrfmiddlewaretoken" value="${csrf()}"><button class="text-link" type="submit">Sign out</button></form></section></div>`;
  }
  function calendarPage(){return planner.render();}
  function field(name,title,type='text',value='',extras=''){return `<div class="field ${type==='textarea'?'span-2':''}"><label for="field-${name}">${title}</label>${type==='textarea'?`<textarea id="field-${name}" name="${name}" ${extras}>${esc(value)}</textarea>`:`<input id="field-${name}" name="${name}" type="${type}" value="${esc(value)}" ${extras}>`}</div>`;}
  function select(name,title,choices,value='',required=true){return `<div class="field"><label for="field-${name}">${title}</label><select id="field-${name}" name="${name}" ${required?'required':''}>${choices.map(([v,t])=>`<option value="${esc(v)}" ${String(v)===String(value)?'selected':''}>${esc(t)}</option>`).join('')}</select></div>`;}

  const orderUI=window.createFlymenOrders({staff:true,state:()=>state,filters:()=>filters,render,refresh,csrf,notify,esc,icon,button,heading,field,select,formModal,modal,save,confirmAction,dateText,money,search,filterSelect,matches});
  const planner=window.createFlymenPlanning({staff:true,state:()=>state,month:()=>selectedMonth,day:()=>selectedDay,refresh,renderRoot:render,esc,icon,button,heading,dateText,monthText,field,select,formModal,modal,confirmAction,save});
  const pages={dashboard,transactions:transactionsPage,orders:ordersPage,calendar:calendarPage,profile:profilePage};
  function render(){
    const requested=(location.hash.slice(1)||'dashboard').split('/')[0];currentPage=pages[requested]?requested:'dashboard';
    applyAppearance(state.preferences);main.dataset.view=currentPage;
    main.innerHTML=pages[currentPage]();orderUI.mount();
    $$('[data-page]').forEach(a=>{const active=a.dataset.page===currentPage;a.classList.toggle('active',active);if(active)a.setAttribute('aria-current','page');else a.removeAttribute('aria-current');});
    $('#breadcrumb-page').textContent=label(currentPage);$('#order-count').textContent=state.summary.active_orders;
    $('#profile-name').textContent=state.profile.name;$('#profile-avatar').textContent=initial(state.profile.name);
    $('#save-status').textContent='Saved · INR';document.title=`${label(currentPage)} · Flymen Clothing`;hydrateIcons();
  }
  async function refresh(onlyChanged=false){
    const requestedMonth=selectedMonth;
    const response=await fetch(`/api/staff/state/?month=${encodeURIComponent(selectedMonth)}`,{headers:{Accept:'application/json'}});
    if(response.status===401){location.href='/login/';return;}
    const body=await response.json();if(!response.ok)throw new Error(body.error||'Could not load the workspace.');if(requestedMonth!==selectedMonth||state&&body.revision<state.revision)return;if(!onlyChanged||!state||body.revision!==state.revision){state=body;render();}
  }
  async function save(action,data,requestId=crypto.randomUUID()){
    const response=await fetch('/api/staff/action/',{method:'POST',headers:{'Content-Type':'application/json','X-CSRFToken':csrf()},body:JSON.stringify({action,data,revision:state.revision,month:selectedMonth,request_id:requestId})});
    if(response.status===401){location.href='/login/';throw new Error('Your session ended. Please sign in.');}
    const result=await response.json();
    if(!response.ok){if(result.conflict){await refresh();throw new Error('Another tab saved a change. Your entries are still here; review them, then save again.');}throw new Error(result.error||'Your changes could not be saved.');}
    state=result.state;render();notify(result.message);return result;
  }
  function modal(title,body,subtitle='',wide=false){delete dialog.dataset.editor;dialog.classList.toggle('wide',wide);$('#dialog-content').innerHTML=`<div class="dialog-header"><div><h2 id="dialog-title">${esc(title)}</h2>${subtitle?`<p>${esc(subtitle)}</p>`:''}</div><button class="icon-button" data-action="close-dialog" aria-label="Close dialog">${icon('close')}</button></div><div class="dialog-body">${body}</div>`;if(!dialog.open)dialog.showModal();}
  function formModal(title,action,content,data={},hint='',afterSave=null){
    modal(title,`<form id="record-form"><div class="form-error hidden" role="alert"></div>${hint?`<p class="form-hint">${hint}</p>`:''}<div class="form-grid">${content}</div><div class="form-actions">${button('Cancel','close-dialog')}<button class="button primary" type="submit">Save ${action.split('.')[0]==='transaction'?'transaction':'changes'}</button></div></form>`);
    const form=$('#record-form');form.dataset.requestId=crypto.randomUUID();
    form.addEventListener('submit',async e=>{e.preventDefault();const submit=$('button[type=submit]',form),error=$('.form-error',form);submit.disabled=true;error.classList.add('hidden');try{const values={...Object.fromEntries(new FormData(form))};if(form.elements.assigned_staff)values.assigned_staff=new FormData(form).getAll('assigned_staff').filter(Boolean);if(data.id)values.id=data.id;const result=await save(action,values,form.dataset.requestId);dialog.close();if(afterSave)afterSave(result);}catch(err){error.textContent=err.message;error.classList.remove('hidden');}finally{submit.disabled=false;}});
  }
  function eventForm(id){planner.eventForm(id);}
  function viewOrder(id){location.hash='orders/'+id;}
  function viewTransaction(id){const t=find('transactions',id);if(!t)return;modal(t.number,`<div class="detail-stats"><div><small>${label(t.direction)}</small><strong>${money(t.amount)}</strong></div><div><small>Date</small><strong>${dateText(t.date)}</strong></div></div><dl class="profile-details">${[['Category',t.category],['Status',t.void?'Reversed':'Posted'],['Order',t.order_number||'—']].map(([k,v])=>`<div><dt>${k}</dt><dd>${esc(v)}</dd></div>`).join('')}</dl>${t.notes?`<p class="detail-note staff-notes">${esc(t.notes)}</p>`:''}${t.void?`<p class="form-hint">${esc(t.void_reason)}</p>`:''}`,'Your payment');}
  function profileForm(){const p=state.profile;formModal('Edit profile','staff_profile.save',field('name','Full name','text',p.name,'required maxlength="120"')+field('phone','Phone','tel',p.phone,'maxlength="30"')+field('email','Email','email',p.email)+field('username','Username','text',p.username,'required maxlength="150" autocomplete="username"')+field('current_password','Current password','password','','autocomplete="current-password"'));const form=$('#record-form'),pw=form.elements.current_password;pw.closest('.field').classList.add('hidden');form.elements.username.addEventListener('input',()=>{const changed=form.elements.username.value!==p.username;pw.required=changed;pw.closest('.field').classList.toggle('hidden',!changed);});}
  function applyAppearance(values){
    document.documentElement.dataset.theme=values.theme;
    document.documentElement.dataset.size=values.interface_size;
    document.documentElement.dataset.accent=values.accent||'blue';
  }
  let appearanceBusy=false;
  async function setAppearance(key,value){
    if(appearanceBusy||state.preferences[key]===value)return;
    appearanceBusy=true;$$('[data-action="appearance"]').forEach(b=>b.disabled=true);
    try{await save('preferences.save',{...state.preferences,[key]:value});}
    finally{appearanceBusy=false;$$('[data-action="appearance"]').forEach(b=>b.disabled=false);}
  }
  function confirmAction(title,message,action,data={},confirmLabel='Delete'){
    const requestId=crypto.randomUUID();
    modal(title,`<p class="confirmation-copy">${esc(message)}</p><div class="form-error hidden" role="alert"></div><div class="form-actions">${button('Cancel','close-dialog')}<button type="button" class="button primary" id="confirm-action">${confirmLabel}</button></div>`);
    $('#confirm-action').addEventListener('click',async e=>{const btn=e.currentTarget,error=$('.form-error',dialog);btn.disabled=true;try{await save(action,data,requestId);dialog.close();}catch(err){error.textContent=err.message;error.classList.remove('hidden');}finally{btn.disabled=false;}});
  }
  async function exportCalendar(control){
    const month=selectedMonth,original=control.innerHTML;
    control.disabled=true;control.textContent='Exporting…';
    try{
      const response=await fetch('/export/calendar/?month='+encodeURIComponent(month),{headers:{Accept:'application/pdf'}});
      if(response.status===401){location.href='/login/';return;}
      if(!response.ok){const result=response.headers.get('content-type')?.includes('application/json')?await response.json():{};throw new Error(result.error||'Could not export the calendar. Please try again.');}
      if(!response.headers.get('content-type')?.includes('application/pdf'))throw new Error('The calendar PDF could not be created.');
      const url=URL.createObjectURL(await response.blob()),link=document.createElement('a');
      link.href=url;link.download='flymen-calendar-'+month+'.pdf';document.body.append(link);link.click();link.remove();
      setTimeout(()=>URL.revokeObjectURL(url),30000);notify('Calendar PDF downloaded');
    }finally{control.disabled=false;control.innerHTML=original;}
  }
  async function changeMonth(delta){const date=new Date(selectedMonth+'-01T12:00:00');date.setMonth(date.getMonth()+delta);if(date.getFullYear()<1900||date.getFullYear()>9998)return;selectedMonth=`${date.getFullYear()}-${String(date.getMonth()+1).padStart(2,'0')}`;selectedDay=selectedMonth===state.today.slice(0,7)?state.today:selectedMonth+'-01';await refresh();}

  document.addEventListener('click',async e=>{
    const target=e.target.closest('[data-action]');if(!target||!state)return;const id=target.dataset.id,action=target.dataset.action;
    if(target.closest('form')&&target.type!=='submit')e.preventDefault();
    if(orderUI.actions[action]){try{await orderUI.actions[action](target);}catch(err){notify(err.message);}return;}
    if(planner.actions[action]){try{await planner.actions[action](target);}catch(err){notify(err.message);}return;}
    const actions={
      'close-dialog':()=>dialog.close(),'view-order':()=>viewOrder(id),'view-transaction':()=>viewTransaction(id),
      'edit-profile':profileForm,'appearance':()=>setAppearance(target.dataset.key,target.dataset.value),
      'new-event':()=>eventForm(),'edit-event':()=>eventForm(id),
      'delete-event':()=>confirmAction('Delete event?',`Move “${find('events',id).title}” to your recycle bin?`,'event.trash',{id},'Delete event'),
      'restore-event':()=>save('event.restore',{id}),
      'purge-event':()=>confirmAction('Delete permanently?',`Delete “${find('events',id).title}” permanently?`,'event.delete',{id}),
      'complete-event':()=>save('event.complete',{id}),'export-calendar':()=>exportCalendar(target),
      'select-day':()=>{selectedDay=target.dataset.date;$$('.calendar-cell').forEach(cell=>cell.classList.toggle('selected',cell.dataset.date===selectedDay));},
      'month-prev':()=>changeMonth(-1),'month-next':()=>changeMonth(1),
      'calendar-today':async()=>{selectedMonth=state.today.slice(0,7);selectedDay=state.today;await refresh();},
    };
    try{if(actions[action])await actions[action]();}catch(err){notify(err.message);}
  });
  document.addEventListener('dblclick',e=>{const day=e.target.closest('[data-action="select-day"]');if(day){selectedDay=day.dataset.date;eventForm();}});
  document.addEventListener('input',e=>{if(e.target.dataset.filter==='search'){const value=e.target.value,position=e.target.selectionStart;filters.search=value;render();const input=$('[data-filter="search"]');input.focus();input.setSelectionRange(position,position);}});
  document.addEventListener('change',async e=>{if(e.target.dataset.filter&&e.target.dataset.filter!=='search'){filters[e.target.dataset.filter]=e.target.value;render();}if(e.target.classList.contains('month-picker')&&e.target.value){selectedMonth=e.target.value;try{await refresh();}catch(err){notify(err.message);}}});
  function closeMenu(){$('#sidebar').classList.remove('open');$('#mobile-shade').classList.remove('active');$('#menu-toggle').setAttribute('aria-expanded','false');}
  $('#menu-toggle').addEventListener('click',()=>{const open=$('#sidebar').classList.toggle('open');$('#mobile-shade').classList.toggle('active',open);$('#menu-toggle').setAttribute('aria-expanded',String(open));});
  $('#mobile-shade').addEventListener('click',closeMenu);
  window.addEventListener('hashchange',()=>{filters={};closeMenu();if(dialog.open)dialog.close();if(state)render();window.scrollTo(0,0);});
  document.addEventListener('keydown',e=>{if(e.key==='Escape')closeMenu();const day=e.target.closest('[data-action="select-day"]');if(e.key==='Enter'&&day){e.preventDefault();selectedDay=day.dataset.date;eventForm();}});
  $('#today-label').textContent=dateText(document.body.dataset.today,{weekday:'short',year:'numeric'});
  let calendarRefreshBusy=false;
  async function refreshSharedPlanning(){if(calendarRefreshBusy||!state||!['calendar','orders','transactions'].includes(currentPage)||dialog.open||document.querySelector('#cutting-product-form,#transaction-entry-form,#transaction-close-form,#stage-expense-form,#costing-selection-form[data-dirty]')||document.hidden)return;calendarRefreshBusy=true;try{await refresh(true);}catch(err){$('#save-status').textContent='Refresh to reconnect';}finally{calendarRefreshBusy=false;}}
  window.addEventListener('focus',refreshSharedPlanning);
  document.addEventListener('visibilitychange',()=>{if(!document.hidden)refreshSharedPlanning();});
  setInterval(refreshSharedPlanning,15000);
  hydrateIcons();
  refresh().then(()=>{const messages=$('#flash-messages');if(messages?.textContent.trim())notify(messages.textContent.trim());}).catch(err=>{main.innerHTML=empty('The workspace couldn’t open.',esc(err.message));const retry=document.createElement('button');retry.className='button';retry.textContent='Try again';retry.addEventListener('click',()=>location.reload());$('.empty-state',main).append(retry);});
})();
