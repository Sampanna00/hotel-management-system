/* site.js */

const $  = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];

/* A price in the hotel's currency, written like the server's |money filter. */
const money = n => {
  const decimals = Number(document.body.dataset.decimals);
  return document.body.dataset.currency + n.toLocaleString('en-US', {
    minimumFractionDigits: decimals, maximumFractionDigits: decimals,
  });
};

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

/* ── Room panel: live estimate before the dates are submitted ── */
const panelForm = $('.panel__form[data-price]');
if (panelForm) {
  const price = Number(panelForm.dataset.price);
  const inEl = $('[data-checkin]', panelForm);
  const outEl = $('[data-checkout]', panelForm);
  const live = $('[data-live]');

  const update = () => {
    if (!inEl.value || !outEl.value) { live.hidden = true; return; }
    const nights = Math.round((new Date(outEl.value) - new Date(inEl.value)) / 86400000);
    if (nights < 1) { live.hidden = true; return; }
    live.textContent = `${nights} night${nights > 1 ? 's' : ''} · about ${money(nights * price)}`;
    live.hidden = false;
  };

  inEl.addEventListener('change', update);
  outEl.addEventListener('change', update);
  update();
}

/* ── Booking page: live nights and total ── */
const booking = $('[data-booking]');
if (booking) {
  const price = Number(booking.dataset.price);
  const inEl = $('[data-checkin]', booking);
  const outEl = $('[data-checkout]', booking);
  const nightsEl = $('[data-nights]', booking);
  const totalEl = $('[data-total]', booking);

  const update = () => {
    const nights = Math.round((new Date(outEl.value) - new Date(inEl.value)) / 86400000);
    if (inEl.value && outEl.value && nights > 0) {
      nightsEl.textContent = nights;
      totalEl.textContent = money(nights * price);
    } else {
      nightsEl.textContent = '—';
      totalEl.textContent = '—';
    }
  };
  inEl.addEventListener('change', update);
  outEl.addEventListener('change', update);
  update();
}

/* ── Flash messages fade out after a few seconds ── */
const flash = $('.flash');
if (flash) {
  setTimeout(() => {
    flash.style.transition = 'opacity .5s';
    flash.style.opacity = '0';
    setTimeout(() => flash.remove(), 600);
  }, 6000);
}

/* ── Demo: one-tap demo logins, and a notice that can be hidden ── */
$$('[data-demo-user]').forEach(btn => btn.addEventListener('click', () => {
  const form = btn.closest('.authbox').querySelector('form');
  form.querySelector('[name="username"]').value = btn.dataset.demoUser;
  form.querySelector('[name="password"]').value = btn.dataset.demoPass;
  form.submit();
}));

const demobar = $('#demobar');
if (demobar) {
  let hidden = false;
  try { hidden = sessionStorage.getItem('demobar') === 'hidden'; } catch (e) {}
  if (hidden) demobar.hidden = true;
  $('.demobar__close', demobar).addEventListener('click', () => {
    demobar.hidden = true;
    try { sessionStorage.setItem('demobar', 'hidden'); } catch (e) {}
  });
}