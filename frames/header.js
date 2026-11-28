(() => {
  const host=document.querySelector('#shared-header');
  const style=document.createElement('style');
  style.textContent='header{display:flex;gap:1rem;align-items:center;flex-wrap:wrap;border-bottom:1px solid var(--line);padding:.6rem 0 1rem;margin-bottom:1rem}header nav{display:flex;gap:.8rem;flex-wrap:wrap}header a{color:var(--fg);text-decoration:none;padding:.3rem}header a[aria-current]{font-weight:700;border-bottom:2px solid var(--fg)}header small{margin-left:auto}header .project{display:block;font-size:.85rem;font-weight:400}'
    // Every button and tab reacts to the pointer: hover lift, press-in, a short flash after the click.
    +'button,header a{transition:transform .12s ease,background-color .15s ease,border-color .15s ease,box-shadow .15s ease}'
    +'button:hover:not(:disabled){border-color:var(--fg);box-shadow:0 1px 3px rgba(0,0,0,.18)}header a:hover{background:var(--card);border-radius:6px}'
    +'button:active:not(:disabled),header a:active{transform:scale(.94)}'
    +'button:focus-visible,header a:focus-visible{outline:2px solid #73c8ff;outline-offset:2px}'
    +'button.clicked{background:color-mix(in srgb,#73c8ff 35%,var(--bg))}button:disabled{opacity:.5;cursor:default}'
    +'@media (prefers-reduced-motion:reduce){button,header a{transition:none}button:active:not(:disabled),header a:active{transform:none}}';
  document.head.append(style);
  document.addEventListener('click',e=>{
    const b=e.target.closest?.('button');if(!b||b.disabled)return;
    b.classList.add('clicked');clearTimeout(b._clicked);b._clicked=setTimeout(()=>b.classList.remove('clicked'),220);
  });
  const brand=document.createElement('strong');brand.textContent='Resolve bridge';
  const project=document.createElement('span');project.className='project';brand.append(project);
  const nav=document.createElement('nav');nav.setAttribute('aria-label','Sections');
  let current='Frames';
  for(const [label,url] of [['Frames','/'],['Journal','/journal'],['Sound effects','/sounds']]){
    const a=document.createElement('a');a.textContent=label;a.href=url;
    if(location.pathname===url){a.setAttribute('aria-current','page');current=label}nav.append(a);
  }
  const status=document.createElement('small');status.textContent='Waiting for update';status.setAttribute('role','status');
  host.append(brand,nav,status);
  window.pageUpdated=()=>{status.textContent='updated '+new Date().toLocaleTimeString([], {hour12:false})};
  fetch('/api/project').then(r=>{if(!r.ok)throw Error();return r.json()}).then(data=>{project.textContent=data.video;document.title=current+' · '+data.video}).catch(()=>{project.textContent='Project unavailable'});
})();
