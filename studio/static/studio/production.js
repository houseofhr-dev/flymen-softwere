/* Shared production workbench. Money and quantities are validated on the server. */
window.createFlymenProduction = function(h) {
  'use strict';
  const {esc, button, field, select, modal, formModal, save, money, dateText, notify} = h;
  const order = id => h.state().orders.find(o => o.id === Number(id));
  const sign = n => (n > 0 ? '+' : '') + n;
  const attrs = (o, s) => `data-order="${o.id}"${s ? ` data-id="${s.id}"` : ''}`;
  const canWork = o => !['draft', 'cancelled', 'delivered'].includes(o.status);
  let pickers = [];
  const closePickers = () => { pickers.forEach(p => p.destroy()); pickers = []; };
  document.querySelector('#dialog').addEventListener('close', closePickers);

  function deadline(o) {
    if (['delivered', 'cancelled'].includes(o.status)) return o.status === 'delivered' ? 'Delivered' : 'Cancelled';
    const days = o.production?.days_left ?? 0;
    return days > 0 ? `${days} day${days === 1 ? '' : 's'} left` : days < 0 ? `${-days} day${days === -1 ? '' : 's'} overdue` : 'Due today';
  }

  function summary(o, cover) {
    const p=o.production, change=p.final-p.expected;
    const finishTone=o.status==='delivered'?'success':o.status==='cancelled'?'danger':p.days_left<0?'danger':p.days_left<=3?'warning':'info';
    const hasExpenses=Number(p.expense_total)>0;
    const cashShare=hasExpenses?Number(p.cash_total)/Number(p.expense_total)*100:0;
    return `<section class="production-summary order-dashboard" aria-label="Order overview">
      <section class="panel order-facts">
        <div class="order-info">
          ${cover}
          <dl class="order-fact-grid">
            <div><dt>Customer</dt><dd>${esc(o.customer_name)}</dd></div>
            <div><dt>Follow-up</dt><dd>${esc(o.assigned_names?.join(', ')||'Not assigned')}</dd></div>
            <div><dt>Created</dt><dd>${dateText(o.placed_on,{year:'numeric'})}</dd></div>
            <div><dt>Expected finish</dt><dd>${dateText(o.due_on,{year:'numeric'})} <span class="tone-${finishTone}">${deadline(o)}</span></dd></div>
          </dl>
        </div>
        ${o.notes?`<p class="order-notes">${esc(o.notes)}</p>`:''}
        <div class="order-output">
          <div class="order-progress">
            <div><span>${p.done_count} of ${p.stage_count} stages complete</span><strong>${p.progress}%</strong></div>
            <progress value="${p.done_count}" max="${p.stage_count||1}" aria-label="Completed stages"></progress>
          </div>
          <div class="order-pieces"><span>Expected pieces <strong>${p.expected}</strong></span><span>Current pieces <strong>${p.final}</strong>${change?`<small class="tone-${change>0?'success':'danger'}">${sign(change)}</small>`:''}</span></div>
        </div>
      </section>
      <section class="panel order-expenses" aria-label="Order expenses">
        <div><h2>Total expenses</h2><strong class="expense-amount">${money(p.expense_total)}</strong></div>
        <div class="expense-split${hasExpenses?' has-expenses':''}" aria-hidden="true"><div style="width:${cashShare}%"></div></div>
        <dl>
          <div><dt>Cash</dt><dd>${money(p.cash_total)}</dd></div>
          <div><dt>Credit</dt><dd>${money(p.credit_total)}</dd></div>
        </dl>
      </section>
    </section>`;
  }

  function cuttingPanel(o) {
    const p=o.production;
    return `<div class="production-section"><div class="production-section-head"><div><h3>Cutting book</h3><p class="record-by">${p.books.length} products · ${p.expected} expected pieces</p></div><a class="button primary" href="#orders/${o.id}/cutting">Open cutting book</a></div></div>`;
  }

  function expensesTable(o, stageId=null) {
    const rows = o.production.expenses.filter(e=>stageId===null || e.stage===stageId);
    if (!rows.length) return '<p class="quiet-empty">No expenses yet.</p>';
    return `<div class="table-wrap"><table class="production-expenses stage-expense-list"><thead><tr><th>Expense</th><th>Stage / type</th><th class="numeric">Amount</th><th></th></tr></thead><tbody>${rows.map(e=>`<tr class="${e.void?'reversed':''}"><td><strong>${esc(e.to_name)}</strong><small>${dateText(e.date)}${e.from_name?' · '+esc(e.from_name):''}</small><p>${esc(e.notes)}</p><small>${esc(e.actor)}${e.void?' · Reversed: '+esc(e.void_reason):''}</small></td><td>${esc(e.stage_name)}<small>${e.kind==='travel'?'Travel':'Other'} · <span class="${e.payment_mode==='credit'?'tone-warning':'tone-info'}">${e.payment_mode==='credit'?'Credit':'Cash'}</span>${!h.staff&&!e.include_in_cost?' · Excluded from cost':''}</small></td><td class="numeric">${money(e.amount)}</td><td>${!e.void && e.stage && canWork(o) && !h.staff ? button('Reverse','reverse-stage-expense',attrs(o,e)) : ''}</td></tr>`).join('')}</tbody></table></div>`;
  }

  function rateText(rate) {
    return '₹'+esc(String(rate).replace(/(\.\d\d)00$/, '$1'));
  }

  function pricingTable(lines, showCosts=false) {
    return `<div class="table-wrap"><table class="costing-table"><thead><tr><th>Product</th><th class="numeric">Pieces</th><th class="numeric">Selling / pc</th><th class="numeric">Amount</th></tr></thead>
      <tbody>${lines.map(l=>`<tr><td><strong>${esc(l.name)}</strong>${showCosts&&l.cost?`<small>Cost ${money(l.cost)}${l.final?' · '+rateText(l.unit_cost)+'/pc':''} · Commission ${money(l.commission_total)}</small>`:''}</td><td class="numeric">${l.final}</td><td class="numeric">${rateText(l.rate)}</td><td class="numeric">${money(l.amount)}</td></tr>`).join('')}</tbody></table></div>`;
  }

  const priceButton = o => canWork(o) && !o.production.bill
    ? button('Edit price','edit-price',attrs(o),false,'edit') : '';

  function priceNote(price) {
    if(price.manual_rate===null) return '';
    return `<div class="price-override"><span class="badge tone-info">Manual price</span>
      <span>Calculated ${rateText(price.calculated_rate)} / pc</span>
      <span>Bill adjustment <strong>${Number(price.price_adjustment)>0?'+':''}${money(price.price_adjustment)}</strong></span></div>`;
  }

  function costingPanel(o) {
    const p=o.production, price=p.pricing, locked=!!p.bill||!canWork(o);
    const shown=p.bill||price;
    return `<div class="production-section">
      <div class="production-section-head"><h3>Order expenses</h3><strong>${money(p.expense_total)}</strong></div>${costSelection(o)}
      <div class="production-section-head price-heading"><div><h3>${p.bill?'Applied prices':'Selling price'}</h3>
        <p class="record-by">${p.bill?'Prices are fixed on the issued bill.':price.manual_rate!==null?'Manual price applies to every final piece.':'Selected expenses, profit and commission divided by all final pieces.'}</p></div>
        ${locked?'':`<div class="heading-actions">${button('Profit & commission','edit-costing',attrs(o))}${priceButton(o)}</div>`}</div>
      ${!p.bill?`<div class="order-rate-totals">
        <span>Expenses <strong>${money(price.expense_total)}</strong></span><span>Profit / additions <strong>${money(price.extras_total)}</strong></span>
        <span>Commission <strong>${money(price.commission_total)}</strong></span><span>Final pieces <strong>${p.final}</strong></span>
        <span>Price per piece <strong>${p.final?rateText(price.rate):'—'}</strong></span></div>`:''}
      ${!p.bill?priceNote(price):''}
      ${shown.lines.length?pricingTable(shown.lines,true):''}
      ${!p.bill&&price.errors.length?`<p class="form-hint">${esc(price.errors.join(' '))}</p>`:''}
      <div class="production-total"><span>${p.bill||price.manual_rate!==null?'Bill total':'Calculated bill'}</span><strong>${money(shown.total)}</strong></div>
    </div>`;
  }

  function billingPanel(o) {
    const price = o.production.pricing;
    return `<div class="production-section">
      <div class="production-section-head"><h3>Bill preview</h3><div class="heading-actions">${canWork(o)?priceButton(o)+button('Apply bill','apply-bill',attrs(o),true):''}</div></div>
      ${priceNote(price)}${pricingTable(price.lines)}
      <div class="production-total"><span>Bill total</span><strong>${money(price.total)}</strong></div>
      <p class="record-by">Applying the bill closes production and posts the customer charge and staff commission.</p>
      ${price.errors.length?`<p class="form-hint">${esc(price.errors.join(' '))}</p>`:''}
      ${o.production.bill_history.length?`<details class="bill-history"><summary>Previous bills</summary>${o.production.bill_history.map(v=>`<p><a href="/export/bills/${v.id}/">${esc(v.number)}</a> · Reversed by ${esc(v.actor)} · ${esc(v.void_reason)}</p>`).join('')}</details>`:''}
    </div>`;
  }

  function report(o) {
    const p=o.production,b=p.bill, pending=b&&Number(b.pending)>0;
    const date=d=>dateText(d,{year:'numeric'});
    const metric=(name,value,tone='')=>`<div><small>${name}</small><strong class="${tone}">${value}</strong></div>`;
    const row=(title,value)=>`<div><dt>${title}</dt><dd>${value}</dd></div>`;
    const header=`<header class="order-top">
      <div class="order-identity"><div class="order-path"><a href="#orders">${h.icon('prev')}Orders</a><span>${esc(o.number)}</span></div>
        <div class="order-title"><h1>${esc(o.title)}</h1><span class="badge ${pending?b.overdue_days?'tone-danger':'tone-warning':'tone-success'}">${esc(o.stage_name)}</span></div>
        <p class="record-by">${esc(o.customer_name)} · ${esc(o.assigned_names.join(', ')||'Unassigned')}</p>
      </div>
      <div class="heading-actions">
        ${h.staff?(p.books.length?`<a class="button" href="/export/orders/${o.id}/cutting/">Production PDF</a>`:''):`
          <a class="button" href="/export/bills/${b.id}/">Download bill</a>
          <a class="button" href="/export/orders/${o.id}/report/">${h.icon('download')}Export report</a>
          ${pending&&!b.closed?button('Record receipt','production-receipt',attrs(o),true,'plus'):''}`}
      </div>
    </header>`;
    if(h.staff)return `<div class="order-detail order-report">${header}
      <section class="panel"><div class="panel-head"><h2>Production summary</h2></div>
        <div class="report-metrics">${metric('Expected pieces',p.books.length?p.expected:o.quantity)}${metric('Final pieces',p.books.length?p.final:o.quantity)}${metric('Change',sign(p.final-p.expected))}</div>
      </section>
      <section class="panel"><div class="panel-head"><h2>Finished products</h2></div>
        <dl class="report-lines">${p.books.map(book=>row(esc(book.name),book.final+' pcs')).join('')||row(esc(o.title),o.quantity+' pcs')}</dl>
      </section></div>`;
    const age=pending?b.age_days+' day'+(b.age_days===1?'':'s'):b.paid_on?date(b.paid_on):money(b.write_off);
    const expenses=p.expenses.filter(e=>!e.void);
    return `<div class="order-detail order-report">${header}
      <section class="panel">
        <div class="panel-head"><h2>${esc(b.number)} · ${date(b.date)}</h2>
          <div class="report-due">${b.due_on?'Due '+date(b.due_on):''}
            ${b.overdue_days?`<span class="tone-danger">${b.overdue_days} day${b.overdue_days===1?'':'s'} overdue</span>`:''}
          </div>
        </div>
        <div class="bill-summary report-metrics">
          ${metric('Billed',money(b.total))}${metric('Received',money(b.received),'tone-success')}
          ${metric('Balance due',money(b.pending),pending?'tone-danger':'')}
          ${metric(pending?'Pending for':b.paid_on?'Paid on':'Written off',age)}
        </div>
      </section>
      <div class="report-grid">
        <div class="report-stack">
          <section class="panel"><div class="panel-head"><h2>Products</h2><span>${b.quantity} pieces</span></div>
            ${pricingTable(b.lines)}</section>
          <section class="panel"><div class="panel-head"><h2>Receipts <small>${b.receipts.length}</small></h2></div>
            ${b.receipts.map(r=>`<a class="report-entry" href="#transactions/${r.id}"><span>${esc(r.account)}<small>${date(r.date)} · ${esc(r.number)} · ${esc(r.actor)}</small></span><strong class="tone-success">${money(r.amount)}</strong></a>`).join('')||'<p class="quiet-empty">No receipts yet.</p>'}
          </section>
          <section class="panel"><div class="panel-head"><h2>Expenses <small>${expenses.length}</small></h2></div>
            ${expenses.map(e=>`<a class="report-entry" href="#transactions/${e.id}"><span>${esc(e.to_name)}<small>${date(e.date)} · ${esc(e.number)} · ${e.payment_mode==='credit'?'Credit':'Cash'}</small></span><strong>${money(e.amount)}</strong></a>`).join('')||'<p class="quiet-empty">No expenses recorded.</p>'}
          </section>
        </div>
        <div class="report-stack">
          <section class="panel"><div class="panel-head"><h2>Cost summary</h2></div>
            <dl class="report-lines">${row('Cash expenses',money(p.cash_total))}${row('Credit expenses',money(p.credit_total))}
              ${row('Total expenses',money(p.expense_total))}${row('Included at billing',money(b.costed))}${row('Staff commission',money(b.commission))}
            </dl>
          </section>
          <section class="panel"><div class="panel-head"><h2>Order details</h2></div>
            <dl class="report-lines">${row('Ordered',date(o.placed_on))}${row('Expected pieces',p.books.length?p.expected:b.quantity)}${row('Final pieces',b.quantity)}${row('Billed by',esc(b.actor))}
            </dl>
            <div class="report-actions">
              ${b.closed||pending?`<a class="button" href="#transactions/close/${b.id}">${b.closed?'Reopen bill':'Close bill'}</a>`:''}
              ${!b.closed&&!b.receipts.length?button('Reverse bill','reverse-bill',attrs(o,b)):''}
              ${b.fully_paid?button('Delete order','delete-order',`data-id="${o.id}"`,false,'trash'):''}
            </div>
          </section>
        </div>
      </div></div>`;
  }

  function stage(o, s) {
    if (h.staff && ['costing','billing'].includes(s?.code)) return '';
    if (!s) return '<p class="quiet-empty">Add a stage to begin.</p>';
    const p = o.production, q = p.stage_quantities[s.id] || {before:0,change:0,after:0};
    const changes = p.changes.filter(c=>c.stage===s.id), work = canWork(o);
    const header = `<div class="stage-title"><div><h3>${s.position}. ${esc(s.name)}</h3><p>${s.state==='active'?'In progress':s.state==='done'?'Complete':'Pending'}</p></div><div class="heading-actions">${work?button('Update','production-stage-edit',attrs(o,s)) + (o.stages.length>1?button('Transfer','production-transfer',attrs(o,s)):'') + (!h.staff?button('Move','production-stage-move',attrs(o,s))+button('Remove','remove-order-stage',attrs(o,s)):''):''}</div></div>
      ${s.notes?`<p class="order-notes">${esc(s.notes)}</p>`:''}
      `;
    const updated=s.updated_by?`<p class="record-by">Updated by ${esc(s.updated_by)}</p>`:'';
    if(s.code==='costing')return header+costingPanel(o)+updated;
    if(s.code==='billing')return header+billingPanel(o)+updated;
    return header+`${s.code==='cutting'?cuttingPanel(o):''}
      <div class="production-section"><div class="production-section-head"><h3>Quantity</h3>${work&&!p.quantities_locked&&p.books.length?button('Adjust pieces','adjust-quantity',attrs(o,s)):''}</div>
        <div class="quantity-comparison"><span>In <strong>${q.before}</strong></span><span>Change <strong>${sign(q.change)}</strong></span><span>Out <strong>${q.after}</strong></span><small>${p.expected} originally expected</small></div>
        ${changes.length?`<div class="quantity-history">${changes.map(c=>`<div class="${c.void?'reversed':''}"><div><strong>${sign(c.delta)} · ${esc(p.books.find(b=>b.id===c.book)?.name||'Product')}</strong><p>${esc(c.reason)}</p><small>${esc(c.actor)}${c.void?' · Reversed: '+esc(c.void_reason):''}</small></div>${!c.void&&!p.quantities_locked&&work?button('Reverse','reverse-quantity',attrs(o,c)):''}</div>`).join('')}</div>`:''}</div>
      <div class="production-section"><div class="production-section-head"><h3>Stage expenses</h3>${work?button('Add expense','add-stage-expense',attrs(o,s),true,'plus'):''}</div>${expensesTable(o,s.id)}</div>
      ${updated}`;
  }

  function customForm(title, content, action, values) {
    closePickers();
    modal(title, `<form id="production-form"><p class="form-error hidden" role="alert"></p><div class="form-grid">${content}</div><div class="form-actions">${button('Cancel','close-dialog')}<button type="submit" class="button primary">Save</button></div></form>`, '', true);
    document.querySelector('#dialog').dataset.editor = 'production';
    const el = document.querySelector('#production-form'), key = crypto.randomUUID();
    el.addEventListener('submit', async event => {
      event.preventDefault();
      const submit=el.querySelector('[type=submit]'), error=el.querySelector('.form-error');
      submit.disabled=true;error.classList.add('hidden');
      try { await save(action, values(el), key); document.querySelector('#dialog').close(); }
      catch (e) { error.textContent=e.message;error.classList.remove('hidden');error.scrollIntoView({block:'nearest'}); }
      finally {submit.disabled=false;}
    });
    return el;
  }

  const combo=(name,title)=>`<div class="field"><label for="expense-${name}">${title}</label><div class="search-select"><input id="expense-${name}" name="${name}_search" role="combobox" aria-label="${title}" aria-controls="expense-${name}-options" aria-expanded="false" aria-autocomplete="list" autocomplete="off" required><input type="hidden" name="${name}"><div class="select-options" id="expense-${name}-options" role="listbox" hidden></div></div></div>`;
  function wireCombo(el,name,choices){const input=el.elements[name+'_search'];const choose=item=>{input.setCustomValidity(item?'':'Select an existing account.');el.elements[name].value=item?.id||'';el.dispatchEvent(new Event('change',{bubbles:true}));};pickers.push(window.FlymenCombobox(input,el.querySelector('#expense-'+name+'-options'),()=>choices.map(a=>({id:a.id,label:a.name})),choose));input.addEventListener('input',()=>choose(choices.find(a=>a.name.toLocaleLowerCase()===input.value.trim().toLocaleLowerCase())));}
  let expenseDraft=null;const costDrafts=new Map();
  const efield=(...args)=>field(...args).replaceAll('id="field-','id="expense-field-').replaceAll('for="field-','for="expense-field-');
  const eselect=(...args)=>select(...args).replaceAll('id="field-','id="expense-field-').replaceAll('for="field-','for="expense-field-');
  function costSelection(o){
    const p=o.production,rows=p.expenses,locked=!!p.bill||!canWork(o);if(locked)costDrafts.delete(o.id);const selected=costDrafts.get(o.id)||rows.filter(e=>e.include_in_cost&&!e.void).map(e=>e.id);const total=rows.filter(e=>selected.includes(e.id)&&!e.void).reduce((sum,e)=>sum+BigInt(e.amount.replace('.','')),0n);
    return `<form id="costing-selection-form" data-order="${o.id}" ${costDrafts.has(o.id)?'data-dirty="true"':''}><p class="form-error hidden" role="alert"></p><div class="table-wrap"><table class="production-expenses"><thead><tr><th>Use</th><th>Expense / stage</th><th>Mode</th><th class="numeric">Amount</th></tr></thead><tbody>${rows.map(e=>`<tr class="${e.void?'reversed':''}"><td><input type="checkbox" name="expense" value="${e.id}" aria-label="Include ${esc(e.number)}" ${selected.includes(e.id)&&!e.void?'checked':''} ${locked||e.void?'disabled':''}></td><td><strong>${esc(e.to_name)}</strong><small>${esc(e.number)} · ${esc(e.stage_name)} · ${dateText(e.date)}</small>${e.product?`<small>${esc(p.books.find(b=>b.id===e.product)?.name)}</small>`:''}<p>${esc(e.notes)}</p><small>${esc(e.actor)}${e.void?' · Reversed':''}</small></td><td><span class="badge ${e.payment_mode==='credit'?'tone-warning':'tone-info'}">${e.payment_mode==='credit'?'Credit':'Cash'}</span></td><td class="numeric">${money(e.amount)}</td></tr>`).join('')||'<tr><td colspan="4">No expenses yet.</td></tr>'}</tbody></table></div><div class="cost-selection-footer"><span>Selected for cost <strong id="selected-cost-total">${money(String(total/100n)+'.'+String(total%100n).padStart(2,'0'))}</strong></span>${!locked&&rows.some(e=>!e.void)?'<button type="submit" class="button">Save selection</button>':''}</div><p class="record-by">${p.bill?'Applied bill pricing is fixed.':locked?'Reopen the order to change the selection.':'Select the expenses to include. Account balances stay unchanged.'}</p></form>`;
  }
  function expensePage(o,stageId){
    const s=o.stages.find(s=>s.id===Number(stageId));if(!s||['costing','billing'].includes(s.code)||!canWork(o))return h.heading('Stage unavailable','',`<a class="button" href="#orders/${o.id}">Order</a>`);
    if(!expenseDraft||expenseDraft.key!==location.hash)expenseDraft={key:location.hash,date:h.state().today,time:new Date().toLocaleTimeString('en-GB',{timeZone:'Asia/Kolkata',hour12:false}).slice(0,5),kind:'other',payment_mode:'cash',from_account:'',to_account:'',amount:'',product:'',notes:''};
    const d=expenseDraft;
    return h.heading(d.payment_mode==='credit'?'Credit':'Payment','',`<a class="button" href="#orders/${o.id}">Order</a>`)+`<p class="record-by">${esc(o.number)} · ${esc(s.name)}</p><section class="panel editor-panel"><form id="stage-expense-form" data-order="${o.id}" data-stage="${s.id}"><p class="form-error hidden" role="alert"></p><div class="form-grid">${efield('amount','Amount (₹)','number',d.amount,'required min="0.01" step="0.01"')}${eselect('payment_mode','Cash / credit',[['cash','Cash'],['credit','Credit']],d.payment_mode)}${efield('date','Date','date',d.date,'required')}${efield('time','Time · IST','time',d.time,'required')}${d.payment_mode==='credit'?'':combo('from_account','From account')}${combo('to_account','To account')}${!h.staff?'<div id="expense-preview" class="posting-preview span-2"></div>':''}${eselect('kind','Expense type',[['travel','Travel'],['other','Other']],d.kind)}${eselect('product','Allocate to',[['','All products'],...o.production.books.map(b=>[b.id,b.name])],d.product,false)}${efield('notes','Description','textarea',d.notes,'required maxlength="1000" rows="2"')}</div><p class="record-by">${d.payment_mode==='credit'?'Credit records money owed to the selected account. Cash and bank balances do not change.':'Cash records a payment between the selected accounts.'}</p><div class="form-actions"><a class="button" href="#orders/${o.id}">Cancel</a><button class="button primary" type="submit">${d.payment_mode==='credit'?'Save credit':'Save payment'}</button></div></form></section>`;
  }
  function mount(){
    closePickers();
    const cost=document.querySelector('#costing-selection-form');
    if(cost){const o=order(cost.dataset.order),key=crypto.randomUUID();cost.addEventListener('change',()=>{cost.dataset.dirty='true';const ids=[...cost.querySelectorAll('[name=expense]:checked')].map(i=>Number(i.value));costDrafts.set(o.id,ids);const cents=o.production.expenses.filter(e=>ids.includes(e.id)&&!e.void).reduce((sum,e)=>sum+BigInt(e.amount.replace('.','')),0n);document.querySelector('#selected-cost-total').textContent=money(String(cents/100n)+'.'+String(cents%100n).padStart(2,'0'));});cost.addEventListener('submit',async e=>{e.preventDefault();const button=cost.querySelector('[type=submit]');if(!button)return;button.disabled=true;const selected=[...cost.querySelectorAll('[name=expense]:checked:not(:disabled)')].map(i=>Number(i.value));const inputs=[...cost.querySelectorAll('[name=expense]:not(:disabled)')];inputs.forEach(i=>i.disabled=true);try{await save('costing.expenses',{order:o.id,selected},key);costDrafts.delete(o.id);h.render();}catch(err){const error=document.querySelector('#costing-selection-form .form-error');error.textContent=err.message;error.classList.remove('hidden');}finally{button.disabled=false;inputs.forEach(i=>i.disabled=false);}});}
    const f=document.querySelector('#stage-expense-form');if(!f){expenseDraft=null;return;}
    const o=order(f.dataset.order),choices=h.staff?h.state().expense_accounts:{sources:h.state().accounts.filter(a=>!a.archived),recipients:h.state().accounts.filter(a=>!a.archived),credit_recipients:h.state().accounts.filter(a=>!a.archived&&a.kind!=='company')};const requestId=crypto.randomUUID();
    const capture=()=>{for(const key of ['date','time','kind','payment_mode','from_account','to_account','amount','product','notes'])expenseDraft[key]=f.elements[key]?.value||'';};
    function preview(){capture();if(h.staff)return;let amount;try{const [whole,part='']=String(expenseDraft.amount||'0').split('.');amount=BigInt(whole||'0')*100n+BigInt((part+'00').slice(0,2));}catch{return;}
      document.querySelector('#expense-preview').innerHTML=(expenseDraft.payment_mode==='credit'?['to']:['from','to']).map((side)=>{const a=h.state().accounts.find(a=>a.id===Number(expenseDraft[side+'_account']));if(!a)return '<div><small>Select an account</small></div>';const negative=a.balance.startsWith('-'),digits=BigInt(a.balance.replace('-','').replace('.','')),before=negative?-digits:digits,after=before+(side==='to'&&expenseDraft.payment_mode!=='credit'?amount:-amount),absolute=after<0n?-after:after;return `<div><small>${esc(a.name)}</small><strong>${money(a.balance)} → ${money((after<0n?'-':'')+String(absolute/100n)+'.'+String(absolute%100n).padStart(2,'0'))}</strong></div>`;}).join('');}
    for(const [name,options] of [['from_account',choices.sources],['to_account',expenseDraft.payment_mode==='credit'?choices.credit_recipients:choices.recipients]]){if(!f.elements[name])continue;f.elements[name].value=expenseDraft[name];f.elements[name+'_search'].value=options.find(a=>a.id===Number(expenseDraft[name]))?.name||'';wireCombo(f,name,options);}
    f.elements.payment_mode.addEventListener('change',()=>{capture();if(expenseDraft.payment_mode==='credit')expenseDraft.from_account='';h.render();});
    f.addEventListener('input',preview);f.addEventListener('change',preview);preview();
    f.addEventListener('submit',async e=>{e.preventDefault();capture();const submit=f.querySelector('[type=submit]');submit.disabled=true;try{await save('stage_expense.save',{...expenseDraft,stage:Number(f.dataset.stage)},requestId);expenseDraft=null;location.hash='orders/'+o.id;}catch(err){const error=document.querySelector('#stage-expense-form .form-error');error.textContent=err.message;error.classList.remove('hidden');}finally{submit.disabled=false;}});
  }

  function quantityForm(orderId,stageId){const o=order(orderId);formModal('Adjust pieces','quantity.add',select('book','Product',o.production.books.map(b=>[b.id,`${b.name} · ${b.final} current`]))+field('delta','Pieces added / removed','number','-1','required step="1" min="-1000000" max="1000000"')+field('reason','Reason','textarea','','required maxlength="500" rows="2"')+`<input type="hidden" name="stage" value="${stageId}">`,{},'Use a negative number for a reduction.');}

  function priceForm(orderId) {
    const o=order(orderId), p=o.production, price=p.pricing;
    if(h.staff||p.bill||!canWork(o)) return;
    const el=customForm('Edit selling price',`<div class="span-2 price-editor">
      <div class="price-reference"><span>Calculated price per piece</span><strong>${p.final?rateText(price.calculated_rate):'—'}</strong></div>
      ${field('rate','Selling price per piece (₹)','number',price.manual_rate??'',
        'min="0.01" max="999999999999.99" step="0.01" inputmode="decimal" placeholder="Use calculated price"')}
      <button type="button" class="text-link" data-reset-price>Use calculated price</button>
      <div class="price-reference" aria-live="polite"><span id="price-mode"></span><strong id="price-preview"></strong></div>
      <p class="record-by">One price for all products. Commission stays unchanged.</p>
    </div>`,'costing.price', f=>({order:o.id,rate:f.elements.rate.value||null}));
    const input=el.elements.rate;
    function preview(){
      const manual=input.value!=='';
      let total=price.calculated_total;
      if(manual && input.validity.valid){
        const paise=BigInt(Math.round(Number(input.value)*100))*BigInt(p.final);
        total=String(paise/100n)+'.'+String(paise%100n).padStart(2,'0');
      }
      el.querySelector('#price-mode').textContent=(manual?'Manual':'Calculated')+' · '+p.final+' pieces';
      el.querySelector('#price-preview').textContent=input.validity.valid?money(total):'—';
    }
    input.addEventListener('input',preview);
    el.querySelector('[data-reset-price]').addEventListener('click',()=>{input.value='';preview();input.focus();});
    preview();
    input.focus();
    input.select();
  }

  function costingForm(orderId){
    const o=order(orderId),p=o.production;if(p.bill){notify('Reverse the bill before changing prices.');return;}
    const legacy=p.costing_extras===null&&p.books.some(b=>b.extras.length||b.commissions.length);
    let extras=(p.costing_extras||[{label:'Profit',mode:'per_piece',amount:'0.00'}]).map(e=>({...e})),commissions=(p.costing_commissions||[]).map(c=>({...c}));
    const el=customForm('Profit & commission',`<p class="span-2 form-hint">${p.final} final pieces across all products. Each rate applies to every piece.${legacy?' Saving replaces the earlier per-product additions and commissions.':''}</p><div class="span-2"><div class="production-section-head"><h3>Profit / additions per piece</h3><button type="button" class="button" data-add-extra>Add addition</button></div><div id="cost-extras"></div><div class="production-section-head"><h3>Staff commission per piece</h3><button type="button" class="button" data-add-commission>Add staff</button></div><div id="cost-commissions"></div><div id="cost-rates-preview" class="order-rate-totals" aria-live="polite"></div></div>`,'costing.save',()=>{capture();return {order:o.id,extras,commissions};});
    function capture(){extras=[...el.querySelectorAll('[data-extra]')].map(r=>({label:r.querySelector('[data-label]').value,mode:'per_piece',amount:r.querySelector('[data-amount]').value}));commissions=[...el.querySelectorAll('[data-commission]')].map(r=>({staff:r.querySelector('[data-staff]').value,rate:r.querySelector('[data-rate]').value}));}
    function total(value){const [a,b='']=String(value||'0').split('.');try{const cents=(BigInt(a||'0')*100n+BigInt((b+'00').slice(0,2)))*BigInt(p.final);return money(String(cents/100n)+'.'+String(cents%100n).padStart(2,'0'));}catch{return '—';}}
    function preview(){capture();el.querySelector('#cost-rates-preview').innerHTML=[...extras.map(e=>`<span>${esc(e.label||'Addition')}: ${p.final} × ${money(e.amount||'0')} = <strong>${total(e.amount)}</strong></span>`),...commissions.map(c=>`<span>Commission: ${p.final} × ${money(c.rate||'0')} = <strong>${total(c.rate)}</strong></span>`)].join('');}
    function draw(){el.querySelector('#cost-extras').innerHTML=extras.map((e,i)=>`<div class="cost-edit-row commission-edit-row" data-extra><label>Name<input data-label value="${esc(e.label)}" required maxlength="100" aria-label="Addition ${i+1} name"></label><label>₹ per piece<input data-amount value="${esc(e.amount)}" type="number" min="0" step="0.01" required aria-label="Addition ${i+1} amount"></label><button class="icon-button" type="button" data-remove-extra="${i}" aria-label="Remove addition ${i+1}">×</button></div>`).join('');
      el.querySelector('#cost-commissions').innerHTML=commissions.map((c,i)=>`<div class="cost-edit-row commission-edit-row" data-commission><label>Staff<select data-staff required aria-label="Commission ${i+1} staff"><option value="">Select staff</option>${h.state().staff.filter(s=>!s.archived).map(s=>`<option value="${s.id}" ${Number(c.staff)===s.id?'selected':''}>${esc(s.name)}</option>`).join('')}</select></label><label>₹ per piece<input data-rate value="${esc(c.rate)}" type="number" min="0" step="0.01" required aria-label="Commission ${i+1} rate"></label><button class="icon-button" type="button" data-remove-commission="${i}" aria-label="Remove commission ${i+1}">×</button></div>`).join('')||'<p class="quiet-empty">No commission added.</p>';preview();}
    el.addEventListener('input',preview);el.addEventListener('change',preview);
    el.addEventListener('click',e=>{const t=e.target;if(t.matches('[data-add-extra]')){capture();extras.push({label:'',mode:'per_piece',amount:'0.00'});draw();}if(t.matches('[data-add-commission]')){capture();commissions.push({staff:'',rate:'0.00'});draw();}if(t.matches('[data-remove-extra]')){capture();extras.splice(Number(t.dataset.removeExtra),1);draw();}if(t.matches('[data-remove-commission]')){capture();commissions.splice(Number(t.dataset.removeCommission),1);draw();}});draw();
  }
  function applyBill(orderId){const o=order(orderId),p=o.production.pricing;if(p.errors.length){notify(p.errors.join(' '));return;}formModal('Apply bill','bill.apply',field('date','Bill date','date',h.state().today,'required')+field('due_on','Payment due (optional)','date','','')+`<input type="hidden" name="order" value="${o.id}"><p class="span-2 form-hint">${p.quantity} pieces · ${money(p.total)} will be added to ${esc(o.customer_name)}’s balance. Production will close and commission will become payable.</p>`);}
  function reason(title,action,id){formModal(title,action,field('reason','Reason','textarea','','required maxlength="240" rows="3"'),{id});}
  const actions={
    'add-stage-expense':t=>{location.hash='orders/'+t.dataset.order+'/expense/'+t.dataset.id;}, 'adjust-quantity':t=>quantityForm(t.dataset.order,t.dataset.id),
    'edit-price':t=>priceForm(t.dataset.order), 'edit-costing':t=>costingForm(t.dataset.order,t.dataset.id), 'apply-bill':t=>applyBill(t.dataset.order),
    'reverse-stage-expense':t=>reason('Reverse payment','stage_expense.void',t.dataset.id),
    'reverse-quantity':t=>reason('Reverse quantity change','quantity.void',t.dataset.id),
    'reverse-bill':t=>reason('Reverse bill','bill.void',t.dataset.id),
    'production-receipt':t=>{const o=order(t.dataset.order);h.receipt?.({kind:'receipt',order:o.id,from_account:o.customer,category:'Bill payment'});},
    'production-stage-edit':t=>{const o=order(t.dataset.order),s=o.stages.find(s=>s.id===Number(t.dataset.id));formModal(s.name,'production_stage.save',(!h.staff?field('name','Stage name','text',s.name,'required maxlength="80"'):'')+select('state','Progress',[['pending','Pending'],['active','In progress'],['done','Complete']],s.state)+field('notes','Stage notes','textarea',s.notes,'maxlength="3000" rows="3"'),s);},
    'production-stage-move':t=>{const o=order(t.dataset.order),s=o.stages.find(s=>s.id===Number(t.dataset.id));formModal('Move '+s.name,'production_stage.move',select('position','Position',o.stages.map((r,i)=>[i+1,`${i+1} · ${r.name}`]),s.position),s);},
    'production-transfer':t=>{const o=order(t.dataset.order),s=o.stages.find(s=>s.id===Number(t.dataset.id));formModal('Transfer work','production_stage.transfer',select('target','Move work to',o.stages.filter(v=>v.id!==s.id).map(v=>[v.id,`${v.position}. ${v.name}`]))+`<label class="span-2 checkbox-label"><input name="complete" type="checkbox" checked> Complete ${esc(s.name)}</label>`,s);},
  };
  return {summary,stage,deadline,actions,expensePage,mount,report};
};
