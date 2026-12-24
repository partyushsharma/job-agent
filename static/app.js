const $ = (s, el = document) => el.querySelector(s);
const main = $('#main'), dialog = $('#dialog');
let S = null, tab = 'jobs', kitJob = null, stage = 'all', filters = {status: 'new', contact: false, q: '', limit: 60};

// All page text goes through textContent, so nothing in a job post can run as code.
function h(tag, props = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
    else if (k === 'class') el.className = v;
    else if (k in el && k !== 'list') el[k] = v;
    else el.setAttribute(k, v);
  }
  el.append(...kids.flat(9).filter(x => x != null && x !== false && x !== ''));
  return el;
}
async function api(path, method = 'GET', body) {
  const opt = {method, headers: {'X-Job-Agent': '1'}};
  if (body instanceof FormData) opt.body = body;
  else if (body) { opt.body = JSON.stringify(body); opt.headers['Content-Type'] = 'application/json'; }
  let r;
  try { r = await fetch('/api' + path, opt); } catch { throw Error('The app is not running. Start it again and reload this page.'); }
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw Error(typeof data.detail === 'string' ? data.detail : 'Please check the form and try again.');
  return data;
}
const toastEl = $('#toast');
// An open dialog covers the page, so the message has to sit inside it to be seen.
function toast(msg) { const t = toastEl; (dialog.open ? dialog : document.body).append(t); t.textContent = msg; t.classList.add('on'); clearTimeout(toast.t); toast.t = setTimeout(() => t.classList.remove('on'), 5000); }
const act = (fn, busy) => async e => {
  const b = e.currentTarget, old = b.textContent; b.disabled = true; if (busy) b.textContent = busy;
  try { await fn(e); } catch (x) { toast(x.message); } finally { b.disabled = false; if (busy) b.textContent = old; }
};
const btn = (text, fn, cls, busy) => h('button', {type: 'button', class: cls, onclick: act(fn, busy)}, text);
const ext = (text, url, cls = 'btn') => h('a', {class: cls, href: /^https?:/.test(url) ? url : '#', target: '_blank', rel: 'noopener'}, text);
const day = s => s ? new Date(s).toLocaleDateString(undefined, {day: 'numeric', month: 'short'}) : '';
const when = s => s ? new Date(s).toLocaleString(undefined, {weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit'}) : '';
const lines = s => s.split('\n').map(x => x.trim()).filter(Boolean);
const commas = s => s.split(',').map(x => x.trim()).filter(Boolean);

async function load() {
  S = await api('/state');
  $('#n-drafts').textContent = S.counts.drafts || '';
  $('#n-tracker').textContent = S.counts.due ? `${S.counts.due} due` : '';
}
async function go(to) {
  tab = to || tab;
  document.querySelectorAll('nav button').forEach(b => b.dataset.tab === (tab === 'kit' ? 'jobs' : tab) ? b.setAttribute('aria-current', 'page') : b.removeAttribute('aria-current'));
  try { await load(); const page = !S.profile && !S.welcomed ? welcomePage() : await PAGES[tab](); main.replaceChildren(...[page].flat().filter(Boolean)); }
  catch (e) { main.replaceChildren(h('div', {class: 'empty'}, e.message)); }
}

// ---------- first run ----------
const links = () => S.app.site ? [ext('Privacy', S.app.site + '/privacy.html', ''), ext('Terms', S.app.site + '/terms.html', ''), ext('Help', S.app.site + '/help.html', '')] : [];
function welcomePage() {
  return h('section', {class: 'card welcome'}, h('h2', {}, 'Welcome to Job agent'),
    h('p', {}, 'It scores jobs against your resume and writes emails to the people hiring. You approve every email, and it goes out from your own Gmail.'),
    h('h3', {}, 'What happens to your information'),
    h('ul', {}, h('li', {}, 'Your resume, jobs and emails are saved on this computer. The people who make Job agent never receive them.'),
      h('li', {}, 'It reads public job lists from sites such as Hacker News, Remotive and company careers pages. It sends them nothing about you.'),
      h('li', {}, 'Gmail is optional. If you connect it, the app can send email as you. It can’t read your mail.')),
    S.app.site ? h('p', {class: 'small soft'}, 'By continuing, you accept the ', ext('terms', S.app.site + '/terms.html', ''), ' and the ', ext('privacy policy', S.app.site + '/privacy.html', ''), '.') : '',
    h('p', {}, btn('Get started', async () => { await api('/welcome', 'POST'); await go('jobs'); }, 'primary')));
}
function stepsCard() {
  if (S.steps_hidden || S.counts.sent) return '';
  const steps = [['Add your resume', true, ''], ['Connect Gmail', S.gmail.connected, 'So approved emails can be sent.'], ['Add the writing model (optional)', S.model.ok, 'Adds a line about each company to your emails.']];
  if (steps.every(s => s[1])) return '';
  return h('section', {class: 'card', style: 'margin-bottom:28px'}, h('div', {class: 'row between'}, h('h3', {}, 'Finish setting up'), btn('Hide', async () => { await api('/steps/hide', 'POST'); await go(); }, 'quiet')),
    steps.map(([name, done, why]) => h('div', {class: 'line'}, h('span', {}, h('span', {class: done ? 'ok' : 'soft', 'aria-hidden': 'true'}, done ? '✓ ' : '○ '), name, done ? h('span', {class: 'soft small'}, ' · done') : h('span', {class: 'soft small'}, ` · ${why}`)), done ? '' : btn('Open Setup', () => go('setup')))));
}

// ---------- jobs ----------
async function refresh() {
  toast('Checking job sources. This takes up to a minute.');
  const r = await api('/refresh', 'POST');
  await go('jobs');
  toast(r.busy ? 'Already checking.' : `${r.added} new jobs found.` + (r.failed.length ? ` ${r.failed.length} sources did not respond.` : ''));
}
async function jobsPage() {
  if (!S.profile) return h('div', {class: 'empty'}, h('h2', {}, 'Start with your resume'),
    h('p', {}, 'Upload it once. Jobs are then scored against your skills, role and location.'), uploadButton());
  const list = h('div');
  const show = async () => {
    const p = new URLSearchParams(filters), d = await api('/jobs?' + p);
    list.replaceChildren(...(d.jobs.length ? d.jobs.map(jobCard) : [h('div', {class: 'empty'}, S.counts.jobs ? 'No jobs match these filters.' : 'No jobs yet. Choose “Find new jobs”.')]),
      d.total > d.jobs.length ? h('div', {class: 'empty'}, h('p', {}, `Showing the best ${d.jobs.length} of ${d.total}`), btn('Show more', () => { filters.limit = Math.min(200, filters.limit + 60); return show(); })) : '');
  };
  let t;
  await show();
  const lr = S.last_refresh, runner = await runCard();
  return [stepsCard(), runner,
    h('div', {class: 'row between'}, h('div', {}, h('h2', {}, 'Your matches'), h('div', {class: 'soft small'}, lr ? `Last checked ${new Date(lr.at).toLocaleString()}` : 'Not checked yet')),
      h('div', {class: 'row'}, btn('Add a job', addJob), btn('Import job alert', importAlert), btn('Find new jobs', refresh, 'primary', 'Checking…'))),
    h('div', {class: 'row filters'},
      h('input', {type: 'search', placeholder: 'Search title, company or place', value: filters.q, 'aria-label': 'Search jobs', oninput: e => { filters.q = e.target.value; clearTimeout(t); t = setTimeout(show, 250); }}),
      h('select', {'aria-label': 'Job status', style: 'width:auto', onchange: e => { filters.status = e.target.value; show(); }},
        ...[['new', 'New'], ['applied', 'In tracker'], ['skipped', 'Skipped']].map(([v, n]) => h('option', {value: v, selected: filters.status === v}, n))),
      h('label', {class: 'inline'}, h('input', {type: 'checkbox', checked: filters.contact, onchange: e => { filters.contact = e.target.checked; show(); }}), 'Has an email')),
    list];
}
// Fills one form, waits for the person to press Submit, then opens the next one by itself.
const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`, matches = n => `${n} more strong match${n === 1 ? '' : 'es'}`;
async function runCard() {
  const box = h('section', {class: 'card run', style: 'margin-bottom:28px'}), off = new Set();
  let r = await api('/run?plan=true'), timer;
  if (!r.window || !r.on && !r.plan.length && !r.items.length) return '';
  const next = how => async () => { await api('/run/next', 'POST', {how}); };
  const names = {waiting: 'Not started', filling: 'Filling in…', sent: 'Submitted', skipped: 'Skipped', trouble: 'Couldn’t fill in'};
  const row = x => h('div', {class: 'line small' + (x.status === 'yours' ? ' now' : '')}, h('span', {}, h('strong', {}, x.title), ` · ${x.company}`,
    x.status === 'yours' ? [h('div', {}, `${plural(x.filled, 'field')} filled in.`, x.need.length ? ` Still needs you: ${x.need.join(' · ')}` : ' Nothing required is missing.', x.drafted ? ` ${plural(x.drafted, 'answer')} drafted in blue: read before you send.` : ''),
      h('div', {class: 'row', style: 'margin-top:8px'}, btn('I submitted it', next('sent')), btn('Skip this job', next('skip'), 'quiet'))] : x.note ? h('div', {class: 'soft'}, x.note) : ''),
    x.status === 'yours' ? '' : h('span', {class: x.status === 'sent' ? 'ok' : 'soft'}, names[x.status]));
  const draw = () => {
    const sent = r.items.filter(x => x.status === 'sent').length;
    if (r.on) return box.replaceChildren(h('div', {class: 'row between'}, h('h3', {}, `Applying to your best matches: ${sent} of ${r.items.length} submitted`), btn('Stop', async () => { r = await api('/run', 'DELETE'); await go(); })),
      h('p', {class: 'small soft'}, 'Check the form in the Chrome window and press Submit there. The next one opens by itself.'), ...r.items.map(row));
    const pick = x => { const c = h('input', {type: 'checkbox', checked: !off.has(x.id), onchange: () => { c.checked ? off.delete(x.id) : off.add(x.id); start.textContent = label(); start.disabled = !left().length; }}); return h('p', {class: 'small', style: 'margin:6px 0'}, h('label', {class: 'inline'}, c, h('span', {}, h('strong', {}, x.title), ` · ${x.company} · ${x.score}`))); };
    const left = () => r.plan.filter(x => !off.has(x.id)), label = () => `Start with ${plural(left().length, 'job')}`;
    const start = btn(label(), async () => { r = await api('/run', 'POST', {ids: left().map(x => x.id)}); draw(); watch(); }, 'primary');
    box.replaceChildren(...[r.items.length ? h('p', {class: r.note ? 'notice' : 'small'}, r.note || `Last time: ${sent} of ${r.items.length} submitted.`, r.learned ? ` ${plural(r.learned, 'new answer')} saved for next time.` : '') : '',
      r.plan.length ? [h('h3', {}, 'Apply to your best matches'), h('p', {class: 'small soft'}, 'Job agent opens each form in Chrome, fills it in and drafts the open questions. You check it and press Submit. It then adds the job to your tracker and opens the next form.'),
        h('div', {class: 'row'}, start), h('details', {style: 'margin-top:10px'}, h('summary', {}, 'Choose which jobs'), r.plan.map(pick))] : ''].flat().filter(Boolean));
  };
  const watch = () => { clearInterval(timer); timer = setInterval(async () => {
    if (!box.isConnected) return clearInterval(timer);
    try { const was = JSON.stringify(r), now = await api('/run'); if (!now.on) { clearInterval(timer); return go(); } r = {...now, plan: []}; if (JSON.stringify(r) !== was) draw(); } catch { /* try again */ } }, 1500); };
  draw(); if (r.on) setTimeout(watch, 0);
  return box;
}

// ---------- skills ----------
async function skillsPage() {
  if (!S.profile) return h('div', {class: 'empty'}, h('h2', {}, 'Start with your resume'), h('p', {}, 'Your skills and the work that proves them will show here.'), uploadButton());
  const d = await api('/proof'), proven = d.skills.filter(x => x.project || x.work).length;
  const add = (list, text = 'Add', cls) => btn(text, async () => { const r = await api('/skills', 'POST', {skills: list}); await go(); toast(`Added ${r.added.join(', ')}. ` + (r.now > r.before ? `Strong matches went from ${r.before} to ${r.now}.` : `Strong matches stay at ${r.now}.`)); }, cls, 'Adding…');
  const own = (S.profile.linkedin || '').match(/linkedin\.com\/in\/([^/?#\s]+)/i), taken = async r => { await go(); toast(`${plural(r.found, 'skill')} read from LinkedIn. ${r.added.length ? r.added.length + ' new: ' + r.added.slice(0, 4).join(', ') + (r.added.length > 4 ? '…' : '') : 'You already had them all'}.`); };
  const box = h('textarea', {placeholder: 'Paste here', 'aria-label': 'Your copied LinkedIn skills page', class: 'short', onpaste: () => setTimeout(act(async () => { const text = box.value; if (text.trim().length < 20) throw Error('That’s too short to be your skills page. Select everything on it and copy again.'); box.disabled = true; try { await taken(await api('/linkedin/text', 'POST', {text})); } finally { box.disabled = false; box.value = ''; } }).bind(null, {currentTarget: box}), 0)});
  const file = h('input', {type: 'file', accept: '.zip,.csv,.pdf', hidden: true, onchange: async () => { if (!file.files[0]) return; const f = new FormData(); f.append('file', file.files[0]); try { await taken(await api('/linkedin/file', 'POST', f)); } catch (e) { toast(e.message); } file.value = ''; }});
  const steps = [h('ol', {class: 'small'}, h('li', {}, own ? [ext('Open your skills page on LinkedIn', `https://www.linkedin.com/in/${own[1]}/details/skills/`, ''), ' and scroll to the end.'] : 'Open your profile on LinkedIn, choose Show all skills, and scroll to the end.'), h('li', {}, 'Select everything (⌘A or Ctrl+A) and copy it.'), h('li', {}, 'Paste it below. It’s read right away.')), box,
    h('p', {class: 'small soft'}, 'You can also use the ZIP from LinkedIn’s “Get a copy of your data”, or your profile saved as a PDF. ', h('button', {type: 'button', class: 'quiet', onclick: () => file.click()}, 'Choose a file'), file)];
  const li = d.linkedin, gh = d.github;
  return [h('h2', {}, 'Your skills'), h('p', {class: 'soft'}, 'Every match, email and application uses these. Skills with work behind them are used first.'),
    h('section', {class: 'card'}, h('p', {class: 'big', style: 'margin:0'}, `${proven} of ${d.skills.length} skills have proof`), h('p', {class: 'small soft', style: 'margin-bottom:0'}, 'Proof is an achievement in your resume or a public project on GitHub.')),
    d.suggest.length ? h('section', {class: 'card'}, h('div', {class: 'row between'}, h('h3', {}, 'You probably have these too'), d.suggest.length > 1 ? add(d.suggest.map(x => x.skill), `Add all ${d.suggest.length}`, 'primary') : ''), h('p', {class: 'small soft'}, 'They’re missing from your list, so jobs that ask for them score lower. Add only what’s true.'),
      d.suggest.map(x => h('div', {class: 'line small'}, h('span', {}, h('strong', {}, x.skill), h('span', {class: 'soft'}, ` · ${x.why}${x.jobs ? ` · ${matches(x.jobs)}` : ''}`)), add([x.skill])))) : '',
    h('section', {class: 'card'}, h('div', {class: 'row between'}, h('h3', {}, 'LinkedIn'), li ? btn('Remove', async () => { await api('/linkedin', 'DELETE'); await go(); toast('LinkedIn skills removed.'); }, 'quiet') : ''),
      li ? [h('p', {class: 'small'}, `${plural(li.skills.length, 'skill')} read on ${day(li.at)}. ${li.added.length ? 'New to your list: ' + li.added.join(', ') + '.' : 'Your list already had them all.'}`), h('details', {}, h('summary', {}, 'Update from LinkedIn'), steps)]
        : [h('p', {class: 'small soft'}, 'LinkedIn blocks apps from reading profiles, even your own. Copying your skills page takes about 20 seconds, once.'), steps]),
    h('section', {class: 'card'}, h('div', {class: 'row between'}, h('h3', {}, 'GitHub'), btn('Check again', async () => { const r = await api('/github', 'POST'); await go(); toast(`${plural(r.projects, 'project')} read.`); }, 'quiet', 'Reading…')),
      gh ? (gh.projects.length ? gh.projects.map(p => h('div', {class: 'contact small'}, ext(p.name, p.url, ''), p.about ? h('div', {}, p.about) : '', h('div', {class: 'soft'}, p.skills.join(', ')))) : h('p', {class: 'small soft'}, 'No public projects with a README yet.')) : h('p', {class: 'small soft'}, 'Save your GitHub link in Setup and the app reads your public projects once a week.')),
    d.doors.length ? h('section', {class: 'card'}, h('h3', {}, 'Skills that would open more jobs'), h('p', {class: 'small soft'}, 'Counted from open jobs you can take that fall just short today. Add one only if you can answer questions about it.'),
      d.doors.map(x => h('div', {class: 'line small'}, h('span', {}, h('strong', {}, x.skill), h('div', {class: 'soft'}, `${matches(x.jobs)}, such as ${x.companies.join(', ')}`)), add([x.skill], 'I have this')))) : '',
    h('section', {class: 'card'}, h('h3', {}, 'All skills'), d.skills.map(proofRow), h('p', {class: 'small'}, btn('Edit the list in Setup', () => go('setup'), 'quiet')))];
}
const proofRow = x => h('div', {class: 'line small'}, h('span', {}, h('strong', {}, x.skill), x.project ? h('div', {class: 'soft'}, 'Used in ', ext(x.project.name, x.project.url, '')) : '', x.work ? h('div', {class: 'soft'}, x.work) : ''), h('span', {style: 'flex:none'}, x.from.map(f => h('mark', {}, f))));

