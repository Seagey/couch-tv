// Problem reports on the phone (Problems.jsx): the words and the hand-offs, with no React in them so
// tests/test_problem_reports.mjs can check them. The TV keeps the reports (on-tv CrashReports.kt); this phone
// reads them, and sends one only when the person taps Send to Couch TV and presses Send in their own mail app.

export const MAIL = 'couchtv@underseage.studio';

// "Closed while opening Netflix" in the phone's language; the TV's own English line is the fallback
export function summaryOf(r, t) {
  const kind = r.kind === 'freeze' ? 'freeze' : r.kind === 'native' ? 'native' : 'crash';
  const app = typeof r.app === 'string' && r.app.trim() ? r.app.trim() : '';
  const key = app ? `pr_sum_${kind}_app` : `pr_sum_${kind}`;
  const s = t(key, { app });
  return s === key ? (r.summary || '') : s;
}

// "Today, 8:14 PM", "Yesterday, 6:02 PM", or "3 Dec, 8:14 PM"
export function whenLabel(ms, now, loc, t) {
  const d = new Date(ms);
  const n = new Date(now);
  const time = d.toLocaleTimeString(loc, { hour: 'numeric', minute: '2-digit' });
  const day = (x) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const diff = Math.round((day(n) - day(d)) / 86400000);
  if (diff === 0) return t('pr_today', { time });
  if (diff === 1) return t('pr_yesterday', { time });
  return `${d.toLocaleDateString(loc, { day: 'numeric', month: 'short' })}, ${time}`;
}

// the Couch TV row's second line
export function rowNote(count, t) {
  return count === 0 ? t('pr_row_0') : count === 1 ? t('pr_row_1') : t('pr_row_n', { n: count });
}

// mailto: the subject and the whole report filled in; the person presses Send in their own mail app.
// The subject and the report are in English on purpose: Couch TV's support reads them in English.
export function mailLink(r) {
  const subject = `Couch TV problem report: ${r.summary || ''}`.trim().replace(/:$/, '');
  const body = String(r.text || '').replace(/\r?\n/g, '\r\n');
  return `mailto:${MAIL}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}`;
}

export function fileName(r) {
  return `couch-tv-problem-${new Date(r.time).toISOString().slice(0, 19).replace(/[:T]/g, '-')}.txt`;
}

// Copy works on a plain http page too (the TV's address is not a secure page, so navigator.clipboard may be missing)
export async function copyText(text) {
  try {
    if (typeof navigator !== 'undefined' && navigator.clipboard && typeof window !== 'undefined' && window.isSecureContext) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch { /* fall through to the older way */ }
  try {
    const el = document.createElement('textarea');
    el.value = text;
    el.setAttribute('readonly', '');
    el.style.cssText = 'position:fixed;top:0;left:0;opacity:0;font-size:16px';
    document.body.appendChild(el);
    el.focus();
    el.select();
    el.setSelectionRange(0, text.length);
    const done = document.execCommand('copy');
    document.body.removeChild(el);
    return done;
  } catch { return false; }
}

export function saveFile(name, text) {
  const url = URL.createObjectURL(new Blob([text], { type: 'text/plain;charset=utf-8' }));
  const a = document.createElement('a');
  a.href = url; a.download = name;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  setTimeout(() => URL.revokeObjectURL(url), 10000);
}
