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
  const activeAccounts = () => state.accounts.filter(a=>!a.archived);
  const status = row => `<span class="badge ${row.status === 'delivered' || row.status === 'ready' ? 'dark' : ''}">${esc(label(row.status))}</span>${row.overdue ? ' <span class="badge overdue">Overdue</span>' : ''}`;
  const button = (text, action, extras = '', primary = false, symbol = '') => `<button type="button" class="button ${primary ? 'primary' : ''}" data-action="${action}" ${extras}>${symbol ? icon(symbol) : ''}${text}</button>`;
  function notify(message){ const t=$('#toast'); t.textContent=message;t.classList.add('visible');clearTimeout(toastTimer);toastTimer=setTimeout(()=>t.classList.remove('visible'),5000); }
  function empty(title, copy, action='', text='', symbol='orders') { return `<div class="empty-state"><div class="empty-icon">${icon(symbol)}</div><h3>${title}</h3><p>${copy}</p>${action ? button(text,action,'',true,'plus') : ''}</div>`; }
  function heading(title,subtitle,actions=''){return `<div class="page-heading"><div><h1>${title}</h1></div><div class="heading-actions">${actions}</div></div>`;}
  const monthInput = () => `<input type="month" class="month-picker" value="${selectedMonth}" min="1900-01" max="9998-12" aria-label="Reporting month">`;
  const search = placeholder => `<div class="search-box">${icon('search')}<input type="search" data-filter="search" value="${esc(filters.search || '')}" placeholder="${placeholder}" aria-label="${placeholder}"></div>`;
  const filterSelect = (name, choices) => `<select data-filter="${name}" aria-label="Filter ${name}">${choices.map(([v,t])=>`<option value="${esc(v)}" ${filters[name]===v?'selected':''}>${esc(t)}</option>`).join('')}</select>`;
  function matches(row, names){const term=(filters.search||'').toLowerCase();return !term||names.some(n=>String(row[n]||'').toLowerCase().includes(term));}
  function stat(title,value,note,symbol){return `<div class="stat"><div class="stat-label">${title}${icon(symbol)}</div><div class="stat-value">${esc(value)}</div><div class="stat-note">${note}</div></div>`;}
  function transactionTable(rows, compact=false){
    if(!rows.length)return empty('No transactions','Record your first transaction.','new-transaction','Add transaction','transactions');
    return `<div class="table-wrap"><table><thead><tr><th>Transaction</th><th>Date</th><th>Account</th>${!compact?'<th>Category</th>':''}<th>Type</th><th class="numeric">Amount</th><th></th></tr></thead><tbody>${rows.map(t=>t.non_cash?`<tr><td><button class="table-title" data-action="view-opening" data-id="${esc(t.id)}">${esc(t.category)}</button><div class="secondary">${esc(t.number)} · ${esc(t.actor)}</div></td><td>${dateText(t.date)}</td><td>${esc(t.from_name)}</td>${!compact?'<td>Opening balance</td>':''}<td><span class="badge">Non-cash</span></td><td class="numeric">${money(t.amount)}</td><td></td></tr>`:`<tr><td><button class="table-title" data-action="view-transaction" data-id="${t.id}">${esc(t.category)}</button><div class="secondary">${t.number}${t.order_number?' · '+t.order_number:''}</div></td><td>${dateText(t.date)}</td><td><strong>${esc(t.kind==='receipt'?t.from_name:t.to_name)}</strong><div class="secondary">${esc(t.kind==='receipt'?t.to_name:t.from_name)}</div></td>${!compact?`<td>${esc(t.category)}</td>`:''}<td><span class="badge ${t.void?'outline':''}">${t.void?'Reversed':label(t.kind)}</span></td><td class="numeric ${t.void?'reversed':''}">${t.kind==='receipt'?'+':t.kind==='payment'?'−':''}${money(t.amount)}</td><td><button class="icon-button" aria-label="View ${t.number}" data-action="view-transaction" data-id="${t.id}">${icon('dots')}</button></td></tr>`).join('')}</tbody></table></div>`;
  }
  function ordersTable(rows){return orderUI.table(rows);}
  function cashChart(){
    const rows=state.summary.cash_flow, maximum=Math.max(...rows.flatMap(d=>[Number(d.receipts),Number(d.payments)]),1000);
    const top=Math.ceil(maximum/1000)*1000, x=i=>43+(i/(rows.length-1))*507, y=v=>157-(Number(v)/top)*140;
    const points=key=>rows.map((d,i)=>`${x(i).toFixed(1)},${y(d[key]).toFixed(1)}`).join(' ');
    const ticks=[0,.5,1].map(f=>`<line x1="43" x2="550" y1="${y(top*f)}" y2="${y(top*f)}" stroke="var(--line)" stroke-dasharray="3 4"/><text x="0" y="${y(top*f)+4}">${top*f>=1000?`${(top*f/1000).toFixed(top*f%1000?1:0)}k`:top*f}</text>`).join('');
    return `<div class="chart-wrap"><svg class="chart" viewBox="0 0 560 190" role="img" aria-label="Daily receipts and payments for ${monthText(selectedMonth)}"><defs><linearGradient id="chart-fill" x1="0" y1="0" x2="0" y2="1"><stop stop-color="var(--ink)" stop-opacity=".07"/><stop offset="1" stop-color="var(--ink)" stop-opacity="0"/></linearGradient></defs>${ticks}<polygon points="43,157 ${points('receipts')} 550,157" fill="url(#chart-fill)"/><polyline points="${points('payments')}" fill="none" stroke="var(--muted)" stroke-width="2" stroke-dasharray="5 4"/><polyline points="${points('receipts')}" fill="none" stroke="var(--ink)" stroke-width="2" stroke-linejoin="round"/>${[0,6,13,20,rows.length-1].map(i=>`<text x="${x(i)}" y="184" text-anchor="middle">${String(i+1).padStart(2,'0')}</text>`).join('')}</svg></div>`;
  }
  function dashboard(){
    const s=state.summary, bank=state.accounts.filter(a=>a.kind==='company'), recent=state.transactions.slice(0,5);
    const upcoming=state.orders.filter(o=>!['draft','delivered','cancelled'].includes(o.status)).sort((a,b)=>a.due_on.localeCompare(b.due_on)).slice(0,3);
    return heading('Dashboard','Here’s how things are looking at Flymen Clothing.',monthInput()+button('Add transaction','new-transaction','',true,'plus'))+
      `<section class="stats" aria-label="Financial overview">${stat('Available balance',money(s.balance),'Cash & bank','wallet')}${stat('Money in',money(s.receipts),monthText(selectedMonth),'receipt')}${stat('Money out',money(s.payments),monthText(selectedMonth),'transactions')}${stat('To collect',money(s.receivable),'Customer balances','accounts')}</section>
      <div class="dashboard-grid"><section class="panel"><div class="panel-head"><div><h2>Cash flow</h2></div><div class="chart-key"><span><b class="key-line"></b>In</span><span><b class="key-line grey"></b>Out</span></div></div><div class="panel-body">${cashChart()}<p class="chart-note">Net cash flow ${money(s.net)} · Internal transfers excluded</p></div></section>
      <section class="panel"><div class="panel-head"><h2>Accounts</h2><a class="text-link" href="#accounts">View all</a></div><div class="panel-body">${bank.slice(0,3).map(a=>`<div class="balance-row"><div class="balance-info"><div class="account-icon">${icon(a.name.toLowerCase().includes('cash')?'wallet':'accounts')}</div><div><button class="table-title" data-action="view-account" data-id="${a.id}">${esc(a.name)}</button><span>${a.archived?'In recycle bin':'Company account'}</span></div></div><strong>${money(a.balance)}</strong></div>`).join('')||'<p class="quiet-empty">Add your bank and cash accounts to get started.</p>'}<div class="account-summary"><span class="muted">Active orders</span><a href="#orders">${s.active_orders} orders</a></div></div></section></div>
      <section class="panel"><div class="panel-head"><div><h2>Transactions</h2></div><a href="#transactions" class="text-link">View all</a></div>${transactionTable(recent,true)}<div class="table-footer"><span>${state.transactions.length} total transactions</span><span>INR</span></div></section>
      ${upcoming.length?`<section class="panel" style="margin-top:25px"><div class="panel-head"><h2>Upcoming orders</h2><a href="#orders" class="text-link">View all</a></div>${ordersTable(upcoming)}</section>`:''}`;
  }
  function accountsPage(){const id=location.hash.split('/')[1];return id?accountUI.page(id):accountUI.list();}
  function transactionsPage(){
    const rows=[...state.transactions,...accountUI.openingRows()].sort((a,b)=>b.date.localeCompare(a.date)||String(b.id).localeCompare(String(a.id))).filter(t=>(!filters.kind||t.kind===filters.kind)&&(!filters.status|| (filters.status==='void'?t.void:!t.void))&&(!filters.from||t.date>=filters.from)&&(!filters.to||t.date<=filters.to)&&matches(t,['from_name','to_name','number','category','reference','order_number','actor']));
    return heading('Transactions','The daybook for everything coming in and going out.',`<a class="button" href="/export/transactions/">${icon('download')}Export all CSV</a>`+button('Add transaction','new-transaction','',true,'plus'))+
      `<div class="toolbar">${search('Search transactions…')}<div class="toolbar-group">${filterSelect('kind',[['','All types'],['receipt','Receipts'],['payment','Payments'],['transfer','Transfers'],['opening','Opening balances'],['balance_change','Balance corrections']])}${filterSelect('status',[['','All statuses'],['posted','Posted'],['void','Reversed']])}<input type="date" data-filter="from" value="${filters.from||''}" aria-label="From date"><input type="date" data-filter="to" value="${filters.to||''}" aria-label="To date"></div></div><section class="panel">${rows.length?transactionTable(rows):empty('No transactions','Adjust filters or add a transaction.','new-transaction','Add transaction','transactions')}<div class="table-footer"><span>${rows.length} transactions</span><span>INR · Reversed entries excluded</span></div></section>`;
  }
  function ordersPage(){const id=location.hash.split('/')[1];return id?orderUI.detail(id):orderUI.list();}
  function staffPage(){
    const rows=state.staff.filter(s=>!s.archived&&matches(s,['name','role','phone']));
    return heading('Staff','The team behind every piece of Flymen Clothing.',monthInput()+`<a class="button" href="/export/staff/?q=${encodeURIComponent(filters.search||'')}">${icon('download')}PDF</a><a class="button" href="/export/staff/?format=csv&q=${encodeURIComponent(filters.search||'')}">CSV</a>`+(state.profile.is_superuser?button('Add staff','new-staff','',true,'plus'):''))+
      `<div class="toolbar">${search('Search your team…')}</div>${rows.length?`<div class="cards">${rows.map(s=>`<article class="staff-card"><div class="staff-top"><div class="staff-avatar">${esc(initial(s.name))}</div><span class="badge">${s.archived?'In recycle bin':'Active'}</span></div><h2>${esc(s.name)}</h2><p>${esc(s.role)}</p><div class="staff-data"><div><small>Monthly salary</small>${money(s.salary)}</div><div><small>Paid · ${dateText(selectedMonth+'-01',{day:undefined,month:'short'})}</small>${money(s.paid)}</div></div><div class="staff-actions"><button class="text-link" data-action="view-account" data-id="${s.account}">View payments</button><button class="text-link" data-action="edit-staff" data-id="${s.id}" ${state.profile.is_superuser?'':'disabled'}>Manage staff</button></div></article>`).join('')}</div>`:`<section class="panel">${empty('No staff yet','Add your first team member.',state.profile.is_superuser?'new-staff':'','Add staff','staff')}</section>`}<p class="chart-note" style="margin-top:22px">Salary is a reference. Record payments separately.</p>`;
  }
  function calendarPage(){return planner.render();}
  function field(name,title,type='text',value='',extras=''){return `<div class="field ${type==='textarea'?'span-2':''}"><label for="field-${name}">${title}</label>${type==='textarea'?`<textarea id="field-${name}" name="${name}" ${extras}>${esc(value)}</textarea>`:`<input id="field-${name}" name="${name}" type="${type}" value="${esc(value)}" ${extras}>`}</div>`;}
  function select(name,title,choices,value='',required=true){return `<div class="field"><label for="field-${name}">${title}</label><select id="field-${name}" name="${name}" ${required?'required':''}>${choices.map(([v,t])=>`<option value="${esc(v)}" ${String(v)===String(value)?'selected':''}>${esc(t)}</option>`).join('')}</select></div>`;}
  function settingsPage(){
    const p=state.profile,pref=state.preferences;
    const choice=(key,values)=>`<div class="segmented" role="group" aria-label="${key==='theme'?'Theme':'Interface size'}">${values.map(v=>`<button type="button" data-action="appearance" data-key="${key}" data-value="${v}" aria-pressed="${pref[key]===v}">${label(v)}</button>`).join('')}</div>`;
    const activity=state.activity.slice(0,5),bin=state.recycle_bin.slice(0,3),eligible=state.recycle_bin.some(r=>r.can_delete);
    return heading('Settings','')+`<div class="settings-grid owner-settings"><div>
      <section class="settings-section"><div class="section-title"><h2>Appearance</h2></div><div class="preference-row"><span>Theme</span>${choice('theme',['light','dark'])}</div><div class="preference-row"><span>Size</span>${choice('interface_size',['small','standard','large'])}</div></section>
      <section class="settings-section"><div class="section-title"><h2>Your profile</h2><a class="text-link" href="#profile">View profile</a></div><div class="owner-identity"><span class="staff-avatar">${esc(initial(p.first_name||p.username))}</span><div><strong>${esc([p.first_name,p.last_name].filter(Boolean).join(' ')||p.username)}</strong><small>${p.is_superuser?'Superuser':'Owner'} · ${esc(p.username)}</small></div></div><div class="profile-actions">${button('Edit profile','edit-profile')}<a class="button" href="/password/">Change password</a></div></section>
      <section class="settings-section"><div class="section-title"><h2>Data & access</h2></div><a class="button" href="/export/backup/">${icon('download')}Download backup</a><form action="/logout/" method="post" class="settings-signout"><input type="hidden" name="csrfmiddlewaretoken" value="${csrf()}"><button class="text-link" type="submit">Sign out</button></form></section>
    </div><div>
      ${p.is_superuser?`<section class="settings-section"><div class="section-title"><h2>Owners</h2>${button('Add owner','new-owner','','', 'plus')}</div><div class="owner-list">${state.owners.map(o=>`<div class="owner-row"><div><strong>${esc([o.first_name,o.last_name].filter(Boolean).join(' ')||o.username)}${o.id===p.id?' <span class="muted">· You</span>':''}</strong><small>${o.is_superuser?'Superuser':'Owner'}${o.is_active?'':' · Disabled'}</small></div><button type="button" class="text-link" data-action="edit-owner" data-id="${o.id}" aria-label="Edit owner ${esc(o.username)}">Edit</button></div>`).join('')}</div></section>`:''}
      <section class="settings-section"><div class="section-title"><h2>Activity</h2>${state.activity_count?`<button type="button" class="text-link" data-action="clear-activity">Clear all</button>`:''}</div><div class="activity-scroll">${activity.map(a=>`<div class="activity-item"><div><p>${esc(a.description)}</p><small>${esc(a.actor)} · ${new Date(a.created_at).toLocaleDateString('en-IN',{timeZone:'Asia/Kolkata',day:'2-digit',month:'short'})}</small></div><button type="button" class="icon-button" data-action="delete-activity" data-id="${a.id}" aria-label="Delete activity">${icon('trash')}</button></div>`).join('')||'<p class="quiet-empty">No activity.</p>'}</div>${state.activity_count?'<a class="text-link section-more" href="#activity">View all</a>':''}</section>
      <section class="settings-section"><div class="section-title"><h2>Recycle bin</h2>${eligible?'<button type="button" class="text-link" data-action="empty-bin">Empty bin</button>':''}</div>${bin.map(r=>`<div class="bin-item"><div class="bin-info"><strong>${esc(r.name)}</strong><small>${label(r.kind)} · ${esc(r.deleted_by||'Earlier record')}</small></div><button type="button" class="text-link" data-action="restore" data-collection="${r.kind}" data-id="${r.id}">Restore</button></div>`).join('')||'<p class="quiet-empty">Bin is empty.</p>'}<a class="text-link section-more" href="#recycle-bin">Open bin${state.recycle_bin.length?' · '+state.recycle_bin.length:''}</a></section>
    </div></div>`;
  }
  function profilePage(){
    const p=state.profile,name=[p.first_name,p.last_name].filter(Boolean).join(' ')||p.username;
    return heading('Profile','',`<a class="text-link" href="#settings">Settings</a>`)+`<section class="panel profile-card"><div class="profile-heading"><span class="staff-avatar">${esc(initial(name))}</span><div><h2>${esc(name)}</h2><p class="muted">${p.is_superuser?'Superuser':'Owner'}</p></div></div><dl class="profile-details"><div><dt>Username</dt><dd>${esc(p.username)}</dd></div><div><dt>Email</dt><dd>${esc(p.email||'—')}</dd></div><div><dt>Joined</dt><dd>${dateText(p.joined,{year:'numeric'})}</dd></div></dl><div class="profile-actions">${button('Edit profile','edit-profile')}<a class="button" href="/password/">Change password</a></div></section>`;
  }
  function activityPage(){
    const count=state.activity_count;
    return heading('Activity','',`<a class="text-link" href="#settings">Settings</a>`+(count?button('Clear all','clear-activity') : ''))+`<section class="panel settings-records">${state.activity.length?`<div class="activity-list">${state.activity.map(a=>`<div class="activity-item"><div><p>${esc(a.description)}</p><small>${esc(a.actor)} · ${new Date(a.created_at).toLocaleString('en-IN',{timeZone:'Asia/Kolkata',day:'2-digit',month:'short',hour:'2-digit',minute:'2-digit'})}</small></div><button class="icon-button" data-action="delete-activity" data-id="${a.id}" aria-label="Delete activity">${icon('trash')}</button></div>`).join('')}</div><div class="table-footer"><span>${count>100?'Latest 100 of ':''}${count} entries</span></div>`:empty('No activity','')}</section>`;
  }
  function recyclePage(){
    const rows=state.recycle_bin,eligible=rows.filter(r=>r.can_delete).length;
    return heading('Recycle bin','',`<a class="text-link" href="#settings">Settings</a>`+(eligible?button('Empty bin','empty-bin') : ''))+`<section class="panel settings-records">${rows.length?`<div class="bin-list">${rows.map(r=>`<div class="bin-item"><div class="bin-info"><strong>${esc(r.name)}</strong><small>${label(r.kind)}${r.scope?' · '+label(r.scope):''} · Deleted by ${esc(r.deleted_by||'Earlier record')}${r.reason?' · '+esc(r.reason):''}</small></div><div class="bin-actions">${button('Restore','restore',`data-collection="${r.kind}" data-id="${r.id}"`)}<button type="button" class="icon-button" data-action="delete-record" data-collection="${r.kind}" data-id="${r.id}" aria-label="Permanently delete ${esc(r.name)}" ${r.can_delete?'':'disabled'} title="${esc(r.reason||'Delete permanently')}">${icon('trash')}</button></div></div>`).join('')}</div>`:empty('Bin is empty','','','','trash')}</section>`;
  }
  const accountUI=window.createFlymenAccounts({state:()=>state,filters:()=>filters,render,esc,icon,button,heading,field,select,formModal,modal,save,confirmAction,money,dateText,search,filterSelect,matches,notify});
  const orderUI=window.createFlymenOrders({staff:false,state:()=>state,filters:()=>filters,render,refresh,csrf,notify,esc,icon,button,heading,field,select,formModal,modal,save,confirmAction,dateText,money,search,filterSelect,matches});
  const planner=window.createFlymenPlanning({staff:false,state:()=>state,month:()=>selectedMonth,day:()=>selectedDay,refresh,renderRoot:render,esc,icon,button,heading,dateText,monthText,field,select,formModal,modal,confirmAction,save});
  const pages={dashboard,accounts:accountsPage,transactions:transactionsPage,orders:ordersPage,staff:staffPage,calendar:calendarPage,settings:settingsPage,profile:profilePage,activity:activityPage,'recycle-bin':recyclePage};
  function render(){
    const page=(location.hash.slice(1)||'dashboard').split('/')[0];currentPage=pages[page]?page:'dashboard';
    applyAppearance(state.preferences);
    main.innerHTML=pages[currentPage]();
    accountUI.mount();
    $$('[data-page]').forEach(a=>{a.classList.toggle('active',a.dataset.page===(['profile','activity','recycle-bin'].includes(currentPage)?'settings':currentPage));if(a.dataset.page===(['profile','activity','recycle-bin'].includes(currentPage)?'settings':currentPage))a.setAttribute('aria-current','page');else a.removeAttribute('aria-current');});
    $('#breadcrumb-page').textContent=currentPage==='dashboard'?'Overview':label(currentPage.replaceAll('-',' '));
    $('#order-count').textContent=state.summary.active_orders;
    document.title=`${label(currentPage.replaceAll('-',' '))} · Flymen Clothing`;
    $('#save-status').textContent='Saved · INR';
    const p=state.profile;$('#profile-name').textContent=p.first_name||p.username;$('#profile-avatar').textContent=initial(p.first_name||p.username);
    hydrateIcons();
  }
  async function refresh(onlyChanged=false){
    const requestedMonth=selectedMonth;
    const response=await fetch(`/api/state/?month=${encodeURIComponent(selectedMonth)}`,{headers:{Accept:'application/json'}});
    if(response.status===401){location.href='/login/';return;}
    const body=await response.json();if(!response.ok)throw new Error(body.error||'Could not load the workspace.');if(requestedMonth!==selectedMonth||state&&body.revision<state.revision)return;if(!onlyChanged||!state||body.revision!==state.revision){state=body;render();}
  }
  async function save(action,data,requestId=crypto.randomUUID()){
    const response=await fetch('/api/action/',{method:'POST',headers:{'Content-Type':'application/json','X-CSRFToken':csrf()},body:JSON.stringify({action,data,revision:state.revision,month:selectedMonth,request_id:requestId})});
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
  function accountForm(id){accountUI.form(id);}
  function orderForm(id){orderUI.form(id);}
  function staffForm(id){
    if(!state.profile.is_superuser){notify('Only a superuser can manage staff.');return;}
    const s=id?find('staff',id):{};
    formModal(s.id?'Manage '+s.name:'Add staff','staff.save',field('name','Full name','text',s.name,'required maxlength="120"')+field('role','Role','text',s.role,'required maxlength="100"')+field('phone','Phone','tel',s.phone,'maxlength="30"')+field('email','Email','email',s.email)+field('joined_on','Joining date','date',s.joined_on||state.today,'required')+field('salary','Monthly salary (₹)','number',s.salary||'0.00','required min="0" step="0.01"')+field('username','Username','text',s.username,`${s.has_login||!s.id?'required ':''}maxlength="150" autocomplete="off"`)+select('access','Login access',[['active','Active'],['disabled','Disabled']],s.login_enabled===false?'disabled':'active')+field('new_password',s.has_login?'New password (optional)':'Password','password','',`${!s.id?'required ':''}autocomplete="new-password" maxlength="256"`)+field('password_confirm','Confirm password','password','',`${!s.id?'required ':''}autocomplete="new-password" maxlength="256"`)+field('notes','Admin notes','textarea',s.notes,'maxlength="2000"'),s,'Creates a staff account and login. Staff see only their payments and assigned orders.');
    if(s.id)$('.form-actions',$('#record-form')).insertAdjacentHTML('afterbegin',`<a class="button" href="/export/staff/?id=${s.id}">Export PDF</a><button type="button" class="button" data-action="trash-staff" data-id="${s.id}">Move to bin</button>`);
  }
  function eventForm(id){planner.eventForm(id);}
  function transactionForm(preset={}){
    if(activeAccounts().length<2){modal('Add your accounts first',empty('Every transaction connects two accounts.','Add your company bank or cash account and a customer, supplier or staff account.','new-account','Add account','accounts'));return;}
    const orders=state.orders.filter(o=>!['draft','cancelled'].includes(o.status));
    formModal('Add transaction','transaction.save',select('kind','Transaction type',[['receipt','Receipt · money in'],['payment','Payment · money out'],['transfer','Transfer · between company accounts']],preset.kind||'receipt')+field('date','Date','date',state.today,'required')+select('from_account','From account',[['','Select account']])+select('to_account','To account',[['','Select account']])+field('amount','Amount (₹)','number','','required min="0.01" step="0.01" placeholder="0.00"')+field('category','Category','text',preset.category||'General','required maxlength="80" list="category-list"')+select('order','Link to an order',[['','No linked order'],...orders.map(o=>[o.id,`${o.number} · ${o.title}`])],preset.order||'',false)+field('reference','Reference / UTR','text','','maxlength="120"')+field('notes','Notes','textarea','','maxlength="2000"')+'<datalist id="category-list">'+['Customer payment','Fabric','Trims & accessories','Stitching','Salary','Rent','Utilities','Transport','General'].map(c=>`<option value="${c}">`).join('')+'</datalist>',{},'Receipt: money in. Payment: money out. Transfer: between company accounts.');
    const form=$('#record-form');
    const update=()=>{const kind=form.elements.kind.value;const source=activeAccounts().filter(a=>kind==='receipt'?a.kind!=='company':a.kind==='company');const target=activeAccounts().filter(a=>kind==='payment'?a.kind!=='company':a.kind==='company');for(const [name,rows] of [['from_account',source],['to_account',target]]){const el=form.elements[name],value=el.value||preset[name]||'';el.innerHTML='<option value="">Select account</option>'+rows.map(a=>`<option value="${a.id}" ${String(a.id)===String(value)?'selected':''}>${esc(a.name)}</option>`).join('');}const orderEl=form.elements.order;orderEl.disabled=kind==='transfer';if(kind==='transfer')orderEl.value='';if(orderEl.value&&kind==='receipt'){const o=find('orders',orderEl.value);form.elements.from_account.value=o.customer;} };
    update();form.elements.kind.addEventListener('change',update);form.elements.order.addEventListener('change',update);
  }
  function viewAccount(id){location.hash='accounts/'+id;}
  function viewOrder(id){location.hash='orders/'+id;}
  function viewTransaction(id){const t=find('transactions',id);modal(t.number,`<div class="detail-stats"><div><small>${label(t.kind)}</small><strong>${money(t.amount)}</strong></div><div><small>Date</small><strong>${dateText(t.date)}</strong></div><div><small>Status</small><strong>${t.void?'Reversed':'Posted'}</strong></div></div><div class="setting-row"><span>From</span><strong>${esc(t.from_name)}</strong></div><div class="setting-row"><span>To</span><strong>${esc(t.to_name)}</strong></div><div class="setting-row"><span>Category</span><span>${esc(t.category)}</span></div>${t.reference?`<div class="setting-row"><span>Reference</span><span>${esc(t.reference)}</span></div>`:''}${t.order_number?`<div class="setting-row"><span>Order</span><span>${t.order_number}</span></div>`:''}${t.notes?`<p class="detail-note" style="margin-top:20px">${esc(t.notes)}</p>`:''}${t.void?`<p class="form-hint" style="margin-top:22px">Reversal reason: ${esc(t.void_reason)}</p>`:`<div class="form-actions">${button('Reverse transaction','reverse-transaction',`data-id="${t.id}"`)}</div>`}`,'Transaction details');}
  function reverseTransaction(id){const t=find('transactions',id);formModal('Reverse '+t.number,'transaction.void',field('reason','Reason for reversal','textarea','','required minlength="3" maxlength="240"'),t,'Reverses balance effects. The original entry stays in your daybook.');}
  function profileForm(){
    const p=state.profile;
    formModal('Edit profile','profile.save',field('first_name','First name','text',p.first_name,'maxlength="150" autocomplete="given-name"')+field('last_name','Last name','text',p.last_name,'maxlength="150" autocomplete="family-name"')+field('username','Username','text',p.username,'required maxlength="150" autocomplete="username"')+field('email','Email','email',p.email,'autocomplete="email"')+field('current_password','Current password','password','','autocomplete="current-password"'));
    const form=$('#record-form'),password=form.elements.current_password;
    password.closest('.field').classList.add('hidden');
    form.elements.username.addEventListener('input',()=>{const changed=form.elements.username.value!==p.username;password.closest('.field').classList.toggle('hidden',!changed);password.required=changed;});
  }
  function ownerForm(id){
    const o=id?state.owners.find(o=>o.id===Number(id)):{},self=o.id===state.profile.id;
    formModal(o.id?'Edit owner':'Add owner','owner.save',field('first_name','First name','text',o.first_name,'maxlength="150"')+field('last_name','Last name','text',o.last_name,'maxlength="150"')+field('username','Username','text',o.username,'required maxlength="150" autocomplete="off"')+field('email','Email','email',o.email)+select('role','Role',[['owner','Owner'],['superuser','Superuser']],o.is_superuser?'superuser':'owner')+select('access','Access',self?[['active','Active']]:[['active','Active'],['disabled','Disabled']],o.is_active===false?'disabled':'active')+(self?field('current_password','Current password','password','','autocomplete="current-password"'):field('new_password',o.id?'New password (optional)':'Password','password','',`${o.id?'':'required '}autocomplete="new-password" maxlength="256"`)+field('password_confirm','Confirm password','password','',`${o.id?'':'required '}autocomplete="new-password" maxlength="256"`)),o,'Superusers can manage owners. All owners share this workspace.');
    const form=$('#record-form');
    if(self){const pw=form.elements.current_password;pw.closest('.field').classList.add('hidden');form.elements.username.addEventListener('input',()=>{const changed=form.elements.username.value!==o.username;pw.closest('.field').classList.toggle('hidden',!changed);pw.required=changed;});}
    if(o.id&&!self)$('.form-actions',form).insertAdjacentHTML('afterbegin',`<button type="button" class="button danger" data-action="delete-owner" data-id="${o.id}">Remove owner</button>`);
  }
  function applyAppearance(values){
    document.documentElement.dataset.theme=values.theme;
    document.documentElement.dataset.size=values.interface_size;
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
    if(accountUI.actions[action]){try{await accountUI.actions[action](target);}catch(err){notify(err.message);}return;}
    if(orderUI.actions[action]){try{await orderUI.actions[action](target);}catch(err){notify(err.message);}return;}
    if(planner.actions[action]){try{await planner.actions[action](target);}catch(err){notify(err.message);}return;}
    try{
      const actions={
        'close-dialog':()=>dialog.close(),'new-account':()=>accountForm(),'edit-account':()=>accountForm(id),'view-account':()=>viewAccount(id),
        'new-order':()=>orderForm(),'edit-order':()=>orderForm(id),'view-order':()=>viewOrder(id),
        'new-staff':()=>staffForm(),'edit-staff':()=>staffForm(id),
        'new-event':()=>eventForm(),'edit-event':()=>eventForm(id),
        'delete-event':()=>{const event=find('events',id);confirmAction('Delete event?',`Move “${event.title}” to the Recycle bin? You can restore it later.`,'event.trash',{id},'Delete event');},
        'export-calendar':()=>exportCalendar(target),
        'new-transaction':()=>transactionForm(),'view-transaction':()=>viewTransaction(id),'reverse-transaction':()=>reverseTransaction(id),
        'order-receipt':()=>transactionForm({kind:'receipt',order:id,category:'Customer payment'}),
        'order-payment':()=>transactionForm({kind:'payment',order:id,category:'Production'}),
        'account-transaction':()=>{const a=find('accounts',id);transactionForm(a.kind==='customer'?{kind:'receipt',from_account:a.id}:{kind:'payment',...(a.kind==='company'?{from_account:a.id}:{to_account:a.id}),category:a.kind==='staff'?'Salary':'General'});},
        'select-day':()=>{selectedDay=target.dataset.date;$$('.calendar-cell').forEach(cell=>cell.classList.toggle('selected',cell.dataset.date===selectedDay));},
        'month-prev':()=>changeMonth(-1),'month-next':()=>changeMonth(1),
        'calendar-today':async()=>{selectedMonth=state.today.slice(0,7);selectedDay=state.today;await refresh();},
        'complete-event':()=>save('event.complete',{id}),
        'restore':()=>save(target.dataset.collection+'.restore',{id}),
        'edit-profile':()=>profileForm(),
        'appearance':()=>setAppearance(target.dataset.key,target.dataset.value),
        'new-owner':()=>ownerForm(),
        'edit-owner':()=>ownerForm(id),
        'delete-owner':()=>{const owner=state.owners.find(o=>o.id===Number(id));confirmAction('Remove owner?',`Remove ${owner.username}’s login. Their business records stay in the workspace.`,'owner.delete',{id},'Remove owner');},
        'clear-activity':()=>confirmAction('Clear activity?','Delete all activity entries. Financial records stay unchanged.','activity.clear',{},'Clear all'),
        'delete-activity':()=>confirmAction('Delete activity?','Remove this activity entry.','activity.delete',{id}),
        'delete-record':()=>{const item=state.recycle_bin.find(r=>r.kind===target.dataset.collection&&r.id===Number(id));confirmAction('Delete permanently?',item.name+' will be permanently deleted.',item.kind+'.delete',{id});},
        'empty-bin':()=>{const count=state.recycle_bin.filter(r=>r.can_delete).length;confirmAction('Empty recycle bin?',`Permanently delete ${count} records. Items with financial history or balances stay in the bin.`,'bin.empty',{},'Empty bin');},
      };
      if(action.startsWith('trash-')){const kind=action.slice(6);confirmAction('Move to recycle bin?','You can restore this record from Settings.',kind+'.trash',{id},'Move to bin');}
      else if(actions[action])await actions[action]();
    }catch(err){notify(err.message);}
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
  async function refreshSharedPlanning(){if(calendarRefreshBusy||!state||currentPage!=='calendar'||dialog.open||document.hidden)return;calendarRefreshBusy=true;try{await refresh(true);}catch(err){$('#save-status').textContent='Refresh to reconnect';}finally{calendarRefreshBusy=false;}}
  window.addEventListener('focus',refreshSharedPlanning);
  document.addEventListener('visibilitychange',()=>{if(!document.hidden)refreshSharedPlanning();});
  setInterval(refreshSharedPlanning,15000);
  hydrateIcons();
  refresh().then(()=>{const messages=$('#flash-messages');if(messages?.textContent.trim())notify(messages.textContent.trim());}).catch(err=>{main.innerHTML=empty('The workspace couldn’t open.',esc(err.message));const retry=document.createElement('button');retry.className='button';retry.textContent='Try again';retry.addEventListener('click',()=>location.reload());$('.empty-state',main).append(retry);});
})();
