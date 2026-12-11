// Problem reports (the More sheet's Problem reports row): what the TV saved when Couch TV closed by itself.
// A list, newest first, and one report with Send to Couch TV (opens the phone's mail app, filled in; the person
// presses Send there), Copy and Save as a file. Delete all clears the TV's copies. The TV keeps at most five.
import { useEffect, useState } from 'react';
import * as Ic from './icons.jsx';
import { tick } from './haptics.js';
import { api } from './api.js';
import { t, tBridge, locale } from './i18n.js';
import { Sheet } from './Sheets.jsx';
import { summaryOf, whenLabel, mailLink, fileName, copyText, saveFile } from './problemReports.js';

export function ProblemsSheet({ open, onClose, onCount }) {
  const [list, setList] = useState(null);     // null while loading
  const [one, setOne] = useState(null);       // the report being read
  const [msg, setMsg] = useState('');
  const [sure, setSure] = useState(false);    // Delete all asks once more

  const load = () => api.problems().then((d) => { setList(d.reports || []); onCount?.((d.reports || []).length); })
    .catch((e) => { setList([]); setMsg(tBridge(e.key, e.vars, e.message) || t('pr_failed')); });

  useEffect(() => {
    if (!open) return;
    setList(null); setOne(null); setMsg(''); setSure(false);
    load();
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps

  const now = Date.now();
  const when = (ms) => whenLabel(ms, now, locale(), t);
  const read = (r) => { tick(); setMsg(''); api.problem(r.id).then((d) => setOne(d.report)).catch(() => setMsg(t('pr_failed'))); };
  const wipe = () => {
    if (!sure) { tick(); setSure(true); setTimeout(() => setSure(false), 4000); return; }
    api.deleteProblems().then(() => { setList([]); onCount?.(0); setSure(false); setMsg(t('pr_deleted')); }).catch(() => setMsg(t('pr_failed')));
  };
  const copy = () => { tick(); copyText(one.text).then((ok) => setMsg(ok ? t('pr_copied') : t('pr_copy_failed'))); };
  const save = () => { tick(); saveFile(fileName(one), one.text); setMsg(t('pr_saved')); };

  return (
    <Sheet open={open} onClose={onClose} title={one ? when(one.time) : t('pr_title')} className="arrange-sheet problems-sheet"
      back={one ? () => { tick(); setOne(null); setMsg(''); } : null}>
      {!one && (
        <>
          <p className="note arrange-lede">{t('pr_lede')}</p>
          {list === null && <p className="note">{t('loading')}</p>}
          {list && list.length === 0 && <p className="note problem-none">{t('pr_none')}</p>}
          {list && list.length > 0 && (
            <ul className="problem-list">
              {list.map((r) => (
                <li key={r.id}>
                  <button className="problem-row glass" onClick={() => read(r)}>
                    <span className="problem-when">{when(r.time)}</span>
                    <span className="problem-what">{summaryOf(r, t)}</span>
                    <Ic.Back size={16} className="problem-go" />
                  </button>
                </li>
              ))}
            </ul>
          )}
          {list && list.length > 0 && (
            <button className={`pill glass arrange-open problem-delete ${sure ? 'sure' : ''}`} onClick={wipe}>{sure ? t('pr_delete_sure') : t('pr_delete_all')}</button>
          )}
        </>
      )}
      {one && (
        <>
          <p className="problem-device">{one.device}</p>
          <pre className="problem-text" tabIndex={0}>{one.trace || one.text}</pre>
          <a className="pill solid arrange-open problem-send" href={mailLink(one)} onClick={() => tick()}>{t('pr_send')}</a>
          <p className="note problem-note">{t('pr_send_note')}</p>
          <button className="pill glass arrange-open" onClick={copy}>{t('pr_copy')}</button>
          <button className="pill glass arrange-open" onClick={save}>{t('pr_save')}</button>
        </>
      )}
      {msg && <p className="note problem-msg" role="status">{msg}</p>}
    </Sheet>
  );
}
