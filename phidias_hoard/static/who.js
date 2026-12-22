/** Somebody, some place or some object of a world of the family: how it looks goes into what is asked of the sculpture, and the project says what it is of. */
import { el } from '/ui.js';
import { t } from '/i18n.js';

const READS = { character: ['look', 'clothes', 'age'], place: ['look', 'layout'], item: ['look'] };
const pick = () => window.hoardWorld?.pick({ type: 'character,place,item', reads: READS }) ?? null;

/** The project is a figure of this at this moment; the family says so when its card changes. */
export async function link(project, found) {
  await window.hoardWorld.made({ uri: project.addresses?.project ?? `hoard://phidias/project/${project.id}`, type: 'mesh', title: project.name }, found.uri, { reads: READS[found.kind] ?? READS.character });
  document.dispatchEvent(new CustomEvent('hoard-world-changed'));
}

/** What is wanted, with a button that writes in it how somebody or something of a world looks. `who` is the last one chosen. */
export function wishField(placeholder) {
  const wish = el('textarea', { class: 'h-campo', rows: '4', placeholder: t(placeholder), 'aria-label': t('Qué quieres') });
  const field = { wish, who: null, nodes: null };
  const choose = el('button', { class: 'h-btn h-btn-0', type: 'button', onclick: async () => {
    const found = await pick();
    if (!found) return;
    field.who = found;
    wish.value = [wish.value.trim(), `${found.name}. ${found.prompt}`].filter(Boolean).join('\n');
    wish.focus();
  } }, t('Elegir del mundo'));
  field.nodes = [wish, el('div', { class: 'row' }, choose)];
  return field;
}

/** The part of the Family tab that says who the piece is. */
export function whoCard(project) {
  const notice = document.getElementById('who');
  document.getElementById('pick-character').addEventListener('click', async () => {
    const current = project();
    const found = current && await pick();
    if (found) await link(current, found);
  });
  return (current) => { current ? notice.setAttribute('uri', current.addresses?.project ?? `hoard://phidias/project/${current.id}`) : notice.removeAttribute('uri'); };
}
