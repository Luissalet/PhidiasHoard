// The studio's family routes and the shared family-link opener.
import { enhance } from '/api/family/uri-links.js';
import { $, toast } from '/ui.js';
import { lang, t } from '/i18n.js';

export function readRoute(hash) {
  if (!hash) return null;
  const source = /^#\/source\/([0-9a-f]{24})$/.exec(hash);
  if (source) return { kind: 'source', id: source[1] };
  const project = /^#\/project\/([A-Za-z0-9]{1,64})(?:\/(result|material)\/([A-Za-z0-9]{1,64}))?$/.exec(hash);
  return project ? { id: project[1], kind: project[2] || 'project', item: project[3] } : { kind: 'unsupported' };
}

let lastArrival, arrivalTimer;
export function arrive(target, title) {
  if (!target) return;
  lastArrival?.removeAttribute('data-hoard-arrived');
  clearTimeout(arrivalTimer);
  lastArrival = target;
  target.setAttribute('data-hoard-arrived', '');
  target.focus({ preventScroll: true });
  const behavior = matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth';
  target.scrollIntoView({ block: 'center', behavior });
  if (title) $('arrival-status').textContent = t('Abierto desde la familia: ${title}', { title });
  arrivalTimer = setTimeout(() => target.removeAttribute('data-hoard-arrived'), 4000);
}

export async function copyAddress(uri) {
  if (!uri) return;
  try {
    await navigator.clipboard.writeText(uri);
    toast(t('Dirección copiada'));
  } catch {
    // The address stays selectable when the browser denies clipboard access.
    const { modal, el } = await import('/ui.js');
    const input = el('input', { class: 'input', value: uri, readonly: true, 'aria-label': t('Dirección de la familia') });
    modal({ title: t('Copiar dirección'), body: input, onOpen: () => { input.focus(); input.select(); } });
  }
}

export function linkText(root) {
  return enhance(root, { lang });
}

export function followRelated(box) {
  const panel = $('related-card');
  const opener = enhance(panel, { lang, describe: false });
  // The installed related element delegates this event after resolving the item.
  box.addEventListener('hoard-related-open', (event) => {
    event.preventDefault();
    const item = event.detail.item;
    const link = [...box.shadowRoot.querySelectorAll('a[data-uri]')].find((a) => a.dataset.uri === item.uri);
    if (!link) return;
    if (item.locator) link.setAttribute('data-hoard-locator', item.locator);
    link.setAttribute('data-hoard-uri', item.uri);
    opener.open(link);
  });
  const openTab = (event) => {
    const link = event.composedPath().find((node) => node instanceof HTMLAnchorElement && node.dataset.uri);
    if (!link || !(event.button === 1 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey)) return;
    event.preventDefault();
    event.stopPropagation();
    link.setAttribute('data-hoard-uri', link.dataset.uri);
    opener.open(link, { tab: true });
  };
  box.addEventListener('click', openTab, true);
  box.addEventListener('auxclick', openTab, true);
  box.addEventListener('hoard-related-state', (event) => {
    const links = event.detail.state === 'ready' ? box.shadowRoot.querySelectorAll('a[data-uri]').length : 0;
    $('jump-related').textContent = links ? t('Relacionado (${n})', { n: links }) : t('Relacionado');
  });
}
