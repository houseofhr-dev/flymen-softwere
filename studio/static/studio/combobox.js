/* A small, accessible search/select popover shared by account types and localities. */
window.FlymenCombobox = function(input,list,options,choose){
  let matches=[],active=-1;const lifecycle=new AbortController(),events={signal:lifecycle.signal};
  const close=()=>{list.hidden=true;input.setAttribute('aria-expanded','false');input.removeAttribute('aria-activedescendant');active=-1;};
  function mark(){[...list.children].forEach((item,index)=>item.setAttribute('aria-selected',String(index===active)));if(active>=0){input.setAttribute('aria-activedescendant',list.id+'-'+active);list.children[active]?.scrollIntoView({block:'nearest'});}else input.removeAttribute('aria-activedescendant');}
  function open(all=false){const query=input.value.trim().toLocaleLowerCase();matches=options().filter(item=>all||item.label.toLocaleLowerCase().startsWith(query));active=-1;list.replaceChildren();matches.forEach((item,index)=>{const option=document.createElement('button');option.type='button';option.setAttribute('role','option');option.setAttribute('aria-selected','false');option.tabIndex=-1;option.id=list.id+'-'+index;option.dataset.option=index;const name=document.createElement('span');name.textContent=item.label;if(/^#[0-9a-f]{6}$/i.test(item.color||'')){const swatch=document.createElement('i');swatch.className='color-swatch';swatch.style.backgroundColor=item.color;name.prepend(swatch);}option.append(name);if(item.detail){const detail=document.createElement('small');detail.textContent=item.detail;option.append(detail);}list.append(option);});if(!matches.length){const empty=document.createElement('p');empty.className='select-empty';empty.textContent='No matches';list.append(empty);}list.hidden=false;input.setAttribute('aria-expanded','true');input.removeAttribute('aria-activedescendant');}
  function select(index){if(!matches[index])return;input.value=matches[index].label;input.setCustomValidity('');choose(matches[index]);close();}
  input.addEventListener('focus',()=>{open(true);input.select();},events);
  input.addEventListener('input',()=>{input.setCustomValidity('');open();},events);
  input.addEventListener('blur',()=>setTimeout(close,100),events);
  input.addEventListener('keydown',event=>{if(event.key==='Escape'&&!list.hidden){event.preventDefault();event.stopPropagation();close();}if(event.key==='ArrowDown'||event.key==='ArrowUp'){event.preventDefault();if(list.hidden)open(true);if(matches.length)active=(active+(event.key==='ArrowDown'?1:matches.length-1)+matches.length)%matches.length;mark();}if(event.key==='Enter'&&!list.hidden&&matches.length){event.preventDefault();select(Math.max(active,0));}},events);
  list.addEventListener('pointerdown',event=>event.preventDefault(),events);
  list.addEventListener('click',event=>{const option=event.target.closest('[data-option]');if(option)select(Number(option.dataset.option));},events);
  document.addEventListener('click',event=>{if(!input.parentElement.contains(event.target))close();},events);
  return {close,open,refresh:()=>{if(!list.hidden)open();},destroy:()=>{close();lifecycle.abort();}};
};
