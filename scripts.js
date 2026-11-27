document.addEventListener('DOMContentLoaded', () => {
  const tools = document.querySelector('.publication-tools');
  const search = document.querySelector('#publication-search');
  const groups = [...document.querySelectorAll('.publication-year')].map(section => ({
    section,
    items: [...section.querySelectorAll('.publication')],
    link: document.querySelector(`.year-links a[href="#${section.id}"]`),
  }));
  const buttons = [...document.querySelectorAll('[data-filter]')];
  const count = document.querySelector('#publication-count');
  const empty = document.querySelector('#no-results');
  let activeType = 'all';

  const normalize = value => value.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '');
  const update = () => {
    const query = normalize(search.value.trim());
    let visible = 0;
    groups.forEach(({section, items, link}) => {
      let matches = 0;
      items.forEach(item => {
        const category = item.dataset.type;
        const typeMatches = activeType === 'all' || category === activeType ||
          (activeType === 'other' && !['journal', 'conference'].includes(category));
        const queryMatches = !query || normalize(item.textContent).includes(query);
        item.hidden = !(typeMatches && queryMatches);
        if (!item.hidden) matches += 1;
      });
      section.hidden = matches === 0;
      link.hidden = section.hidden;
      visible += matches;
    });
    count.textContent = `${visible} publication${visible === 1 ? '' : 's'} shown`;
    empty.hidden = visible !== 0;
  };

  search.addEventListener('input', update);
  buttons.forEach(button => button.addEventListener('click', () => {
    activeType = button.dataset.filter;
    buttons.forEach(candidate => {
      const selected = candidate === button;
      candidate.classList.toggle('active', selected);
      candidate.setAttribute('aria-pressed', String(selected));
    });
    update();
  }));
  document.querySelector('#year').textContent = new Date().getFullYear();
  tools.hidden = false;
  update();
});
