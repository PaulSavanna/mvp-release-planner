const ideaInput = document.getElementById('idea');
const generateBtn = document.getElementById('generateBtn');
const refreshBtn = document.getElementById('refreshBtn');
const resultBox = document.getElementById('result');
const historyBox = document.getElementById('history');
const formMessage = document.getElementById('formMessage');
const engineBadge = document.getElementById('engineBadge');

function makeElement(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (typeof text === 'string') element.textContent = text;
  return element;
}

function setEngineBadge(meta) {
  const fallbackSuffix = meta?.fallback_reason ? ' • provider fallback' : '';
  engineBadge.textContent = `Engine: ${meta?.engine || 'unknown'}${fallbackSuffix}`;
}

function setFormMessage(message, tone = 'neutral') {
  formMessage.textContent = message;
  formMessage.dataset.tone = tone;
}

async function requestJson(url, options = {}) {
  const response = await fetch(url, options);
  let payload = null;

  try {
    payload = await response.json();
  } catch {
    if (!response.ok) {
      throw new Error('The server returned an unexpected response.');
    }
  }

  if (!response.ok) {
    throw new Error(payload?.detail || 'Request failed.');
  }

  return payload;
}

function renderListSection(title, items) {
  const section = makeElement('section', 'result-section');
  section.appendChild(makeElement('h3', '', title));
  const list = makeElement('ul');
  if (!items?.length) {
    list.appendChild(makeElement('li', '', 'No items available.'));
  } else {
    items.forEach((item) => list.appendChild(makeElement('li', '', item)));
  }
  section.appendChild(list);
  return section;
}

function renderObjectListSection(title, items) {
  const section = makeElement('section', 'result-section');
  section.appendChild(makeElement('h3', '', title));
  const grid = makeElement('div', 'result-grid');

  if (!items?.length) {
    grid.appendChild(makeElement('div', 'result-row', 'No items available.'));
  } else {
    items.forEach((item) => {
      const row = makeElement('div', 'result-row');
      row.append(
        makeElement('strong', '', item.name || `${item.method} ${item.path}`),
        makeElement('div', 'meta', item.fields ? item.fields.join(', ') : item.description)
      );
      if (item.method && item.path) {
        row.prepend(makeElement('div', 'meta', `${item.method} ${item.path}`));
      }
      grid.appendChild(row);
    });
  }

  section.appendChild(grid);
  return section;
}

function renderResult(result) {
  resultBox.innerHTML = '';
  resultBox.append(
    (() => {
      const section = makeElement('section', 'result-section');
      section.append(
        makeElement('h3', '', 'Summary'),
        makeElement('p', '', result.summary || 'No summary available.')
      );
      return section;
    })(),
    renderListSection('Personas', result.personas),
    renderListSection('Scope now', result.scope_now),
    renderListSection('Scope later', result.scope_later),
    renderObjectListSection('Entities', result.entities),
    renderObjectListSection('Endpoints', result.endpoints),
    renderListSection('Success metrics', result.success_metrics),
    renderListSection('Risks', result.risks),
    renderListSection('Release plan', result.release_plan)
  );
}

async function loadHistory() {
  historyBox.innerHTML = '';

  try {
    const data = await requestJson('/api/history');

    if (!data.items?.length) {
      historyBox.appendChild(makeElement('div', 'meta', 'No generations yet.'));
      return;
    }

    data.items.forEach((entry) => {
      const button = makeElement('button', 'history-item history-item-button');
      button.type = 'button';
      button.append(
        makeElement('strong', '', entry.idea),
        makeElement('div', 'meta', `Created: ${new Date(entry.created_at).toLocaleString()}`),
        makeElement(
          'div',
          'meta',
          `Type: ${entry.result.product_type} • Engine: ${entry.meta.engine}${entry.meta.fallback_reason ? ' • provider fallback' : ''}`
        )
      );
      button.addEventListener('click', () => {
        setEngineBadge(entry.meta);
        renderResult(entry.result);
        if (entry.meta.fallback_message) {
          setFormMessage(entry.meta.fallback_message, 'warning');
        }
      });
      historyBox.appendChild(button);
    });
  } catch (error) {
    historyBox.appendChild(makeElement('div', 'meta', error.message || 'Failed to load history.'));
    throw error;
  }
}

generateBtn.addEventListener('click', async () => {
  const idea = ideaInput.value.trim();
  setFormMessage('Mention audience, workflow and operational constraints for a better plan.');

  if (!idea) {
    setFormMessage('Please enter a product idea first.', 'error');
    return;
  }

  generateBtn.disabled = true;
  generateBtn.textContent = 'Generating...';

  try {
    const data = await requestJson('/api/generate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ idea })
    });

    setEngineBadge(data.meta);
    renderResult(data.result);
    ideaInput.value = '';
    if (data.meta.fallback_message) {
      setFormMessage(data.meta.fallback_message, 'warning');
    } else {
      setFormMessage('Plan generated and saved to history.', 'success');
    }
    await loadHistory();
  } catch (error) {
    setFormMessage(error.message || 'Failed to generate the MVP plan.', 'error');
  } finally {
    generateBtn.disabled = false;
    generateBtn.textContent = 'Generate MVP plan';
  }
});

refreshBtn.addEventListener('click', async () => {
  setFormMessage('Refreshing saved generations...');
  try {
    await loadHistory();
    setFormMessage('History updated.', 'success');
  } catch (error) {
    setFormMessage(error.message || 'Failed to refresh history.', 'error');
  }
});

loadHistory().catch((error) => {
  setFormMessage(error.message || 'Failed to load saved generations.', 'warning');
});