function jobCard(j) {
  const r = j.reasons, emails = j.contacts.filter(c => c.kind === 'email');
  const setStatus = s => async () => { await api(`/jobs/${j.id}/status`, 'POST', {status: s}); go(); };
  return h('article', {class: 'card job'},
    h('div', {class: 'score' + (j.score < 50 ? ' low' : ''), title: 'Match score out of 100'}, String(j.score)),
    h('div', {},
      h('h3', {}, j.title), h('div', {class: 'soft small'}, [j.company, j.location].filter(Boolean).join(' · '), ' · ', ext(j.site, j.url, ''), j.posted_at ? ` · ${day(j.posted_at)}` : ''),   // job sites ask for this link back
      h('div', {class: 'small', style: 'margin-top:6px'}, r.note || [r.matched?.length ? `You have ${r.matched.join(', ')}` : 'No matching skills found', r.missing?.length && `Also asks for ${r.missing.join(', ')}`, r.location, r.gap].filter(Boolean).join('. ') + '.'),
      j.contacts.map(contactLine),
      j.hidden_contact && !emails.length ? h('div', {class: 'small soft', style: 'margin-top:8px'}, 'This post hides its email from software. Open it and add the address yourself.') : '',
      h('div', {class: 'row'},
        j.draft ? h('span', {class: 'small soft'}, j.draft.status !== 'draft' ? 'Email sent' : j.draft.approved_at ? 'Email scheduled' : 'Email waiting for review') : emails.length ? btn('Write email', draftFor(emails[0]), 'primary', 'Writing…') : '',
        btn('Prepare application', () => openKit(j.id), j.draft || emails.length ? '' : 'primary'), btn('Details', () => details(j.id)), j.draft || emails.length ? '' : btn('Add email', () => addContact(j.id)),
        j.status === 'new' ? [btn('Mark applied', setStatus('applied'), 'quiet'), btn('Skip', setStatus('skipped'), 'quiet')] : btn('Move to new', setStatus('new'), 'quiet'))));
}
const draftFor = c => async () => { await api('/drafts', 'POST', {contact_id: c.id}); await go('drafts'); window.scrollTo(0, 0); };
const contactLine = c => h('div', {class: 'contact small'}, h('strong', {}, (c.name ? c.name + ' · ' : '') + c.value), c.kind === 'phone' ? ' (call or message yourself)' : '', h('div', {class: 'soft'}, c.context === 'Added by you' ? c.context : `“…${c.context}…”`));

