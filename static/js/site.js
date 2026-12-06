/* ABC Hotel: site.js (ES module)
   Everything except the 3D hero runs without any external import,
   so a failed CDN never breaks the page. */

const $  = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;

/* ── Reveal on scroll ── */
const io = new IntersectionObserver(
  es => es.forEach(e => { if (e.isIntersecting) { e.target.classList.add('in'); io.unobserve(e.target); } }),
  { threshold: 0.12 }
);
$$('.rv').forEach(el => io.observe(el));

/* ── Navbar: transparent over hero, solid after; hides on scroll down ── */
const nav = $('#nav');
const hero = $('.hero');
let lastY = window.scrollY;
let ticking = false;

function updateNav() {
  const y = window.scrollY;
  const limit = hero ? hero.offsetHeight - 120 : 0;
  nav.classList.toggle('is-solid', y > limit);

  const menuOpen = document.body.classList.contains('menu-open');
  const delta = y - lastY;

  if (menuOpen || y < 80) {
    nav.classList.remove('is-hidden');          // always visible near top / with menu open
  } else if (delta > 6) {
    nav.classList.add('is-hidden');             // scrolling down
  } else if (delta < -6) {
    nav.classList.remove('is-hidden');          // scrolling up
  }
  if (Math.abs(delta) > 6) lastY = y;
  ticking = false;
}
const onScroll = () => { if (!ticking) { ticking = true; requestAnimationFrame(updateNav); } };

updateNav();
addEventListener('scroll', onScroll, { passive: true });
addEventListener('resize', updateNav);
nav.addEventListener('focusin', () => nav.classList.remove('is-hidden'));  // keyboard users

/* ── Mobile menu ── */
const burger = $('#burger');
const setMenu = open => {
  document.body.classList.toggle('menu-open', open);
  burger.setAttribute('aria-expanded', String(open));
};
burger?.addEventListener('click', () => setMenu(!document.body.classList.contains('menu-open')));
$$('#nav-links a').forEach(a => a.addEventListener('click', () => setMenu(false)));
addEventListener('keydown', e => { if (e.key === 'Escape') setMenu(false); });

/* ── Date inputs: no past dates, checkout after checkin ── */
const today = new Date().toISOString().slice(0, 10);
$$('input[type=date]').forEach(i => (i.min = today));
const cin = $('[data-checkin]'), cout = $('[data-checkout]');
cin?.addEventListener('change', () => {
  if (!cin.value) return;
  const next = new Date(cin.value); next.setDate(next.getDate() + 1);
  cout.min = next.toISOString().slice(0, 10);
  if (cout.value && cout.value <= cin.value) cout.value = '';
});

/* ── Rooms index: cursor-following photo ── */
const preview = $('.preview');
if (preview && matchMedia('(hover:hover)').matches) {
  const img = $('img', preview);
  let tx = 0, ty = 0, x = 0, y = 0, raf = 0;
  const loop = () => {
    x += (tx - x) * 0.14; y += (ty - y) * 0.14;
    preview.style.transform = `translate(${x}px,${y}px) rotate(${(tx - x) * 0.03}deg)`;
    raf = requestAnimationFrame(loop);
  };
  $$('.index .row').forEach(row => {
    row.addEventListener('mouseenter', e => {
      img.src = row.dataset.img;
      tx = x = e.clientX + 36; ty = y = e.clientY - 120;
      preview.classList.add('on');
      cancelAnimationFrame(raf); loop();
    });
    row.addEventListener('mousemove', e => { tx = e.clientX + 36; ty = e.clientY - 120; });
    row.addEventListener('mouseleave', () => { preview.classList.remove('on'); cancelAnimationFrame(raf); });
  });
}

/* ── liquid-glass.js: upgrade [data-glass] into a glass button ── */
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

/* ── 3D hero: react-three-fiber + liquid-metal "ABC" ──
   Dynamic imports inside try/catch: if the CDN or WebGL fails,
   the static brass "ABC" fallback stays and nothing else breaks. */
