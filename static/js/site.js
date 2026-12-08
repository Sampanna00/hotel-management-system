/* ABC Hotel: site.js */

const $  = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];

/* ── Reveal on scroll ── */
const io = new IntersectionObserver(
  es => es.forEach(e => {
    if (e.isIntersecting) { e.target.classList.add('in'); io.unobserve(e.target); }
  }),
  { threshold: 0.12 }
);
$$('.rv').forEach(el => io.observe(el));

/* ── Navbar: transparent over hero, solid after; hides on scroll down ── */
const nav = $('#nav');
const hero = $('.hero');
let lastY = window.scrollY;
let ticking = false;

function updateNav() {
  if (!nav) return;
  const y = window.scrollY;
  const limit = hero ? hero.offsetHeight - 120 : 0;
  nav.classList.toggle('is-solid', y > limit);

  const menuOpen = document.body.classList.contains('menu-open');
  const delta = y - lastY;

  if (menuOpen || y < 80) {
    nav.classList.remove('is-hidden');   // always visible near top / with menu open
  } else if (delta > 6) {
    nav.classList.add('is-hidden');      // scrolling down
  } else if (delta < -6) {
    nav.classList.remove('is-hidden');   // scrolling up
  }
  if (Math.abs(delta) > 6) lastY = y;
  ticking = false;
}
const onScroll = () => {
  if (!ticking) { ticking = true; requestAnimationFrame(updateNav); }
};

updateNav();
addEventListener('scroll', onScroll, { passive: true });
addEventListener('resize', updateNav);
nav?.addEventListener('focusin', () => nav.classList.remove('is-hidden')); // keyboard users

/* ── Mobile menu ── */
const burger = $('#burger');
const setMenu = open => {
  document.body.classList.toggle('menu-open', open);
  burger?.setAttribute('aria-expanded', String(open));
};
burger?.addEventListener('click', () =>
  setMenu(!document.body.classList.contains('menu-open')));
$$('#nav-links a').forEach(a => a.addEventListener('click', () => setMenu(false)));
addEventListener('keydown', e => { if (e.key === 'Escape') setMenu(false); });

/* ── Date inputs: no past dates; checkout after checkin ── */
const today = new Date().toISOString().slice(0, 10);
$$('input[type=date]').forEach(i => (i.min = today));
const cin = $('[data-checkin]'), cout = $('[data-checkout]');
cin?.addEventListener('change', () => {
  if (!cin.value || !cout) return;
  const next = new Date(cin.value);
  next.setDate(next.getDate() + 1);
  cout.min = next.toISOString().slice(0, 10);
  if (cout.value && cout.value <= cin.value) cout.value = '';
});

/* ── Missing images: neutral block instead of a broken icon (optional) ── */
$$('img').forEach(img => {
  const mark = () => img.classList.add('img-missing');
  img.addEventListener('error', mark);
  if (img.complete && img.naturalWidth === 0 && img.getAttribute('src')) mark();
});

/* ── liquid-glass.js: only runs if you added the library files ── */
addEventListener('load', () => {
  if (typeof window.Button !== 'function') return;
  $$('[data-glass]').forEach(a => {
    try {
      const glass = new window.Button({
        text: a.textContent.trim(),
        size: 18,
        type: 'pill',
        onClick: () => { location.href = a.getAttribute('href'); },
      });
      a.replaceWith(glass.element);
    } catch (err) {
      console.warn('liquid-glass failed, keeping CSS fallback', err);
    }
  });
});