function openDialog(...kids) { dialog.replaceChildren(...kids.flat()); if (!dialog.open) dialog.showModal(); }
const close = () => { document.body.append(toastEl); dialog.close(); };
async function details(id) {
  const j = await api('/jobs/' + id);
  openDialog(h('div', {class: 'row between'}, h('h2', {}, j.title), btn('Close', close)), h('div', {class: 'soft'}, `${j.company} · ${j.location || 'Location not stated'}`),
    h('p', {}, ext(`Open on ${j.site}`, j.url)),
    j.contacts.map(c => h('div', {class: 'row between'}, contactLine(c), btn('Delete contact', async () => { await api('/contacts/' + c.id, 'DELETE'); details(id); go(); }, 'quiet'))),
    h('div', {class: 'post'}, j.description));
}
function form(title, intro, fields, submit, save) {
  const f = h('form', {onsubmit: async e => { e.preventDefault(); const b = $('.primary', f); b.disabled = true;
      try { await save(Object.fromEntries(new FormData(f))); close(); } catch (x) { $('.bad', f).textContent = x.message; } finally { b.disabled = false; } }},
    h('h2', {}, title), h('p', {class: 'soft small'}, intro),
    fields.map(([name, label, o = {}]) => h('label', {}, label, h(o.area ? 'textarea' : 'input', {name, type: o.type, required: !o.optional, style: 'font-weight:400;margin-top:4px'}))),
    h('p', {class: 'bad small', role: 'alert'}), h('div', {class: 'row'}, h('button', {class: 'primary'}, submit), btn('Cancel', close)));
  openDialog(f); $('input', f).focus();
}
const addJob = () => {
  form('Add a job', 'For Naukri, LinkedIn or any other site. Paste the link and copy the description from the job page; this app does not visit it.',
    [['url', 'Link to the job', {type: 'url'}], ['title', 'Job title'], ['company', 'Company'], ['location', 'Location', {optional: true}], ['description', 'Job description (needed for a real match score)', {area: true, optional: true}]], 'Add job',
    async d => { const j = await api('/jobs', 'POST', d); await openKit(j.id); toast(`Added. Match score: ${j.score}.`); });
  const url = $('[name=url]', dialog), title = $('[name=title]', dialog);
  url.addEventListener('change', async () => { try { const d = await api('/link?url=' + encodeURIComponent(url.value)); if (d.title && !title.value) title.value = d.title; } catch { /* only a convenience */ } });
};
function importAlert() {
  const file = h('input', {type: 'file', accept: '.eml,.html,.txt'}), text = h('textarea', {placeholder: 'Or paste the text of the email here'}), list = h('div'), err = h('p', {class: 'bad small', role: 'alert'});
  const read = async () => {
    const f = new FormData(), src = file.files[0] || (text.value.trim() && new Blob([text.value], {type: 'text/plain'}));
    if (!src) throw Error('Choose a file or paste the email first.');
    f.append('file', src, 'alert'); const jobs = await api('/alert', 'POST', f);
    if (!jobs.length) { list.replaceChildren(h('p', {class: 'notice'}, 'No job links found in this email. Add those jobs one at a time with “Add a job”.')); return; }
    const rows = jobs.map(j => { const F = (k, n) => h('input', {value: j[k], placeholder: n, 'aria-label': n}), on = h('input', {type: 'checkbox', checked: true, 'aria-label': 'Add this job'}), t = F('title', 'Job title'), c = F('company', 'Company'), l = F('location', 'Location');
      return {j, on, t, c, l, el: h('div', {class: 'pick'}, on, h('div', {class: 'grid'}, t, c, l), ext('Open', j.url, 'small'))}; });
    list.replaceChildren(h('p', {class: 'small soft'}, `${jobs.length} ${jobs.length === 1 ? 'job' : 'jobs'} found. Check the names, then add the ones you want.`), ...rows.map(x => x.el),
      btn('Add selected', async () => {
        const picked = rows.filter(x => x.on.checked), bad = picked.filter(x => x.t.value.trim().length < 2 || !x.c.value.trim());
        if (!picked.length) throw Error('Select at least one job.');
        if (bad.length) { bad[0].t.value.trim().length < 2 ? bad[0].t.focus() : bad[0].c.focus(); throw Error('Each selected job needs a title and company.'); }
        for (const x of picked) await api('/jobs', 'POST', {title: x.t.value, company: x.c.value, location: x.l.value, url: x.j.url});
        close(); filters = {...filters, status: 'new', contact: false, q: picked.length === 1 ? picked[0].c.value : ''}; await go('jobs'); toast(picked.length === 1 ? 'Job added. Paste its description to get a real score.' : `${picked.length} jobs added. Paste each description to get a real score.`);
      }, 'primary', 'Adding…'));
  };
  openDialog(h('h2', {}, 'Import a job alert'), h('p', {class: 'soft small'}, 'Use an alert email from Naukri or LinkedIn. In Gmail, open it, choose ⋮ then “Download message”, and pick that file here. The app reads the email but never opens its links.'),
    h('label', {}, 'Alert email file', file), h('label', {}, 'Email text', text), err, h('div', {class: 'row'}, btn('Find jobs', async () => { err.textContent = ''; try { await read(); } catch (e) { err.textContent = e.message; } }, 'primary', 'Reading…'), btn('Cancel', close)), list);
}
const addContact = id => form('Add an email', 'Use an address the company shared for applications.', [['email', 'Email', {type: 'email'}], ['name', 'Name', {optional: true}]], 'Save',
  async d => { await api(`/jobs/${id}/contacts`, 'POST', d); await go(); });