async function initHero() {
  const mount = $('#hero-canvas');
  if (!mount) return;

  const gl = document.createElement('canvas');
  if (!(gl.getContext('webgl2') || gl.getContext('webgl'))) return;

  try {
    const [reactMod, domMod, fiber, THREE, htmMod] = await Promise.all([
      import('react'), import('react-dom/client'), import('@react-three/fiber'),
      import('three'), import('htm'),
    ]);
    const R = reactMod.default;
    const { useEffect, useMemo, useRef, useState } = R;
    const { createRoot } = domMod;
    const { Canvas, useFrame, useThree } = fiber;
    const html = htmMod.default.bind(R.createElement);

    async function makeLogoTexture() {
      try { await document.fonts.load('900 600px Fraunces'); } catch (_) {}
      const c = document.createElement('canvas');
      c.width = 2048; c.height = 1024;
      const g = c.getContext('2d');
      g.fillStyle = '#fff';
      g.font = '900 640px Fraunces, Georgia, serif';
      g.textAlign = 'center';
      g.textBaseline = 'middle';
      if ('letterSpacing' in g) g.letterSpacing = '-36px';
      g.fillText('ABC', c.width / 2, c.height / 2 + 30);
      const tex = new THREE.CanvasTexture(c);
      tex.minFilter = tex.magFilter = THREE.LinearFilter;
      tex.generateMipmaps = false;
      return tex;
    }

    const vertex = `
      varying vec2 vUv;
      void main(){ vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.0); }`;

    // Pseudo-bevel from a blurred alpha mask, then flowing chrome stripes.
    // Tune: uBevel (edge depth), uStripes (band count), uDisp (colour split).
    const fragment = `
      precision highp float;
      uniform sampler2D uTex;
      uniform float uTime, uBevel, uStripes, uDisp;
      uniform vec2 uMouse;
      varying vec2 vUv;
      const float ASPECT = 2.0;
      float A(vec2 uv){ return texture2D(uTex, uv).a; }
      void main(){
        float mask = A(vUv);
        float h = 0.0; vec2 g = vec2(0.0);
        for(int ring = 0; ring < 2; ring++){
          float r = ring == 0 ? 0.010 : 0.026;
          for(int i = 0; i < 12; i++){
            float a = float(i) * 0.5235988;
            vec2 d = vec2(cos(a), sin(a));
            float s = A(vUv + d * r * vec2(1.0, ASPECT));
            h += s; g += d * s;
          }
        }
        h /= 24.0; g /= 24.0;
        vec3 n = normalize(vec3(-g * uBevel, 1.0));
        float base = n.x * 2.2 + n.y * 1.6 + h * 5.0
                   + sin(vUv.x * 5.0 + uTime * 0.35) * 0.35
                   + uMouse.x * 0.6 + uTime * 0.12;
        vec3 col;
        for(int c = 0; c < 3; c++){
          float ph = base + (float(c) - 1.0) * uDisp;
          float s = 0.5 + 0.5 * sin(ph * 6.2831 * uStripes);
          s = smoothstep(0.15, 0.85, s);
          vec3 p0 = vec3(0.09,0.07,0.05), p1 = vec3(0.71,0.27,0.11),
               p2 = vec3(0.76,0.60,0.32), p3 = vec3(0.93,0.90,0.85);
          vec3 pal = s < 0.4 ? mix(p0,p1,s/0.4) : (s < 0.75 ? mix(p1,p2,(s-0.4)/0.35) : mix(p2,p3,(s-0.75)/0.25));
          col[c] = pal[c];
        }
        col *= mix(0.55, 1.0, smoothstep(0.0, 0.55, h));
        gl_FragColor = vec4(col, mask);
      }`;

    function Logo({ texture }) {
      const group = useRef();
      const { viewport } = useThree();
      const uniforms = useMemo(() => ({
        uTex: { value: texture }, uTime: { value: 0 },
        uBevel: { value: 7.0 }, uStripes: { value: 1.35 }, uDisp: { value: 0.035 },
        uMouse: { value: new THREE.Vector2() },
      }), [texture]);

      useFrame((state, dt) => {
        if (!reduced) uniforms.uTime.value += dt;
        uniforms.uMouse.value.lerp(state.pointer, 0.05);
        if (group.current && !reduced) {
          group.current.rotation.y += (state.pointer.x * 0.18 - group.current.rotation.y) * 0.05;
          group.current.rotation.x += (-state.pointer.y * 0.1 - group.current.rotation.x) * 0.05;
        }
      });

      const w = Math.min(viewport.height * 1.9, viewport.width * 1.25);
      return html`
        <group ref=${group} position=${[viewport.width * 0.1, viewport.height * 0.08, 0]}>
          <mesh scale=${[w, w / 2, 1]}>
            <planeGeometry args=${[1, 1]} />
            <shaderMaterial uniforms=${uniforms} vertexShader=${vertex}
                            fragmentShader=${fragment} transparent=${true} />
          </mesh>
        </group>`;
    }

    function Scene() {
      const [tex, setTex] = useState(null);
      useEffect(() => { makeLogoTexture().then(setTex); }, []);
      return tex ? html`<${Logo} texture=${tex} />` : null;
    }

    createRoot(mount).render(html`
      <${Canvas}
        dpr=${[1, 1.5]}
        gl=${{ alpha: true, antialias: true }}
        camera=${{ position: [0, 0, 5], fov: 50 }}
        onCreated=${() => document.body.classList.add('has-3d')}
      >
        <${Scene} />
      <//>`);
  } catch (err) {
    console.warn('3D hero unavailable, using static fallback', err);
  }
}
initHero();