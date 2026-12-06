// Pull fixtures and results from TheSportsDB into Supabase.
// Paced on purpose: the public test key refuses bursts, so each run handles a few
// leagues and remembers where it stopped. A refusal is skipped, never fatal, and
// never overwrites cached rows.
const SUPA = process.env.SUPA_URL;
const KEY = process.env.SUPA_KEY;
const TOKEN = process.env.SYNC_TOKEN;
const PER_RUN = Number(process.env.LEAGUES_PER_RUN || 4);
const API = 'https://www.thesportsdb.com/api/v1/json/123';

const LEAGUES = [
  [4829, 'Egyptian Premier League'],
  [4328, 'English Premier League'],
  [4335, 'Spanish La Liga'],
  [4331, 'German Bundesliga'],
  [4334, 'French Ligue 1'],
  [4332, 'Italian Serie A'],
  [4339, 'Turkish Super Lig'],
  [4344, 'Portuguese Primeira Liga'],
  [4668, 'Saudi-Arabian Pro League'],
  [4480, 'UEFA Champions League'],
];

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const iso = (t) => (!t ? null : t.endsWith('Z') || t.includes('+') ? t : t + 'Z');

async function rpc(fn, body) {
  const r = await fetch(`${SUPA}/rest/v1/rpc/${fn}`, {
    method: 'POST',
    headers: { apikey: KEY, Authorization: `Bearer ${KEY}`, 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  if (!r.ok) throw new Error(`${fn} HTTP ${r.status} ${(await r.text()).slice(0, 200)}`);
  return r.json();
}

async function get(url) {
  for (let i = 0; i < 3; i++) {
    try {
      const r = await fetch(url);
      if (r.status === 429 || r.status >= 500) { await sleep(20000); continue; }
      if (!r.ok) return null;
      return await r.json();
    } catch { await sleep(15000); }
  }
  return null;
}

async function main() {
  const start = Number(await rpc('sync_cursor', { p_token: TOKEN })) || 0;
  let idx = start, tried = 0, refused = 0;
  const rows = [];
  const log = [];

  while (tried < PER_RUN && refused < 2) {
    const [id, name] = LEAGUES[idx % LEAGUES.length];
    for (const kind of ['next', 'past']) {
      const data = await get(`${API}/events${kind}league.php?id=${id}`);
      if (!data) { log.push(`${name} ${kind}: skipped (no response)`); refused++; }
      else if (!(data.events || []).length) { log.push(`${name} ${kind}: empty`); }
      else {
        let n = 0;
        for (const e of data.events) {
          if (!e.idEvent || !e.strHomeTeam || !e.strAwayTeam || !e.strTimestamp) continue;
          rows.push({
            ext_id: e.idEvent, home: e.strHomeTeam, away: e.strAwayTeam,
            comp: e.strLeague || name, kickoff: iso(e.strTimestamp),
            status: kind === 'past' ? 'finished' : 'scheduled',
            hs: kind === 'past' ? e.intHomeScore || null : null,
            as: kind === 'past' ? e.intAwayScore || null : null,
          });
          n++;
        }
        log.push(`${name} ${kind}: ${n}`);
      }
      await sleep(12000);
    }
    idx++; tried++;
  }

  await rpc('sync_cursor', { p_token: TOKEN, p_next: idx % LEAGUES.length });
  if (rows.length) {
    const res = await rpc('sync_fixtures', { p_token: TOKEN, p_rows: rows });
    log.push(`written: ${JSON.stringify(res)}`);
  } else {
    log.push('written: nothing (no rows this run)');
  }
  log.push(`cursor: ${start} -> ${idx % LEAGUES.length}`);
  console.log(log.join('\n'));
}

main().catch((e) => { console.error('sync failed:', e.message); process.exit(1); });