// ---------- drafts ----------
const pickStart = sc => sc.auto_from ? ` Automatic picks start on ${new Date(sc.auto_from + 'T12:00').toLocaleDateString([], {weekday: 'long', day: 'numeric', month: 'long'})}.` : '';
async function draftsPage() {
  const all = (await api('/drafts')).filter(d => d.status === 'draft'), queued = all.filter(d => d.approved_at).sort((a, b) => a.approved_at < b.approved_at ? -1 : 1), open = all.filter(d => !d.approved_at), sc = S.schedule;
  return [h('h2', {}, 'Emails to review'), h('p', {class: 'soft'}, `${sc.auto ? `The best matches are picked and sent for you.${pickStart(sc)} Everything else waits until you choose Send now or Schedule.` : `Nothing is sent until you choose ${sc.on ? 'Send now or Schedule' : 'Send'}.`} ${S.counts.sent_today} of ${S.prefs.daily_limit} sent in the last 24 hours.`),
    S.gmail.connected ? '' : h('div', {class: 'notice row between'}, 'Gmail isn’t connected yet, so you can edit and copy but not send.', btn('Go to Setup', () => go('setup'))),
    sc.paused ? h('div', {class: 'notice row between'}, sc.paused, S.gmail.connected ? '' : btn('Go to Setup', () => go('setup'))) : '',
    !sc.on && all.length ? h('div', {class: 'notice row between'}, 'Daily sending is off. Turn it on to schedule emails instead of sending each one now.', btn('Go to Setup', () => go('setup'))) : '',
    ...(queued.length ? [h('h3', {}, `Scheduled (${queued.length})`), h('p', {class: 'small soft'}, sc.on ? `Sends at ${sc.time}${sc.weekdays ? ' on weekdays' : ' every day'}, one at a time, up to ${S.prefs.daily_limit} in 24 hours. New ones go out from ${when(sc.next)}.${sc.auto ? ' To stop one that was picked for you, choose Take back to edit or Discard.' : ''} This computer must be awake with Job agent running.` : 'Daily sending is off, so these are waiting.'), ...queued.map(draftCard), open.length ? h('h3', {}, 'To review') : ''] : []),
    ...(all.length ? open.map(draftCard) : [h('div', {class: 'empty'}, 'Nothing to review. Open Jobs, tick “Has an email”, and choose “Write email”.')])];
}
function draftCard(d) {
  const set = !!d.approved_at, subject = h('input', {value: d.subject, maxLength: 200, disabled: set}), body = h('textarea', {class: 'mail', value: d.body, maxLength: 6000, disabled: set});
  const text = () => ({subject: subject.value, body: body.value});
  const saved = h('span', {class: 'small soft'});
  const save = async () => { try { await api('/drafts/' + d.id, 'PUT', text()); saved.textContent = 'Saved'; } catch (e) { saved.textContent = e.message; } };
  subject.onchange = body.onchange = save;
  const confirmSend = () => openDialog(h('h2', {}, 'Send this email?'), h('p', {}, 'To ', h('strong', {}, d.to_email), ` at ${d.company}, with ${S.resume_name} attached. This can’t be undone.`),
    h('div', {class: 'row'}, btn('Send', async () => { try { await api(`/drafts/${d.id}/send`, 'POST', text()); toast(`Sent to ${d.to_email}.`); } finally { close(); await go(); } }, 'primary', 'Sending…'), btn('Cancel', close)));
  return h('article', {class: 'card'},
    h('div', {class: 'row between'}, h('div', {}, h('h3', {}, `${d.company}: ${d.title}`), h('div', {class: 'soft small'}, (d.kind === 'followup' ? 'Follow-up to ' : 'To ') + d.to_email)), ext('View job', d.url)),
    d.error ? h('p', {class: 'bad small'}, d.error) : '', d.why ? h('p', {class: 'small soft'}, d.auto ? `Picked for you: ${d.why}.` : d.why) : '',
    d.context && d.context !== 'Added by you' && d.kind === 'first' ? h('div', {class: 'contact small'}, h('strong', {}, 'Check what the post asks for'), h('div', {class: 'soft'}, `“…${d.context}…”`)) : '', h('label', {}, 'Subject', subject), h('label', {}, 'Message', body),
    h('p', {class: 'small soft'}, `Attached: ${S.resume_name}`),
    h('div', {class: 'row'}, set ? btn('Take back to edit', async () => { await api(`/drafts/${d.id}/schedule`, 'DELETE'); await go(); toast('Not scheduled any more.'); }) : S.schedule.on ? h('button', {type: 'button', class: 'primary', disabled: !S.gmail.connected, onclick: act(async () => { const r = await api(`/drafts/${d.id}/schedule`, 'POST', text()); await go(); toast(`Scheduled. Goes out from ${when(r.next)}.`); })}, 'Schedule') : '',
      h('button', {type: 'button', class: S.schedule.on ? '' : 'primary', disabled: !S.gmail.connected, onclick: confirmSend}, S.schedule.on ? 'Send now' : 'Send'),
      btn('Copy text', async () => { await navigator.clipboard.writeText(`${subject.value}\n\n${body.value}`); toast('Copied.'); }),
      btn('Discard', async () => { await api('/drafts/' + d.id, 'DELETE'); go(); }, 'quiet'), btn('Never contact', async () => { await api(`/drafts/${d.id}/stop`, 'POST'); toast(`${d.to_email} won’t be contacted.`); go(); }, 'quiet'), saved));
}

