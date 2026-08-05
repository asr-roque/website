document.addEventListener('DOMContentLoaded', () => {
  const search = document.querySelector('#publication-search');
  const items = [...document.querySelectorAll('.publication')];
  const buttons = [...document.querySelectorAll('[data-filter]')];
  const count = document.querySelector('#publication-count');
  const empty = document.querySelector('#no-results');
  let activeType = 'all';

  const normalize = value => value.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '');
  const update = () => {
    const query = normalize(search.value.trim());
    let visible = 0;
    items.forEach(item => {
      const typeMatches = activeType === 'all' || item.dataset.type === activeType;
      const queryMatches = !query || normalize(item.textContent).includes(query);
      item.hidden = !(typeMatches && queryMatches);
      if (!item.hidden) visible += 1;
    });
    count.textContent = `${visible} publication${visible === 1 ? '' : 's'} shown`;
    empty.hidden = visible !== 0;
  };

  search.addEventListener('input', update);
  buttons.forEach(button => button.addEventListener('click', () => {
    activeType = button.dataset.filter;
    buttons.forEach(candidate => candidate.classList.toggle('active', candidate === button));
    update();
  }));
  document.querySelector('#year').textContent = new Date().getFullYear();
  update();
});
