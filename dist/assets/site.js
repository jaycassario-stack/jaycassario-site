// Mobile menu
(function () {
  var b = document.querySelector('.menu-btn'), n = document.getElementById('nav');
  if (!b || !n) return;
  b.addEventListener('click', function () {
    var open = n.classList.toggle('open');
    b.setAttribute('aria-expanded', open ? 'true' : 'false');
    b.textContent = open ? 'Close' : 'Menu';
  });
})();

// Legacy film: silent loop, then the full film with sound in place
(function () {
  var box = document.querySelector('.film');
  if (!box) return;
  var v = box.querySelector('video'), btn = box.querySelector('.play');
  btn.addEventListener('click', function () {
    box.classList.add('playing');
    v.loop = false; v.muted = false; v.controls = true;
    v.src = box.getAttribute('data-full');
    v.play();
    v.addEventListener('ended', function () {
      box.classList.remove('playing');
      v.controls = false; v.muted = true; v.loop = true;
      v.src = box.getAttribute('data-loop'); v.play();
    }, { once: true });
  });
})();

// Lightbox for photo galleries
(function () {
  var links = Array.prototype.slice.call(document.querySelectorAll('.gallery a[data-full]'));
  if (!links.length) return;
  var lb = document.createElement('div'); lb.className = 'lb';
  lb.setAttribute('role', 'dialog'); lb.setAttribute('aria-modal', 'true'); lb.setAttribute('aria-label', 'Photo viewer');
  lb.innerHTML = '<img alt=""><button class="x" aria-label="Close">Close</button><button class="prev" aria-label="Previous photo">&larr;</button><button class="nxt" aria-label="Next photo">&rarr;</button>';
  document.body.appendChild(lb);
  var img = lb.querySelector('img'), i = 0, last = null;
  function show(k) { i = (k + links.length) % links.length; img.src = links[i].getAttribute('data-full'); img.alt = links[i].querySelector('img').alt || ''; }
  function close() { lb.classList.remove('open'); if (last) last.focus(); }
  links.forEach(function (a, k) {
    a.addEventListener('click', function (e) { e.preventDefault(); last = a; show(k); lb.classList.add('open'); lb.querySelector('.x').focus(); });
  });
  lb.querySelector('.x').onclick = close;
  lb.querySelector('.prev').onclick = function () { show(i - 1); };
  lb.querySelector('.nxt').onclick = function () { show(i + 1); };
  lb.addEventListener('click', function (e) { if (e.target === lb) close(); });
  document.addEventListener('keydown', function (e) {
    if (!lb.classList.contains('open')) return;
    if (e.key === 'Escape') close(); else if (e.key === 'ArrowLeft') show(i - 1); else if (e.key === 'ArrowRight') show(i + 1);
  });
})();

// Contact form: send without leaving the page
(function () {
  var form = document.getElementById('contact-form');
  if (!form) return;
  var status = form.querySelector('.form-status'), button = form.querySelector('button[type="submit"]');
  form.addEventListener('submit', function (e) {
    e.preventDefault();
    button.disabled = true; button.textContent = 'Sending…'; status.className = 'form-status'; status.textContent = '';
    fetch(form.action, { method: 'POST', body: new FormData(form), headers: { Accept: 'application/json' } })
      .then(function (r) { if (!r.ok) throw new Error(); window.location.href = '/contact/thanks/'; })
      .catch(function () {
        button.disabled = false; button.textContent = 'Send message';
        status.className = 'form-status err';
        status.textContent = 'Something went wrong. Please try again, or email jaycassario@gmail.com.';
      });
  });
})();

// before/after sliders
document.querySelectorAll('.ba input[type=range]').forEach(function (r) {
  var box = r.parentNode;
  function set() { box.style.setProperty('--p', r.value + '%'); }
  r.addEventListener('input', set); set();
});
