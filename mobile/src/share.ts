// Turns text shared from LinkedIn, Naukri or a browser into a form to check. The link is never opened.
export type SharedJob = { url: string; title: string; company: string; location: string; description: string };

const tidy = (s = '') => s.replace(/\s+/g, ' ').replace(/^[\s:,"“”'‘’|·-]+|[\s:,"“”'‘’|·!.-]+$/g, '').trim();

export function readShare(text: string): SharedJob {
  const out: SharedJob = { url: '', title: '', company: '', location: '', description: '' };
  const url = text.match(/https?:\/\/[^\s<>"“”]+/i);
  if (url) out.url = url[0].replace(/[).,;!?'’]+$/, '');
  const words = text.replace(/https?:\/\/\S+/gi, '\n').trim();
  if (words.length > 400) out.description = words;    // someone shared the post itself, not just a link
  const line = words.split('\n').map(tidy).find(l => l.length > 3) ?? '';
  let m;
  if ((m = line.match(/^(.{2,80}?) is (?:hiring|looking for)(?: an?| for)?:? (.{2,100}?)(?: in (.{2,60}))?$/i))) [out.company, out.title, out.location] = [m[1], m[2], m[3] ?? ''];
  else if ((m = line.match(/job at (.{2,80}?)(?:\s*[:–—-]\s*(.{2,100}))?$/i))) [out.company, out.title] = [m[1], m[2] ?? ''];
  else if ((m = line.match(/^(?:.{0,40}?(?:job|opening|vacancy|role)\s*[:–—-]\s*)?(.{2,100}?) (?:at|@) (.{2,80}?)(?:(?:,| in) (.{2,60}))?$/i))) [out.title, out.company, out.location] = [m[1], m[2], m[3] ?? ''];
  else if (line.length <= 100) out.title = line;
  out.title = tidy(out.title.replace(/^(?:check out|see|apply (?:for|to)|i found|found|look at)\s+(?:this|the|an?)?\s*/i, ''));
  if (/^(?:job|this job|link)?$/i.test(out.title)) out.title = '';
  out.company = tidy(out.company); out.location = tidy(out.location);
  if (!out.title && out.url) {                       // Naukri writes the title into the address
    const n = out.url.match(/naukri\.com\/job-listings-(.+?)(?:-\d+-to-\d+-years)?-\d{6,}/i);
    if (n) out.title = n[1].replace(/-/g, ' ').replace(/\b\w/g, c => c.toUpperCase());
  }
  return out;
}
