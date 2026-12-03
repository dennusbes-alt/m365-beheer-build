// Eigen tooltip voor de hele app (v2.99): vervangt de zwarte systeemballon van het title-attribuut door een rustige, lichte
// tooltip in de huisstijl. Werkt vanzelf voor elk element met title: bij aanwijzen wordt title tijdelijk data-tip (zodat de
// browser niets toont) en na het verlaten teruggezet. Verschijnt na een korte pauze en nooit over de muis heen.
const VERTRAGING = 380;
let tip = null;
let doel = null;
let timer = null;

function maak() {
  tip = document.createElement('div');
  tip.className = 'jd-tip';
  tip.setAttribute('role', 'tooltip');
  document.body.appendChild(tip);
}

function verberg() {
  clearTimeout(timer);
  if (doel && doel.dataset.tip != null) {
    if (!doel.hasAttribute('title')) doel.setAttribute('title', doel.dataset.tip);
    delete doel.dataset.tip;
  }
  doel = null;
  if (tip) tip.classList.remove('aan');
}

function plaats(el) {
  const r = el.getBoundingClientRect();
  const t = tip.getBoundingClientRect();
  const vw = window.innerWidth;
  const vh = window.innerHeight;
  let top = r.bottom + 8;
  let onder = true;
  if (top + t.height > vh - 6) { top = r.top - t.height - 8; onder = false; }
  let links = r.left + r.width / 2 - t.width / 2;
  links = Math.max(8, Math.min(links, vw - t.width - 8));
  tip.style.top = `${Math.max(6, top)}px`;
  tip.style.left = `${links}px`;
  tip.classList.toggle('boven', !onder);
}

function toon(el) {
  const tekst = el.dataset.tip;
  if (!tekst) return;
  if (!tip) maak();
  tip.textContent = tekst;
  tip.style.top = '-9999px';
  tip.style.left = '-9999px';
  tip.classList.add('aan');
  plaats(el);
}

if (typeof window !== 'undefined') {
  document.addEventListener('pointerover', (e) => {
    const el = e.target?.closest?.('[title], [data-tip]');
    if (el === doel) return;
    verberg();
    if (!el || el.closest('svg title') || el.tagName === 'IFRAME') return;
    const tekst = el.getAttribute('title') ?? el.dataset.tip;
    if (!tekst || !tekst.trim()) return;
    el.dataset.tip = tekst;
    el.removeAttribute('title');
    doel = el;
    timer = setTimeout(() => { if (doel === el && el.isConnected) toon(el); }, VERTRAGING);
  }, { passive: true });
  document.addEventListener('pointerdown', verberg, { passive: true, capture: true });
  document.addEventListener('scroll', verberg, { passive: true, capture: true });
  document.addEventListener('keydown', verberg, { passive: true });
  window.addEventListener('blur', verberg);
}
