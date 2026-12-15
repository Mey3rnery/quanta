// The main button downloads the file of the visitor's system; pictures open bigger; the language choice is remembered.

const os = (() => {
  const ua = navigator.userAgent;
  if (/Android/i.test(ua)) return ['android', 'Android'];
  if (/Windows/i.test(ua)) return ['windows', 'Windows'];
  if (/Linux|X11/i.test(ua) && !/CrOS/i.test(ua)) return ['linux', 'Linux'];
  return null; // macOS, iOS and the rest: no app yet, the button goes to the list
})();

const main = document.getElementById('main-dl');
if (os && main) {
  const links = JSON.parse(main.dataset.links || '{}');
  main.textContent = main.dataset.template.replace('{os}', os[1]);
  if (links[os[0]]) main.href = links[os[0]];
  document.querySelector(`.dl[data-os="${os[0]}"]`)?.classList.add('mine');
}

const zoom = document.getElementById('zoom');
document.querySelectorAll('.shot, .wide').forEach((img) =>
  img.addEventListener('click', () => {
    zoom.querySelector('img').src = img.currentSrc || img.src;
    zoom.querySelector('img').alt = img.alt;
    zoom.showModal();
  }),
);
zoom.addEventListener('click', () => zoom.close());

// Portuguese speakers who arrive at the English page go to the Portuguese one, once, unless they chose a language.
const LANG = 'quanta-site-lang';
document.querySelectorAll('.lang').forEach((a) => a.addEventListener('click', () => localStorage.setItem(LANG, a.dataset.lang)));
if (document.documentElement.lang === 'en' && !localStorage.getItem(LANG) && /^pt/i.test(navigator.language || '')) {
  localStorage.setItem(LANG, 'pt');
  location.replace('pt/' + location.hash);
}