// ---------- prepare application ----------
async function openKit(id) { if (dialog.open) close(); kitJob = {id, person: '', url: ''}; await go('kit'); window.scrollTo(0, 0); }
const copy = (text, what = 'Copied.') => navigator.clipboard.writeText(text).then(() => toast(what), () => toast('Copying was blocked. Select the text and copy it.'));
const copyBtn = get => btn('Copy', () => copy(typeof get === 'function' ? get() : get));
async function kitPage() {
  const k = await api(`/jobs/${kitJob.id}/kit?person=${encodeURIComponent(kitJob.person)}`), j = k.job, applied = k.applied;
  const head = [btn('← All jobs', () => go('jobs'), 'quiet'), h('div', {class: 'row between'}, h('div', {}, h('h2', {}, j.title), h('div', {class: 'soft'}, [j.company, j.location].filter(Boolean).join(' · '))), h('div', {class: 'score' + (j.score < 50 ? ' low' : ''), title: 'Match score out of 100'}, String(j.score))),
    h('div', {class: 'row', style: 'margin-top:10px'}, ext(`Open on ${j.site}`, j.url, 'btn primary'), applied ? h('span', {class: 'small soft'}, 'You applied') : btn('I applied', async () => { await api(`/jobs/${j.id}/status`, 'POST', {status: 'applied'}); await go(); toast('Added to your tracker. You’ll get a reminder in 7 days.'); }))];
  const out = [...head];
  if (j.needs_description) {
    const d = h('textarea', {placeholder: `Copy the job description from ${j.site} and paste it here`, 'aria-label': 'Job description'});
    out.push(h('section', {class: 'card'}, h('h3', {}, 'Add the job description'), h('p', {class: 'small soft'}, 'Without it, the score and text below can’t reflect this job.'), d, h('p', {}, btn('Save', async () => { await api(`/jobs/${j.id}/description`, 'PUT', {description: d.value}); await go(); }, 'primary', 'Saving…'))));
  }
  const t = k.tips;
  out.push(h('section', {class: 'card'}, h('h3', {}, 'Resume for this job'),
    t.lead_with.length ? h('p', {}, h('strong', {}, 'List these skills first: '), t.lead_with.join(', ')) : h('p', {class: 'soft'}, 'No skills in your resume match this job yet.'),
    t.bullets.length ? [h('p', {style: 'margin-bottom:4px'}, h('strong', {}, 'Move these points to the top:')), h('ul', {}, t.bullets.map(b => h('li', {}, b)))] : '',
    t.missing.length ? h('p', {class: 'small soft'}, `The job also asks for ${t.missing.join(', ')}. Add these only if you have them.`) : ''));
  if (k.proof.length) out.push(h('section', {class: 'card'}, h('h3', {}, 'Your proof for this job'), h('p', {class: 'small soft'}, 'What the post asks for, and where you’ve done it.'), k.proof.map(proofRow)));
  out.push(formCard(k));
  // screening answers
  const q = h('textarea', {placeholder: 'What is your notice period?\nDo you have experience in Python?', 'aria-label': 'Screening questions'}), ans = h('div');
  const ask = async () => { const list = await api('/answers/match', 'POST', {text: q.value}); ans.replaceChildren(...list.map(answerRow)); };
  const basics = k.basics.filter(b => b.answer);
  out.push(h('section', {class: 'card'}, h('h3', {}, 'Screening questions'), h('p', {class: 'small soft'}, `Paste the questions ${j.site} asks, one per line. Answers come from your resume and Setup; anything else is left for you.`),
    q, h('p', {}, btn('Get answers', ask, 'primary')), ans,
    basics.length ? h('div', {class: 'small'}, basics.map(b => h('div', {class: 'line'}, h('span', {}, h('span', {class: 'soft'}, b.label + ': '), b.answer), copyBtn(b.answer)))) : h('p', {class: 'small soft'}, 'Save your notice period and CTC once in Setup to have them ready here. ', btn('Go to Setup', () => go('setup'))),
    h('label', {}, 'Naukri resume headline'), h('div', {class: 'line'}, h('span', {}, k.headline), copyBtn(k.headline)),
    h('label', {}, 'Why this company?'), whyRow(j)));
  out.push(linkedinCard(k));
  return out;
}
// Fills the form and stops: the person reads it and presses Submit.
function formCard(k) {
  const j = k.job, f = k.form, site = f.kind === 'site', host = f.url ? new URL(f.url).hostname.replace(/^www\./, '') : '', result = h('div', {'aria-live': 'polite'}), link = h('input', {type: 'url', placeholder: 'https://forms.gle/… or the company’s form', 'aria-label': 'Form link'});
  const submitted = () => k.applied ? '' : btn('I submitted it', async () => { await api(`/jobs/${j.id}/status`, 'POST', {status: 'applied'}); await go(); toast('Added to your tracker. You’ll get a reminder in 7 days.'); });
  const show = r => {
    const need = r.left.filter(x => x.required), rest = r.left.filter(x => !x.required), row = x => h('div', {class: 'line small'}, h('span', {}, h('strong', {}, x.label), h('div', {class: 'soft'}, x.why)));
    result.replaceChildren(...[h('p', {}, h('strong', {}, r.filled.length ? `Filled in ${r.filled.length} field${r.filled.length > 1 ? 's' : ''}.` : r.found === false ? 'There’s no form on this page.' : 'Nothing could be filled in.'), r.kind === 'google' ? ' Open it, check every answer and press Submit.' : r.filled.length ? ' Check the Chrome window, finish the orange fields and press Submit there.' : ' In the Chrome window, click through to the application form. Then choose Fill this page.'),
      need.length ? [h('h4', {}, `Still needs you (${need.length})`), ...need.map(row)] : '', r.filled.length ? h('details', {}, h('summary', {}, 'What was filled in'), r.filled.map(x => h('div', {class: 'line small'}, h('span', {}, h('span', {class: 'soft'}, x.label + (x.draft ? ' (drafted, read it first): ' : ': ')), x.value)))) : '',
      rest.length ? h('details', {}, h('summary', {}, `Optional fields left empty (${rest.length})`), rest.map(row)) : '',
      h('div', {class: 'row', style: 'margin-top:10px'}, r.kind === 'google' ? ext('Open the filled form', r.link, 'btn primary') : btn('Fill this page', async () => show(await api('/form/again', 'POST')), '', 'Filling in…'), submitted())].flat().filter(Boolean));
  };
  const run = async url => { result.replaceChildren(); show(await api(`/jobs/${j.id}/form`, 'POST', {url})); };
  const canOwn = f.kind === 'google' || site && f.window;
  return h('section', {class: 'card'}, h('h3', {}, 'Application form'),
    h('p', {class: 'small soft'}, f.kind === 'google' ? 'This job uses a Google Form. Job agent fills in what it knows and opens it in your browser.' : canOwn ? `Opens ${host} in a separate Chrome window, attaches your resume and fills in what it knows. It never presses Submit.` : f.kind === 'blocked' ? `${j.site} doesn’t allow tools on its pages, so copy the answers below. If the post links to another form, paste that link here.` : site ? 'Filling in company websites needs Google Chrome on a Mac. Google Forms work without it.' : 'This post has no form link. If you find one, paste it here.'),
    canOwn ? h('p', {}, btn('Fill in the form', () => run(''), 'primary', site ? 'Filling in, about 15 seconds…' : 'Filling in…')) : '',
    h('details', {open: !canOwn}, h('summary', {}, 'Use a different form link'), h('div', {class: 'row', style: 'margin-top:8px'}, link, btn('Fill in', async () => { if (!link.value.trim()) throw Error('Paste the form’s link first.'); await run(link.value.trim()); }, '', 'Filling in…'))), result);
}
function whyRow(j) {
  const text = h('span', {class: 'soft'}, 'Written from the job post on request.'), row = h('div', {class: 'line'}, text);
  row.append(btn('Write', async e => { const b = e.currentTarget, d = await api(`/jobs/${j.id}/fit`, 'POST'); text.textContent = d.text || 'Couldn’t write an accurate line for this post. Please write your own.'; if (d.text) { text.className = ''; b.replaceWith(copyBtn(d.text)); } }, '', 'Writing…'));
  return row;
}
function answerRow(a) {
  const box = h('textarea', {value: a.answer, class: 'short', 'aria-label': a.question, placeholder: 'Your answer'});
  return h('div', {class: 'contact' + (a.status === 'yours' ? ' todo' : '')}, h('strong', {}, a.question), h('div', {class: 'small soft'}, a.status === 'yours' ? `Needs your answer. ${a.why}` : a.why), box,
    h('div', {class: 'row'}, copyBtn(() => box.value), a.status === 'ready' ? '' : btn('Save for next time', async () => { if (!box.value.trim()) throw Error('Write an answer first.'); await api('/answers/custom', 'POST', {q: a.question, a: box.value.trim()}); toast('Saved.'); }, 'quiet')));
}
function linkedinCard(k) {
  const j = k.job, person = h('input', {value: kitJob.person, placeholder: 'Priya Nair'}), url = h('input', {value: kitJob.url, type: 'url', placeholder: 'https://www.linkedin.com/in/…'});
  const note = h('textarea', {value: k.note, 'aria-label': 'Connection note'}), msg = h('textarea', {value: k.message, style: 'min-height:210px', 'aria-label': 'Direct message'}), warn = h('p', {class: 'small bad', role: 'alert'});
  const count = h('span', {class: 'small'}), tally = () => { count.textContent = `${note.value.length} of ${k.note_limit} characters`; count.className = 'small ' + (note.value.length > k.note_limit ? 'bad' : 'soft'); };
  note.oninput = tally; tally();
  const check = async () => { kitJob.url = url.value.trim(); if (!kitJob.url) return; const r = await api('/outreach?profile_url=' + encodeURIComponent(kitJob.url)); warn.textContent = r.person ? `You already wrote to ${r.person} on ${day(r.sent_at)} about ${r.company}.` : ''; };
  person.onchange = async () => { kitJob.person = person.value.trim(); kitJob.url = url.value.trim(); const n = await api(`/jobs/${j.id}/kit?person=${encodeURIComponent(kitJob.person)}`); if (note.value === k.note) note.value = n.note; if (msg.value === k.message) msg.value = n.message; k.note = n.note; k.message = n.message; tally(); };
  url.onchange = () => check().catch(e => toast(e.message));
  // The link opens the profile; the copy happens on the same click. Nothing is typed or sent on LinkedIn.
  const copyOpen = (label, box) => btn(label, async () => { if (!/^https:\/\/([\w-]+\.)?linkedin\.com\/in\//i.test(url.value.trim())) { url.focus(); throw Error('Paste the recruiter’s profile link first.'); } await copy(box.value, 'Copied. Paste it on LinkedIn.'); window.open(url.value.trim(), '_blank', 'noopener'); }, 'primary');
  const sent = kind => btn('I sent it', async () => { await api(`/jobs/${j.id}/outreach`, 'POST', {person: person.value.trim() || 'the recruiter', profile_url: url.value, kind}); await go(); toast('Added to your tracker.'); });
  return h('section', {class: 'card'}, h('h3', {}, 'Message the recruiter on LinkedIn'), h('p', {class: 'small soft'}, 'You paste and send it yourself. LinkedIn restricts accounts that use tools to send messages.'),
    k.sent.map(s => h('p', {class: 'contact small'}, `${s.kind === 'note' ? 'Note' : 'Message'} sent to ${s.person} on ${day(s.sent_at)}`)),
    h('p', {}, ext('Find recruiters at this company', 'https://www.linkedin.com/search/results/people/?keywords=' + encodeURIComponent(`${j.company} recruiter`))),
    h('div', {class: 'grid'}, h('label', {}, 'Recruiter’s name', person), h('label', {}, 'Profile link', url)), warn,
    h('label', {}, 'Note with a connection request'), note, h('div', {class: 'row between'}, count, h('span', {class: 'small soft'}, `Notes recorded in 30 days: ${k.notes_used}. Free accounts get about ${k.notes_per_month} a month.`)),
    h('div', {class: 'row', style: 'margin-top:8px'}, copyOpen('Copy note and open profile', note), sent('note')),
    h('label', {style: 'margin-top:20px'}, 'Direct message, if you’re already connected'), msg, h('div', {class: 'row', style: 'margin-top:8px'}, copyOpen('Copy message and open profile', msg), sent('message')));
}

// ---------- tracker ----------
const STAGES = {applied: 'Waiting', replied: 'Replied', interview: 'Interview', offer: 'Offer', rejected: 'Rejected'};
const isoIn = n => { const d = new Date(); d.setDate(d.getDate() + n); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; };
async function trackerPage() {
  const [rows, mails] = await Promise.all([api('/tracker'), api('/drafts')]), n = s => rows.filter(r => r.stage === s).length;
  const shown = rows.filter(r => stage === 'all' || (stage === 'due' ? r.due : r.stage === stage)), due = rows.filter(r => r.due).length;
  const chip = (id, name, count) => h('button', {type: 'button', class: 'chip', 'aria-pressed': String(stage === id), onclick: () => { stage = id; go(); }}, `${name} ${count}`);
  return [h('h2', {}, 'Tracker'), h('p', {class: 'soft'}, 'Every job you applied to or wrote to someone about. The app can’t see replies, so move jobs along here yourself.'),
    h('div', {class: 'row filters'}, chip('all', 'All', rows.length), due ? chip('due', 'Follow up now', due) : '', ...Object.entries(STAGES).map(([k, v]) => chip(k, v, n(k)))),
    ...(shown.length ? shown.map(r => trackCard(r, mails.filter(m => m.job_id === r.job_id && ['sent', 'unknown', 'sending'].includes(m.status)))) : [h('div', {class: 'empty'}, rows.length ? 'No jobs in this stage.' : 'Nothing here yet. Jobs appear once you send an email, message a recruiter or choose “I applied”.')])];
}
function trackCard(r, mails) {
  const save = async body => { await api('/tracker/' + r.job_id, 'PATCH', body); await go(); };
  const saveNotes = async e => { try { await api('/tracker/' + r.job_id, 'PATCH', {notes: e.target.value}); toast('Notes saved.'); } catch (x) { toast(x.message); } };
  const date = h('input', {type: 'date', value: r.follow_up_on || '', onchange: act(() => save({follow_up_on: date.value || null}))});
  return h('article', {class: 'card'}, h('div', {class: 'row between'}, h('div', {}, h('h3', {}, `${r.company}: ${r.title}`), h('div', {class: 'soft small'}, [r.location, `Started ${day(r.applied_at)}`].filter(Boolean).join(' · '))), h('div', {class: 'row'}, btn('Prepare', () => openKit(r.job_id)), ext(`Open on ${r.site}`, r.url))),
    r.due ? h('div', {class: 'notice row between'}, r.stage === 'applied' ? 'No reply yet? Time to follow up.' : 'You asked to be reminded about this.', h('span', {class: 'row'}, btn('Remind me in 7 days', () => save({follow_up_on: isoIn(7)})), btn('Clear', () => save({follow_up_on: null})))) : '',
    h('div', {class: 'grid'}, h('label', {}, 'Stage', h('select', {onchange: act(e => save({stage: e.target.value}))}, Object.entries(STAGES).map(([k, v]) => h('option', {value: k, selected: r.stage === k}, v)))), h('label', {}, 'Remind me on', date)),
    h('label', {}, 'Notes', h('textarea', {class: 'short', value: r.notes, maxLength: 4000, onchange: saveNotes})),
    mails.map(mailRow),
    r.events.length ? h('details', {style: 'margin-top:12px'}, h('summary', {}, 'History'), h('ul', {class: 'small'}, r.events.map(e => h('li', {}, `${day(e.at)}: ${e.text}`)))) : '');
}
function mailRow(d) {
  const age = (Date.now() - new Date(d.sent_at)) / 864e5, can = d.status === 'sent' && d.kind === 'first' && !d.replied && !d.has_followup && !d.stopped;
  return h('div', {class: 'contact small'}, h('strong', {}, `${d.kind === 'followup' ? 'Follow-up' : 'Email'} to ${d.to_email}`), h('div', {class: 'soft'}, [day(d.sent_at), d.replied && 'Replied', d.stopped && 'Do not contact'].filter(Boolean).join(' · ')), d.error ? h('div', {class: 'bad'}, d.error) : '',
    h('div', {class: 'row', style: 'margin-top:6px'}, can && age >= 5 ? btn('Write follow-up', async () => { await api(`/drafts/${d.id}/followup`, 'POST'); await go('drafts'); }, 'primary') : can ? h('span', {class: 'soft'}, `Follow up in ${Math.ceil(5 - age)} days`) : '',
      btn(d.replied ? 'Undo replied' : 'Mark replied', async () => { await api(`/drafts/${d.id}/replied`, 'POST'); await go(); }), d.stopped ? '' : btn('Never contact again', async () => { await api(`/drafts/${d.id}/stop`, 'POST'); await go(); }, 'quiet')));
}

// ---------- setup ----------
function uploadButton() {
  const input = h('input', {type: 'file', accept: '.pdf,.docx,.txt', hidden: true, onchange: async () => {
    if (!input.files[0]) return; const f = new FormData(); f.append('file', input.files[0]); b.disabled = true; b.textContent = 'Reading resume…';
    try { await api('/resume', 'POST', f); await go('setup'); toast('Resume read. Please check the details.' + (S.last_refresh ? '' : ' Looking for jobs now.')); } catch (e) { toast(e.message); b.disabled = false; b.textContent = label; } }});
  const label = S.profile ? 'Replace resume' : 'Upload resume', b = h('button', {type: 'button', class: 'primary', onclick: () => input.click()}, label);
  return h('span', {}, input, b);
}
function keyButton(first) {
  const input = h('input', {type: 'file', accept: '.json', hidden: true, onchange: async () => {
    if (!input.files[0]) return; const f = new FormData(); f.append('file', input.files[0]); input.value = '';
    try { await api('/gmail/client', 'POST', f); await go('setup'); toast('Key saved. Now choose Connect Gmail.'); } catch (e) { toast(e.message); } }});
  return h('span', {}, input, h('button', {type: 'button', class: first ? 'primary' : 'quiet', onclick: () => input.click()}, first ? 'Choose key file' : 'Change key file'));
}
function modelCard(m) {
  const box = h('section', {class: 'card'}), why = 'Adds a line to each email about what interests you in the company. Emails still work without it.';
  const draw = p => {
    const pct = p.total ? Math.floor(100 * p.done / p.total) : 0;
    box.replaceChildren(h('h3', {}, 'Writing model'), ...(p.on
      ? [h('p', {class: 'small soft'}, p.total ? `Downloading ${m.model}: ${pct}% of ${(p.total / 1e9).toFixed(1)} GB. You can keep using the app.` : 'Starting the download…'), h('progress', {max: 100, value: pct, 'aria-label': 'Download progress'})]
      : [h('p', {class: 'small soft'}, m.state === 'ready' ? `${m.model} is running.${m.local ? ' It runs on this computer, so your text stays here.' : ''}` : m.state === 'missing' ? why : m.state === 'stopped' ? `${why} It needs Ollama, a free program that runs the model on this computer. Install and open Ollama, then come back here.` : `${m.model} can’t be reached. ${why}`),
        p.error ? h('p', {class: 'bad small'}, p.error) : '',
        m.state === 'missing' ? btn(`Download${m.size ? ` (${m.size})` : ''}`, async () => { await api('/model/download', 'POST'); draw({on: true}); watch(); }, 'primary') : m.state === 'stopped' ? h('div', {class: 'row'}, ext('Get Ollama', 'https://ollama.com/download'), btn('Check again', () => go())) : '']).filter(Boolean));
  };
  const watch = () => { const t = setInterval(async () => {
    if (!box.isConnected) return clearInterval(t);
    try { const s = (await api('/state')).model; if (s.pull.on) return draw(s.pull); clearInterval(t); m = s; draw(s.pull); if (s.ok) toast('The writing model is ready.'); } catch { /* try again */ } }, 2000); };
  draw(m.pull); if (m.pull.on) watch();
  return box;
}
function eraseEverything() {
  const word = h('input', {'aria-label': 'Type ERASE to confirm', autocomplete: 'off'}), bad = h('p', {class: 'bad small', role: 'alert'});
  openDialog(h('h2', {}, 'Delete everything?'), h('p', {}, 'This deletes your resume, details, jobs, drafts, tracker, “never contact” list, connected phones and Gmail sign-in from this computer. It also ends the app’s permission in your Google Account.'),
    h('p', {}, 'Emails you already sent stay in Gmail. This can’t be undone.'), h('label', {}, 'Type ERASE to confirm', word), bad,
    h('div', {class: 'row', style: 'margin-top:14px'}, btn('Delete everything', async () => {
      if (word.value.trim() !== 'ERASE') { bad.textContent = 'Type ERASE in capital letters.'; return word.focus(); }
      const r = await api('/erase', 'POST', {confirm: 'ERASE'}); close(); await go('jobs');
      toast(r.revoked ? 'Everything was deleted.' : 'Everything here was deleted, but Google couldn’t be reached. Also remove Job agent at myaccount.google.com/connections.');
    }, 'danger', 'Deleting…'), btn('Cancel', close)));
  word.focus();
}
const aboutCard = () => h('section', {class: 'card'}, h('div', {class: 'row between'}, h('div', {}, h('h3', {}, 'About'), h('div', {class: 'small soft row'}, `Version ${S.app.version}`, links(), S.app.packaged ? ext('Licences', location.origin + '/static/licences.txt', '') : '', S.app.email ? h('a', {href: 'mailto:' + S.app.email}, 'Contact') : '')), btn('Delete everything…', eraseEverything, 'quiet')));
async function setupPage() {
  const p = S.profile, pr = S.prefs, m = S.model;
  const F = (label, value, o = {}) => { const i = h(o.area ? 'textarea' : 'input', {value: value ?? '', type: o.type, step: o.step, min: o.min, max: o.max}); return [h('label', {}, label, i), i]; };
  const out = [h('h2', {}, 'Setup'), h('section', {class: 'card'}, h('div', {class: 'row between'}, h('div', {}, h('h3', {}, 'Resume'), h('div', {class: 'soft small'}, S.resume_name || 'PDF, DOCX or TXT, under 8 MB')), uploadButton()),
    h('p', {class: 'small soft'}, m.local ? 'Your resume stays on this computer until you attach it to an email.' : `Resume text is sent to your hosted model (${m.model}).`))];
  if (p) {
    const [a, name] = F('Name', p.name), [b, title] = F('Current title', p.title), [c, phone] = F('Phone', p.phone), [d, linkedin] = F('LinkedIn', p.linkedin), [e, years] = F('Years of experience', p.years, {type: 'number', step: '0.1', min: 0, max: 60});
    const [f, sk] = F('Skills, separated by commas', p.skills.join(', '), {area: true}), [g, ach] = F('Achievements, one per line. Emails quote these word for word.', p.achievements.join('\n'), {area: true});
    ach.style.minHeight = '180px';
    out.push(h('section', {class: 'card'}, h('h3', {}, 'What your emails can say'), h('p', {class: 'small soft'}, 'Correct anything the reader got wrong. Emails only use what is here.'), h('div', {class: 'grid'}, a, b, c, d, e), f, g,
      h('p', {}, btn('Save details', async () => { await api('/profile', 'PUT', {name: name.value, title: title.value, phone: phone.value, linkedin: linkedin.value, years: years.value === '' ? null : +years.value, skills: commas(sk.value), achievements: lines(ach.value)}); await go(); toast('Saved. Jobs were scored again.'); }, 'primary', 'Saving…'))));
  }
  const [r1, roles] = F('Target roles, separated by commas', pr.target_roles.join(', ')), [r2, locs] = F('Cities or countries', pr.locations.join(', ')), [r3, country] = F('Your country', pr.country), [r4, limit] = F(`Emails per 24 hours (up to ${S.max_daily})`, pr.daily_limit, {type: 'number', min: 1, max: S.max_daily});
  const remote = h('input', {type: 'checkbox', checked: pr.remote_ok}), auto = h('input', {type: 'checkbox', checked: pr.auto_draft}), boards = Object.entries(pr.boards).map(([k, v]) => [k, ...F(`${k[0].toUpperCase() + k.slice(1)} companies`, v.join(', '), {area: true})]);
  out.push(h('section', {class: 'card'}, h('h3', {}, 'What you’re looking for'), h('div', {class: 'grid'}, r1, r2, r3, r4), h('p', {}, h('label', {class: 'inline'}, remote, 'Include remote jobs')), h('p', {}, h('label', {class: 'inline'}, auto, 'Write drafts for matches of 70 or more that list an email. You still approve each one.')),
    h('details', {}, h('summary', {}, 'Company job boards'), h('p', {class: 'small soft'}, 'Use the name from the careers link, such as jobs.lever.co/cred → cred.'), boards.map(x => x[1])),
    h('p', {}, btn('Save preferences', async () => { await api('/prefs', 'PUT', {target_roles: commas(roles.value), locations: commas(locs.value), country: country.value, remote_ok: remote.checked, daily_limit: +limit.value, auto_draft: auto.checked, boards: Object.fromEntries(boards.map(x => [x[0], commas(x[2].value)]))}); await go(); toast('Saved. Jobs were scored again.'); }, 'primary', 'Saving…'))));
  const A = S.answers, fields = Object.entries(S.answer_fields).map(([k, v]) => [k, ...F(v, A[k], {area: k === 'reason'})]);
  const hint = {notice_period: '30 days', current_ctc: '₹12 LPA', expected_ctc: '₹18 LPA', relocate: 'Yes, to Bengaluru or Pune'}; fields.forEach(x => { x[2].placeholder = hint[x[0]] || ''; });
  const [sy, skillYears] = F('Years per skill, separated by commas', Object.entries(A.skill_years || {}).map(([k, v]) => `${k}: ${v}`).join(', ')); skillYears.placeholder = 'Python: 4, SQL: 3';
  const custom = [...(A.custom || [])], saved = h('div'), showSaved = () => saved.replaceChildren(...custom.map((c, i) => h('div', {class: 'line small'}, h('span', {}, h('strong', {}, c.q + ' '), c.a, c.learned ? h('span', {class: 'soft'}, ' · learned from a form') : ''), btn('Remove', () => { custom.splice(i, 1); showSaved(); }, 'quiet'))));
  showSaved();
  out.push(h('section', {class: 'card'}, h('h3', {}, 'Screening answers'), h('p', {class: 'small soft'}, 'Used for Naukri questions. Kept on this computer and never sent to the writing model.'), h('div', {class: 'grid'}, fields.filter(x => x[0] !== 'reason').map(x => x[1])), fields.find(x => x[0] === 'reason')[1], sy, saved,
    h('p', {}, btn('Save answers', async () => {
      const yrs = {}; for (const part of commas(skillYears.value)) { const m = part.match(/^(.+?)\s*[:=-]\s*(\d+(?:\.\d+)?)/); if (!m) throw Error(`Write “${part}” as skill: years, such as Python: 4.`); yrs[m[1]] = +m[2]; }
      await api('/answers', 'PUT', {...Object.fromEntries(fields.map(x => [x[0], x[2].value.trim()])), skill_years: yrs, custom}); await go(); toast('Answers saved.');
    }, 'primary', 'Saving…'))));
  const sc = S.schedule, on = h('input', {type: 'checkbox', checked: sc.on}), week = h('input', {type: 'checkbox', checked: sc.weekdays}), pick = h('input', {type: 'checkbox', checked: sc.auto}), at = h('input', {type: 'time', value: sc.time, required: true, style: 'width:auto;margin-left:10px'});
  out.push(h('section', {class: 'card'}, h('h3', {}, 'Daily sending'), h('p', {class: 'small soft'}, sc.auto ? 'Sends the emails you scheduled, then the best matches it picked, a few minutes apart.' : 'Sends the emails you scheduled in To review, once a day, about a minute apart. It never sends a draft you haven’t scheduled.'),
    sc.paused ? h('p', {class: 'bad small'}, sc.paused) : '', h('p', {}, h('label', {class: 'inline'}, on, 'Send my scheduled emails every day')), h('label', {}, 'Start at', at), h('p', {}, h('label', {class: 'inline'}, week, 'Weekdays only')),
    sc.can_auto ? [h('p', {style: 'margin-bottom:4px'}, h('label', {class: 'inline'}, pick, 'Pick and send the best matches for me, without asking')), h('p', {class: 'small soft'}, `Picks jobs that score 50 or more, that you can take from where you live, and that were posted in the last month. The strongest and newest go first, up to ${S.prefs.daily_limit} emails in 24 hours and one person per company. Picks wait in To review for at least an hour before they go. If a post asks for something extra, you get a draft to finish instead.`, sc.auto_from ? h('strong', {}, pickStart(sc)) : '')] : '',
    h('p', {class: 'small soft'}, sc.on ? `${S.counts.scheduled} scheduled. Next start: ${when(sc.next)}. ` : '', 'This computer must be awake with Job agent running. If it wakes late, sending catches up for 6 hours, then waits for the next day.'),
    S.app.autostart == null ? '' : h('p', {}, h('label', {class: 'inline'}, h('input', {type: 'checkbox', checked: S.app.autostart, onchange: async e => { const b = e.target; b.disabled = true; try { b.checked = (await api('/autostart', 'PUT', {on: b.checked})).on; toast(b.checked ? 'Job agent will start when you sign in to this computer.' : 'Job agent won’t start by itself.'); } catch (x) { b.checked = !b.checked; toast(x.message); } b.disabled = false; }}), 'Start Job agent when I sign in to this computer')),
    h('p', {}, btn('Save daily sending', async () => { if (!at.value) throw Error('Choose a time.'); const r = await api('/schedule', 'PUT', {on: on.checked, time: at.value, weekdays: week.checked, auto: sc.can_auto ? on.checked && pick.checked : null}); await go(); toast(r.on ? `On${r.auto ? ', with automatic picks' : ''}. Next start: ${when(r.next)}.` : 'Daily sending is off.'); }, 'primary', 'Saving…'))));
  const g = S.gmail, ph = await api('/phone');
  out.push(h('section', {class: 'card'}, h('div', {class: 'row between'}, h('div', {}, h('h3', {}, 'Gmail'), h('div', {class: 'small soft'}, g.connected ? 'Connected. The app can send email but can’t read it.' + (g.until ? ` Google asks you to connect again by ${when(g.until * 1000)}.` : '') : g.configured ? 'Not connected. You sign in on Google’s own page, and can disconnect at any time.' : 'Needs a key file from Google. The steps are in README.md.')),
      g.connected ? btn('Disconnect', async () => { const r = await api('/gmail/disconnect', 'POST'); await go(); toast(r.revoked ? 'Disconnected. The app can no longer send email.' : 'Removed from this computer, but Google couldn’t be reached. Also remove Job agent at myaccount.google.com/connections.'); }) : !g.configured ? keyButton(true) : h('div', {class: 'row'}, g.own_key ? keyButton(false) : '', h('button', {type: 'button', class: 'primary', onclick: act(async () => { location.href = (await api('/gmail/connect', 'POST')).url; })}, 'Connect Gmail')))),
    h('section', {class: 'card'}, h('div', {class: 'row between'}, h('div', {}, h('h3', {}, 'Phone'), h('div', {class: 'small soft'}, 'Works while this computer is awake and both are on the same Wi-Fi. Messages between them are encrypted.')), btn('Connect a phone', connectPhone, ph.phones.length ? '' : 'primary')),
      ph.error ? h('p', {class: 'bad small'}, ph.error) : '', ph.phones.map(p => h('div', {class: 'line'}, h('span', {}, p.name, h('span', {class: 'soft small'}, ` · last seen ${new Date(p.last_seen).toLocaleString()}`)), btn('Remove', async () => { await api('/phone/' + p.id, 'DELETE'); await go(); toast(`${p.name} can no longer connect.`); }, 'quiet')))),
    modelCard(m), aboutCard());
  return out;
}

async function connectPhone() {
  const p = await api('/phone/pair', 'POST'), n = p.matrix.length, q = 4, size = n + 2 * q, scale = Math.max(3, Math.floor(340 / size)), c = h('canvas', {width: size * scale, height: size * scale, class: 'qr', role: 'img', 'aria-label': 'Pairing code'}), g = c.getContext('2d');
  g.fillStyle = '#fff'; g.fillRect(0, 0, c.width, c.height); g.fillStyle = '#000';
  p.matrix.forEach((row, y) => [...row].forEach((v, x) => v === '1' && g.fillRect((x + q) * scale, (y + q) * scale, scale, scale)));
  openDialog(h('h2', {}, 'Connect your phone'), h('p', {}, h('strong', {}, 'You need the Job agent app on your phone first. '), 'The phone’s camera or another scanner only shows this code as a long line of text.'), h('p', {}, 'In the app, choose “Scan code” and point it at this. If your computer asks to allow incoming connections, choose Allow.'), c,
    h('p', {class: 'small soft'}, 'Works once and expires in 5 minutes. Don’t share a picture of it.'), h('div', {class: 'row'}, btn('Copy as text', () => copy(p.code)), btn('Close', close)));
  const t = setInterval(async () => {
    if (!dialog.open || !c.isConnected) return clearInterval(t);
    try { const s = await api('/phone'), hit = s.phones.find(x => x.id === p.id); if (hit) { clearInterval(t); close(); await go('setup'); toast(`${hit.name} is connected.`); } } catch { /* try again */ }
  }, 2000);
}

const PAGES = {jobs: jobsPage, skills: skillsPage, kit: kitPage, drafts: draftsPage, tracker: trackerPage, setup: setupPage};
document.querySelectorAll('nav button').forEach(b => b.onclick = () => go(b.dataset.tab));
go('jobs');
